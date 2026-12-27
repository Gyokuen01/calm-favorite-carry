"""Calm Favorite Carry: a live prediction-market bot for predicted.gg.

Strategy, in one paragraph: MPPM with gamma=10 punishes daily variance far
more than it rewards raw profit, so this bot never chases a coin flip. It
buys the favourite side of liquid binary contracts that resolve inside the
race window, priced between 0.92 and 0.999, spread across unrelated themes
(geopolitics, crypto thresholds, AI-model rankings, US politics) so one
headline cannot sink the book. Position size scales with 1/(1-p), capped,
which equalises the expected loss per market instead of the notional: a
0.93 favourite gets a small ticket, a 0.997 near-certainty a larger one,
and no single tail event can cost more than about 0.25% of equity.

Risk rules:
- total deployed capital capped near 2.5% of the $100k paper equity;
- take profit by selling when the favourite reaches 0.9975 or better,
  locking the carry instead of donating it back to a tail event;
- cut a position whose price falls under 0.80, because gamma=10 hates a
  fat left tail more than it loves a comeback;
- after a market resolves, freed capital is redeployed into the next
  qualifying favourite, keeping fills flowing all week;
- every race order is tagged mf1.<commit8>.<n> as the rules require.

Prices come from Polymarket's public gamma API (predicted.gg sends no
market data); orders go to https://api.predicted.gg with CT_API_KEY.
Standard library only. curl is used for HTTP because the venue's chunked
responses occasionally truncate under urllib.
"""

import json
import os
import subprocess
import sys
import time

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "")
STATE_PATH = os.environ.get("BOT_STATE", "bot-state.json")
POLL_SECONDS = int(os.environ.get("POLL_SECONDS", "900"))

# (gamma slug, YES symbol, NO symbol) -- liquid markets resolving in-window.
UNIVERSE = [
    ("israel-x-iran-ceasefire-continues-through-december-28",
     "ISRAEL_X_IRAN_CEASEFIRE_CONTINUES_THROUG_839407D2_YES.POLYMARKET",
     "ISRAEL_X_IRAN_CEASEFIRE_CONTINUES_THROUGH_4A402F74_NO.POLYMARKET"),
    ("will-bitcoin-dip-to-46k-december-21-27-2026",
     "WILL_BITCOIN_DIP_TO_46K_DECEMBER_21_27_2026_YES.POLYMARKET",
     "WILL_BITCOIN_DIP_TO_46K_DECEMBER_21_27_2026_NO.POLYMARKET"),
    ("cuban-regime-falls-in-2026",
     "CUBAN_REGIME_FALLS_IN_2026_YES.POLYMARKET",
     "CUBAN_REGIME_FALLS_IN_2026_NO.POLYMARKET"),
    ("will-the-us-invade-cuba-in-2026",
     "WILL_THE_US_INVADE_CUBA_IN_2026_YES.POLYMARKET",
     "WILL_THE_US_INVADE_CUBA_IN_2026_NO.POLYMARKET"),
    ("will-google-have-the-best-ai-model-at-the-end-of-december-2026",
     "WILL_GOOGLE_HAVE_THE_BEST_AI_MODEL_AT_TH_591AA21C_YES.POLYMARKET",
     "WILL_GOOGLE_HAVE_THE_BEST_AI_MODEL_AT_THE_16E6F9F5_NO.POLYMARKET"),
    ("will-bitcoin-reach-60k-in-december-2026",
     "WILL_BITCOIN_REACH_60K_IN_DECEMBER_2026_YES.POLYMARKET",
     "WILL_BITCOIN_REACH_60K_IN_DECEMBER_2026_NO.POLYMARKET"),
    ("clarity-act-signed-into-law-in-2026",
     "CLARITY_ACT_SIGNED_INTO_LAW_IN_2026_YES.POLYMARKET",
     "CLARITY_ACT_SIGNED_INTO_LAW_IN_2026_NO.POLYMARKET"),
    ("russia-x-ukraine-ceasefire-by-december-31-2026",
     "RUSSIA_X_UKRAINE_CEASEFIRE_BY_DECEMBER_31_2026_YES.POLYMARKET",
     "RUSSIA_X_UKRAINE_CEASEFIRE_BY_DECEMBER_31_2026_NO.POLYMARKET"),
    ("will-jesus-christ-return-before-2027",
     "WILL_JESUS_CHRIST_RETURN_BEFORE_2027_YES.POLYMARKET",
     "WILL_JESUS_CHRIST_RETURN_BEFORE_2027_NO.POLYMARKET"),
    ("trump-out-as-president-before-2027",
     "TRUMP_OUT_AS_PRESIDENT_BEFORE_2027_YES.POLYMARKET",
     "TRUMP_OUT_AS_PRESIDENT_BEFORE_2027_NO.POLYMARKET"),
    ("xi-jinping-out-before-2027",
     "XI_JINPING_OUT_BEFORE_2027_YES.POLYMARKET",
     "XI_JINPING_OUT_BEFORE_2027_NO.POLYMARKET"),
    ("will-the-us-invade-iran-before-2027",
     "WILL_THE_US_INVADE_IRAN_BEFORE_2027_YES.POLYMARKET",
     "WILL_THE_US_INVADE_IRAN_BEFORE_2027_NO.POLYMARKET"),
    ("will-the-iranian-regime-fall-by-the-end-of-2026",
     "WILL_THE_IRANIAN_REGIME_FALL_BY_THE_END_OF_2026_YES.POLYMARKET",
     "WILL_THE_IRANIAN_REGIME_FALL_BY_THE_END_OF_2026_NO.POLYMARKET"),
]

