# Reliable 3–5 minute portfolio demo

The presentation uses the deterministic analyst with clearly labeled synthetic evidence. A separate [local-model investigation](local-model-investigation.md) proves actual inference and live lab evidence. Keep that distinction visible when presenting.

## Run and record

Prerequisites: Python development environment installed with `pip install --no-deps -e .`, Docker, Node.js 22+, `npm ci` and `npm run build` completed in `web/`. Windows uses installed Edge; Linux/macOS use installed Playwright Chromium. If necessary run `npx playwright install chromium` from `web/` (Linux may need `--with-deps`).

```powershell
python scripts/verify_free_stack.py --record-demo
```

This starts a temporary named-account installation and drives its real console/API/worker/database. Credentials are generated privately. It submits a real review, saves the report, records a captioned WebM, runs a small local read-load check and rehearses snapshot restore. Only its generated services/databases are removed afterward.

The recording has about 3 minutes 6 seconds of deliberate reading time plus UI navigation/login/work. Build, download, readiness and backup checks are separate from presentation time. Do not promise a clean-machine setup within five minutes.

| Artifact | Use |
| --- | --- |
| `artifacts/portfolio-demo.webm` | Captioned browser recording; open in a browser/media player |
| `artifacts/portfolio-demo-report.png` | Screenshot of the generated report |
| `artifacts/portfolio-demo-report.json` | Actual persisted report used in the recording |
| `artifacts/free-stack-verification.json` | Acceptance, local load and restore results |
| `.demo/ai-sre-verify-<id>/` | Private API, worker, browser and database logs |

The recording has visual captions, not generated speech. You can speak the Hinglish script below over it during a live presentation.

This longer recording is not committed. The repository holds the [90-second product tour](demo/product-tour.webm) instead; see below. Generated private logs and other artifacts remain ignored.

## The 90-second product tour

The [tour](demo/product-tour.webm) and the [README screenshot](assets/console-demo.png) show the hosted product: home page, themes, sign-up, a sample alert, its report and the account page. The website, API and database are real; the analyst is the rules baseline. To record them again, with a throwaway PostgreSQL in `TEST_DATABASE_URL` and the project's Python in `PYTHON`, run this in `web`:

```powershell
npm run build
```

```powershell
npm run record:tour
```

The results are `artifacts/product-tour.webm`, `artifacts/tour-home.png` and `artifacts/tour-report.png`. Copy them over the committed files after watching the video.

## Four-minute presentation script

| Time | Screen / action | What to say |
| --- | --- | --- |
| 0:00–0:25 | Overview | “Yeh self-hosted incident investigator hai. Alert ke baad engineer ko scattered telemetry correlate karni padti hai. Main evidence collection, cited assessment aur human review ek workflow mein laaya hoon.” |
| 0:25–0:55 | Run fixture sample, open report | “Yeh reliable demo synthetic fixture aur deterministic baseline use karta hai. API, PostgreSQL aur separate worker real hain. Queue durable hai; request report generate hone ka wait nahi karti.” |
| 0:55–1:25 | Leading hypothesis and limitations | “Database pool exhaustion candidate mila. Yeh automatically verified root cause nahi. Incident open rahega; report completion aur incident resolution separate states hain.” |
| 1:25–1:55 | Evidence tab | “Har observation ke paas source, timestamp, query aur ID hai. Model unknown citation use kare toh validation reject karti hai. Valid citation causal correctness prove nahi karti.” |
| 1:55–2:25 | Tool timeline | “Calls bounded hain, budget database mein reserve hota hai, checkpoints completed stages retain karte hain. Lease fencing stale worker ko new attempt overwrite karne se rokta hai.” |
| 2:25–2:55 | Human review | “Main independent pool utilization/acquisition wait measurements maang raha hoon. Review report ke saath persist hota hai; remediation automatically execute nahi hoti.” |
| 2:55–3:25 | Audit / benchmarks | “Tests schema, recovery aur policy behavior verify karte hain. Thirty synthetic cases real-world accuracy benchmark nahi hain. Unmeasured cost unknown rahegi.” |
| 3:25–3:50 | Dependencies / local-model artifact | “Missing trace evidence par map invent nahi hota. Alag experiment actual local model ko actual lab metrics/logs par run karta hai; uske recorded result aur limitations inspect kar sakte hain.” |
| 3:50–4:10 | Architecture diagram | “Main remaining work ko production gates mein rakhta hoon: held-out quality evaluation, repeated fault/recovery testing, cluster deployment aur external acceptance.” |

## Before presenting

Replay the saved recording once and open the JSON report. Confirm the verification summary belongs to the same run. Hide private `.env` files, account files and terminal history containing credentials. The recording uses temporary accounts and does not require opening secrets.

If a service fails, show its actual acceptance status and diagnose the failing boundary. Use the last known-good saved recording for presentation while labeling it as a recording; do not call a stale artifact a fresh live run.

If presenting interactively, follow [console setup](console.md) to keep a configured installation running. The acceptance runner intentionally shuts down its temporary installation when it finishes.
