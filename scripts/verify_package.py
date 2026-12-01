"""Inspect built artifacts for resources and accidental private-file inclusion."""

from pathlib import Path
from tarfile import open as tar_open
from zipfile import ZipFile


def main():
    wheel = max(Path("dist").glob("*.whl"), key=lambda path: path.stat().st_mtime)
    source = max(Path("dist").glob("*.tar.gz"), key=lambda path: path.stat().st_mtime)
    with ZipFile(wheel) as archive:
        names = archive.namelist()
        assert "ai_sre_agent/migrations/002_investigation.sql" in names
        assert "ai_sre_agent/migrations/006_retention_and_indexes.sql" in names
        assert "ai_sre_agent/runbooks/database.md" in names
        assert "ai_sre_agent/launch.py" in names
        assert any(name.endswith("entry_points.txt") for name in names)
    with tar_open(source) as archive:
        source_names = [name.partition("/")[2] for name in archive.getnames()]
        for name in (
            "tests/conftest.py",
            "infra/compose.yml",
            "constraints.txt",
            "main.py",
            ".env.example",
            "docs/otel-result.schema.json",
            "ai_sre_agent/otel_testing.py",
            "infra/postgres/runtime-grants.sql",
            "examples/replay_adapter.py",
            "docs/assets/console-demo.png",
            "docs/verification/local-verification.json",
        ):
            assert name in source_names, name
        names += source_names
    assert not any(
        name == ".env" or name.startswith((".demo/", ".otel-test/", ".aws/", ".venv/"))
        for name in names
    )
    print(
        "Package verification passed: wheel resources, console entrypoints, source lab/test files and private-file exclusions."
    )


if __name__ == "__main__":
    main()
