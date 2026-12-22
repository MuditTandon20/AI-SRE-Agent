# Hosted demo without a card

The same read-only demo as [the single-VM version](public-demo.md), on free plans chosen to avoid needing a payment card (December 2026). Check each sign-up page; free plans change.

| Part | Runs on |
| --- | --- |
| Website | Vercel project with root directory `web` |
| Read-only API | Second Vercel project with the repository root as its root directory |
| Database | Neon PostgreSQL |
| Investigations | GitHub Actions, every three hours ([workflow](../.github/workflows/demo-runner.yml)) |
| LLM | Groq free plan, `openai/gpt-oss-20b` |

Invited developers can also sign in and send their own alerts to a private workspace; see [Use it on your system](use-on-your-system.md). Their investigations run on the API, never in GitHub Actions.

## Limits

- Groq's free plan allows 100 requests a day. The runner stops at 90 (`LLM_DAILY_CALL_CAP`) and starts an incident only if its worst case fits. An investigation uses three to six requests, so filling all 30 incidents takes about two days.
- The free plan also limits tokens a minute. The runner waits when Groq asks it to, so an incident can take a minute.
- Scheduled workflows can start late, and GitHub pauses them after 60 days without repository activity.
- Neon sleeps when idle, so the first page after a quiet period is slow.
- The website's rate limit is counted per server instance, so here it only slows abuse down. Visitors still cannot trigger model calls.

## Security

- The API is reachable from the internet, so everything needs the token that only the website's server holds, except `/health`, alerts sent with a workspace key and Razorpay's signed webhook. Only a short list of reads is allowed even with it.
- The API logs in as `app_tenant`. Row-level security limits it to the signed-in member's workspace, and public visitors' requests run in read-only transactions on the demo workspace. It cannot change the demo or the schema. The runner's account can add and prune demo runs only.
- Each workspace's Groq key is encrypted with `DATA_KEY`, which only the API holds.
- Only GitHub Actions holds the Groq key. The workflow does not run for pull requests, so forks cannot read its secrets.
- Database connections verify the server's certificate.

## Set up

1. **Check Groq.** Create a key at <https://console.groq.com/keys>, then run `python scripts/check_groq.py`. It runs the real agent loop on three incidents, using up to 18 of the day's requests. Add `--clipboard` on Windows to use a key you have just copied.
2. **Prepare Neon.** Create a project in AWS US East (N. Virginia). Run `npm i -g neon@latest`, then `neon init` to link it, which also saves the owner connection string in the ignored `.env`. Then run `python scripts/setup_neon.py`. It applies migrations, creates the two restricted logins and writes three settings files to `.ai-sre-demo` in your home folder. Without the Neon tool, the script asks for the connection string instead.
3. **Add GitHub settings.** Under Settings → Secrets and variables → Actions, add the three values from `github-secrets.env` and `GROQ_API_KEY` as secrets, then the variable `DEMO_ENABLED` with the value `true`.
4. **Create the API project on Vercel** from this repository with the default root directory, and import `vercel-api.env` as its environment variables.
5. **Create the website project on Vercel** from this repository with root directory `web`. Import `vercel-web.env` and add `API_BASE_URL` with the API project's `https://` address.
6. **Fill the first results.** In GitHub Actions, run **Public demo runner** with a batch of 15.

For a release that adds a migration, update in this order. The runner uses the code on `main` and stops with "Schema version mismatch" if the database has a different version, so a scheduled run between steps 2 and 3 fails.

1. Pause the runner: `gh variable set DEMO_ENABLED --body false`. Wait for any run in progress to finish.
2. Update the database: `python scripts/setup_neon.py`.
3. Merge to `main`, which deploys the new API, and wait for both Vercel deployments.
4. Turn the runner on again: `gh variable set DEMO_ENABLED --body true`. Run **Public demo runner** once to check it.

To invite a developer, run `python scripts/invite.py --note "name"` and send them the printed link. To let anyone sign up, or to charge, see [plans and payments](billing.md).

The owner connection string is only for this script. Vercel and GitHub get the restricted logins.

If the script reports `failed to resolve host`, your network's DNS is refusing Neon's address. Use a public DNS server such as 1.1.1.1 on that computer; Vercel and GitHub are not affected.
