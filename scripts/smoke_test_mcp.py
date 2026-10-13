"""Read-only MCP smoke test: initialize, tools/list, get_health and resolve_symbol.

Uses MCP_BEARER_TOKEN from local .env. Never prints credentials or account data.
"""
import argparse
import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def bearer_token():
    token = os.getenv("MCP_BEARER_TOKEN", "").strip()
    if token:
        return token
    env = Path(__file__).resolve().parents[1] / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith("MCP_BEARER_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise RuntimeError("MCP_BEARER_TOKEN not configured in .env")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8001/mcp")
    parser.add_argument("--symbol", default="XAUUSD")
    parser.add_argument("--timeout", type=float, default=20)
    args = parser.parse_args()
    token = bearer_token()
    session = None

    def call(method, params=None, request_id=1):
        nonlocal session
        payload = json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}}).encode()
        headers = {
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-03-26",
        }
        if session:
            headers["Mcp-Session-Id"] = session
        req = Request(args.url, data=payload, headers=headers, method="POST")
        with urlopen(req, timeout=args.timeout) as resp:
            session = resp.headers.get("Mcp-Session-Id") or session
            body = resp.read().decode("utf-8")
            if "text/event-stream" in resp.headers.get("Content-Type", ""):
                events = [line[5:].strip() for line in body.splitlines() if line.startswith("data:")]
                if not events:
                    raise ValueError("SSE response missing data")
                body = events[-1]
            result = json.loads(body)
            if "error" in result or result.get("result", {}).get("isError"):
                error = result.get("error")
                if error:
                    raise ValueError("MCP protocol error: " + str(error.get("code", "unknown")) + " " + str(error.get("message", "unknown"))[:180])
                raise ValueError("MCP tool error during " + method + ": " + str(params.get("name", "unknown")) + " (check REST endpoint and symbol)")
            return result.get("result", {})

    try:
        init = call("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "mt5-smoke-test", "version": "1.0"}}, 1)
        print("PASS initialize: " + str(init.get("serverInfo", {}).get("name", "server")))
        listed = call("tools/list", {}, 2)
        names = {tool["name"] for tool in listed.get("tools", [])}
        expected = {"get_health", "get_account", "get_terminal", "resolve_symbol", "get_tick", "get_spread", "get_ohlcv", "get_positions", "get_orders", "get_deal_history"}
        missing = expected - names
        if missing:
            raise ValueError("Missing tools: " + ", ".join(sorted(missing)))
        print("PASS tools/list: " + str(len(names)) + " tools")
        call("tools/call", {"name": "get_health", "arguments": {}}, 3)
        print("PASS tools/call get_health")
        try:
            call("tools/call", {"name": "resolve_symbol", "arguments": {"symbol": args.symbol}}, 4)
            print("PASS tools/call resolve_symbol")
        except ValueError as exc:
            print("FAIL tools/call resolve_symbol: " + str(exc))
            return 1
        print("No trading operations were requested; no credentials or account details printed.")
        return 0
    except HTTPError as exc:
        print("FAIL HTTP " + str(exc.code) + " (body hidden)")
    except (URLError, TimeoutError, ValueError) as exc:
        print("FAIL " + type(exc).__name__ + ": " + str(exc)[:180])
    return 1


if __name__ == "__main__":
    sys.exit(main())
