import pytest
from pydantic import ValidationError

from ai_sre_agent.domain import Analysis, Evidence, Hypothesis, Report, markdown_report, utcnow
from ai_sre_agent.fixes import CATALOGUE, catalogue_cause, fix_options
from ai_sre_agent.providers import SIGNATURES, insufficient


def evidence(id, kind="logs"):
    return Evidence(
        id=id, source=kind, observed_at=utcnow(), query="q", resource="demo", content="c", kind=kind
    )


def analysis(cause, confidence="medium", supporting=("log",)):
    return Analysis(
        summary="s",
        outcome="hypotheses",
        hypotheses=[
            Hypothesis(
                cause=cause,
                reasoning="r",
                supporting_evidence=list(supporting),
                contradicting_evidence=[],
                confidence=confidence,
            )
        ],
        missing_evidence=[],
        recommendations=[],
    )


def report(fixes, items):
    return Report(
        incident_id=1,
        investigation_id="run",
        mode="provided",
        service="demo",
        environment="local",
        analysis=analysis("memory pressure"),
        evidence=items,
        timeline=[],
        limitations=[],
        usage={},
        provider="deterministic",
        fixes=fixes,
        fix_note="note",
    )


def test_every_cause_the_rules_can_name_has_ranked_options():
    assert set(CATALOGUE) == set(SIGNATURES.values())
    ids = [option.id for _, options in CATALOGUE.values() for option in options]
    assert len(ids) == len(set(ids))
    for cause in CATALOGUE:
        options, note = fix_options(analysis(cause), [evidence("log")])
        assert 2 <= len(options) <= 3 and cause in note
        assert all(option.evidence == ["log"] for option in options)
    # The shared list itself is never changed.
    assert not any(option.evidence for _, options in CATALOGUE.values() for option in options)


def test_no_fix_without_a_supported_cause():
    for given, reason in [
        (insufficient(), "does not support"),
        (analysis("database pool exhaustion", confidence="low"), "low"),
        (analysis("Solar flare"), "none for this cause"),
    ]:
        options, note = fix_options(given, [evidence("log")])
        assert options == [] and reason in note


def test_a_cited_change_puts_undoing_it_first():
    items = [evidence("log"), evidence("deploy", "change")]
    first = lambda *cited: fix_options(analysis("CPU saturation", supporting=cited), items)[0][0]  # noqa: E731
    assert first("log").id == "cpu-add-replicas"
    assert first("log", "deploy").id == "cpu-undo-change"


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("Database Pool Exhaustion", "database pool exhaustion"),
        ("Timeout acquiring a connection from the pool", "database pool exhaustion"),
        ("Connections not released, so the pool is full", "database pool exhaustion"),
        ("Payments API timed out", "downstream timeout"),
        ("Deployment v2 broke checkout", "deployment regression candidate"),
        ("Container OOMKilled", "memory pressure"),
        ("Pods in CrashLoopBackOff", "container restart loop"),
        ("Something else", None),
    ],
)
def test_free_text_causes_find_their_entry(text, label):
    assert catalogue_cause(text) == label


def test_report_checks_and_exports_fix_options():
    items = [evidence("log")]
    options, _ = fix_options(analysis("memory pressure"), items)
    text = markdown_report(report(options, items))
    assert "1. Raise the memory limit for now (low risk)" in text
    assert "nothing is executed" in text and "   - Undo: " in text
    stranger = options[0].model_copy(update={"evidence": ["unknown"]})
    for bad in ([stranger], [options[0], options[0]]):
        with pytest.raises(ValidationError):
            report(bad, items)
    # Reports stored before fix options existed still open.
    old = report([], items).model_dump(mode="json", exclude={"fixes", "fix_note"})
    assert Report.model_validate(old).fixes == []
