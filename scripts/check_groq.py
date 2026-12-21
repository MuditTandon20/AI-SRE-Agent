"""Run the real agent loop against Groq on a few fixture incidents. No database needed.

    python scripts/check_groq.py

Asks for the Groq key without displaying it and keeps it in .ai-sre-demo/groq.env in your
home folder so that the check can be repeated. Delete that file to forget the key.
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values
from hidden_input import ask, from_clipboard

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_sre_agent import agent  # noqa: E402
from ai_sre_agent.config import Settings  # noqa: E402
from ai_sre_agent.connectors import BoundedHTTP, ConnectorError, Connectors  # noqa: E402
from ai_sre_agent.domain import utcnow  # noqa: E402
from ai_sre_agent.fixture_evidence import TOOLS  # noqa: E402
from ai_sre_agent.providers import GroqProvider, check_citations  # noqa: E402
from ai_sre_agent.safety import redact  # noqa: E402
from ai_sre_agent.scenarios import expected_outcome  # noqa: E402

# Outside the repository, which may sit in a synced folder.
KEY_FILE = Path.home() / ".ai-sre-demo" / "groq.env"
KEY = r"gsk_[A-Za-z0-9]{20,}"


class KeepErrors(httpx.HTTPTransport):
    """Remember why a request was refused; the app itself records only the status code."""

    last = ""

    def handle_request(self, request):
        response = super().handle_request(request)
        if response.status_code >= 400:
            text = response.read().decode(errors="replace")
            try:
                text = json.loads(text)["error"]["message"]
            except (ValueError, KeyError, TypeError):
                pass
            self.last = str(redact(text))[:600]
        return response


def accepted(key):
    """Listing models needs a valid key but uses none of the daily requests."""
    try:
        response = httpx.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": "Bearer " + key},
            timeout=20,
        )
    except httpx.HTTPError as exc:
        raise SystemExit(f"Could not reach Groq ({type(exc).__name__}).") from None
    return response.status_code != 401


def load_key(clipboard=False):
    if clipboard:
        key = from_clipboard(KEY, "a Groq key, which starts with gsk_")
        if not accepted(key):
            raise SystemExit("Groq rejected the copied key. Create a new one and copy it.")
        return save(key)
    saved = dotenv_values(KEY_FILE).get("GROQ_API_KEY") if KEY_FILE.exists() else None
    if saved and re.fullmatch(KEY, saved) and accepted(saved):
        return saved
    while not accepted(key := ask("Groq API key", KEY, "a key that starts with gsk_")):
        print("Groq rejected that key. Create a new one and paste it here.")
    return save(key)


def save(key):
    print("Groq accepted the key. Testing the agent loop, which can take a few minutes.")
    KEY_FILE.parent.mkdir(exist_ok=True)
    KEY_FILE.write_text(f"GROQ_API_KEY={key}\n", encoding="utf-8")
    KEY_FILE.chmod(0o600)
    return key


def investigate(provider, connectors, scenario, max_calls):
    incident = {
        "title": "Checkout degraded",
        "symptom": "Customers report that checkout is failing or slow. Cause unknown.",
        "severity": "SEV2",
        "service": "demo-service",
        "environment": "public-demo",
        "path": "/checkout",
        "detected_at": utcnow(),
    }
    tools = {"query_logs": lambda: connectors.fixture(incident, scenario)}
    for name in TOOLS:
        tools[name] = lambda name=name: connectors.fixture_tool(incident, scenario, name)
    tools["search_runbooks"] = lambda: connectors.runbooks(incident)
    transcript, evidence, used, tokens = agent.opening(incident), [], [], 0
    for turn in range(1, max_calls + 1):
        available = [name for name in tools if name not in used]
        call, arguments, output, usage = agent.choose(
            provider,
            transcript,
            available,
            evidence,
            final=not available or turn == max_calls,
            closed_labels=True,
        )
        tokens += usage.get("total_tokens") or 0
        if call["name"] == agent.SUBMIT:
            analysis = agent.submitted(arguments)
            check_citations(analysis, evidence)
            cause = analysis.hypotheses[0].cause if analysis.hypotheses else None
            return cause, used, tokens, turn
        items = tools[call["name"]]()
        used.append(call["name"])
        evidence += items
        transcript = transcript + output + [agent.tool_result(call, items, None)]
    raise ValueError("No answer within the call limit")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="openai/gpt-oss-20b")
    parser.add_argument("--clipboard", action="store_true", help="use the key you just copied")
    parser.add_argument("--max-output-tokens", type=int, default=2000)
    parser.add_argument(
        "scenarios", nargs="*", default=["database_pool", "high_cpu_missing", "crash_loop"]
    )
    args = parser.parse_args()
    settings = Settings(
        postgres_db="unused",
        postgres_user="unused",
        postgres_password="unused",
        llm_provider="groq",
        llm_agent_loop=True,
        groq_api_key=load_key(args.clipboard),
        openai_model=args.model,
        openai_reasoning_effort="low",
        max_output_tokens=args.max_output_tokens,
    )
    transport = KeepErrors()
    http = BoundedHTTP(
        settings.model_timeout_seconds, settings.max_response_bytes, transport=transport
    )
    provider, connectors = GroqProvider(settings, http), Connectors(settings)
    working = 0
    for scenario in args.scenarios:
        started, transport.last = time.monotonic(), ""
        try:
            cause, used, tokens, calls = investigate(provider, connectors, scenario, 6)
            working += 1
            verdict = "right" if cause == expected_outcome(scenario) else "wrong"
            print(
                f"{scenario}: {cause or 'abstained'} ({verdict}), {calls} requests, {tokens} tokens"
            )
            print(f"  evidence chosen: {', '.join(used) or 'none'}")
        except (ConnectorError, ValueError) as exc:
            # Validation errors can echo model text, so print only the type.
            detail = str(exc) if isinstance(exc, ConnectorError) else type(exc).__name__
            print(f"{scenario}: FAILED ({detail}) {transport.last}")
        print(f"  {time.monotonic() - started:.1f} s", flush=True)
    print(f"\nAgent loop finished on {working} of {len(args.scenarios)} incidents.")
    return 0 if working == len(args.scenarios) else 1


if __name__ == "__main__":
    raise SystemExit(main())
