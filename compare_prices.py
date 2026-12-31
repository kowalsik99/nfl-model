"""Compare FanDuel with a fair price built from the sharpest books.

Run:  python compare_prices.py            (uses the latest saved pull, costs nothing)
      python compare_prices.py --no-model (sharp books only)

How the fair price is made:
1. Take each sharp book's two-sided price and remove its vig.
2. Spreads and totals: turn each book's line and price into the expected margin (or total) it
   implies, using the key-number table. This lets a -2.5 and a -3.5 be compared properly.
3. Average the sharp books using the weights below. FanDuel is never part of its own fair price.
4. Nudge that average toward the game model, only by the weight the model earned on past games.
5. Work out what FanDuel's exact line and price is worth against the result.
A bet must also beat Pinnacle's price alone, so the model can never create a bet by itself.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from key_numbers import center_from_price, chances
from odds_math import edge, hold, implied, no_vig_power, price_for_edge, worst_price
from pull_odds import age_hours, load_pull, saved_pulls

# ---- Rules, set on 2026-12-30 before looking at any results ----
MIN_EDGE = 0.02        # flag a bet only if it should earn at least 2% of the stake
WORST_PRICE_EDGE = 0.01  # the "worst price to take" still leaves a 1% edge
TOO_GOOD = 0.06        # above this, suspect news or a wrong line before believing it
MAX_BOOK_AGE_MIN = 15  # ignore a book whose price was older than this when pulled
OLD_AFTER_HOURS = 1    # after this, prices are labelled OLD
MAX_HOLD = 0.08        # ignore a book with a cut this large: its price says little

# Weights are a judgment call, not something tested: free past prices by book do not exist.
# Pinnacle takes the biggest bets. Betfair and Matchbook are exchanges with almost no vig.
# BetOnline and LowVig are run together, so they count as one book split in two.
SHARP = {"pinnacle": 4.0, "betfair_ex_eu": 2.0, "matchbook": 2.0, "betonlineag": 0.5, "lowvig": 0.5}

EASTERN = ZoneInfo("America/New_York")


def parse(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def eastern(moment):
    return moment.astimezone(EASTERN).strftime("%a %b %-d, %-I:%M %p ET")


def money(price):
    return f"+{price}" if price > 0 else str(price)


def read_market(book, kind, game, pulled):
    """One book's two-sided price as (line, first side price, second side price), or None.

    First side is the home team or Over. `line` is what the home margin or the total must beat.
    """
    market = next((m for m in book["markets"] if m["key"] == kind), None)
    if not market or (pulled - parse(market["last_update"])).total_seconds() > MAX_BOOK_AGE_MIN * 60:
        return None
    sides = {o["name"]: o for o in market["outcomes"]}
    names = ("Over", "Under") if kind == "totals" else (game["home_team"], game["away_team"])
    if any(n not in sides for n in names):
        return None
    first, second = sides[names[0]], sides[names[1]]
    line = 0.0
    if kind == "spreads":
        if first["point"] != -second["point"]:
            return None
        line = -first["point"]
    elif kind == "totals":
        if first["point"] != second["point"]:
            return None
        line = first["point"]
    return line, first["price"], second["price"], market["last_update"]


def fair_view(book, kind, game, pulled):
    """What one sharp book thinks: a win chance (moneyline) or an expected margin/total."""
    quote = read_market(book, kind, game, pulled)
    if quote is None:
        return None
    line, first, second, _ = quote
    lay = read_market(book, "h2h_lay", game, pulled) if kind == "h2h" else None
    if lay:  # exchange: the fair price sits between the back price and the lay price
        back_chance, lay_chance = implied(first), implied(lay[1])
        return (back_chance + lay_chance) / 2 if abs(back_chance - lay_chance) < 0.03 else None
    if hold([first, second]) > MAX_HOLD:
        return None
    chance = no_vig_power([first, second])[0]
    return chance if kind == "h2h" else center_from_price(line, chance, SHAPE[kind])


SHAPE = {"spreads": "spread", "totals": "total"}


KINDS_SHORT = {"spreads": "spread", "totals": "total", "h2h": "moneyline"}


def line_name(kind, side, line, game):
    """The bet as FanDuel shows it. `line` is what the home margin or the total must beat."""
    if kind == "totals":
        return f"{('Over', 'Under')[side]} {line:g}"
    team = game["home_team"] if side == 0 else game["away_team"]
    points = -line if side == 0 else line
    return f"{team} moneyline" if kind == "h2h" else f"{team} {points:+g}".replace("+0", "PK")


def outcome_chances(view, line, kind):
    """(first side wins, push, second side wins) at FanDuel's line."""
    return (view, 0.0, 1 - view) if kind == "h2h" else chances(view, line, SHAPE[kind])


def nudge(fair, kind, model):
    """Move the sharp books' number toward the model by the weight the model earned."""
    if model is None:
        return fair
    if kind == "h2h":  # work in points: win chance -> expected margin -> nudge -> win chance
        margin = center_from_price(0, fair, "spread")
        above, _, below = chances(margin + model["weight_spread"] * (model["spread"] - margin), 0, "spread")
        return above / (above + below)
    name = SHAPE[kind]
    return fair + model[f"weight_{name}"] * (model[name] - fair)


