import os, threading, asyncio, secrets, math, logging, hashlib
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal
from dotenv import load_dotenv
from generate_api_key import provision, ENV_FILE
from fastapi import FastAPI, APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from fastapi.security import APIKeyHeader
import MetaTrader5 as mt5

provision()
load_dotenv(dotenv_path=ENV_FILE, override=True)
LOCK = threading.RLock()
SOURCE_PATH = Path(__file__).resolve()
SOURCE_SHA256 = hashlib.sha256(SOURCE_PATH.read_bytes()).hexdigest()
SYMBOL_TICK_MAX_AGE_SECONDS = int(os.getenv('SYMBOL_TICK_MAX_AGE_SECONDS', '300'))
if SYMBOL_TICK_MAX_AGE_SECONDS <= 0:
    raise ValueError('SYMBOL_TICK_MAX_AGE_SECONDS must be positive')
logger = logging.getLogger("mt5_gateway")
API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)
TIMEFRAMES = {name: getattr(mt5, 'TIMEFRAME_'+name) for name in ('M1','M2','M3','M4','M5','M6','M10','M12','M15','M20','M30','H1','H2','H3','H4','H6','H8','H12','D1','W1','MN1') if hasattr(mt5,'TIMEFRAME_'+name)}

def fail(message, status=400):
    raise HTTPException(status, message)

def auth(x_api_key: str | None = Depends(API_KEY_HEADER)):
    secret = os.getenv('API_KEY')
    if not secret or not secrets.compare_digest(x_api_key or '', secret):
        fail('Invalid API key', 401)

def convert(value):
    if value is None: return None
    if hasattr(value, '_asdict'): return {k:convert(v) for k,v in value._asdict().items()}
    if isinstance(value, (list,tuple)): return [convert(x) for x in value]
    if isinstance(value, dict): return {k:convert(v) for k,v in value.items()}
    if hasattr(value, 'item'): return value.item()
    if isinstance(value, float) and not math.isfinite(value): return None
    return value

def checked(value):
    if value is None: fail(f'MT5 error: {mt5.last_error()}', 502)
    return convert(value)

def resolve(symbol: str):
    names = mt5.symbols_get()
    if names is None: fail(f'MT5 symbols error: {mt5.last_error()}', 502)
    requested = symbol.strip().upper()
    pair_request = len(requested) == 6 and requested.isalpha()
    exact = next((x.name for x in names if x.name.upper()==requested), None)
    if exact and not pair_request: return exact
    def pair_identity(info):
        base = getattr(info, 'currency_base', '').upper()
        quote = getattr(info, 'currency_profit', '').upper()
        return base + quote if base and quote else None
    candidates = [x for x in names if x.name.upper().startswith(requested)
                  or (pair_request and pair_identity(x) == requested)]
    if not candidates: fail(f'Symbol {symbol} not found',404)
    matches = []
    for info in candidates:
        # Matching the name prefix alone can confuse a different instrument
        # (e.g. XAUUSD247m, with USD/USD metadata) with standard XAU/USD.
        identity = pair_identity(info)
        if pair_request and identity is not None and identity != requested:
            continue
        # Exact names remain available for historical/read-only queries.
        # Automatic generic selection must not choose custom/replay symbols,
        # disabled/close-only instruments, or absent/stale quotes.
        if info.custom or info.trade_mode not in (
            mt5.SYMBOL_TRADE_MODE_LONGONLY, mt5.SYMBOL_TRADE_MODE_SHORTONLY,
            mt5.SYMBOL_TRADE_MODE_FULL,
        ):
            continue
        if not info.visible and not mt5.symbol_select(info.name, True):
            continue
        tick = mt5.symbol_info_tick(info.name)
        if tick is None:
            continue
        if not all(math.isfinite(v) and v > 0 for v in (tick.bid, tick.ask, tick.time)):
            continue
        # Compare after reading the tick. Broker tick timestamps can also lead
        # the host clock slightly; tolerate at most five seconds of skew.
        age = datetime.now(timezone.utc).timestamp() - tick.time
        if tick.ask < tick.bid or not -5 <= age <= SYMBOL_TICK_MAX_AGE_SECONDS:
            continue
        matches.append(info.name)
    if exact in matches: return exact
    if len(matches)==1: return matches[0]
    if not matches:
        fail({'message':'No eligible active broker instrument for generic symbol; check terminal connection, market session and quote freshness',
              'matches':[x.name for x in candidates][:30]},409)
    fail({'message':'Ambiguous symbol; supply exact broker symbol','matches':matches[:30]},409)

