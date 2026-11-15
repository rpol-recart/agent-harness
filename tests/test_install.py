"""Installer contract tests: 3-field compatibility, opt-in MCP, backups, permissions."""
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

BASE = {
    "TOOL_DISCOVERY_URL": "https://mcp.example.test/mcp",
    "TOOL_DISCOVERY_API_KEY": "tdk_example_key",
    "AGENT_MODEL": "opencode-go/gpt-6-luna",
}


def load_install():
    spec = importlib.util.spec_from_file_location("harness_install", SCRIPTS / "install.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def harness(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # Fake CLI: the installer only needs `opencode --version` to report >=2.2.
    shim = bin_dir / "opencode"
    shim.write_text("#!/bin/sh\necho 2.2.7\n")
    shim.chmod(0o755)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    install = load_install()
    smoke_calls = []
    # No live MCP server in tests: record the config the installer would smoke-check.
    monkeypatch.setattr(install, "check_connection", lambda config: smoke_calls.append(config))
    return {"install": install, "home": home, "tmp": tmp_path, "smoke": smoke_calls}


def run_install(harness, monkeypatch, extra=None):
    values = dict(BASE)
    values.update(extra or {})
    env_file = harness["tmp"] / "input.env"
    env_file.write_text("".join(f"{name}={value}\n" for name, value in values.items()))
    monkeypatch.setattr(sys, "argv", ["install.py", "--env-file", str(env_file)])
    return harness["install"].main()


def target_dir(harness):
    return harness["home"] / ".config" / "opencode"


def installed_config(harness):
    return json.loads((target_dir(harness) / "opencode.json").read_text())


def test_three_fields_keep_previous_config(harness, monkeypatch):
    assert run_install(harness, monkeypatch) == 0
    config = installed_config(harness)
    assert len(config["agent"]) == 9
    assert set(config["agent"]) == {"orchestrator", "worker", "reviewer", "architect", "scientist",
                                    "ds-researcher", "researcher", "experiment-runner", "skill-curator"}
    assert config["plugins"] == ["-opencode.provider.vllm"]
    assert list(config["mcp"]["servers"]) == ["tool-discovery"]
    assert config["mcp"]["servers"]["tool-discovery"]["url"] == BASE["TOOL_DISCOVERY_URL"]
    assert config["mcp"]["servers"]["tool-discovery"]["headers"]["Authorization"] == \
        "Bearer " + BASE["TOOL_DISCOVERY_API_KEY"]
    assert config["model"] == BASE["AGENT_MODEL"]
    assert all(agent["model"] == BASE["AGENT_MODEL"] for agent in config["agent"].values())
    assert config["agent"]["orchestrator"]["prompt"] == \
        "{file:~/.config/opencode/agents2/orchestrator.md}"
    assert (target_dir(harness) / "AGENTS.md").is_file()
    assert (target_dir(harness) / "agents2" / "orchestrator.md").is_file()
    assert harness["smoke"] and list(harness["smoke"][0]["mcp"]["servers"]) == ["tool-discovery"]


def test_exa_url_enables_exa(harness, monkeypatch):
    assert run_install(harness, monkeypatch, {"EXA_MCP_URL": "https://exa.example.test/mcp"}) == 0
    servers = installed_config(harness)["mcp"]["servers"]
    assert list(servers) == ["tool-discovery", "exa"]
    assert servers["exa"] == {"type": "remote", "url": "https://exa.example.test/mcp", "disabled": False}


def test_zread_url_without_key_is_rejected(harness, monkeypatch):
    with pytest.raises(ValueError, match="ZREAD_API_KEY"):
        run_install(harness, monkeypatch, {"ZREAD_MCP_URL": "https://zread.example.test/mcp"})
    assert not (target_dir(harness) / "opencode.json").exists()
    # A key without its URL would be silently dropped, so it is rejected too.
    with pytest.raises(ValueError, match="ZREAD_API_KEY"):
        run_install(harness, monkeypatch, {"ZREAD_API_KEY": "orphan_key"})


def test_all_optional_servers_enabled(harness, monkeypatch):
    assert run_install(harness, monkeypatch, {
        "EXA_MCP_URL": "https://exa.example.test/mcp",
        "ZREAD_MCP_URL": "https://zread.example.test/mcp",
        "ZREAD_API_KEY": "zread_example_key",
        "WEB_READER_MCP_URL": "https://reader.example.test/mcp",
        "WEB_READER_API_KEY": "reader_example_key",
    }) == 0
    servers = installed_config(harness)["mcp"]["servers"]
    assert list(servers) == ["tool-discovery", "exa", "zread", "web-reader"]
    assert "headers" not in servers["exa"]
    assert servers["zread"]["headers"] == {"Authorization": "Bearer zread_example_key"}
    assert servers["web-reader"]["headers"] == {"Authorization": "Bearer reader_example_key"}
    assert all(servers[name]["disabled"] is False for name in ("exa", "zread", "web-reader"))


def test_unknown_field_is_rejected(harness, monkeypatch):
    values = dict(BASE)
    values["UNEXPECTED_FIELD"] = "x"
    env_file = harness["tmp"] / "input.env"
    env_file.write_text("".join(f"{name}={value}\n" for name, value in values.items()))
    with pytest.raises(ValueError, match="Invalid/duplicate field"):
        harness["install"].read_env(env_file)


def test_http_non_loopback_is_rejected(harness, monkeypatch):
    with pytest.raises(ValueError, match="HTTPS"):
        run_install(harness, monkeypatch, {"TOOL_DISCOVERY_URL": "http://mcp.example.test/mcp"})
    with pytest.raises(ValueError, match="HTTPS"):
        run_install(harness, monkeypatch, {"EXA_MCP_URL": "http://exa.example.test/mcp"})
    assert not (target_dir(harness) / "opencode.json").exists()


def test_existing_config_is_backed_up(harness, monkeypatch):
    target = target_dir(harness)
    target.mkdir(parents=True)
    existing = target / "opencode.json"
    existing.write_text('{"previous": true}\n')
    existing.chmod(0o644)
    jsonc = target / "opencode.jsonc"
    jsonc.write_text('{"previous_jsonc": true}\n')
    assert run_install(harness, monkeypatch) == 0
    backups = sorted(target.glob("harness-backup-*"))
    assert len(backups) == 1
    assert (backups[0] / "opencode.json").read_text() == '{"previous": true}\n'
    assert (backups[0] / "opencode.jsonc").read_text() == '{"previous_jsonc": true}\n'
    assert not jsonc.exists()
    assert stat.S_IMODE((backups[0] / "opencode.json").stat().st_mode) == 0o600
    assert stat.S_IMODE((backups[0] / "opencode.jsonc").stat().st_mode) == 0o600
    assert stat.S_IMODE(backups[0].stat().st_mode) == 0o700


def test_config_permissions_are_0600(harness, monkeypatch):
    assert run_install(harness, monkeypatch) == 0
    target = target_dir(harness)
    assert stat.S_IMODE((target / "opencode.json").stat().st_mode) == 0o600
    assert stat.S_IMODE(target.stat().st_mode) == 0o700


def run_installer_cli(tmp_path, values):
    """Run install.py as a real subprocess to test the __main__ stderr contract."""
    home = tmp_path / "cli-home"
    home.mkdir()
    bin_dir = tmp_path / "cli-bin"
    bin_dir.mkdir()
    shim = bin_dir / "opencode"
    shim.write_text("#!/bin/sh\necho 2.2.7\n")
    shim.chmod(0o755)
    env_file = tmp_path / "cli.env"
    env_file.write_text("".join(f"{name}={value}\n" for name, value in values.items()))
    env = {"HOME": str(home), "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    return subprocess.run([sys.executable, str(SCRIPTS / "install.py"), "--env-file", str(env_file)],
                          capture_output=True, text=True, env=env)


def test_cli_names_missing_key_field_without_echoing_values(tmp_path):
    # A validation failure must name the field (T3.3) instead of the generic hint,
    # and must never repeat the configured URL/credentials on stderr.
    result = run_installer_cli(tmp_path, dict(BASE, ZREAD_MCP_URL="https://zread.example.test/mcp"))
    assert result.returncode == 1
    assert "ZREAD_API_KEY" in result.stderr
    assert "zread.example.test" not in result.stderr + result.stdout
    assert not (tmp_path / "cli-home" / ".config" / "opencode" / "opencode.json").exists()


def test_cli_names_orphan_key_field_without_echoing_value(tmp_path):
    # A key without its URL would be silently dropped: the field name alone is reported.
    result = run_installer_cli(tmp_path, dict(BASE, ZREAD_API_KEY="zread_orphan_secret_value"))
    assert result.returncode == 1
    assert "ZREAD_API_KEY" in result.stderr
    assert "zread_orphan_secret_value" not in result.stderr + result.stdout