#!/usr/bin/env python3
"""Calm Favorite Carry, revision 2: maximum-theta favourite basket.

The first version deployed only ~2.7% of equity into near-certain
favourites, which left the entry far below the paid places.  This
revision deploys ~97% of equity into binary favourites that resolve
on 2027-01-01 (the December-31 event slate), weighted toward the
thickest theta still priced as a favourite (0.95-0.99), with cluster
caps for correlated themes (Cuba, BTC, Venezuela).  Below the paid
cutoff the prize is zero, so the design maximises the probability of
clearing the cutoff rather than minimising variance: the median
outcome is a steady theta harvest across the remaining daily splits,
and the accepted tail is a cluster flip that would have left the
entry unpaid anyway.

Orders are sliced into small limit buys (about $70 each).  Slicing
keeps any single order far below the 25%-of-equity cap, reduces
paper-book impact, and every slice carries the mf1.<commit8>.<n> tag.
A salvage exit sells a position whose mark has collapsed below half
its average cost, and buying stops after 2027-01-01T12:00Z so the
final splits protect the harvested score instead of paying fresh
spread.  The API key comes from the environment and is never logged.
"""

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("CT_API_URL", "https://api.predicted.gg")
KEY = os.environ["CT_API_KEY"]
COMMIT8 = os.environ["RACE_COMMIT8"]
STATE_PATH = os.environ.get("BOT_STATE", "bot-state-v2.json")
POLL_SEC = int(os.environ.get("POLL_INTERVAL_SEC", "600"))
SLICE_USD = float(os.environ.get("SLICE_USD", "70"))
STOP_BUYING = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)

# symbol, target weight (fraction of equity), limit-price cap
# Rebalanced after the first deployment pass: thin-book symbols whose
# limit orders rested unfilled (Diaz-Canel out, Raul custody, Hasina)
# were cut, caps raised a few ticks, and weight moved to the liquid
# thick-theta symbols (invade Cuba, BTC dip 40k, xAI).
TARGETS = [
    # Cuba cluster (cap ~32%): thickest theta on the slate.
    ("WILL_THE_US_INVADE_CUBA_IN_2026_NO.POLYMARKET", 0.185, 0.962),
    ("MIGUEL_DAZ_CANEL_OUT_AS_LEADER_OF_CUBA_BY_ACF2C3B8_NO.POLYMARKET", 0.050, 0.978),
    ("CUBAN_REGIME_FALLS_IN_2026_NO.POLYMARKET", 0.050, 0.989),
    ("CUBA_LEADER_MIGUEL_DIAZ_CANEL_IN_US_CUSTO_C97F6E2D_NO.POLYMARKET", 0.020, 0.984),
    ("EX_CUBA_LEADER_RAUL_CASTRO_IN_US_CUSTODY_D9AB8E5F_NO.POLYMARKET", 0.010, 0.984),
    # BTC downside band.
    ("WILL_BITCOIN_DIP_TO_40000_BY_DECEMBER_31_5AFB6E1A_NO.POLYMARKET", 0.140, 0.985),
    ("WILL_BITCOIN_DIP_TO_35000_BY_DECEMBER_31_E4B4F639_NO.POLYMARKET", 0.060, 0.998),
    # Independent thick favourites.
    ("WILL_SHEIKH_HASINA_RETURN_TO_BANGLADESH_B_1C7CEDF3_NO.POLYMARKET", 0.040, 0.992),
    ("WILL_XAI_HAVE_THE_BEST_AI_MODEL_AT_THE_EN_832E43E9_NO.POLYMARKET", 0.110, 0.996),
    ("RUSSIA_X_UKRAINE_CEASEFIRE_BY_DECEMBER_31_2026_NO.POLYMARKET", 0.070, 0.998),
    ("US_ANNOUNCES_END_OF_IRANIAN_BLOCKADE_BY_D_FE7CA974_NO.POLYMARKET", 0.060, 0.998),
    # YES-side favourites were refused by the venue (HTTP 422), so
    # their weight moved to the thick NO favourites above.
    ("WILL_DELCY_RODRGUEZ_BE_THE_LEADER_OF_VENE_8A3211AA_NO.POLYMARKET", 0.030, 0.999),
    # Extreme near-certain basket: tiny theta, near-zero flip risk.
    ("WILL_JESUS_CHRIST_RETURN_BEFORE_2027_NO.POLYMARKET", 0.015, 0.999),
    ("WILL_THE_US_CONFIRM_THAT_ALIENS_EXIST_BEF_D6AFBBA5_NO.POLYMARKET", 0.015, 0.999),
    ("TRUMP_OUT_AS_PRESIDENT_BEFORE_2027_NO.POLYMARKET", 0.015, 0.999),
    ("XI_JINPING_OUT_BEFORE_2027_NO.POLYMARKET", 0.015, 0.999),
    ("PUTIN_OUT_BEFORE_2027_346_NO.POLYMARKET", 0.015, 0.998),
    ("WILL_CHINA_INVADE_TAIWAN_BEFORE_2027_NO.POLYMARKET", 0.015, 0.998),
    ("WILL_THE_IRANIAN_REGIME_FALL_BY_THE_END_OF_2026_NO.POLYMARKET", 0.015, 0.998),
    ("WILL_THE_US_INVADE_IRAN_BEFORE_2027_NO.POLYMARKET", 0.015, 0.998),
    ("CLARITY_ACT_SIGNED_INTO_LAW_IN_2026_NO.POLYMARKET", 0.015, 0.998),
    ("WILL_10_FED_RATE_CUTS_HAPPEN_IN_2026_NO.POLYMARKET", 0.015, 0.999),
    ("WILL_BITCOIN_REACH_90000_BY_DECEMBER_31_2_945A038A_NO.POLYMARKET", 0.015, 0.999),
    ("WILL_HYPERLIQUID_DIP_TO_12_BY_DECEMBER_31_6307C0FE_NO.POLYMARKET", 0.015, 0.999),
]


