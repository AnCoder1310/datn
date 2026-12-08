import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI

from backend.app.agents.roleplay.customer_agent import CustomerAgent
from backend.app.agents.roleplay.graph import RoleplayGraph
from backend.app.agents.roleplay.scenario_loader import ScenarioRepository
from backend.app.agents.roleplay.turn_analyzer import TurnAnalyzer
from backend.app.agents.roleplay.voice_emotion import VoiceEmotion
from backend.app.api.practice_errors import PracticeAPIError, practice_exception_handler
from backend.app.api.recorded_practice import create_recorded_practice_routers
from backend.app.config import get_settings
from backend.app.integrations.practice_persistence import SQLCheckpointRepository
from backend.app.integrations.practice_records import SQLPracticeRecordsRepository
from backend.app.services.local_roleplay_call import LocalCall, LocalRoleplayCallService
from backend.app.services.local_voice_models import LocalVoiceModels
from backend.app.services.practice import PracticeService, PracticeSessionView
from backend.app.services.realtime_roleplay import RealtimeError
from backend.app.services.recorded_practice import RecordedPracticeService
from tests.test_api.test_recorded_practice import ADVISOR_A, ADVISOR_B, SCENARIO, fake_identity


class LocalSpeechFixture:
    async def unavailable_reason(self):
        return None

    async def recognize(self, audio):
        if audio == b"silent":
            raise RealtimeError("voice_empty_transcript", "Chưa nghe rõ lời nói. Bạn hãy thử nói lại.")
        assert audio == b"speech"
        return "Anh thường đi bao xa mỗi ngày?", {"north": 0.91, "central": 0.06, "south": 0.03}

    async def stream(self, text, speaker, emotion, cancelled):
        assert "Chị" in text
        yield b"mp3"


class LocalCustomerFixture:
    async def generate(self, **kwargs):
        return {"reply": "Chị thường đi làm trong thành phố."}


class AnalyzerFixture:
    async def analyze(self, *args):
        return {"next_step_attempted": True}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("result", "error", "reason"),
    [
        (True, None, None),
        (False, None, "chưa thấy model qwen2.5:7b"),
        (False, httpx.ConnectError("down"), "Không kết nối được với Ollama"),
        (False, ValueError("invalid JSON"), "chưa trả được danh sách model"),
    ],
)
async def test_voice_readiness_distinguishes_ollama_failures_without_requiring_accent(
    tmp_path, monkeypatch, result, error, reason,
):
    monkeypatch.setattr("backend.app.services.local_voice_models.importlib.util.find_spec", lambda _: True)
    dialogue = AsyncMock()
    dialogue.model = "qwen2.5:7b"
    dialogue.available.return_value = result
    dialogue.available.side_effect = error
    models = LocalVoiceModels(str(tmp_path), dialogue)
    models.whisper_dir.mkdir()
    for filename in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
        (models.whisper_dir / filename).touch()

    actual = await models.unavailable_reason()
    if reason:
        assert reason in actual
    else:
        assert actual is None


