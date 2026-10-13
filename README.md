# MT5 Universal API Gateway

**REST API + optional read-only MCP adapter for MetaTrader 5.** Designed for a Windows host running an authenticated MT5 desktop terminal. API clients may run on any platform.

> **Status:** REST v4.0 with 41 endpoints, one tick WebSocket, and an optional read-only MCP adapter with 10 tools. Public HTTPS access and selected trading operations were verified on an Exness demo account on 13 October 2026. The omitted-stop order check was remotely verified. Resolver eligibility and optional market-depth handling have new local regression coverage and require deployment verification; see [Validation](#validation).

## Architecture

| Service | Public endpoint | Local upstream | Client authentication |
| --- | --- | --- | --- |
| REST | `https://api.kasirdigital.web.id` | `http://127.0.0.1:8000` | `X-API-Key` |
| WebSocket | `wss://api.kasirdigital.web.id/ws/ticks` | REST process | `X-API-Key` handshake header |
| MCP | `https://mcp.kasirdigital.web.id/mcp` | `http://127.0.0.1:8001/mcp` | Separate Bearer token |

The MCP adapter calls the local REST gateway, which attaches to the authenticated Windows MT5 terminal. These public addresses describe the current demo deployment; configure your own DNS and proxy when deploying elsewhere.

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
| `SYMBOL_TICK_MAX_AGE_SECONDS` | Maximum tick age for automatic generic resolution | `300` |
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

Check `/docs` for parameter schemas and request/response details. Volume validation uses the broker's current `volume_min`, `volume_max` and `volume_step`; invalid sizes receive HTTP 422 before MT5 order calls. Clients use generic pairs such as `XAUUSD` and `EURUSD`; the gateway resolves broker names internally. For six-letter pair requests, candidates must match `currency_base + currency_profit` when those fields are populated. This distinguishes standard XAU/USD from the USD/USD 24/7 variant even when both have quotes. Broker prefixes and suffixes are supported through matching pair metadata. Non-pair exact names remain available for historical reads. Pair candidates are filtered to non-custom instruments permitting new positions (long-only, short-only or full), with finite positive bid/ask, ask >= bid, and a quote no older than `SYMBOL_TICK_MAX_AGE_SECONDS`. Quote age is measured after reading the tick, with up to five seconds of broker clock lead tolerated; larger future timestamps are excluded. An eligible exact generic broker name has priority; otherwise one eligible matching pair is selected. No eligible pair or several equivalent active broker variants return 409. An inactive exact generic name does not mask an active suffix variant. A matched but unselected candidate is selected in Market Watch before checking its tick. Market closure or missing quotes can prevent generic resolution; use an exact broker name for historical reads. Exact-name resolution is not a guarantee of trading permission; broker order checks still apply. The broker may reject requests due to trading permissions, market hours, stop distances or filling policies.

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
python scripts/smoke_test_api.py --base-url https://api.kasirdigital.web.id --symbol XAUUSD
```

The six static checks in `tests/test_gateway_contract.py` cover syntax, unique routes, critical endpoints, secret-file exclusion, the default trading gate and execution guards. They do not require MT5 or place trades. Obsolete dashboard checks and duplicate tests have been removed. Static tests check contracts, not actual broker execution. `tests/test_input_boundaries.py` adds seven date/WebSocket behavioral tests; run all 23 behavioral cases with `python -m unittest discover -s tests -p "test_*.py" -v`. `tests/test_symbol_depth.py` adds sixteen behavioral tests using a fake MT5 boundary and can also run with `python -m unittest discover -s tests -p test_symbol_depth.py -v`. The smoke test uses **GET requests only**, prints endpoint status codes, and does not place trades. Keep generic pair inputs; the gateway performs broker mapping. The following results were observed on the demo deployment on 13 October 2026. They cover specific operations, not every endpoint or broker.

| Check | Status |
| --- | --- |
| REST and MCP authentication; terminal/account connectivity | Verified |
| EURUSD resolution to EURUSDm; tick, spread and M5 candles | Verified |
| Market entry at 0.01 lot, SL/TP attachment, close and deal history | Verified |
| SL/TP update and readback from MT5 | Verified |
| Pending placement, price/SL/TP modification and cancellation | Verified |
| WebSocket repeated snapshots, reconnect and invalid-key rejection | Verified |
| Constants, selected symbols and symbol count after route fixes | Verified |
| Below-minimum, above-maximum and off-step volume rejection | Verified: HTTP 422 |
| Order check with explicit SL/TP or explicit zero stops | Verified |
| Order check with omitted SL/TP/filling | Verified remotely on XAUUSDm: HTTP 200, valid=true |
| XAUUSDm 0.01 lot entry, stop update, close; pending create/modify/delete | Verified remotely; no test positions/orders remain |
| Buy/sell limit, stop and stop-limit order checks | Verified remotely; no execution of stop/stop-limit pending orders |
| Generic XAUUSD eligibility filter | Sixteen resolver/depth behavioral regressions passed; deployment verification pending |
| Unsupported market depth response | Local regression passed; previous deployment returned 502 twice |
| `ALLOW_TRADING=false` execution rejection | Deferred during authorized demo testing |
| Controlled restart with an open position/order | Not tested |
| Native ChatGPT connector/OAuth integration and other brokers | Not tested |

SL/TP attachment and modification were verified; execution caused by a stop being hit was not tested. Test positions were closed and pending orders cancelled. The last remote readback showed no open positions or pending orders.

The omitted-stop failure was reproduced before the final fix: Pydantic retained integer defaults `0`, while explicitly supplied values became floats. Stop-price defaults now use `0.0`; the minimal omitted-stop request was successfully re-tested remotely on XAUUSDm. Example:

```json
{"symbol": "EURUSDm", "side": "buy", "volume": 0.01}
```

Send it to `POST /api/orders/check` with the API key. This endpoint validates without placing an order. A broker result with `valid=true` is expected when the account, market and symbol permit the request; broker validation failures remain distinct from HTTP transport errors.

For the complete endpoint, timeframe, MCP and WebSocket retest, see [13 October 2026 validation report](docs/VALIDATION-20261013.md).

## Security and operational boundaries

1. Keep `ALLOW_TRADING=false` unless explicitly testing trade execution on a verified demo account. **A demo environment still requires authentication.**
2. Keep REST and MCP listeners on `127.0.0.1`; expose only through an HTTPS reverse proxy with rate limits and network access controls.
3. Keep `API_KEY` and `MCP_BEARER_TOKEN` different. Do not place either in URLs, GitHub, screenshots, or public logs.
4. Restrict Windows filesystem permissions on `.env`. Run one MT5 connection process per terminal/account; do not use multiple Uvicorn workers.
5. Never assume generic symbols resolve unambiguously. Verify account, broker, and symbol before any trade-changing call.

## Limitations

The official MT5 Python package requires a running Windows MT5 terminal; this gateway is **not** a direct broker API. MT5 GUI parity is not guaranteed (e.g., native charts, economic calendar, and login switching). Market depth and history depend on broker/terminal availability. If `ticks_bookdepth=0`, the depth endpoint returns HTTP 200 with `available=false`, `reason=broker_depth_not_supported` and `levels=[]`, without attempting a subscription. Supported but empty books return `available=false`, `reason=book_empty`. Actual MT5 subscription/read failures remain HTTP 502; supported books return `available=true` and existing `levels`. Depth availability does not determine whether a symbol can be traded. Trading calls may fail due to broker-specific constraints. The tested demo flows do not establish full endpoint coverage, compatibility with other brokers, or native ChatGPT connector/OAuth support.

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

