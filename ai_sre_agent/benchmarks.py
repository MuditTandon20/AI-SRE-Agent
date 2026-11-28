"""Import bounded evaluation summaries; browser requests never execute adapters."""

import argparse
import hashlib
import json
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from ai_sre_agent.config import Settings
from ai_sre_agent.safety import redact


class BenchmarkSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    dataset_id: str = Field(min_length=1, max_length=150)
    dataset_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    provenance: str = Field(min_length=1, max_length=2000)
    model: str = Field(min_length=1, max_length=200)
    cases: int = Field(ge=1, le=1000000)
    accuracy: float | None = Field(default=None, ge=0, le=1)
    abstention: float | None = Field(default=None, ge=0, le=1)
    citation_validity: float | None = Field(default=None, ge=0, le=1)
    latency_p95_seconds: float | None = Field(default=None, ge=0)
    cost_usd: float | None = Field(default=None, ge=0)
    limitations: list[str] = Field(max_length=30)


def summaries(body):
    if "models" in body:
        if not isinstance(body["models"], dict) or len(body["models"]) > 100:
            raise ValueError("Invalid replay model summaries")
        return [
            BenchmarkSummary(
                dataset_id=body["dataset_id"],
                dataset_sha256=body["dataset_sha256"],
                provenance=body["provenance"],
                model=model,
                cases=metrics["runs"],
                accuracy=metrics["root_cause_accuracy"]["rate"],
                latency_p95_seconds=metrics["p95_inference_seconds"],
                cost_usd=metrics["total_cost_usd"],
                limitations=body["limitations"],
            )
            for model, metrics in body["models"].items()
        ]
    summary = BenchmarkSummary(
        dataset_id=body["dataset"],
        dataset_sha256=body["dataset_sha256"],
        provenance="Synthetic signature fixtures; not held-out real-world evidence",
        model=body.get("model") or body["provider"],
        cases=body["cases"],
        accuracy=body["top1_accuracy_nonambiguous"],
        abstention=body["correct_abstention_rate"],
        citation_validity=body["citation_validity"],
        latency_p95_seconds=body["latency_p95_seconds"],
        cost_usd=body["cost_usd"],
        limitations=body["limitations"],
    )
    return [summary]


def import_artifact(conn, path):
    if path.stat().st_size > 5 * 1024 * 1024:
        raise ValueError("Benchmark artifact exceeds 5 MiB")
    data = path.read_bytes()
    body = json.loads(data)
    records = summaries(body)
    imported = 0
    for record in records:
        result = conn.execute(
            "INSERT INTO benchmark_summaries(id,artifact_sha256,model,body) VALUES (%s,%s,%s,%s) "
            "ON CONFLICT(artifact_sha256,model) DO NOTHING RETURNING id",
            (
                uuid4(),
                hashlib.sha256(data).hexdigest(),
                record.model,
                Jsonb(redact(record.model_dump())),
            ),
        ).fetchone()
        imported += bool(result)
    return imported


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    args = parser.parse_args()
    try:
        settings = Settings.from_env()
        with psycopg.connect(**settings.connection_kwargs()) as conn:
            count = import_artifact(conn, args.artifact)
    except (OSError, ValueError, KeyError, TypeError, psycopg.Error) as exc:
        parser.exit(1, f"Benchmark import failed ({type(exc).__name__})\n")
    print(f"Imported {count} summaries")


if __name__ == "__main__":
    main()
