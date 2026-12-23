import json

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ai_sre_agent import agent
from ai_sre_agent.app import create_app
from ai_sre_agent.config import ConfigurationError, Settings
from ai_sre_agent.connectors import ConnectorError, Connectors
from ai_sre_agent.domain import Report
from ai_sre_agent.fixture_evidence import TOOLS, observation
from ai_sre_agent.migrate import apply_migrations
from ai_sre_agent.providers import SIGNATURES, GroqProvider, OpenAIProvider
from ai_sre_agent.public_demo import KEEP_RUNS, readable, run_batch, tick
from ai_sre_agent.safety import BudgetExceeded
from ai_sre_agent.scenarios import scenario_names
from ai_sre_agent.spend import SpendLedger, usage_cost
from ai_sre_agent.store import Store
from ai_sre_agent.worker import run_once

USAGE = {"input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200}


class FakeOpenAI:
    """Answers the Responses API from a script of tool names, validating each request."""

    def __init__(self, script, analysis=None, fail_at=None):
        self.script, self.analysis, self.fail_at = list(script), analysis, fail_at
        self.bodies, self.timeout = [], 10

    def json(self, method, url, *, params=None, headers=None, body=None):
        assert (method, url) == ("POST", "https://api.openai.com/v1/responses")
        self.bodies.append(json.loads(json.dumps(body)))
        if self.fail_at == len(self.bodies):
            raise ConnectorError("HTTP 500")
        assert body["store"] is False and body["parallel_tool_calls"] is False
        # Every earlier call must be answered, and its reasoning item replayed before it.
        calls = [x["call_id"] for x in body["input"] if x.get("type") == "function_call"]
        outputs = [x for x in body["input"] if x.get("type") == "function_call_output"]
        assert calls == [x["call_id"] for x in outputs]
        assert len([x for x in body["input"] if x.get("type") == "reasoning"]) == len(calls)
        offered = [tool["name"] for tool in body["tools"]]
        forced = body["tool_choice"] != "required"
        name = "submit_analysis" if forced else self.script.pop(0)
        arguments = {"reason": f"Check {name}"}
        if name == "submit_analysis":
            evidence = [e for x in outputs for e in json.loads(x["output"])["evidence"]]
            arguments = self.analysis(evidence)
        else:
            assert name in offered
        return {
            "status": "completed",
            "output": [
                {"type": "reasoning", "id": f"rs_{len(self.bodies)}", "encrypted_content": "x"},
                {
                    "type": "function_call",
                    "id": f"fc_{len(self.bodies)}",
                    "call_id": f"call_{len(self.bodies)}",
                    "name": name,
                    "arguments": json.dumps(arguments),
                },
            ],
            "usage": USAGE,
        }


def pool_exhaustion(evidence):
    ids = [item["id"] for item in evidence if item["kind"] in {"logs", "metrics", "traces"}]
    return {
        "summary": "The connection pool is full.",
        "outcome": "hypotheses",
        "hypotheses": [
            {
                "cause": "database pool exhaustion",
                "reasoning": "Every connection is in use and callers are waiting.",
                "supporting_evidence": ids,
                "contradicting_evidence": [],
                "confidence": "high",
            }
        ],
        "missing_evidence": [],
        "recommendations": [],
    }


@pytest.fixture
def demo(settings, database_pool):
    pool, conn = database_pool
    apply_migrations(conn)
    settings.api_token = SecretStr("console-to-api-token")
    settings.public_demo = True
    settings.llm_provider = "openai"
    settings.llm_agent_loop = True
    settings.openai_api_key = SecretStr("test-key")
    settings.openai_model = "test-model"
    settings.llm_input_usd_per_mtok, settings.llm_output_usd_per_mtok = 1.0, 5.0
    settings.llm_daily_usd_cap, settings.llm_total_usd_cap = 1.0, 5.0
    settings.max_model_calls = 6
    with TestClient(create_app(settings, pool_factory=lambda _: pool)) as client:
        client.headers["Authorization"] = "Bearer console-to-api-token"
        yield client, Store(pool), conn, settings


def queue(store, settings, conn, scenario="database_pool"):
    incident = conn.execute(
        "INSERT INTO incidents(title,path,symptom,severity) "
        "VALUES ('Checkout degraded','/checkout','slow','SEV2') RETURNING id"
    ).fetchone()[0]
    return store.enqueue(incident, settings, scenario)["id"]


def run(store, settings, api):
    connectors = Connectors(settings, http=api)
    assert run_once(store, settings, connectors)


@pytest.mark.integration
def test_model_chooses_tools_then_submits_with_cost_and_baseline(demo):
    client, store, conn, settings = demo
    run_id = queue(store, settings, conn)
    api = FakeOpenAI(["query_metrics", "query_logs", "submit_analysis"], pool_exhaustion)
    run(store, settings, api)
    report = Report.model_validate(store.report(run_id))
    usage = report.usage["provider_usage"]
    assert report.provider == "openai" and report.model == "test-model"
    assert report.prompt_version == "agent-2"
    assert [step["tool"] for step in usage["steps"]] == ["query_metrics", "query_logs"]
    assert usage["steps"][0]["reason"] == "Check query_metrics"
    assert [e.source for e in report.evidence] == ["fixture:query_metrics", "fixture:logs"]
    assert usage["baseline"] == {"outcome": "hypotheses", "cause": "database pool exhaustion"}
    assert report.usage["cost_usd"] == pytest.approx(3 * (1000 * 1 + 200 * 5) / 1e6)
    assert report.usage["tool_calls"] == 2 and report.usage["model_calls"] == 3
    # A used tool is not offered twice, and the first request reveals no scenario or answer.
    assert "query_metrics" not in [t["name"] for t in api.bodies[1]["tools"]]
    assert "database_pool" not in json.dumps(api.bodies[0]["input"])
    spent = conn.execute("SELECT usd,calls FROM llm_spend").fetchone()
    assert float(spent[0]) == pytest.approx(report.usage["cost_usd"]) and spent[1] == 3


@pytest.mark.integration
@pytest.mark.parametrize(
    "limits,collected", [({"max_model_calls": 3}, 2), ({"max_tool_calls": 1}, 1)]
)
def test_exhausted_budget_forces_submission(demo, limits, collected):
    _, store, conn, settings = demo
    for name, value in limits.items():
        setattr(settings, name, value)
    run_id = queue(store, settings, conn)
    api = FakeOpenAI(["query_logs", "query_metrics", "query_traces"], pool_exhaustion)
    run(store, settings, api)
    report = Report.model_validate(store.report(run_id))
    assert report.provider == "openai" and len(report.evidence) == collected
    assert api.bodies[-1]["tool_choice"] == {"type": "function", "name": "submit_analysis"}
    assert [t["name"] for t in api.bodies[-1]["tools"]] == ["submit_analysis"]


@pytest.mark.integration
@pytest.mark.parametrize("fail_at", [1, 3])
def test_api_failure_falls_back_to_labelled_rules(demo, fail_at):
    _, store, conn, settings = demo
    run_id = queue(store, settings, conn)
    run(store, settings, FakeOpenAI(["query_traces", "query_logs"], fail_at=fail_at))
    report = Report.model_validate(store.report(run_id))
    assert report.provider == "deterministic" and report.model is None
    assert report.analysis.hypotheses[0].cause == "database pool exhaustion"
    assert report.usage["provider_usage"]["fallback"] == {
        "from": "openai",
        "reason": "ConnectorError",
    }
    assert any("rules baseline used instead" in text for text in report.limitations)
    sources = [item.source for item in report.evidence]
    assert len(sources) == len(set(sources))


class Killed(BaseException):
    """Stands in for a dead process: the worker's `except Exception` never sees it."""


def expire_lease(conn):
    conn.execute("UPDATE investigations SET lease_until=now()-interval '1 second'")


@pytest.mark.integration
@pytest.mark.parametrize(
    "crash_in,tool_calls,model_calls",
    # Only the interrupted call is repeated, and both tries count towards the budget.
    [("decide", 2, 4), ("act", 3, 3)],
)
def test_crash_inside_the_loop_resumes_at_the_interrupted_step(
    demo, monkeypatch, crash_in, tool_calls, model_calls
):
    _, store, conn, settings = demo
    run_id = queue(store, settings, conn)
    api = FakeOpenAI(["query_metrics", "query_logs", "submit_analysis"], pool_exhaustion)
    owner, method = (api, "json") if crash_in == "decide" else (Connectors, "fixture")
    original, crashed = getattr(owner, method), []

    def dies_once(*args, **kwargs):
        # In "decide" the first model turn succeeds, so there is progress to lose.
        if not crashed and (crash_in == "act" or api.bodies):
            crashed.append(True)
            raise Killed
        return original(*args, **kwargs)

    monkeypatch.setattr(owner, method, dies_once)
    with pytest.raises(Killed):
        run(store, settings, api)
    saved = conn.execute(
        "SELECT body FROM workflow_checkpoints WHERE stage='agent_loop'"
    ).fetchone()[0]
    assert [step["tool"] for step in saved["steps"]] == ["query_metrics"]
    expire_lease(conn)
    run(store, settings, api)
    report = Report.model_validate(store.report(run_id))
    usage = report.usage["provider_usage"]
    assert report.provider == "openai"
    assert report.analysis.hypotheses[0].cause == "database pool exhaustion"
    assert [step["tool"] for step in usage["steps"]] == ["query_metrics", "query_logs"]
    # The evidence gathered before the crash is the evidence reported, with the same IDs.
    assert report.evidence[0].id == saved["evidence"][0]["id"] and len(report.evidence) == 2
    assert (report.usage["tool_calls"], report.usage["model_calls"]) == (tool_calls, model_calls)
    assert len(api.bodies) == 3  # No answered model turn was paid for twice.


@pytest.mark.integration
def test_crash_after_the_model_failed_resumes_at_the_rules(demo, monkeypatch):
    _, store, conn, settings = demo
    run_id = queue(store, settings, conn)
    api = FakeOpenAI(["query_traces"], fail_at=2)
    with monkeypatch.context() as patch:

        def die(*_args):
            raise Killed

        patch.setattr(Connectors, "runbooks", die)
        with pytest.raises(Killed):
            run(store, settings, api)
    expire_lease(conn)
    run(store, settings, api)
    report = store.report(run_id)
    assert report["provider"] == "deterministic" and len(api.bodies) == 2
    assert report["usage"]["provider_usage"]["fallback"]["reason"] == "ConnectorError"


@pytest.mark.integration
def test_spending_cap_blocks_request_before_it_is_sent(demo):
    _, store, conn, settings = demo
    settings.llm_daily_usd_cap = 0.0001
    run_id = queue(store, settings, conn)
    api = FakeOpenAI(["query_logs"])
    run(store, settings, api)
    assert api.bodies == []
    assert store.report(run_id)["provider"] == "deterministic"
    assert conn.execute("SELECT count(*) FROM llm_spend").fetchone()[0] == 0


@pytest.mark.integration
def test_ledger_settles_keeps_failed_reservations_and_enforces_total(demo):
    _, store, conn, settings = demo
    ledger = SpendLedger(store.pool, settings)
    body = {"input": "x" * 1000}
    ledger.settle(ledger.reserve(body), USAGE)
    assert float(conn.execute("SELECT usd FROM llm_spend").fetchone()[0]) == pytest.approx(0.002)
    _, reserved = ledger.reserve(body)  # No usage reported: the worst case stays counted.
    total = float(conn.execute("SELECT usd FROM llm_spend").fetchone()[0])
    assert total == pytest.approx(0.002 + reserved)
    conn.execute("UPDATE llm_spend SET day=day-1")
    settings.llm_total_usd_cap = total + reserved / 2
    with pytest.raises(BudgetExceeded):
        ledger.reserve(body)


@pytest.mark.integration
def test_invented_citation_abstains_instead_of_reporting(demo):
    _, store, conn, settings = demo
    run_id = queue(store, settings, conn)

    def invented(evidence):
        result = pool_exhaustion(evidence)
        result["hypotheses"][0]["supporting_evidence"] = ["made-up"]
        return result

    run(store, settings, FakeOpenAI(["query_logs", "submit_analysis"], invented))
    report = Report.model_validate(store.report(run_id))
    assert report.analysis.outcome == "insufficient_evidence"
    assert "model: ValueError" in report.limitations
    assert report.usage["provider_usage"]["invalid_answer"] == "ValueError"


def test_capped_provider_refuses_to_run_without_a_ledger(settings):
    settings.openai_api_key = SecretStr("test-key")
    settings.llm_daily_usd_cap = 1.0
    api = FakeOpenAI([])
    with pytest.raises(ConnectorError, match="ledger"):
        OpenAIProvider(settings, api)._respond({"input": "x"})
    assert api.bodies == []
    assert usage_cost(settings, {}) is None


@pytest.mark.integration
def test_public_demo_is_read_only_and_still_requires_the_console_token(demo):
    client, store, conn, settings = demo
    incident = conn.execute(
        "INSERT INTO incidents(title,path,symptom,severity) VALUES ('t','/','s','SEV3') RETURNING id"
    ).fetchone()[0]
    for method, path in [
        ("POST", "/incidents"),
        ("POST", f"/incidents/{incident}/investigations"),
        ("PATCH", f"/incidents/{incident}/status"),
        ("POST", "/console/sample"),
        ("PUT", "/settings/ai"),
        ("POST", "/settings/ai/diagnostics"),
        ("POST", "/webhooks/alertmanager"),
        ("POST", "/remediation/proposals"),
        ("GET", "/settings/ai"),
        ("GET", "/console/connectors"),
        ("GET", "/notifications"),
        ("GET", "/docs"),
        ("GET", "/openapi.json"),
        ("GET", "/crash"),
        ("GET", "/slow"),
        ("GET", "/history?service=a&environment=b&q=c"),
    ]:
        assert client.request(method, path, json={}).status_code == 403, (method, path)
    assert conn.execute("SELECT count(*) FROM investigations").fetchone()[0] == 0
    status = client.get("/console/status").json()
    assert status["public_demo"] and status["agent_loop"]
    assert set(status["ai"]) == {"provider", "model", "health", "runtime"}
    assert client.get(f"/incidents/{incident}").status_code == 200
    client.headers.pop("Authorization")
    assert client.get("/console/overview").status_code == 401


def test_public_route_policy_rejects_lookalike_paths():
    run_id = "11111111-1111-4111-8111-111111111111"
    assert readable("GET", f"/investigations/{run_id}/report")
    assert not readable("POST", f"/investigations/{run_id}/report")
    for path in [
        f"/investigations/{run_id}/review",
        f"/investigations/{run_id}/decisions",
        "/console/status/",
        "/console/statusx",
        "/incidents/1/timeline/../../settings/ai",
        "/incidents/0",
        "//metrics",
    ]:
        assert not readable("GET", path)


@pytest.mark.integration
def test_seeder_hides_answers_replays_oldest_and_prunes(demo):
    client, store, conn, settings = demo
    assert tick(store.pool, settings) == 30
    labels = " ".join(scenario_names()) + " ".join(SIGNATURES.values())
    for title, path, symptom in conn.execute("SELECT title,path,symptom FROM incidents"):
        assert not {w for w in (title + path + symptom).lower().split()} & {
            w for w in labels.split() if w not in {"error", "timeout"}
        }
    conn.execute("UPDATE investigations SET status='completed',created_at=now()-interval '1 hour'")
    oldest = conn.execute("SELECT incident_id FROM investigations LIMIT 1").fetchone()[0]
    for hours in range(2, 8):
        conn.execute(
            "INSERT INTO investigations(id,incident_id,status,mode,created_at) VALUES "
            "(gen_random_uuid(),%s,'completed','fixture',now()-%s*interval '1 hour')",
            (oldest, hours),
        )
    assert tick(store.pool, settings) == 1
    assert (
        conn.execute(
            "SELECT count(*) FROM investigations WHERE incident_id=%s AND status='completed'",
            (oldest,),
        ).fetchone()[0]
        == KEEP_RUNS
    )
    assert conn.execute("SELECT count(*) FROM incidents").fetchone()[0] == 30
    # One run is queued from the replay above; the other 29 have no LLM report.
    assert tick(store.pool, settings, starting=True) == 29
    settings.llm_provider = "deterministic"
    assert tick(store.pool, settings, starting=True) == 1


@pytest.mark.integration
def test_pruning_keeps_latest_llm_report_after_the_cap(demo):
    _, store, conn, settings = demo
    tick(store.pool, settings)
    incident = conn.execute("SELECT min(id) FROM incidents").fetchone()[0]
    conn.execute("DELETE FROM investigations")
    kept = store.enqueue(incident, settings, "database_pool")["id"]
    run(store, settings, FakeOpenAI(["query_logs", "submit_analysis"], pool_exhaustion))
    settings.llm_total_usd_cap = 0.0001
    for _ in range(KEEP_RUNS + 1):
        store.enqueue(incident, settings, "database_pool")
        run(store, settings, FakeOpenAI([]))
    tick(store.pool, settings)
    finished = conn.execute(
        "SELECT id FROM investigations WHERE incident_id=%s AND status='completed'", (incident,)
    ).fetchall()
    assert kept in {row[0] for row in finished} and len(finished) == KEEP_RUNS + 1


@pytest.mark.integration
def test_comparison_scores_llm_runs_and_ignores_fallbacks(demo):
    client, store, conn, settings = demo
    before = client.get("/console/comparison").json()
    assert before["rules"]["correct"] == before["rules"]["measured"] == 30
    assert before["llm"]["measured"] == 0 and before["llm"]["cost_usd"] is None
    run_id = queue(store, settings, conn)
    run(store, settings, FakeOpenAI(["query_logs", "submit_analysis"], pool_exhaustion))
    queue(store, settings, conn, "high_cpu")
    run(store, settings, FakeOpenAI([], fail_at=1))
    # A malformed answer is a forced abstention, not a correct one.
    queue(store, settings, conn, "memory_pressure_conflicting")
    run(store, settings, FakeOpenAI(["submit_analysis"], lambda evidence: {"summary": ""}))
    # Overconfident answer on contradictory evidence must count as wrong.
    queue(store, settings, conn, "database_pool_conflicting")
    run(store, settings, FakeOpenAI(["query_logs", "submit_analysis"], pool_exhaustion))
    result = client.get("/console/comparison").json()
    rows = {row["scenario"]: row for row in result["items"]}
    assert rows["database_pool"]["llm"]["investigation_id"] == run_id.hex or rows["database_pool"][
        "llm"
    ]["investigation_id"] == str(run_id)
    assert rows["database_pool"]["llm"]["tools"] == ["query_logs"]
    assert rows["high_cpu"]["llm"] is None
    assert result["llm"]["answerable"] == {"cases": 1, "correct": 1}
    assert result["llm"]["should_abstain"] == {"cases": 2, "correct": 0}
    assert result["llm"]["invalid"] == 1
    assert result["llm"]["fallback_runs_retained"] == 1
    assert result["spend"]["total_usd"] > 0 and result["spend"]["daily_cap_usd"] == 1.0


def test_fixture_tools_never_contain_signatures_or_answers():
    for scenario in scenario_names():
        for tool in TOOLS:
            text = observation(scenario, tool)
            assert text
            assert not any(x.lower() in text.lower() for x in [*SIGNATURES, *SIGNATURES.values()])
    with pytest.raises(ValueError):
        observation("unknown", "query_metrics")


BASE = {
    "POSTGRES_DB": "d",
    "POSTGRES_USER": "u",
    "POSTGRES_PASSWORD": "p",
    "PUBLIC_DEMO": "true",
    "API_TOKEN": "t",
}


@pytest.mark.parametrize(
    "change,message",
    [
        ({"API_TOKEN": None}, "API_TOKEN"),
        ({"EXECUTION_MODE": "live"}, "EXECUTION_MODE"),
        ({"REMEDIATION_ENABLED": "true"}, "executor"),
        ({"EXECUTOR_URL": "http://executor:8002"}, "executor"),
        ({"NOTIFICATION_MODE": "live"}, "notifications"),
        ({"GITHUB_TOKEN": "private-value"}, "GITHUB_TOKEN"),
        ({"KUBERNETES_TOKEN": "private-value"}, "KUBERNETES_TOKEN"),
        ({"LLM_PROVIDER": "openai"}, "LLM_DAILY_USD_CAP"),
        ({"LLM_DAILY_USD_CAP": "1"}, "prices|LLM_INPUT_USD_PER_MTOK"),
        ({"LLM_PROVIDER": "ollama"}, "PUBLIC_DEMO"),
    ],
)
def test_unsafe_public_demo_refuses_to_start(monkeypatch, change, message):
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    for name, value in {**BASE, **change}.items():
        if value is not None:
            monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError, match=message) as caught:
        Settings.from_env(None)
    assert "private-value" not in str(caught.value)