def compare(pull, models=None):
    """models: {(home, away): {"spread", "total", "weight_spread", "weight_total"}} or None."""
    pulled = parse(pull["pulled_at"])
    bets = []
    for game in pull["games"]:
        kickoff = parse(game["commence_time"])
        books = {b["key"]: b for b in game["bookmakers"]}
        if kickoff <= pulled or "fanduel" not in books:
            continue
        for kind in ("spreads", "totals", "h2h"):
            offer = read_market(books["fanduel"], kind, game, pulled)
            if offer is None:
                continue
            line, first_price, second_price, updated = offer
            views = {k: fair_view(books[k], kind, game, pulled) for k in SHARP if k in books}
            views = {k: v for k, v in views.items() if v is not None}
            if not views:
                continue
            total_weight = sum(SHARP[k] for k in views)
            fair = sum(SHARP[k] * v for k, v in views.items()) / total_weight
            fair = nudge(fair, kind, (models or {}).get((game["home_team"], game["away_team"])))
            above, push, below = outcome_chances(fair, line, kind)
            for side, win, lose, price in ((0, above, below, first_price), (1, below, above, second_price)):
                each = {}
                for k, v in views.items():
                    a, _, b = outcome_chances(v, line, kind)
                    each[k] = edge(a, b, price) if side == 0 else edge(b, a, price)
                name = line_name(kind, side, line, game)
                bets.append({
                    "game": f"{game['away_team']} at {game['home_team']}", "kickoff": kickoff,
                    "event": game.get("id"), "home": game["home_team"], "away": game["away_team"],
                    "side": side, "line": line, "kind": kind, "bet": name, "price": price, "win": win, "push": push,
                    "fair_price": price_for_edge(win, lose), "edge": edge(win, lose, price),
                    "worst_price": worst_price(win, lose, WORST_PRICE_EDGE),
                    "edge_by_book": each, "sharp_books": len(views), "price_time": parse(updated),
                })
    return bets


def is_flagged(bet):
    """Good enough against the average AND against Pinnacle alone, with at least two sharp books."""
    return (bet["edge"] >= MIN_EDGE and bet["sharp_books"] >= 2
            and bet["edge_by_book"].get("pinnacle", -1) > 0)


def report(pull, bets, warnings=None):
    """warnings: {game: [text]} plus general ones under the key None."""
    warnings = warnings or {}
    pulled = parse(pull["pulled_at"])
    hours = age_hours(pull["pulled_at"])
    flagged = sorted((b for b in bets if is_flagged(b)), key=lambda b: -b["edge"])
    out = [f"# FanDuel price check", "", f"Prices pulled {eastern(pulled)}. Credits left: {pull['credits_left']}."]
    if hours > OLD_AFTER_HOURS:
        out.append(f"**OLD PRICES: pulled {hours:.0f} hours ago. Do not treat these as current.**")
    average = sum(b["edge"] for b in bets) / len(bets)
    out += ["", f"Checked {len(bets)} FanDuel bets in {len({b['game'] for b in bets})} games. "
            f"Average edge {average:+.1%}. Better than fair: {sum(b['edge'] > 0 for b in bets)}. "
            f"Flagged at {MIN_EDGE:.0%} or more: {len(flagged)}.", ""]
    if not flagged:
        out += ["## No good bets right now", ""]
    for b in flagged:
        out += [f"## {b['bet']} ({money(b['price'])})", f"{b['game']}, {eastern(b['kickoff'])}", "",
                f"- Fair price: {money(b['fair_price'])}",
                f"- Win chance: {b['win']:.1%}" + (f" (push {b['push']:.1%})" if b["push"] > 0.001 else ""),
                f"- Edge: {b['edge']:+.1%}",
                f"- Worst price to take: {money(b['worst_price'])}",
                "- Edge against each sharp book: " + ", ".join(f"{k} {v:+.1%}" for k, v in b["edge_by_book"].items()),
                f"- FanDuel price as of {eastern(b['price_time'])}"]
        if b["edge"] >= TOO_GOOD:
            out.append("- WARNING: this looks too good. Check for injury news or a stale line first.")
        out += [f"- Note: {text}" for text in warnings.get(b["game"], [])]
        out.append("")
    close = sorted((b for b in bets if not is_flagged(b)), key=lambda b: -b["edge"])[:5]
    out += ["## Closest misses (not bets)", ""]
    out += [f"- {b['bet']} ({money(b['price'])}), fair {money(b['fair_price'])}, edge {b['edge']:+.1%}: {b['game']}"
            for b in close]
    if warnings.get(None):
        out += ["", "## Notes and anything not confirmed", ""] + [f"- {text}" for text in warnings[None]]
    return "\n".join(out) + "\n"


def model_inputs():
    """This week's model numbers and warnings, ready for compare() and report()."""
    from nfl_data import refresh_if_old
    from predict_week import predict_this_week

    refresh_if_old()
    week = predict_this_week()
    models, warnings = {}, {None: [text for _, text in week["problems"]]}
    for kind, weight in week["weights"].items():
        warnings[None].append(f"Model weight for {kind}s right now: {weight:.0%}")
    for g in week["games"].iter_rows(named=True):
        models[(g["home"], g["away"])] = {"spread": g["model_spread"], "total": g["model_total"],
                                          "weight_spread": week["weights"]["spread"],
                                          "weight_total": week["weights"]["total"]}
        texts = [text for team, text in week["problems"] if team in (g["home_team"], g["away_team"])]
        warnings[f"{g['away']} at {g['home']}"] = texts + [f"Forecast: {g['conditions']}"]
    return models, warnings


if __name__ == "__main__":
    path = saved_pulls()[-1]
    pull = load_pull(path)
    models, warnings = (None, None) if "--no-model" in sys.argv else model_inputs()
    if models is not None:
        listed = {(g["home_team"], g["away_team"]) for g in pull["games"]}
        absent = listed - set(models)
        if absent:
            warnings[None].append(f"No model number for {len(absent)} games, so those use the sharp books only.")
    text = report(pull, compare(pull, models), warnings)
    folder = Path(__file__).parent / "reports"
    folder.mkdir(exist_ok=True)
    (folder / f"prices_{path.name.split('.')[0]}.md").write_text(text)
    print(text)