def ensure_symbol(symbol):
    name = resolve(symbol)
    info = mt5.symbol_info(name)
    if info is None: fail('Symbol info unavailable',502)
    if not info.visible and not mt5.symbol_select(name, True): fail('Cannot select symbol',502)
    return name


def validate_volume(symbol, volume):
    """Reject invalid lot sizes using the current broker symbol specification."""
    info = mt5.symbol_info(symbol)
    if info is None:
        fail('Symbol info unavailable', 502)
    minimum, maximum, step = info.volume_min, info.volume_max, info.volume_step
    if not all(math.isfinite(v) and v > 0 for v in (minimum, maximum, step)) or maximum < minimum:
        fail('Broker volume specification unavailable', 502)
    tolerance = step * 1e-8
    in_range = (
        volume >= minimum or math.isclose(volume, minimum, rel_tol=0, abs_tol=tolerance)
    ) and (
        volume <= maximum or math.isclose(volume, maximum, rel_tol=0, abs_tol=tolerance)
    )
    units = volume / step if math.isfinite(volume) else float('nan')
    on_step = math.isfinite(units) and math.isclose(units, round(units), rel_tol=0, abs_tol=1e-8)
    if not math.isfinite(volume) or volume <= 0 or not in_range or not on_step:
        fail({
            'message': 'Invalid volume for broker symbol',
            'symbol': symbol,
            'volume': volume if math.isfinite(volume) else str(volume),
            'volume_min': minimum,
            'volume_max': maximum,
            'volume_step': step,
        }, 422)

def trading_enabled():
    if os.getenv('ALLOW_TRADING','false').lower()!='true': fail('Trading disabled by ALLOW_TRADING',403)

def execute(request):
    trading_enabled()
    result=mt5.order_send(request)
    data=checked(result)
    if result.retcode not in (mt5.TRADE_RETCODE_DONE, mt5.TRADE_RETCODE_PLACED, mt5.TRADE_RETCODE_DONE_PARTIAL):
        fail({'message':'Broker rejected request','result':data},409)
    return data

@asynccontextmanager
async def lifespan(app):
    logging.getLogger('uvicorn.error').info(
        'Gateway source loaded: path=%s sha256=%s', SOURCE_PATH, SOURCE_SHA256)
    terminal_path = os.getenv('MT5_PATH', '').strip() or 'C:/Program Files/MetaTrader 5/terminal64.exe'
    if not os.getenv('API_KEY') or os.getenv('API_KEY')=='replace-with-long-random-secret':
        raise RuntimeError('Set a unique strong API_KEY in .env before starting')
    if not mt5.initialize(path=terminal_path):
        raise RuntimeError(f'MT5 initialization failed for {terminal_path}: {mt5.last_error()}')
    account = mt5.account_info()
    if account is None or not getattr(account, 'login', None):
        error = mt5.last_error()
        mt5.shutdown()
        raise RuntimeError(f'No active logged-in MT5 account in terminal {terminal_path}: {error}')
    logger.info('Connected to active MT5 account %s on %s', account.login, account.server)
    yield
    mt5.shutdown()

app=FastAPI(title='MT5 Universal API',version='4.0.0',lifespan=lifespan)
api_router=APIRouter(prefix='/api', dependencies=[Depends(auth)])

@api_router.get('/health')
def health():
    with LOCK: return {'connected':bool(mt5.terminal_info()),'last_error':mt5.last_error()}

@api_router.get('/terminal')
def terminal():
    with LOCK: return {'terminal':checked(mt5.terminal_info()),'version':mt5.version()}

@api_router.get('/account')
def account():
    with LOCK: return checked(mt5.account_info())

@api_router.get('/symbols')
def symbols(group: str | None=None):
    with LOCK: return checked(mt5.symbols_get(group=group) if group else mt5.symbols_get())

@api_router.get('/symbols/resolve')
def symbol_resolve(symbol: str):
    with LOCK: return {'requested':symbol,'resolved':resolve(symbol)}

