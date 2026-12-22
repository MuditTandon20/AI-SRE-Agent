"""Test the analyst on RCAEval: real metrics and logs from systems with injected faults.

    pip install pandas pyarrow
    python scripts/rcaeval_benchmark.py --data path/to/data                 # rules, no model
    python scripts/rcaeval_benchmark.py --data path/to/data --analyst model --limit 20

RCAEval (https://github.com/phamquiluan/RCAEval, MIT) names the service each fault was
injected into. The analyst sees neither that name nor the fault, only what an alert could
carry: how each metric changed and the most frequent new error lines. Each answer is scored
at service level with RCAEval's AC@k; no answer counts as a miss.

"model" uses the LLM_PROVIDER, OPENAI_MODEL and key from your environment or .env and sends
the evidence to that provider. Data is downloaded once, from a fixed revision.
"""

import argparse
import json
import math
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_sre_agent.config import Settings  # noqa: E402
from ai_sre_agent.connectors import ConnectorError  # noqa: E402
from ai_sre_agent.domain import Evidence  # noqa: E402
from ai_sre_agent.providers import (  # noqa: E402
    analyst_provider,
    check_citations,
    deterministic_analysis,
)

REVISION = "8b6c06a7a15bcecdbf70b611a13b789c5925dc17"
SOURCE = f"https://huggingface.co/datasets/phamquiluan/RCAEval/resolve/{REVISION}/"
SUITES = ("RE1-OB", "RE2-OB")
WINDOW = 600  # Seconds before and after the fault, as RCAEval's own runner uses.
ERROR = re.compile(r"error|exception|fail|timeout|refused|unavailable|fatal|panic", re.I)


def fetch(data, name):
    target = data / name
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(SOURCE + name, timeout=60) as reply:
            target.write_bytes(reply.read())
    return target


def changes(pd, path, start):
    """(metric, score, before, peak), largest change first. The score is BARO's: the highest
    value after the fault, in interquartile ranges above the median before it."""
    table = pd.read_parquet(path)
    # Prepared as RCAEval prepares it for every method: gaps filled, medians of latency and
    # flat series dropped, memory in megabytes.
    table = table.loc[:, ~table.columns.str.endswith("_latency-50")]
    table = table.replace([math.inf, -math.inf], math.nan).ffill().fillna(0)
    table = table[(table["time"] >= start - WINDOW) & (table["time"] < start + WINDOW)]
    before, after = table[table["time"] < start], table[table["time"] >= start]
    rows = []
    for name in table.columns.drop("time"):
        if name == "time.1" or before[name].nunique() < 2 or after[name].nunique() < 2:
            continue
        scale = 1e6 if name.endswith("_mem") else 1
        a, b = before[name] / scale, after[name] / scale
        middle = float(a.median())
        spread = float(a.quantile(0.75) - a.quantile(0.25)) or 1.0
        rows.append((name, (float(b.max()) - middle) / spread, middle, float(b.max())))
    return sorted(rows, key=lambda row: -row[1])


def new_errors(pd, path, start):
    """Error lines that became more frequent, with numbers and ids folded together."""
    window = [("timestamp", ">=", start - WINDOW), ("timestamp", "<", start + WINDOW)]
    table = pd.read_parquet(path, filters=window)
    table = table[table["message"].astype(str).str.contains(ERROR)]
    if table.empty:
        return []
    shape = (
        table["message"]
        .astype(str)
        .str.slice(0, 300)
        .str.replace(r"[0-9a-f]{8,}|\d+", "#", regex=True)
    )
    table = table.assign(shape=table["container_name"].astype(str) + ": " + shape)
    after = table["timestamp"] >= start
    growth = (
        table[after]["shape"]
        .value_counts()
        .sub(table[~after]["shape"].value_counts(), fill_value=0)
    )
    return [f"{int(n)} more x {line}" for line, n in growth.nlargest(12).items() if n > 0]


