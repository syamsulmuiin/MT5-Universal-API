# MT5 Universal API — validation, 13 October 2026

## Outcome

The deployed gateway was tested across all **41 REST operations**, all **21 advertised timeframes**, all **10 MCP tools**, MCP protocol/list operations, and WebSocket streaming/reconnect/input handling. Coverage means each operation was exercised; it does not imply every possible broker state or optional parameter combination passed.

Trading tests were restricted to the verified Exness demo account. Two EURUSDm market trades used 0.01 lot each. Six XAUUSDm pending orders (buy/sell limit, stop and stop-limit) used 0.01 lot each and distant prices; all were modified and cancelled without filling.

The remote deployment already includes the unsupported-depth fix. Three issues were identified during this retest: strict tick-clock comparison, WebSocket client-symbol error classification and reversed history ranges. Source corrections and local behavioral tests are complete; remote verification of the corrections is pending update/restart on the Windows host.

## Results

| Area | Result |
| --- | --- |
| REST operation coverage | 41/41 exercised; authentication tested without a key on every operation |
| Missing or wrong REST key | HTTP 401 |
| Account/terminal/health/status | Connected demo account |
| Symbols, metadata, quotes, spread, market watch/snapshot | Successful with exact broker symbols |
| Candles | All 21 timeframes returned 3 bars with valid OHLC bounds and ordered timestamps |
| Candle/tick date ranges and limits | Data returned; oversized range rejected 413; count bounds rejected 422 |
| Historical orders/deals, per-ticket and per-position, summaries | Successful; current test deals reconciled |
| Margin/profit | 0.01 XAUUSDm margin approximately $2.09; +$1 price movement gives +$1 buy profit / -$1 sell profit |
| Order check | Buy/sell market, limit, stop and stop-limit valid |
| Invalid volume | Zero, below minimum, off-step and above maximum rejected 422 |
| Execution guards for invalid lot | Market and pending rejected 422 before sending |
| Market execution | BUY and SELL EURUSDm 0.01 entry, SL/TP update and close successful |
| Pending execution | All six buy/sell limit/stop/stop-limit create, modify and cancel successful |
| Market depth | HTTP 200, available=false, reason=broker_depth_not_supported; no fake depth |
| MCP | Initialize, initialized notification, tools/list, ping, resource/template/prompt lists successful |
| MCP tools | All ten exercised; exact symbol resolver successful; generic XAUUSD returns ambiguity tool error |
| MCP negative tests | Missing/wrong bearer token 401; invalid symbol/timeframe/count/missing argument/unknown tool reported as errors |
| WebSocket | Multiple frames, reconnect, wrong key/empty list/invalid interval rejection successful |
| Provisioning | Isolated generation, preservation and independent REST/MCP rotation successful; no deployed credentials changed |
| Local source validation | 18 behavioral cases, 6 contract checks and syntax checks passed |

## Symbol resolution

`XAUUSDreplay` is custom and is excluded from automatic prefix candidates. `XAUUSD247m` initially had no prices, but later obtained fresh prices after selection. Both XAUUSDm and XAUUSD247m were non-custom/full-mode and both buy/sell order checks returned valid=true. The earlier resolver therefore returned HTTP 409 with these two name-prefix candidates. This exposed a missing instrument-identity check: the standard instrument reports XAU/USD, whereas the 24/7 variant reports USD/USD. The subsequent correction matches base/profit currency metadata, so clients retain generic `XAUUSD` and the broker symbol is resolved internally. Exact-name resolution remains available for historical data and is not proof of execution permission by itself.

The preflight also observed a transient “No eligible” response. WebSocket measurements showed broker ticks leading the host clock by about 0.4 seconds. The resolver correction measures age after reading each quote and permits at most five seconds of future clock skew, while continuing to reject stale and far-future ticks. Commit 22ad462 contains this correction; deployment verification remains pending.

## Defects found and source corrections

| Defect observed remotely | Correction | Verification |
| --- | --- | --- |
| Small broker clock lead can exclude a fresh tick | Measure after tick read; tolerate <=5 seconds future skew | 11 resolver/depth behavioral cases passed; remote pending |
| Unknown WebSocket symbol closes 1011 | Client HTTP errors close 1008; upstream failures remain 1011 | Behavioral client/server boundary tests passed; remote pending |
| MCP deal history accepts reversed dates as successful | REST order/deal history rejects start >= end with 422 before MT5 | Date behavioral tests passed; remote pending |

Non-finite WebSocket intervals are now checked before clamping; NaN/infinity regression cases passed locally. This was found by inspecting the same input-validation path; it was not claimed as a remote test result.

## Trading reconciliation

| Test | Position ticket | Net P/L |
| --- | --- | --- |
| EURUSDm BUY 0.01 | 4866615900 | -$0.05 |
| EURUSDm SELL 0.01 | 4866618490 | -$0.06 |
| Total | | **-$0.11** |

