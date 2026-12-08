import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from backend.app.agents.roleplay.customer_agent import CustomerModelOutput
from backend.app.agents.roleplay.evaluator import EvaluationDraft
from backend.app.agents.roleplay.prompts import TURN_ANALYZER_PROMPT_VERSION
from backend.app.agents.roleplay.scenario_loader import ScenarioRepository
from backend.app.agents.roleplay.state import RoleplayState
from backend.app.agents.roleplay.turn_analyzer import TurnAnalysis
from backend.app.integrations.practice_runtime import (
    SharedLLMCustomerModel,
    SharedLLMEvaluationModel,
    SharedLLMTurnAnalysisModel,
    StructuredModelInvocationError,
)

SCENARIOS = Path("data/scenarios/scenarios.json")


class FakeStructuredRunnable:
    def __init__(self, owner: "FakeChatModel") -> None:
        self.owner = owner

    async def ainvoke(self, messages):
        self.owner.messages = messages
        if isinstance(self.owner.output, Exception):
            raise self.owner.output
        return self.owner.output


class FakeChatModel:
    def __init__(self, output: Any) -> None:
        self.output = output
        self.schema = None
        self.messages = None

    def with_structured_output(self, schema):
        self.schema = schema
        return FakeStructuredRunnable(self)


def scenario_and_state():
    scenario = ScenarioRepository(SCENARIOS).get("SCENARIO_01_VF5_TAXI")
    return scenario, RoleplayState.from_scenario("session-1", scenario)


@pytest.mark.asyncio
async def test_customer_adapter_uses_shared_structured_output_boundary():
    model = FakeChatModel({"reply": "Anh đang quan tâm chi phí sử dụng xe."})
    adapter = SharedLLMCustomerModel(lambda: model)

    result = await adapter.generate(
        system_prompt="customer-system",
        context={"scenario_id": "scenario-1", "messages": []},
    )

    assert result == CustomerModelOutput(reply="Anh đang quan tâm chi phí sử dụng xe.")
    assert model.schema is CustomerModelOutput
    assert isinstance(model.messages[0], SystemMessage)
    assert isinstance(model.messages[1], HumanMessage)
    assert json.loads(model.messages[1].content.removeprefix("CONTEXT_JSON:\n")) == {
        "messages": [],
        "scenario_id": "scenario-1",
    }


@pytest.mark.asyncio
async def test_turn_analysis_adapter_excludes_hidden_fact_values():
    scenario, state = scenario_and_state()
    model = FakeChatModel(
        {
            "detected_intents": [scenario.disclosure_rules[0].trigger_intent],
            "discovered_fact_ids": [scenario.disclosure_rules[0].fact_key],
            "current_topic": "nhu cầu sử dụng",
        }
    )
    adapter = SharedLLMTurnAnalysisModel(lambda: model)

    result = await adapter.analyze("Mỗi ngày anh đi khoảng bao nhiêu km?", scenario, state)

    assert isinstance(result, TurnAnalysis)
    assert model.schema is TurnAnalysis
    context_text = model.messages[1].content
    context = json.loads(context_text.removeprefix("CONTEXT_JSON:\n"))
    assert context["prompt_version"] == TURN_ANALYZER_PROMPT_VERSION
    assert context["advisor_message"] == "Mỗi ngày anh đi khoảng bao nhiêu km?"
    assert "hidden_facts" not in context["scenario"]
    assert all(value not in context_text for value in scenario.hidden_facts.values())


@pytest.mark.asyncio
async def test_evaluation_adapter_validates_draft_schema():
    criteria = [
        "need_discovery",
        "product_knowledge",
        "objection_handling",
        "policy_accuracy",
        "closing_next_step",
    ]
    model = FakeChatModel(
        {
            "evaluations": [
                {
                    "criterion": criterion,
                    "status": "unassessed",
                    "score": None,
                    "reason": "Chưa có cơ hội quan sát trong transcript.",
                }
                for criterion in criteria
            ]
        }
    )
    adapter = SharedLLMEvaluationModel(lambda: model)

    result = await adapter.evaluate(system_prompt="evaluator-system", context={"transcript": []})

    assert isinstance(result, EvaluationDraft)
    assert model.schema is EvaluationDraft
    assert len(result.evaluations) == 5


