"""Conversation-driven customer emotion, persisted with the training session."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

Emotion = Literal["neutral", "interested", "happy", "skeptical", "anxious", "frustrated", "satisfied"]


class EmotionProposal(BaseModel):
    emotion: Emotion
    reason: str = Field(min_length=1, max_length=180)


class EmotionChange(BaseModel):
    emotion: Emotion
    intensity: float = Field(ge=0, le=1)
    reason: str
    timestamp: datetime


class VoiceEmotion(BaseModel):
    current_emotion: Emotion = "neutral"
    previous_emotion: Emotion | None = None
    intensity: float = Field(default=0.25, ge=0, le=1)
    reason: str = "Bắt đầu phiên luyện tập."
    transition_timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    history: list[EmotionChange] = Field(default_factory=list)
    positive_turns: int = 0
    concern_turns: int = 0
    emit_cue: bool = False

    @classmethod
    def from_persona(cls, persona):
        supplied = persona.get("initial_emotion")
        if isinstance(supplied, str) and supplied.strip().lower() in {
            "neutral", "interested", "happy", "skeptical", "anxious", "frustrated", "satisfied",
        }:
            return cls(current_emotion=supplied.strip().lower(), reason="Tâm trạng ban đầu trong kịch bản.")
        return cls()

    def prompt_context(self):
        return {"emotion": self.current_emotion, "intensity": self.intensity, "reason": self.reason}


def react_to_advisor(emotion, before, after, analysis):
    resolved = bool(set(after.resolved_objections) - set(before.resolved_objections))
    discovered = bool(set(after.advisor_discoveries) - set(before.advisor_discoveries))
    need_linked = bool(set(
        (link.benefit_id, link.need_fact_key) for link in after.linked_benefits
    ) - set((link.benefit_id, link.need_fact_key) for link in before.linked_benefits))
    pressure = analysis.premature_closing or (analysis.next_step_attempted and bool(after.active_objections))
    unresolved = bool(before.active_objections and after.active_objections and not resolved)
    conflict = getattr(analysis, "policy_conflict", None)
    concern = conflict is not None or pressure or analysis.off_topic or (unresolved and after.trust_level < before.trust_level)
    positive = (resolved or discovered or need_linked) and not concern
    updated = emotion.model_copy(update={
        "positive_turns": min(emotion.positive_turns + 1, 3) if positive else 0,
        "concern_turns": min(emotion.concern_turns + 1, 3) if concern else 0,
        "emit_cue": False,
    })
    if updated.concern_turns >= 3 and (pressure or analysis.off_topic):
        return _transition(updated, "frustrated", 0.65, "Liên tiếp thúc chốt hoặc đi lệch nhu cầu.")
    if updated.concern_turns >= 2 and emotion.current_emotion != "frustrated":
        if conflict is not None:
            return _transition(updated, "skeptical", 0.5, "Có điểm cần làm rõ với chính sách đang áp dụng.")
        return _transition(updated, "skeptical", 0.5, "Những băn khoăn của khách chưa được giải quyết.")
    if resolved and emotion.current_emotion in {"skeptical", "anxious", "frustrated"}:
        return _transition(updated, "neutral", 0.3, "Một phản đối đã được giải quyết.")
    if (resolved or updated.positive_turns >= 2) and emotion.current_emotion == "neutral":
        return _transition(updated, "interested", 0.5, "Tư vấn đã làm rõ nhu cầu hoặc xử lý một phản đối.")
    return updated


def react_to_customer(emotion, proposal, *, accepted, unresolved):
    if unresolved or emotion.current_emotion != "interested":
        return emotion
    if accepted:
        return _transition(emotion, "satisfied", 0.55, "Khách đồng ý bước tiếp theo theo điều kiện kịch bản.")
    if proposal and proposal.emotion == "happy" and emotion.positive_turns >= 3:
        return _transition(emotion, "happy", 0.55, "Nhiều lượt tư vấn liên tiếp phù hợp với nhu cầu.")
    return emotion


def _transition(state, emotion: Emotion, intensity: float, reason: str):
    if state.current_emotion == emotion:
        return state
    now = datetime.now(UTC)
    return state.model_copy(update={
        "current_emotion": emotion,
        "previous_emotion": state.current_emotion,
        "intensity": intensity,
        "reason": reason,
        "transition_timestamp": now,
        "emit_cue": True,
        "history": [*state.history[-14:], EmotionChange(emotion=emotion, intensity=intensity, reason=reason, timestamp=now)],
    })
