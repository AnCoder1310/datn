"""Evidence-validated LLM-as-Judge boundary for completed practice sessions."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, GetJsonSchemaHandler, ValidationError
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema

from backend.app.models.evaluation import (
    CheckVerdict,
    CriterionEvaluation,
    CriterionStatus,
    CriterionType,
    FactualClaimStatus,
    FactualFinding,
    RecommendedNextPractice,
    ReviewStatus,
    SessionEvaluationResult,
    TranscriptEvidence,
)

from .contracts import ScenarioContract, policy_prompt_context
from .prompts import EVALUATOR_PROMPT_VERSION, EVALUATOR_SYSTEM_PROMPT
from .prompts.evaluator import FACTUAL_FINDINGS_SYSTEM_PROMPT
from .rubric_checks import RUBRIC_CHECKS, rubric_context
from .scenario_loader import ScenarioRepository
from .state import RoleplayMessage, RoleplayState, TerminationStatus

if TYPE_CHECKING:
    from backend.app.integrations.practice_policy import ScenarioPolicyResolver

logger = logging.getLogger(__name__)


def _specific_agreement(quote: str, message: str) -> bool:
    # Short acknowledgements alone provide no actionable commitment.
    if "?" in quote:
        return False
    for text in (quote, message):
        if re.search(
            r"\b(?:để (?:anh |chị |tôi |mình )?(?:xem|suy nghĩ|tính|hỏi)|cần suy nghĩ|"
            r"chưa (?:quyết|chắc|hẹn)|không (?:đồng ý|chốt|xác nhận|đặt lịch|hẹn))\b",
            text, re.I,
        ):
            return False
    return bool(re.search(
        r"\b(?:đồng ý|chốt|xác nhận|đặt lịch|đặt cọc|hẹn|lái thử|gửi|ghé|tới showroom|đến showroom|"
        r"(?:sáng|trưa|chiều|tối) (?:mai|thứ|chủ nhật)|\d{1,2}\s*(?:giờ|h\d{2}))\b",
        quote, re.I,
    ))


class KnowledgeEvidence(BaseModel):
    """Approved evidence supplied by the shared knowledge layer."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    content: str = Field(min_length=1)


class EvaluationDraft(BaseModel):
    """Judge-owned fields; deterministic aggregates are intentionally excluded."""

    model_config = ConfigDict(extra="forbid")

    evaluations: list[CriterionEvaluation] = Field(min_length=5, max_length=5)
    factual_findings: list[FactualFinding] = Field(default_factory=list)
    summary_strengths: list[str] = Field(default_factory=list, max_length=1)
    summary_weaknesses: list[str] = Field(default_factory=list, max_length=2)
    recommended_next_practice: RecommendedNextPractice | None = None

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: CoreSchema, handler: GetJsonSchemaHandler) -> JsonSchemaValue:
        schema = handler(core_schema)
        criterion_schema = handler.resolve_ref_schema(schema["properties"]["evaluations"]["items"])
        criterion_schema["properties"].pop("manager_reason", None)
        criterion_schema["properties"].pop("score_basis", None)
        return schema


class EvaluationBatch(EvaluationDraft):
    """Small judge requests use the same criterion schema as the combined draft."""

    evaluations: list[CriterionEvaluation] = Field(min_length=1, max_length=2)


class FactualFindingsDraft(BaseModel):
    """A small, separately validated batch of factual findings."""

    model_config = ConfigDict(extra="forbid")

    factual_findings: list[FactualFinding] = Field(default_factory=list)


class EvaluationModel(Protocol):
    async def evaluate(
        self,
        *,
        system_prompt: str,
        context: dict[str, Any],
    ) -> EvaluationDraft | dict[str, Any]: ...

    async def evaluate_factual_claims(
        self,
        *,
        system_prompt: str,
        context: dict[str, Any],
    ) -> FactualFindingsDraft | dict[str, Any]: ...


class EvaluationError(ValueError):
    """Raised when a judge output cannot be safely accepted."""


