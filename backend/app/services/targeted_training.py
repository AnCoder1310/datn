"""Select a training focus from a verified, completed evaluation."""
from pydantic import BaseModel

from backend.app.agents.roleplay.state import RoleplayMessage
from backend.app.models.evaluation import (
    CriterionEvaluation,
    CriterionStatus,
    CriterionType,
    FactualClaimStatus,
    ReviewStatus,
    SessionEvaluationResult,
)


class TrainingFocusUnavailableError(ValueError):
    """The source attempt has no actionable, verifiable weak skill."""


class TrainingFocus(BaseModel):
    source_session_id: str
    rubric_version: str
    review_status: ReviewStatus
    criterion: CriterionEvaluation
    critical_error: bool = False
    tied: bool = False


def verified_criterion(criterion: CriterionEvaluation, messages: list[RoleplayMessage]) -> CriterionEvaluation | None:
    if criterion.status != CriterionStatus.ASSESSED or criterion.score is None:
        return None
    advisor_messages = {message.message_id: message.content for message in messages if message.role == "advisor"}
    evidence = [item for item in criterion.evidence
                if item.quote.strip() and item.quote in advisor_messages.get(item.message_id, "")]
    return criterion.model_copy(update={"evidence": evidence}) if evidence else None


def select_focus(evaluation: SessionEvaluationResult, messages: list[RoleplayMessage]) -> TrainingFocus | None:
    critical_messages = {
        finding.message_id for finding in evaluation.factual_findings
        if finding.severity == "critical" and finding.status == FactualClaimStatus.CONTRADICTED
        and finding.source_references
    }
    priority = {criterion: index for index, criterion in enumerate(CriterionType)}
    candidates = []
    for criterion in evaluation.evaluations:
        verified = verified_criterion(criterion, messages)
        if verified is None or not verified.improvement_suggestion or not verified.improvement_suggestion.strip():
            continue
        critical = (verified.criterion in {CriterionType.POLICY_ACCURACY, CriterionType.PRODUCT_KNOWLEDGE}
                    and any(item.message_id in critical_messages for item in verified.evidence))
        if verified.score < 3 or critical:
            candidates.append((not critical, verified.score, priority[verified.criterion], verified))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[:3])
    noncritical, _, _, criterion = candidates[0]
    return TrainingFocus(source_session_id=evaluation.session_id, rubric_version=evaluation.rubric_version,
                         review_status=evaluation.review_status, criterion=criterion,
                         critical_error=not noncritical,
                         tied=len(candidates) > 1 and candidates[0][:2] == candidates[1][:2])


class TrainingComparison(BaseModel):
    status: str
    previous: TrainingFocus
    current: CriterionEvaluation | None = None
    current_review_status: ReviewStatus | None = None
    difference: int | None = None


def compare_focus(
    focus: TrainingFocus, result: SessionEvaluationResult | None, messages: list[RoleplayMessage],
) -> TrainingComparison:
    if result is None:
        return TrainingComparison(status="pending", previous=focus)
    if focus.rubric_version != result.rubric_version:
        return TrainingComparison(status="rubric_changed", previous=focus)
    criterion = next((item for item in result.evaluations if item.criterion == focus.criterion.criterion), None)
    verified = verified_criterion(criterion, messages) if criterion else None
    if verified is None or verified.score is None or focus.criterion.score is None:
        return TrainingComparison(status="insufficient_evidence", previous=focus)
    return TrainingComparison(status="ready", previous=focus, current=verified,
                              current_review_status=result.review_status,
                              difference=verified.score - focus.criterion.score)
