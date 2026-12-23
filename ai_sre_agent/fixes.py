"""Ranked fix options for a report's leading cause, for a person to choose from.

The options come from this reviewed list, never from a model, so an answer or a log line cannot
introduce an instruction. Nothing here runs anything.
"""

import re

from ai_sre_agent.domain import Analysis, Evidence, FixOption


def _option(id, title, kind, risk, action, why, risk_note, rollback, verify):
    return FixOption(
        id=id,
        title=title,
        kind=kind,
        risk=risk,
        action=action,
        why=why,
        risk_note=risk_note,
        rollback=rollback,
        verify=verify,
        evidence=[],
    )


# Cause label -> how a free-text cause mentions it, and its options, safest useful step first.
CATALOGUE = {
    "database pool exhaustion": (
        r"\bpool",
        [
            _option(
                "pool-stop-holder",
                "Stop the work that is holding connections",
                "mitigate",
                "low",
                "List long-running and idle-in-transaction sessions, confirm who owns them, then "
                "stop that job or end those sessions.",
                "It frees connections in minutes and changes no configuration.",
                "Ending a session rolls back its open transaction.",
                "Start the stopped job again once the pool has free connections.",
                "Connections in use fall below the limit, nothing waits for a connection, and the "
                "error rate stays normal for 15 minutes.",
            ),
            _option(
                "pool-release-sooner",
                "Release connections sooner in the code",
                "fix",
                "medium",
                "Keep slow work outside transactions, close sessions on every path, and give batch "
                "jobs their own small pool.",
                "It removes the reason the pool fills up.",
                "It is a code change, so it needs a review and a normal release.",
                "Deploy the previous version.",
                "Under the same load, connection hold time falls and the pool stays below 80%.",
            ),
            _option(
                "pool-raise-limit",
                "Raise the pool size within the database limit",
                "mitigate",
                "medium",
                "Multiply the new pool size by the number of replicas, check that the database "
                "allows that many connections, then roll the change out.",
                "It helps when real traffic has outgrown the pool.",
                "Too many connections can overload the database for every service that uses it.",
                "Restore the previous pool size and restart the service.",
                "Waiting requests drop to zero while database CPU and connection count stay safe.",
            ),
        ],
    ),
    "downstream timeout": (
        r"\b(?:down|up)stream|\bdependency",
        [
            _option(
                "dependency-shed",
                "Fail fast while the dependency is slow",
                "mitigate",
                "medium",
                "Turn on the circuit breaker, or shorten the client timeout and cap retries, for "
                "this one dependency.",
                "It keeps the slow dependency from using up your own workers.",
                "Requests that need the dependency fail quickly instead of waiting.",
                "Turn the breaker off, or restore the previous timeout and retry values.",
                "Other endpoints recover and the number of calls in flight falls.",
            ),
            _option(
                "dependency-owner",
                "Bring in the owner of the dependency",
                "fix",
                "low",
                "Send its owner the slow spans, the start time and the affected operation, and ask "
                "about its own errors and recent changes.",
                "The cause is probably inside the dependency, where you cannot fix it.",
                "It changes nothing on your side, so the impact lasts until the owner acts.",
                "Nothing to undo.",
                "The dependency's latency returns to its usual range and timeouts stop.",
            ),
            _option(
                "dependency-degrade",
                "Serve a reduced response without the dependency",
                "mitigate",
                "medium",
                "Use the existing fallback, cache or queue for this call. Do not add a new code "
                "path during the incident.",
                "Customers can finish the main task while the dependency recovers.",
                "Users may see stale data, and queued work has to be replayed safely.",
                "Turn the fallback off and process anything that was queued.",
                "The main request succeeds and the queued work drains without duplicates.",
            ),
        ],
    ),
    "configuration error": (
        r"\bmis-?config|\bconfiguration\b|\benvironment variables?\b",
        [
            _option(
                "config-restore",
                "Restore the last configuration that worked",
                "undo",
                "low",
                "Compare the current values with the last working version, restore that version, "
                "and restart the affected service.",
                "It is the shortest way back to a known state.",
                "Other settings changed at the same time are restored too.",
                "Apply the newer configuration again.",
                "Startup checks pass, pods stay ready, and requests succeed.",
            ),
            _option(
                "config-correct",
                "Correct only the invalid setting",
                "fix",
                "medium",
                "Fix the setting named in the error, have someone else check the value, then roll "
                "it out to one replica first.",
                "It keeps the rest of the intended change.",
                "A second wrong value makes the outage longer.",
                "Restore the last configuration that worked.",
                "The first replica starts and serves traffic before the others are updated.",
            ),
            _option(
                "config-validate",
                "Check configuration before it is deployed",
                "fix",
                "low",
                "Run the service's own startup validation in the deploy pipeline, and stop the "
                "release when it fails.",
                "It stops the same mistake from reaching production again.",
                "It does not end the current incident.",
                "Remove the pipeline check.",
                "A release with the bad value is rejected in the pipeline.",
            ),
        ],
    ),
    "deployment regression candidate": (
        r"\bdeploy|\breleases?\b|\brollout|\bregression",
        [
            _option(
                "release-roll-back",
                "Roll back to the previous version",
                "undo",
                "low",
                "Check that the release has no migration that the old version cannot use, then "
                "deploy the previous version.",
                "Errors began with the release, and the previous version is known to work.",
                "New features disappear, and a one-way data change can break the old version.",
                "Deploy the newer version again.",
                "The error rate returns to its level before the release, on every replica.",
            ),
            _option(
                "release-flag-off",
                "Turn off the new feature",
                "undo",
                "low",
                "If the changed behaviour is behind a feature flag, turn that flag off and leave "
                "the release in place.",
                "It is faster than a rollback and keeps the other changes.",
                "It only helps if the fault is in the code behind the flag.",
                "Turn the flag on again.",
                "Errors on the affected path stop within a few minutes.",
            ),
            _option(
                "release-fix-forward",
                "Fix the fault and release again",
                "fix",
                "high",
                "Reproduce the failure, add a test that catches it, and release the fix through "
                "the normal pipeline.",
                "It is the only choice when a rollback is not safe.",
                "It is the slowest option, and a rushed fix can add a second fault.",
                "Roll back to the last version that worked.",
                "The new test passes, and errors stop on the first replica before the rest.",
            ),
        ],
    ),
    "CPU saturation": (
        r"\bcpu\b|\bthrottl",
        [
            _option(
                "cpu-add-replicas",
                "Add replicas",
                "mitigate",
                "low",
                "Increase the replica count, after checking that the cluster and the database can "
                "take the extra load.",
                "It spreads the work without changing code.",
                "More replicas open more database connections and cost more.",
                "Return to the previous replica count.",
                "CPU per replica falls below 70% and latency returns to normal.",
            ),
            _option(
                "cpu-undo-change",
                "Undo the change that raised CPU use",
                "undo",
                "low",
                "If CPU rose straight after a release or a new job, roll that release back or "
                "pause that job.",
                "It removes the extra work instead of paying for it.",
                "It does not help if CPU rose because of more traffic.",
                "Deploy the release again, or resume the job.",
                "CPU returns to its earlier level at the same request rate.",
            ),
            _option(
                "cpu-optimise",
                "Profile the service and fix the slowest code",
                "fix",
                "medium",
                "Take a CPU profile during the problem, then fix the function that uses the most "
                "time.",
                "It removes the cause, so the service needs less capacity.",
                "It takes hours or days and needs a normal release.",
                "Deploy the previous version.",
                "CPU time per request is lower in a load test and in production.",
            ),
        ],
    ),
    "memory pressure": (
        r"\bmemory\b|\boom",
        [
            _option(
                "memory-raise-limit",
                "Raise the memory limit for now",
                "mitigate",
                "low",
                "Raise the container's limit after checking that its nodes have free memory.",
                "It stops the restarts while someone looks for the leak.",
                "With a leak it only delays the next restart, and a full node hurts its neighbours.",
                "Restore the previous limit.",
                "No container is stopped for memory for longer than the last cycle took.",
            ),
            _option(
                "memory-undo-change",
                "Undo the change that raised memory use",
                "undo",
                "low",
                "If memory began to climb after a release, roll that release back.",
                "It returns to a version whose memory use was stable.",
                "It does not help if larger requests or more traffic caused the climb.",
                "Deploy the newer version again.",
                "Memory stays flat for longer than the last climb took.",
            ),
            _option(
                "memory-fix-leak",
                "Find what is kept in memory and release it",
                "fix",
                "medium",
                "Take heap snapshots a few minutes apart, find what keeps growing, then bound or "
                "free it.",
                "It removes the cause.",
                "A snapshot can pause the process and may contain customer data.",
                "Deploy the previous version.",
                "Memory levels off in a test that runs longer than the last climb.",
            ),
        ],
    ),
    "container restart loop": (
        r"\bcrash ?-?loop|\brestart|\bback-?off",
        [
            _option(
                "restart-roll-back",
                "Return to the last version that started",
                "undo",
                "low",
                "Deploy the previous image and configuration together.",
                "The service has started with that pair before.",
                "It does not help if something outside the service is stopping it from starting.",
                "Deploy the newer version again.",
                "Every pod is ready, and the restart count stops rising for 10 minutes.",
            ),
            _option(
                "restart-fix-startup",
                "Fix the startup error",
                "fix",
                "medium",
                "Read the log of the previous container, then supply the missing setting, secret "
                "or file that it names.",
                "The container exits for a reason that its own log usually states.",
                "Changing several things at once hides which one mattered.",
                "Return to the last version that started.",
                "One pod starts and stays ready before the change goes to the others.",
            ),
        ],
    ),
    "network failure candidate": (
        r"\bnetwork|\bdns\b|\bconnection refused|\bunreachable",
        [
            _option(
                "network-reroute",
                "Send traffic over a path that works",
                "mitigate",
                "medium",
                "Move traffic to a healthy zone, endpoint or replica of the dependency.",
                "It restores service without waiting for the network repair.",
                "The remaining path carries all the load.",
                "Send traffic back over the original path.",
                "New connections succeed, and the healthy side has spare capacity.",
            ),
            _option(
                "network-undo-policy",
                "Undo the latest network or DNS change",
                "undo",
                "medium",
                "Look for recent changes to firewall rules, network policies, DNS and "
                "certificates, and undo the one that matches the start time.",
                "Connections that fail at once often point to a blocked or wrong address.",
                "Undoing a security rule can open access that was closed on purpose.",
                "Apply the change again.",
                "A test connection from an affected pod succeeds.",
            ),
            _option(
                "network-restore-target",
                "Bring the target back",
                "fix",
                "low",
                "Check that the target is running and listening on the expected port, and restart "
                "it if it is down.",
                "A stopped target looks the same as a network failure to the caller.",
                "A restart drops the target's current connections.",
                "Nothing to undo.",
                "The target accepts connections and its health check passes.",
            ),
        ],
    ),
    "application exception": (
        r"\bexception|\bunhandled|\bapplication error",
        [
            _option(
                "exception-roll-back",
                "Roll back if the exception is new",
                "undo",
                "low",
                "Search older logs for the same exception. If a release introduced it, deploy the "
                "version before that release.",
                "It ends the errors without waiting for a code fix.",
                "It does not help if new input, not new code, triggers the exception.",
                "Deploy the newer version again.",
                "The exception no longer appears in new log lines.",
            ),
            _option(
                "exception-fix",
                "Handle the failing case in the code",
                "fix",
                "medium",
                "Reproduce the failure from the logged request, add a test for it, fix it, and "
                "release it.",
                "It removes the cause for every caller.",
                "Catching the exception without fixing it can hide wrong results.",
                "Deploy the previous version.",
                "The new test passes, and the request that failed now succeeds.",
            ),
        ],
    ),
}
MAX_OPTIONS = 3


