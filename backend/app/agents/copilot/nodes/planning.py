"""Planning only for complex queries and corrective search."""

import json
import re

from backend.app.agents.copilot import prompts
from backend.app.agents.copilot.errors import CopilotModelOutputError, CopilotProviderTimeout
from backend.app.agents.copilot.model_io import _invoke_json
from backend.app.agents.copilot.nodes._shared import _requirements, observed
from backend.app.agents.copilot.state import PlannedSearch, SearchPlan
from backend.app.config import get_settings
from backend.app.knowledge.index_readiness import load_snapshot


def _signature(search):
    return json.dumps(search.model_dump(exclude={"requirement_ids"}), sort_keys=True, ensure_ascii=False)


def _catalog(state):
    return (state.get("snapshot") or state.get("catalog_snapshot") or load_snapshot()).catalog()


def available_searches(state):
    settings = get_settings()
    if state.get("retrieval_rounds", 0) >= settings.copilot_max_retrieval_rounds:
        return 0
    remaining = max(0, settings.copilot_max_search_calls - state.get("tool_calls", 0))
    return min(settings.copilot_max_queries_per_plan, remaining)


def validate_plan(plan, state):
    if len(plan.searches) > available_searches(state):
        raise ValueError("search plan exceeds remaining budget")
    catalog = _catalog(state)
    text = " ".join(
        [
            state["query"],
            state.get("customer_context", ""),
            state.get("memory_summary") or "",
            *[m.get("content", "") for m in state.get("history", [])],
        ]
    )
    observed_models = {"VF " + v for v in re.findall(r"\bVF[\s-]*(\d+)\b", text, re.I)} | {
        m for m in catalog["product_model"] if m != "ALL" and m.casefold() in text.casefold()
    }
    signatures = set(state.get("search_signatures", []))
    req_map = _requirements(state)
    all_req_ids = set(req_map.keys())

    # Determine target factual requirements for this planning turn
    if state.get("recovery_requirement_ids"):
        target_factual_ids = {
            rid for rid in state["recovery_requirement_ids"] if req_map.get(rid) and req_map[rid].kind == "fact"
        }
    else:
        target_factual_ids = {rid for rid, r in req_map.items() if r.kind == "fact"}

    union_search_req_ids: set[str] = set()
    for search in plan.searches:
        search_reqs = set(search.requirement_ids)
        if not search_reqs <= all_req_ids:
            raise ValueError("unknown requirement in search plan")
        if state.get("recovery_requirement_ids") and not search_reqs <= set(state["recovery_requirement_ids"]):
            raise ValueError("corrective query outside missing requirements")
        union_search_req_ids |= search_reqs
        if (
            search.product_model
            and search.product_model not in catalog["product_model"]
            and search.product_model.casefold() in text.casefold()
        ):
            if search.product_model.casefold() not in search.query.casefold():
                search.query = f"{search.product_model} {search.query}"[:1000]
            search.product_model = None
        for key in ("product_model", "document_type", "policy_type"):
            value = getattr(search, key)
            if value and value not in catalog[key]:
                raise ValueError("filter absent from corpus")
        if (
            search.product_model
            and search.product_model.upper() != "ALL"
            and (
                search.product_model not in state["analysis"].product_models
                or search.product_model not in observed_models
            )
        ):
            raise ValueError("model without input entity")
        signature = _signature(search)
        if signature in signatures:
            raise ValueError("repeated query")
        signatures.add(signature)

    if target_factual_ids and not (target_factual_ids <= union_search_req_ids):
        raise ValueError("search plan does not cover all target factual requirements")


def _fallback_plan(state):
    """Compile typed goals into bounded searches when a model plan is unavailable.

    Query linkage is a retrieval intention, never a claim of evidence coverage.
    Only intake-approved entities become filters; mixed groups use no filter.
    """
    limit = available_searches(state)
    recovery = set(state.get("recovery_requirement_ids", []))
    goals = [r for r in state["requirements"] if r.kind == "fact" and (not recovery or r.requirement_id in recovery)]
    if not limit or not goals:
        return None
    grouped = {}
    for goal in goals:
        grouped.setdefault(goal.product_model, []).append(goal)
    buckets = [[] for _ in range(min(limit, len(grouped)))]
    for group in grouped.values():
        min(buckets, key=len).extend(group)
    searches = []
    for bucket in buckets:
        models = {r.product_model for r in bucket}
        # Fit the SearchRequest limit without silently dropping a whole goal.
        per_goal = max(20, 900 // len(bucket))
        parts = [f"{r.product_model or ''} {r.variant or ''}: {r.description}"[:per_goal] for r in bucket]
        searches.append(
            PlannedSearch(
                query=("Bổ sung nguồn: " if recovery else "Tra cứu: ") + "; ".join(parts),
                product_model=next(iter(models)) if len(models) == 1 else None,
                requirement_ids=[r.requirement_id for r in bucket],
            )
        )
    plan = SearchPlan(searches=searches)
    validate_plan(plan, state)
    return plan


@observed
async def plan_queries(state):
    limit = available_searches(state)
    if not limit:
        return {
            "route": "finalize_response" if state.get("verified_snapshot") else "fallback_response",
            "fallback_reason": "budget_exhausted",
        }
    try:
        plan, _ = await _invoke_json(
            state,
            prompts.PLAN_PROMPT,
            {
                "query": state["query"],
                "analysis": state["analysis"].model_dump(),
                "catalog": _catalog(state),
                "customer_context": state.get("customer_context", ""),
                "memory_summary": state.get("memory_summary") or "",
                "lookup_date": state["resolved_date"],
                "search_signatures": state.get("search_signatures", []),
                "feedback": state.get("feedback", ""),
                "corrective": state.get("corrective_retrieval_count", 0) > 0,
                "max_queries": limit,
                "remaining_search_calls": max(0, get_settings().copilot_max_search_calls - state.get("tool_calls", 0)),
                "recovery_requirements": [
                    r.model_dump()
                    for r in state["requirements"]
                    if r.requirement_id in state.get("recovery_requirement_ids", [])
                ],
                "available_evidence": [
                    {k: h.get(k) for k in ("citation_id", "product_model", "section", "content")}
                    for h in state.get("selected_evidence", [])
                ]
                if state.get("recovery_requirement_ids")
                else [],
            },
            SearchPlan,
            node="plan_queries",
            validator=lambda plan: validate_plan(plan, state),
            retry_on_timeout=False,
        )
    except (CopilotModelOutputError, CopilotProviderTimeout):
        try:
            plan = _fallback_plan(state)
        except ValueError:
            plan = None
        if plan is None:
            return {
                "route": "finalize_response" if state.get("verified_snapshot") else "fallback_response",
                "fallback_reason": "verification_failed",
            }
    return {"search_plan": plan, "route": "retrieve_documents"}
