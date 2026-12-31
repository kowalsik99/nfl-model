"""Build the web page from this week's picks. Claude then publishes page/index.html.

Run:  python make_page.py      (after run_week.py, `track.py log` and `parlays.py log`)

page/notes.json is written by hand each week: the headline, the news check, and any risk worth naming for a bet.
"""
import json
from datetime import datetime
from html import escape
from pathlib import Path

from compare_prices import EASTERN, money
from odds_math import implied, to_decimal
from parlays import load_parlays, logged_picks, make, result
from run_week import LIST_A_MIN_CHANCE
from track import load_log

PAGE = Path(__file__).parent / "page"
STATS = {"receptions": "catches", "rec_yds": "receiving yards", "rush_yds": "rushing yards", "pass_yds": "passing yards", "td": "touchdowns"}


def say(bet):
    return escape(bet.replace("receptions", "catches"))


def clock(moment, day=True):
    """Kickoffs in the odds feed run a minute late, so times are shown to the nearest 5 minutes below."""
    t = datetime.fromisoformat(moment).astimezone(EASTERN)
    t = t.replace(minute=t.minute - t.minute % 5)
    return t.strftime("%a %b %-d, %-I:%M %p ET" if day else "%-I:%M %p ET")


def chart(p):
    """One bar per game this season. Orange bars are games where this bet would have hit."""
    if not p.get("season"):
        return ""
    top = max(max(v for _, v in p["season"]), p["line"]) * 1.05
    # the bars use 82% of the height, leaving room for the numbers above them
    bars = "".join(f'<div class="col{" hit" if (v > p["line"]) == (p["side"] == 0) else ""}"><b>{v:g}</b><div class="bar" style="height:{82 * v / top:.1f}%"></div></div>'
                   for _, v in p["season"])
    weeks = "".join(f"<span>{w}</span>" for w, _ in p["season"])
    hits, games = p["record"]
    long = " long" if top >= 100 else ""
    return (f'<div><div class="chart{long}" role="img" aria-label="Hit in {hits} of {games} games this season">{bars}<div class="mark" style="bottom:{82 * p["line"] / top:.1f}%"></div></div>'
            f'<div class="weeks">{weeks}</div><p class="cap">{STATS[p["kind"]].capitalize()} by week. Orange games would have hit: <b>{hits} of {games}</b>. The dashed line is {p["line"]:g}.</p></div>')


def chances(p):
    rows = [("Other books", p["win"])] + ([("My stats model", p["model_win"])] if p["model_win"] is not None else []) + [("Needed to break even", implied(p["price"]))]
    return '<div class="odds">' + "".join(f'<span>{n}</span><div class="track"><i style="width:{v:.1%}"></i></div><b>{v:.0%}</b>' for n, v in rows) + "</div>"


def details(p, notes):
    return (f'<p class="small"><b>Worst price to take:</b> {money(p["worst_price"])}. Fair price {money(p["fair_price"])}, edge {p["edge"]:+.1%}.</p>'
            f'<p class="small"><b>Why:</b> {escape(p["why"])}.</p><p class="small"><b>What could go wrong:</b> {escape(notes.get("risks", {}).get(p["bet"], p["risk"] + "."))}</p>')


def single(p, notes, games):
    where = f'<p class="cap">{escape(p["game"])}, {clock(p["kickoff"])}</p>' if games > 1 else ""
    return (f'<article class="bet"><div class="top"><h3>{say(p["bet"])}</h3><span class="big price">{money(p["price"])}</span></div>{where}'
            f'{chances(p)}{chart(p)}{details(p, notes)}</article>')


def wide(p, notes):
    """Chart on one side and details on the other, for a bet that has the row to itself."""
    return (f'<div class="hero">{chart(p)}<div class="bet" style="border:0;padding:0"><div class="top"><h3>{say(p["bet"])}</h3>'
            f'<span class="big price">{money(p["price"])}</span></div>{chances(p)}{details(p, notes)}</div></div>')


def parlay(p):
    legs = "".join(f"<li>{say(leg['bet'])}<span>{money(leg['price'])}</span></li>" for leg in p["legs"])
    return (f'<article class="bet"><h3>{p["name"]}</h3><div><span class="big pct">{p["chance"]:.0%}</span> chance to hit</div><ul class="legs">{legs}</ul>'
            f'<p class="small"><b>Take it only at {money(p["worst_price"])} or better.</b> {"Multiplying the single prices gives about" if p["same_game"] else "FanDuel should pay about"} {money(p["price"])}, '
            f'so $10 would win about ${10 * (to_decimal(p["price"]) - 1):.0f}. Fair price {money(p["fair_price"])}, edge {p["edge"]:+.1%}.</p></article>')


