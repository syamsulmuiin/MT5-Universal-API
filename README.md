# MT5 Universal API Gateway

Python FastAPI gateway for an installed MetaTrader 5 terminal. Windows host with MT5 desktop terminal is required for the official MetaTrader5 Python package; clients can run on other operating systems. One process connects to one MT5 terminal/account. Use separate processes/ports for multiple accounts.

## Setup (Windows PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
python run.py
```

The API key is generated automatically when absent. By default, the gateway attaches to `C:/Program Files/MetaTrader 5/terminal64.exe` and uses the account already logged in to that terminal. Set `MT5_PATH` only if your installation differs. `MT5_LOGIN`, `MT5_PASSWORD`, and `MT5_SERVER` are not required or read. Leave `ALLOW_TRADING=false` until you have tested read-only endpoints on a demo account. To allow execution set `ALLOW_TRADING=true` and restart. Never expose port 8000 directly to the public Internet. Use a VPN or HTTPS reverse proxy, IP restrictions, and secret management. Avoid putting credentials in source control.

Open `/docs` for interactive API documentation. The root `/` intentionally has no dashboard. The Swagger "Authorize" function does not automatically populate the custom X-API-Key header; supply the header in your API client.

## Examples

```bash
curl -H "X-API-Key: YOUR_SECRET" "http://127.0.0.1:8000/api/ohlcv/XAUUSD?timeframe=M5&count=100"
curl -H "X-API-Key: YOUR_SECRET" "http://127.0.0.1:8000/api/spread/XAUUSD"
curl -H "X-API-Key: YOUR_SECRET" "http://127.0.0.1:8000/api/account"
```

Order example (demo account only; requires ALLOW_TRADING=true):

```bash
curl -X POST "http://127.0.0.1:8000/api/orders/market" -H "X-API-Key: YOUR_SECRET" -H "Content-Type: application/json" -d '{"symbol":"EURUSD","side":"buy","volume":0.01}'
```

## API inventory

- GET /api/health, /api/terminal, /api/account
- GET /api/symbols, /api/symbols/resolve?symbol=XAUUSD, /api/symbols/{symbol}
- GET /api/tick/{symbol}, /api/spread/{symbol}, /api/ohlcv/{symbol}?timeframe=M1&count=100&start_pos=0
- GET /api/positions, /api/orders
- GET /api/history/orders?start=2026-10-01T00:00:00Z&end=2026-10-02T00:00:00Z
- GET /api/history/deals?start=2026-10-01T00:00:00Z&end=2026-10-02T00:00:00Z
- POST /api/orders/market, /api/orders/pending, /api/orders/modify
- DELETE /api/orders/{ticket}
- POST /api/positions/stops, /api/positions/close
- POST /api/calculate/margin, /api/calculate/profit

## Limitations

This is a practical baseline, not a full clone of the MT5 GUI. Login switching, economic calendar, native MT5 charts and complete GUI parity are not implemented. WebSocket polling, order_check, market depth and tick-history are implemented in later versions, with broker-dependent availability. Some MT5 GUI operations have no Python API equivalent. Symbol resolution uses exact match then a unique prefix; ambiguous names return HTTP 409 instead of guessing. Broker rules for stop distance, volume, filling and market hours still apply. MT5 history availability is controlled by the terminal and broker. The official MT5 Python integration requires a running Windows MT5 terminal; this is not a broker-independent direct connection.

## v2 API additions

- `POST /api/orders/check`: broker-side order precheck. **This does not place an order**; a successful check does not guarantee a successful execution.
- `GET /api/ohlcv-range/{symbol}?timeframe=M5&start=2026-10-01T00:00:00Z&end=2026-10-02T00:00:00Z`
- `GET /api/ticks/{symbol}?start=2026-10-01T00:00:00Z&count=1000&flags=all`
- `GET /api/ticks-range/{symbol}?start=2026-10-01T00:00:00Z&end=2026-10-01T01:00:00Z`
- `GET /api/market-depth/{symbol}`: requires broker-provided depth data.
- `GET /api/history/orders-by-position/{position_id}` and `/api/history/deals-by-position/{position_id}`
- `GET /api/history/order/{ticket}` and `/api/history/deal/{ticket}`
- `GET /api/symbols/selected`, `/api/symbols/count`, `POST /api/symbols/select`, `GET /api/constants`
- `WS /ws/ticks?symbols=EURUSD,XAUUSD&interval=1`: send `X-API-Key` as a WebSocket request header; returns a snapshot of each symbol's current tick at the chosen interval. This is polling-based streaming, not a broker push feed.

### Important operational constraints

Run on a **Windows host with an installed and logged-in MetaTrader 5 terminal**. Client devices may use any OS. The MT5 Python integration controls the local terminal; not all MT5 GUI actions are exposed. Use a strong `API_KEY`, `HOST=127.0.0.1`, and `ALLOW_TRADING=false` until explicitly ready. To expose externally, place behind HTTPS/WSS, authentication, network restrictions and rate limiting. Do not expose port 8000 publicly without those controls. The gateway exposes authenticated API endpoints; Swagger provides interactive API documentation. Historical data availability is limited by the broker and terminal history settings. Only one terminal session is managed per server process; do not use multiple uvicorn workers. This release is syntax-checked, not validated against a live broker.

## v3 additions

- `GET /api/ohlcv-from/{symbol}?timeframe=M5&start=2026-10-01T00:00:00Z&count=500` — date-based bars using MT5 `copy_rates_from`.
- `GET /api/account/summary` — condensed account balances and margin.
- `GET /api/history/summary?start=...&end=...` — aggregate deal profit, swap, fees and commission (includes all deal types; not a realized-trading-only P/L calculation).
- `GET /api/market/snapshot?symbols=XAUUSD,EURUSD` — consolidated quotes and spreads.
- API key is documented in Swagger using the `X-API-Key` security scheme.
- API refuses startup with the placeholder API key.
- WebSocket MT5 polling now runs in a worker thread rather than blocking the event loop.

### Static regression tests

```powershell
pip install -r tests/requirements.txt
python -m pytest -q tests
```

These tests check syntax and endpoint uniqueness. They do **not** validate broker order execution, symbol compatibility, real-time delivery or account permissions. Test with a demo account before live trading. The gateway has no web dashboard; `/docs` exposes the API. One terminal/account per server process. WebSocket authentication requires a client capable of setting the `X-API-Key` header; ordinary browser WebSocket JavaScript cannot set arbitrary headers. Use a secure proxy for browser streaming rather than embedding secrets in URLs.

## v4.0 — API-only gateway

The browser trading console has been removed. The gateway continues to expose authenticated account, market-data, history, and trading endpoints. `/` is not an application page; use `/docs` for API documentation and `/api/health` with an `X-API-Key` header to check connectivity.

Additional endpoints: `GET /api/trading/status`, `GET /api/positions/summary`, and `GET /api/market/watch?limit=30`.


## Automatic API key provisioning

On first startup, `main.py` calls `generate_api_key.provision()` before loading `.env`. If `API_KEY` is absent or still the example placeholder, a cryptographically random 256-bit key is generated and stored in `.env`. Existing non-placeholder keys remain unchanged across restarts. The key is never printed by the generator. Keep `.env` private.

```powershell
python generate_api_key.py            # create only when missing
python generate_api_key.py --rotate   # intentionally invalidate old clients
```

Restart the API after rotation and update the `X-API-Key` header in clients. To inspect your own key locally, open `.env` in a trusted editor. Never commit or share that file. For Windows service deployments, restrict NTFS access to the service account; POSIX chmod alone does not enforce Windows ACLs.

## Active MT5 terminal login (NeuralMT5-compatible)

Default `MT5_PATH=C:/Program Files/MetaTrader 5/terminal64.exe`. Open that terminal and log into your broker account first. The gateway calls `mt5.initialize(path=...)` without passing account credentials, then verifies `mt5.account_info()` has an active login. If no account is active, startup fails rather than selecting a different account. To use another terminal installation, override `MT5_PATH` in `.env`. The terminal must already be configured and authenticated. Switching the account in MT5 changes the active terminal account seen by the gateway; confirm `/api/account` before enabling trading.

## Demo server read-only smoke test

With your demo terminal logged in and the gateway running, execute:

```powershell
git pull origin main
python scripts/smoke_test_api.py --base-url https://autonomous.kasirdigital.web.id --symbol XAUUSD
```

The script reads `API_KEY` from the project's `.env` (or `MT5_API_KEY` from the environment), performs GET requests only, prints endpoint status codes, and exits nonzero if any check fails. It does not place orders or print secrets or account data. A failure can reflect network/proxy issues, missing broker symbols, account state, or API errors. Use a demo account for later order execution tests.

## MCP adapter (read-only, separate process)

The optional `mcp_server.py` provides MCP tools for health, terminal, account, symbol resolution, tick, spread, OHLCV, positions, pending orders, and deal history. It proxies the existing authenticated REST API and **does not expose trade execution tools**. No dashboard is added.

Run the REST gateway and MCP adapter in separate terminals:

```powershell
pip install -r requirements.txt
python run.py
# In another terminal, first configure MCP_BEARER_TOKEN in .env
python mcp_server.py
```

Set `MCP_BEARER_TOKEN` in your local `.env` to a **different** random token (at least 32 characters), e.g. generate one with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Never commit or paste it into GitHub. Defaults: `MCP_HOST=127.0.0.1`, `MCP_PORT=8001`, `MT5_API_BASE_URL=http://127.0.0.1:8000`. HTTP MCP endpoint is `/mcp` (or `/mcp/` depending on routing). Only expose it via an HTTPS reverse proxy with suitable authentication, access logging controls, and rate limiting. Do not publish port 8001 directly.

**ChatGPT connection limitation:** this adapter currently accepts a static Bearer token, **not OAuth**. ChatGPT custom remote MCP connections may require OAuth or a supported authentication flow; simply providing this URL does not guarantee ChatGPT can connect. Add an OAuth-capable proxy/authorization server before attempting such a connection. Verify support in your ChatGPT workspace. The adapter has not yet been tested against the user's running MT5 demo terminal.
