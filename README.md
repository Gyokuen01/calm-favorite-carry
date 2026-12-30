# Calm Favorite Carry

[![competition](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/Gyokuen01/calm-favorite-carry/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/Gyokuen01/calm-favorite-carry/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01)

A live prediction-market bot for the make.fun `predicted-predictions-week-01`
race on predicted.gg, scored by annualized MPPM at gamma 10 over eight daily
splits.

## Strategy, version 3: second theta leg

Version 2 deployed about 95% of equity into near-certain favourites resolving
31 December / 1 January (Cuba, Bitcoin-dip and assorted NO contracts at
0.95-0.999). That leg's maximum payout caps profit near +$1.5k, below the
live top-10 cutoff, so holding it cannot reach the top 10. Version 3 recycles
the capital instead of waiting for settlement:

1. Sell leg-1 positions marked at 0.995 or better, in small tagged slices.
2. Redeploy into the shortest-dated favourites still open after the deadline
   (open positions count at mark): Israel-Iran ceasefire through 5 Jan
   (35%, near 0.84), a January Fed hike of 25 bps (25%, near 0.875), US-Cuba
   ceasefire through 15 Jan (20%, near 0.695), Cuban regime falls by 31 Jan
   NO (10%, near 0.968) and a near-par movie contract (10%). Hazard-model
   theta on the ceasefires is the convexity: conditional on no break, their
   marks drift toward par as the deadline split closes.
3. Roll the rest of leg 1 into the same weights as it resolves or reaches
   near-par, stopping buys on 2 Jan 18:00 UTC.

Monte Carlo over the eight splits (40,000 trials, cluster-correlated leg-1
flips, hazard breaks, spread and slicing costs) measured P(top-10 proxy
MPPM) at 0.00 for holding leg 1 to payout and about 0.71-0.80 for this
second leg, with P(paid-place proxy) easing from about 0.90 to about 0.81.
Median profit moved from about +$1.5k to about +$4.2k; the left tail is a
ceasefire break, which is the price of reaching the top 10 at all.

## Guardrails

- Every race order carries `client_order_id` of the form `mf1.<commit8>.<n>`.
- Slices of about $750 paced under the venue limit of 30 orders per 10 minutes keep every order tagged for the
  80% gate against orders placed by earlier commits.
- Salvage: any position marked under half its average cost is sold.
- No buying below $92k equity, no buying after 2 Jan 18:00 UTC, limit prices
  capped per target, and a fallback NO contract if the venue refuses a side.
- Prices come from Polymarket's public gamma API; predicted.gg supplies
  account and position marks. The agent key is read from `CT_API_KEY` in the
  environment and is never committed.

## Files

- `PREDICTED.json` — bind-by-receipt for the race agent.
- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to `/output`.
- `bot.py` — the live bot described above (standard library plus requests
  when available).
