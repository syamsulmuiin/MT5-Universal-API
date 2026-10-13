"""Behavioral checks for dates and WebSocket client/server error boundaries."""
import ast
import asyncio
import logging
import math
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock


class HTTPError(Exception):
    def __init__(self, status, detail):
        self.status_code, self.detail = status, detail


class Disconnect(Exception):
    pass


def fail(detail, status=400):
    raise HTTPError(status, detail)


def load_functions(names, **extra):
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'main.py').read_text())
    nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
    for n in nodes:
        n.decorator_list = []
    env = dict(datetime=datetime, timezone=timezone, fail=fail, LOCK=threading.RLock(),
               math=math, asyncio=asyncio, WebSocket=object, WebSocketDisconnect=Disconnect,
               HTTPException=HTTPError, logger=logging.getLogger('test'), **extra)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<gateway>', 'exec'), env)
    return env


class DateTests(unittest.TestCase):
    def setUp(self):
        self.mt5 = Mock()
        self.env = load_functions({'utc_date', 'utc_range', 'history_orders', 'history_deals'},
                                  mt5=self.mt5, checked=lambda x: x)
        self.start = datetime(2026, 10, 12, tzinfo=timezone.utc)
        self.end = datetime(2026, 10, 13, tzinfo=timezone.utc)

    def test_valid_dates_reach_broker(self):
        for route, method in [('history_orders', 'history_orders_get'), ('history_deals', 'history_deals_get')]:
            self.env[route](self.start, self.end)
            getattr(self.mt5, method).assert_called_once_with(self.start, self.end)

    def test_reversed_equal_and_naive_dates_rejected_before_broker(self):
        for route in ['history_orders', 'history_deals']:
            for start, end in [(self.end, self.start), (self.start, self.start),
                               (self.start.replace(tzinfo=None), self.end)]:
                with self.subTest(route=route, start=start, end=end):
                    with self.assertRaises(HTTPError) as caught:
                        self.env[route](start, end)
                    self.assertEqual(caught.exception.status_code, 422)
        self.mt5.history_orders_get.assert_not_called()
        self.mt5.history_deals_get.assert_not_called()


class FakeSocket:
    def __init__(self, **query):
        self.headers = {'x-api-key': 'test-key'}
        self.query_params = query
        self.closed = None
        self.accepted = False
        self.frames = []

    async def close(self, code):
        self.closed = code

    async def accept(self):
        self.accepted = True

    async def send_json(self, data):
        self.frames.append(data)
        raise Disconnect()


class WebSocketTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.mt5 = Mock()
        self.env = load_functions({'websocket_ticks'}, os=Mock(), secrets=Mock(), mt5=self.mt5,
                                  ensure_symbol=Mock(return_value='XAUUSDm'), convert=lambda x: x)
        self.env['os'].getenv.return_value = 'test-key'
        self.env['secrets'].compare_digest.side_effect = lambda a, b: a == b

    async def test_client_symbol_error_is_policy_close(self):
        self.env['ensure_symbol'].side_effect = HTTPError(404, 'Symbol not found')
        socket = FakeSocket(symbols='INVALID')
        await self.env['websocket_ticks'](socket)
        self.assertEqual(socket.closed, 1008)

    async def test_generic_resolution_conflict_is_not_logged_as_server_crash(self):
        self.env['ensure_symbol'].side_effect = HTTPError(409, 'No eligible generic instrument')
        self.env['logger'] = Mock()
        socket = FakeSocket(symbols='XAUUSD,EURUSD', interval='0.2')
        await self.env['websocket_ticks'](socket)
        self.assertEqual(socket.closed, 1008)
        self.env['logger'].exception.assert_not_called()

    async def test_upstream_error_remains_internal_close(self):
        self.env['ensure_symbol'].side_effect = HTTPError(502, 'MT5 disconnected')
        socket = FakeSocket(symbols='XAUUSDm')
        await self.env['websocket_ticks'](socket)
        self.assertEqual(socket.closed, 1011)

    async def test_invalid_intervals_rejected_before_accept(self):
        for interval in ['nan', 'inf', '-inf', 'abc']:
            socket = FakeSocket(symbols='XAUUSDm', interval=interval)
            await self.env['websocket_ticks'](socket)
            self.assertEqual(socket.closed, 1008)
            self.assertFalse(socket.accepted)

    async def test_auth_and_empty_symbols_rejected(self):
        socket = FakeSocket(symbols='XAUUSDm'); socket.headers = {}
        await self.env['websocket_ticks'](socket)
        self.assertEqual(socket.closed, 1008)
        socket = FakeSocket(symbols='')
        await self.env['websocket_ticks'](socket)
        self.assertEqual(socket.closed, 1008)

    async def test_valid_symbol_streams(self):
        socket = FakeSocket(symbols='XAUUSDm', interval='0.2')
        await self.env['websocket_ticks'](socket)
        self.assertTrue(socket.accepted)
        self.assertEqual(socket.frames[0]['ticks'][0]['symbol'], 'XAUUSDm')
        self.assertIsNone(socket.closed)


if __name__ == '__main__':
    unittest.main()
