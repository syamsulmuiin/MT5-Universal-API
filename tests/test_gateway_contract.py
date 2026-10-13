"""Regression checks that do not require a Windows MT5 terminal."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "main.py").read_text(encoding="utf-8")


def test_python_source_parses():
    ast.parse(SOURCE)


def test_no_duplicate_api_routes():
    tree = ast.parse(SOURCE)
    routes = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                if dec.func.attr in {"get", "post", "put", "patch", "delete", "websocket"} and dec.args and isinstance(dec.args[0], ast.Constant):
                    routes.append((dec.func.attr, ('/api' if isinstance(dec.func.value, ast.Name) and dec.func.value.id == 'api_router' else '') + dec.args[0].value))
    assert len(routes) == len(set(routes)), "Duplicate method/path API routes"


def test_critical_endpoints_present():
    expected = ["/api/ohlcv/{symbol}", "/api/orders/market", "/api/orders/pending",
                "/api/orders/check", "/api/positions/close", "/api/market-depth/{symbol}",
                "/ws/ticks", "/api/integration/capabilities", "/api/trading/status", "/api/ohlcv-from/{symbol}",
                "/api/history/summary", "/api/market/snapshot"]
    tree = ast.parse(SOURCE)
    routes = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.args and isinstance(dec.args[0], ast.Constant):
                prefix = '/api' if isinstance(dec.func.value, ast.Name) and dec.func.value.id == 'api_router' else ''
                routes.add(prefix + str(dec.args[0].value))
    for route in expected:
        assert route in routes, f"Missing route: {route}"


def test_secret_file_ignored():
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in ignore
    assert "!.env.example" in ignore


def test_trade_disabled_by_default():
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "ALLOW_TRADING=false" in example


def test_trading_routes_guarded():
    tree = ast.parse(SOURCE)
    funcs = {node.name: node for node in tree.body
             if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for name in ("market", "pending", "execute"):
        assert "trading_enabled()" in ast.unparse(funcs[name])

