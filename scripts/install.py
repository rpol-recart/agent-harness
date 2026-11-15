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
REQUIRED_FIELDS = ("TOOL_DISCOVERY_URL", "TOOL_DISCOVERY_API_KEY", "AGENT_MODEL")
# Opt-in remote MCP servers documented in docs/OPTIONAL-MCP.md: (server, URL field, key field).
OPTIONAL_SERVERS = (
    ("exa", "EXA_MCP_URL", None),
    ("zread", "ZREAD_MCP_URL", "ZREAD_API_KEY"),
    ("web-reader", "WEB_READER_MCP_URL", "WEB_READER_API_KEY"),
)
OPTIONAL_FIELDS = tuple(field for _, url_field, key_field in OPTIONAL_SERVERS
                        for field in (url_field, key_field) if field)
FIELDS = REQUIRED_FIELDS + OPTIONAL_FIELDS
LOOPBACK = ("localhost", "127.0.0.1", "::1")


class ValidationError(ValueError):
    """Field-level rejection whose message names fields but never their values.

    Raised by read_env/validate and reported verbatim, so the operator sees which
    env field is wrong instead of a generic hint. Messages must stay value-free:
    they travel to stderr and may end up in logs.
    """


def read_env(path):
    values = {}
    for number, line in enumerate(path.read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, value = line.partition("=")
        if not sep or name not in FIELDS or name in values:
            raise ValidationError(f"Invalid/duplicate field in env file at line {number}")
        value = value.strip()
        if value[:1] in ("'", '"'):
            if len(value) < 2 or value[-1] != value[0]:
                raise ValidationError(f"Unclosed quote at line {number}")
            value = value[1:-1]
        values[name] = value
    return values


def validate_url(name, value, require_mcp_path=False):
    url = urlsplit(value)
    if not url.hostname or url.username or url.password or url.fragment or url.query:
        raise ValidationError(f"{name} must be a URL without credentials/query/fragment")
    if require_mcp_path and url.path.rstrip("/") != "/mcp":
        raise ValidationError(f"{name} must be an /mcp endpoint")
    if url.scheme != "https" and not (url.scheme == "http" and url.hostname in LOOPBACK):
        raise ValidationError(f"{name}: use HTTPS (HTTP is allowed only for loopback smoke)")


def validate(values):
    for name in REQUIRED_FIELDS:
        value = values.get(name, "")
        if not value or any(c in value for c in "\r\n{}\x00"):
            raise ValidationError(f"Missing or invalid {name}")
    validate_url("TOOL_DISCOVERY_URL", values["TOOL_DISCOVERY_URL"], require_mcp_path=True)
    if any(c.isspace() for c in values["TOOL_DISCOVERY_API_KEY"]):
        raise ValidationError("TOOL_DISCOVERY_API_KEY must not contain whitespace")
    if not re.fullmatch(r"[^/\s#]+/[^\s#]+(?:#[^\s#]+)?", values["AGENT_MODEL"]):
        raise ValidationError("AGENT_MODEL must be provider/model-id (optional #variant)")
    for _, url_field, key_field in OPTIONAL_SERVERS:
        url = values.get(url_field, "")
        key = values.get(key_field, "") if key_field else ""
        if not url:
            if key:
                # A credential without its URL would be silently dropped: reject instead.
                raise ValidationError(f"{key_field} is set but {url_field} is missing")
            continue
        if any(c in url for c in "\r\n{}\x00"):
            raise ValidationError(f"Missing or invalid {url_field}")
        validate_url(url_field, url)
        if key_field:
            if not key:
                raise ValidationError(f"{key_field} is required when {url_field} is set")
            if any(c.isspace() for c in key):
                raise ValidationError(f"{key_field} must not contain whitespace")


def build_config(values):
    config = render(json.loads((ROOT / "opencode.json.template").read_text()), values)
    # Optional servers append after the mandatory tool-discovery entry from the template.
    for name, url_field, key_field in OPTIONAL_SERVERS:
        url = values.get(url_field, "")
        if not url:
            continue
        server = {"type": "remote", "url": url, "disabled": False}
        if key_field:
            server["headers"] = {"Authorization": "Bearer " + values[key_field]}
        config.setdefault("mcp", {}).setdefault("servers", {})[name] = server
    return config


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
    config = build_config(values)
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
    except ValidationError as error:
        # Field-level messages are built from field names only; printing them tells
        # the operator what to fix without exposing credential values.
        print(f"Install failed: {error}", file=sys.stderr)
        raise SystemExit(1)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        # Never include exception strings: HTTP errors/config values can contain credentials.
        print("Install failed: check opencode version, env fields, file access, URL/TLS and API key. See README troubleshooting.", file=sys.stderr)
        raise SystemExit(1)