@api_router.get('/symbols/selected')
def selected_symbols():
    with LOCK:
        all_symbols=checked(mt5.symbols_get())
        return [convert(s) for s in all_symbols if s['visible']]

@api_router.get('/symbols/count')
def symbols_count():
    with LOCK: return {'total':checked(mt5.symbols_total())}

@api_router.get('/symbols/{symbol}')
def symbol_info(symbol: str):
    with LOCK: return checked(mt5.symbol_info(ensure_symbol(symbol)))

@api_router.get('/tick/{symbol}')
def tick(symbol: str):
    with LOCK: return checked(mt5.symbol_info_tick(ensure_symbol(symbol)))

@api_router.get('/spread/{symbol}')
def spread(symbol: str):
    with LOCK:
        name=ensure_symbol(symbol)
        info=mt5.symbol_info(name); tick=checked(mt5.symbol_info_tick(name))
        points=(tick['ask']-tick['bid'])/info.point if info.point else None
        return {'symbol':name,'bid':tick['bid'],'ask':tick['ask'],'spread_price':tick['ask']-tick['bid'],'spread_points':points,'point':info.point,'time_utc':datetime.fromtimestamp(tick['time'],timezone.utc).isoformat()}

@api_router.get('/ohlcv/{symbol}')
def ohlcv(symbol: str, timeframe: str='M1', count: int=Query(100,ge=1,le=10000), start_pos: int=Query(0,ge=0)):
    with LOCK:
        tf=TIMEFRAMES.get(timeframe.upper())
        if tf is None: fail({'valid_timeframes':list(TIMEFRAMES)},422)
        name=ensure_symbol(symbol)
        rates=mt5.copy_rates_from_pos(name,tf,start_pos,count)
        if rates is None: fail(f'MT5 error: {mt5.last_error()}',502)
        return {'symbol':name,'timeframe':timeframe.upper(),'bars':[{'time':datetime.fromtimestamp(int(r['time']),timezone.utc).isoformat(),'open':float(r['open']),'high':float(r['high']),'low':float(r['low']),'close':float(r['close']),'tick_volume':int(r['tick_volume']),'spread':int(r['spread']),'real_volume':int(r['real_volume'])} for r in rates]}

@api_router.get('/positions')
def positions(symbol: str | None=None, ticket: int | None=None):
    with LOCK:
        if ticket is not None: return checked(mt5.positions_get(ticket=ticket))
        return checked(mt5.positions_get(symbol=resolve(symbol)) if symbol else mt5.positions_get())

@api_router.get('/orders')
def orders(symbol: str | None=None, ticket: int | None=None):
    with LOCK:
        if ticket is not None: return checked(mt5.orders_get(ticket=ticket))
        return checked(mt5.orders_get(symbol=resolve(symbol)) if symbol else mt5.orders_get())

def utc_date(d: datetime):
    if d.tzinfo is None: fail('Timestamp must include timezone, e.g. +00:00',422)
    return d.astimezone(timezone.utc)

def utc_range(start: datetime, end: datetime):
    a, b = utc_date(start), utc_date(end)
    if a >= b: fail('start must be before end',422)
    return a, b

@api_router.get('/history/orders')
def history_orders(start: datetime, end: datetime):
    with LOCK: return checked(mt5.history_orders_get(*utc_range(start,end)))

@api_router.get('/history/deals')
def history_deals(start: datetime, end: datetime):
    with LOCK: return checked(mt5.history_deals_get(*utc_range(start,end)))

class Trade(BaseModel):
    price: float | None = Field(default=None,gt=0)
    symbol: str
    side: Literal['buy','sell']
    volume: float=Field(gt=0)
    sl: float=Field(default=0.0,ge=0)
    tp: float=Field(default=0.0,ge=0)
    deviation: int=Field(default=20,ge=0)
    magic: int=0
    comment: str='MT5 API'
    filling: Literal['FOK','IOC','RETURN'] | None=None

class Pending(Trade):
    kind: Literal['limit','stop','stop_limit']
    price: float=Field(gt=0)
    stoplimit: float | None=None
    expiration: int | None=None

