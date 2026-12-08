import json
from collections import defaultdict
from datetime import date
from pathlib import Path

import pytest

from backend.app.agents.roleplay.customer_agent import CustomerModelOutput
from backend.app.agents.roleplay.evaluator import EvaluationDraft, FactualFindingsDraft
from backend.app.agents.roleplay.turn_analyzer import TurnAnalysis
from backend.app.config import Settings
from backend.app.integrations.practice_runtime import build_practice_service
from backend.app.knowledge.schemas import ChunkMetadata, KnowledgeChunk


class SchemaQueueRunnable:
    def __init__(self, owner: "SchemaQueueModel", schema: type) -> None:
        self.owner = owner
        self.schema = schema

    async def ainvoke(self, messages):
        self.owner.calls.append((self.schema, messages))
        output = self.owner.outputs[self.schema].pop(0)
        return output(messages) if callable(output) else output


class SchemaQueueModel:
    def __init__(self) -> None:
        self.outputs = defaultdict(list)
        self.calls = []

    def with_structured_output(self, schema):
        return SchemaQueueRunnable(self, schema)


class RecordingRetriever:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def retrieve(
        self,
        query: str,
        *,
        top_k: int = 4,
        product_model: str | None = None,
        document_type: str | None = None,
        policy_type: str | None = None,
        target_date: date | None = None,
    ):
        self.queries.append(query)
        return [
            KnowledgeChunk(
                chunk_id="warranty-1",
                document_id="FAQ_VF5_20260922",
                content="VF 5 áp dụng chính sách bảo hành theo điều kiện công bố.",
                metadata=ChunkMetadata(
                    chunk_id="warranty-1",
                    document_id="FAQ_VF5_20260922",
                    title="Chính sách bảo hành",
                    document_type="policy",
                    product_model="VF 5",
                    effective_date=date(2026, 1, 1),
                    source="https://example.test/warranty",
                    version="2026.1",
                ),
            )
        ]


@pytest.mark.asyncio
async def test_composed_service_runs_practice_through_draft_evaluation(tmp_path: Path):
    model = SchemaQueueModel()
    model.outputs[CustomerModelOutput] = [
        {"reply": "Điều kiện bảo hành cụ thể thế nào em?"},
    ]
    model.outputs[TurnAnalysis] = [
        {
            "factual_claims": [
                {"text": "VF 5 có chính sách bảo hành", "category": "warranty"},
            ]
        }
    ]

    def evaluation_output(messages):
        context = json.loads(messages[1].content.removeprefix("CONTEXT_JSON:\n"))
        evidence = [{
            "message_id": context["transcript"][0]["message_id"],
            "quote": "VF 5 có chính sách bảo hành",
        }]
        evaluations = []
        for criterion, anchors in context["rubric_checks"].items():
            policy = criterion == "policy_accuracy"
            evaluations.append({
                "criterion": criterion,
                "status": "assessed" if policy else "unassessed",
                "score": 1 if policy else None,
                "evidence": evidence if policy else [],
                "reason": "Khách hỏi thêm về điều kiện bảo hành." if policy else "Chưa đủ cơ hội quan sát.",
                "improvement_suggestion": "Giải thích điều kiện bảo hành sau khi kiểm tra nguồn." if policy else None,
                "checks": [
                    {
                        "check_id": anchor["check_id"],
                        "verdict": ("met", "missed", "not_applicable")[index] if policy else "not_applicable",
                        "evidence": evidence if policy and index < 2 else [],
                        "reason": "Tư vấn viên có đề cập bảo hành." if policy else "Chưa quan sát được.",
                    }
                    for index, anchor in enumerate(anchors)
                ],
            })
        return {"evaluations": evaluations, "factual_findings": []}

    def factual_output(messages):
        context = json.loads(messages[1].content.removeprefix("CONTEXT_JSON:\n"))
        claim = context["factual_claims"][0]
        return {
            "factual_findings": [
                {
                    "claim": claim["text"],
                    "message_id": claim["message_id"],
                    "status": "supported",
                    "source_references": [
                        {
                            "source_id": "warranty-1",
                            "version": "2026.1",
                            "quote": "VF 5 áp dụng chính sách bảo hành",
                        }
                    ],
                    "reason": "Nguồn được duyệt xác nhận có chính sách bảo hành.",
                }
            ],
        }

    judge = SchemaQueueModel()
    judge.outputs[EvaluationDraft] = [evaluation_output]
    judge.outputs[FactualFindingsDraft] = [factual_output]
    retriever = RecordingRetriever()
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'practice.db'}")
    service = build_practice_service(
        settings=settings,
        model_factory=lambda: model,
        judge_model_factory=lambda: judge,
        retrieval_service=retriever,
    )

    assert retriever.queries == []  # Startup coverage is offline.
    started = await service.start_session("SCENARIO_01_VF5_TAXI")
    continued = await service.send_message(started.session_id, "VF 5 có chính sách bảo hành đúng không anh?")
    result = await service.finish_session(started.session_id)

    assert started.messages == []
    assert continued.turn_count == 1
    assert continued.messages[0].role == "advisor"
    assert result.result.evaluations[3].evidence[0].quote == "VF 5 có chính sách bảo hành"
    assert "VF 5 có chính sách bảo hành" in retriever.queries
    assert len(retriever.queries) > 1
    assert result.evaluation_status == "complete"
    assert result.result is not None
    assert result.result.review_status == "ai_draft"
    assert [schema for schema, _ in model.calls] == [
        TurnAnalysis,
        CustomerModelOutput,
    ]
    assert [schema for schema, _ in judge.calls] == [EvaluationDraft, FactualFindingsDraft]
    assert result.result.judge_model == settings.practice_judge_model


