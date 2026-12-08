"""Run practice calls in phrase-sized turns on the application host."""

import asyncio
import logging
from contextlib import aclosing
from dataclasses import dataclass, field
from uuid import uuid4

from backend.app.agents.roleplay.graph import RoleplaySessionConflictError
from backend.app.agents.roleplay.voice_emotion import VoiceEmotion
from backend.app.agents.roleplay.voice_selector import DEFAULT_SPEAKER, Speaker, select_speaker
from backend.app.services.emotional_speech import EmotionalSpeech
from backend.app.services.local_voice_models import ACCENTS
from backend.app.services.practice import PracticeSessionView
from backend.app.services.realtime_roleplay import Call, RealtimeError, RealtimeRoleplayService

logger = logging.getLogger(__name__)


@dataclass
class SpeechRequest:
    text: str
    emotion: VoiceEmotion
    id: str = field(default_factory=lambda: uuid4().hex)
    cancelled: asyncio.Event = field(default_factory=asyncio.Event)
    claimed: bool = False


@dataclass
class LocalCall(Call):
    view: PracticeSessionView | None = None
    accent_votes: list[dict[str, float]] = field(default_factory=list)
    accent: str = "unknown"
    recognized: str = ""
    speaker: Speaker = DEFAULT_SPEAKER
    speech: SpeechRequest | None = None

    def add_accent_vote(self, scores):
        if scores is None:
            return
        ranked = sorted(ACCENTS, key=scores.__getitem__, reverse=True)
        if scores[ranked[0]] < 0.78 or scores[ranked[0]] - scores[ranked[1]] < 0.35:
            return
        self.accent_votes = [*self.accent_votes[-4:], scores]
        winner = max(ACCENTS, key=lambda label: sum(scores[label] for scores in self.accent_votes))
        votes = sum(max(scores, key=scores.__getitem__) == winner for scores in self.accent_votes)
        required = 2 if self.accent == "unknown" else 4
        if votes >= required and votes > len(self.accent_votes) / 2:
            self.accent = winner

    def snapshot(self):
        snapshot = super().snapshot()
        if self.view is not None:
            snapshot.update(
                messages=[item.model_dump(mode="json") for item in self.view.messages],
                termination_status=self.view.termination_status,
                conversation_stage=self.view.conversation_stage,
                pending_customer_reply=self.view.pending_customer_reply,
            )
        return {**snapshot, "accent": self.accent, "recognized": self.recognized}


class LocalRoleplayCallService(RealtimeRoleplayService):
    def __init__(self, practice, settings, models, *, speech=None):
        super().__init__(practice, settings)
        self.models = models
        self.speech = speech or EmotionalSpeech(
            models.speak, use_vieneu=settings.local_voice_tts == "vieneu", threads=settings.local_voice_tts_threads,
        )

    def warm_speech(self):
        self.speech.start()

    async def availability(self, session_id, advisor_id):
        await self.practice.advisor_session(session_id, advisor_id)
        reason = await self.models.unavailable_reason()
        return {"available": reason is None, "message": reason, "transport": "local"}

    async def start(self, session_id, advisor_id, offer=None):
        if offer is not None:
            raise RealtimeError("validation_error", "Hãy tải lại trang để mở cuộc gọi cục bộ.")
        availability = await self.availability(session_id, advisor_id)
        if not availability["available"]:
            raise RealtimeError("voice_not_configured", availability["message"])
        if advisor_id in self.calls:
            raise RealtimeError("session_busy", "Bạn đang có một cuộc gọi luyện tập.")
        call = LocalCall(session_id, advisor_id, model=self.settings.local_voice_dialogue_model)
        self.calls[advisor_id] = call
        try:
            state, _ = await self.practice.open_realtime(session_id, advisor_id, call.id)
        except BaseException:
            self.calls.pop(advisor_id, None)
            raise
        call.turns = state.turn_count
        call.speaker = select_speaker(state.persona)
        call.incomplete = state.realtime_transcript_incomplete
        call.status = "listening"
        call.watchdog = asyncio.create_task(self._expire(call))
        return {"call_id": call.id, "model": call.model}

    async def turn(self, call, audio):
        if call.lock.locked() or call.stopping or call.closed.is_set():
            raise RealtimeError("session_busy", "Hệ thống đang xử lý lượt gọi trước.")
        async with call.lock:
            await self.interrupt(call)
            call.status = "thinking"
            call.error = ""
            call.recognized = ""
            call.publish()
            try:
                transcript, scores = await self.models.recognize(audio)
                call.recognized = transcript[:4000]
                call.publish()
                call.add_accent_vote(scores)
                view, emotion = await self.practice.local_voice_turn(call.session_id, call.id, call.recognized)
                call.view = view
                call.turns = view.turn_count
                call.recognized = ""
                call.publish()
                reply = view.messages[-1] if view.messages else None
                if reply is not None and reply.role == "customer" and not call.stopping:
                    call.speech = SpeechRequest(reply.content, emotion)
                return {**call.snapshot(), "status": "listening", "speech_id": call.speech.id if call.speech else None}
            except (RealtimeError, RoleplaySessionConflictError):
                raise
            except Exception as exc:
                logger.warning("Local practice call turn failed type=%s", type(exc).__name__)
                if call.recognized:
                    saved = await self.practice.advisor_session(call.session_id, call.advisor_id)
                    if saved.turn_count > call.turns:
                        call.view = saved
                        call.turns = saved.turn_count
                        call.recognized = ""
                        call.error = "Đã lưu lời bạn nói. Hãy kết thúc cuộc gọi để thử tạo lại lời khách."
                        return {**call.snapshot(), "status": "listening", "speech_id": None}
                raise RealtimeError(
                    "voice_failed", "Chưa xử lý được lượt nói. Hãy thử lại hoặc kết thúc cuộc gọi."
                ) from exc
            finally:
                call.status = "listening"
                call.publish()

    async def interrupt(self, call):
        if call.speech:
            call.speech.cancelled.set()
            call.speech = None

    def take_speech(self, call, speech_id):
        speech = call.speech
        if not speech or speech.id != speech_id or speech.claimed or call.stopping:
            raise LookupError("Speech is no longer available")
        speech.claimed = True
        return speech

    async def speech_stream(self, call, speech):
        try:
            audio = self.speech.stream(speech.text, call.speaker, speech.emotion, speech.cancelled)
            async with aclosing(audio) as stream:
                async for packet in stream:
                    yield packet
        except Exception as exc:
            logger.warning("Local practice audio stream failed type=%s", type(exc).__name__)
            if not speech.cancelled.is_set():
                call.error = "Chưa phát được giọng khách AI. Bạn có thể đọc lời khách trong bản chép."
                call.publish()
        finally:
            if call.speech is speech:
                call.speech = None

    async def stop(self, call, *, disconnected=False):
        async with call.stop_lock:
            if call.closed.is_set():
                return call.snapshot()
            call.stopping = True
            await self.interrupt(call)
            try:
                async with call.lock:
                    state = await self.practice.record_realtime(call.session_id, call_id=call.id, close=True)
                    call.view = PracticeSessionView.model_validate(state.advisor_visible_context())
                    call.turns = state.turn_count
                    call.recognized = ""
            except BaseException:
                call.stopping = False
                raise
            self.calls.pop(call.advisor_id, None)
            if call.watchdog and call.watchdog is not asyncio.current_task():
                call.watchdog.cancel()
            call.status = "disconnected" if disconnected else "ended"
            call.closed.set()
            call.publish()
            return call.snapshot()
