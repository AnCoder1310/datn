"""Validated access to the role-play scenario dataset."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from .contracts import EvaluationCriterion, ScenarioContract
from .voice_selector import persona_gender

logger = logging.getLogger(__name__)
_custom_write_lock = RLock()

DEFAULT_SCENARIO_PATH = Path(__file__).resolve().parents[4] / "data" / "scenarios" / "scenarios.json"


class ScenarioDatasetError(ValueError):
    """Raised when the scenario dataset cannot be parsed or validated."""


class ScenarioNotFoundError(LookupError):
    """Raised when a requested scenario identifier is not in the dataset."""


class ScenarioSummary(BaseModel):
    """Advisor-safe scenario metadata used by a scenario picker."""

    scenario_id: str
    is_custom: bool = False
    title: str
    difficulty: str
    target_skills: list[EvaluationCriterion]
    sales_channel: str | None = None
    training_objective: str | None = None
    scenario_version: str
    visible_context: str
    max_turns: int = Field(gt=0)
    voice_gender: Literal["male", "female"] | None = None
    outcome_labels: list[str] = Field(default_factory=list)

    @classmethod
    def from_scenario(cls, scenario: ScenarioContract) -> ScenarioSummary:
        return cls(
            scenario_id=scenario.scenario_id,
            title=scenario.title,
            difficulty=scenario.difficulty,
            target_skills=scenario.target_skills,
            sales_channel=scenario.sales_channel,
            training_objective=scenario.training_objective,
            scenario_version=scenario.scenario_version,
            visible_context=scenario.visible_context,
            max_turns=scenario.termination_conditions.max_turns,
            voice_gender=persona_gender(scenario.persona),
            outcome_labels=[outcome.label for outcome in scenario.acceptable_outcomes],
        )


class ScenarioRepository:
    """Load the complete dataset once and expose safe lookup operations."""

    def __init__(
        self,
        dataset_path: Path = DEFAULT_SCENARIO_PATH,
        custom_dataset_path: Path | None = None,
    ) -> None:
        self.dataset_path = dataset_path
        self.custom_dataset_path = custom_dataset_path or (dataset_path.parent / "custom_scenarios.json")
        self._scenarios = self._load(dataset_path)
        self._core_ids = frozenset(self._scenarios)
        try:
            self._scenarios.update(self._read_custom())
        except ScenarioDatasetError:
            logger.warning("Custom scenario file could not be loaded", exc_info=True)

    @staticmethod
    def _load(dataset_path: Path) -> dict[str, ScenarioContract]:
        try:
            raw_dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ScenarioDatasetError(f"cannot load scenario dataset {dataset_path}: {exc}") from exc

        if not isinstance(raw_dataset, list):
            raise ScenarioDatasetError("scenario dataset root must be a JSON array")

        scenarios: dict[str, ScenarioContract] = {}
        for index, raw_scenario in enumerate(raw_dataset):
            try:
                scenario = ScenarioContract.model_validate(raw_scenario)
            except ValidationError as exc:
                raise ScenarioDatasetError(f"invalid scenario at index {index}: {exc}") from exc
            if scenario.scenario_id in scenarios:
                raise ScenarioDatasetError(f"duplicate scenario_id: {scenario.scenario_id}")
            scenarios[scenario.scenario_id] = scenario

        if not scenarios:
            raise ScenarioDatasetError("scenario dataset must contain at least one scenario")
        return scenarios

    def get(self, scenario_id: str) -> ScenarioContract:
        try:
            return self._scenarios[scenario_id].model_copy(deep=True)
        except KeyError as exc:
            raise ScenarioNotFoundError(f"unknown scenario_id: {scenario_id}") from exc

    def list_public(self) -> list[ScenarioSummary]:
        with _custom_write_lock:
            return [ScenarioSummary.from_scenario(scenario).model_copy(update={"is_custom": key not in self._core_ids})
                    for key, scenario in self._scenarios.items()]

    def register(self, scenario: ScenarioContract, persist: bool = False) -> ScenarioSummary:
        """Register a validated scenario in memory and optionally persist it."""
        scenario = ScenarioContract.model_validate(scenario)
        with _custom_write_lock:
            if persist:
                if scenario.scenario_id in self._core_ids:
                    raise ValueError("Không thể ghi đè kịch bản mặc định.")
                custom = self._read_custom()
                custom[scenario.scenario_id] = scenario
                self._write_custom(custom)
            self._scenarios[scenario.scenario_id] = scenario
        return ScenarioSummary.from_scenario(scenario).model_copy(update={"is_custom": scenario.scenario_id not in self._core_ids})

    def _read_custom(self) -> dict[str, ScenarioContract]:
        try:
            raw = json.loads(self.custom_dataset_path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                raise ValueError("expected a JSON array")
            records = {}
            for item in raw:
                scenario = ScenarioContract.model_validate(item)
                if scenario.scenario_id in self._core_ids or scenario.scenario_id in records:
                    raise ValueError(f"duplicate scenario_id: {scenario.scenario_id}")
                records[scenario.scenario_id] = scenario
            return records
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            raise ScenarioDatasetError("Không thể đọc tệp kịch bản tùy chỉnh.") from exc

    def _write_custom(self, custom: dict[str, ScenarioContract]) -> None:
        path = self.custom_dataset_path
        payload = [scenario.model_dump(mode="json") for scenario in custom.values()]
        temporary_path = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temporary:
                temporary_path = Path(temporary.name)
                json.dump(payload, temporary, ensure_ascii=False, indent=2)
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_path, path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def delete_custom(self, scenario_id: str) -> bool:
        """Delete a custom scenario from memory and disk after persistence succeeds."""
        if scenario_id in self._core_ids:
            raise ValueError(f"Không thể xóa kịch bản mặc định cốt lõi của hệ thống ({scenario_id})")
        with _custom_write_lock:
            custom = self._read_custom()
            if scenario_id not in self._scenarios and scenario_id not in custom:
                raise ScenarioNotFoundError(f"unknown scenario_id: {scenario_id}")
            if scenario_id in custom:
                del custom[scenario_id]
                self._write_custom(custom)
            self._scenarios.pop(scenario_id, None)
        return True