def test_default_judge_factory_uses_configured_provider_model(monkeypatch, tmp_path):
    from backend.app.integrations import practice_runtime

    calls = []
    judge = SchemaQueueModel()

    def get_judge(**kwargs):
        calls.append(kwargs)
        return judge

    monkeypatch.setattr(practice_runtime, "get_llm", get_judge)
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'judge.db'}",
        practice_judge_provider="openrouter",
        practice_judge_model="deepseek/deepseek-v3.2",
    )
    service = build_practice_service(
        settings=settings, model_factory=SchemaQueueModel, retrieval_service=RecordingRetriever()
    )
    assert calls == []
    assert service._evaluator._model._invoker._model_factory() is judge
    assert calls == [{"provider": "openrouter", "model": "deepseek/deepseek-v3.2", "temperature": 0}]


def test_default_judge_rejects_generator_model(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'same.db'}",
        practice_judge_provider="openrouter",
        practice_judge_model="same-model",
        llm_provider="openrouter",
        model_name="same-model",
    )
    with pytest.raises(ValueError, match="must differ"):
        build_practice_service(settings=settings, retrieval_service=RecordingRetriever())


def test_practice_judge_environment_settings(monkeypatch):
    monkeypatch.setenv("PRACTICE_JUDGE_PROVIDER", "gemini")
    monkeypatch.setenv("PRACTICE_JUDGE_MODEL", "configured-judge")
    settings = Settings(_env_file=None)
    assert settings.practice_judge_provider == "gemini"
    assert settings.practice_judge_model == "configured-judge"


def test_startup_warns_for_each_unresolved_policy_without_network(monkeypatch, tmp_path, caplog):
    from backend.app.agents.roleplay.scenario_loader import ScenarioRepository
    from backend.app.integrations import practice_runtime
    from backend.app.integrations.practice_policy import OfflinePolicyRetriever

    class EmptyCorpus(OfflinePolicyRetriever):
        def __init__(self, paths):
            self.chunks = []

    monkeypatch.setattr(practice_runtime, "OfflinePolicyRetriever", EmptyCorpus)
    retriever = RecordingRetriever()
    build_practice_service(
        settings=Settings(database_url=f"sqlite:///{tmp_path / 'offline.db'}"),
        model_factory=SchemaQueueModel,
        judge_model_factory=SchemaQueueModel,
        retrieval_service=retriever,
    )
    scenarios = ScenarioRepository()
    expected_count = sum(len(scenarios.get(item.scenario_id).policy_expectations) for item in scenarios.list_public())
    assert caplog.text.count("Unresolved scenario policy") == expected_count
    assert retriever.queries == []
