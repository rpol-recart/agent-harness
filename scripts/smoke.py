"""Streamable HTTP initialize + tools/list using Python stdlib; no model call."""
import json
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    # Do not forward a bearer credential to a redirected host.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def check_connection(config):
    server = config["mcp"]["servers"]["tool-discovery"]
    headers = {**server["headers"], "Content-Type": "application/json",
               "Accept": "application/json, text/event-stream"}
    opener = build_opener(NoRedirect())

    def rpc(method, request_id=None, params=None):
        payload = {"jsonrpc": "2.0", "method": method}
        if request_id is not None:
            payload["id"] = request_id
        if params is not None:
            payload["params"] = params
        req = Request(server["url"], json.dumps(payload).encode(), headers, method="POST")
        with opener.open(req, timeout=30) as response:
            if response.headers.get("Mcp-Session-Id"):
                headers["Mcp-Session-Id"] = response.headers["Mcp-Session-Id"]
            if request_id is None:
                return None
            if "text/event-stream" in response.headers.get("Content-Type", ""):
                # Stop at our response rather than waiting for a persistent stream to close.
                for line in response:
                    if line.startswith(b"data: "):
                        result = json.loads(line[6:])
                        if result.get("id") == request_id:
                            break
                else:
                    raise ValueError("No response event")
            else:
                result = json.load(response)
        if result.get("id") != request_id or "error" in result:
            raise ValueError("MCP request failed")
        return result["result"]

    result = rpc("initialize", 1, {"protocolVersion": "2025-11-25", "capabilities": {},
                                  "clientInfo": {"name": "agent-harness-installer", "version": "1.0.0"}})
    headers["MCP-Protocol-Version"] = result["protocolVersion"]
    rpc("notifications/initialized")
    names = set()
    cursor = None
    for page in range(20):
        result = rpc("tools/list", page + 2, {"cursor": cursor} if cursor else {})
        names.update(tool["name"] for tool in result["tools"])
        cursor = result.get("nextCursor")
        if not cursor:
            break
    else:
        raise ValueError("tools/list pagination limit")
    if not {"search_skills", "load_skill"}.issubset(names):
        raise ValueError("Required tools missing")
    print(f"MCP initialize OK; tools/list OK ({len(names)} tools); search_skills/load_skill present")
    return sorted(names)


if __name__ == "__main__":
    try:
        check_connection(json.loads(Path(sys.argv[1]).read_text()))
    except HTTPError as error:
        print(f"MCP check failed: HTTP {error.code}; 401: API key; TLS/address: see README", file=sys.stderr)
        raise SystemExit(1)
    except (OSError, ValueError, KeyError):
        print("MCP check failed: check URL/TLS, key and server tool catalog", file=sys.stderr)
        raise SystemExit(1)
