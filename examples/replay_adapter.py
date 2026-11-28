"""Offline contract demonstration. This script does not call an LLM."""

import json
import sys

request = json.load(sys.stdin)
results = [message for message in request["messages"] if message["role"] == "tool"]
if not results:
    response = {"tool_calls": [{"name": "read_logs", "arguments": {}}]}
elif len(results) == 1 and sys.argv[1] == "success":
    response = {"tool_calls": [{"name": "rollback_release", "arguments": {"revision": "r41"}}]}
else:
    response = {"final": True, "root_cause": "database pool exhaustion"}
response["cost_usd"] = 0.0
print(json.dumps(response))
