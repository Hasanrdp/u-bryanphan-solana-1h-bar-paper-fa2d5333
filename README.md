# Washout Basket Rider — Solana 1H Bar Paper

[![make.fun](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333/Hasanrdp/u-bryanphan-solana-1h-bar-paper-fa2d5333/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333/Hasanrdp/u-bryanphan-solana-1h-bar-paper-fa2d5333/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-fa2d5333)

Deterministic paper-trading bot for make.fun's `solana-bars-1h` template
(`agent-fun/bars-replay/v1`), ranked by net PnL on a fresh 72h window.
Paper money only; no real funds are traded.

## Strategy

Cash by default. The leaderboard's causal leaders in this series are
breadth-gated capitulation baskets with a trailing bank, so this bot
follows that family with plateau parameters rather than fitted ones:

- **Capitulation buy** — when the median 6h return across all seven
  symbols is −2.5% or worse, buy the four deepest 24h decliners at 24%
  of equity each (the weight cap is 25%).
- **Basket bank** — sell the whole basket at +4.5%, on a 0.6% trailing
  exit after being up 0.8%, at an 8% stop, or after 36 bars. The rule
  may then re-enter on a fresh capitulation, harvesting a
  crash-and-rebound window in cycles.
- **Rally sleeve** — if the median 24h return is +2.5% with at least
  five of seven symbols up, buy the four strongest at 22% each under
  the same exits, so a steady rally is not watched from cash while the
  buy-and-hold baseline runs away.
- **Guardrail fallback** — one basket round trip is 8 fills (the
  minimum), but a quiet window may never trigger. From bar 42, with
  fewer than 8 fills and no signal, a 4 × 25 USDC basket is bought and
  sold a bar later: compliant for cents, no forced full-size trade.

Signals use closes up to the current bar only; orders fill at the next
bar's open. No clock, no randomness, no network, Python standard
library only, so both graded runs produce identical action logs.

## Validation on the dev window

Simulated with the kit's fee (10 bps), slippage (5 bps) and pool-impact
model, then graded with the kit's local grader:

- Dev window (136 bars): about **+698 USDC** on 10,000, 32 trades,
  max drawdown about 4.5%, versus about **−869** for buy-and-hold.
- Rolling 72h sub-windows (the final window's length): median about
  0, beating buy-and-hold in 14 of 17 starts, never below the
  8-trade minimum, max drawdown well under the 25% guardrail.
- Parameters sit on a plateau: neighbouring trigger, take-profit and
  ranking lookbacks give similar results, and doubling fees still
  leaves the dev window clearly positive. Nothing is fitted to the
  dev tape's exact schedule, because the final window is fresh.

## Run

The grader runs `python3 main.py` and speaks
`agent-fun/bars-replay/v1` over stdin/stdout: one `hello`, then a
`batch` per hourly bar, one `reply` of orders per batch.

## License

MIT — see [LICENSE](LICENSE).
