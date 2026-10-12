# Configuration and deployment

## Environment file

Copy `.env.example` to `.env` on the **Windows MT5 host**. Do not check `.env` into version control. The project loads the file located alongside `main.py`, `run.py`, and `mcp_server.py`.

| Setting | Used by | Meaning | Default |
| --- | --- | --- | --- |
| `MT5_PATH` | REST | Absolute Windows path to terminal64.exe | `C:/Program Files/MetaTrader 5/terminal64.exe` |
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

Example external domain: `https://autonomous.kasirdigital.web.id`. This domain is a deployment target, not a guarantee that DNS, TLS, proxy routing, or the remote MCP integration is currently operational.

## Demo versus live

The project is currently intended for **demo testing**. `ALLOW_TRADING=false` should remain the default even on demo. Set it to `true` only for explicitly authorized execution tests, and restart the REST process. The MCP adapter deliberately does not expose execution tools. Confirm account and server on every test session before enabling trade-changing operations.

Public MCP domains must also be listed in `MCP_ALLOWED_HOSTS`; configure accepted browser origins with `MCP_ALLOWED_ORIGINS`. See [MCP hostname configuration](MCP.md#public-https-hostname-configuration). Restart MCP after `.env` changes.
