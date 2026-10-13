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

Interactive schemas are available at `/docs`; the machine-readable specification is `/openapi.json`. There is no dashboard at `/`.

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

Capabilities describe the implemented protocol, not trading permission or readiness. `ALLOW_TRADING` continues to guard mutations. This is a default gateway endpoint available to every authenticated REST client, including trading bots, dashboards and external applications. It is not restricted to NeuralMT5. Clients can check the protocol before relying on its execution fields; NeuralMT5 is one such consumer. This response describes the remote execution contract, not the full endpoint inventory. Update and restart REST before verifying this endpoint; MCP remains read-only.

### Generic instruments

Send generic pairs such as `XAUUSD`. For six-letter pairs, populated broker `currency_base` and `currency_profit` fields must identify the requested pair. This supports broker prefixes and suffixes and distinguishes standard XAU/USD from a different 24/7 instrument. Broker names returned in responses are execution metadata; clients do not need to hard-code them.

Automatic candidates must be non-custom, permit new positions, and have finite positive bid/ask with ask >= bid. Quotes must be within `SYMBOL_TICK_MAX_AGE_SECONDS`; up to five seconds of broker clock lead is tolerated. A matching candidate may be selected in Market Watch to obtain its quote.

An eligible exact generic name has priority. An inactive exact name does not mask an eligible broker variant. A unique eligible pair is selected; no eligible pair or multiple equivalent active variants return HTTP 409. Exact non-pair names remain available for historical reads. Broker order checks and execution permissions still apply.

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

### Verified scope — 13 October 2026

| Check | Status |
| --- | --- |
| The 41 existing REST operations and missing-key rejection on each | Passed remotely; pair requests used generic inputs |
| All 21 advertised candle timeframes and historical tick/range access | Verified remotely |
| Ten MCP tools, protocol/list operations and Bearer authentication | Passed remotely with generic pair inputs |
| WebSocket snapshots, reconnect and authentication/input rejection | Passed remotely; unknown symbols closed 1008 and non-finite intervals were rejected |
| Market BUY/SELL, attached/modified SL/TP, close and deal reconciliation | Verified on demo |
| Buy/sell limit, stop and stop-limit creation, modification and cancellation | Verified on demo; orders cancelled before triggering |
| Margin/profit calculations and lot-size boundaries | Verified remotely |
| Order check with omitted SL/TP/filling | Verified remotely |
| Unsupported market depth response | Verified remotely |
| Current local tests | 40 checks passed, including the remote execution HTTP contract and existing regressions |
| Integration capabilities endpoint | Verified publicly after restart: HTTP 200, protocol 1 and both feature flags |
| Requested price and position-aware close precheck | Verified locally with an MT5 test double; broker execution of these new fields remains pending |
| Generic pair routing, history-date and WebSocket corrections | Verified after restart using generic XAUUSD; simulated clock-skew boundaries remain local tests |
| Public Swagger/Redoc pages | Automated access returned Cloudflare 403/1010; REST route results are unaffected |

The latest retest placed two minimum-lot demo market trades using generic EURUSD and created, modified and cancelled all six pending order types using generic XAUUSD. Independent readback confirmed no open positions or pending orders. Route coverage is distinct from testing every optional field or broker condition. The remote `ALLOW_TRADING=false` check remains deferred. Stop-triggered execution, partial close, expiry-triggered cancellation, restart with open trades, other brokers, native OAuth integration and long-duration operation were not tested.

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

## License

No license is declared in this repository.