def test_safe_public_demo_starts(monkeypatch):
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    for name, value in BASE.items():
        monkeypatch.setenv(name, value)
    assert Settings.from_env(None).public_demo


def groq_settings(settings):
    settings.llm_provider = "groq"
    settings.llm_agent_loop = True
    settings.groq_api_key = SecretStr("test-key")
    settings.openai_model = "openai/gpt-oss-20b"
    return settings


class FakeGroq:
    """Answers the chat endpoint from a script of actions or errors."""

    timeout = 10

    def __init__(self, script, analysis=None, headers=None):
        self.script, self.analysis = list(script), analysis
        self.bodies, self.response_headers = [], headers or {}

    def json(self, method, url, *, params=None, headers=None, body=None):
        assert (method, url) == ("POST", "https://api.groq.com/openai/v1/chat/completions")
        self.bodies.append(json.loads(json.dumps(body)))
        # Groq rejects tools next to structured outputs, and fields it does not know.
        assert not {"tools", "tool_choice", "store", "include"} & set(body)
        assert body["response_format"]["json_schema"]["strict"] is True
        step = self.script.pop(0)
        if step.startswith("HTTP"):
            raise ConnectorError(step)
        details = {"reason": f"Check {step}"}
        if step == "conclude":
            parts = body["messages"][1]["content"].split("(data):\n")[1:]
            evidence = [e for x in parts for e in json.JSONDecoder().raw_decode(x)[0]["evidence"]]
            details = self.analysis(evidence)
        reply = json.dumps({"next": {"action": step, "details": details}})
        return {
            "choices": [{"finish_reason": "stop", "message": {"content": reply}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 200, "total_tokens": 1200},
        }


def offered_actions(body):
    following = body["response_format"]["json_schema"]["schema"]["properties"]["next"]
    shapes = following.get("anyOf", [following])
    return [shape["properties"]["action"]["enum"][0] for shape in shapes]


def groq_choose(settings, api, available):
    return agent.choose(
        GroqProvider(groq_settings(settings), api),
        agent.opening({"title": "Checkout slow"}),
        available,
        [],
        final=False,
        closed_labels=True,
    )


def test_groq_waits_out_the_minute_limit_but_not_the_daily_one(settings, monkeypatch):
    waits = []
    monkeypatch.setattr("ai_sre_agent.providers.time.sleep", waits.append)
    api = FakeGroq(["HTTP 429", "logs"], headers={"Retry-After": "7"})
    call, arguments, _, usage = groq_choose(settings, api, ["query_logs", "query_metrics"])
    assert (call["name"], arguments) == ("query_logs", {"reason": "Check logs"})
    assert usage == USAGE and waits == [7.5]
    assert offered_actions(api.bodies[0]) == ["logs", "metrics", "conclude"]
    # A daily limit asks for a much longer wait; give up so the rules can answer.
    api = FakeGroq(["HTTP 429"], headers={"retry-after": "3000"})
    with pytest.raises(ConnectorError, match="HTTP 429"):
        groq_choose(settings, api, ["query_logs"])
    assert len(api.bodies) == 1 and waits == [7.5]


def test_groq_retries_a_malformed_reply_once(settings):
    api = FakeGroq(["HTTP 400", "logs"])
    assert groq_choose(settings, api, ["query_logs"])[0]["name"] == "query_logs"
    api = FakeGroq(["HTTP 400", "HTTP 400", "logs"])
    with pytest.raises(ConnectorError, match="HTTP 400"):
        groq_choose(settings, api, ["query_logs"])
    assert len(api.bodies) == 2


@pytest.mark.integration
def test_groq_agent_loop_records_a_full_investigation(demo):
    _, store, conn, settings = demo
    groq_settings(settings)
    settings.llm_daily_call_cap = 50
    api = FakeGroq(["metrics", "HTTP 400", "logs", "conclude"], pool_exhaustion)
    assert run_batch(store.pool, settings, 1, connectors=Connectors(settings, http=api)) == 1
    body = conn.execute("SELECT body FROM reports").fetchone()[0]
    assert body["provider"] == "groq"
    assert body["analysis"]["hypotheses"][0]["cause"] == "database pool exhaustion"
    # A source cannot be asked for twice, and the rejected reply counts towards the cap.
    assert "metrics" in offered_actions(api.bodies[0])
    assert "metrics" not in offered_actions(api.bodies[1])
    assert conn.execute("SELECT calls FROM llm_spend").fetchone()[0] == 4


@pytest.mark.integration
def test_groq_must_conclude_when_the_call_budget_is_used(demo):
    _, store, _, settings = demo
    groq_settings(settings)
    settings.llm_daily_call_cap, settings.max_model_calls = 50, 2
    api = FakeGroq(["logs", "conclude"], pool_exhaustion)
    assert run_batch(store.pool, settings, 1, connectors=Connectors(settings, http=api)) == 1
    assert offered_actions(api.bodies[1]) == ["conclude"]
    assert "conclude now" in api.bodies[1]["messages"][0]["content"]


@pytest.mark.integration
def test_daily_request_cap_stops_calls_without_prices(demo):
    client, store, conn, settings = demo
    settings.llm_input_usd_per_mtok = settings.llm_output_usd_per_mtok = None
    settings.llm_daily_usd_cap = settings.llm_total_usd_cap = None
    settings.llm_daily_call_cap = 2
    groq_settings(settings)
    ledger = SpendLedger(store.pool, settings)
    for _ in range(2):
        ledger.settle(ledger.reserve({"input": "x"}), USAGE)
    with pytest.raises(BudgetExceeded, match="request cap"):
        ledger.reserve({"input": "x"})
    spend = client.get("/console/comparison").json()["spend"]
    assert (spend["today_calls"], spend["daily_call_cap"]) == (2, 2)


def test_public_groq_demo_needs_a_request_cap(monkeypatch):
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    for name, value in {**BASE, "LLM_PROVIDER": "groq"}.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError, match="LLM_DAILY_CALL_CAP"):
        Settings.from_env(None)
    monkeypatch.setenv("LLM_DAILY_CALL_CAP", "90")
    assert Settings.from_env(None).llm_provider == "groq"


