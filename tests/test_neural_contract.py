"""Exercise the bundled REST gateway with an MT5 double, never a broker."""
import importlib.util
import sys
import types
from collections import namedtuple
from pathlib import Path
from datetime import datetime, timezone
import httpx
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def gateway(monkeypatch, tmp_path):
    fake = types.ModuleType('MetaTrader5')
    fake.__getattr__ = lambda name: 0
    for key, value in {'ORDER_TYPE_BUY':0, 'ORDER_TYPE_SELL':1, 'ORDER_FILLING_FOK':0,
                       'ORDER_FILLING_IOC':1, 'ORDER_FILLING_RETURN':2, 'SYMBOL_TRADE_EXECUTION_MARKET':2,
                       'SYMBOL_TRADE_EXECUTION_EXCHANGE':3, 'SYMBOL_TRADE_EXECUTION_REQUEST':0,
                       'SYMBOL_TRADE_EXECUTION_INSTANT':1, 'TRADE_ACTION_DEAL':1,
                       'TRADE_RETCODE_DONE':10009, 'TRADE_RETCODE_PLACED':10008,
                       'TRADE_RETCODE_DONE_PARTIAL':10010,
                       'SYMBOL_TRADE_MODE_LONGONLY':1, 'SYMBOL_TRADE_MODE_SHORTONLY':2,
                       'SYMBOL_TRADE_MODE_FULL':4}.items():
        setattr(fake, key, value)
    symbol = types.SimpleNamespace(name='EURUSDm',visible=True,volume_min=.01,volume_max=100.,volume_step=.01,
                                   trade_exemode=2,filling_mode=2,custom=False,trade_mode=4,
                                   currency_base='EUR',currency_profit='USD')
    fake.symbols_get = lambda **kwargs: [symbol]
    fake.symbol_info = lambda name: symbol
    Tick = namedtuple('Tick','ask bid time')
    fake.symbol_info_tick = lambda name: Tick(1.2,1.1,int(datetime.now(timezone.utc).timestamp()))
    fake.positions_get = lambda **kwargs: [types.SimpleNamespace(ticket=123,symbol='EURUSDm',type=0,volume=.01)]
    fake.last_error = lambda: (0,'ok')
    calls=[]
    Check=namedtuple('Check','retcode comment')
    Receipt=namedtuple('Receipt','retcode order deal volume price comment')
    fake.order_check = lambda req: (calls.append(('check',req.copy())) or Check(0,'ok'))
    fake.order_send = lambda req: (calls.append(('send',req.copy())) or Receipt(10009,10,11,req['volume'],req['price'],'ok'))
    monkeypatch.setitem(sys.modules,'MetaTrader5',fake)
    provision = types.ModuleType('generate_api_key')
    provision.provision = lambda: None
    provision.ENV_FILE = tmp_path/'.env'
    monkeypatch.setitem(sys.modules,'generate_api_key',provision)
    monkeypatch.setenv('API_KEY','test-key')
    monkeypatch.setenv('ALLOW_TRADING','true')
    path=Path(__file__).resolve().parents[1]/'main.py'
    spec=importlib.util.spec_from_file_location('test_gateway_module',path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, TestClient(module.app), calls


def test_close_precheck_and_original_price(gateway):
    _, client, calls = gateway
    headers={'X-API-Key':'test-key'}
    cap=client.get('/api/integration/capabilities',headers=headers)
    assert cap.json()=={'remote_execution_protocol':1,'position_order_check':True,'requested_price':True}
    request={'symbol':'EURUSD','side':'sell','volume':.01,'price':1.15,'position':123,'filling':'IOC'}
    assert client.post('/api/orders/check',headers=headers,json=request).json()['valid'] is True
    assert calls[0][0]=='check' and calls[0][1]['position']==123
    assert client.post('/api/positions/close',headers=headers,json={'ticket':123,'volume':.01,'price':1.15}).status_code==200
    assert calls[1][1]['position']==123 and calls[1][1]['price']==1.15


def test_close_check_wrong_side_cannot_send_order(gateway):
    _,client,calls=gateway
    r=client.post('/api/orders/check',headers={'X-API-Key':'test-key'},json={'symbol':'EURUSDm','side':'buy','volume':.01,'position':123})
    assert r.status_code==422 and not calls


def test_invalid_lot_is_rejected_before_mt5(gateway):
    _, client, calls=gateway
    r=client.post('/api/orders/check',headers={'X-API-Key':'test-key'},json={'symbol':'EURUSDm','side':'buy','volume':.001})
    assert r.status_code==422
    assert not calls


def test_constants_and_float_defaults(gateway):
    module, client, calls=gateway
    r=client.get('/api/constants',headers={'X-API-Key':'test-key'})
    assert r.status_code==200


def test_capabilities_are_authenticated_and_do_not_enable_trading(gateway, monkeypatch):
    _, client, calls = gateway
    monkeypatch.setenv('ALLOW_TRADING', 'false')
    assert client.get('/api/integration/capabilities').status_code == 401
    assert client.get('/api/integration/capabilities',headers={'X-API-Key':'wrong'}).status_code == 401
    response = client.get('/api/integration/capabilities',headers={'X-API-Key':'test-key'})
    assert response.status_code == 200 and response.json()['remote_execution_protocol'] == 1
    assert not calls
    response = client.post('/api/orders/market',headers={'X-API-Key':'test-key'},
                           json={'symbol':'EURUSD','side':'buy','volume':.01,'price':1.15})
    assert response.status_code == 403 and not calls


def test_requested_market_price_and_default_price(gateway):
    _, client, calls = gateway
    for price, expected in [(1.15,1.15),(None,1.2)]:
        body={'symbol':'EURUSD','side':'buy','volume':.01}
        if price is not None: body['price'] = price
        response = client.post('/api/orders/market',headers={'X-API-Key':'test-key'},json=body)
        assert response.status_code == 200
        assert calls[-1][1]['symbol'] == 'EURUSDm' and calls[-1][1]['price'] == expected


@pytest.mark.parametrize('position,volume,kind,status',[(999,.01,'market',404),(123,.02,'market',422),(123,.01,'limit',422)])
def test_invalid_close_precheck_never_reaches_broker(gateway,position,volume,kind,status):
    module, client, calls = gateway
    if position == 999: module.mt5.positions_get = lambda **kwargs: []
    body={'symbol':'EURUSD','side':'sell','volume':volume,'position':position,'kind':kind,'price':1.15}
    response=client.post('/api/orders/check',headers={'X-API-Key':'test-key'},json=body)
    assert response.status_code == status and not calls


def test_close_precheck_wrong_instrument_never_reaches_broker(gateway):
    module, client, calls = gateway
    module.mt5.positions_get=lambda **kwargs:[types.SimpleNamespace(ticket=123,symbol='GBPUSDm',type=0,volume=.01)]
    response=client.post('/api/orders/check',headers={'X-API-Key':'test-key'},
                         json={'symbol':'EURUSD','side':'sell','volume':.01,'position':123})
    assert response.status_code == 422 and not calls
    body=module.CheckOrder(symbol='EURUSDm',side='buy',volume=.01)
    assert isinstance(body.sl,float) and isinstance(body.tp,float)
    r=client.post('/api/orders/check',headers={'X-API-Key':'test-key'},json={'symbol':'EURUSDm','side':'buy','volume':.01})
    assert r.status_code==200
