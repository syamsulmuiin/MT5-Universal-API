"""Read-only MCP adapter for MT5 Universal API.

Runs independently of the MT5 process. Expose behind HTTPS and an OAuth-capable
gateway for ChatGPT remote connectors; bearer-token mode is for trusted MCP clients.
"""
import json
import os
import secrets
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

from dotenv import load_dotenv
from generate_api_key import provision, ENV_FILE
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

provision()
load_dotenv(dotenv_path=ENV_FILE, override=True)
def env_list(name, default):
    """Read a comma-separated allowlist; an empty value keeps local defaults."""
    return [item.strip() for item in os.getenv(name, "").split(",") if item.strip()] or default


mcp = FastMCP(
    "MT5 Universal API (read-only)",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=env_list(
            "MCP_ALLOWED_HOSTS",
            ["127.0.0.1", "127.0.0.1:*", "localhost", "localhost:*", "[::1]", "[::1]:*"],
        ),
        allowed_origins=env_list(
            "MCP_ALLOWED_ORIGINS",
            ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"],
        ),
    ),
)


def api(path, params=None):
    base = os.getenv("MT5_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    key = os.getenv("API_KEY", "")
    if not key:
        raise ValueError("API_KEY not configured")
    url = base + "/api/" + path.lstrip("/")
    if params:
        url += "?" + urlencode(params)
    req = Request(url, headers={"X-API-Key": key, "Accept": "application/json"})
    try:
        with urlopen(req, timeout=15) as response:
            return json.load(response)
    except HTTPError as exc:
        # Avoid returning internal server details or authentication material.
        raise ValueError(f"MT5 API returned HTTP {exc.code}") from None
    except (URLError, TimeoutError):
        raise ValueError("MT5 API unreachable") from None


@mcp.tool()
def get_health() -> dict:
    """Check MT5 gateway and terminal connectivity."""
    return api("health")


@mcp.tool()
def get_account() -> dict:
    """Read the connected MT5 account details. Does not place trades."""
    return api("account")


@mcp.tool()
def get_terminal() -> dict:
    """Read MT5 terminal information."""
    return api("terminal")


@mcp.tool()
def resolve_symbol(symbol: str) -> dict:
    """Resolve a generic instrument name to the broker's symbol."""
    return api("symbols/resolve", {"symbol": symbol})


@mcp.tool()
def get_tick(symbol: str) -> dict:
    """Read latest bid/ask tick for a broker symbol."""
    return api("tick/" + quote(symbol, safe=""))


@mcp.tool()
def get_spread(symbol: str) -> dict:
    """Read current spread and bid/ask prices."""
    return api("spread/" + quote(symbol, safe=""))


@mcp.tool()
def get_ohlcv(symbol: str, timeframe: str = "M5", count: int = 100) -> dict:
    """Read historical OHLCV candles (max 1000 per request)."""
    if not 1 <= count <= 1000:
        raise ValueError("count must be between 1 and 1000")
    return api("ohlcv/" + quote(symbol, safe=""), {"timeframe": timeframe, "count": count})


@mcp.tool()
def get_positions() -> list:
    """List current positions (read only)."""
    return api("positions")


@mcp.tool()
def get_orders() -> list:
    """List current pending orders (read only)."""
    return api("orders")


@mcp.tool()
def get_deal_history(start: str, end: str) -> list:
    """Get closed deal history between ISO8601 timezone-aware timestamps."""
    return api("history/deals", {"start": start, "end": end})


class BearerGuard:
    """Enforce a separate MCP bearer token before processing HTTP requests."""
    def __init__(self, app, token):
        self.app, self.token = app, token

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        authorization = headers.get(b"authorization", b"").decode("utf-8", "replace")
        expected = "Bearer " + self.token
        if not secrets.compare_digest(authorization, expected):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            else:
                body = b'{"detail":"Unauthorized"}'
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
                await send({"type": "http.response.body", "body": body})
            return
        return await self.app(scope, receive, send)


if __name__ == "__main__":
    import uvicorn
    token = os.getenv("MCP_BEARER_TOKEN", "").strip()
    if len(token) < 32:
        raise SystemExit("Set MCP_BEARER_TOKEN (at least 32 characters) in .env")
    app = mcp.streamable_http_app()
    uvicorn.run(BearerGuard(app, token), host=os.getenv("MCP_HOST", "127.0.0.1"), port=int(os.getenv("MCP_PORT", "8001")), lifespan="on")
