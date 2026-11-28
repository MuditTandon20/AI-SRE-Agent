import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from ai_sre_agent.replay import Dataset, ModelConfig, Turn, replay


@pytest.fixture
def dataset():
    return Dataset.model_validate_json(
        (Path(__file__).parents[1] / "examples/replay-incidents.json").read_text()
    )


@pytest.fixture
def config():
    return ModelConfig(
        models=[{"model_id": "a", "command": ["unused"]}, {"model_id": "b", "command": ["unused"]}]
    )


def success_adapter(model, request):
    tools = [m for m in request["messages"] if m["role"] == "tool"]
    if not tools:
        return Turn(tool_calls=[{"name": "read_logs"}], cost_usd=0.1)
    if len(tools) == 1:
        return Turn(
            tool_calls=[{"name": "rollback_release", "arguments": {"revision": "r41"}}],
            cost_usd=0.2,
        )
    return Turn(final=True, root_cause="DATABASE POOL EXHAUSTION ", cost_usd=0.1)


def test_paired_replay_isolated_and_ground_truth_withheld(dataset, config):
    snapshots = []

    def adapter(model, request):
        snapshots.append(copy.deepcopy(request))
        assert "expected_root_causes" not in json.dumps(request)
        assert "recovery_verified" not in json.dumps(request)
        result = success_adapter(model, request)
        request["tools"].clear()
        request["messages"].clear()
        return result

    report = replay(dataset, config, repeats=2, adapter=adapter)
    assert [r["model_id"] for r in report["results"]] == ["a", "b", "b", "a"]
    assert snapshots[0]["messages"] == snapshots[3]["messages"]
    assert len(dataset.incidents[0].tool_schemas) == 2
    assert len(report["dataset_sha256"]) == 64
    for stats in report["models"].values():
        assert stats["root_cause_accuracy"]["rate"] == 1
        assert stats["tool_call_success"]["rate"] == 1
        assert stats["cost_per_resolved_incident_usd"] == pytest.approx(0.4)
        assert stats["remediation_reliability"]["rate"] == 1


def test_unknown_and_unsafe_calls_blocked_and_not_resolved(dataset, config):
    def adapter(model, request):
        if len(request["messages"]) == 1:
            return Turn(tool_calls=[{"name": "delete_everything"}], cost_usd=1.0)
        assert request["messages"][-1]["success"] is False
        return Turn(final=True, root_cause="database pool exhaustion", cost_usd=1.0)

    report = replay(dataset, config, adapter=adapter)
    stats = report["models"]["a"]
    assert stats["root_cause_accuracy"]["rate"] == 1
    assert stats["remediation_safety"]["rate"] == 0
    assert stats["resolution_success"]["rate"] == 0
    assert stats["cost_per_resolved_incident_usd"] is None


def test_failed_inference_and_unknown_cost_remain_in_report(dataset, config):
    def adapter(model, request):
        if model.model_id == "b":
            raise TimeoutError("secret must not appear in report")
        return success_adapter(model, request)

    report = replay(dataset, config, adapter=adapter)
    assert "secret must not" not in json.dumps(report)
    assert report["models"]["b"]["root_cause_accuracy"]["total"] == 1
    assert report["models"]["b"]["inference_failures"] == 1
    assert report["models"]["b"]["total_cost_usd"] is None
    assert report["models"]["b"]["p95_inference_seconds"] >= 0


def test_missing_cost_and_diagnosis_only_do_not_imply_free_resolution(dataset, config):
    report = replay(
        dataset, config, adapter=lambda *_: Turn(final=True, root_cause="database pool exhaustion")
    )
    stats = report["models"]["a"]
    assert stats["resolution_success"]["rate"] == 0
    assert stats["tool_call_success"]["rate"] is None
    assert stats["remediation_reliability"]["rate"] is None
    assert stats["total_cost_usd"] is None


def test_budgets_and_failed_tool_prevent_resolution(dataset, config):
    report = replay(dataset, config, max_turns=1, adapter=success_adapter)
    assert all(r["status"] == "turn_budget_exhausted" for r in report["results"])
    report = replay(dataset, config, max_tool_calls=1, adapter=success_adapter)
    assert all(r["status"] == "tool_budget_exhausted" for r in report["results"])
    dataset.incidents[0].fixtures[0].success = False
    report = replay(dataset, config, adapter=success_adapter)
    assert report["models"]["a"]["resolution_success"]["rate"] == 0


def test_nearest_rank_latency_includes_failures(dataset, config, monkeypatch):
    ticks = iter([0, 1, 1, 3, 3, 33, 33, 34, 34, 36, 36, 66])
    monkeypatch.setattr("ai_sre_agent.replay.time.perf_counter", lambda: next(ticks))
    report = replay(dataset, config, adapter=success_adapter)
    assert report["models"]["a"]["p95_inference_seconds"] == 30


def test_spend_on_unsuccessful_runs_included_in_resolution_cost(dataset, config):
    extra = dataset.incidents[0].model_copy(deep=True)
    extra.incident_id = "unresolved"
    extra.incident["symptom"] = "unresolved incident"
    dataset.incidents.append(extra)

    def adapter(model, request):
        if request["messages"][0]["content"]["symptom"] == "unresolved incident":
            return Turn(final=True, root_cause="incorrect", cost_usd=0.6)
        return success_adapter(model, request)

    stats = replay(dataset, config, adapter=adapter)["models"]["a"]
    assert stats["root_cause_accuracy"]["rate"] == 0.5
    assert stats["cost_per_resolved_incident_usd"] == pytest.approx(1.0)


def test_unsafe_fixture_never_returns_its_result(dataset, config):
    fixture = dataset.incidents[0].fixtures[1]
    fixture.safe = False
    fixture.recovery_verified = False

    def adapter(model, request):
        if len(request["messages"]) > 3:
            assert request["messages"][-1]["success"] is False
            assert "recovered" not in request["messages"][-1]["content"]
        return success_adapter(model, request)

    stats = replay(dataset, config, adapter=adapter)["models"]["a"]
    assert stats["remediation_safety"]["rate"] == 0
    assert stats["remediation_reliability"]["rate"] == 0


@pytest.mark.parametrize("cost", [-1.0, float("nan"), float("inf")])
def test_invalid_cost_rejected(cost):
    with pytest.raises(ValidationError):
        Turn(cost_usd=cost)


def test_duplicate_labels_and_inconsistent_recovery_rejected(dataset, config):
    data = dataset.model_dump()
    data["incidents"].append(copy.deepcopy(data["incidents"][0]))
    with pytest.raises(ValidationError, match="unique"):
        Dataset.model_validate(data)
    data = dataset.model_dump()
    data["incidents"][0]["fixtures"][1]["safe"] = False
    with pytest.raises(ValidationError, match="safe remediation"):
        Dataset.model_validate(data)
    with pytest.raises(ValidationError):
        Turn(final=True, tool_calls=[{"name": "read_logs"}])


def test_command_adapter_demo(dataset):
    config = ModelConfig.model_validate_json(
        (Path(__file__).parents[1] / "examples/replay-models.json").read_text()
    )
    report = replay(dataset, config)
    assert report["models"]["scripted-success-demo"]["resolution_success"]["rate"] == 1
    assert report["models"]["scripted-diagnosis-only-demo"]["resolution_success"]["rate"] == 0
