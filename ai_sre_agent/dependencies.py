"""Observed cross-service parent/child edges from saved trace evidence only."""

import json
from collections import defaultdict


def records(value):
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def mapping(value):
    return value if isinstance(value, dict) else {}


def dependency_graph(evidence):
    edges = defaultdict(set)
    nodes = set()
    for item in evidence:
        if item.kind != "traces":
            continue
        try:
            body = json.loads(item.content)
        except (ValueError, TypeError):
            continue
        if not isinstance(body, dict):
            continue
        spans = {}
        for batch in records(body.get("batches", body.get("resourceSpans", []))):
            attributes = records(mapping(batch.get("resource")).get("attributes"))
            service = next(
                (
                    mapping(a.get("value")).get("stringValue")
                    for a in attributes
                    if a.get("key") == "service.name"
                ),
                None,
            )
            for scope in records(
                batch.get("scopeSpans", batch.get("instrumentationLibrarySpans", []))
            ):
                for span in records(scope.get("spans")):
                    if not all(
                        isinstance(span.get(key), str) and span[key]
                        for key in ("traceId", "spanId")
                    ):
                        continue
                    spans[(span.get("traceId"), span.get("spanId"))] = (
                        service,
                        span.get("parentSpanId"),
                        span.get("traceId"),
                    )
        if isinstance(body.get("processes"), dict):
            for span in records(body.get("spans")):
                if not all(
                    isinstance(span.get(key), str) and span[key] for key in ("traceID", "spanID")
                ):
                    continue
                process = mapping(body["processes"].get(str(span.get("processID"))))
                parent = next(
                    (r for r in records(span.get("references")) if r.get("refType") == "CHILD_OF"),
                    {},
                )
                spans[(span.get("traceID"), span.get("spanID"))] = (
                    process.get("serviceName"),
                    parent.get("spanID"),
                    parent.get("traceID"),
                )
        for service, parent_id, parent_trace in spans.values():
            if not isinstance(service, str) or not 1 <= len(service) <= 150:
                continue
            nodes.add(service)
            parent_service = (
                spans.get((parent_trace, parent_id), (None,))[0]
                if isinstance(parent_trace, str) and isinstance(parent_id, str)
                else None
            )
            if (
                isinstance(parent_service, str)
                and 1 <= len(parent_service) <= 150
                and parent_service != service
            ):
                edges[(parent_service, service)].add(item.id)
                nodes.add(parent_service)
    kept_nodes = set(sorted(nodes)[:500])
    kept_edges = [(key, ids) for key, ids in sorted(edges.items()) if set(key) <= kept_nodes][:1000]
    return {
        "nodes": [{"id": name} for name in sorted(kept_nodes)],
        "edges": [
            {"source": source, "target": target, "evidence_ids": sorted(ids)}
            for (source, target), ids in kept_edges
        ],
        "limitations": [
            "Observed parent/child relationships in saved trace samples; incomplete topology, not proof of causation",
            "Display is bounded to 500 services and 1000 relationships",
        ],
    }
