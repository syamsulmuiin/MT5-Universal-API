# MCP integration (development)

The optional `mcp_server.py` exposes **read-only** MT5 data through Model Context Protocol (MCP). It is a separate process that calls the existing REST gateway. It does not import or initialize the MT5 terminal directly.

## Components

| Connection | Endpoint | Authentication |
| --- | --- | --- |
| Public MCP | `https://mcp.kasirdigital.web.id/mcp` | `Authorization: Bearer <MCP_BEARER_TOKEN>` |
| MCP local listener | `http://127.0.0.1:8001/mcp` | Same Bearer token |
| MCP to REST | `http://127.0.0.1:8000/api/*` | `X-API-Key: <API_KEY>` |

## Available tools

| Tool | REST endpoint |
| --- | --- |
| `get_health` | `GET /api/health` |
| `get_account` | `GET /api/account` |
| `get_terminal` | `GET /api/terminal` |
| `resolve_symbol` | `GET /api/symbols/resolve` |
| `get_tick` | `GET /api/tick/{symbol}` |
| `get_spread` | `GET /api/spread/{symbol}` |
| `get_ohlcv` | `GET /api/ohlcv/{symbol}` |
| `get_positions` | `GET /api/positions` |
| `get_orders` | `GET /api/orders` |
| `get_deal_history` | `GET /api/history/deals` |

The adapter does not expose open/close order, modify SL/TP, or cancel-order tools. `get_ohlcv` limits `count` to 1–1000. Date ranges for deal history use timezone-aware ISO 8601 strings.

## Setup

1. Install dependencies: `python -m pip install -r requirements.txt`.
2. Copy `.env.example` to `.env` if necessary and ensure the REST `API_KEY` is generated.
3. The MCP process automatically generates a separate token in `.env` when missing or still a placeholder. Existing custom tokens are preserved. To rotate only MCP, run `python generate_api_key.py --rotate-mcp`.
4. Start `python run.py` and `python mcp_server.py` in separate Windows terminals.
5. Test a trusted MCP client against the local streamable HTTP endpoint `http://127.0.0.1:8001/mcp`, sending `Authorization: Bearer <MCP_BEARER_TOKEN>`.

The MCP service binds to `127.0.0.1:8001` by default. Keep it private until an authenticated HTTPS proxy is ready.

## ChatGPT connection requirements

**The current adapter is not yet a complete ChatGPT connector.** It supports static Bearer authentication, **not OAuth**. Depending on the ChatGPT plan, workspace, and custom connector capabilities, a remote MCP connector may require OAuth and additional administrative setup. A valid public HTTPS URL alone is insufficient to guarantee access.

Before attempting a connection, deploy an OAuth-capable proxy/authorization service compatible with the target client, verify streamable HTTP and token handling, and connect the endpoint in the ChatGPT connector interface where supported. The ChatGPT user must authorize the connection. Authenticated streamable HTTP initialization, tool discovery and selected tool calls were verified against the public MCP endpoint during demo testing. This does not establish a native ChatGPT connector connection or OAuth compatibility.

## Security checklist

- Use different secrets for REST and MCP; do not put either in the URL or repository.
- Keep both listeners on loopback behind TLS, access controls, and rate limiting.
- Do not expose order execution over MCP without a separate, explicitly approved design.
- Confirm the attached MT5 account is **demo** before running any trade-changing REST tests.
- Never log credentials or return sensitive authentication headers to clients.
- Revoke/rotate secrets when testing access is no longer required.

## Troubleshooting

- `401` from MCP: check the MCP Bearer token and proxy forwarding of `Authorization`.
- MCP starts but tools return `401`: check `API_KEY` in the local REST gateway environment.
- `502`/unreachable: check REST process and `MT5_API_BASE_URL`.
- MCP tools are unavailable in ChatGPT: verify connector support and OAuth requirements, not just network reachability.
- Missing symbol or no market data: inspect broker symbol resolution, market hours, and terminal connection.

## Public HTTPS hostname configuration

Set the public hostname and accepted browser origin in your private `.env`; changing domains does not require editing Python:

```dotenv
MCP_ALLOWED_HOSTS=mcp.kasirdigital.web.id,mcp.kasirdigital.web.id:443,127.0.0.1,127.0.0.1:*,localhost,localhost:*
MCP_ALLOWED_ORIGINS=https://mcp.kasirdigital.web.id
```

Both settings accept comma-separated values. Host entries contain no scheme or path. List a bare hostname and any explicit port used by your proxy. Origin entries include the scheme and optional port, without a path. Empty settings fall back to local-only access. Restart the MCP process after changing them.

Keep `MCP_HOST=127.0.0.1` when the HTTPS proxy or tunnel runs on the same machine. The public host allowlist is independent of the listener address; binding to `0.0.0.0` does not fix host validation. DNS rebinding protection and Bearer authentication remain enabled.

A `421 Invalid Host header` means the request hostname is missing from `MCP_ALLOWED_HOSTS`. A `403 Invalid Origin header` means the browser origin is missing from `MCP_ALLOWED_ORIGINS`. For Cloudflare Error 1010, inspect Security Events and configure a Browser Integrity Check exception for the MCP hostname and `/mcp` path.

## Verified scope

The public Bearer endpoint passed initialization, tool listing, account/terminal/health reads, symbol resolution, tick/spread/candle reads and empty position/order reads during demo testing on 13 October 2026. Missing or incorrect tokens returned 401. Deal-history access is exposed but was not independently exercised through MCP in this session; REST deal history was verified. See [README validation status](../README.md#validation) for pending checks.


## Resolver eligibility update

`resolve_symbol` uses the REST resolver: generic pair candidates must match broker base/profit currency metadata, be non-custom, permit new positions and have fresh valid quotes. Clients keep `XAUUSD`; the adapter uses the gateway’s internal broker mapping. A USD/USD 24/7 instrument is not a matching XAU/USD pair. An exact broker name preserves access to historical data. HTTP 409 means no eligible candidate or several eligible candidates; the MCP adapter reports it as a tool error. Deploy and restart REST to apply this behavior; the ten MCP tools are unchanged. Use the exact `/mcp` public path. In the 13 October 2026 test, `/` and `/mcp/` were blocked by Cloudflare 1010 while `/mcp` succeeded.

## Date validation

Deal-history timestamps require explicit timezone information and `start < end`. The REST gateway rejects reversed or equal ranges with HTTP 422 before invoking MT5; MCP reports this as `isError=true`. This correction requires a REST process restart after updating the project.