def log(msg):
    print(datetime.now(timezone.utc).isoformat(), msg, flush=True)


def api(method, path, body=None):
    # requests handles this host's egress proxy cleanly where urllib
    # gets truncated chunked responses; fall back to urllib if absent.
    try:
        import requests
    except ImportError:
        requests = None
    last_exc = None
    for attempt in range(5):
        try:
            if requests is not None:
                resp = requests.request(
                    method, API + path, json=body, timeout=60,
                    headers={"Authorization": "Bearer " + KEY})
                if resp.status_code >= 400:
                    raise urllib.error.HTTPError(
                        API + path, resp.status_code, resp.text[:200], None, None)
                return resp.json()
            req = urllib.request.Request(
                API + path,
                data=json.dumps(body).encode() if body is not None else None,
                headers={
                    "Authorization": "Bearer " + KEY,
                    "Content-Type": "application/json",
                    "Connection": "close",
                },
                method=method,
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.load(resp)
        except urllib.error.HTTPError:
            raise  # a real refusal: retrying will not change it
        except Exception as exc:  # truncated / dropped connection
            last_exc = exc
            time.sleep(1.5 * (attempt + 1))
    raise last_exc


def load_state():
    try:
        with open(STATE_PATH) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"seq": 1000, "spent": {}, "salvaged": []}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh)
    os.replace(tmp, STATE_PATH)


def equity_and_positions():
    account = api("GET", "/v1/account")
    equity = None
    for domain in account.get("domains", []):
        if domain.get("domain") == "cash_reserved":
            equity = float(domain["domain_equity"])
    if equity is None:
        equity = float(account["cash"])
    positions = {}
    for item in api("GET", "/v1/positions").get("items", []):
        positions[item["symbol"]] = item
    return equity, float(account["cash"]), positions


