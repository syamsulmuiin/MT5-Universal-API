# MT5 Universal API Gateway

**REST API + optional read-only MCP adapter for MetaTrader 5.** Designed for a Windows host running an authenticated MT5 desktop terminal. API clients may run on any platform.

> **Status:** v4.0 REST implementation; MCP adapter is an optional development integration. The repository has no web dashboard. Live broker compatibility, public-domain access, and ChatGPT MCP connectivity are **not yet verified**.

## Architecture

```text
API clients --HTTPS reverse proxy--> FastAPI REST (127.0.0.1:8000)
                                        | X-API-Key
                                        v
                              Windows MetaTrader 5 terminal
                                        |
                                  broker demo account

MCP clients --HTTPS/OAuth gateway--> MCP adapter (127.0.0.1:8001)
                                        | separate MCP Bearer token
                                        v
                              local REST API (X-API-Key)
```

The REST gateway and MCP adapter run as **separate processes**. MCP tools are **read-only**; the REST API includes trade execution routes guarded by `ALLOW_TRADING`. No browser dashboard is served at `/`.

## Quick start — Windows PowerShell

Prerequisites: Python compatible with the official `MetaTrader5` package, Windows, installed MT5 terminal, and a **logged-in demo account**. Use one Uvicorn worker per MT5 terminal.

```powershell
git clone https://github.com/syamsulmuiin/MT5-Universal-API.git
cd MT5-Universal-API
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
python run.py
```

Default MT5 terminal: `C:/Program Files/MetaTrader 5/terminal64.exe`. Change `MT5_PATH` only when needed. The gateway uses the **account currently logged in to that terminal**; it does not require or read broker credentials from `.env`. If startup fails, check terminal path, active login, and Python/MT5 compatibility.

On startup, `generate_api_key.py` replaces the placeholder `API_KEY` in `.env` with a random 256-bit key; it preserves an existing valid key. **Never commit `.env`.** To rotate REST credentials deliberately:

```powershell
python generate_api_key.py --rotate
# Rotate MCP independently: python generate_api_key.py --rotate-mcp
# Restart affected services and update clients.
```

## Configuration

See [Environment configuration](docs/CONFIGURATION.md) for a complete variable reference, demo safety, and reverse-proxy considerations. The authoritative template is [`.env.example`](.env.example).

| Variable | Purpose | Default/example |
| --- | --- | --- |
| `MT5_PATH` | Installed MT5 terminal executable | `C:/Program Files/MetaTrader 5/terminal64.exe` |
| `API_KEY` | Secret for REST `X-API-Key` header | Generated automatically |
| `ALLOW_TRADING` | Enable trade-changing REST operations | `false` |
| `HOST`, `PORT` | REST listener | `127.0.0.1`, `8000` |
| `MCP_BEARER_TOKEN` | Separate MCP authorization token | Auto-generated if missing/placeholder |
| `MCP_HOST`, `MCP_PORT` | MCP listener | `127.0.0.1`, `8001` |
| `MCP_ALLOWED_HOSTS` | Accepted public/local Host headers, comma-separated | Local-only when empty |
| `MCP_ALLOWED_ORIGINS` | Accepted browser origins, comma-separated | Local-only when empty |
| `MT5_API_BASE_URL` | REST URL used by MCP adapter | `http://127.0.0.1:8000` |

## REST API

