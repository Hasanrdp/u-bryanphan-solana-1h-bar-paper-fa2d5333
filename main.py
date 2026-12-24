"""Washout Basket Rider: deterministic paper bot for solana-bars-1h.

Cash by default. When the median 6h return across the universe falls to
-2.5% or worse (a breadth capitulation, not one coin dipping alone), buy
the four deepest 24h decliners at 24% of equity each, under the 25%
weight cap. Bank the basket as a whole: +4.5% take-profit, a 0.6%
trailing exit once the basket has been up 0.8%, an 8% stop, or 36 bars
at most. After banking, the same capitulation rule may re-enter, so a
crash-and-rebound window is harvested in cycles instead of held.

Insurance for the opposite regime: if the median 24h return is +2.5%
with at least five of seven symbols up, buy the four strongest 24h
symbols at 22% each under the same basket exits, so a steady rally is
not watched from cash while buy-and-hold runs away.

Guardrail: the minimum is 8 trades. One basket round trip is 8 fills,
but a quiet window may never trigger; from bar 42, if fewer than 8
fills have landed and no real signal is present, a 4 x 25 USDC basket
is bought and sold a bar later. That costs cents and keeps the entry
compliant without forcing a full-size trade in a dead market.

Everything is a function of the bars and account the harness sends:
no clock, no randomness, no network, standard library only. Orders
decided on a bar fill at the next bar's open, so every signal here
uses closes up to and including the current bar only.
"""

import json
import statistics
import sys

DIP_TRIGGER = -0.025      # median 6h return that arms a capitulation buy
DIP_LOOKBACK = 6
RANK_LOOKBACK = 24        # decliners / leaders are ranked over 24h
TREND_TRIGGER = 0.025     # median 24h return for the rally sleeve
BASKET = 4
DIP_WEIGHT = 24           # percent of equity per symbol (cap is 25)
TREND_WEIGHT = 22
TAKE_PROFIT = 0.045
TRAIL_ARM = 0.008
TRAIL = 0.006
STOP = 0.08
MAX_HOLD = 36
FALLBACK_BAR = 42
FALLBACK_USDC = 25
MAX_SLIPPAGE_BPS = 2000


def median_return(history, symbols, seq, lookback):
    """Median close-to-close return over `lookback` bars, or None."""
    if seq < lookback:
        return None
    rets = []
    for symbol in symbols:
        closes = history[symbol]
        now, then = closes[seq], closes[seq - lookback]
        if now and then:
            rets.append(now / then - 1.0)
    if len(rets) < len(symbols) - 1:
        return None
    return statistics.median(rets)


def ranked(history, symbols, seq, lookback):
    """Symbols by trailing return, weakest first; unpriced ones last."""
    span = min(lookback, seq)
    if span < 1:
        return list(symbols)

    def ret(symbol):
        closes = history[symbol]
        now, then = closes[seq], closes[seq - span]
        return now / then - 1.0 if now and then else 0.0

    return sorted(symbols, key=lambda s: (ret(s), s))


def main():
    hello = None
    symbols = []
    history = {}
    latest = {}
    mode = None            # None, "dip", "trend" or "fallback"
    exiting = False        # a bank fired; keep selling until flat
    entry_seq = -1         # bar the current basket's buys fill on
    peak_value = 0         # best basket value seen since entry, quote units
    fills = 0
    counter = 0

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            hello = msg
            symbols = [s["symbol"] for s in hello["symbols"]]
            history = {s: [] for s in symbols}
            continue
        if kind == "done" or hello is None:
            break
        if kind != "batch":
            continue

        seq = msg["seq"]
        for bar in msg["bars"]:
            latest[bar["symbol"]] = int(bar["c"])
        for symbol in symbols:
            closes = history[symbol]
            while len(closes) < seq:
                closes.append(None)
            closes.append(latest.get(symbol))
        fills += sum(1 for f in msg.get("fills", []) if f.get("status") == "filled")

        account = msg["account"]
        cash = int(account["cash_quote_units"])
        equity = int(account["equity_quote_units"])
        positions = {p["symbol"]: p for p in account["positions"]
                     if int(p["qty"]) > 0}
        orders = []

        def order(side, symbol, amount):
            nonlocal counter
            counter += 1
            key = "notional_quote_units" if side == "buy" else "qty"
            orders.append({"side": side, "client_id": f"o{counter}",
                           "symbol": symbol, key: str(amount),
                           "max_slippage_bps": MAX_SLIPPAGE_BPS})

        warming = seq < int(hello.get("warmup_bars", 0))
        if positions and not warming:
            value = equity - cash
            cost = sum(int(p["cost_quote_units"]) for p in positions.values())
            peak_value = max(peak_value, value)
            gain = value / cost - 1.0 if cost > 0 else 0.0
            held = seq - entry_seq
            bank = (
                exiting
                or (mode == "fallback" and held >= 1)
                or gain >= TAKE_PROFIT
                or (gain >= TRAIL_ARM and value <= peak_value * (1.0 - TRAIL))
                or held >= MAX_HOLD
                or gain <= -STOP
            )
            if bank:
                for symbol in sorted(positions):
                    order("sell", symbol, int(positions[symbol]["qty"]))
                # Keep exiting until a batch actually shows flat: if a
                # sell is rejected, it is sent again next bar.
                exiting = True
                peak_value = 0
        elif not positions and not warming:
            if mode is not None and seq > entry_seq:
                mode = None  # buys were rejected, or the basket already sold
                exiting = False
                peak_value = 0
            dip = median_return(history, symbols, seq, DIP_LOOKBACK)
            chosen, weight, new_mode = None, DIP_WEIGHT, None
            if dip is not None and dip <= DIP_TRIGGER:
                chosen = ranked(history, symbols, seq, RANK_LOOKBACK)[:BASKET]
                new_mode = "dip"
            else:
                trend = median_return(history, symbols, seq, RANK_LOOKBACK)
                if trend is not None and trend >= TREND_TRIGGER:
                    order_rank = ranked(history, symbols, seq, RANK_LOOKBACK)
                    up = sum(1 for s in symbols
                             if history[s][seq] and history[s][seq - RANK_LOOKBACK]
                             and history[s][seq] > history[s][seq - RANK_LOOKBACK])
                    if up >= 5:
                        chosen = order_rank[-BASKET:][::-1]
                        weight, new_mode = TREND_WEIGHT, "trend"
                if chosen is None and seq >= FALLBACK_BAR and fills < 8:
                    chosen = ranked(history, symbols, seq, RANK_LOOKBACK)[-BASKET:]
                    new_mode = "fallback"
            if chosen:
                scale = 10 ** int(hello["capital"]["quote_scale"])
                if new_mode == "fallback":
                    amount = FALLBACK_USDC * scale
                else:
                    # Stay one point under whatever weight cap hello sets.
                    cap = int(hello["caps"]["max_weight_bps"]) // 100 - 1
                    amount = min(equity * min(weight, cap) // 100,
                                 cash // len(chosen))
                min_notional = int(hello["fees"]["min_notional_quote_units"])
                if amount >= min_notional and amount * len(chosen) <= cash:
                    for symbol in chosen:
                        if latest.get(symbol):
                            order("buy", symbol, amount)
                    if orders:
                        mode, entry_seq = new_mode, seq + 1
                        peak_value = amount * len(orders)

        sys.stdout.write(json.dumps(
            {"type": "reply", "seq": seq, "orders": orders},
            separators=(",", ":")) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
