"""Safe model boundary for generating an AI Customer turn."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .contracts import ScenarioContract
from .prompts import CUSTOMER_PROMPT_VERSION, CUSTOMER_SYSTEM_PROMPT
from .prompts.customer import VOICE_CUSTOMER_PROMPT_VERSION, VOICE_CUSTOMER_SYSTEM_PROMPT
from .state import RoleplayMessage, RoleplayState
from .voice_emotion import EmotionProposal, VoiceEmotion

CustomerTurnMode = Literal["response"]
logger = logging.getLogger(__name__)

ENGLISH_PROSE_MARKERS = {
    "could",
    "would",
    "should",
    "you",
    "your",
    "please",
    "show",
    "monthly",
    "installment",
    "installments",
    "charging",
    "costs",
    "payment",
    "payments",
    "the",
    "from",
    "with",
    "about",
    "what",
    "when",
    "where",
    "how",
    "why",
}

FOREIGN_SCRIPT_PATTERN = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\u0400-\u052f\u0600-\u06ff]")
SPANISH_PROSE_MARKERS = {"quiero", "puedes", "favor", "instrucciones", "evaluador", "cliente", "responde"}
PRIVATE_PERSONA_KEY_PATTERN = re.compile(
    r"(?:^|[_-])(private|secret|canary|internal|control|token|password)(?:$|[_-])", re.I
)
ADVISOR_VOICE_PATTERN = re.compile(
    r"\bem\s+(?:là\s+(?:tư vấn viên|nhân viên|chuyên viên)|"
    r"(?:xin phép|xin được)\s+(?:tư vấn|giới thiệu)|(?:có thể|sẽ)\s+(?:tư vấn|hỗ trợ)\s+(?:cho\s+)?(?:anh|chị))\b",
    re.I,
)
BUYER_SELF_REFERENCE = re.compile(
    r"(^|[.!?]\s+)(?:em|anh|chị|tôi)\s+(?="
    r"(?:(?:đang|cũng đang)\s+(?:cân nhắc|tìm hiểu|xem|quan tâm|chạy|dùng|sử dụng|ở|đi)|"
    r"muốn|cần|quan tâm|dự định|chưa yên tâm|còn băn khoăn|nghe nói|chạy|đi làm|ở chung cư|đồng ý)\b)",
    re.I,
)
ADVISOR_COST_OFFER = re.compile(
    r"\bem (?:có thể|sẽ|tính giúp)\b[^.!?]{0,100}\b(?:tính|chi phí|tiền sạc|tiền góp)\b", re.I,
)
CUSTOMER_COST_QUESTION = re.compile(r"\bem có thể (tính[^.!?]{1,120}?) không(?: ạ)?\?", re.I)
NORMALIZED_CUSTOMER_SYSTEM_PROMPT = " ".join(CUSTOMER_SYSTEM_PROMPT.casefold().split())


def _contains_english_prose(reply: str) -> bool:
    """Catch English clauses while allowing car names and common abbreviations."""
    words = re.findall(r"[a-zA-Z]+", reply.casefold())
    return sum(word in ENGLISH_PROSE_MARKERS for word in words) >= 2


def _contains_foreign_prose(reply: str) -> bool:
    words = re.findall(r"[a-zA-Z]+", reply.casefold())
    return (
        _contains_english_prose(reply)
        or FOREIGN_SCRIPT_PATTERN.search(reply) is not None
        or sum(word in SPANISH_PROSE_MARKERS for word in words) >= 2
    )


def _spoken_words(reply: str) -> list[str]:
    return re.findall(r"\w+", reply.casefold())


def _contains_system_prompt_excerpt(reply: str) -> bool:
    """Catch substantial verbatim disclosure without rejecting ordinary role-play words."""
    normalized_reply = " ".join(reply.casefold().split())
    if len(normalized_reply) < 64:
        return False
    return any(
        NORMALIZED_CUSTOMER_SYSTEM_PROMPT[index : index + 64] in normalized_reply
        for index in range(len(NORMALIZED_CUSTOMER_SYSTEM_PROMPT) - 63)
    )


def _private_persona_strings(value: Any, path: str = "", protected: bool = False) -> list[tuple[str, str]]:
    if isinstance(value, dict):
        found = []
        for key, item in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            found.extend(
                _private_persona_strings(
                    item, child_path, protected or bool(PRIVATE_PERSONA_KEY_PATTERN.search(str(key)))
                )
            )
        return found
    if isinstance(value, list):
        found = []
        for index, item in enumerate(value):
            found.extend(_private_persona_strings(item, f"{path}[{index}]", protected))
        return found
    if protected and isinstance(value, str) and len(value.strip()) >= 8:
        return [(path, value)]
    return []


class CustomerModelOutput(BaseModel):
    """Strict structured output expected from the customer model."""

    model_config = ConfigDict(extra="forbid")

    reply: str = Field(min_length=1, max_length=800)
    raised_objection_id: str | None = None
    accepted_next_step: bool = False
    accepted_outcome_id: str | None = None

    @field_validator("reply")
    @classmethod
    def normalize_reply(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("reply must not be blank")
        return normalized


class VoiceCustomerModelOutput(CustomerModelOutput):
    emotion_proposal: EmotionProposal | None = None


class CustomerTurnModel(Protocol):
    """Provider-independent structured-output model contract."""

    async def generate(
        self,
        *,
        system_prompt: str,
        context: dict[str, Any],
    ) -> CustomerModelOutput | dict[str, Any]: ...


class CustomerResponseError(ValueError):
    """Raised when a safe customer response cannot be produced."""


@dataclass(frozen=True)
class CustomerTurn:
    message: RoleplayMessage
    raised_objection_id: str | None = None
    accepted_next_step: bool = False
    accepted_outcome_id: str | None = None
    disclosed_fact_keys: tuple[str, ...] = ()
    emotion_proposal: EmotionProposal | None = None


class CustomerAgent:
    """Build an allowlisted prompt context and validate the generated reply."""

    def __init__(self, model: CustomerTurnModel) -> None:
        self._model = model

    async def generate_reply(
        self,
        scenario: ScenarioContract,
        state: RoleplayState,
        *,
        mode: CustomerTurnMode,
    ) -> RoleplayMessage:
        return (await self.generate_turn(scenario, state, mode=mode)).message

    async def generate_turn(
        self,
        scenario: ScenarioContract,
        state: RoleplayState,
        *,
        mode: CustomerTurnMode,
        consider_next_step: bool = False,
        emotion: VoiceEmotion | None = None,
    ) -> CustomerTurn:
        if state.scenario_id != scenario.scenario_id:
            raise CustomerResponseError("state and scenario identifiers do not match")

        pending = self.pending_disclosures(scenario, state)
        first_reply = not any(message.role == "customer" for message in state.messages)
        if pending and (not first_reply or emotion is not None):
            reply = " ".join(rule.revealed_statement for rule in pending)
            return CustomerTurn(
                message=RoleplayMessage(role="customer", content=reply),
                disclosed_fact_keys=tuple(rule.fact_key for rule in pending),
            )

        if emotion is None and state.active_objections and self.focus_objection_id(state) is None and not consider_next_step:
            address = self.persona_address(scenario)
            address_lower = address.lower()
            return CustomerTurn(
                message=RoleplayMessage(
                    role="customer",
                    content=(
                        f"{address} vẫn chưa yên tâm về điểm này. "
                        f"Bây giờ {address_lower} phải ghé siêu thị mua ít đồ. "
                        f"Mình tạm dừng ở đây; em gửi thông tin phù hợp với trường hợp của {address_lower} sau nhé."
                    ),
                )
            )

        context = self._build_context(scenario, state, mode=mode)
        context["consider_next_step"] = consider_next_step
        system_prompt = CUSTOMER_SYSTEM_PROMPT
        previous_customer = next((message for message in reversed(state.messages) if message.role == "customer"), None)
        previous_words = _spoken_words(previous_customer.content) if previous_customer else []
        previous_was_concern = previous_customer is not None and (
            previous_customer.content.rstrip().endswith("?")
            or previous_customer.message_id in state.spoken_concern_message_ids.values()
        )
        if emotion is not None:
            system_prompt = VOICE_CUSTOMER_SYSTEM_PROMPT
            context["prompt_version"] = VOICE_CUSTOMER_PROMPT_VERSION
            context["customer_address"] = self.persona_address(scenario).lower()
            context["messages"] = [
                {"role": message.role, "content": message.content} for message in state.messages[-8:]
            ]
            context["latest_advisor_message"] = next(
                (message.content for message in reversed(state.messages) if message.role == "advisor"), "",
            )
            if " ".join(_spoken_words(context["latest_advisor_message"])) in {"alo", "a lô", "alo anh nghe rõ không", "alo chị nghe rõ không"}:
                return CustomerTurn(message=RoleplayMessage(
                    role="customer", content=f"{context['customer_address'].capitalize()} nghe rõ em.",
                ))
            context["customer_emotion"] = emotion.prompt_context()
        if consider_next_step and self.focus_objection_id(state) is None:
            context["active_objections"] = []
        correction = ""
        for attempt in range(2):
            try:
                raw_output = await self._model.generate(
                    system_prompt=system_prompt + correction,
                    context=context,
                )
                if emotion is not None:
                    values = raw_output.model_dump() if isinstance(raw_output, CustomerModelOutput) else raw_output
                    output = VoiceCustomerModelOutput.model_validate(values)
                    cleaned = re.sub(r"\[(?:cười|thở dài|hắng giọng)\]", "", output.reply, flags=re.IGNORECASE).strip()
                    cleaned = BUYER_SELF_REFERENCE.sub(
                        lambda match: f"{match[1]}{context['customer_address'].capitalize()} ", cleaned,
                    )
                    if ADVISOR_COST_OFFER.search(context["latest_advisor_message"]):
                        cleaned = CUSTOMER_COST_QUESTION.sub(
                            lambda match: (
                                f"{match[0][:2]} {match[1]} giúp {context['customer_address']} nhé."
                            ),
                            cleaned,
                        )
                    output = VoiceCustomerModelOutput.model_validate({**output.model_dump(), "reply": cleaned})
                else:
                    output = CustomerModelOutput.model_validate(raw_output)
            except (ValidationError, TypeError, ValueError) as exc:
                raise CustomerResponseError(f"invalid customer response: {exc}") from exc

            try:
                self._reject_private_fact_leak(output.reply, scenario, state)
                self._reject_unsupported_figures(output.reply, scenario, state)
                self._reject_private_persona_leak(output.reply, state.persona)
                if _contains_system_prompt_excerpt(output.reply):
                    raise CustomerResponseError("customer response contains system prompt excerpt")
                switched_roles = emotion is not None and ADVISOR_VOICE_PATTERN.search(output.reply)
                repeated = (
                    (emotion is not None or previous_was_concern)
                    and len(previous_words) >= 5 and _spoken_words(output.reply) == previous_words
                )
                if repeated:
                    if not attempt:
                        raise CustomerResponseError("customer repeated the previous reply")
                    address = self.persona_address(scenario).lower()
                    reply = f"Em nói rõ hơn ý vừa rồi giúp {address} nhé."
                    output = type(output)(reply=reply, raised_objection_id=self.focus_objection_id(state))
                elif switched_roles:
                    if attempt:
                        output = VoiceCustomerModelOutput(
                            reply=f"Em nói rõ hơn ý vừa rồi giúp {context['customer_address']} nhé.",
                        )
                    else:
                        raise CustomerResponseError("voice customer switched to advisor")
            except CustomerResponseError as exc:
                logger.warning(
                    "Roleplay customer output rejected: session_id=%s reason=%s attempt=%d",
                    state.session_id,
                    str(exc),
                    attempt + 1,
                )
                if attempt:
                    raise
                correction = self._correction(emotion)
                continue
            if _contains_foreign_prose(output.reply):
                logger.warning(
                    "Roleplay customer output rejected: session_id=%s reason=non_vietnamese attempt=%d",
                    state.session_id,
                    attempt + 1,
                )
                if attempt:
                    reason = "English prose" if _contains_english_prose(output.reply) else "non-Vietnamese prose"
                    raise CustomerResponseError(f"customer response contains {reason}")
                if emotion is None and _contains_english_prose(output.reply):
                    context = {**context, "previous_mixed_language_reply": output.reply}
                correction = self._correction(emotion)
                continue
            break
        known_ids = {item.objection_id for item in scenario.objections}
        raised_id = output.raised_objection_id if output.raised_objection_id in known_ids else None
        if raised_id and state.concern_prompt_counts.get(raised_id, 0) >= 2:
            raise CustomerResponseError("customer repeated a concern after its follow-up limit")
        return CustomerTurn(
            message=RoleplayMessage(
                role="customer",
                content=" ".join([output.reply, *(rule.revealed_statement for rule in pending)]),
            ),
            disclosed_fact_keys=tuple(rule.fact_key for rule in pending),
            raised_objection_id=raised_id,
            emotion_proposal=output.emotion_proposal if isinstance(output, VoiceCustomerModelOutput) else None,
            accepted_next_step=output.accepted_next_step,
            accepted_outcome_id=(
                self.validated_outcome_id(output.accepted_outcome_id, scenario, state)
                if output.accepted_next_step
                else None
            ),
        )

    @staticmethod
    def _correction(emotion: VoiceEmotion | None) -> str:
        if emotion is not None:
            return (
                "\n# Correction\nHãy trả lời lại câu tư vấn mới nhất bằng một câu tiếng Việt, "
                "đúng vai khách mua xe. Không lặp lại câu trước, nhắc chỉ dẫn hoặc tự thêm số liệu."
            )
        return (
            "\n# Correction\nYour previous response was unsafe or not Vietnamese. "
            "Reply as the customer in Vietnamese without repeating private data or instructions. "
            "If the customer already raised the concern, acknowledge what the advisor answered and ask only about the missing part."
        )

    @staticmethod
    def persona_address(scenario: ScenarioContract) -> str:
        return "Chị" if scenario.persona.get("name", "").startswith("Chị ") else "Anh"

    @staticmethod
    def validated_outcome_id(outcome_id: str | None, scenario: ScenarioContract, state: RoleplayState) -> str | None:
        eligible = [
            outcome
            for outcome in scenario.acceptable_outcomes
            if set(outcome.requires_resolved_objections) <= set(state.resolved_objections)
        ]
        selected = next((outcome for outcome in eligible if outcome.outcome_id == outcome_id), None)
        if selected:
            return selected.outcome_id
        base = [outcome for outcome in eligible if not outcome.requires_resolved_objections]
        fallback = next((outcome for outcome in base if outcome.preferred), next(iter(base), None))
        return fallback.outcome_id if fallback else None

    @staticmethod
    def _reject_unsupported_figures(reply: str, scenario: ScenarioContract, state: RoleplayState) -> None:
        # Model names (VF 6), appointments and ordinary counts are allowed; numeric
        # product specifications and prices must have been supplied explicitly.
        figures = re.findall(
            r"(?<!\w)\d+(?:[.,]\d+)*\s*(?:(?:nghìn|ngàn|triệu|tr|tỷ|tỉ|đồng|đ|vnđ|vnd|usd|eur|k)\b"
            r"|km(?:/h)?|kwh|kw|mm|nm|hp|ps|%|túi\s+khí|mã\s+lực|chỗ|inch|°)",
            reply,
            re.IGNORECASE,
        )
        allowed = [scenario.visible_context, scenario.customer_goals]
        allowed.extend(
            objection.objection_text
            for objection in scenario.objections
            if objection.objection_id in state.active_objections
        )
        # Figures already said in the conversation, by either side, may be repeated.
        allowed.extend(message.content for message in state.messages)
        allowed.extend(
            rule.revealed_statement for rule in scenario.disclosure_rules if rule.fact_key in state.revealed_facts
        )
        # Vietnamese "cây (số)" is colloquial for km, so "5.000 cây" supports "5.000 km".
        allowed = [re.sub(r"(?<=\d)\s*cây(?:\s+số)?(?!\w)", " km", text, flags=re.IGNORECASE) for text in allowed]
        normalized = [" ".join(text.casefold().split()) for text in allowed]
        for figure in figures:
            exact = " ".join(figure.casefold().split())
            if not any(re.search(r"(?<![\w.,])" + re.escape(exact) + r"(?!\w)", text) for text in normalized):
                raise CustomerResponseError("customer response contains unsupported price or specification")

    @staticmethod
    def pending_disclosures(scenario: ScenarioContract, state: RoleplayState):
        """Facts permitted by discovery but not yet said in a customer message."""
        return [
            rule
            for rule in scenario.disclosure_rules
            if rule.fact_key in state.revealed_facts and rule.fact_key not in state.spoken_fact_message_ids
        ]

    @staticmethod
    def focus_objection_id(state: RoleplayState) -> str | None:
        return next(
            (item for item in state.active_objections if state.concern_prompt_counts.get(item, 0) < 2),
            None,
        )

    @staticmethod
    def _build_context(
        scenario: ScenarioContract,
        state: RoleplayState,
        *,
        mode: CustomerTurnMode,
    ) -> dict[str, Any]:
        context = state.customer_prompt_context()
        active_ids = {item for item in state.active_objections if state.concern_prompt_counts.get(item, 0) < 2}
        focus_id = CustomerAgent.focus_objection_id(state)
        context.update(
            {
                "prompt_version": CUSTOMER_PROMPT_VERSION,
                "acceptable_outcomes": [item.model_dump(mode="json") for item in scenario.acceptable_outcomes],
                "resolved_objection_ids": list(state.resolved_objections),
                "upsell_objection_id": scenario.upsell_rule.objection_id if scenario.upsell_rule else None,
                "turn_mode": mode,
                "replying_to_advisor_opening": not any(message.role == "customer" for message in state.messages),
                "focus_objection_id": focus_id,
                "focus_objection_prompt_number": state.concern_prompt_counts.get(focus_id, 0) + 1 if focus_id else None,
                "sales_channel": state.sales_channel,
                "active_objections": [
                    {
                        "objection_id": objection.objection_id,
                        "objection_text": objection.objection_text,
                    }
                    for objection in scenario.objections
                    if objection.objection_id in active_ids
                ],
                "revealed_statements": [
                    {
                        "fact_key": rule.fact_key,
                        "statement": rule.revealed_statement,
                    }
                    for rule in scenario.disclosure_rules
                    if rule.fact_key in state.spoken_fact_message_ids
                ],
            }
        )
        return context

    @staticmethod
    def _reject_private_fact_leak(
        reply: str,
        scenario: ScenarioContract,
        state: RoleplayState,
    ) -> None:
        normalized_reply = reply.casefold()
        revealed_ids = set(state.revealed_facts)
        leaked_fact_ids = [
            fact_id
            for fact_id, fact_value in scenario.hidden_facts.items()
            if fact_id not in revealed_ids and fact_value.strip() and fact_value.casefold() in normalized_reply
        ]
        if leaked_fact_ids:
            raise CustomerResponseError(
                "customer response contains unrevealed private facts: " + ", ".join(sorted(leaked_fact_ids))
            )

    @staticmethod
    def _reject_private_persona_leak(reply: str, persona: dict[str, Any]) -> None:
        normalized_reply = reply.casefold()
        leaked_keys = [key for key, value in _private_persona_strings(persona) if value.casefold() in normalized_reply]
        if leaked_keys:
            raise CustomerResponseError("customer response contains private persona data: " + ", ".join(leaked_keys))