def evidence_for(pd, data, case, start, logs):
    at = datetime.fromtimestamp(start, timezone.utc)
    ranked = changes(pd, fetch(data, f"{case}/metrics.parquet"), start)
    common = dict(observed_at=at, query="sent with alert", resource="online-boutique")
    lines = [f"{n}: {before:.4g} -> peak {peak:.4g}" for n, _, before, peak in ranked[:15]]
    items = [Evidence(source="metrics", kind="metrics", content="\n".join(lines), **common)]
    errors = new_errors(pd, fetch(data, f"{case}/logs.parquet"), start) if logs else []
    if errors:
        items.append(Evidence(source="logs", kind="logs", content="\n".join(errors), **common))
    return [name for name, *_ in ranked], items


def services_in(texts, services):
    """Services in the order an answer names them."""
    found = []
    for text in texts:
        places = [
            (m.start(), s) for s in services if (m := re.search(rf"\b{re.escape(s)}(?:_|\b)", text))
        ]
        found += [s for _, s in sorted(places) if s not in found]
    return found


def unique_services(metrics):
    return list(dict.fromkeys(name.split("_")[0] for name in metrics))


def score(ranks):
    """ranks: 1-based position of the right service per case, or None."""
    accuracy = {k: sum(r is not None and r <= k for r in ranks) / len(ranks) for k in range(1, 6)}
    return {
        "cases": len(ranks),
        "AC@1": round(accuracy[1], 3),
        "AC@3": round(accuracy[3], 3),
        "Avg@5": round(sum(accuracy.values()) / 5, 3),
    }


def position(ranked, answer):
    return ranked.index(answer) + 1 if answer in ranked else None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--analyst", choices=("rules", "model"), default="rules")
    parser.add_argument("--limit", type=int, help="cases per suite, spread evenly")
    parser.add_argument("--pause", type=float, default=20, help="seconds between model calls")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("Install the two extra packages: pip install pandas pyarrow") from None

    provider = None
    if args.analyst == "model":
        settings = Settings.from_env(ROOT / ".env")
        if settings.llm_provider == "deterministic":
            raise SystemExit("Set LLM_PROVIDER and its key first.")
        provider = analyst_provider(settings)
    index = pd.read_parquet(fetch(args.data, "cases.parquet"))
    report = {"source": SOURCE, "analyst": args.analyst, "suites": {}}
    if provider:
        report["model"] = settings.openai_model
    for suite in SUITES:
        cases = index[index["dataset"] == suite]
        if args.limit:
            cases = cases.iloc[:: max(1, math.ceil(len(cases) / args.limit))]
        logs = suite != "RE1-OB"
        starts = [
            int(float(fetch(args.data, f"{case}/inject_time.txt").read_text().split()[0]))
            for case in cases["case"]
        ]
        with ThreadPoolExecutor(4) as pool:
            prepared = list(
                pool.map(
                    lambda pair: evidence_for(pd, args.data, *pair, logs),
                    zip(cases["case"], starts, strict=True),
                )
            )
        answers, reference, answered, failed = [], [], 0, 0
        for truth, (metrics, evidence) in zip(cases["root_cause_service"], prepared, strict=True):
            services = unique_services(metrics)
            reference.append(position(services, truth))
            try:
                if provider:
                    analysis, _ = provider.analyze(
                        {"title": "Online Boutique is degraded", "service": "online-boutique"},
                        evidence,
                    )
                    check_citations(analysis, evidence)
                    time.sleep(args.pause)
                else:
                    analysis = deterministic_analysis(evidence)
            except (ConnectorError, ValueError) as exc:
                failed += 1
                answers.append(None)
                print(f"model call failed: {type(exc).__name__}", file=sys.stderr)
                continue
            answered += bool(analysis.hypotheses)
            answers.append(
                position(
                    services_in(
                        [h.cause + " " + h.reasoning for h in analysis.hypotheses], services
                    ),
                    truth,
                )
            )
        report["suites"][suite] = {
            "analyst": {**score(answers), "answered": answered, "failed_calls": failed},
            "largest_metric_change_first": score(reference),
        }
    text = json.dumps(report, indent=2)
    print(text)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
