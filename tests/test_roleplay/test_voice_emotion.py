from types import SimpleNamespace

import numpy as np
import pytest

from backend.app.agents.roleplay.turn_analyzer import PolicyConflict, TurnAnalysis, VoiceTurnAnalysis
from backend.app.agents.roleplay.voice_emotion import EmotionProposal, VoiceEmotion, react_to_advisor, react_to_customer
from backend.app.agents.roleplay.voice_selector import select_speaker
from backend.app.services.emotional_speech import EmotionalSpeech, synthesis_text


def state(*, active=(), resolved=(), discoveries=(), trust=2):
    return SimpleNamespace(
        active_objections=active,
        resolved_objections=resolved,
        advisor_discoveries=discoveries,
        linked_benefits=(),
        trust_level=trust,
    )


def test_speaker_prefers_explicit_persona_and_uses_fixed_verified_presets():
    assert select_speaker({"gender": "female", "name": "Anh Minh"}).name == "Đoan Trang"
    assert select_speaker({"gender": "male"}).name == "Minh Quân"
    assert select_speaker({"gender": "unknown", "name": "Chị Hà"}).name == "Minh Quân"
    assert select_speaker({"name": "Chị Hà"}).gender == "female"


def test_emotion_transitions_are_per_session_and_do_not_oscillate_or_repeat_cues():
    waiting = state(active=("charging",))
    rushed = TurnAnalysis(next_step_attempted=True, premature_closing=True)
    initial = VoiceEmotion.from_persona({})
    first = react_to_advisor(initial, waiting, waiting, rushed)
    skeptical = react_to_advisor(first, waiting, waiting, rushed)
    frustrated = react_to_advisor(skeptical, waiting, waiting, rushed)
    stable = react_to_advisor(frustrated, waiting, waiting, TurnAnalysis())
    improved = react_to_advisor(stable, waiting, state(resolved=("charging",)), TurnAnalysis())

    assert [x.current_emotion for x in (initial, first, skeptical, frustrated, stable, improved)] == [
        "neutral", "neutral", "skeptical", "frustrated", "frustrated", "neutral",
    ]
    assert frustrated.previous_emotion == "skeptical"
    assert frustrated.history[-1].timestamp == frustrated.transition_timestamp
    assert frustrated.emit_cue and not stable.emit_cue
    assert synthesis_text("Tôi muốn hiểu rõ hơn.", frustrated).startswith("[thở dài]")
    assert synthesis_text("Tôi muốn hiểu rõ hơn.", stable) == "Tôi muốn hiểu rõ hơn."
    assert initial.history == []
    assert VoiceEmotion.from_persona({"initial_emotion": "anxious"}).current_emotion == "anxious"
    assert VoiceEmotion.from_persona({"initial_emotion": "arbitrary"}).current_emotion == "neutral"


def test_customer_proposal_cannot_override_concerns_or_acceptance_rules():
    proposal = EmotionProposal(emotion="happy", reason="Đã làm rõ nhu cầu.")
    interested = VoiceEmotion(current_emotion="interested", positive_turns=3)
    assert react_to_customer(interested, proposal, accepted=True, unresolved=True) == interested
    happy = react_to_customer(interested, proposal, accepted=False, unresolved=False)
    assert happy.current_emotion == "happy"
    assert synthesis_text("[thở dài] Vậy thì tôi hiểu rồi.", happy) == "[cười] Vậy thì tôi hiểu rồi."
    assert react_to_customer(interested, None, accepted=True, unresolved=False).current_emotion == "satisfied"


def test_repeated_sourced_policy_conflict_leads_to_skepticism():
    conflict = PolicyConflict(policy_id="POL", advisor_quote="Áp dụng suốt đời", source_quote="Chỉ trong ba năm")
    analysis = VoiceTurnAnalysis(policy_conflict=conflict)
    baseline = state()
    once = react_to_advisor(VoiceEmotion(), baseline, baseline, analysis)
    twice = react_to_advisor(once, baseline, baseline, analysis)
    assert once.current_emotion == "neutral"
    assert twice.current_emotion == "skeptical"
    assert "chính sách" in twice.reason


@pytest.mark.asyncio
async def test_stream_cancellation_keeps_next_speaker_independent():
    import asyncio

    pytest.importorskip("av", reason="PyAV is only installed with the local voice extras")

    class Model:
        voices = []

        def infer_stream(self, text, voice):
            self.voices.append(voice)
            for _ in range(4):
                yield np.zeros(4800, dtype=np.float32)

    async def failed_fallback(*args, **kwargs):
        pytest.fail("Working inference should not use fallback")

    speech = EmotionalSpeech(failed_fallback)
    speech.model = Model()
    cancellation = asyncio.Event()
    male = speech.stream("Xin chào.", select_speaker({"gender": "male"}), VoiceEmotion(), cancellation)
    assert await anext(male)
    cancellation.set()
    assert [chunk async for chunk in male] == []
    female = speech.stream(
        "Xin chào.", select_speaker({"gender": "female"}), VoiceEmotion(), asyncio.Event(),
    )
    assert [chunk async for chunk in female]
    assert speech.model.voices == ["Minh Quân", "Đoan Trang"]
