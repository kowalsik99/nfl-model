"""Hot parlays, built only from this week's logged single picks. Rules are in RULES.md.

Run:  python parlays.py       (shows them; run_week.py must have run first)
      python parlays.py log   (logs them; do this after `python track.py log`)

FanDuel sets its own price for same-game parlays and the odds feed does not carry it. The price here is
the single prices multiplied together, so it is an estimate. That is why only hits and misses are tracked.
"""
import csv
import json
import sys
from datetime import datetime, timezone
from itertools import combinations
from math import prod
from pathlib import Path

from odds_math import price_for_edge, to_american, to_decimal, worst_price
from run_week import DRAFT, hit_chance
from track import load_log

LOG = Path(__file__).parent / "data" / "parlays.csv"
FIELDS = ["logged_at", "name", "kickoff", "legs", "chance", "price", "fair_price", "worst_price", "same_game"]
MAX_COST_PER_LEG = 0.025  # a two-leg parlay may be up to 5% overpriced, a three-leg up to 7.5%
TOP = 8                   # only look at the eight likeliest singles
JOIN = " + "


def topic(p):
    return p["game"], p["player"] or ("total" if p["kind"] == "totals" else "side")


def combine(name, legs):
    """Chance and price for all legs hitting, treating them as unrelated (checked in RULES.md)."""
    chance, decimal = prod(p["win"] for p in legs), prod(to_decimal(p["price"]) for p in legs)
    return {"name": name, "legs": legs, "chance": chance, "price": to_american(decimal), "edge": chance * decimal - 1,
            "fair_price": price_for_edge(chance, 1 - chance), "worst_price": worst_price(chance, 1 - chance, -MAX_COST_PER_LEG * len(legs)),
            "same_game": len({p["game"] for p in legs}) < len(legs), "kickoff": min(p["kickoff"] for p in legs)}


def likeliest(o):
    return prod(hit_chance(p) for p in o["legs"])


def best(name, choices, size, always=(), score=likeliest):
    """The top combination that is not too overpriced. Legs from different games win out when there are any."""
    options = [combine(name, list(always) + list(c)) for c in combinations(choices, size)
               if len({topic(p) for p in (*always, *c)}) == size + len(always)]
    options = [o for o in options if o["edge"] >= -MAX_COST_PER_LEG * len(o["legs"])]
    options = [o for o in options if not o["same_game"]] or options
    return max(options, key=score, default=None)


def make(picks):
    likely = sorted((p for p in picks if "A" in p["list"]), key=lambda p: -hit_chance(p))[:TOP]
    value = [p for p in picks if p["list"] == "B" and p["price"] > 0 and p["model_win"] is not None]
    found = [best("Two-leg", likely, 2), best("Three-leg", likely, 3)]
    if value:
        found.append(best("Long shot", likely, 2, always=[max(value, key=lambda p: p["edge"])], score=lambda o: o["edge"]))
    return [f for f in found if f]


def load_parlays(path=LOG):
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def log(parlays, picks, now=None, path=LOG):
    """Add parlays. Every leg must already be a logged pick, so the pick log's rules on time and price apply."""
    now, saved, messages = now or datetime.now(timezone.utc), load_parlays(path), []
    known, have = {(p["game"], p["bet"]) for p in picks}, {(p["kickoff"], p["legs"]) for p in saved}
    for p in parlays:
        legs = JOIN.join(leg["bet"] for leg in p["legs"])
        if datetime.fromisoformat(p["kickoff"]) <= now:
            messages.append(f"NOT logged, a game already started: {legs}")
        elif any((leg["game"], leg["bet"]) not in known for leg in p["legs"]):
            messages.append(f"NOT logged, a leg is not a logged pick: {legs}")
        elif (p["kickoff"], legs) in have:
            messages.append(f"Already logged: {legs}")
        else:
            saved.append({k: p[k] for k in FIELDS if k in p} | {"legs": legs, "logged_at": now.replace(microsecond=0).isoformat()})
            messages.append(f"Logged: {legs}")
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        writer.writerows(saved)
    return messages


def result(parlay, picks):
    """hit, miss or waiting, read from the single picks. A void or pushed leg drops out, as FanDuel does."""
    legs = parlay["legs"].split(JOIN)
    first = datetime.fromisoformat(parlay["kickoff"])
    found = [p["result"] for p in picks if p["bet"] in legs and 0 <= (datetime.fromisoformat(p["kickoff"]) - first).days < 6]
    if "loss" in found:
        return "miss"
    if len(found) < len(legs) or "" in found:
        return "waiting"
    return "hit" if "win" in found else "void"


def logged_picks():
    """This week's picks, without any that were skipped or refused when logging."""
    known = {(p["event"], p["bet"]) for p in load_log()}
    return [p for p in json.loads(DRAFT.read_text())["picks"] if (p["event"], p["bet"]) in known]


if __name__ == "__main__":
    made = make(logged_picks())
    for p in made:
        print(f"{p['name']}: {JOIN.join(leg['bet'] for leg in p['legs'])}\n  chance {p['chance']:.0%}, about {p['price']:+d}, "
              f"fair {p['fair_price']:+d}, worst {p['worst_price']:+d}, edge {p['edge']:+.1%}, same game {p['same_game']}")
    if "log" in sys.argv:
        print("\n".join(log(made, load_log())))
