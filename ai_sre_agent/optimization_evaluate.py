"""Evaluate recorded optimization experiments without executing candidate changes."""

import argparse
import json
import math
import statistics
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Measurement(Record):
    cpu_seconds: float = Field(ge=0)
    completed_requests: int = Field(gt=0)
    latency_ms: list[float] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_latencies(self):
        if any(value < 0 for value in self.latency_ms):
            raise ValueError("latency_ms values must be nonnegative")
        if len(self.latency_ms) != self.completed_requests:
            raise ValueError("Record one latency per completed request")
        return self


class Trial(Record):
    trial_id: str = Field(min_length=1)
    scenario: str = Field(min_length=1)
    candidate_revision: str = Field(min_length=1)
    baseline_revision: str = Field(min_length=1)
    workload: str = Field(min_length=1)
    hardware: str = Field(min_length=1)
    baseline: Measurement
    candidate: Measurement
    regression_tests_total: int = Field(ge=0)
    regression_tests_passed: int = Field(ge=0)
    remediation_correct: StrictBool | None = None
    rollback_attempted: StrictBool = False
    rollback_verified: StrictBool | None = None

    @model_validator(mode="after")
    def consistent_results(self):
        if self.regression_tests_passed > self.regression_tests_total:
            raise ValueError("Passed tests cannot exceed total tests")
        if not self.rollback_attempted and self.rollback_verified is not None:
            raise ValueError("Rollback verification requires an attempted rollback")
        return self


class Experiment(Record):
    schema_version: int = 1
    trials: list[Trial] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_experiment(self):
        if self.schema_version != 1:
            raise ValueError("Unsupported schema_version")
        ids = [trial.trial_id for trial in self.trials]
        if len(ids) != len(set(ids)):
            raise ValueError("trial_id must be unique")
        return self


def p95(values):
    """Nearest-rank percentile, calculated within each measurement window."""
    return sorted(values)[math.ceil(len(values) * 0.95) - 1]


def reduction(baseline, candidate):
    return (baseline - candidate) / baseline if baseline else None


def rate(successes, total):
    return {"successes": successes, "total": total, "rate": successes / total if total else None}


def summarize(experiment: Experiment):
    rows = []
    for trial in experiment.trials:
        before, after = trial.baseline, trial.candidate
        cpu_before = before.cpu_seconds / before.completed_requests
        cpu_after = after.cpu_seconds / after.completed_requests
        latency_before, latency_after = p95(before.latency_ms), p95(after.latency_ms)
        checks = [
            cpu_after <= cpu_before,
            latency_after <= latency_before,
            trial.regression_tests_passed == trial.regression_tests_total
            if trial.regression_tests_total
            else None,
            trial.remediation_correct,
            trial.rollback_verified if trial.rollback_attempted else None,
        ]
        rows.append(
            {
                "trial_id": trial.trial_id,
                "scenario": trial.scenario,
                "baseline_cpu_seconds_per_request": cpu_before,
                "candidate_cpu_seconds_per_request": cpu_after,
                "cpu_reduction_fraction": reduction(cpu_before, cpu_after),
                "baseline_p95_latency_ms": latency_before,
                "candidate_p95_latency_ms": latency_after,
                "p95_latency_reduction_fraction": reduction(latency_before, latency_after),
                "status": "failed"
                if False in checks
                else "insufficient_evidence"
                if None in checks
                else "passed",
            }
        )
    trials = experiment.trials
    reviews = [
        trial.remediation_correct for trial in trials if trial.remediation_correct is not None
    ]
    rollbacks = [trial for trial in trials if trial.rollback_attempted]
    cpu_changes = [row["cpu_reduction_fraction"] for row in rows]
    latency_changes = [row["p95_latency_reduction_fraction"] for row in rows]
    return {
        "schema_version": 1,
        "dataset": "recorded-optimization-experiments-v1",
        "trials": len(trials),
        "median_cpu_reduction_fraction": statistics.median(cpu_changes)
        if all(value is not None for value in cpu_changes)
        else None,
        "median_p95_latency_reduction_fraction": statistics.median(latency_changes)
        if all(value is not None for value in latency_changes)
        else None,
        "regression_test_success": rate(
            sum(trial.regression_tests_passed for trial in trials),
            sum(trial.regression_tests_total for trial in trials),
        ),
        "remediation_accuracy": rate(sum(reviews), len(reviews)),
        "unreviewed_remediations": len(trials) - len(reviews),
        "rollback_reliability": rate(
            sum(trial.rollback_verified is True for trial in rollbacks), len(rollbacks)
        ),
        "unverified_rollback_attempts": sum(trial.rollback_verified is None for trial in rollbacks),
        "unattempted_rollbacks": len(trials) - len(rollbacks),
        "results": rows,
        "evidence": experiment.model_dump(),
        "limitations": [
            "Imported measurements and reviews are not independently verified",
            "Compare matched workload, hardware, window, and request/error accounting",
            "CPU covers the measured service scope, not necessarily the whole system",
            "Per-trial p95 values are not a pooled request percentile",
            "Passing requires no CPU/latency increase and all three correctness checks",
            "This report does not authorize or execute deployments",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, default=Path("artifacts/optimizations.json"))
    args = parser.parse_args()
    try:
        experiment = Experiment.model_validate_json(args.input.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        parser.error(str(exc))
    report = summarize(experiment)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {key: value for key, value in report.items() if key not in {"evidence", "results"}},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
