# Configuration and deployment

## Environment settings

Copy `.env.example` to `.env` on the Windows MT5 host. Existing installations should retain their private `.env`. REST and MCP load the project-local file at process startup.

| Variable | Purpose | Default |
| --- | --- | --- |
| `MT5_PATH` | Installed terminal executable | `C:/Program Files/MetaTrader 5/terminal64.exe` |
| `SYMBOL_TICK_MAX_AGE_SECONDS` | Positive maximum quote age for generic resolution | `300` |
| `API_KEY` | REST key, also used by MCP to call REST | Automatically provisioned |
| `ALLOW_TRADING` | Enable trade-changing REST operations | `false` |
| `HOST`, `PORT` | REST listener | `127.0.0.1`, `8000` |
| `MCP_BEARER_TOKEN` | Separate MCP client credential, minimum 32 characters | Automatically provisioned |
| `MCP_HOST`, `MCP_PORT` | MCP listener | `127.0.0.1`, `8001` |
| `MT5_API_BASE_URL` | REST base address used by MCP | `http://127.0.0.1:8000` |
| `MCP_ALLOWED_HOSTS` | Comma-separated accepted Host values | Local-only when empty |
| `MCP_ALLOWED_ORIGINS` | Comma-separated accepted browser origins | Local-only when empty |

The gateway attaches to the account already logged in to MT5. It does not read `MT5_LOGIN`, `MT5_PASSWORD` or `MT5_SERVER`. Verify `/api/account` before enabling execution. Use one REST worker per terminal.

Generic pairs remain client inputs; broker names are resolved internally. Request limits and market-depth responses are described in [REST usage](../README.md#rest-usage).

## Generic instrument resolution

Clients send generic pairs such as `XAUUSD`. For six-letter pairs, populated `currency_base` and `currency_profit` fields must identify the requested instrument. This supports broker prefixes and suffixes and separates different instrument variants with similar names.

Candidates must be non-custom, permit new positions and have finite positive bid/ask with ask >= bid. Quotes must be no older than `SYMBOL_TICK_MAX_AGE_SECONDS`; up to five seconds of broker clock lead is tolerated. The gateway may select a candidate in Market Watch to obtain its quote.

An eligible exact generic name has priority. An inactive exact name does not mask an eligible broker variant. One eligible instrument is selected; no eligible instrument or multiple equivalent active variants return HTTP 409. Exact non-pair names remain available for historical reads. Broker order checks and execution permissions still apply.

## Credentials

Startup replaces missing or placeholder credentials with generated secrets while preserving existing custom values. REST and MCP use different credentials. Provision or rotate them explicitly with:

```powershell
python generate_api_key.py
python generate_api_key.py --rotate
python generate_api_key.py --rotate-mcp
```

`--rotate` changes only the REST key; `--rotate-mcp` changes only the MCP token. Update affected clients after rotation. Restart REST and MCP after rotating REST credentials; restart MCP after rotating its token. Never commit `.env` or overwrite it with the template during an update.

## Start and update

Start each service in a separate activated Python environment:

```powershell
python run.py
```

```powershell
python mcp_server.py
```

Stop REST and MCP before replacing source files. Updating files while Python is running does not reload the process and can make traceback line text differ from the executed code.

For a Git installation:

```powershell
git switch main
git pull --ff-only origin main
```

For a ZIP installation, extract the current complete package into a clean project directory and copy only the private `.env` from the old installation. Do not overlay new Python files onto a running service.

Stop the old process before starting its replacement. Restart REST after gateway or REST environment changes; restart MCP after adapter or MCP environment changes. Resolver/history fixes are applied by restarting REST because MCP delegates those calls to it. ZIP installations should replace project files while retaining `.env`; remove obsolete files listed in the release instructions.

At startup, REST logs `Gateway source loaded` with the absolute `main.py` path and its SHA-256 captured when the module was loaded. Compare that path with the intended installation and the hash with:

```powershell
(Get-FileHash .\main.py -Algorithm SHA256).Hash.ToLower()
```

If the startup line is absent or the path/hash differs, check the old process and the installation directory. A restart of MCP alone does not reload REST code.

Use the read-only verification commands in [Validation](../README.md#validation). Local and public tests use the same generic pair inputs.

## HTTPS routing

Keep both listeners on loopback when the reverse proxy runs on the same host.

| Public hostname | Local upstream |
| --- | --- |
| `api.kasirdigital.web.id` | `http://127.0.0.1:8000` |
| `mcp.kasirdigital.web.id` | `http://127.0.0.1:8001` |

Forward full request paths and authentication headers. REST needs WebSocket forwarding for `/ws/ticks`; MCP needs streamable HTTP at the exact `/mcp` path. Configure TLS, access controls, rate limits and credential-safe logs. Do not expose the internal listener ports directly.

MCP Host/origin allowlists are documented in [MCP integration](MCP.md#host-and-origin-configuration). Native clients must support the adapter's static Bearer authentication; it does not provide OAuth.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| REST startup fails | Terminal path, active account, Windows permissions and Python/MT5 compatibility |
| Address already in use | Existing process on the configured port; stop it before restarting |
| Traceback line text does not match the operation | Source files were replaced while a process was still running; stop it, update, then start the intended installation |
| Integration capabilities HTTP 404 | Running REST source predates protocol 1; update the intended installation, stop the old REST process and restart it |
| REST HTTP 401 | API key and forwarding of `X-API-Key` |
| MCP HTTP 401 | MCP token and forwarding of `Authorization` |
| Generic resolver HTTP 409 | Current gateway version, pair metadata, trading mode, quote age and equivalent active candidates |
| MT5 HTTP 502 | Terminal connection and the specific broker operation |
| Depth `available=false` | Optional broker depth is unsupported or empty; inspect `reason` |
| Cloudflare error 1010 | Matching Security Event and Browser Integrity Check rule; API paths and documentation paths may have different exceptions |

If Cloudflare Security Events confirm Browser Integrity Check is blocking the client, scope an exception to the affected service paths. For REST:

```text
(http.host eq "api.kasirdigital.web.id" and (starts_with(http.request.uri.path, "/api/") or http.request.uri.path eq "/openapi.json" or http.request.uri.path eq "/ws/ticks"))
```

For MCP, scope it to the MCP hostname and exact `/mcp` path. Authentication remains required. Inspect the event's Ray ID before changing unrelated protections.

The API-path exception above does not include `/docs` or `/redoc`. In the successful generic API/MCP retest, these documentation pages returned Cloudflare 403/1010 to the automated client. This is an edge-access restriction, not evidence that REST routes failed. If programmatic documentation access is required, review matching Security Events and scope any additional exception to the intended documentation paths.

The generic integration capability contract is defined in [README](../README.md#integration-capabilities). It is enabled by default and available to every authenticated REST client; no application-specific mode is required. After updating REST, verify `/api/integration/capabilities` with the existing `X-API-Key`; it must return protocol 1 and both supported features. Preserve `.env` and existing data/logs. No new environment variables or credential rotation are required.
