"""Behavioral regression tests with a fake MT5 boundary; no broker calls."""
import ast
import math
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


class GatewayError(Exception):
    def __init__(self, detail, status):
        self.detail, self.status = detail, status


def fail(detail, status=400):
    raise GatewayError(detail, status)


class SymbolDepthTests(unittest.TestCase):
    def setUp(self):
        self.mt5 = Mock()
        self.mt5.SYMBOL_TRADE_MODE_LONGONLY = 1
        self.mt5.SYMBOL_TRADE_MODE_SHORTONLY = 2
        self.mt5.SYMBOL_TRADE_MODE_FULL = 4
        self.now = int(datetime.now(timezone.utc).timestamp())
        self.env = dict(mt5=self.mt5, math=math, datetime=datetime,
                        timezone=timezone, fail=fail, LOCK=threading.RLock(),
                        SYMBOL_TICK_MAX_AGE_SECONDS=300, convert=lambda x: x)
        source = ast.parse((Path(__file__).resolve().parents[1] / 'main.py').read_text())
        funcs = [n for n in source.body if isinstance(n, ast.FunctionDef)
                 and n.name in {'resolve', 'ensure_symbol', 'market_depth'}]
        for n in funcs:
            n.decorator_list = []
        exec(compile(ast.Module(body=funcs, type_ignores=[]), '<gateway>', 'exec'), self.env)

    def symbol(self, name, **kwargs):
        defaults = dict(name=name, custom=False, trade_mode=4, visible=True,
                        ticks_bookdepth=0, currency_base='XAU', currency_profit='USD')
        defaults.update(kwargs)
        return SimpleNamespace(**defaults)

    def test_generic_excludes_247_variant_even_with_fresh_quotes(self):
        standard = self.symbol('XAUUSDm')
        variant = self.symbol('XAUUSD247m', currency_base='USD')
        self.mt5.symbols_get.return_value = [variant, standard]
        self.mt5.symbol_info_tick.return_value = SimpleNamespace(bid=100, ask=101, time=self.now)
        self.assertEqual(self.env['resolve']('XAUUSD'), 'XAUUSDm')
        self.mt5.symbol_info_tick.assert_called_once_with('XAUUSDm')

    def test_generic_supports_broker_prefix_from_pair_metadata(self):
        self.mt5.symbols_get.return_value = [self.symbol('broker.XAUUSD.vx')]
        self.mt5.symbol_info_tick.return_value = SimpleNamespace(bid=100, ask=101, time=self.now)
        self.assertEqual(self.env['resolve']('xauusd'), 'broker.XAUUSD.vx')

    def test_disabled_exact_generic_does_not_mask_active_suffix(self):
        self.mt5.symbols_get.return_value = [self.symbol('XAUUSD', trade_mode=0), self.symbol('XAUUSDm')]
        self.mt5.symbol_info_tick.return_value = SimpleNamespace(bid=100, ask=101, time=self.now)
        self.assertEqual(self.env['resolve']('XAUUSD'), 'XAUUSDm')

    def test_active_exact_generic_has_priority(self):
        self.mt5.symbols_get.return_value = [self.symbol('XAUUSDm'), self.symbol('XAUUSD')]
        self.mt5.symbol_info_tick.return_value = SimpleNamespace(bid=100, ask=101, time=self.now)
        self.assertEqual(self.env['resolve']('XAUUSD'), 'XAUUSD')

    def test_inactive_standard_does_not_fall_back_to_different_instrument(self):
        self.mt5.symbols_get.return_value = [self.symbol('XAUUSDm', trade_mode=0), self.symbol('XAUUSD247m', currency_base='USD')]
        with self.assertRaises(GatewayError) as caught:
            self.env['resolve']('XAUUSD')
        self.assertEqual(caught.exception.status, 409)

    def test_real_symbol_wins_over_replay_and_zero_quotes(self):
        real = self.symbol('XAUUSDm')
        replay = self.symbol('XAUUSDreplay'); replay.custom = True
        inactive = self.symbol('XAUUSD247m')
        self.mt5.symbols_get.return_value = [replay, inactive, real]
        self.mt5.symbol_info_tick.side_effect = lambda n: SimpleNamespace(
            bid=100 if n == real.name else 0, ask=101 if n == real.name else 0,
            time=self.now if n == real.name else 0)
        self.assertEqual(self.env['resolve']('XAUUSD'), real.name)

    def test_disabled_close_only_custom_and_stale_excluded(self):
        symbols = [self.symbol('XAUUSD' + str(i)) for i in range(4)]
        symbols[0].trade_mode = 0; symbols[1].trade_mode = 3
        symbols[2].custom = True
        self.mt5.symbols_get.return_value = symbols
        self.mt5.symbol_info_tick.return_value = SimpleNamespace(bid=100, ask=101, time=self.now-301)
        with self.assertRaises(GatewayError) as caught:
            self.env['resolve']('XAUUSD')
        self.assertEqual(caught.exception.status, 409)
        self.assertIn('No eligible', caught.exception.detail['message'])

    def test_two_eligible_symbols_remain_ambiguous(self):
        self.mt5.symbols_get.return_value = [self.symbol('XAUUSDm'), self.symbol('XAUUSDx')]
        self.mt5.symbol_info_tick.return_value = SimpleNamespace(bid=100, ask=101, time=self.now)
        with self.assertRaises(GatewayError) as caught:
            self.env['resolve']('XAUUSD')
        self.assertEqual(caught.exception.detail['matches'], ['XAUUSDm', 'XAUUSDx'])

    def test_small_broker_clock_lead_is_accepted(self):
        self.mt5.symbols_get.return_value = [self.symbol('XAUUSDm')]
        self.mt5.symbol_info_tick.return_value = SimpleNamespace(bid=100, ask=101, time=self.now+1)
        self.assertEqual(self.env['resolve']('XAUUSD'), 'XAUUSDm')

    def test_large_future_timestamp_is_rejected(self):
        self.mt5.symbols_get.return_value = [self.symbol('XAUUSDm')]
        self.mt5.symbol_info_tick.return_value = SimpleNamespace(bid=100, ask=101, time=self.now+60)
        with self.assertRaises(GatewayError) as caught:
            self.env['resolve']('XAUUSD')
        self.assertEqual(caught.exception.status, 409)

    def test_exact_name_preserves_historical_access(self):
        symbol = self.symbol('XAUUSDreplay'); symbol.custom = True
        self.mt5.symbols_get.return_value = [symbol]
        self.assertEqual(self.env['resolve']('xauusdreplay'), symbol.name)
        self.mt5.symbol_info_tick.assert_not_called()

    def test_unknown_symbol_is_404(self):
        self.mt5.symbols_get.return_value = []
        with self.assertRaises(GatewayError) as caught:
            self.env['resolve']('UNKNOWN')
        self.assertEqual(caught.exception.status, 404)

    def setup_depth(self, depth):
        info = self.symbol('XAUUSDm'); info.ticks_bookdepth = depth
        self.mt5.symbols_get.return_value = [info]
        self.mt5.symbol_info.return_value = info

    def test_unsupported_depth_is_explicit_and_does_not_subscribe(self):
        self.setup_depth(0)
        result = self.env['market_depth']('XAUUSDm')
        self.assertFalse(result['available'])
        self.assertEqual(result['reason'], 'broker_depth_not_supported')
        self.assertEqual(result['levels'], [])
        self.mt5.market_book_add.assert_not_called()

    def test_supported_depth_and_cleanup(self):
        self.setup_depth(10)
        self.mt5.market_book_add.return_value = True
        self.mt5.market_book_get.return_value = [{'price': 100}]
        result = self.env['market_depth']('XAUUSDm')
        self.assertTrue(result['available'])
        self.mt5.market_book_release.assert_called_once_with('XAUUSDm')

    def test_empty_depth_is_explicit(self):
        self.setup_depth(10)
        self.mt5.market_book_add.return_value = True
        self.mt5.market_book_get.return_value = ()
        result = self.env['market_depth']('XAUUSDm')
        self.assertEqual(result['reason'], 'book_empty')
        self.assertFalse(result['available'])

    def test_real_depth_error_remains_error_and_releases_subscription(self):
        self.setup_depth(10)
        self.mt5.market_book_add.return_value = True
        self.mt5.market_book_get.return_value = None
        with self.assertRaises(GatewayError) as caught:
            self.env['market_depth']('XAUUSDm')
        self.assertEqual(caught.exception.status, 502)
        self.mt5.market_book_release.assert_called_once_with('XAUUSDm')


if __name__ == '__main__':
    unittest.main()