- Interactive API specification: `http://127.0.0.1:8000/docs`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`
- Root `/`: no dashboard
- Authenticated health: `GET /api/health`
- Header on all `/api/*` endpoints: `X-API-Key: <your secret>`

Examples (PowerShell):

```powershell
$key = ((Get-Content .env | Where-Object { $_ -match '^API_KEY=' }) -replace '^API_KEY=', '').Trim()
$headers = @{ 'X-API-Key' = $key }
Invoke-RestMethod 'http://127.0.0.1:8000/api/health' -Headers $headers
Invoke-RestMethod 'http://127.0.0.1:8000/api/account' -Headers $headers
Invoke-RestMethod 'http://127.0.0.1:8000/api/ohlcv/XAUUSD?timeframe=M5&count=100' -Headers $headers
```

### Endpoint inventory (from `main.py`)

**Account and status:** `GET /api/health`, `/api/terminal`, `/api/account`, `/api/account/summary`, `/api/trading/status`, `/api/constants`.

**Symbols and quotes:** `GET /api/symbols`, `/api/symbols/resolve`, `/api/symbols/{symbol}`, `/api/symbols/selected`, `/api/symbols/count`, `/api/tick/{symbol}`, `/api/spread/{symbol}`, `/api/market/snapshot`, `/api/market/watch`; `POST /api/symbols/select`.

**Candles, ticks, and depth:** `GET /api/ohlcv/{symbol}`, `/api/ohlcv-range/{symbol}`, `/api/ohlcv-from/{symbol}`, `/api/ticks/{symbol}`, `/api/ticks-range/{symbol}`, `/api/market-depth/{symbol}`.

**Positions and orders:** `GET /api/positions`, `/api/positions/summary`, `/api/orders`; `POST /api/orders/check`, `/api/orders/market`, `/api/orders/pending`, `/api/orders/modify`, `/api/positions/stops`, `/api/positions/close`; `DELETE /api/orders/{ticket}`.

**History and calculations:** `GET /api/history/orders`, `/api/history/deals`, `/api/history/orders-by-position/{position_id}`, `/api/history/deals-by-position/{position_id}`, `/api/history/order/{ticket}`, `/api/history/deal/{ticket}`, `/api/history/summary`; `POST /api/calculate/margin`, `/api/calculate/profit`.

**Streaming:** `WS /ws/ticks` requires the `X-API-Key` WebSocket handshake header. This is polling-based streaming, not broker push streaming. Browser JavaScript cannot set arbitrary WebSocket headers.

Check `/docs` for parameter schemas and request/response details. The broker may reject operations due to symbol naming, trading permissions, volume limits, market hours, or filling policies.

## MCP adapter

Read [MCP integration guide](docs/MCP.md) before exposing MCP publicly.

```powershell
# First terminal: REST gateway
python run.py

# Second terminal: after automatic MCP_BEARER_TOKEN provisioning
python mcp_server.py
```

MCP defaults to `http://127.0.0.1:8001/mcp`. Its ten tools cover health, account, terminal, symbol resolution, tick, spread, OHLCV, positions, pending orders, and deal history. It sends REST requests using the local `API_KEY` but authenticates MCP clients using the separate `MCP_BEARER_TOKEN`.

**Important:** The current MCP adapter uses a static Bearer token, **not OAuth**. ChatGPT custom remote MCP integrations may require an OAuth-capable gateway. Publishing `/mcp` alone does not establish ChatGPT connectivity. Verify connector support and deploy appropriate authorization before connecting.

## Validation

```powershell
python -m pip install -r tests/requirements.txt
python -m pytest -q tests
python scripts/smoke_test_api.py --base-url http://127.0.0.1:8000 --symbol XAUUSD
# Optional public-domain check, only after HTTPS proxy is configured:
python scripts/smoke_test_api.py --base-url https://autonomous.kasirdigital.web.id --symbol XAUUSD
```

Static tests check contracts, not actual broker execution. The smoke test uses **GET requests only**, prints endpoint status codes, and does not place trades. A broker-specific symbol may need adjusting. Results from a running demo terminal have not yet been independently confirmed.

## Security and operational boundaries

1. Keep `ALLOW_TRADING=false` unless explicitly testing trade execution on a verified demo account. **A demo environment still requires authentication.**
2. Keep REST and MCP listeners on `127.0.0.1`; expose only through an HTTPS reverse proxy with rate limits and network access controls.
3. Keep `API_KEY` and `MCP_BEARER_TOKEN` different. Do not place either in URLs, GitHub, screenshots, or public logs.
4. Restrict Windows filesystem permissions on `.env`. Run one MT5 connection process per terminal/account; do not use multiple Uvicorn workers.
5. Never assume generic symbols resolve unambiguously. Verify account, broker, and symbol before any trade-changing call.

## Limitations

The official MT5 Python package requires a running Windows MT5 terminal; this gateway is **not** a direct broker API. MT5 GUI parity is not guaranteed (e.g., native charts, economic calendar, and login switching). Market depth and history depend on broker/terminal availability. Trading calls may fail due to broker-specific constraints. OAuth integration, remote MCP compatibility, and real-host end-to-end validation remain outstanding.

## Repository layout

```text
main.py                      FastAPI REST routes + MT5 lifecycle
run.py                       REST process entrypoint
mcp_server.py                Optional read-only MCP server
generate_api_key.py          REST API key provision/rotation
.env.example                 Documented configuration template
scripts/smoke_test_api.py    Read-only integration smoke test
tests/                       Static regression tests
docs/CONFIGURATION.md        Configuration and deployment guidance
docs/MCP.md                  MCP connection and security guidance
```

## License

No license is declared in this repository documentation. Do not assume permission to redistribute this project.