def place(state, side, symbol, qty, limit_price):
    state["seq"] += 1
    client_id = "mf1.%s.%d" % (COMMIT8, state["seq"])
    body = {
        "client_order_id": client_id,
        "symbol": symbol,
        "asset_class": "prediction",
        "side": side,
        "type": "limit",
        "qty": "%.2f" % qty,
        "limit_price": ("%.4f" % limit_price).rstrip("0").rstrip("."),
        "time_in_force": "gtc",
    }
    try:
        result = api("POST", "/v1/orders", body)
    except Exception as exc:  # refused orders simply do not count
        log("%s %s %s refused: %s" % (client_id, side, symbol, exc))
        return None
    order = result.get("order", result)
    log("%s %s %s qty %.2f @ %.4f status %s filled %s avg %s" % (
        client_id, side, symbol, qty, limit_price,
        order.get("status"), order.get("filled_qty"), order.get("avg_fill_price")))
    return order


def salvage(state, positions):
    """Sell any position whose mark collapsed: a flip in progress."""
    for symbol, pos in positions.items():
        if symbol in state["salvaged"]:
            continue
        mark = float(pos.get("mark_price") or 0)
        cost = float(pos.get("avg_cost") or 0)
        qty = float(pos.get("qty") or 0)
        if cost > 0.5 and 0 < mark < 0.5 * cost and qty >= 5:
            log("salvage %s mark %.4f cost %.4f qty %.2f" % (symbol, mark, cost, qty))
            if place(state, "sell", symbol, qty, max(mark * 0.9, 0.01)):
                state["salvaged"].append(symbol)


def deploy(state, equity, cash, positions):
    """Buy slices round-robin until every target weight is reached."""
    if datetime.now(timezone.utc) >= STOP_BUYING:
        log("past stop-buying time; holding for resolution")
        return 0
    if equity < 92000:
        # A cluster is flipping: stop adding theta risk and let the
        # salvage exit work instead of averaging into the tail.
        log("equity %.2f below drawdown guard; not deploying" % equity)
        return 0
    # Reconcile spent against actual filled cost each cycle: refused
    # or unfilled slices must not count toward the target weight.
    spent = {}
    for symbol, _weight, _cap in TARGETS:
        spent[symbol] = float(positions.get(symbol, {}).get("cost_basis") or 0)
    state["spent"] = spent
    placed = 0
    progress = True
    while progress and cash > SLICE_USD:
        progress = False
        for symbol, weight, cap in TARGETS:
            target_usd = weight * equity
            held = float(positions.get(symbol, {}).get("cost_basis") or 0)
            already = max(held, spent.get(symbol, 0.0))
            remaining = target_usd - already
            if remaining < SLICE_USD * 0.6 or cash <= SLICE_USD:
                continue
            notional = min(SLICE_USD, remaining, cash - 50)
            if notional < 20:
                continue
            order = place(state, "buy", symbol, notional / cap, cap)
            if order is None:
                # Refused (stale quote / closed): do not count it as
                # spent; the next cycle retries from actual fills.
                # Mark it done for this cycle to avoid hammering.
                spent[symbol] = target_usd
                time.sleep(1.0)
                continue
            spent[symbol] = already + notional
            cash -= notional
            placed += 1
            progress = True
            save_state(state)
            time.sleep(0.35)
    return placed


def main():
    state = load_state()
    log("revision-2 bot start commit8=%s seq=%d targets=%d total_weight=%.3f" % (
        COMMIT8, state["seq"], len(TARGETS), sum(t[1] for t in TARGETS)))
    while True:
        try:
            equity, cash, positions = equity_and_positions()
            log("equity %.2f cash %.2f positions %d" % (equity, cash, len(positions)))
            salvage(state, positions)
            placed = deploy(state, equity, cash, positions)
            log("cycle done placed=%d seq=%d" % (placed, state["seq"]))
            save_state(state)
        except Exception as exc:
            log("cycle error: %r" % (exc,))
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()