class ModifyStops(BaseModel):
    ticket: int
    sl: float=Field(ge=0)
    tp: float=Field(ge=0)

class ModifyPending(BaseModel):
    ticket: int
    price: float=Field(gt=0)
    sl: float=Field(default=0.0,ge=0)
    tp: float=Field(default=0.0,ge=0)
    stoplimit: float=Field(default=0.0,ge=0)

class Close(BaseModel):
    price: float | None = Field(default=None,gt=0)
    ticket: int
    volume: float | None=Field(default=None,gt=0)
    deviation: int=Field(default=20,ge=0)

FILLINGS={'FOK':mt5.ORDER_FILLING_FOK,'IOC':mt5.ORDER_FILLING_IOC,'RETURN':mt5.ORDER_FILLING_RETURN}

def filling_for(symbol, requested):
    if requested: return FILLINGS[requested]
    info=mt5.symbol_info(symbol)
    # Prefer supported filling flags; broker may still reject, response is surfaced.
    if info.trade_exemode in (mt5.SYMBOL_TRADE_EXECUTION_EXCHANGE, mt5.SYMBOL_TRADE_EXECUTION_REQUEST, mt5.SYMBOL_TRADE_EXECUTION_INSTANT): return mt5.ORDER_FILLING_RETURN
    if info.filling_mode & 2: return mt5.ORDER_FILLING_IOC
    if info.filling_mode & 1: return mt5.ORDER_FILLING_FOK
    return mt5.ORDER_FILLING_RETURN

@api_router.post('/orders/market')
def market(body: Trade):
    with LOCK:
        trading_enabled()
        name=ensure_symbol(body.symbol)
        validate_volume(name, body.volume)
        tick=checked(mt5.symbol_info_tick(name))
        side=mt5.ORDER_TYPE_BUY if body.side=='buy' else mt5.ORDER_TYPE_SELL
        price=body.price if body.price is not None else (tick['ask'] if body.side=='buy' else tick['bid'])
        req={'action':mt5.TRADE_ACTION_DEAL,'symbol':name,'volume':body.volume,'type':side,'price':price,'sl':body.sl,'tp':body.tp,'deviation':body.deviation,'magic':body.magic,'comment':body.comment,'type_filling':filling_for(name,body.filling)}
        return execute(req)

@api_router.post('/orders/pending')
def pending(body: Pending):
    with LOCK:
        trading_enabled()
        name=ensure_symbol(body.symbol)
        validate_volume(name, body.volume)
        types={('buy','limit'):mt5.ORDER_TYPE_BUY_LIMIT,('sell','limit'):mt5.ORDER_TYPE_SELL_LIMIT,('buy','stop'):mt5.ORDER_TYPE_BUY_STOP,('sell','stop'):mt5.ORDER_TYPE_SELL_STOP,('buy','stop_limit'):mt5.ORDER_TYPE_BUY_STOP_LIMIT,('sell','stop_limit'):mt5.ORDER_TYPE_SELL_STOP_LIMIT}
        req={'action':mt5.TRADE_ACTION_PENDING,'symbol':name,'volume':body.volume,'type':types[(body.side,body.kind)],'price':body.price,'sl':body.sl,'tp':body.tp,'magic':body.magic,'comment':body.comment,'type_time':mt5.ORDER_TIME_SPECIFIED if body.expiration else mt5.ORDER_TIME_GTC,'type_filling':mt5.ORDER_FILLING_RETURN}
        if body.kind=='stop_limit':
            if body.stoplimit is None or body.stoplimit<=0: fail('stoplimit required',422)
            req['stoplimit']=body.stoplimit
        if body.expiration: req['expiration']=body.expiration
        return execute(req)

@api_router.post('/positions/stops')
def stops(body: ModifyStops):
    with LOCK: return execute({'action':mt5.TRADE_ACTION_SLTP,'position':body.ticket,'sl':body.sl,'tp':body.tp})

