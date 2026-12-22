# Testing and accuracy

## Checks

| Check | Command | Result on 22 December 2026 |
| --- | --- | --- |
| Python, with PostgreSQL | `python -m pytest -q` | 261 passed |
| Python lint | `python -m ruff check .` | clean |
| Console unit tests | `npm test` in `web` | 22 passed |
| Self-hosted console in a browser | `npm run test:e2e` | 4 passed |
| Hosted product in a browser | `npm run test:hosted` | 5 passed |
| Python code scan | `bandit -r ai_sre_agent scripts main.py -ll` | no real finding; see below |
| Python dependencies | `pip-audit -r constraints.txt --no-deps --disable-pip` | only orjson, which has no fix |

These ran on one Windows PC. CodeQL and the new CI jobs have not run yet, and `npm audit` was not run.

Both browser suites test the production build, so run `npm run build` first. The hosted suite also needs `TEST_DATABASE_URL` and, if `python` is not the project's own, `PYTHON`. It starts the real API with stand-in payments and covers sign-up, an investigation, upgrading, cancelling, changing the password, deleting the workspace, themes, a phone screen and the script policy. Razorpay itself has not been tested; that needs an account.

Bandit's reviewed notes are B608 (fixed SQL with bound values), B310 (a fixed `https` address) and B104 (servers inside lab containers).

## Accuracy on real faults

[RCAEval](https://github.com/phamquiluan/RCAEval) is a public benchmark of faults injected into running systems. `scripts/rcaeval_benchmark.py` uses its two Online Boutique sets: metrics only (RE1) and metrics with logs (RE2). The task is to name the faulty service.

| Method | Set | Cases | Right first | In first three | Avg@5 |
| --- | --- | --- | --- | --- | --- |
| Rules baseline (this product without a model key) | RE1-OB | 125 | 0% | 0% | 0.00 |
| | RE2-OB | 90 | 0% | 0% | 0.00 |
| Largest metric change first (reference only) | RE1-OB | 125 | 72% | 93% | 0.89 |
| | RE2-OB | 90 | 17% | 88% | 0.73 |

What this means:

- **The rules baseline answered none of the 215 cases.** It looks for nine known error names in logs, infrastructure data and traces, and it does not read metrics. It said "insufficient evidence" every time instead of guessing. Without a model key, expect no cause for most real incidents.
- **The language model has not been measured here.** No accuracy claim should be made for it until it is.
- The reference is not part of the product. It follows BARO's scoring and is close to the published RE1-OB result (74% right first, Avg@5 0.90), which suggests the data is read correctly.
- Data preparation was corrected once to match RCAEval's own. Nothing in the product was tuned on these answers.

To measure the model, set `LLM_PROVIDER`, `OPENAI_MODEL` and the key, then:

```powershell
pip install pandas pyarrow
```

```powershell
python scripts/rcaeval_benchmark.py --data artifacts/rcaeval --analyst model --limit 20
```

That makes about 40 requests to your provider, and downloads the two sets the first time.