@pytest.mark.asyncio
async def test_evaluation_adapter_retries_once_after_malformed_output():
    class RetryModel(FakeChatModel):
        def __init__(self):
            super().__init__(None)
            self.calls = 0

        def with_structured_output(self, schema):
            self.schema = schema
            owner = self

            class Runnable:
                async def ainvoke(self, messages):
                    owner.calls += 1
                    if owner.calls == 1:
                        return {"unexpected": "field"}
                    return {
                        "evaluations": [
                            {"criterion": criterion, "status": "unassessed", "reason": "No opportunity."}
                            for criterion in (
                                "need_discovery",
                                "product_knowledge",
                                "objection_handling",
                                "policy_accuracy",
                                "closing_next_step",
                            )
                        ]
                    }

            return Runnable()

    model = RetryModel()
    result = await SharedLLMEvaluationModel(lambda: model).evaluate(system_prompt="judge", context={"transcript": []})

    assert isinstance(result, EvaluationDraft)
    assert model.calls == 2


@pytest.mark.asyncio
async def test_adapter_surfaces_provider_failure_without_fallback():
    model = FakeChatModel(TimeoutError("provider timed out"))
    adapter = SharedLLMCustomerModel(lambda: model)

    with pytest.raises(StructuredModelInvocationError) as exc_info:
        await adapter.generate(system_prompt="customer-system", context={"messages": []})

    assert isinstance(exc_info.value.__cause__, TimeoutError)
    assert "CustomerModelOutput" in str(exc_info.value)


@pytest.mark.asyncio
async def test_adapter_rejects_malformed_structured_output():
    model = FakeChatModel({"unexpected": "field"})
    adapter = SharedLLMCustomerModel(lambda: model)

    with pytest.raises(StructuredModelInvocationError):
        await adapter.generate(system_prompt="customer-system", context={"messages": []})


def test_deterministic_fallback_greeting_does_not_trigger_next_step():
    from backend.app.integrations.practice_runtime import _deterministic_fallback
    scenario = ScenarioRepository(SCENARIOS).get("SCENARIO_01_VF5_TAXI")
    analysis = _deterministic_fallback(
        TurnAnalysis,
        {
            "advisor_message": "Dạ em chào anh/chị, em là tư vấn viên VinFast. Em có thể hỗ trợ anh/chị tìm hiểu thông tin gì về xe hôm nay ạ?",
            "scenario": scenario.model_dump(mode="json"),
            "state": {"active_objection_ids": []},
        },
    )
    assert analysis.next_step_attempted is False


def test_deterministic_fallback_first_turn_customer_opening_reply():
    from backend.app.integrations.practice_runtime import _deterministic_fallback
    scenario = ScenarioRepository(SCENARIOS).get("SCENARIO_01_VF5_TAXI")
    output = _deterministic_fallback(
        CustomerModelOutput,
        {
            "scenario_id": scenario.scenario_id,
            "persona": scenario.persona,
            "visible_context": scenario.visible_context,
            "replying_to_advisor_opening": True,
            "consider_next_step": False,
            "messages": [{"role": "advisor", "content": "Dạ em chào anh"}],
            "active_objections": [{"objection_id": "OBJ_VF5_BATTERY_VS_GAS", "objection_text": "Chi phí pin"}],
            "acceptable_outcomes": [{"outcome_id": "test_drive", "requires_resolved_objections": ["OBJ_VF5_BATTERY_VS_GAS"]}],
            "resolved_objection_ids": [],
        },
    )
    assert output.accepted_next_step is False
    assert "bài toán chi phí cũng rất hợp lý" not in output.reply
    assert "Vios" in output.reply or "VF 5" in output.reply


def test_voice_analysis_fallback_only_discloses_facts_when_asked():
    from backend.app.integrations.practice_runtime import _deterministic_fallback

    scenario = ScenarioRepository(SCENARIOS).get("SCENARIO_01_VF5_TAXI")
    context = {"scenario": scenario.model_dump(mode="json"), "voice_turn": True}
    offer = _deterministic_fallback(TurnAnalysis, {
        **context, "advisor_message": "Em có thể tính riêng tiền sạc và tiền góp để anh dễ so với xe đang dùng.",
    })
    question = _deterministic_fallback(TurnAnalysis, {
        **context, "advisor_message": "Anh thường chạy khoảng bao nhiêu cây số mỗi ngày ạ?",
    })

    assert offer.discovered_fact_ids == []
    assert offer.resolved_objection_ids == []
    assert question.discovered_fact_ids == ["daily_distance"]


