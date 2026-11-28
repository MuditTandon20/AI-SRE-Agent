import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from ai_sre_agent.optimization_evaluate import Experiment, p95, summarize


@pytest.fixture
def data():
    return json.loads(
        (Path(__file__).parents[1] / "examples/optimization-experiment.json").read_text()
    )


def test_performance_gains_do_not_pass_without_correctness_evidence(data):
    report = summarize(Experiment.model_validate(data))
    assert report["median_cpu_reduction_fraction"] == 0.25
    assert report["median_p95_latency_reduction_fraction"] == 0.25
    assert report["regression_test_success"] == {"successes": 10, "total": 10, "rate": 1.0}
    assert report["remediation_accuracy"]["rate"] is None
    assert report["rollback_reliability"]["rate"] is None
    assert report["results"][0]["status"] == "insufficient_evidence"


def test_failed_and_unverified_rollbacks_remain_in_denominator(data):
    trial = data["trials"][0]
    trial.update(remediation_correct=True, rollback_attempted=True, rollback_verified=True)
    for index, verified in enumerate([False, None], start=2):
        extra = copy.deepcopy(trial)
        extra.update(trial_id=str(index), rollback_verified=verified)
        data["trials"].append(extra)
    report = summarize(Experiment.model_validate(data))
    assert report["rollback_reliability"] == {"successes": 1, "total": 3, "rate": 1 / 3}
    assert report["unverified_rollback_attempts"] == 1
    assert [row["status"] for row in report["results"]] == [
        "passed",
        "failed",
        "insufficient_evidence",
    ]


@pytest.mark.parametrize(
    "field,value",
    [
        ("regression_tests_passed", 11),
        ("rollback_verified", True),
        ("remediation_correct", "true"),
        ("regression_tests_total", -1),
    ],
)
def test_invalid_evidence_rejected(data, field, value):
    data["trials"][0][field] = value
    with pytest.raises(ValidationError):
        Experiment.model_validate(data)


@pytest.mark.parametrize("value", [-1.0, float("nan"), float("inf")])
def test_invalid_measurements_rejected(data, value):
    data["trials"][0]["candidate"]["latency_ms"][0] = value
    with pytest.raises(ValidationError):
        Experiment.model_validate(data)


def test_duplicate_trials_and_missing_samples_rejected(data):
    data["trials"].append(copy.deepcopy(data["trials"][0]))
    with pytest.raises(ValidationError, match="unique"):
        Experiment.model_validate(data)
    data["trials"].pop()
    data["trials"][0]["candidate"]["latency_ms"].pop()
    with pytest.raises(ValidationError, match="one latency"):
        Experiment.model_validate(data)


def test_zero_baseline_has_no_percentage_and_worse_performance_fails(data):
    data["trials"][0]["baseline"]["cpu_seconds"] = 0.0
    report = summarize(Experiment.model_validate(data))
    assert report["median_cpu_reduction_fraction"] is None
    assert report["results"][0]["status"] == "failed"


def test_nearest_rank_p95():
    assert p95(list(range(1, 21))) == 19