@api_router.post('/positions/close')
def close(body: Close):
    with LOCK:
        found=mt5.positions_get(ticket=body.ticket)
        if found is None: fail(f'MT5 error: {mt5.last_error()}',502)
        if not found: fail('Position not found',404)
        p=found[0]; volume=body.volume or p.volume
        if volume>p.volume: fail('Close volume exceeds position volume',422)
        validate_volume(p.symbol, volume)
        side=mt5.ORDER_TYPE_SELL if p.type==mt5.POSITION_TYPE_BUY else mt5.ORDER_TYPE_BUY
        tick=checked(mt5.symbol_info_tick(p.symbol))
        req={'action':mt5.TRADE_ACTION_DEAL,'symbol':p.symbol,'position':p.ticket,'volume':volume,'type':side,'price':body.price if body.price is not None else (tick['bid'] if side==mt5.ORDER_TYPE_SELL else tick['ask']),'deviation':body.deviation,'type_filling':filling_for(p.symbol,None)}
        return execute(req)

@api_router.post('/orders/modify')
def modify_pending(body: ModifyPending):
    with LOCK: return execute({'action':mt5.TRADE_ACTION_MODIFY,'order':body.ticket,'price':body.price,'sl':body.sl,'tp':body.tp,'stoplimit':body.stoplimit})

@api_router.delete('/orders/{ticket}')
def cancel(ticket: int):
    with LOCK: return execute({'action':mt5.TRADE_ACTION_REMOVE,'order':ticket})

class Calc(BaseModel):
    symbol: str
    side: Literal['buy','sell']
    volume: float=Field(gt=0)
    price: float=Field(gt=0)
    close_price: float | None=Field(default=None,gt=0)

@api_router.post('/calculate/margin')
def margin(body: Calc):
    with LOCK:
        symbol=ensure_symbol(body.symbol); side=mt5.ORDER_TYPE_BUY if body.side=='buy' else mt5.ORDER_TYPE_SELL
        return {'margin':checked(mt5.order_calc_margin(side,symbol,body.volume,body.price))}

@api_router.post('/calculate/profit')
def profit(body: Calc):
    with LOCK:
        if body.close_price is None: fail('close_price required',422)
        symbol=ensure_symbol(body.symbol); side=mt5.ORDER_TYPE_BUY if body.side=='buy' else mt5.ORDER_TYPE_SELL
        return {'profit':checked(mt5.order_calc_profit(side,symbol,body.volume,body.price,body.close_price))}



# --- Extended MT5 terminal capabilities ---
class CheckOrder(BaseModel):
    position: int | None = Field(default=None,gt=0)
    symbol: str
    side: Literal['buy','sell']
    volume: float = Field(gt=0)
    kind: Literal['market','limit','stop','stop_limit'] = 'market'
    price: float | None = Field(default=None,gt=0)
    stoplimit: float | None = Field(default=None,gt=0)
    sl: float = Field(default=0.0,ge=0)
    tp: float = Field(default=0.0,ge=0)
    deviation: int = Field(default=20,ge=0)
    filling: Literal['FOK','IOC','RETURN'] | None = None

ORDER_KINDS = {
    ('buy','market'): mt5.ORDER_TYPE_BUY, ('sell','market'): mt5.ORDER_TYPE_SELL,
    ('buy','limit'): mt5.ORDER_TYPE_BUY_LIMIT, ('sell','limit'): mt5.ORDER_TYPE_SELL_LIMIT,
    ('buy','stop'): mt5.ORDER_TYPE_BUY_STOP, ('sell','stop'): mt5.ORDER_TYPE_SELL_STOP,
    ('buy','stop_limit'): mt5.ORDER_TYPE_BUY_STOP_LIMIT, ('sell','stop_limit'): mt5.ORDER_TYPE_SELL_STOP_LIMIT,
}

def build_check_request(body: CheckOrder):
    name=ensure_symbol(body.symbol)
    validate_volume(name, body.volume)
    kind=ORDER_KINDS[(body.side,body.kind)]
    tick=checked(mt5.symbol_info_tick(name))
    if body.kind == 'market':
        price=body.price or (tick['ask'] if body.side=='buy' else tick['bid'])
    else:
        if body.price is None: fail('price is required for pending orders',422)
        price=body.price
    req={'action':mt5.TRADE_ACTION_DEAL if body.kind=='market' else mt5.TRADE_ACTION_PENDING,
         'symbol':name,'volume':body.volume,'type':kind,'price':price,
         'sl':body.sl,'tp':body.tp,'deviation':body.deviation,
         'type_filling':filling_for(name,body.filling) if body.kind=='market' else mt5.ORDER_FILLING_RETURN}
    if body.position is not None:
        if body.kind != 'market': fail('position requires market order',422)
        positions = mt5.positions_get(ticket=body.position)
        if positions is None: fail('Position lookup failed',502)
        if not positions: fail('Position not found',404)
        p = positions[0]
        if p.symbol != name or p.type == kind: fail('Close check requires matching symbol and opposite side',422)
        if body.volume > p.volume: fail('Close volume exceeds position volume',422)
        req['position'] = body.position
    if body.kind=='stop_limit':
        if not body.stoplimit: fail('stoplimit required',422)
        req['stoplimit']=body.stoplimit
    if body.kind!='market': req['type_time']=mt5.ORDER_TIME_GTC
    return req