class RoleplayEvaluator:
    def __init__(
        self,
        model: EvaluationModel,
        *,
        judge_model: str | None = None,
        scenario_ids: set[str] | None = None,
        policy_resolver: ScenarioPolicyResolver | None = None,
        detailed_checks: bool = False,
    ) -> None:
        self._policy_resolver = policy_resolver
        self._model = model
        self._judge_model = judge_model
        self._detailed_checks = detailed_checks
        self._scenario_ids = (
            scenario_ids
            if scenario_ids is not None
            else {item.scenario_id for item in ScenarioRepository().list_public()}
        )

    def register_scenario_id(self, scenario_id: str) -> None:
        self._scenario_ids.add(scenario_id)

    async def evaluate(
        self,
        scenario: ScenarioContract,
        state: RoleplayState,
        knowledge_evidence: list[KnowledgeEvidence],
    ) -> SessionEvaluationResult:
        if state.scenario_id != scenario.scenario_id:
            raise EvaluationError("state and scenario identifiers do not match")
        if state.termination_status is TerminationStatus.ACTIVE:
            raise EvaluationError("active role-play sessions cannot be evaluated")

        policies = self._policy_resolver.resolve(scenario, state.target_date) if self._policy_resolver else []
        context = {
            "prompt_version": EVALUATOR_PROMPT_VERSION,
            "scenario": scenario.model_dump(mode="json", exclude={"hidden_facts", "disclosure_rules"}),
            "final_state": state.model_dump(
                mode="json", exclude={"hidden_facts", "messages", "factual_claims", "evaluation_result", "voice_emotion"}
            ),
            "transcript": [message.model_dump(mode="json") for message in state.messages],
            "knowledge_evidence": [item.model_dump(mode="json") for item in knowledge_evidence],
        }
        context["scenario"]["policy_expectations"] = policy_prompt_context(scenario)
        context["current_policy_evidence"] = [item.model_dump(mode="json") for item in policies]
        context["rubric_checks"] = rubric_context()
        for objection in context["scenario"]["objections"]:
            objection.pop("ideal_sales_response", None)
        closing_outcome = getattr(state, "closing_outcome", None)
        context["final_state"]["closing_outcome"] = closing_outcome
        misconduct = str(state.termination_status) == "advisor_misconduct"
        # Early sessions may offer no policy evidence. Never force the judge to
        # invent transcript citations solely because the scenario lists policies.
        policy_discussed = any(
            claim.category in {"policy", "price", "promotion", "warranty"} for claim in state.factual_claims
        ) or any(
            message.role == "advisor"
            and re.search(
                r"chính sách|báo giá|giá xe|giá bán|giá lăn bánh|ưu đãi|khuyến mãi|chiết khấu|bảo hành|lãi suất|\b(?:policy|price|warranty)\b",
                message.content,
                re.I,
            )
            for message in state.messages
        )
        context["policy_assessment_required"] = bool(
            scenario.policy_expectations and policy_discussed and not misconduct
            and (not self._detailed_checks or any(item.sources for item in policies))
        )
        try:
            for attempt in range(2):
                raw_draft = await self._model.evaluate(
                    system_prompt=EVALUATOR_SYSTEM_PROMPT,
                    context=context,
                )
                draft = EvaluationDraft.model_validate(raw_draft)
                try:
                    if misconduct:
                        for evaluation in draft.evaluations:
                            if evaluation.score is not None:
                                evaluation.score = 1
                        draft.summary_weaknesses = ["Phiên luyện tập kết thúc do hành vi sai phạm của tư vấn viên."]
                    if context["policy_assessment_required"] and any(
                        item.criterion is CriterionType.POLICY_ACCURACY and item.status is not CriterionStatus.ASSESSED
                        for item in draft.evaluations
                    ):
                        raise EvaluationError("policy_accuracy must be assessed for configured policy expectations")
                    self._validate_transcript_evidence(draft, state.messages, check_scores=not self._detailed_checks)
                    if self._detailed_checks:
                        self._apply_detailed_checks(draft, state.messages, misconduct=misconduct)
                    await self._complete_factual_findings(draft, state, knowledge_evidence)
                    self._validate_factual_claim_coverage(draft, state)
                    self._validate_factual_sources(draft, state.messages, knowledge_evidence)
                    self._apply_factual_caps(draft, state)
                    break
                except EvaluationError as exc:
                    # A single correction attempt for repairable judge mistakes.
                    # The validator still rejects an invalid second draft.
                    if attempt or not (
                        str(exc).startswith("evidence quote is not exact")
                        or str(exc).startswith("evidence references unknown message_id")
                        or str(exc).startswith("policy_accuracy must be assessed")
                        or str(exc).startswith("rubric detail")
                        or str(exc).startswith(("scores 2-3 require", "score 3 requires"))
                    ):
                        raise
                    if str(exc).startswith("policy_accuracy must be assessed"):
                        context["correction_required"] = (
                            "policy_accuracy must be assessed because the advisor discussed policy/price "
                            "and the scenario has policy expectations. Return assessed with a score from 1 to 3 "
                            "and exact transcript evidence; cite the relevant advisor policy/price turn."
                        )
                        continue
                    if str(exc).startswith("rubric detail"):
                        context["correction_required"] = (
                            f"{exc}. Return the required rubric_checks with verbatim transcript evidence and concrete advice."
                        )
                        continue
                    context["correction_required"] = (
                        "Repair transcript evidence. Use exact quotes and IDs from the supplied transcript. "
                        "Scores 2-3 need advisor evidence and score 3 also needs customer evidence."
                    )
            recommendation = draft.recommended_next_practice
            if (
                recommendation
                and recommendation.type == "scenario"
                and recommendation.target_id not in self._scenario_ids
            ):
                logger.warning("Dropping unknown recommended scenario id: %s", recommendation.target_id)
                draft.recommended_next_practice = None
            assessed_scores = [
                evaluation.score
                for evaluation in draft.evaluations
                if evaluation.status is CriterionStatus.ASSESSED and evaluation.score is not None
            ]
            overall_score = sum(assessed_scores) / len(assessed_scores) if assessed_scores else None
            for evaluation in draft.evaluations:
                # Manager review metadata must never originate from the judge.
                evaluation.manager_reason = None
                evaluation.score_basis = None
                if self._detailed_checks:
                    evaluation.score_basis = (
                        "Mức 1/3 theo quy tắc xử lý sai phạm trong phiên."
                        if misconduct and evaluation.score == 1 else self._score_basis(evaluation)
                    )
            return SessionEvaluationResult(
                session_id=state.session_id,
                scenario_id=state.scenario_id,
                judge_model=self._judge_model,
                closing_outcome=closing_outcome,
                closing_outcome_label=next(
                    (item.label for item in scenario.acceptable_outcomes if item.outcome_id == closing_outcome), None
                ),
                rubric_version=EVALUATOR_PROMPT_VERSION,
                assessed_criteria_count=len(assessed_scores),
                overall_score=overall_score,
                passed=None,
                evaluations=draft.evaluations,
                factual_findings=draft.factual_findings,
                summary_strengths=draft.summary_strengths,
                summary_weaknesses=draft.summary_weaknesses,
                recommended_next_practice=draft.recommended_next_practice,
                review_status=ReviewStatus.AI_DRAFT,
            )
        except (ValidationError, TypeError, ValueError) as exc:
            if isinstance(exc, EvaluationError):
                raise
            raise EvaluationError(f"invalid evaluation output: {exc}") from exc

    async def _complete_factual_findings(
        self,
        draft: EvaluationDraft,
        state: RoleplayState,
        knowledge_evidence: list[KnowledgeEvidence],
    ) -> None:
        expected = {(claim.message_id, claim.text) for claim in state.factual_claims}
        actual = {(finding.message_id, finding.claim) for finding in draft.factual_findings}
        missing = [claim for claim in state.factual_claims if (claim.message_id, claim.text) in expected - actual]
        if not missing:
            return
        repair = getattr(self._model, "evaluate_factual_claims", None)
        if repair is None:
            raise EvaluationError("evaluation omitted recorded factual claims")

        # Small batches keep the output bounded even when turn analysis recorded
        # many claims. A failed or incomplete batch is never filled with guesses.
        for offset in range(0, len(missing), 4):
            batch = missing[offset : offset + 4]
            batch_ids = {(claim.message_id, claim.text) for claim in batch}
            messages = {claim.message_id for claim in batch}
            context = {
                "factual_claims": [claim.model_dump(mode="json") for claim in batch],
                "advisor_messages": [
                    message.model_dump(mode="json") for message in state.messages if message.message_id in messages
                ],
                "knowledge_evidence": [item.model_dump(mode="json") for item in knowledge_evidence],
            }
            for attempt in range(2):
                raw = await repair(system_prompt=FACTUAL_FINDINGS_SYSTEM_PROMPT, context=context)
                findings = FactualFindingsDraft.model_validate(raw).factual_findings
                returned_ids = {(finding.message_id, finding.claim) for finding in findings}
                if len(returned_ids) == len(findings) and returned_ids == batch_ids:
                    draft.factual_findings.extend(findings)
                    break
                if attempt:
                    raise EvaluationError("factual repair did not cover exactly the requested claims")
                context["correction_required"] = (
                    "Return one finding for each requested (message_id, claim) pair, copying both "
                    "fields exactly. Do not add, combine, or omit findings."
                )

    @staticmethod
    def _apply_detailed_checks(
        draft: EvaluationDraft, messages: list[RoleplayMessage], *, misconduct: bool,
    ) -> None:
        roles = {message.message_id: message.role for message in messages}
        positions = {message.message_id: index for index, message in enumerate(messages)}
        contents = {message.message_id: message.content for message in messages}
        criteria = {item.criterion: item for item in draft.evaluations}
        if set(criteria) != set(RUBRIC_CHECKS):
            raise EvaluationError("rubric detail requires each of the five criteria exactly once")
        draft.evaluations = [criteria[criterion] for criterion in RUBRIC_CHECKS]
        corrected = []
        for item in draft.evaluations:
            expected = RUBRIC_CHECKS[item.criterion]
            checks = {check.check_id: check for check in item.checks}
            if len(item.checks) != len(expected) or set(checks) != {key for key, _, _ in expected}:
                raise EvaluationError(f"rubric detail missing or duplicate checks for {item.criterion.value}")
            item.checks = [checks[key] for key, _, _ in expected]
            for (key, label, _), check in zip(expected, item.checks, strict=True):
                check.label = label
                if check.verdict in {CheckVerdict.MET, CheckVerdict.MISSED} and not check.evidence:
                    raise EvaluationError(f"rubric detail requires evidence for {key}")

            opportunity, professional, adapted = item.checks
            for check in (professional, adapted):
                cited_roles = {roles[evidence.message_id] for evidence in check.evidence}
                if check.verdict == CheckVerdict.MET and (
                    "advisor" not in cited_roles or (check is adapted and "customer" not in cited_roles)
                ):
                    raise EvaluationError(f"rubric detail lacks the correct speakers for {check.check_id}")
            if adapted.verdict == CheckVerdict.MET and professional.verdict == CheckVerdict.MET and not misconduct:
                advisors = [entry for entry in adapted.evidence if roles[entry.message_id] == "advisor"]
                customers = [entry for entry in adapted.evidence if roles[entry.message_id] == "customer"]
                closing = item.criterion == CriterionType.CLOSING_NEXT_STEP
                if closing:
                    ordered = any(
                        positions[advisor.message_id] < positions[customer.message_id]
                        and _specific_agreement(customer.quote, contents[customer.message_id])
                        for advisor in advisors for customer in customers
                    )
                    reason = "Trích dẫn chưa cho thấy khách xác nhận cụ thể sau khi tư vấn viên đề xuất."
                    suggestion = "Nhắc lại đúng bước đã đề xuất, nêu mốc thời gian hoặc đầu việc rồi hỏi khách có xác nhận không."
                else:
                    ordered = any(
                        positions[customer.message_id] < positions[advisor.message_id]
                        for advisor in advisors for customer in customers
                    )
                    reason = "Trích dẫn chưa cho thấy tư vấn viên dùng thông tin khách đã nói để điều chỉnh câu trả lời."
                    suggestion = "Xác nhận một chi tiết khách vừa chia sẻ rồi giải thích chi tiết đó thay đổi đề xuất của bạn thế nào."
                if not ordered:
                    adapted.verdict = CheckVerdict.UNCLEAR
                    adapted.reason = reason
                    item.reason = professional.reason
                    item.improvement_suggestion = suggestion
                    item.practice_example = None
                    corrected.append(reason)
            if item.status == CriterionStatus.UNASSESSED:
                if opportunity.verdict == CheckVerdict.MET and professional.verdict in {CheckVerdict.MET, CheckVerdict.MISSED}:
                    raise EvaluationError(f"rubric detail observed execution is unassessed for {item.criterion.value}")
                continue
            if opportunity.verdict != CheckVerdict.MET or professional.verdict not in {CheckVerdict.MET, CheckVerdict.MISSED}:
                raise EvaluationError(f"rubric detail requires an observed opportunity and clear execution for {item.criterion.value}")
            if not misconduct:
                item.score = 1 if professional.verdict == CheckVerdict.MISSED else 3 if adapted.verdict == CheckVerdict.MET else 2
                decisive_checks = [professional, adapted] if item.score == 3 else [professional]
                item.evidence = list({
                    (entry.message_id, entry.quote): entry
                    for check in decisive_checks for entry in check.evidence
                }.values())
            if item.score in {1, 2} and not (item.improvement_suggestion or "").strip():
                _, label, description = expected[1 if item.score == 1 else 2]
                item.improvement_suggestion = f"Luyện lại bước «{label}». {description}"
        if corrected:
            draft.summary_strengths = [item.reason for item in draft.evaluations if item.score == 3][:1]
            draft.summary_weaknesses = [*corrected, *draft.summary_weaknesses][:2]

    @staticmethod
    def _score_basis(item: CriterionEvaluation) -> str:
        if item.score is None:
            return "Chưa đủ cơ hội hoặc bằng chứng để tính điểm tiêu chí này."
        _, professional, adapted = item.checks
        if item.score == 1:
            return f"Mức 1/3 vì chưa đạt «{professional.label}»."
        if item.score == 2:
            return f"Mức 2/3 vì đã đạt «{professional.label}» và chưa đủ bằng chứng cho «{adapted.label}»."
        return f"Mức 3/3 vì có bằng chứng cho «{professional.label}» và «{adapted.label}»."

    def _apply_factual_caps(self, draft: EvaluationDraft, state: RoleplayState) -> None:
        categories = {(claim.message_id, claim.text): claim.category for claim in state.factual_claims}
        transcript = {message.message_id: message.content for message in state.messages}
        corrections = []
        factual_criteria = {
            CriterionType.PRODUCT_KNOWLEDGE: {"product", "battery_charging"},
            CriterionType.POLICY_ACCURACY: {"policy", "price", "promotion", "warranty"},
        }
        for item in draft.evaluations:
            if item.criterion not in factual_criteria:
                continue
            findings = [
                finding for finding in draft.factual_findings
                if categories.get((finding.message_id, finding.claim)) in factual_criteria[item.criterion]
            ]
            contradiction = next((finding for finding in findings if finding.status == FactualClaimStatus.CONTRADICTED), None)
            if contradiction and (self._detailed_checks or item.status == CriterionStatus.ASSESSED):
                match = re.search(re.escape(contradiction.claim), transcript[contradiction.message_id], re.I)
                evidence = TranscriptEvidence(
                    message_id=contradiction.message_id, quote=match.group() if match else contradiction.claim,
                )
                if evidence not in item.evidence:
                    item.evidence.append(evidence)
                item.status = CriterionStatus.ASSESSED
                item.score = 1
                item.reason = f"Thông tin tư vấn mâu thuẫn với nguồn đã đối chiếu. {contradiction.reason}"
                item.improvement_suggestion = "Đối chiếu lại điều kiện hoặc thông số trong nguồn trước khi xác nhận với khách."
                item.practice_example = None
                corrections.append(item.reason)
                if self._detailed_checks:
                    opportunity, execution, adapted = item.checks
                    opportunity.verdict = CheckVerdict.MET
                    opportunity.evidence = [evidence]
                    opportunity.reason = "Tư vấn viên đã đưa ra thông tin có thể đối chiếu."
                    execution.verdict = CheckVerdict.MISSED
                    execution.evidence = [evidence]
                    execution.reason = contradiction.reason
                    adapted.verdict = CheckVerdict.MISSED
                    adapted.evidence = [evidence]
                    adapted.reason = "Cần xác nhận thông tin chính xác trước khi áp dụng vào tình huống của khách."
            elif self._detailed_checks and item.score == 3 and not any(
                finding.status == FactualClaimStatus.SUPPORTED
                and any(evidence.message_id == finding.message_id for evidence in item.evidence)
                for finding in findings
            ):
                item.score = 2
                item.reason += " Chưa có thông tin cụ thể được nguồn xác nhận để đạt mức 3."
                adapted = item.checks[-1]
                adapted.verdict = CheckVerdict.UNCLEAR
                adapted.reason = "Chưa có đủ nguồn xác nhận thông tin cụ thể đã dùng để tư vấn cho khách."
                item.improvement_suggestion = "Tra nguồn còn hiệu lực, rồi giải thích thông tin đó áp dụng thế nào với nhu cầu của khách."
                item.practice_example = None
        if corrections and self._detailed_checks and state.termination_status != TerminationStatus.ADVISOR_MISCONDUCT:
            draft.summary_weaknesses = [*corrections, *draft.summary_weaknesses][:2]
            draft.summary_strengths = [
                item.reason for item in draft.evaluations if item.score == 3 and item.criterion not in factual_criteria
            ][:1]

    @staticmethod
    def _validate_transcript_evidence(
        draft: EvaluationDraft,
        messages: list[RoleplayMessage],
        *,
        check_scores: bool = True,
    ) -> None:
        transcript = {message.message_id: message.content for message in messages}
        evidence_items: list[TranscriptEvidence] = []
        for evaluation in draft.evaluations:
            evidence_items.extend(evaluation.evidence)
            for check in evaluation.checks:
                evidence_items.extend(check.evidence)

        for evidence in evidence_items:
            message = transcript.get(evidence.message_id)
            if message is None:
                exact_matches = [item for item in messages if evidence.quote in item.content]
                if len(exact_matches) != 1:
                    raise EvaluationError(f"evidence references unknown message_id: {evidence.message_id}")
                evidence.message_id = exact_matches[0].message_id
                message = exact_matches[0].content
            if evidence.quote not in message:
                quote = evidence.quote.strip()
                folded_message = message.casefold()
                folded_quote = quote.casefold()
                if folded_quote in folded_message:
                    start = folded_message.index(folded_quote)
                    evidence.quote = message[start : start + len(quote)]
                else:
                    raise EvaluationError(f"evidence quote is not exact for message_id: {evidence.message_id}")

        if not check_scores:
            return
        roles = {message.message_id: message.role for message in messages}
        for evaluation in draft.evaluations:
            if evaluation.status is not CriterionStatus.ASSESSED:
                continue
            cited_roles = {roles[item.message_id] for item in evaluation.evidence}
            if evaluation.score >= 2 and "advisor" not in cited_roles:
                raise EvaluationError("scores 2-3 require advisor behavior evidence")
            if evaluation.score == 3 and "customer" not in cited_roles:
                raise EvaluationError("score 3 requires customer context evidence")

    @staticmethod
    def _validate_factual_claim_coverage(
        draft: EvaluationDraft,
        state: RoleplayState,
    ) -> None:
        expected = {(claim.message_id, claim.text) for claim in state.factual_claims}
        actual_items = [(finding.message_id, finding.claim) for finding in draft.factual_findings]
        if len(actual_items) != len(set(actual_items)):
            raise EvaluationError("factual findings must not contain duplicate claims")
        missing = expected - set(actual_items)
        if missing:
            raise EvaluationError("evaluation omitted recorded factual claims")

    @staticmethod
    def _validate_factual_sources(
        draft: EvaluationDraft,
        messages: list[RoleplayMessage],
        knowledge_evidence: list[KnowledgeEvidence],
    ) -> None:
        advisor_messages = {message.message_id: message.content for message in messages if message.role == "advisor"}
        sources = {item.source_id: item for item in knowledge_evidence}
        for finding in draft.factual_findings:
            advisor_message = advisor_messages.get(finding.message_id)
            if advisor_message is None:
                raise EvaluationError(f"factual finding references non-advisor message: {finding.message_id}")
            if finding.claim.casefold() not in advisor_message.casefold():
                raise EvaluationError(f"factual claim is not exact for message_id: {finding.message_id}")
            if (
                finding.status
                in {
                    FactualClaimStatus.SUPPORTED,
                    FactualClaimStatus.CONTRADICTED,
                }
                and not finding.source_references
            ):
                raise EvaluationError("supported or contradicted findings require source references")
            for reference in finding.source_references:
                source = sources.get(reference.source_id)
                if source is None:
                    raise EvaluationError(f"factual finding references unknown source_id: {reference.source_id}")
                if source.version != reference.version:
                    raise EvaluationError(f"factual source version mismatch: {reference.source_id}")
                if reference.quote not in source.content:
                    raise EvaluationError(f"factual source quote is not exact: {reference.source_id}")
