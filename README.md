# MT5 Universal API Gateway

REST API and an optional read-only MCP service for a Windows MetaTrader 5 terminal. Clients can run on any platform and use generic instruments such as `XAUUSD` and `EURUSD`; the gateway resolves broker symbols internally.

The gateway provides **42 REST operations**, a tick WebSocket and **10 MCP tools**. It uses the account already logged in to the terminal. REST execution is controlled by `ALLOW_TRADING`; MCP exposes data access only.

## Architecture

| Service | Local address | Demo public address | Authentication |
| --- | --- | --- | --- |
| REST | `http://127.0.0.1:8000` | `https://api.kasirdigital.web.id` | `X-API-Key` |
| WebSocket | `/ws/ticks` on REST | `wss://api.kasirdigital.web.id/ws/ticks` | `X-API-Key` handshake header |
| MCP | `http://127.0.0.1:8001/mcp` | `https://mcp.kasirdigital.web.id/mcp` | Separate Bearer token |

REST owns the MT5 connection. MCP runs separately and calls REST using the local API key. Public addresses describe the demo deployment; configure DNS and an HTTPS reverse proxy for your environment.

## Installation

Requirements: Windows, a Python version supported by the installed MetaTrader5 package, and an installed MT5 terminal logged in to the intended account. Run one REST process with one Uvicorn worker per terminal.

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

Start MCP in a second terminal when needed:

```powershell
.\.venv\Scripts\Activate.ps1
python mcp_server.py
```

Missing or placeholder credentials are generated automatically in `.env`. Existing custom credentials are preserved. Keep `.env` private. Configuration and update procedures are documented in [Configuration and deployment](docs/CONFIGURATION.md); MCP client setup is documented in [MCP integration](docs/MCP.md).

## REST usage

Interactive schemas are available at `/docs`; the machine-readable specification is `/openapi.json`.

```powershell
$key = ((Get-Content .env | Where-Object { $_ -match '^API_KEY=' }) -replace '^API_KEY=', '').Trim()
$headers = @{ 'X-API-Key' = $key }
Invoke-RestMethod 'http://127.0.0.1:8000/api/health' -Headers $headers
Invoke-RestMethod 'http://127.0.0.1:8000/api/symbols/resolve?symbol=XAUUSD' -Headers $headers
Invoke-RestMethod 'http://127.0.0.1:8000/api/ohlcv/XAUUSD?timeframe=M5&count=100' -Headers $headers
```

### Endpoint inventory

Paths below use the `/api` prefix. Refer to `/docs` for request fields, limits and response schemas.

| Area | Operations |
| --- | --- |
| Integration | GET `/integration/capabilities` |
| Status and account | GET `/health`, `/terminal`, `/account`, `/account/summary`, `/trading/status`, `/constants` |
| Symbols | GET `/symbols`, `/symbols/count`, `/symbols/selected`, `/symbols/resolve`, `/symbols/{symbol}`; POST `/symbols/select` |
| Quotes | GET `/tick/{symbol}`, `/spread/{symbol}`, `/market/snapshot`, `/market/watch` |
| Candles, ticks and depth | GET `/ohlcv/{symbol}`, `/ohlcv-from/{symbol}`, `/ohlcv-range/{symbol}`, `/ticks/{symbol}`, `/ticks-range/{symbol}`, `/market-depth/{symbol}` |
| Positions and orders | GET `/positions`, `/positions/summary`, `/orders`; POST `/orders/check`, `/orders/market`, `/orders/pending`, `/orders/modify`, `/positions/stops`, `/positions/close`; DELETE `/orders/{ticket}` |
| History | GET `/history/orders`, `/history/deals`, `/history/orders-by-position/{position_id}`, `/history/deals-by-position/{position_id}`, `/history/order/{ticket}`, `/history/deal/{ticket}`, `/history/summary` |
| Calculations | POST `/calculate/margin`, `/calculate/profit` |

### Integration capabilities

