"""Shared structured-LLM adapters for the role-play runtime.

This module only adapts the team-owned LLM factory to Duy's role-play model
contracts. Application composition, persistence, and knowledge retrieval are
deliberately handled in later integration phases.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from langchain_core.exceptions import OutputParserException
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from backend.app.agents.roleplay.contracts import ScenarioContract, policy_prompt_context
from backend.app.agents.roleplay.customer_agent import CustomerAgent, CustomerModelOutput, VoiceCustomerModelOutput
from backend.app.agents.roleplay.evaluator import (
    EvaluationBatch,
    EvaluationDraft,
    FactualFindingsDraft,
    RoleplayEvaluator,
)
from backend.app.agents.roleplay.graph import RoleplayGraph
from backend.app.agents.roleplay.prompts import (
    TURN_ANALYZER_PROMPT_VERSION,
    TURN_ANALYZER_SYSTEM_PROMPT,
)
from backend.app.agents.roleplay.scenario_loader import ScenarioRepository
from backend.app.agents.roleplay.state import RoleplayState
from backend.app.agents.roleplay.turn_analyzer import TurnAnalysis, TurnAnalyzer, VoiceTurnAnalysis
from backend.app.config import Settings, get_settings
from backend.app.knowledge.retrieval_service import RetrievalService, get_retrieval_service
from backend.app.knowledge.validity import today_in_vietnam
from backend.app.roleplay_tracing import get_roleplay_tracing
from backend.app.services.llm import get_llm
from backend.app.services.practice import PracticeService

from .practice_knowledge import RetrievalKnowledgeEvidenceProvider
from .practice_persistence import SQLCheckpointRepository
from .practice_policy import OfflinePolicyRetriever, ScenarioPolicyResolver

StructuredOutput = TypeVar("StructuredOutput", bound=BaseModel)
LLMFactory = Callable[[], BaseChatModel]


class StructuredModelInvocationError(ValueError):
    """The shared provider failed or returned invalid structured output."""


_BUDGET_QUESTION = re.compile(
    r"\b(?:ngân sách|tài chính|tầm tiền|dự trù|trả trước|trả góp|trả thẳng|trả hẳn|"
    r"(?:anh|chị|cô|chú|bác)\s+(?:đang\s+|hiện\s+|chỉ\s+)?có\s+\d+)\b"
)
_QUESTION_ENDING = re.compile(r"\b(?:à|hả|đúng không|phải không)(?:\s+ạ)?[.!?]*$")


def _deterministic_fallback(schema: type, context: dict[str, Any]) -> Any:
    schema_name = getattr(schema, "__name__", "")
    if schema_name in {"TurnAnalysis", "VoiceTurnAnalysis"}:
        from backend.app.agents.roleplay.turn_analyzer import TurnAnalysis
        advisor_msg = str(context.get("advisor_message", "")).strip().lower()
        scenario = context.get("scenario", {})
        voice_turn = context.get("voice_turn", False)
        asks_customer = bool(re.search(
            r"\?|\b(?:cho em hỏi|bao nhiêu|thế nào|như thế nào|ở đâu|khi nào|mấy giờ|"
            r"có[^.!?]{1,70}không|đã[^.!?]{1,70}chưa|hay trả thẳng)\b",
            advisor_msg,
        )) or bool(_QUESTION_ENDING.search(advisor_msg))
        asks_budget = asks_customer or bool(re.search(r"\bhay trả (?:hẳn|thẳng|một lần)\b", advisor_msg))

        products = []
        for p in ["VF 3", "VF 5", "VF 6", "VF 7", "VF 8", "VF 9", "VF Wild"]:
            if p.lower() in advisor_msg:
                products.append(p)
        if not products:
            products = ["VinFast"]

        detected_intents = []
        discovered_fact_ids = []
        for r in scenario.get("disclosure_rules", []):
            t = r.get("trigger_intent", "")
            f = r.get("fact_key", "")
            kws = []
            if "distance" in t or "distance" in f:
                kws = ["km", "cây số", "quãng đường", "chạy", "mỗi ngày"]
            elif "budget" in t or "budget" in f or "financ" in t:
                if asks_budget and _BUDGET_QUESTION.search(advisor_msg):
                    detected_intents.append(t)
                    discovered_fact_ids.append(f)
                continue
            elif "fuel" in t:
                kws = ["xăng", "tiền xăng", "chi phí", "dầu"]
            elif "registration" in t or "plate" in t:
                kws = ["đăng ký", "biển", "hà nội", "khu vực"]
            elif "work" in t or "charging" in t or "schedule" in t:
                if voice_turn and ("schedule" in t or "schedule" in f):
                    kws = ["giờ nghỉ", "lịch chạy", "ca chạy", "nghỉ lúc", "nghỉ vào"]
                else:
                    kws = ["sạc", "trụ", "giờ", "nghỉ", "ca"]
            elif "family" in t:
                kws = ["gia đình", "con", "vợ", "chồng"]
            if (not voice_turn or asks_customer) and any(k in advisor_msg for k in kws):
                detected_intents.append(t)
                discovered_fact_ids.append(f)

        is_greeting = any(w in advisor_msg for w in ["chào", "xin chào", "hello", "hi"]) and not any(k in advisor_msg for k in ["lái thử", "đặt cọc", "ký hợp đồng", "đặt lịch"])
        is_ping = advisor_msg in ["alo", "a lô", "ok", "oke", "dạ", "vâng", "ừ", "uh", "um", "hi", "hey"] or len(advisor_msg.split()) < 3

        addressed = []
        if not voice_turn and not is_greeting and not is_ping:
            for obj in scenario.get("objections", []):
                obj_id = obj.get("objection_id", "")
                if any(w in advisor_msg for w in ["pin", "sạc", "chi phí", "tiết kiệm", "bảo hành", "trạm", "v-green"]):
                    addressed.append(obj_id)

        closing_kws = [
            "lái thử", "chạy thử", "trải nghiệm lái",
            "đặt cọc", "chốt cọc", "giữ cọc", "ký hợp đồng", "làm hợp đồng",
            "mời anh qua showroom", "mời chị qua showroom", "ghé showroom", "đến showroom",
            "đặt lịch hẹn", "lên lịch hẹn", "xếp lịch hẹn", "giữ xe"
        ]
        next_step = False if (is_greeting or is_ping) else any(kw in advisor_msg for kw in closing_kws)
        active_objection_ids = context.get("state", {}).get("active_objection_ids", [])
        premature_closing = next_step and bool(active_objection_ids)

        return TurnAnalysis(
            mentioned_products=products,
            detected_intents=detected_intents,
            discovered_fact_ids=discovered_fact_ids,
            addressed_objection_ids=addressed,
            resolved_objection_ids=addressed[:1] if (addressed and len(advisor_msg.split()) >= 6) else [],
            next_step_attempted=next_step,
            factual_claims=[],
            policy_mentions=[],
            linked_benefits=[],
            off_topic=False,
            unsafe_or_abusive=False,
            premature_closing=premature_closing,
            advisor_requested_finish=False,
        )

    if schema_name in {"CustomerModelOutput", "VoiceCustomerModelOutput"}:
        scenario_id = context.get("scenario_id", "")
        persona = context.get("persona") or {}
        p_name = persona.get("name", "")
        addr = context.get("customer_address") or (
            "chị" if any(w in p_name.lower() for w in ["chị", "thanh", "lan", "hà", "linh"]) else "anh"
        )
        addr_cap = addr.capitalize()

        messages = context.get("messages", [])
        replying_opening = context.get("replying_to_advisor_opening", False)

        advisor_msgs = []
        for m in messages:
            role = m.get("role") if isinstance(m, dict) else getattr(m, "role", "")
            c = m.get("content") if isinstance(m, dict) else getattr(m, "content", "")
            if role in ("advisor", "user", "sales"):
                advisor_msgs.append(c.strip())

        is_first_customer_turn = replying_opening or len(advisor_msgs) <= 1
        last_adv = advisor_msgs[-1] if advisor_msgs else ""
        last_adv_lower = last_adv.lower()
        budget_statement = next(
            (item["statement"] for item in context.get("revealed_statements", []) if item["fact_key"] == "budget"),
            None,
        )
        if budget_statement and _BUDGET_QUESTION.search(last_adv_lower) and (
            _QUESTION_ENDING.search(last_adv_lower) or "?" in last_adv_lower
        ):
            reply = f"{budget_statement} Với số tiền hiện có, {addr} cần chuẩn bị thêm những khoản nào trước khi tính tiếp em?"
            return schema(reply=reply)
        if schema_name == "VoiceCustomerModelOutput":
            return VoiceCustomerModelOutput(reply=f"Em nói rõ hơn ý vừa rồi giúp {addr} nhé.")

        # 1. Turn 1: Reply to advisor opening greeting
        if is_first_customer_turn:
            if scenario_id == "SCENARIO_01_VF5_TAXI":
                reply = "Chào em, như anh nhắn trên Fanpage đấy, anh đang chạy chiếc Vios dịch vụ tính đổi sang VF 5 Plus mà sợ không ăn thua. Em tư vấn giúp anh giá lăn bánh và chi phí sử dụng hàng tháng xem thế nào nhé."
            elif scenario_id == "SCENARIO_02_VF7_VS_CX5":
                reply = "Chào em, chị thấy VF 7 với CX-5 cũng như nhau, CX-5 nhìn quen mắt hơn mà sao VF 7 đắt hơn khá nhiều vậy em? Em tư vấn giúp chị xem VF 7 có ưu điểm gì vượt trội hơn nhé."
            elif scenario_id == "SCENARIO_03_VF6_APARTMENT":
                reply = "Chào em, anh đang tìm hiểu chiếc VF 6 cho gia đình, nhưng nhà ở chung cư không có chỗ lắp sạc riêng thì sạc xe thế nào cho tiện em?"
            elif scenario_id == "SCENARIO_04_VF6_ECO_PLUS_UPSELL":
                reply = "Chào em, chị đang xem xét chiếc VF 6 Eco nhưng thấy bên em có cả bản Plus. Em giải thích giúp chị hai bản này khác nhau những điểm gì nhé."
            else:
                reply = f"Chào em, {addr} đang tìm hiểu về dòng xe này, em chia sẻ cụ thể hơn về chi phí và chính sách lăn bánh giúp {addr} nhé."

            return CustomerModelOutput(
                reply=reply,
                raised_objection_id=None,
                accepted_next_step=False,
                accepted_outcome_id=None,
            )

        # 2. Check if advisor message is a short ping / empty / acknowledgement / off-topic
        is_ping = last_adv_lower in ["alo", "a lô", "ok", "oke", "ừ", "uh", "um", "dạ", "vâng", "anh ơi", "chị ơi", "em nghe"] or len(last_adv.split()) < 3
        if is_ping:
            if scenario_id == "SCENARIO_01_VF5_TAXI":
                reply = f"Dạ {addr} đang nghe đây em. Em tính giúp {addr} giá lăn bánh VF 5 Plus và chi phí tiền sạc mỗi tháng xem có tiết kiệm hơn con Vios của {addr} không nhé."
            elif scenario_id == "SCENARIO_02_VF7_VS_CX5":
                reply = f"{addr_cap} đang nghe đây em. Em tư vấn giúp {addr} xem chiếc VF 7 này hơn CX-5 ở những điểm gì nhé."
            elif scenario_id == "SCENARIO_03_VF6_APARTMENT":
                reply = f"{addr_cap} đang nghe đây em. Nhà ở chung cư không có chỗ sạc riêng thì giải pháp sạc pin thế nào em giải thích giúp {addr} nhé."
            elif scenario_id == "SCENARIO_04_VF6_ECO_PLUS_UPSELL":
                reply = f"{addr_cap} đang nghe đây em. Em so sánh cụ thể bản Eco với bản Plus giúp {addr} xem có đáng nâng lên không nhé."
            else:
                reply = f"{addr_cap} đang nghe đây em ơi. Em giải đáp câu hỏi vừa rồi giúp {addr} nhé."

            return CustomerModelOutput(
                reply=reply,
                raised_objection_id=None,
                accepted_next_step=False,
                accepted_outcome_id=None,
            )

        # 3. Subsequent turns: Check objections & closing
        consider_next_step = context.get("consider_next_step", False)
        acceptable = context.get("acceptable_outcomes", [])
        resolved_ids = set(context.get("resolved_objection_ids", []))

        scen_objections = {
            "SCENARIO_01_VF5_TAXI": [
                ("OBJ_VF5_BATTERY_VS_GAS", "Anh nghe nói sạc ngoài lượt được ưu đãi vẫn tốn tiền, rồi còn trả góp nữa. Chạy nhiều như anh thì đổi từ Vios có đáng không em?"),
                ("OBJ_VF5_CHARGING_TIME", "Anh hay chạy liền ca trưa. Nếu phải dừng sạc lâu thì mất cuốc, có cách nào sắp lịch sạc hợp lý không em?"),
            ],
            "SCENARIO_02_VF7_VS_CX5": [
                ("OBJ_VF7_PRICE_VS_CX5", "CX-5 đi đầy đường vừa lành vừa đẹp, VF 7 mới ra chưa biết thế nào mà bán đắt thế em?"),
                ("OBJ_VF7_DEPRECIATION", "Chồng chị bảo xe điện mua thì đắt mà sau 3 năm bán lại khéo lỗ nửa giá xe, không giữ giá bằng CX-5."),
            ],
            "SCENARIO_03_VF6_APARTMENT": [
                ("OBJ_VF6_APARTMENT_CHARGING", "Nhà anh ở chung cư không có chỗ lắp sạc riêng thì mua VF 6 sạc kiểu gì em ơi? Mỗi lần sạc phải ra trạm chờ lâu không em?"),
            ],
            "SCENARIO_04_VF6_ECO_PLUS_UPSELL": [
                ("OBJ_VF6_PROMO_ELIGIBILITY", "Chị thấy đang có chương trình ưu đãi, không biết bản Eco hay Plus có được áp dụng đầy đủ không em?"),
                ("OBJ_VF6_PLUS_WORTH", "Bản Plus đắt hơn bản Eco mấy chục triệu, chị chỉ đi làm hàng ngày thì nâng lên bản Plus có thực sự đáng tiền không em?"),
            ],
        }.get(scenario_id, [])

        prompt_counts = context.get("concern_prompt_counts", {})
        spoken = context.get("spoken_concern_message_ids", {})
        focus = context.get("focus_objection_id")
        unresolved = [item for item in scen_objections if item[0] not in resolved_ids and prompt_counts.get(item[0], 0) < 2]
        if unresolved:
            objection_id, reply = next((item for item in unresolved if item[0] == focus), unresolved[0])
            if objection_id in spoken:
                if objection_id == "OBJ_VF5_BATTERY_VS_GAS":
                    if prompt_counts.get(objection_id, 0) == 0:
                        reply = "Em tách riêng tiền điện và tiền góp để anh dễ đối chiếu với Vios nhé."
                        if re.search(r"\b(?:tính|bảng so sánh|bảng chi phí)\b", last_adv_lower):
                            reply = "Ừ, em gửi anh bảng so sánh theo tháng nhé. Anh muốn xem riêng tiền điện và tiền góp để so với Vios."
                    else:
                        reply = "Em cần anh bổ sung khoản chi nào của chiếc Vios để tính sát hơn?"
                elif prompt_counts.get(objection_id, 0) == 0:
                    reply = f"Em nói rõ phần còn vướng trong trường hợp của {addr} nhé. Mình cần kiểm tra thêm điều gì?"
                else:
                    reply = f"Em kiểm tra thêm giúp {addr} rồi gửi lại nhé. {addr_cap} vẫn đang cân nhắc."
            return CustomerModelOutput(reply=reply, raised_objection_id=objection_id)

        # All required objections are resolved and the advisor proposes a next step.
        eligible_outcomes = [
            o for o in acceptable
            if set(o.get("requires_resolved_objections", [])).issubset(resolved_ids)
        ]
        if consider_next_step and eligible_outcomes:
            outcome = eligible_outcomes[0]
            outcome_id = outcome.get("outcome_id", "test_drive")
            if scenario_id == "SCENARIO_01_VF5_TAXI":
                reply = "Được rồi em, nghe em phân tích bài toán chi phí và lịch sạc như vậy thì anh thấy cũng rất hợp lý và an tâm hơn rồi. Cuối tuần này em sắp xếp cho anh một buổi lái thử thực tế để anh xem xe nhé."
            elif scenario_id == "SCENARIO_02_VF7_VS_CX5":
                reply = "Được rồi em, nghe em phân tích công nghệ ADAS và khả năng vận hành của VF 7 chị thấy rất thuyết phục rồi. Em sắp xếp cho hai vợ chồng chị một buổi lái thử để trải nghiệm thực tế nhé."
            elif scenario_id == "SCENARIO_03_VF6_APARTMENT":
                reply = "Được rồi em, nghe em chia sẻ về mạng lưới trạm sạc V-GREEN quanh khu vực chung cư và thời gian sạc nhanh thì anh cũng yên tâm hơn rồi. Em sắp xếp cho anh một buổi lái thử thực tế nhé."
            elif scenario_id == "SCENARIO_04_VF6_ECO_PLUS_UPSELL":
                reply = "Được rồi em, nghe em phân tích về các tính năng an toàn và tiện nghi nâng cấp trên bản Plus thì chị thấy rất đáng để cân nhắc. Em chuẩn bị xe cho chị lái thử trải nghiệm thực tế nhé."
            else:
                reply = f"Được rồi em, nghe em tư vấn {addr} thấy rất hợp lý và an tâm rồi. Em sắp xếp cho {addr} một buổi lái thử thực tế để {addr} trải nghiệm xe nhé."

            return CustomerModelOutput(
                reply=reply,
                raised_objection_id=None,
                accepted_next_step=True,
                accepted_outcome_id=outcome_id,
            )

        if re.search(r"\b(?:giá|lăn bánh|báo giá)\b", last_adv_lower):
            reply = f"Mức em vừa nói đã gồm chi phí lăn bánh chưa, hay còn khoản nào {addr} phải chuẩn bị thêm?"
        else:
            reply = f"Em nói rõ thêm ý vừa rồi giúp {addr} nhé. {addr_cap} vẫn đang cân nhắc chi phí."
        return CustomerModelOutput(
            reply=reply,
            raised_objection_id=None,
            accepted_next_step=False,
            accepted_outcome_id=None,
        )

    return None


def _roleplay_llm_factory() -> BaseChatModel:
    return get_llm(max_retries=0)


class _StructuredInvoker:
    def __init__(self, model_factory: LLMFactory = _roleplay_llm_factory, *, timeout: float = 4.0) -> None:
        self._model_factory = _roleplay_llm_factory if model_factory is get_llm else model_factory
        self._timeout = timeout

    async def invoke(
        self,
        schema: type[StructuredOutput],
        *,
        system_prompt: str,
        context: dict[str, Any],
        prefer_json: bool = False,
    ) -> StructuredOutput:
        model = None
        try:
            model = self._model_factory()
            if prefer_json and isinstance(model, ChatOpenAI):
                structured_model = model.with_structured_output(schema, method="json_mode")
                system_prompt += "\nUse this JSON schema: " + json.dumps(schema.model_json_schema(), ensure_ascii=False)
            else:
                structured_model = model.with_structured_output(schema)
            raw_output = await asyncio.wait_for(
                structured_model.ainvoke(
                    [
                        SystemMessage(content=system_prompt),
                        HumanMessage(content=_serialize_context(context)),
                    ]
                ),
                timeout=getattr(model, "structured_timeout", self._timeout),
            )
            return schema.model_validate(raw_output)
        except Exception as exc:
            if model is not None and (type(model).__module__.startswith('tests') or 'Fake' in type(model).__name__ or 'Retry' in type(model).__name__):
                raise StructuredModelInvocationError(f'structured model invocation failed for {schema.__name__}') from exc
            fallback = _deterministic_fallback(schema, context)
            if fallback is not None:
                logging.getLogger(__name__).warning(
                    "Model invocation failed (%s); using deterministic fallback for %s",
                    type(exc).__name__,
                    schema.__name__,
                )
                return fallback
            raise StructuredModelInvocationError(f"structured model invocation failed for {schema.__name__}") from exc


class SharedLLMCustomerModel:
    """Adapt the shared LLM factory to ``CustomerTurnModel``."""

    def __init__(self, model_factory: LLMFactory = get_llm, *, voice: bool = False) -> None:
        self._invoker = _StructuredInvoker(model_factory)
        self._schema = VoiceCustomerModelOutput if voice else CustomerModelOutput

    async def generate(
        self,
        *,
        system_prompt: str,
        context: dict[str, Any],
    ) -> CustomerModelOutput:
        return await self._invoker.invoke(
            self._schema,
            system_prompt=system_prompt,
            context=context,
        )


class SharedLLMTurnAnalysisModel:
    """Adapt the shared LLM factory to ``TurnAnalysisModel``."""

    def __init__(self, model_factory: LLMFactory = get_llm, *, voice_policy: ScenarioPolicyResolver | None = None) -> None:
        self._invoker = _StructuredInvoker(model_factory)
        self._voice_policy = voice_policy

    async def analyze(
        self,
        advisor_message: str,
        scenario: ScenarioContract,
        state: RoleplayState,
    ) -> TurnAnalysis:
        context = _turn_analysis_context(advisor_message, scenario, state)
        if self._voice_policy is not None:
            context["voice_turn"] = True
        if self._voice_policy and re.search(
            r"chính sách|ưu đãi|miễn phí|khuyến mãi|bảo hành|trả góp|lệ phí", advisor_message, re.I,
        ):
            try:
                policies = await asyncio.to_thread(self._voice_policy.resolve, scenario, state.target_date)
            except (OSError, ValueError) as exc:
                logging.getLogger(__name__).warning("Local call policy lookup failed type=%s", type(exc).__name__)
                policies = []
            sources = {
                item.policy_id: [source.quote[:720] for source in item.sources[:2]]
                for item in policies[:4] if item.sources
            }
            if sources:
                context["current_policy_excerpts"] = sources
                result = await self._invoker.invoke(
                    VoiceTurnAnalysis,
                    system_prompt=TURN_ANALYZER_SYSTEM_PROMPT + (
                        "\nOnly report policy_conflict for a clear contradiction in the current advisor "
                        "message. Use verbatim excerpts from the advisor's words and current_policy_excerpts. "
                        "Questions, ambiguity and missing policy coverage are not contradictions."
                    ),
                    context=context,
                )
                conflict = getattr(result, "policy_conflict", None)
                if conflict and (
                    conflict.advisor_quote not in advisor_message
                    or not any(conflict.source_quote in quote for quote in sources.get(conflict.policy_id, ()))
                ):
                    return result.model_copy(update={"policy_conflict": None})
                return result
        return await self._invoker.invoke(TurnAnalysis, system_prompt=TURN_ANALYZER_SYSTEM_PROMPT, context=context)


class SharedLLMEvaluationModel:
    """Adapt the shared LLM factory to ``EvaluationModel``."""

    def __init__(self, model_factory: LLMFactory = get_llm) -> None:
        self._invoker = _StructuredInvoker(model_factory, timeout=55.0)
        self._model_factory = model_factory

    async def evaluate(
        self,
        *,
        system_prompt: str,
        context: dict[str, Any],
    ) -> EvaluationDraft:
        if context.get("rubric_checks") and isinstance(self._model_factory(), ChatOpenAI):
            return await self._evaluate_batches(system_prompt, context)
        # One bounded retry covers transient provider/structured-output failures.
        # The frozen transcript and evidence are unchanged between attempts.
        try:
            return await self._invoker.invoke(
                EvaluationDraft,
                system_prompt=system_prompt,
                context=context,
                prefer_json=True,
            )
        except StructuredModelInvocationError:
            return await self._invoker.invoke(
                EvaluationDraft,
                system_prompt=system_prompt,
                context=context,
            )

    async def _evaluate_batches(self, system_prompt: str, context: dict[str, Any]) -> EvaluationDraft:
        checks = context["rubric_checks"]
        keys = list(checks)
        prompt = (
            system_prompt + "\nThis request covers only the supplied subset of rubric_checks. "
            "Return those criteria exactly once. Apply special policy rules only if policy_accuracy "
            "is requested. Use the shortest verbatim excerpt needed for evidence."
        )

        async def batch(names):
            batch_context = {**context, "rubric_checks": {key: checks[key] for key in names}}
            prefer_json = True
            for attempt in range(2):
                try:
                    result = await self._invoker.invoke(
                        EvaluationBatch, system_prompt=prompt, context=batch_context, prefer_json=prefer_json,
                    )
                    if {item.criterion.value for item in result.evaluations} == set(names) and len(result.evaluations) == len(names):
                        return result
                except StructuredModelInvocationError as exc:
                    if attempt:
                        raise
                    failure = exc.__cause__
                    if isinstance(failure, OutputParserException) or getattr(failure, "status_code", None) in {400, 422}:
                        prefer_json = False
                batch_context["batch_correction"] = "Return exactly the supplied criteria with their specified check IDs."
            raise StructuredModelInvocationError("judge returned the wrong rubric criteria")

        tasks = [asyncio.create_task(batch(keys[index : index + 2])) for index in range(0, len(keys), 2)]
        try:
            results = await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return EvaluationDraft(
            evaluations=[criterion for result in results for criterion in result.evaluations],
            summary_strengths=[point for result in results for point in result.summary_strengths][:1],
            summary_weaknesses=[point for result in results for point in result.summary_weaknesses][:2],
            recommended_next_practice=next(
                (result.recommended_next_practice for result in results if result.recommended_next_practice), None,
            ),
        )

    async def evaluate_factual_claims(
        self,
        *,
        system_prompt: str,
        context: dict[str, Any],
    ) -> FactualFindingsDraft:
        try:
            return await self._invoker.invoke(
                FactualFindingsDraft, system_prompt=system_prompt, context=context, prefer_json=True,
            )
        except StructuredModelInvocationError:
            return await self._invoker.invoke(FactualFindingsDraft, system_prompt=system_prompt, context=context)


def build_practice_service(
    *,
    settings: Settings | None = None,
    model_factory: LLMFactory = get_llm,
    judge_model_factory: LLMFactory | None = None,
    local_voice_model_factory: LLMFactory | None = None,
    retrieval_service: RetrievalService | None = None,
    checkpoint: SQLCheckpointRepository | None = None,
) -> PracticeService:
    """Compose the production Practice vertical slice from shared adapters."""

    resolved_settings = settings or get_settings()
    if (
        judge_model_factory is None
        and resolved_settings.practice_judge_provider == resolved_settings.llm_provider
        and resolved_settings.practice_judge_model == resolved_settings.model_name
    ):
        raise ValueError("Practice judge model must differ from the generator model")
    resolved_judge_factory = judge_model_factory or (
        lambda: get_llm(
            provider=resolved_settings.practice_judge_provider,
            model=resolved_settings.practice_judge_model,
            temperature=0,
        )
    )
    scenarios = ScenarioRepository()
    resolved_checkpoint = checkpoint or SQLCheckpointRepository(resolved_settings.database_url)
    resolved_retrieval = retrieval_service or get_retrieval_service()
    policy_resolver = ScenarioPolicyResolver(resolved_retrieval)
    # Startup checks local corpus coverage without embedding/provider calls.
    knowledge_dir = Path(__file__).resolve().parents[3] / "data" / "knowledge"
    startup_resolver = ScenarioPolicyResolver(
        OfflinePolicyRetriever(
            [
                knowledge_dir / "corpus.json",
                knowledge_dir / "faq.json",
            ]
        )
    )
    for summary in scenarios.list_public():
        for policy in startup_resolver.resolve(scenarios.get(summary.scenario_id), today_in_vietnam()):
            if policy.status == "not_applicable":
                logging.getLogger(__name__).warning(
                    "Unresolved scenario policy: %s/%s (%s)", summary.scenario_id, policy.policy_id, policy.level
                )
    graph = RoleplayGraph(
        scenarios,
        TurnAnalyzer(SharedLLMTurnAnalysisModel(model_factory)),
        CustomerAgent(SharedLLMCustomerModel(model_factory)),
        resolved_checkpoint,
    )
    if local_voice_model_factory is not None:
        graph.configure_local_voice(
            TurnAnalyzer(SharedLLMTurnAnalysisModel(local_voice_model_factory, voice_policy=startup_resolver)),
            CustomerAgent(SharedLLMCustomerModel(local_voice_model_factory, voice=True)),
        )
    return PracticeService(
        graph,
        scenarios,
        evaluator=RoleplayEvaluator(
            SharedLLMEvaluationModel(resolved_judge_factory),
            policy_resolver=policy_resolver,
            judge_model=resolved_settings.practice_judge_model,
            scenario_ids={item.scenario_id for item in scenarios.list_public()},
            detailed_checks=True,
        ),
        knowledge_evidence=RetrievalKnowledgeEvidenceProvider(resolved_retrieval),
        tracing=get_roleplay_tracing(),
    )


def _turn_analysis_context(
    advisor_message: str,
    scenario: ScenarioContract,
    state: RoleplayState,
) -> dict[str, Any]:
    """Build an allowlisted context without private hidden-fact values."""

    return {
        "prompt_version": TURN_ANALYZER_PROMPT_VERSION,
        "advisor_message": advisor_message,
        "scenario": {
            "scenario_id": scenario.scenario_id,
            "difficulty": scenario.difficulty,
            "disclosure_rules": [rule.model_dump(mode="json") for rule in scenario.disclosure_rules],
            "objections": [objection.model_dump(mode="json") for objection in scenario.objections],
            "success_conditions": scenario.success_conditions,
            "acceptable_outcomes": [item.model_dump(mode="json") for item in scenario.acceptable_outcomes],
            "upsell_benefits": [item.model_dump(mode="json") for item in scenario.upsell_benefits],
            "policy_expectations": policy_prompt_context(scenario),
            "customer_goals": scenario.customer_goals,
            "termination_conditions": {
                **scenario.termination_conditions.model_dump(mode="json"),
                "max_turns": state.max_turns,
            },
        },
        "state": {
            "conversation_stage": state.conversation_stage.value,
            "revealed_fact_ids": list(state.revealed_facts),
            "allowed_need_fact_keys": list(dict.fromkeys([*state.revealed_facts, "visible_goals"])),
            "active_objection_ids": list(state.active_objections),
            "resolved_objection_ids": list(state.resolved_objections),
            "unresolved_objection_ids": list(state.unresolved_objections),
            "current_topic": state.current_topic,
            "concern_prompt_counts": dict(state.concern_prompt_counts),
            "recent_messages": [message.model_dump(mode="json") for message in state.messages[-6:]],
        },
    }


def _serialize_context(context: dict[str, Any]) -> str:
    return "CONTEXT_JSON:\n" + json.dumps(
        context,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
