# Public read-only demo

This deployment is for showing the project to strangers. It runs the API, worker, console, PostgreSQL, Prometheus and a Caddy web server on one small VM. It uses only synthetic incidents.

## What visitors get

- **LLM vs rules:** the LLM analyst next to the rules baseline on the same 30 test incidents, with correctness, cost and the tools the model chose.
- Incidents, cited reports, evidence and audit activity. No login.

Visitors cannot start anything. A scheduler creates the 30 incidents, investigates each once, then replays the oldest one every hour (`DEMO_REPLAY_MINUTES`). Traffic therefore cannot cause model spending.

## How the LLM analyst works

With `LLM_PROVIDER=openai` and `LLM_AGENT_LOOP=true`, the model starts with the incident and no evidence. On each turn it either asks for one read-only evidence tool, giving a reason, or submits its analysis. It never uses a tool twice. `MAX_MODEL_CALLS`, `MAX_TOOL_CALLS` and `INVESTIGATION_SECONDS` limit the loop; the last allowed turn must submit. Every step is stored in the report and audit trail.

- **Spending cap:** before each request the worker records its worst-case price in PostgreSQL, then corrects it to the reported usage. If that would pass `LLM_DAILY_USD_CAP` (UTC day) or `LLM_TOTAL_USD_CAP`, the request is not sent. Keep `LLM_INPUT_USD_PER_MTOK` and `LLM_OUTPUT_USD_PER_MTOK` equal to the model's current price; the cap is only as accurate as those two numbers. Also set a budget in your OpenAI project as an independent limit.
- **Fallback:** if the API fails or a cap is reached, the rules baseline produces the report. That report says so and is never counted as an LLM result.
- **Bad answers:** a malformed answer or an invented citation becomes an abstention in the report and is scored as wrong in the comparison.

The rules get 30 of 30 by construction, because the test logs contain the error names the rules look for. The page says this. Do not present either score as real-world accuracy.

## Security

| Risk | Protection |
| --- | --- |
| Visitors changing data | The console proxy and the API each allow only a short list of reads. The API's database login can only `SELECT`. |
| Secrets in the browser | The console container holds only the internal API token. Only the worker receives the OpenAI key. |
| Wrong configuration | `PUBLIC_DEMO=true` refuses to start with live mode, the executor, notifications, connector tokens, operator accounts, no API token, or an LLM without both caps. |
| Abuse | 240 requests a minute per address and 3,000 overall. Visitors cannot trigger model calls. |
| Exposed services | Only Caddy publishes ports (80 and 443). Only the worker and Caddy can reach the internet; the API, database and Prometheus are on an internal network. |
| Container escape | Application containers run read-only, without Linux capabilities, and with memory limits. |

The rate limit is kept in the console's memory, so run one console container. It does not stop a large distributed attack.

## Deploy on an Oracle Cloud free VM

1. Create a **VM.Standard.A1.Flex** instance with **Ubuntu 24.04**, 2 OCPUs and 4 GB (Oracle can reclaim free VMs that stay mostly idle, so do not oversize it), a public IPv4 address, and your SSH key.
2. In the instance's subnet, open its **security list** and add two ingress rules: source `0.0.0.0/0`, TCP, destination ports `80` and `443`. Do not open any other port.
3. Connect with `ssh ubuntu@<address>` and install Docker:

   ```bash
   sudo apt update && sudo apt install -y docker.io docker-compose-v2 docker-buildx git
   sudo usermod -aG docker ubuntu && exit
   ```

4. Connect again and start the demo. With your own domain, first point an A record at the VM. Without one, use the address with dashes followed by `.sslip.io`, for example `203-0-113-9.sslip.io`:

   ```bash
   git clone https://github.com/MuditTandon20/AI-SRE-Agent.git && cd AI-SRE-Agent
   bash infra/public/setup.sh 203-0-113-9.sslip.io
   ```

   The script asks for the OpenAI key without displaying it, generates every other secret, and writes them to `infra/public/.env`, readable only by you. Use a key from a separate OpenAI project with its own budget.

5. Open `https://<that name>`. The first certificate can take a minute.

If the page does not load but `docker compose ps` in `infra/public` shows everything healthy, check the ingress rules first. Some Oracle Ubuntu images also block ports on the machine itself:

```bash
sudo iptables -I INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT && sudo netfilter-persistent save
```

## Operate

Run these from `infra/public` on the VM.

| Task | Command |
| --- | --- |
| Update | `git pull && bash setup.sh` |
| Add or change the key, model, prices or caps | Edit `.env`, then `bash setup.sh` |
| See model activity and errors | `docker compose logs --tail 50 worker` |
| Stop model spending now | Set `LLM_PROVIDER=deterministic` in `.env`, then `bash setup.sh` |
| Open Prometheus privately | `docker compose exec prometheus promtool query instant http://localhost:9090 up` |
| Stop the demo | `docker compose down` (data is kept) |

Ollama is left out: two ARM cores are too slow for a useful local model next to everything else.
