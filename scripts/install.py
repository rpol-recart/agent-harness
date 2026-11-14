"""Dependency-free installer. dotenv is data, never executed as shell code."""
import argparse
from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

from smoke import check_connection

ROOT = Path(__file__).resolve().parent.parent
FIELDS = ("TOOL_DISCOVERY_URL", "TOOL_DISCOVERY_API_KEY", "AGENT_MODEL")


def read_env(path):
    values = {}
    for number, line in enumerate(path.read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, value = line.partition("=")
        if not sep or name not in FIELDS or name in values:
            raise ValueError(f"Invalid/duplicate field in env file at line {number}")
        value = value.strip()
        if value[:1] in ("'", '"'):
            if len(value) < 2 or value[-1] != value[0]:
                raise ValueError(f"Unclosed quote at line {number}")
            value = value[1:-1]
        values[name] = value
    return values


def validate(values):
    for name in FIELDS:
        value = values.get(name, "")
        if not value or any(c in value for c in "\r\n{}\x00"):
            raise ValueError(f"Missing or invalid {name}")
    url = urlsplit(values["TOOL_DISCOVERY_URL"])
    if (not url.hostname or url.username or url.password or url.fragment or url.query
            or url.path.rstrip("/") != "/mcp"):
        raise ValueError("URL must be an /mcp endpoint without credentials/query/fragment")
    if url.scheme != "https" and not (url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")):
        raise ValueError("Use HTTPS (HTTP is allowed only for loopback smoke)")
    if any(c.isspace() for c in values["TOOL_DISCOVERY_API_KEY"]):
        raise ValueError("API key must not contain whitespace")
    if not re.fullmatch(r"[^/\s#]+/[^\s#]+(?:#[^\s#]+)?", values["AGENT_MODEL"]):
        raise ValueError("AGENT_MODEL must be provider/model-id (optional #variant)")


def render(value, values):
    if isinstance(value, str):
        return re.sub(r"\{env:([A-Z_]+)\}", lambda m: values[m[1]], value)
    if isinstance(value, list):
        return [render(v, values) for v in value]
    if isinstance(value, dict):
        return {k: render(v, values) for k, v in value.items()}
    return value


def atomic_write(path, data):
    fd, temporary = tempfile.mkstemp(prefix=".harness-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    started = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="dotenv data file; otherwise use .env beside install.sh, or prompt")
    args = parser.parse_args()
    version = subprocess.check_output(["opencode", "--version"], text=True, stderr=subprocess.DEVNULL)
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", version)
    if not match or tuple(map(int, match.groups())) < (2, 2, 0):
        raise ValueError("opencode >=2.2 required (tested with 2.2.7)")
    path = args.env_file or ROOT / ".env"
    if args.env_file or path.exists():
        values = read_env(path)
    elif sys.stdin.isatty():
        values = {"TOOL_DISCOVERY_URL": input("TOOL_DISCOVERY_URL: ").strip(),
                  "TOOL_DISCOVERY_API_KEY": getpass.getpass("TOOL_DISCOVERY_API_KEY (hidden): ").strip(),
                  "AGENT_MODEL": input("AGENT_MODEL (provider/model-id): ").strip()}
    else:
        raise ValueError("Non-interactive mode requires .env beside install.sh or --env-file")
    validate(values)
    config = render(json.loads((ROOT / "opencode.json.template").read_text()), values)
    target = Path.home() / ".config" / "opencode"
    # This harness intentionally installs to HOME, not to a possibly inherited dev XDG path.
    target.mkdir(parents=True, exist_ok=True, mode=0o700)
    files = {target / "opencode.json": (json.dumps(config, ensure_ascii=False, indent=2) + "\n").encode(),
             target / "AGENTS.md": (ROOT / "AGENTS.md").read_bytes()}
    files.update({target / "agents2" / p.name: p.read_bytes() for p in (ROOT / "agents2").glob("*.md")})
    changed = {p: data for p, data in files.items() if not p.exists() or p.read_bytes() != data}
    jsonc = target / "opencode.jsonc"
    backup = None
    if any(p.exists() for p in changed) or jsonc.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = target / ("harness-backup-" + stamp)
        backup.mkdir(mode=0o700)
        for p in changed:
            if p.exists():
                dest = backup / p.relative_to(target)
                dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                shutil.copy2(p, dest)
                dest.chmod(0o600)
        if jsonc.exists():
            shutil.copy2(jsonc, backup / jsonc.name)
            (backup / jsonc.name).chmod(0o600)
            jsonc.unlink()  # otherwise it can override the installed JSON
    for p, data in changed.items():
        p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        atomic_write(p, data)
    (target / "opencode.json").chmod(0o600)
    if backup:
        print(f"Previous files backed up to {backup}")
    check_connection(config)
    print(f"Installed in {time.monotonic() - started:.2f}s. Config: {target / 'opencode.json'} (0600)")
    print("Next: opencode auth login (or set your provider's environment variable), then opencode")
    print("MCP-only check: python3 scripts/smoke.py ~/.config/opencode/opencode.json (no LLM key needed)")
    print("OpenCode 2.2.7: create a session before checking MCP status; see README.")
    print("Restart existing OpenCode sessions to load the new configuration.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        # Never include exception strings: HTTP errors/config values can contain credentials.
        print("Install failed: check opencode version, env fields, file access, URL/TLS and API key. See README troubleshooting.", file=sys.stderr)
        raise SystemExit(1)
