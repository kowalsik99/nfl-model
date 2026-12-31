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
from parlays import counted, load_parlays, logged_picks, make, result
from run_week import DRAFT, LIST_A_HEAVIEST, LIST_A_MIN_CHANCE
from track import load_log

PAGE = Path(__file__).parent / "page"
STATS = {"receptions": "catches", "rec_yds": "receiving yards", "rush_yds": "rushing yards", "pass_yds": "passing yards", "td": "touchdowns"}


def say(bet, game=""):
    """Shorter names for a phone: catches, and team nicknames without the city."""
    for team in game.split(" at "):
        bet = bet.replace(team, team.split()[-1]) if team else bet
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


HEAD = '<div class="head"><span>Bet</span><span>FanDuel</span><span>Books</span><span>Model</span></div>'
KINDS = {"spreads": "Spread", "totals": "Total points", "h2h": "Moneyline"}


def percent(chance):
    return "-" if chance is None else f"{chance:.0%}"


def numbers(p):
    return f'<b>{money(p["price"])}</b><b>{percent(p["win"])}</b><b>{percent(p["model_win"])}</b>'


def facts(*pairs, extra=""):
    return f'<div class="facts{extra}">' + "".join(f"<div><span>{name}</span><b>{value}</b></div>" for name, value in pairs) + "</div>"


def single(p, notes, games):
    """One row. Tapping it opens the details."""
    kind = "Player prop" if p["player"] else ("Alternate " + KINDS[p["kind"]].lower() if p.get("alternate") else KINDS[p["kind"]])
    history = f"hit in {p['record'][0]} of {p['record'][1]} games" if p.get("record") else p.get("history") or ""
    history = history[:1].lower() + history[1:]
    where = f"<small>{escape(p['game'])}, {clock(p['kickoff'])}</small>" if games > 1 else ""
    return (f'<details class="item"><summary class="row"><span class="name">{say(p["bet"], p["game"])}</span>{numbers(p)}<small>{kind}, {escape(history)}</small>{where}</summary>'
            f'<div class="more">{facts(("Worst price to take", money(p["worst_price"])), ("Fair price", money(p["fair_price"])), ("Edge", f"{p['edge']:+.1%}"), extra=" x")}{chart(p)}'
            f'<p class="small"><b>Why:</b> {escape(p["why"])}. It needs to hit {implied(p["price"]):.0%} of the time to break even.</p>'
            f'<p class="small"><b>What could go wrong:</b> {escape(notes.get("risks", {}).get(p["bet"], p["risk"] + "."))}</p></div></details>')


def parlay(p):
    legs = "".join(f"<li>{say(leg['bet'], leg['game'])}<b>{money(leg['price'])}</b></li>" for leg in p["legs"])
    if not p["same_game"]:
        fit = f"FanDuel should pay about {money(p['price'])}, edge {p['edge']:+.1%}."
    elif p["link"] > 1.01:
        fit = f"These legs help each other: together they hit about {p['link'] - 1:.0%} more often than separate bets would. The single prices multiply to {money(p['price'])}, but FanDuel may offer less because it knows that too."
    else:
        fit = f"The single prices multiply to about {money(p['price'])}." + (" These legs work against each other a little." if p["link"] < 0.99 else " These legs have no clear effect on each other.")
    return (f'<article class="parlay"><h3>{p["name"]}</h3>{facts(("Chance to hit", percent(p["chance"])), ("Take it only at", money(p["worst_price"])), ("$10 wins at least", f"${10 * (to_decimal(p['worst_price']) - 1):.0f}"))}'
            f'<ul>{legs}</ul><p class="cap">Fair price {money(p["fair_price"])}. {fit}</p></article>')


def verdict(x):
    if x["listed"]:
        return '<span class="tag">Hot</span>' if x["pass"] is None else '<span class="tag">Best value</span>'
    return "Good enough, but a likelier line in this game was picked" if x["pass"] is None else f"Pass: {escape(x['pass'])}"


