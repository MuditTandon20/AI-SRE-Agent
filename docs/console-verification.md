# Console verification — 30 October 2026

This record applies to the PRD v2 repository update. Historical backend results in implementation-status.md describe an earlier validation run.

| Check | Local result |
| --- | --- |
| Python tests | 65 passed, 27 skipped; PostgreSQL integration cases require `TEST_DATABASE_URL` |
| Ruff lint and formatting | Passed after the console changes |
| Frontend TypeScript | Passed |
| Frontend ESLint | Passed |
| Frontend unit tests | 5 passed: session tampering/expiry, origin checks, proxy operation allowlist, unsafe source links and run outcomes |
| Next.js production build | Passed; server-rendered console and authenticated API route handlers |
| Browser tests | Four scenarios passed using Microsoft Edge and controlled API fixtures against a real Next.js server |
| Synthetic baseline | Existing 30-case evaluation completed; no real-world accuracy claim |
| Visual review | Desktop report and narrow-screen navigation screenshots inspected locally |

Browser coverage includes unauthorized access, CSRF, HttpOnly sessions, denied remediation, safe backend failures, queued/running/failed/cancelled runs, abstention, unresolved citations, unavailable runtimes, failed provider activation, evidence dialogs, escaped untrusted content, failed tool details, review submission and mobile navigation. Fixtures are test-only; the application does not fall back to canned data when its backend fails.

PostgreSQL was unreachable and Docker Desktop's engine was not running during this update. The new migration, transactional sample/review flows, queued provider snapshots and connector-result persistence therefore require the PostgreSQL suite in CI or a local disposable database before release. The CI workflow includes those tests, but no hosted CI result is asserted here.

Real OpenAI/Jev inference, external Slack/SES delivery, the console container build/runtime and Kubernetes deployment were not exercised. Configuration diagnostics and browser fixtures do not substitute for those release gates. No external messages, cloud deployment, repository push or production action was performed.

Source entrypoints: `web/`, `ai_sre_agent/console.py`, `ai_sre_agent/migrations/003_console.sql`, `tests/test_console.py`, and `.github/workflows/ci.yml`. Start the migrated stack using [console setup](console.md).
