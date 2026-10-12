"""Static regression checks; no MT5 installation or broker connection required."""
import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / 'main.py'
TREE = ast.parse(SOURCE.read_text(encoding='utf-8'))

def test_unique_paths():
    paths=[]
    for node in ast.walk(TREE):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                if isinstance(decorator,ast.Call) and isinstance(decorator.func,ast.Attribute) and decorator.args:
                    if decorator.func.attr in {'get','post','delete','put','patch','websocket'} and isinstance(decorator.args[0],ast.Constant):
                        paths.append((decorator.func.attr,decorator.args[0].value))
    assert len(paths)==len(set(paths))
    for endpoint in ['/api/ohlcv/{symbol}','/api/ohlcv-from/{symbol}','/api/history/summary','/api/market/snapshot','/api/orders/check']:
        assert any(path==endpoint for _,path in paths)

def test_syntax():
    compile(SOURCE.read_text(encoding='utf-8'),str(SOURCE),'exec')

def test_dashboard_exists():
    html=SOURCE.with_name('dashboard.html').read_text(encoding='utf-8')
    for name in ('/api/account/summary','/api/market/watch','/api/orders/check','/api/orders/market','/api/history/deals'):
        assert name in html

def test_trading_routes_guarded():
    funcs={n.name:n for n in TREE.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
    for name in ('market','pending'):
        assert 'trading_enabled()' in ast.unparse(funcs[name])
    assert 'trading_enabled()' in ast.unparse(funcs['execute'])