@api_router.post('/orders/check')
def order_check(body: CheckOrder):
    with LOCK:
        request=build_check_request(body)
        result=checked(mt5.order_check(request))
        return {'request':request,'check':result,'valid':result.get('retcode')==0}

@api_router.get('/ohlcv-range/{symbol}')
def ohlcv_range(symbol: str, timeframe: str, start: datetime, end: datetime, limit: int=Query(10000,ge=1,le=100000)):
    with LOCK:
        tf=TIMEFRAMES.get(timeframe.upper())
        if tf is None: fail({'valid_timeframes':list(TIMEFRAMES)},422)
        a,b=utc_date(start),utc_date(end)
        if a>=b: fail('start must be before end',422)
        name=ensure_symbol(symbol)
        rates=mt5.copy_rates_range(name,tf,a,b)
        if rates is None: fail(f'MT5 error: {mt5.last_error()}',502)
        if len(rates)>limit: fail('Range exceeds limit; request smaller windows',413)
        return {'symbol':name,'timeframe':timeframe.upper(),'count':len(rates),'bars':[
            {'time':datetime.fromtimestamp(int(r['time']),timezone.utc).isoformat(),
             'open':float(r['open']),'high':float(r['high']),'low':float(r['low']),
             'close':float(r['close']),'tick_volume':int(r['tick_volume']),
             'spread':int(r['spread']),'real_volume':int(r['real_volume'])} for r in rates]}

@api_router.get('/ticks/{symbol}')
def ticks(symbol: str, start: datetime, count: int=Query(1000,ge=1,le=100000),
          flags: Literal['all','info','trade']='all'):
    with LOCK:
        name=ensure_symbol(symbol)
        flag={'all':mt5.COPY_TICKS_ALL,'info':mt5.COPY_TICKS_INFO,'trade':mt5.COPY_TICKS_TRADE}[flags]
        data=mt5.copy_ticks_from(name,utc_date(start),count,flag)
        if data is None: fail(f'MT5 error: {mt5.last_error()}',502)
        return {'symbol':name,'count':len(data),'ticks':[{
            'time':datetime.fromtimestamp(int(t['time']),timezone.utc).isoformat(),
            'time_msc':int(t['time_msc']),'bid':float(t['bid']),'ask':float(t['ask']),
            'last':float(t['last']),'volume':int(t['volume']),
            'volume_real':float(t['volume_real']),'flags':int(t['flags'])} for t in data]}

@api_router.get('/ticks-range/{symbol}')
def ticks_range(symbol: str, start: datetime, end: datetime,
                flags: Literal['all','info','trade']='all',limit: int=Query(100000,ge=1,le=100000)):
    with LOCK:
        a,b=utc_date(start),utc_date(end)
        if a>=b: fail('start must be before end',422)
        name=ensure_symbol(symbol)
        flag={'all':mt5.COPY_TICKS_ALL,'info':mt5.COPY_TICKS_INFO,'trade':mt5.COPY_TICKS_TRADE}[flags]
        data=mt5.copy_ticks_range(name,a,b,flag)
        if data is None: fail(f'MT5 error: {mt5.last_error()}',502)
        if len(data)>limit: fail('Range exceeds limit; request smaller windows',413)
        return {'symbol':name,'count':len(data),'ticks':[{
            'time':datetime.fromtimestamp(int(t['time']),timezone.utc).isoformat(),
            'time_msc':int(t['time_msc']),'bid':float(t['bid']),'ask':float(t['ask']),
            'last':float(t['last']),'volume':int(t['volume']),
            'volume_real':float(t['volume_real']),'flags':int(t['flags'])} for t in data]}