Authenticated `GET /api/integration/capabilities` returns:

```json
{"remote_execution_protocol": 1, "position_order_check": true, "requested_price": true}
```

Protocol 1 supports optional `price` on market entry and position close. An omitted price retains the current-tick behavior. `POST /api/orders/check` accepts an optional `position` ticket for a close precheck: the gateway verifies that the position exists, matches the resolved instrument, uses the opposite side and has sufficient volume. This precheck never places an order.

Capabilities describe protocol support. Trading permission remains controlled by `ALLOW_TRADING`; clients can read the endpoint without enabling execution.

### Generic instruments

Use generic pairs such as `XAUUSD`. The gateway identifies the instrument from broker metadata and resolves an eligible broker prefix/suffix internally. Custom, non-tradable and invalid-quote candidates are excluded. HTTP 409 indicates that no eligible instrument or multiple equivalent active variants were found.

Detailed selection and quote-age rules are documented in [Configuration and deployment](docs/CONFIGURATION.md#generic-instrument-resolution).

### Request boundaries

- All `/api/*` operations require the API key, including calculations and order checks.
- `POST /orders/check` validates a request without placing a trade.
- Execution validates lot sizes against broker minimum, maximum and step values; invalid sizes return HTTP 422.
- History and range timestamps require timezone information. Ranges require `start < end`.
- Unsupported market depth returns HTTP 200 with `available=false`, `reason=broker_depth_not_supported` and `levels=[]`. Supported empty books report `book_empty`; actual subscription/read failures remain HTTP 502.

### WebSocket

Connect to `/ws/ticks?symbols=XAUUSD,EURUSD&interval=1` with an `X-API-Key` handshake header. Streaming polls MT5 and sends periodic snapshots; it is not broker push streaming. Browser JavaScript cannot set arbitrary WebSocket headers.

Invalid authentication, symbols or interval inputs use policy-close code 1008; rejection before connection acceptance can appear as HTTP 403. Upstream/server failures use 1011. Finite intervals are clamped to 0.2–60 seconds.

## Validation

```powershell
python -m pip install -r tests/requirements.txt
python -m pytest -q tests
python scripts/smoke_test_api.py --base-url http://127.0.0.1:8000 --symbol XAUUSD --timeout 25
python scripts/smoke_test_mcp.py --url http://127.0.0.1:8001/mcp --symbol XAUUSD --timeout 25
```

Use the public HTTPS addresses for deployment checks. Both smoke scripts perform read-only operations and do not print credentials. Local tests use source inspection or a fake MT5 boundary; they do not establish broker execution compatibility.

Demo validation covered the existing REST operations, MCP tools, WebSocket streaming and order entry, modification, closing and cancellation. The integration capability endpoint and position-aware precheck were also checked. Broker execution with explicit entry/close prices, automatic SL/TP triggering, partial closes and restart recovery still require validation.

## Operating boundaries

Keep listeners on loopback behind authenticated HTTPS access. Use different REST and MCP secrets, and never include them in URLs or version control. Keep `ALLOW_TRADING=false` unless execution is deliberately enabled for the intended account. Verify account and broker before trade-changing tests.

The official MT5 Python package requires a running Windows terminal; this gateway is not a direct broker connection. Market availability, filling policies, stop constraints, history and depth depend on the broker. MCP uses static Bearer authentication and does not implement OAuth; native connector compatibility must be verified separately.

## Repository layout

| Path | Purpose |
| --- | --- |
| `main.py`, `run.py` | REST gateway, MT5 lifecycle and entrypoint |
| `mcp_server.py` | Optional read-only MCP service |
| `generate_api_key.py` | Credential provisioning and independent rotation |
| `.env.example` | Configuration template |
| `scripts/` | Read-only API and MCP smoke tests |
| `tests/` | Contract and behavioral regression tests |
| `docs/CONFIGURATION.md` | Environment, deployment and updates |
| `docs/MCP.md` | MCP tools, client setup and troubleshooting |