@pytest.mark.asyncio
async def test_local_call_uses_same_saved_session_without_openai(tmp_path):
    database = f"sqlite:///{tmp_path / 'voice.db'}"
    scenarios = ScenarioRepository()
    graph = RoleplayGraph(scenarios, TurnAnalyzer(AnalyzerFixture()), CustomerAgent(None), SQLCheckpointRepository(database))
    graph.configure_local_voice(TurnAnalyzer(AnalyzerFixture()), CustomerAgent(LocalCustomerFixture()))
    practice = RecordedPracticeService(PracticeService(graph, scenarios), SQLPracticeRecordsRepository(database))
    settings = get_settings().model_copy(update={"openai_api_key": ""})
    speech = LocalSpeechFixture()
    voice = LocalRoleplayCallService(practice, settings, speech, speech=speech)
    app = FastAPI()
    router, _ = create_recorded_practice_routers(practice, fake_identity, realtime=voice)
    app.include_router(router, prefix="/api/v1")
    app.add_exception_handler(PracticeAPIError, practice_exception_handler)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post("/api/v1/practice/sessions", json={"scenario_id": SCENARIO}, headers=ADVISOR_A)
        session = "/api/v1/practice/" + created.json()["session_id"]
        path = session + "/realtime"
        availability = await client.get(path, headers=ADVISOR_A)
        assert availability.json() == {"available": True, "message": None, "transport": "local"}
        started = await client.post(path, json={"transport": "local"}, headers=ADVISOR_A)
        assert started.status_code == 200
        active = path + "/" + started.json()["call_id"]
        assert (await client.post(path, json={"transport": "local"}, headers=ADVISOR_A)).status_code == 409
        assert (await client.post(active + "/turn", headers=ADVISOR_B)).status_code == 404
        assert (await client.post(active + "/turn", headers=ADVISOR_A)).json()["code"] == "voice_invalid_audio"
        quiet_turn = await client.post(
            active + "/turn", content=b"silent", headers={**ADVISOR_A, "content-type": "audio/wav"},
        )
        assert quiet_turn.status_code == 422
        assert quiet_turn.json()["code"] == "voice_empty_transcript"
        assert (
            await client.post(session + "/message", headers=ADVISOR_A, json={"message": "Xin chào"})
        ).json()["code"] == "session_busy"

        turn = await client.post(
            active + "/turn", content=b"speech", headers={**ADVISOR_A, "content-type": "audio/wav"},
        )
        assert turn.status_code == 200, turn.text
        audio_path = active + "/speech/" + turn.json()["speech_id"]
        assert (await client.get(audio_path, headers=ADVISOR_B)).status_code == 404
        audio = await client.get(audio_path, headers=ADVISOR_A)
        assert audio.headers["content-type"] == "audio/mpeg"
        assert audio.content == b"mp3"
        assert (await client.get(audio_path, headers=ADVISOR_A)).status_code == 404
        assert turn.json()["accent"] == "unknown"
        stopped = await client.post(active + "/stop", headers=ADVISOR_A)
        assert stopped.json()["status"] == "ended"
        saved = (await client.get(session, headers=ADVISOR_A)).json()
        assert saved["turn_count"] == 1
        assert saved["messages"] == turn.json()["messages"]
        assert (await client.post(active + "/turn", headers=ADVISOR_A)).status_code == 404


def test_accent_stays_unreported_until_consistent_and_resets_between_calls():
    call = LocalCall("session", "advisor")
    north = {"north": 0.91, "central": 0.06, "south": 0.03}
    south = {"north": 0.02, "central": 0.03, "south": 0.95}
    call.add_accent_vote({"north": 0.44, "central": 0.36, "south": 0.20})
    call.add_accent_vote(north)
    assert call.accent == "unknown"
    call.add_accent_vote(north)
    call.add_accent_vote(south)
    assert call.accent == "north"
    for _ in range(3):
        call.add_accent_vote(south)
    assert call.accent == "south"
    assert LocalCall("another-session", "advisor").accent == "unknown"


@pytest.mark.asyncio
async def test_transcription_is_published_while_dialogue_is_still_pending():
    customer_started = asyncio.Event()
    customer_ready = asyncio.Event()

    class PracticeFixture:
        async def local_voice_turn(self, session_id, call_id, transcript):
            customer_started.set()
            await customer_ready.wait()
            return PracticeSessionView(
                session_id=session_id,
                scenario_id=SCENARIO,
                difficulty="Medium",
                conversation_stage="discovery",
                turn_count=1,
                visible_context="",
                termination_status="active",
                messages=[{"role": "advisor", "content": transcript}],
            ), VoiceEmotion()

    speech = LocalSpeechFixture()
    voice = LocalRoleplayCallService(PracticeFixture(), get_settings(), speech, speech=speech)
    call = LocalCall("session", "advisor")
    task = asyncio.create_task(voice.turn(call, b"speech"))
    try:
        await asyncio.wait_for(customer_started.wait(), timeout=2)
        assert call.snapshot()["recognized"] == "Anh thường đi bao xa mỗi ngày?"
        assert not task.done()
    finally:
        customer_ready.set()
        result = await task
    assert result["recognized"] == ""
    assert result["messages"][0]["content"] == "Anh thường đi bao xa mỗi ngày?"