@api_router.get('/market-depth/{symbol}')
def market_depth(symbol: str):
    with LOCK:
        name=ensure_symbol(symbol)
        info = mt5.symbol_info(name)
        if info is None: fail('Symbol info unavailable',502)
        if info.ticks_bookdepth == 0:
            return {'symbol':name,'available':False,'reason':'broker_depth_not_supported','levels':[]}
        if not mt5.market_book_add(name): fail(f'Market depth unavailable: {mt5.last_error()}',502)
        try:
            book=mt5.market_book_get(name)
            if book is None: fail(f'Market depth unavailable: {mt5.last_error()}',502)
            return {'symbol':name,'available':bool(book),
                    'reason':None if book else 'book_empty','levels':convert(book)}
        finally:
            mt5.market_book_release(name)

@api_router.get('/history/orders-by-position/{position_id}')
def orders_by_position(position_id: int):
    with LOCK: return checked(mt5.history_orders_get(position=position_id))

@api_router.get('/history/deals-by-position/{position_id}')
def deals_by_position(position_id: int):
    with LOCK: return checked(mt5.history_deals_get(position=position_id))

@api_router.get('/history/order/{ticket}')
def historical_order(ticket: int):
    with LOCK: return checked(mt5.history_orders_get(ticket=ticket))

@api_router.get('/history/deal/{ticket}')
def historical_deal(ticket: int):
    with LOCK: return checked(mt5.history_deals_get(ticket=ticket))

class SelectSymbol(BaseModel):
    symbol: str
    visible: bool=True

@api_router.post('/symbols/select')
def select_symbol(body: SelectSymbol):
    with LOCK:
        name=resolve(body.symbol)
        if not mt5.symbol_select(name,body.visible): fail(f'Symbol selection failed: {mt5.last_error()}',502)
        return {'symbol':name,'visible':body.visible}

@api_router.get('/constants')
def constants():
    return {'timeframes':list(TIMEFRAMES),'order_types':list(ORDER_KINDS),
            'fillings':list(FILLINGS),'tick_flags':['all','info','trade']}

@app.websocket('/ws/ticks')
async def websocket_ticks(websocket: WebSocket):
    # API key supplied via header; clients must use wss:// over untrusted networks.
    supplied=websocket.headers.get('x-api-key','')
    secret=os.getenv('API_KEY','')
    if not secret or not secrets.compare_digest(supplied,secret):
        await websocket.close(code=1008)
        return
    symbols=[s.strip() for s in websocket.query_params.get('symbols','EURUSD').split(',') if s.strip()]
    if not symbols or len(symbols)>30:
        await websocket.close(code=1008)
        return
    try:
        interval=float(websocket.query_params.get('interval','1'))
        if not math.isfinite(interval): raise ValueError('invalid interval')
        interval=max(0.2,min(60.0,interval))
    except ValueError:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        def prepare():
            with LOCK: return [ensure_symbol(s) for s in symbols]
        resolved=await asyncio.to_thread(prepare)
        while True:
            def snapshot():
                with LOCK: return [{'symbol':s,'tick':convert(mt5.symbol_info_tick(s))} for s in resolved]
            values=await asyncio.to_thread(snapshot)
            await websocket.send_json({'time_utc':datetime.now(timezone.utc).isoformat(),'ticks':values})
            await asyncio.sleep(interval)
    except WebSocketDisconnect:
        pass
    except HTTPException as exc:
        try: await websocket.close(code=1008 if exc.status_code < 500 else 1011)
        except RuntimeError: pass
    except Exception:
        logger.exception('WebSocket tick stream failed')
        try: await websocket.close(code=1011)
        except RuntimeError: pass


@api_router.get('/ohlcv-from/{symbol}')
def ohlcv_from(symbol: str, timeframe: str, start: datetime, count: int=Query(1000,ge=1,le=10000)):
    with LOCK:
        tf=TIMEFRAMES.get(timeframe.upper())
        if tf is None: fail({'valid_timeframes':list(TIMEFRAMES)},422)
        name=ensure_symbol(symbol)
        rates=mt5.copy_rates_from(name,tf,utc_date(start),count)
        if rates is None: fail(f'MT5 error: {mt5.last_error()}',502)
        return {'symbol':name,'timeframe':timeframe.upper(),'bars':serialize_bars(rates)}