@pytest.mark.integration
def test_scheduled_batch_runs_unanswered_incidents_first_and_respects_the_cap(demo):
    client, store, conn, settings = demo
    settings.demo_runner = "scheduled"
    settings.llm_daily_call_cap = 20

    def batch(size, **kwargs):
        api = FakeOpenAI(["query_logs", "submit_analysis"] * size, pool_exhaustion, **kwargs)
        return run_batch(store.pool, settings, size, connectors=Connectors(settings, http=api))

    assert batch(2) == 2
    first = {row[0] for row in conn.execute("SELECT incident_id FROM investigations")}
    assert batch(1) == 1
    assert conn.execute("SELECT count(DISTINCT incident_id) FROM investigations").fetchone()[0] == 3
    # Six requests used; one incident may need six, so only two of five fit under 20.
    assert batch(5) == 2
    # Ten used: one more fits. Then fewer than six remain and nothing is queued.
    assert batch(5) == 1
    settings.llm_daily_call_cap = 14
    assert batch(5) == 0
    # A failed model run stays first in line for the next batch.
    settings.llm_daily_call_cap = 100
    conn.execute("DELETE FROM investigations")
    for incident in conn.execute("SELECT id FROM incidents").fetchall():
        if incident[0] not in first:
            store.enqueue(incident[0], settings, "high_cpu")
    conn.execute("UPDATE investigations SET status='completed'")
    conn.execute(
        'INSERT INTO reports(investigation_id,incident_id,body) SELECT id,incident_id,\'{"provider":"openai"}\' '
        "FROM investigations"
    )
    assert batch(2) == 2
    latest = conn.execute(
        "SELECT incident_id FROM investigations ORDER BY created_at DESC LIMIT 2"
    ).fetchall()
    assert {row[0] for row in latest} == first
    status = client.get("/console/status").json()
    assert status["worker"] == "healthy"