def record(picks, parlays):
    rows = []
    for name, group in (("Hot singles", [p for p in picks if "A" in p["list"]]), ("Best value", [p for p in picks if "B" in p["list"]])):
        won, lost = (sum(p["result"] == r for p in group) for r in ("win", "loss"))
        units = sum(float(p["units"] or 0) for p in group)
        rows.append((name, f"{won}-{lost}", f"{units:+.1f} units" if won + lost else "none yet", sum(p["result"] == "" for p in group)))
    states = [result(p, picks) for p in parlays]
    rows.append(("Hot parlays", f"{states.count('hit')}-{states.count('miss')}", "hits only, no price" if parlays else "none yet", states.count("waiting")))
    body = "".join(f"<tr>{''.join(f'<td>{c}</td>' for c in r)}</tr>" for r in rows)
    known = sum(p["closing_edge"] != "" for p in picks)
    return (f"<table><thead><tr><th>List</th><th>Won-lost</th><th>Profit</th><th>Waiting</th></tr></thead><tbody>{body}</tbody></table>"
            f'<p class="cap">{known} of the 100 picks with a closing price needed before this record means much.</p>')


def build(picks, notes, log, parlay_log):
    hot = [p for p in picks if "A" in p["list"]]
    value = [p for p in picks if p["list"] == "B"]
    games = len({p["game"] for p in picks})
    made = make(picks)
    pulled, first = min((p["price_time"] for p in picks), default=""), min((p["kickoff"] for p in picks), default="")
    status = (f'<p class="when" id="age" data-pulled="{pulled}" data-kickoff="{first}">FanDuel prices pulled {clock(pulled)}. Check the app before you bet.</p>' if picks else "")
    hero = wide(hot[0], notes) if hot else ""
    rest = "".join(single(p, notes, games) for p in hot[1:])
    cost = sum(p["edge"] for p in hot) / len(hot) if hot else 0
    nothing = '<p class="lead">None this week. Nothing passed.</p>'
    news = "".join(f"<li>{escape(n)}</li>" for n in notes.get("news", []))
    same = any(p["same_game"] for p in made)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Hot NFL bets</title>
<meta name="claude:search" content="A weekly page of NFL bets picked by their chance of hitting. It lists hot single bets, hot parlays and a best value bet, each with the FanDuel price, win chance, a chart of the season game by game, and the worst price to accept, plus a running win-loss record. Blue and orange sports report look.">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Outfit:wght@600&display=swap">
<style>{(PAGE / "style.css").read_text()}</style></head><body>
<header class="band sky"><div class="in"><h1>{escape(notes["headline"])}</h1>{status}{hero}</div></header>
<section class="band"><div class="in"><h2>Hot single bets</h2><p class="lead">Other sportsbooks, my stats model and the player's own season all say {LIST_A_MIN_CHANCE:.0%} or better.{" Ranked likeliest first, starting with the one above." if hot else ""}</p>{f'<div class="bets{" three" if len(hot) == 4 else ""}">{rest}</div>' if rest else "" if hot else nothing}</div></section>
<section class="band deep"><div class="in"><h2>Hot parlays</h2><p class="lead">Built only from the picks on this page.{" FanDuel sets its own price for same-game parlays and I can't see it, so compare it with the price limit on each one." if same else ""}</p>{f'<div class="bets three">{"".join(map(parlay, made))}</div>' if made else nothing}</div></section>
<section class="band"><div class="in"><h2>Best value</h2><p class="lead">Less likely to hit, but FanDuel pays more than the bet looks worth.</p>{wide(value[0], notes) if len(value) == 1 else f'<div class="bets">{"".join(single(p, notes, games) for p in value)}</div>' if value else nothing}</div></section>
<section class="band sky"><div class="in"><h2>The record so far</h2><p>This method is not proven yet. {f"The hot singles are priced {abs(cost):.1%} {'worse' if cost < 0 else 'better'} than fair on average, so {'they could win more often than they lose and still lose a little money.' if cost < 0 else 'they should come out slightly ahead if the estimates hold.'}" if hot else ""} Every pick is logged before kickoff.</p>{record(log, parlay_log)}</div></section>
{f'<section class="band"><div class="in"><h2>News check</h2><ul>{news}</ul></div></section>' if news else ""}
<script>{{const e=document.getElementById('age');if(e){{const base=e.textContent,tell=()=>{{const now=Date.now(),h=Math.floor((now-new Date(e.dataset.pulled))/36e5);
e.textContent=now>new Date(e.dataset.kickoff)?'The first of these games has started, so these prices are gone.':h>=1?base.replace('. Check',', '+h+(h>1?' hours':' hour')+' ago. These may have changed, so check'):base}};tell();setInterval(tell,6e4)}}}}</script>
</body></html>
"""


if __name__ == "__main__":
    text = build(logged_picks(), json.loads((PAGE / "notes.json").read_text()), load_log(), load_parlays())
    (PAGE / "index.html").write_text(text)
    print(f"Saved page/index.html ({len(text) // 1024} KB)")
