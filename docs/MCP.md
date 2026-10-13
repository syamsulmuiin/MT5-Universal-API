# MCP integration

`mcp_server.py` provides read-only MT5 access through Model Context Protocol. It runs separately from the REST gateway and calls its API; it does not initialize the MT5 terminal itself.

## Connections

| Connection | Address | Authentication |
| --- | --- | --- |
| Local MCP | `http://127.0.0.1:8001/mcp` | `Authorization: Bearer <MCP_BEARER_TOKEN>` |
| Demo public MCP | `https://mcp.kasirdigital.web.id/mcp` | Same Bearer token |
| MCP to REST | `http://127.0.0.1:8000/api/*` | `X-API-Key: <API_KEY>` |

The server uses stateless streamable HTTP with JSON responses. `Terminating session: None` is expected when a stateless request finishes; it does not indicate a terminal disconnection.

## Tools

| Tool | REST operation |
| --- | --- |
| `get_health` | GET `/api/health` |
| `get_account` | GET `/api/account` |
| `get_terminal` | GET `/api/terminal` |
| `resolve_symbol` | GET `/api/symbols/resolve` |
| `get_tick` | GET `/api/tick/{symbol}` |
| `get_spread` | GET `/api/spread/{symbol}` |
| `get_ohlcv` | GET `/api/ohlcv/{symbol}` |
| `get_positions` | GET `/api/positions` |
| `get_orders` | GET `/api/orders` |
| `get_deal_history` | GET `/api/history/deals` |

Use generic instruments such as `XAUUSD`; the gateway resolves broker symbols internally. OHLCV `count` is limited to 1–1000. Deal-history timestamps require a timezone and `start < end`. REST validation failures appear as MCP tool errors with `isError=true`, even when the HTTP response carrying the MCP result is 200.

MCP exposes no order-entry, stop-modification, close or cancellation tools. An unknown tool returns an error; negative tests may produce a corresponding server log entry.

## Setup and verification

Install the project dependencies and configure `.env` as described in [Configuration and deployment](CONFIGURATION.md). Start REST, then start MCP in a separate terminal:

```powershell
python mcp_server.py
```

Startup provisions a missing or placeholder MCP token. Existing custom tokens are preserved; tokens shorter than 32 characters are refused. Rotate independently with `python generate_api_key.py --rotate-mcp`, update clients and restart MCP.

Test initialization, tool discovery and read-only calls:

```powershell
python scripts/smoke_test_mcp.py --url http://127.0.0.1:8001/mcp --symbol XAUUSD --timeout 25
```

Use `https://mcp.kasirdigital.web.id/mcp` for the public deployment. The client must support static Bearer authentication. This adapter does not implement OAuth; a successful MCP protocol test does not establish compatibility with a native ChatGPT connector or any other client that requires a different authorization flow.

## Host and origin configuration

For the demo public hostname:

```dotenv
MCP_ALLOWED_HOSTS=mcp.kasirdigital.web.id,mcp.kasirdigital.web.id:443,127.0.0.1,127.0.0.1:*,localhost,localhost:*
MCP_ALLOWED_ORIGINS=https://mcp.kasirdigital.web.id
```

Host values contain no scheme or path. Origins contain a scheme and host, with an optional port and no path. Both settings accept comma-separated values; empty values retain local-only defaults. Restart MCP after changing them.

Keep `MCP_HOST=127.0.0.1` when the proxy is local. The Host allowlist is independent of the listener address. DNS rebinding protection and Bearer authentication remain enabled.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| HTTP 401 | Check the MCP token and proxy forwarding of `Authorization` |
| Tool reports REST HTTP 401 | Check the REST API key loaded by both processes |
| Tool reports unreachable/HTTP 502 | Check REST, `MT5_API_BASE_URL` and terminal connectivity |
| HTTP 421 Invalid Host | Add the actual proxy hostname/port to `MCP_ALLOWED_HOSTS` |
| HTTP 403 Invalid Origin | Add the intended browser origin to `MCP_ALLOWED_ORIGINS` |
| Cloudflare 1010 | Inspect Security Events; use the exact `/mcp` path and a scoped exception if required |
| Generic symbol tool error | Verify the deployed resolver, pair identity, trading mode and current quotes |
| Date-range tool error | Supply timezone-aware timestamps in ascending order |

After the gateway restart on 13 October 2026, the generic-input retest verified all ten tools, protocol/list operations, Bearer rejection and ascending-date validation. Generic `XAUUSD` resolution succeeded through the REST gateway. Current validation status and deployment checks are maintained in [README validation](../README.md#validation).

The authenticated REST `/api/integration/capabilities` endpoint lets any REST client verify remote execution compatibility; NeuralMT5 is one consumer. MCP already exposes standard discovery through initialization and `tools/list`. It does not add MCP execution tools or change Bearer authentication. HTTP 404 at that path requires updating and restarting REST, not changing the MCP URL or token.