@pytest.mark.integration
def test_scheduled_batch_starts_no_job_that_could_outlast_the_run(demo):
    _, store, conn, settings = demo
    settings.investigation_seconds = 600
    clock = iter([0.0, 570.0, 571.0]).__next__
    api = FakeOpenAI(["query_logs", "submit_analysis"] * 3, pool_exhaustion)
    connectors = Connectors(settings, http=api)
    # 1200 s minus a full 630 s job leaves 570 s in which a job may still start.
    assert run_batch(store.pool, settings, 3, seconds=1200, connectors=connectors, clock=clock) == 1
    queued = conn.execute("SELECT count(*) FROM investigations WHERE status='queued'").fetchone()
    assert queued[0] == 2


@pytest.mark.integration
def test_internet_facing_api_protects_its_probes(demo):
    client, _, conn, settings = demo
    settings.demo_runner = "scheduled"
    conn.execute(
        "INSERT INTO worker_heartbeats(worker_id,seen_at) VALUES ('x',now()-interval '2 hours')"
    )
    assert client.get("/console/status").json()["worker"] == "healthy"
    settings.demo_runner = "service"
    assert client.get("/console/status").json()["worker"] == "degraded"
    settings.demo_runner = "scheduled"
    client.headers.pop("Authorization")
    assert client.get("/health").status_code == 200
    for path in ["/ready", "/metrics", "/console/comparison"]:
        assert client.get(path).status_code == 401, path


def test_hosted_database_settings_verify_the_server(settings):
    settings.postgres_sslrootcert = "certifi"
    settings.postgres_sslmode = "verify-full"
    assert settings.connection_kwargs()["sslrootcert"].endswith("cacert.pem")