def serialize_bars(rates):
    return [{'time':datetime.fromtimestamp(int(r['time']),timezone.utc).isoformat(),
             'open':float(r['open']),'high':float(r['high']),'low':float(r['low']),
             'close':float(r['close']),'tick_volume':int(r['tick_volume']),
             'spread':int(r['spread']),'real_volume':int(r['real_volume'])} for r in rates]

@api_router.get('/account/summary')
def account_summary():
    with LOCK:
        a=checked(mt5.account_info())
        return {k:a.get(k) for k in ('login','server','name','currency','balance','equity','profit','margin','margin_free','margin_level','leverage','trade_allowed','trade_expert')}

@api_router.get('/history/summary')
def history_summary(start: datetime, end: datetime):
    with LOCK:
        a,b=utc_date(start),utc_date(end)
        if a>=b: fail('start must be before end',422)
        deals=checked(mt5.history_deals_get(a,b))
        return {'deals':len(deals),'profit':sum(d.get('profit',0) for d in deals),
                'swap':sum(d.get('swap',0) for d in deals),
                'commission':sum(d.get('commission',0) for d in deals),
                'fee':sum(d.get('fee',0) for d in deals)}

@api_router.get('/market/snapshot')
def market_snapshot(symbols: str=Query('EURUSD',max_length=1024)):
    requested=[s.strip() for s in symbols.split(',') if s.strip()]
    if not requested or len(requested)>30: fail('Provide 1 to 30 symbols',422)
    with LOCK:
        out=[]
        for s in requested:
            name=ensure_symbol(s)
            info=checked(mt5.symbol_info(name))
            tick=checked(mt5.symbol_info_tick(name))
            out.append({'symbol':name,'bid':tick['bid'],'ask':tick['ask'],
                        'spread_points':(tick['ask']-tick['bid'])/info['point'] if info['point'] else None,
                        'time_utc':datetime.fromtimestamp(tick['time'],timezone.utc).isoformat()})
        return {'quotes':out}


@api_router.get('/trading/status')
def trading_status():
    with LOCK:
        a=checked(mt5.account_info())
        t=checked(mt5.terminal_info())
        return {'api_trading_enabled':os.getenv('ALLOW_TRADING','false').lower()=='true',
                'account_trade_allowed':bool(a.get('trade_allowed')),
                'account_expert_allowed':bool(a.get('trade_expert')),
                'terminal_trade_allowed':bool(t.get('trade_allowed')),
                'account_login':a.get('login'),'broker_server':a.get('server')}

@api_router.get('/positions/summary')
def positions_summary():
    with LOCK:
        ps=checked(mt5.positions_get())
        return {'count':len(ps),'buy':sum(p['type']==mt5.POSITION_TYPE_BUY for p in ps),
                'sell':sum(p['type']==mt5.POSITION_TYPE_SELL for p in ps),
                'volume':sum(p['volume'] for p in ps),
                'floating_profit':sum(p['profit'] for p in ps),
                'swap':sum(p['swap'] for p in ps)}

@api_router.get('/market/watch')
def market_watch(limit: int=Query(100,ge=1,le=500)):
    with LOCK:
        all_symbols=checked(mt5.symbols_get())
        selected=[s for s in all_symbols if s['visible']][:limit]
        quotes=[]
        for info in selected:
            tick=mt5.symbol_info_tick(info['name'])
            if tick is None: continue
            t=convert(tick)
            quotes.append({'symbol':info['name'],'bid':t['bid'],'ask':t['ask'],
                           'spread_points':round((t['ask']-t['bid'])/info['point'],3) if info['point'] else None,
                           'time_utc':datetime.fromtimestamp(t['time'],timezone.utc).isoformat()})
        return {'count':len(quotes),'quotes':quotes}

# Register authenticated API routes after all endpoints have been declared.
@api_router.get('/integration/capabilities')
def integration_capabilities():
    return {'remote_execution_protocol': 1, 'position_order_check': True, 'requested_price': True}

app.include_router(api_router)

