# Configuration and deployment

## Environment file

Copy `.env.example` to `.env` on the **Windows MT5 host**. Do not check `.env` into version control. The project loads the file located alongside `main.py`, `run.py`, and `mcp_server.py`.

| Setting | Used by | Meaning | Default |
| --- | --- | --- | --- |
| `MT5_PATH` | REST | Absolute Windows path to terminal64.exe | `C:/Program Files/MetaTrader 5/terminal64.exe` |
| `SYMBOL_TICK_MAX_AGE_SECONDS` | REST | Positive maximum quote age for generic symbol selection | `300` |
| `API_KEY` | REST and MCP proxy | REST `X-API-Key` credential | Auto-provisioned if absent/placeholder |
| `ALLOW_TRADING` | REST | Gate trade-changing REST endpoints | `false` |
| `HOST` | REST | Listener interface | `127.0.0.1` |
| `PORT` | REST | Listener port | `8000` |
| `MCP_BEARER_TOKEN` | MCP | Separate MCP `Authorization: Bearer` secret, at least 32 chars | Auto-generated if missing/placeholder |
| `MCP_HOST` | MCP | Listener interface | `127.0.0.1` |
| `MCP_PORT` | MCP | Listener port | `8001` |
| `MCP_ALLOWED_HOSTS` | MCP | Comma-separated accepted public/local Host headers | Local-only when empty |
| `MCP_ALLOWED_ORIGINS` | MCP | Comma-separated accepted browser origins (scheme + host) | Local-only when empty |
| `MT5_API_BASE_URL` | MCP | REST API base URL | `http://127.0.0.1:8000` |

Do **not** configure `MT5_LOGIN`, `MT5_PASSWORD`, or `MT5_SERVER`: the gateway attaches to the already authenticated terminal. Verify `/api/account` before enabling trading.

## REST API key

`python run.py` and `main.py` call the key provisioner. If the key is missing or equals `replace-with-long-random-secret`, the generator writes a new random key to `.env`. Existing custom keys are preserved. To rotate, run `python generate_api_key.py --rotate`, restart REST and MCP processes, and update REST clients.

An independent MCP token is generated automatically when missing or still a placeholder. Rotate only MCP with `python generate_api_key.py --rotate-mcp`.

For manual generation:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put the output in `MCP_BEARER_TOKEN` in your private `.env`. Do not reuse `API_KEY`.

## Start and validate

```powershell
python -m pip install -r requirements.txt
python run.py
# In another terminal:
python mcp_server.py
```

If MT5 startup fails, check `MT5_PATH`, whether the terminal is running and logged in, the MT5 Python package, and Windows permissions. If MCP fails at startup, check `MCP_BEARER_TOKEN` length and port availability.

Test read-only REST endpoints:

```powershell
python scripts/smoke_test_api.py --base-url http://127.0.0.1:8000 --symbol XAUUSD
```

The smoke test may report failures for endpoints unsupported by the current broker or incorrect route expectations. Review each HTTP status; do not treat a nonzero exit as proof that MT5 is disconnected.

## HTTPS reverse proxy

Bind internal services to loopback. Route public REST requests to `127.0.0.1:8000`. If exposing MCP, route `/mcp` to `127.0.0.1:8001` with an **OAuth-capable gateway if required by the client**. Ensure the proxy supports MCP streamable HTTP, request/response streaming, and correct forwarded host/scheme headers. Configure TLS, authentication, network restrictions, rate limiting, and safe logging. Never expose ports 8000/8001 directly to the Internet.

Current demo routing:

| Public hostname | Service URL |
| --- | --- |
| `api.kasirdigital.web.id` | `http://127.0.0.1:8000` |
| `mcp.kasirdigital.web.id` | `http://127.0.0.1:8001` |

For Cloudflare Tunnel, configure the public hostnames to these HTTP upstreams. Forward the full request path; do not restrict the REST hostname to the exact path `/api`. Enable WebSocket forwarding for `/ws/ticks`.

If Security Events confirm Browser Integrity Check is blocking the API client, use a custom Skip rule with only Browser Integrity Check selected. The REST expression is:

```text
(http.host eq "api.kasirdigital.web.id" and (starts_with(http.request.uri.path, "/api/") or http.request.uri.path eq "/openapi.json" or http.request.uri.path eq "/ws/ticks"))
```

For MCP, scope the exception to its hostname and exact `/mcp` path. API authentication stays required. Inspect the event's Ray ID before changing unrelated protections.

## Demo versus live

The project is currently intended for **demo testing**. `ALLOW_TRADING=false` should remain the default even on demo. Set it to `true` only for explicitly authorized execution tests, and restart the REST process. The MCP adapter deliberately does not expose execution tools. Confirm account and server on every test session before enabling trade-changing operations.

Public MCP domains must also be listed in `MCP_ALLOWED_HOSTS`; configure accepted browser origins with `MCP_ALLOWED_ORIGINS`. See [MCP hostname configuration](MCP.md#public-https-hostname-configuration). Restart MCP after `.env` changes.

## Updates and validation

Run `git pull --ff-only origin main` from a Git checkout, then restart the affected process. For ZIP installations, replace project files with the new release while preserving the private `.env`. Do not overwrite existing credentials with `.env.example`.

Environment values are loaded at process startup. Restart REST after changes to `API_KEY`, `ALLOW_TRADING`, `MT5_PATH`, `HOST` or `PORT`; restart MCP after changes to MCP settings. When rotating the REST key, restart both processes because MCP also uses it.

The template remains `ALLOW_TRADING=false`. The current authorized demo session uses `true` for execution tests; the disabled-mode test is deferred, not reported as passed. Refer to [README validation status](../README.md#validation) for completed and pending checks.


## Symbol selection and optional depth

Clients send generic pairs such as `XAUUSD`. Six-letter pairs are matched against `currency_base + currency_profit` when metadata is present; this excludes different instruments such as a USD/USD 24/7 variant. Matching pair metadata also supports broker prefixes and suffixes. An eligible exact generic name has priority, while an inactive exact name does not mask a matching active variant. Generic names filter out custom, disabled and close-only instruments, missing/invalid prices and stale ticks. Tick age is measured after reading each quote; a broker timestamp may lead the host clock by up to five seconds. Larger future timestamps are rejected. Exact names remain available for historical queries. Multiple equivalent active variants of the same pair still return 409; the gateway does not guess between them. A matching candidate may be selected in Market Watch to obtain its quote. Restart REST after changing `SYMBOL_TICK_MAX_AGE_SECONDS`; MCP inherits resolver behavior through REST.

Market depth is optional. A broker specification of `ticks_bookdepth=0` returns HTTP 200 with `available=false`, `reason=broker_depth_not_supported` and an empty `levels` list. Supported empty books report `book_empty`; actual subscription/read failures retain HTTP 502. No synthetic depth is created from bid/ask.

## Input boundaries

History order/deal ranges require timezone-aware timestamps with start strictly before end. WebSocket invalid authentication, empty symbol lists, non-finite/unparseable intervals and client symbol errors close with policy code 1008 (before accepting a connection, this may appear as HTTP 403). Actual upstream/server failures close with 1011. These changes require updating and restarting REST; MCP inherits history validation through REST.
