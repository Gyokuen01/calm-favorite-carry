# Calm Favorite Carry

![license](https://img.shields.io/badge/license-MIT-green)
![python](https://img.shields.io/badge/python-3.13-blue)
![race](https://img.shields.io/badge/make.fun-predicted--predictions--week--01-purple)

A live prediction-market trading bot for the make.fun
`predicted-predictions-week-01` race on predicted.gg (Witnessed Ghost
League, seven days, scored by annualized MPPM with gamma = 10).

## Idea

Gamma = 10 punishes daily variance far more than it rewards raw profit,
so the bot never chases a coin flip. It buys the favourite side of liquid
binary contracts that resolve inside the race window, priced 0.92-0.999,
spread across unrelated themes (geopolitics, crypto thresholds, AI-model
rankings, US politics) so one headline cannot sink the book.

Position size scales with `6 / (1 - p)`, clamped to $50-$250, which
equalises expected loss per market instead of notional: a 0.93 favourite
gets a small ticket, a 0.997 near-certainty a larger one, and no single
tail event costs more than roughly 0.25% of the $100k paper equity.
Total deployment is capped near 2.5% of equity.

## Risk rules

- Sell into strength at 0.9975+ to lock the carry.
- Cut any position that falls under 0.80; gamma = 10 hates a fat left
  tail more than it loves a comeback.
- Redeploy freed capital after resolutions so fills keep flowing and the
  book stays diversified all week.
- Every race order is tagged `mf1.<commit8>.<n>`.

## Running it

The sandbox entrypoint `main.py` only copies `PREDICTED.json` to
`/output/PREDICTED.json`. The live bot runs on the entrant's machine:

```
CT_API_KEY=... RACE_COMMIT8=<first 8 of submitted commit> python3 bot.py
```

Prices come from Polymarket's public gamma API (predicted.gg sends no
market data); orders go to `https://api.predicted.gg`. Standard library
only, no secrets in the repo.