def catalogue_cause(cause: str) -> str | None:
    """The catalogue entry for a cause: its exact label, or the one its text mentions first."""
    text = cause.strip().lower()
    for label in CATALOGUE:
        if text == label.lower():
            return label
    found = [
        (match.start(), label)
        for label, (pattern, _) in CATALOGUE.items()
        if (match := re.search(pattern, text))
    ]
    if found:
        return min(found, key=lambda item: item[0])[1]
    # Many causes end in a timeout, so the word alone counts only when nothing else is named.
    return "downstream timeout" if re.search(r"\btime(?:d )?-?outs?\b", text) else None


def fix_options(analysis: Analysis, evidence: list[Evidence]) -> tuple[list[FixOption], str]:
    """Options for the leading cause, best first, and one sentence about where they come from."""
    if not analysis.hypotheses:
        return [], "No fix is suggested, because the evidence does not support a cause."
    leading = analysis.hypotheses[0]
    if leading.confidence == "low":
        return (
            [],
            "No fix is suggested yet. Confidence in the leading cause is low; confirm it first.",
        )
    label = catalogue_cause(leading.cause)
    if label is None:
        return [], "No fix is suggested, because the built-in list has none for this cause."
    kinds = {item.id: item.kind for item in evidence}
    changed = any(kinds.get(id) == "change" for id in leading.supporting_evidence)
    options = [
        option.model_copy(update={"evidence": list(leading.supporting_evidence)})
        for option in CATALOGUE[label][1]
    ]
    note = f"From the built-in list for {label}, safest useful step first."
    if changed and any(option.kind == "undo" for option in options):
        options.sort(key=lambda option: option.kind != "undo")
        note = (
            f"From the built-in list for {label}. A recent change is cited, so undoing it is first."
        )
    return options[:MAX_OPTIONS], note