def test_customer_fallback_follow_up_requests_a_cost_breakdown():
    from backend.app.integrations.practice_runtime import _deterministic_fallback

    cost = "OBJ_VF5_BATTERY_VS_GAS"
    scenario = ScenarioRepository(SCENARIOS).get("SCENARIO_01_VF5_TAXI")
    hello = {"role": "advisor", "content": "Em sẽ tư vấn phương án đổi xe."}
    question = {"role": "customer", "content": scenario.objections[0].objection_text}
    proposal = {"role": "advisor", "content": "Em muốn tính cụ thể tổng chi phí mỗi tháng trước khi khuyên anh đổi xe."}
    output = _deterministic_fallback(CustomerModelOutput, {
        "scenario_id": scenario.scenario_id, "persona": scenario.persona,
        "messages": [hello, question, proposal],
        "focus_objection_id": cost, "spoken_concern_message_ids": {cost: "customer-message"},
    })
    assert output.raised_objection_id == cost
    assert "bảng so sánh theo tháng" in output.reply
    assert "tiền điện và tiền góp" in output.reply
    assert question["content"] not in output.reply


def test_budget_confirmation_stays_on_payment_after_a_price_quote():
    from backend.app.agents.roleplay.customer_agent import CustomerModelOutput, VoiceCustomerModelOutput
    from backend.app.integrations.practice_runtime import _deterministic_fallback
    from backend.app.services.scenario_generator import ScenarioGeneratorService

    scenario = ScenarioGeneratorService().generate_offline_template("Chị Quế muốn mua trả góp VF3, tài chính 10 nghìn VND")
    price_quote = "giá vf3 bên em hiện tại là 300 triệu ạ"
    confirmation = "chị đang có 10 nghìn à"
    for voice_turn in (False, True):
        context = {"scenario": scenario.model_dump(mode="json"), "voice_turn": voice_turn}
        quote = _deterministic_fallback(TurnAnalysis, {**context, "advisor_message": price_quote})
        confirm = _deterministic_fallback(TurnAnalysis, {**context, "advisor_message": confirmation})
        assert "budget" not in quote.discovered_fact_ids
        assert "budget" in confirm.discovered_fact_ids

    rule = next(rule for rule in scenario.disclosure_rules if rule.fact_key == "budget")
    context = {
        "persona": scenario.persona,
        "messages": [
            {"role": "advisor", "content": "Em chào chị."},
            {"role": "customer", "content": "Chị đang xem VF 3."},
            {"role": "advisor", "content": price_quote},
        ],
    }
    quote_reply = _deterministic_fallback(CustomerModelOutput, context)
    assert "lăn bánh" in quote_reply.reply
    assert "10 nghìn" not in quote_reply.reply

    context["messages"].extend([
        {"role": "customer", "content": rule.revealed_statement},
        {"role": "advisor", "content": confirmation},
    ])
    context["revealed_statements"] = [{"fact_key": "budget", "statement": rule.revealed_statement}]
    for schema in (CustomerModelOutput, VoiceCustomerModelOutput):
        output = _deterministic_fallback(schema, context)
        assert "10 nghìn VND" in output.reply
        assert "chuẩn bị thêm" in output.reply
        assert "lái thử" not in output.reply
        assert output.accepted_next_step is False


@pytest.mark.asyncio
async def test_judge_batches_collect_each_criterion_without_crossing_contexts(monkeypatch):
    import asyncio

    from backend.app.agents.roleplay.evaluator import EvaluationBatch
    from backend.app.agents.roleplay.rubric_checks import rubric_context

    selected = []
    all_batches_started = asyncio.Event()
    checks = rubric_context()
    adapter = SharedLLMEvaluationModel()

    async def invoke(schema, *, system_prompt, context, **kwargs):
        assert schema is EvaluationBatch
        assert "subset" in system_prompt
        keys = list(context["rubric_checks"])
        selected.append(keys)
        if len(selected) == 3:
            all_batches_started.set()
        await asyncio.wait_for(all_batches_started.wait(), timeout=2)
        return EvaluationBatch.model_validate({
            "evaluations": [
                {"criterion": key, "status": "unassessed", "reason": "Chưa có cơ hội."}
                for key in keys
            ]
        })

    monkeypatch.setattr(adapter._invoker, "invoke", invoke)
    draft = await adapter._evaluate_batches("Rubric", {"rubric_checks": checks})
    assert [len(group) for group in selected] == [2, 2, 1]
    assert [item.criterion.value for item in draft.evaluations] == list(checks)