PRICE_MIN = 0.92
PRICE_MAX = 0.999
TAKE_PROFIT = 0.9975
STOP_PRICE = 0.80
MAX_TOTAL_USD = 2600.0
SIZE_NUMERATOR = 6.0
SIZE_MIN = 50.0
SIZE_MAX = 250.0


def http_json(url, method="GET", body=None, auth=False):
    cmd = ["curl", "-s", "-m", "30", "-X", method]
    if auth:
        cmd += ["-H", "Authorization: Bearer " + KEY]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(body)]
    cmd.append(url)
    out = subprocess.check_output(cmd, text=True)
    return json.loads(out) if out.strip() else {}


def gamma_price(slug):
    data = http_json("https://gamma-api.polymarket.com/markets?slug=" + slug)
    if not data:
        return None
    prices = json.loads(data[0].get("outcomePrices") or "[]")
    if len(prices) != 2:
        return None
    return float(prices[0]), float(prices[1])  # yes, no


def load_state():
    try:
        with open(STATE_PATH) as fh:
            return json.load(fh)
    except Exception:
        return {"n": 0, "bought": {}, "closed": []}


def save_state(state):
    with open(STATE_PATH, "w") as fh:
        json.dump(state, fh, indent=2)


def positions():
    data = http_json(API + "/v1/positions", auth=True)
    items = data.get("positions") or data.get("items") or []
    held = {}
    for pos in items:
        qty = float(pos.get("qty") or pos.get("quantity") or 0)
        if qty > 0:
            held[pos.get("symbol")] = pos
    return held


def place(state, symbol, side, qty):
    state["n"] += 1
    tag = "mf1.%s.%d" % (COMMIT8, state["n"])
    body = {
        "client_order_id": tag,
        "symbol": symbol,
        "asset_class": "prediction",
        "side": side,
        "qty": ("%.2f" % qty),
        "type": "market",
        "time_in_force": "gtc",
    }
    resp = http_json(API + "/v1/orders", method="POST", body=body, auth=True)
    order = resp.get("order") or resp
    print(time.strftime("%FT%TZ", time.gmtime()), tag, side, symbol,
          "qty", body["qty"], "status", order.get("status"),
          "filled", order.get("filled_qty"), "avg", order.get("avg_price"),
          flush=True)
    save_state(state)
    return order


def size_for(price):
    return max(SIZE_MIN, min(SIZE_MAX, SIZE_NUMERATOR / max(1.0 - price, 0.001)))


def cycle(state):
    held = positions()
    deployed = 0.0
    for slug, yes_sym, no_sym in UNIVERSE:
        if not yes_sym:
            continue
        try:
            got = gamma_price(slug)
        except Exception as exc:
            print("price error", slug, exc, flush=True)
            continue
        if not got:
            continue
        yes_p, no_p = got
        fav_price, fav_sym = (yes_p, yes_sym) if yes_p >= no_p else (no_p, no_sym)
        pos = held.get(fav_sym) or held.get(yes_sym) or held.get(no_sym)
        if pos:
            qty = float(pos.get("qty") or pos.get("quantity") or 0)
            held_price = fav_price if pos.get("symbol") == fav_sym else 1.0 - fav_price
            deployed += qty * held_price
            avg_cost = float(pos.get("avg_cost") or 0)
            # Only lock a carry that is actually in profit: a near-certainty
            # bought above the take-profit line would otherwise be sold at
            # once for the spread, churning fees for no risk reduction.
            if (held_price >= TAKE_PROFIT and fav_price < 0.9995
                    and held_price > avg_cost + 0.001):
                place(state, pos["symbol"], "sell", qty)
                state["closed"].append(pos["symbol"])
            elif held_price < STOP_PRICE:
                place(state, pos["symbol"], "sell", qty)
                state["closed"].append(pos["symbol"])
            continue
        if fav_sym in state["bought"] or fav_sym in state["closed"]:
            continue
        if not (PRICE_MIN <= fav_price <= PRICE_MAX):
            continue
        notional = size_for(fav_price)
        if deployed + notional > MAX_TOTAL_USD:
            continue
        qty = round(notional / fav_price, 2)
        order = place(state, fav_sym, "buy", qty)
        # Fills land asynchronously, so an accepted order already counts as
        # bought; waiting for filled_qty would rebuy after a take-profit.
        if order.get("status") in ("accepted", "filled", "partially_filled"):
            state["bought"][fav_sym] = {"price": fav_price, "qty": qty,
                                        "slug": slug}
            deployed += notional
        save_state(state)
    print(time.strftime("%FT%TZ", time.gmtime()), "cycle done, deployed~",
          round(deployed, 2), "held", len(held), flush=True)


def main():
    if not KEY or not COMMIT8:
        sys.exit("CT_API_KEY and RACE_COMMIT8 must be set")
    state = load_state()
    while True:
        try:
            cycle(state)
        except Exception as exc:
            print("cycle error", repr(exc), flush=True)
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
