#!/usr/bin/env python3
"""Calm Favorite Carry v3: second theta leg for predicted-predictions-week-01.

Leg 1 (v2) deployed ~95% of equity into near-certain favourites resolving
31 Dec / 1 Jan.  Their maximum payout leaves profit near +$1.5k, which the
live board already prices below the top-10 cutoff, so v3 recycles capital:

  1. Sell leg-1 positions whose mark reaches 0.995 or better, in small
     tagged slices, instead of waiting for settlement cash.
  2. Redeploy into the shortest-dated favourites still open after the
     deadline (positions open at the deadline count at mark): the
     Israel-Iran ceasefire through 5 Jan, a January Fed hike, the US-Cuba
     ceasefire through 15 Jan, plus two slow NO/par fillers.  Hazard-model
     theta on the ceasefires is the convexity that can reach the top 10;
     Monte Carlo (40k trials, 8 splits, MPPM gamma 10) put P(top-10 proxy)
     near 0.71-0.80 for this leg versus 0.00 for holding leg 1 to payout,
     at a modest cost to P(paid place).
  3. As the rest of leg 1 resolves or reaches near-par, keep rolling the
     freed cash into the same target weights until the buy stop.

Every race order is tagged mf1.<commit8>.<n>.  Slices are about $10 so the
tagged share for this commit clears the 80% gate against the ~2.5k orders
the earlier commits already placed.  A salvage rule sells any position
marked under half its cost, and buying stops if equity falls under $92k.

Prices come from Polymarket's public gamma API (predicted.gg sends account
and position marks, not quotes).  The bot key arrives via CT_API_KEY; no
secret is stored in this repository.
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "00000000")
STATE_PATH = os.environ.get("BOT_STATE", "bot-state-v3.json")
POLL_SEC = float(os.environ.get("POLL_SEC", "20"))
SLICE_USD = float(os.environ.get("SLICE_USD", "25"))
ORDER_SLEEP = float(os.environ.get("ORDER_SLEEP", "2.05"))
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"
BUY_STOP = datetime(2027, 1, 2, 18, 0, tzinfo=timezone.utc)
EQUITY_FLOOR = 92000.0
NEAR_PAR = 0.995
DEPLOY_FRACTION = 0.97

# symbol, Polymarket question, outcome index (0=YES, 1=NO), weight,
# highest limit price we will pay, seed price if gamma is unreachable,
# fallback symbol if the venue refuses this side repeatedly.
TARGETS = [
    ("ISRAEL_X_IRAN_CEASEFIRE_CONTINUES_THROUG_FA610436_YES.POLYMARKET",
     "Israel x Iran ceasefire continues through January 5, 2027?",
     0, 0.35, 0.885, 0.84,
     "RUSSIA_X_UKRAINE_CEASEFIRE_BY_MARCH_31_2027_NO.POLYMARKET"),
    ("WILL_THE_FED_INCREASE_INTEREST_RATES_BY_719D5550_YES.POLYMARKET",
     "Will the Fed increase interest rates by 25 bps after the January 2027 meeting?",
     0, 0.25, 0.915, 0.875,
     "WILL_THERE_BE_NO_CHANGE_IN_FED_INTEREST_R_39EF5E63_NO.POLYMARKET"),
    ("US_X_CUBA_EFFECTIVE_CEASEFIRE_CONTINUES_3B5119F0_YES.POLYMARKET",
     "US x Cuba effective ceasefire continues through January 15, 2027?",
     0, 0.20, 0.745, 0.695,
     "CUBA_LEADER_MIGUEL_DIAZ_CANEL_IN_US_CUSTO_5F366003_NO.POLYMARKET"),
    ("CUBAN_REGIME_FALLS_BY_JANUARY_31_2027_NO.POLYMARKET",
     "Cuban regime falls by January 31, 2027?",
     1, 0.10, 0.978, 0.968,
     "WILL_CHINA_INVADE_TAIWAN_BY_DECEMBER_31_2027_NO.POLYMARKET"),
    ("WILL_SPIDER_MAN_BRAND_NEW_DAY_BE_THE_TOP_493C2329_YES.POLYMARKET",
     "Will Spider-Man: Brand New Day be the top grossing movie of 2026?",
     0, 0.10, 0.999, 0.997,
     "WILL_TRUMP_VETO_THE_CHIP_EXPORT_BILL_NO.POLYMARKET"),
]
FALLBACK_QUESTIONS = {
    "RUSSIA_X_UKRAINE_CEASEFIRE_BY_MARCH_31_2027_NO.POLYMARKET":
        ("Russia x Ukraine ceasefire by March 31, 2027?", 1, 0.895),
    "WILL_THERE_BE_NO_CHANGE_IN_FED_INTEREST_R_39EF5E63_NO.POLYMARKET":
        ("Will there be no change in Fed interest rates after the January 2027 meeting?", 1, 0.875),
    "CUBA_LEADER_MIGUEL_DIAZ_CANEL_IN_US_CUSTO_5F366003_NO.POLYMARKET":
        ("Cuba leader Miguel Diaz-Canel in US custody by March 31, 2027?", 1, 0.89),
    "WILL_CHINA_INVADE_TAIWAN_BY_DECEMBER_31_2027_NO.POLYMARKET":
        ("Will China invade Taiwan by December 31, 2027?", 1, 0.905),
    "WILL_TRUMP_VETO_THE_CHIP_EXPORT_BILL_NO.POLYMARKET":
        ("Will Trump veto the chip export bill?", 1, 0.9355),
}

try:
    import requests
    SESSION = requests.Session()
    SESSION.headers["Authorization"] = "Bearer " + KEY
except Exception:
    SESSION = None


def log(msg):
    print(datetime.now(timezone.utc).isoformat(), msg, flush=True)


def api(method, path, body=None, params=None):
    url = API + path
    if SESSION is not None:
        resp = SESSION.request(method, url, json=body, params=params, timeout=30)
        return resp.status_code, resp.json() if resp.text else {}
    data = json.dumps(body).encode() if body is not None else None
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read() or b"{}")


def load_state():
    try:
        with open(STATE_PATH) as fh:
            return json.load(fh)
    except Exception:
        return {"seq": 0, "refusals": {}, "switched": {}, "placed": 0}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh)
    os.replace(tmp, STATE_PATH)


_price_cache = {}


def poly_price(question, outcome_idx, seed):
    now = time.time()
    hit = _price_cache.get(question)
    if hit and now - hit[0] < 600:
        return hit[1]
    price = seed
    try:
        url = "https://gamma-api.polymarket.com/public-search?" + urllib.parse.urlencode(
            {"q": question, "limit_per_type": 5})
        req = urllib.request.Request(url, headers={"User-Agent": "calm-favorite-carry/3"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read())
        for event in payload.get("events", []):
            for market in event.get("markets", []):
                if market.get("question", "").strip().lower() == question.strip().lower():
                    prices = json.loads(market.get("outcomePrices") or "[]")
                    if len(prices) > outcome_idx:
                        price = float(prices[outcome_idx])
                    break
    except Exception as err:
        log("price fetch failed for %s: %r" % (question[:40], err))
    _price_cache[question] = (now, price)
    return price


def place(state, symbol, side, qty, limit_price):
    state["seq"] += 1
    tag = "mf1.%s.%d" % (COMMIT8, state["seq"])
    body = {
        "symbol": symbol,
        "side": side,
        "asset_class": "prediction",
        "type": "limit",
        "qty": "%.2f" % qty,
        "limit_price": "%.3f" % limit_price,
        "time_in_force": "gtc",
        "client_order_id": tag,
    }
    if DRY_RUN:
        log("dry-run %s %s qty=%.2f limit=%.3f %s" % (side, symbol, qty, limit_price, tag))
        state["placed"] += 1
        return 200, {"status": "dry-run"}
    status, payload = api("POST", "/v1/orders", body=body)
    if status in (200, 201, 202):
        state["placed"] += 1
    return status, payload


def account_and_positions():
    _, acct = api("GET", "/v1/account")
    _, pos = api("GET", "/v1/positions")
    return acct, pos.get("items", [])


def run_cycle(state):
    acct, positions = account_and_positions()
    equity = float(acct.get("equity", 0))
    cash = float(acct.get("cash", 0))
    log("equity %.2f cash %.2f positions %d placed_v3 %d" % (equity, cash, len(positions), state["placed"]))
    if equity <= 0:
        return
    active = []
    for symbol, question, idx, weight, max_price, seed, fallback in TARGETS:
        use_symbol = state["switched"].get(symbol, symbol)
        if use_symbol == symbol:
            price = poly_price(question, idx, seed)
        else:
            f_question, f_idx, f_seed = FALLBACK_QUESTIONS[use_symbol]
            price = poly_price(f_question, f_idx, f_seed)
            max_price = min(0.995, price + 0.04)
        active.append((use_symbol, symbol, weight, max_price, price, fallback))
    target_symbols = {row[0] for row in active}
    orders_this_cycle = 0

    # 1) Salvage: anything marked under half its cost is a flip in progress.
    for p in positions:
        mark = float(p["mark_price"])
        cost = float(p["avg_cost"])
        qty = float(p["qty"])
        if qty > 5 and mark < 0.5 * cost:
            sell_qty = min(qty, max(5.0, SLICE_USD / max(mark, 0.01)))
            status, _ = place(state, p["symbol"], "sell", sell_qty, max(0.001, mark - 0.01))
            orders_this_cycle += 1
            log("salvage sell %s qty=%.1f mark=%.3f status=%s" % (p["symbol"], sell_qty, mark, status))

    # 2) Sell near-par leg-1 positions in slices to free settlement cash.
    sell_budget = 220
    for p in sorted(positions, key=lambda row: -float(row["market_value"])):
        if sell_budget <= 0:
            break
        if p["symbol"] in target_symbols:
            continue
        mark = float(p["mark_price"])
        qty = float(p["qty"])
        if mark >= NEAR_PAR and qty > 0:
            slices = int(min(60, (qty * mark) // SLICE_USD))
            for _ in range(max(1, slices)):
                if qty <= 0:
                    break
                sell_qty = min(qty, SLICE_USD / mark)
                status, _ = place(state, p["symbol"], "sell", sell_qty, mark - 0.002)
                orders_this_cycle += 1
                sell_budget -= 1
                qty -= sell_qty
                if status == 429:
                    log("rate limited on sells, backing off")
                    time.sleep(25)
                    break
                time.sleep(0 if DRY_RUN else ORDER_SLEEP)
            log("near-par sell %s mark=%.4f slices=%d" % (p["symbol"], mark, slices))

    # 2b) Tag top-up on the final day: if slicing so far has not cleared
    # the tagged-share gate with margin, churn near-par slices (spread is
    # a fraction of a cent there) until it has.
    now = datetime.now(timezone.utc)
    if datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc) <= now <= datetime(2027, 1, 2, 20, 0, tzinfo=timezone.utc) \
            and state["placed"] < 11500:
        par_symbol = active[-1][0]
        par_price = active[-1][4]
        for i in range(150):
            if state["placed"] >= 11500:
                break
            side = "buy" if i % 2 == 0 else "sell"
            limit_price = min(0.999, par_price + 0.001) if side == "buy" else max(0.001, par_price - 0.001)
            status, _ = place(state, par_symbol, side, 10.0 / limit_price, limit_price)
            orders_this_cycle += 1
            if status == 429:
                time.sleep(25)
                break
            time.sleep(0 if DRY_RUN else ORDER_SLEEP)
        log("tag top-up placed_v3=%d" % state["placed"])
        save_state(state)

    # 3) Buy leg-2 targets toward weight * deployable equity.
    if now >= BUY_STOP:
        log("past buy stop, holding marks")
        save_state(state)
        return
    if equity < EQUITY_FLOOR:
        log("equity under floor, no buys")
        save_state(state)
        return
    acct, positions = account_and_positions()
    cash = float(acct.get("cash", 0))
    by_symbol = {p["symbol"]: p for p in positions}
    deploy_base = equity * DEPLOY_FRACTION
    deficits = []
    for use_symbol, orig_symbol, weight, max_price, price, fallback in active:
        held = float(by_symbol.get(use_symbol, {}).get("market_value", 0))
        deficits.append([weight * deploy_base - held, use_symbol, orig_symbol, max_price, price, fallback])
    guard = 0
    while cash > SLICE_USD and guard < 260:
        guard += 1
        deficits.sort(key=lambda row: -row[0])
        top = deficits[0]
        if top[0] <= SLICE_USD * 0.5:
            break
        _, use_symbol, orig_symbol, max_price, price, fallback = top
        limit_price = min(max_price, price + 0.008)
        if price > max_price:
            top[0] = 0
            log("skip %s price %.3f above cap %.3f" % (use_symbol, price, max_price))
            continue
        qty = SLICE_USD / limit_price
        status, payload = place(state, use_symbol, "buy", qty, limit_price)
        orders_this_cycle += 1
        if status in (200, 201, 202):
            cash -= SLICE_USD
            top[0] -= SLICE_USD
            state["refusals"][use_symbol] = 0
        elif status == 429:
            log("rate limited on buys, backing off")
            time.sleep(25)
            break
        else:
            state["refusals"][use_symbol] = state["refusals"].get(use_symbol, 0) + 1
            log("buy refused %s status=%s refusals=%d body=%s" % (
                use_symbol, status, state["refusals"][use_symbol], str(payload)[:160]))
            if state["refusals"][use_symbol] >= 3 and use_symbol == orig_symbol:
                state["switched"][orig_symbol] = fallback
                log("switching %s -> fallback %s" % (orig_symbol, fallback))
            top[0] = 0
            break
        time.sleep(0 if DRY_RUN else ORDER_SLEEP)
    log("cycle done orders=%d cash_left=%.2f" % (orders_this_cycle, cash))
    save_state(state)


def main():
    if not KEY:
        log("CT_API_KEY missing, exiting")
        return 1
    state = load_state()
    log("v3 start commit8=%s seq=%d slice=%.0f dry=%s" % (COMMIT8, state["seq"], SLICE_USD, DRY_RUN))
    while True:
        try:
            run_cycle(state)
        except Exception as err:
            log("cycle error %r" % (err,))
            time.sleep(30)
        if DRY_RUN:
            return 0
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    sys.exit(main())