def line_row(x):
    return (f'<div class="item row"><span class="name">{say(x["bet"], x["game"])}</span>{numbers(x)}'
            f'<small>{escape(x["history"])}</small><small>{verdict(x)}</small></div>')


def game_lines(lines):
    """Every spread, total and moneyline, grouped by game, each with its verdict."""
    out, games = "", list(dict.fromkeys(x["game"] for x in lines))
    for game in games:
        mine = [x for x in lines if x["game"] == game and not x["alternate"]]
        others = sorted((x for x in lines if x["game"] == game and x["alternate"]), key=lambda x: (not x["listed"], x["pass"] is not None, x["kind"], -x["win"]))
        rows = ""
        for kind, label in KINDS.items():
            both = sorted((x for x in mine if x["kind"] == kind), key=lambda x: -x["win"])
            for x in both:
                rows += line_row(x)
        inside = f"{HEAD}{rows}"
        if others:
            good, bad = [x for x in others if x["listed"] or x["pass"] is None], [x for x in others if not x["listed"] and x["pass"]]
            rows = lambda group: HEAD + "".join(map(line_row, group))
            inside += (f'<div class="group"><h3>Alternate lines</h3><p class="lead">Only those the books put at {LIST_A_MIN_CHANCE:.0%} or better, no heavier than {LIST_A_HEAVIEST}. '
                       f'The likeliest spread and total make the hot list.</p>{rows(good) if good else ""}</div>')
            if bad:
                inside += f'<details class="group"><summary class="fold">Show the {len(bad)} alternates that failed</summary>{rows(bad)}</details>'
        title = f"{escape(game)}, {clock(mine[0]['kickoff'])}"
        out += f'<div class="group"><h3>{title}</h3>{inside}</div>' if len(games) == 1 else f'<details class="item"><summary class="row"><h3 style="grid-column:1/5">{title}</h3></summary>{inside}</details>'
    return out


def record(picks, parlays):
    rows = []
    for name, group in (("Hot singles", [p for p in picks if "A" in p["list"]]), ("Best value", [p for p in picks if "B" in p["list"]])):
        won, lost = (sum(p["result"] == r for p in group) for r in ("win", "loss"))
        units = sum(float(p["units"] or 0) for p in group)
        rows.append((name, f"{won}-{lost}", f"{units:+.1f} units" if won + lost else "none yet", sum(p["result"] == "" for p in group)))
    states = [result(p, picks) for p in parlays]
    rows.append(("Hot parlays", f"{states.count('hit')}-{states.count('miss')}", "not tracked", states.count("waiting")))
    body = "".join(f"<tr>{''.join(f'<td>{c}</td>' for c in r)}</tr>" for r in rows)
    known = sum(p["closing_edge"] != "" for p in picks)
    return (f"<table><thead><tr><th>List</th><th>Won-lost</th><th>Profit</th><th>Waiting</th></tr></thead><tbody>{body}</tbody></table>"
            f'<p class="cap">{known} of the 100 picks with a closing price needed before this record means much.</p>')


