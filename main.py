# SPDX-License-Identifier: MIT
"""Stocks-race-24h bot: slow EMA trend rider with a momentum filter and one pyramid add.

Strategy (written from scratch for the four tokenized stocks NVDAX, QQQX, SPYX,
TSLAX on 1-minute bars; long only, $1,000 paper start):

* Trend: per asset, an EMA(45) above its EMA(160) means the medium-term drift is
  up. An entry also needs the trailing 120-bar return to be at least +0.4%:
  on 1-minute bars a round trip costs about 42 bps in fees, slippage and price
  impact, so a trade has to catch a move clearly bigger than that. The slow
  pair (45/160) was picked over faster pairs on the dev window: 1-minute
  momentum is mostly noise, and the slower cross keeps the bot out of chop
  while still catching the multi-hour moves (the dev window's best trade rode
  a +4.6% NVDAX run over ~3 hours).
* Size: 25% of equity on entry. One pyramid add of another 25% (never more
  than 50% of equity in one asset, the harness cap) when the trailing 30-bar
  return reaches +0.5% while the trend is still up.
* Exits: the EMA(45) crosses back below the EMA(160); a trailing stop 1.2%
  below the peak close since entry; a take-profit 5% above the entry close;
  or 720 bars held. Whichever comes first closes the whole position.

Everything is deterministic: closes are integers from the harness, all ratios
are plain float arithmetic in a fixed symbol order, no clock, no environment,
no randomness, no network, no files outside this repository. The entry
reference price is the close of the bar the decision was made on, exactly as
the fills are priced off the next bar's open.

Protocol: agent-fun/bars-replay/v1, spoken through the kit's Python shim
(vendor/makefun_bars.py, byte-identical copy of the kit's sdk/makefun_bars.py).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars  # noqa: E402

# --- strategy parameters (tuned on the published dev window; see README) ---
FAST_SPAN = 45          # fast EMA span, in bars
SLOW_SPAN = 160         # slow EMA span, in bars
MOM_LOOKBACK = 120      # bars for the entry momentum filter
MOM_MIN = 0.004         # entry needs a trailing 120-bar return >= +0.4%
ENTRY_WEIGHT = 0.25     # entry size, as a share of equity
ADD_LOOKBACK = 30       # bars for the pyramid momentum filter
ADD_MOM_MIN = 0.005     # pyramid add needs a trailing 30-bar return >= +0.5%
ADD_WEIGHT = 0.25       # pyramid add size, as a share of equity
MAX_WEIGHT = 0.50       # never hold more than 50% of equity in one asset
STOP_BPS = 0.012        # trailing stop: 1.2% below the peak close since entry
TAKE_PROFIT = 0.05      # take profit: 5% above the entry close
MAX_HOLD_BARS = 720     # time stop: close after 720 bars held
MAX_SLIPPAGE_BPS = 1000  # 10%: a safety valve against absurd gap opens only


class _Asset:
    """Per-symbol state: close history, EMAs, and the open trade's bookkeeping."""

    __slots__ = ("closes", "ema_fast", "ema_slow", "entry_px", "peak_px", "held_bars", "added")

    def __init__(self):
        self.closes = []
        self.ema_fast = None
        self.ema_slow = None
        self.entry_px = None   # close at the bar the entry was decided on
        self.peak_px = None    # highest close since entry
        self.held_bars = 0     # bars since the entry decision
        self.added = False     # the one pyramid add has been used

    def observe(self, close):
        """Fold one bar's close in and advance the EMAs."""
        self.closes.append(close)
        kf = 2.0 / (FAST_SPAN + 1)
        ks = 2.0 / (SLOW_SPAN + 1)
        self.ema_fast = close if self.ema_fast is None else close * kf + self.ema_fast * (1.0 - kf)
        self.ema_slow = close if self.ema_slow is None else close * ks + self.ema_slow * (1.0 - ks)

    @property
    def trend_up(self):
        return self.ema_fast is not None and self.ema_slow is not None and self.ema_fast > self.ema_slow

    def momentum(self, lookback):
        """Trailing return over `lookback` bars, or None without the history."""
        n = len(self.closes)
        if n <= lookback:
            return None
        then = self.closes[n - 1 - lookback]
        if then <= 0:
            return None
        return self.closes[-1] / then - 1.0


_ASSETS = {}


def _asset(symbol):
    asset = _ASSETS.get(symbol)
    if asset is None:
        asset = _Asset()
        _ASSETS[symbol] = asset
    return asset


def on_batch(state, batch):
    """Decide the orders for this batch; returns a list of order dicts."""
    # Fold the new bars in first, in the hello's fixed symbol order.
    for symbol in state.symbols:
        close = state.close(symbol)
        if close is not None:
            _asset(symbol).observe(close)

    if state.warming_up:
        # Warm-up bars build history only; orders on them are rejected.
        return []

    orders = []
    cash_left = state.cash
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])

    for symbol in state.symbols:
        asset = _ASSETS.get(symbol)
        if asset is None:
            continue
        close = state.close(symbol)
        if close is None:
            continue
        holding = state.positions.get(symbol)
        held_qty = holding.qty if holding is not None else 0

        if held_qty > 0 and asset.entry_px is not None:
            # --- manage an open trade ---
            asset.held_bars += 1
            if close > asset.peak_px:
                asset.peak_px = close
            exit_now = False
            if not asset.trend_up:
                exit_now = True
            elif close <= asset.peak_px * (1.0 - STOP_BPS):
                exit_now = True
            elif close >= asset.entry_px * (1.0 + TAKE_PROFIT):
                exit_now = True
            elif asset.held_bars >= MAX_HOLD_BARS:
                exit_now = True
            if exit_now:
                orders.append({"side": "sell", "symbol": symbol, "qty": held_qty,
                               "max_slippage_bps": MAX_SLIPPAGE_BPS})
                asset.entry_px = None
                asset.peak_px = None
                asset.held_bars = 0
                asset.added = False
            elif not asset.added:
                # --- one pyramid add while momentum accelerates ---
                mom30 = asset.momentum(ADD_LOOKBACK)
                if mom30 is not None and mom30 >= ADD_MOM_MIN:
                    room = state.weight_room(symbol)
                    add = min(int(state.equity * ADD_WEIGHT), cash_left, room)
                    if add >= min_notional:
                        orders.append({"side": "buy", "symbol": symbol,
                                       "notional_quote_units": add,
                                       "max_slippage_bps": MAX_SLIPPAGE_BPS})
                        cash_left -= add
                        asset.added = True
        elif held_qty == 0:
            # --- look for a fresh entry ---
            if len(asset.closes) <= SLOW_SPAN:
                continue
            mom120 = asset.momentum(MOM_LOOKBACK)
            if asset.trend_up and mom120 is not None and mom120 >= MOM_MIN:
                notional = min(int(state.equity * ENTRY_WEIGHT), cash_left)
                if notional >= min_notional:
                    orders.append({"side": "buy", "symbol": symbol,
                                   "notional_quote_units": notional,
                                   "max_slippage_bps": MAX_SLIPPAGE_BPS})
                    cash_left -= notional
                    asset.entry_px = close
                    asset.peak_px = close
                    asset.held_bars = 0
                    asset.added = False

    return orders


if __name__ == "__main__":
    makefun_bars.run(on_batch)
