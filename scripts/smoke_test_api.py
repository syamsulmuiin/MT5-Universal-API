"""Read-only live smoke tests for the MT5 demo gateway.

Usage:
  python scripts/smoke_test_api.py --base-url https://api.kasirdigital.web.id
  python scripts/smoke_test_api.py --base-url http://127.0.0.1:8000 --symbol XAUUSD
"""
import argparse
import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


def read_key():
    key = os.getenv("MT5_API_KEY", "").strip()
    if key:
        return key
    env = Path(__file__).resolve().parents[1] / ".env"
    if env.is_file():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith("API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise RuntimeError("Set MT5_API_KEY or configure API_KEY in project .env")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--symbol", default="XAUUSD")
    parser.add_argument("--timeout", type=float, default=12)
    args = parser.parse_args()
    key = read_key()
    base = args.base_url.rstrip("/")
    symbol = quote(args.symbol, safe="")
    endpoints = [
        "/api/health",
        "/api/terminal",
        "/api/account",
        "/api/account/summary",
        "/api/trading/status",
        "/api/integration/capabilities",
        "/api/symbols/count",
        "/api/symbols/resolve?symbol=" + symbol,
        "/api/tick/" + symbol,
        "/api/spread/" + symbol,
        "/api/market-depth/" + symbol,
        "/api/ohlcv/" + symbol + "?timeframe=M5&count=5",
        "/api/positions",
        "/api/positions/summary",
        "/api/orders",
        "/api/market/watch?limit=5",
    ]
    results = []
    for path in endpoints:
        req = Request(base + path, headers={"X-API-Key": key, "Accept": "application/json"})
        try:
            with urlopen(req, timeout=args.timeout) as response:
                data = json.load(response)
                if path == "/api/integration/capabilities":
                    if not isinstance(data, dict) or data.get("remote_execution_protocol") != 1 or data.get("position_order_check") is not True or data.get("requested_price") is not True:
                        raise ValueError("Unsupported integration contract")
                summary = {"type": type(data).__name__}
                if isinstance(data, dict):
                    summary["fields"] = list(data)[:12]
                    if "available" in data:
                        summary["available"] = data["available"]
                        summary["reason"] = data.get("reason")
                if isinstance(data, list):
                    summary["count"] = len(data)
                results.append({"endpoint": path, "status": response.status, "ok": True, "summary": summary})
        except HTTPError as exc:
            results.append({"endpoint": path, "status": exc.code, "ok": False, "error": "HTTP error (response body hidden)"})
        except (URLError, TimeoutError, ValueError) as exc:
            results.append({"endpoint": path, "status": None, "ok": False, "error": type(exc).__name__})
    for item in results:
        status = "PASS" if item["ok"] else "FAIL"
        print(f"{status:4} {str(item['status']):>4} {item['endpoint']}")
        if item["ok"] and "available" in item["summary"]:
            print("     available=" + str(item["summary"]["available"]) + " reason=" + str(item["summary"].get("reason")))
        if not item["ok"]:
            print("     " + item.get("error", "Unknown error"))
    print(f"Passed: {sum(x['ok'] for x in results)}/{len(results)}")
    print("No trading requests were sent. No API key or account details were printed.")
    return 0 if all(x["ok"] for x in results) else 1


if __name__ == "__main__":
    sys.exit(main())