Initial demo balance: **$48.01**. Final balance and equity: **$47.90**. Margin and floating profit: **$0.00**. Final independent readback confirmed **zero positions and zero pending orders**. Every pending order received successful cancellation; no open test exposure remains.

## Interpretation of evidence

The evidence file contains 218 initial/retest request records. Six initial WebSocket attempts failed because the test harness bypassed the network proxy; they are superseded by the successful proxied tests and are not service failures. Two generic-symbol failures are expected ambiguity. Two input-handling defects remained on the tested remote deployment and are fixed in source, awaiting redeployment. Preserve these distinctions when counting passes; do not report the deployment as entirely passing.

## Remaining host/broker scenarios

The ALLOW_TRADING=false remote test remains deferred as previously requested; the setting was not changed. SL/TP were attached and modified, but stop-triggered execution was not forced. Pending orders were cancelled before triggering. Partial close, expiry-triggered cancellation, controlled restart with open trades, market closure, multi-broker/account compatibility, native OAuth connector integration and long-duration soak testing were not performed. Broker market depth cannot be verified where it is unsupported. These are separate from full REST route coverage.

## Apply and recheck

```powershell
git switch main
git pull --ff-only origin main
# Stop and restart the REST process using your existing service arrangement.
# For a manually started service:
python run.py
```

Keep the existing private .env. MCP receives resolver/history behavior through REST; no credential rotation is required. Then run the read-only smoke scripts with the generic instrument:

```powershell
python scripts/smoke_test_api.py --base-url https://api.kasirdigital.web.id --symbol XAUUSD --timeout 25
python scripts/smoke_test_mcp.py --url https://mcp.kasirdigital.web.id/mcp --symbol XAUUSD --timeout 25
```

Retest small future tick timestamps, reversed/equal history dates, invalid WebSocket symbols and non-finite intervals after restart. Generic XAUUSD should resolve the eligible standard XAU/USD instrument and exclude the different 24/7 and custom replay instruments. Multiple equivalent active XAU/USD broker variants still remain ambiguous; an eligible exact generic name has priority.

## REST operation matrix

| Method | Route | Coverage |
| --- | --- | --- |
| DELETE | `/api/orders/{ticket}` | Tested |
| GET | `/api/account` | Tested |
| GET | `/api/account/summary` | Tested |
| GET | `/api/constants` | Tested |
| GET | `/api/health` | Tested |
| GET | `/api/history/deal/{ticket}` | Tested |
| GET | `/api/history/deals` | Tested |
| GET | `/api/history/deals-by-position/{position_id}` | Tested |
| GET | `/api/history/order/{ticket}` | Tested |
| GET | `/api/history/orders` | Tested |
| GET | `/api/history/orders-by-position/{position_id}` | Tested |
| GET | `/api/history/summary` | Tested |
| GET | `/api/market-depth/{symbol}` | Tested |
| GET | `/api/market/snapshot` | Tested |
| GET | `/api/market/watch` | Tested |
| GET | `/api/ohlcv-from/{symbol}` | Tested |
| GET | `/api/ohlcv-range/{symbol}` | Tested |
| GET | `/api/ohlcv/{symbol}` | Tested |
| GET | `/api/orders` | Tested |
| GET | `/api/positions` | Tested |
| GET | `/api/positions/summary` | Tested |
| GET | `/api/spread/{symbol}` | Tested |
| GET | `/api/symbols` | Tested |
| GET | `/api/symbols/count` | Tested |
| GET | `/api/symbols/resolve` | Tested |
| GET | `/api/symbols/selected` | Tested |
| GET | `/api/symbols/{symbol}` | Tested |
| GET | `/api/terminal` | Tested |
| GET | `/api/tick/{symbol}` | Tested |
| GET | `/api/ticks-range/{symbol}` | Tested |
| GET | `/api/ticks/{symbol}` | Tested |
| GET | `/api/trading/status` | Tested |
| POST | `/api/calculate/margin` | Tested |
| POST | `/api/calculate/profit` | Tested |
| POST | `/api/orders/check` | Tested |
| POST | `/api/orders/market` | Tested |
| POST | `/api/orders/modify` | Tested |
| POST | `/api/orders/pending` | Tested |
| POST | `/api/positions/close` | Tested |
| POST | `/api/positions/stops` | Tested |
| POST | `/api/symbols/select` | Tested |

## Subsequent generic-pair correction

At the user’s request, clients continue to use generic pair inputs. Six-letter pair requests filter populated broker currency metadata by base plus profit currency. This also supports broker prefixes. The 24/7 variant remains excluded even with fresh prices because its USD/USD identity differs from XAU/USD. Inactive exact generic symbols no longer mask an eligible suffix variant. The updated resolver was checked locally against current remote broker metadata/ticks and resolved XAUUSD to the standard broker instrument. This is local code with live input data, not proof of deployment. Sixteen resolver/depth tests plus seven input-boundary tests and six existing contract checks passed (29 checks). Remote generic API/MCP verification requires updating and restarting REST.