def build(picks, notes, log, parlay_log, lines=(), checked=0):
    hot = [p for p in picks if "A" in p["list"]]
    value = [p for p in picks if p["list"] == "B"]
    games = len({p["game"] for p in picks})
    made = make(picks)
    pulled, first = min((p["price_time"] for p in picks), default=""), min((p["kickoff"] for p in picks), default="")
    newest = max((p["price_time"] for p in picks), default="")
    status = (f'<p id="age" data-pulled="{pulled}" data-kickoff="{first}">FanDuel prices pulled {clock(pulled)}{"" if clock(newest) == clock(pulled) else f" to {clock(newest, day=False)}"}. Check the app before you bet.</p>' if picks else "")
    cost = sum(p["edge"] for p in hot) / len(hot) if hot else 0
    nothing = '<p class="lead">None this week. Nothing passed.</p>'
    table = lambda group: HEAD + "".join(single(p, notes, games) for p in group) if group else nothing
    passed = sum(x["listed"] for x in lines)
    tabs = [("bets", "Bets"), ("parlays", "Parlays"), ("lines", "Game lines"), ("news", "News"), ("record", "Record")]
    links = "".join(f'<a href="#{i}">{name}</a>' for i, name in tabs)
    news = "".join(f"<li>{escape(n)}</li>" for n in notes.get("news", []))
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Hot NFL bets</title>
<meta name="claude:search" content="A weekly page of NFL bets picked by their chance of hitting, in tabs: hot single bets, hot parlays, every spread, total and moneyline checked, news, and a running win-loss record. Each bet shows the FanDuel price and two win chances, and opens for a season chart and the worst price to accept. Blue and orange sports report look.">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Outfit:wght@600&display=swap">
<style>{(PAGE / "style.css").read_text()}</style></head><body>
<header><div class="in"><h1>{escape(notes["headline"])}</h1>{status}</div></header>
<nav class="tabs" aria-label="Sections"><div class="in">{links}</div></nav>
<main><div class="in">
<section id="bets"><h2>Hot single bets</h2><p class="lead">Likeliest first. Books is the chance other sportsbooks' prices imply. Model is my own stats model. Tap a bet for the details.</p><div class="group">{table(hot)}</div>
<div class="group"><h2>Best value</h2><p class="lead">Less likely to hit, but FanDuel pays more than the bet looks worth.</p><div class="group">{table(value)}</div></div></section>
<section id="parlays"><h2>Hot parlays</h2><p class="lead">Built only from the bets on this page.{" FanDuel sets its own price for same-game parlays and I can't see it, so compare it with the price limit on each one." if any(p["same_game"] for p in made) else ""}</p>{"".join(map(parlay, made)) or nothing}</section>
<section id="lines"><h2>Spreads, totals and moneylines</h2><p class="lead">{checked} checked, {passed or "none"} made a list. Standard spreads and totals are set close to a coin flip, so it is usually an alternate line that reaches the {LIST_A_MIN_CHANCE:.0%} a hot bet needs.</p>{game_lines(lines)}</section>
<section id="news"><h2>News check</h2><ul class="news">{news or "<li>Nothing noted.</li>"}</ul></section>
<section id="record"><h2>The record so far</h2><p class="lead">This method is not proven yet. {f"The hot singles are priced {abs(cost):.1%} {'worse' if cost < 0 else 'better'} than fair on average, so {'they could win more often than they lose and still lose a little money.' if cost < 0 else 'they should come out slightly ahead if the estimates hold.'}" if hot else ""} Every pick is logged before kickoff.</p>{record(log, parlay_log)}</section>
</div></main>
<script>{{const links=[...document.querySelectorAll('.tabs a')],parts=[...document.querySelectorAll('section')];document.body.classList.add('js');
const show=()=>{{const id=parts.some(s=>'#'+s.id===location.hash)?location.hash:'#bets';for(const s of parts)s.hidden='#'+s.id!==id;
for(const a of links)a.hash===id?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current')}};
for(const a of links)a.addEventListener('click',()=>scrollTo(0,0));addEventListener('hashchange',show);show();
const e=document.getElementById('age');if(e){{const base=e.textContent,tell=()=>{{const now=Date.now(),h=Math.floor((now-new Date(e.dataset.pulled))/36e5);
e.textContent=now>new Date(e.dataset.kickoff)?'The first of these games has started, so these prices are gone.':h>=1?base.replace('. Check',', up to '+h+(h>1?' hours':' hour')+' ago. These may have changed, so check'):base}};tell();setInterval(tell,6e4)}}}}</script>
</body></html>
"""


if __name__ == "__main__":
    draft = json.loads(DRAFT.read_text())
    text = build(logged_picks(), json.loads((PAGE / "notes.json").read_text()), load_log(), counted(load_parlays()), draft["lines"], draft["lines_checked"])
    (PAGE / "index.html").write_text(text)
    print(f"Saved page/index.html ({len(text) // 1024} KB)")
