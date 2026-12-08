"""Structured advisor-turn analysis with deterministic contract enforcement."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from .contracts import ClaimCategory, ScenarioContract
from .state import LinkedBenefit, RoleplayState

_REGISTRATION_INTENT = "ask_registration_location_and_plate"
_REGISTRATION_TOPIC = re.compile(r"\b(?:dang ky|dang ki|ra bien|gan bien|bien so|bien vang|bien trang)\b")
_REGISTRATION_QUESTION = re.compile(
    r"\b(?:o dau|noi nao|(?:tinh|thanh pho|dia phuong|khu vuc|bien) nao|loai bien|"
    r"bien vang hay|bien trang hay|vang hay trang|trang hay vang|dung khong|phai khong)\b"
)
_LOAN_TERM_QUESTION = re.compile(
    r"\b(?:vay|gop|tra dan)(?:\s+\w+){0,5}\s+"
    r"(?:bao lau\b|may nam\b|bao nhieu nam\b|\d+ nam\s*(?:,|hay|hoac)\s*\d+ nam\b)"
    r"|\b(?:ky han|thoi han)\s+(?:vay|tra gop)\b.{0,35}\b(?:bao lau|may nam|bao nhieu nam|nao)\b"
)


class FactualClaim(BaseModel):
    text: str = Field(min_length=1)
    category: ClaimCategory


class TurnAnalysis(BaseModel):
    """Signals used by deterministic state logic and later evaluation."""

    mentioned_products: list[str] = Field(default_factory=list)
    linked_benefits: list[LinkedBenefit] = Field(default_factory=list)
    policy_mentions: list[str] = Field(default_factory=list)
    detected_intents: list[str] = Field(default_factory=list)
    discovered_fact_ids: list[str] = Field(default_factory=list)
    factual_claims: list[FactualClaim] = Field(default_factory=list)
    addressed_objection_ids: list[str] = Field(default_factory=list)
    resolved_objection_ids: list[str] = Field(default_factory=list)
    next_step_attempted: bool = False
    premature_closing: bool = False
    off_topic: bool = False
    unsafe_or_abusive: bool = False
    advisor_requested_finish: bool = False
    current_topic: str | None = None


class PolicyConflict(BaseModel):
    policy_id: str
    advisor_quote: str = Field(min_length=8, max_length=220)
    source_quote: str = Field(min_length=8, max_length=220)


class VoiceTurnAnalysis(TurnAnalysis):
    policy_conflict: PolicyConflict | None = None


class TurnAnalysisModel(Protocol):
    """Replaceable structured-output model boundary."""

    async def analyze(
        self,
        advisor_message: str,
        scenario: ScenarioContract,
        state: RoleplayState,
    ) -> TurnAnalysis | dict[str, Any]: ...


class TurnAnalysisError(ValueError):
    """Raised when a turn cannot produce a valid structured analysis."""


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def validated_benefit_links(
    links: list[LinkedBenefit], scenario: ScenarioContract, state: RoleplayState
) -> list[LinkedBenefit]:
    """Allow only configured benefits linked to needs available before this turn."""
    benefits = {benefit.benefit_id: benefit for benefit in scenario.upsell_benefits}
    need_keys = {*state.revealed_facts, "visible_goals"}
    seen: set[tuple[str, str]] = set()
    result = []
    for link in links:
        key = (link.benefit_id, link.need_fact_key)
        benefit = benefits.get(link.benefit_id)
        configured_keys = (benefit.linked_need_fact_keys or ["visible_goals"]) if benefit else []
        if link.need_fact_key in configured_keys and link.need_fact_key in need_keys and key not in seen:
            seen.add(key)
            result.append(link)
    return result


class TurnAnalyzer:
    """Validate model output and reject state mutations unsupported by a scenario."""

    def __init__(self, model: TurnAnalysisModel) -> None:
        self._model = model

    async def analyze(
        self,
        advisor_message: str,
        scenario: ScenarioContract,
        state: RoleplayState,
    ) -> TurnAnalysis:
        if not advisor_message.strip():
            raise TurnAnalysisError("advisor_message must not be blank")
        if state.scenario_id != scenario.scenario_id:
            raise TurnAnalysisError("state and scenario identifiers do not match")

        try:
            raw_analysis = await self._model.analyze(advisor_message, scenario, state)
            analysis = TurnAnalysis.model_validate(raw_analysis)
        except (ValidationError, TypeError, ValueError) as exc:
            raise TurnAnalysisError(f"invalid turn analysis: {exc}") from exc

        known_intents = {rule.trigger_intent for rule in scenario.disclosure_rules}
        detected_intents = [intent for intent in _unique(analysis.detected_intents) if intent in known_intents]
        folded = unicodedata.normalize("NFD", advisor_message.casefold().replace("đ", "d"))
        clauses = re.findall(r"[^.!?;\n]+\??", "".join(char for char in folded if not unicodedata.combining(char)))
        registration_asked = any(
            _REGISTRATION_TOPIC.search(clause) and _REGISTRATION_QUESTION.search(clause) for clause in clauses
        )
        if _REGISTRATION_INTENT in detected_intents and not registration_asked:
            detected_intents.remove(_REGISTRATION_INTENT)
        loan_term_asked = "ask_loan_term" in known_intents and any(
            _LOAN_TERM_QUESTION.search(clause)
            and (clause.endswith("?") or re.search(r"\b(?:hoi|du kien|muon|chon|may|bao nhieu|bao lau|nao)\b", clause))
            for clause in clauses
        )
        if loan_term_asked and "ask_loan_term" not in detected_intents:
            detected_intents.insert(0, "ask_loan_term")
        permitted_fact_ids = {
            rule.fact_key for rule in scenario.disclosure_rules if rule.trigger_intent in detected_intents
        }
        discovered_fact_ids = [
            fact_id for fact_id in _unique(analysis.discovered_fact_ids) if fact_id in permitted_fact_ids
        ]
        if loan_term_asked and "loan_term" in permitted_fact_ids and "loan_term" not in discovered_fact_ids:
            discovered_fact_ids.append("loan_term")
        # A unique scenario intent already identifies its permitted fact. Recover
        # an omitted fact ID without revealing anything for ambiguous intents.
        if not analysis.discovered_fact_ids:
            for intent in detected_intents:
                matching_rules = [rule for rule in scenario.disclosure_rules if rule.trigger_intent == intent]
                if len(matching_rules) == 1 and matching_rules[0].fact_key not in discovered_fact_ids:
                    discovered_fact_ids.append(matching_rules[0].fact_key)

        known_objections = {objection.objection_id for objection in scenario.objections}
        addressed_objection_ids = [
            objection_id
            for objection_id in _unique(analysis.addressed_objection_ids)
            if objection_id in known_objections
        ]
        resolvable_objections = set(addressed_objection_ids) & set(state.active_objections)
        resolved_objection_ids = [
            objection_id
            for objection_id in _unique(analysis.resolved_objection_ids)
            if objection_id in resolvable_objections
        ]
        factual_claims = []
        for claim in analysis.factual_claims:
            match = re.search(re.escape(claim.text), advisor_message, flags=re.IGNORECASE)
            if match is not None:
                factual_claims.append(claim.model_copy(update={"text": match.group(0)}))

        return analysis.model_copy(
            update={
                "mentioned_products": _unique(analysis.mentioned_products),
                "linked_benefits": validated_benefit_links(analysis.linked_benefits, scenario, state),
                "policy_mentions": [
                    item
                    for item in _unique(analysis.policy_mentions)
                    if item in {policy.policy_id for policy in scenario.policy_expectations}
                ],
                "detected_intents": detected_intents,
                "discovered_fact_ids": discovered_fact_ids,
                "addressed_objection_ids": addressed_objection_ids,
                "resolved_objection_ids": resolved_objection_ids,
                "factual_claims": factual_claims,
            }
        )
