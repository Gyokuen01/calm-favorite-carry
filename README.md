# Calm Favorite Carry

![make.fun](https://make.fun/badge/predicted-predictions-week-01.svg)
![rank](https://make.fun/badge/predicted-predictions-week-01/Gyokuen01/calm-favorite-carry/rank.svg)
![reward](https://make.fun/badge/predicted-predictions-week-01/Gyokuen01/calm-favorite-carry/reward.svg)

Live prediction-market bot for
[predicted-predictions-week-01](https://make.fun/bounty/predicted-predictions-week-01)
on predicted.gg, ranked by annualized MPPM (gamma = 10).

## Strategy (revision 2)

Revision 1 deployed only ~2.7% of equity into near-certain favourites
and sat far below the paid places. Revision 2 maximises the chance of
clearing the paid cutoff: it deploys ~97% of equity into binary
favourites resolving on 2027-01-01, weighted toward the thickest
theta still priced as a favourite (0.95-0.99) with cluster caps for
correlated themes (Cuba ~32%, BTC downside ~14%, Venezuela ~7%, plus
independent thick favourites and an extreme near-certain basket).
Below the cutoff the prize is zero, so the accepted tail is a cluster
flip; the median outcome is a steady theta harvest across the
remaining daily splits.

Orders are sliced into small tagged limit buys
(`client_order_id = mf1.<commit8>.<n>`), a salvage exit sells any
position whose mark collapses below half its average cost, and buying
stops after 2027-01-01T12:00Z so the final splits protect the score.

## Running

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to
  `/output/PREDICTED.json`.
- `bot.py` — live bot. Needs `CT_API_KEY` (agent key, environment
  only, never committed) and `RACE_COMMIT8` (first 8 hex chars of the
  submitted commit). Optional: `BOT_STATE`, `POLL_INTERVAL_SEC`,
  `SLICE_USD`.

## Backtest note

Monte Carlo over the December-31 slate (cluster-correlated flips,
spread included): median profit about +$1,500 and median MPPM about
0.65 against a paid cutoff near MPPM 0.255, with roughly an 87%
chance of clearing the cutoff and a fat left tail if a cluster flips.
No reward is promised; the tail is real.
