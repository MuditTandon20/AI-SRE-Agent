"""Create local-only lab configuration without overwriting existing secrets."""

import secrets
from pathlib import Path

import yaml
from dotenv import dotenv_values

from ai_sre_agent.safety import write_private_text


def main():
    root = Path.cwd()
    if not (root / ".env").exists():
        write_private_text(
            root / ".env",
            "POSTGRES_DB=sre_agent\nPOSTGRES_USER=sre\nPOSTGRES_PASSWORD="
            + secrets.token_urlsafe(32)
            + "\n",
        )
    local = root / ".demo"
    local.mkdir(exist_ok=True)
    path = local / "lab.env"
    if not path.exists():
        names = [
            "API_TOKEN",
            "WEBHOOK_TOKEN",
            "APPROVER_TOKEN",
            "EXECUTOR_TOKEN",
            "DEMO_CONTROL_TOKEN",
        ]
        write_private_text(
            path, "".join(name + "=" + secrets.token_urlsafe(32) + "\n" for name in names)
        )
    values = dotenv_values(path)
    configuration = yaml.safe_load(
        (root / "infra" / "alertmanager.yml").read_text(encoding="utf-8")
    )
    configuration["receivers"][0]["webhook_configs"][0]["http_config"] = {
        "authorization": {"credentials": values["WEBHOOK_TOKEN"]}
    }
    target = local / "alertmanager.yml"
    write_private_text(target, yaml.safe_dump(configuration))
    print("Local lab configuration prepared in .demo/; existing .env and tokens preserved.")


if __name__ == "__main__":
    main()
