#!/usr/bin/env python3
"""Pick five Bloomberg stories a day from the QuanwenRSS feeds and render the static site.

Only the headline, the one-paragraph summary, byline, section, time and link are kept.
The feeds also carry each article's full text; that is used only to estimate reading
time and is never written to disk or published.

    python scripts/update.py                # fetch feeds, pick today's five, render site
    python scripts/update.py --render-only  # re-render the site from saved picks
"""
import argparse
import datetime as dt
import email.utils
import html
import json
import math
import pathlib
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

FEEDS = [
    "https://feed.quanwenrss.com/feed/bloomberg-latest.xml",
    "https://feed.quanwenrss.com/feed/bloomberg-technology-ai.xml",
]
COUNT = 5
TZ = ZoneInfo("Europe/Rome")
WINDOW = dt.timedelta(hours=26)     # how far back today's candidates may go
NO_REPEAT_DAYS = 7                  # don't re-feature a story picked this recently
SUMMARY_MAX = 240                   # characters: a teaser, not the article

ROOT = pathlib.Path(__file__).resolve().parent.parent
PICKS_DIR = ROOT / "data" / "picks"
SITE_DIR = ROOT / "docs"

NS_CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
NS_CREATOR = "{http://purl.org/dc/elements/1.1/}creator"

SECTION_OF = {
    "markets": "Markets", "crypto": "Markets",
    "economics": "Economics",
    "technology": "Technology",
    "industries": "Business", "business": "Business", "bbiz": "Business",
    "small business": "Business", "businessweek": "Business",
    "finance": "Finance", "personal finance": "Finance", "wealth": "Finance", "money": "Finance",
    "bpol": "Politics", "politics": "Politics", "politics & policy": "Politics", "world": "Politics",
    "bview": "Opinion", "view": "Opinion", "editorial board": "Opinion", "opinion": "Opinion",
    "green": "Climate",
    "pursuits": "Life", "equality": "Work", "work-shift": "Work",
}

EN_WORDS = set("the of to in and for on with as is its at by from an that are be has after".split())
ES_WORDS = set("de la el los las del en para con que por una un y se su al es más como".split())
STOP = EN_WORDS | set("a s it this will says new us".split())


# ---------------------------------------------------------------- feeds

def fetch(url, tries=3):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; DailyFive/1.0)",
        "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.8",
    })
    err = None
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                return resp.read()
        except Exception as e:  # network hiccup or rate limit: back off and retry
            err = e
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"could not fetch {url}: {err}")


def plain(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def shorten(text, limit):
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:—-")
    return cut + "…"


def is_english(text):
    words = re.findall(r"[a-záéíóúñü]+", text.lower())
    return sum(w in EN_WORDS for w in words) >= sum(w in ES_WORDS for w in words)


def section_for(link, cats):
    if "/opinion/" in link:
        return "Opinion"
    for c in cats:
        if c in SECTION_OF:
            return SECTION_OF[c]
    return "News"


def parse(xml_bytes):
    root = ET.fromstring(xml_bytes)
    for it in root.iterfind("./channel/item"):
        link = (it.findtext("link") or "").strip().split("?")[0]
        title = plain(it.findtext("title"))
        published = it.findtext("pubDate")
        if not (link.startswith("https://www.bloomberg.com/") and title and published):
            continue
        cats = [c.text.strip().lower() for c in it.findall("category") if c.text]
        summary = plain(it.findtext("description"))
        words = len(plain(it.findtext(NS_CONTENT)).split())  # full text: counted, never kept
        yield {
            "title": title,
            "url": link,
            "summary": shorten(summary, SUMMARY_MAX),
            "author": plain(it.findtext(NS_CREATOR)),
            "section": section_for(link, cats),
            "published": email.utils.parsedate_to_datetime(published).astimezone(TZ).isoformat(),
            "minutes": max(1, math.ceil(words / 230)),
            "_words": words,
        }


# ---------------------------------------------------------------- picking

def tokens(title):
    return set(re.findall(r"[a-z0-9]+", title.lower())) - STOP


def same_story(a, b):
    ta, tb = tokens(a), tokens(b)
    return len(ta & tb) / max(1, len(ta | tb)) >= 0.5


def recent_picks(today):
    seen = []
    for d in range(1, NO_REPEAT_DAYS + 1):
        path = PICKS_DIR / f"{today - dt.timedelta(days=d)}.json"
        if path.exists():
            seen += json.loads(path.read_text())["articles"]
    return seen


def choose(items, now, today):
    seen = recent_picks(today)
    pool = []
    for it in sorted(items, key=lambda x: x["_words"], reverse=True):
        if not is_english(it["title"] + " " + it["summary"]):
            continue
        if any(it["url"] == s["url"] or same_story(it["title"], s["title"]) for s in seen + pool):
            continue
        pool.append(it)

    fresh = [it for it in pool if now - dt.datetime.fromisoformat(it["published"]) <= WINDOW]
    if len(fresh) >= COUNT:
        pool = fresh

    # One story per section first (longest piece wins), so the five cover different ground.
    picks, used = [], set()
    for it in pool:
        if it["section"] not in used:
            picks.append(it)
            used.add(it["section"])
        if len(picks) == COUNT:
            break
    for it in pool:  # fewer sections than slots: fill with the next-longest stories
        if len(picks) == COUNT:
            break
        if it not in picks:
            picks.append(it)
    return picks


# ---------------------------------------------------------------- rendering

def esc(s):
    return html.escape(s, quote=True)


def long_date(d):
    return f"{d:%A}, {d.day} {d:%B %Y}"


def page(title, body, depth=0, description=""):
    up = "../" * depth
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description or 'Five Bloomberg stories, picked every morning.')}">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='6' fill='%23b3261e'/%3E%3Ctext x='16' y='23' font-family='Georgia,serif' font-size='20' font-weight='700' fill='white' text-anchor='middle'%3E5%3C/text%3E%3C/svg%3E">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,400;6..72,600;6..72,700&family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{up}style.css">
</head>
<body>
<div class="wrap">
<header class="masthead">
  <a class="brand" href="{up}./">The Daily <span>Five</span></a>
  <nav><a href="{up}./">Today</a><a href="{up}archive/">Archive</a></nav>
</header>
{body}
<footer>
  <p>New picks every morning around 06:30 Rome time. Headlines and summaries come from the
  <a href="https://quanwenrss.com/">QuanwenRSS</a> Bloomberg feeds; every story links to bloomberg.com.</p>
  <p>An independent reading list, not affiliated with or endorsed by Bloomberg L.P.</p>
</footer>
</div>
</body>
</html>
"""


def article_html(i, a):
    t = dt.datetime.fromisoformat(a["published"]).astimezone(TZ)
    meta = [esc(a["author"])] if a["author"] else []
    meta.append(f'<time datetime="{esc(a["published"])}">{t.day} {t:%b}, {t:%H:%M} {t:%Z}</time>')
    meta.append(f'{a["minutes"]} min read')
    return f"""<li class="story">
  <span class="num" aria-hidden="true">{i:02d}</span>
  <div class="body">
    <p class="section">{esc(a["section"])}</p>
    <h2><a href="{esc(a["url"])}" rel="noopener">{esc(a["title"])}</a></h2>
    <p class="summary">{esc(a["summary"])}</p>
    <p class="meta">{' <span class="dot">·</span> '.join(meta)}</p>
  </div>
</li>"""


def day_html(day, heading):
    d = dt.date.fromisoformat(day["date"])
    picked = dt.datetime.fromisoformat(day["generated"]).astimezone(TZ)
    stories = "\n".join(article_html(i, a) for i, a in enumerate(day["articles"], 1))
    return f"""<main>
<section class="intro">
  <p class="kicker">{esc(heading)}</p>
  <h1>{esc(long_date(d))}</h1>
  <p class="lede">Five Bloomberg stories worth your time, one from each corner of the news.
  <span class="stamp">Picked {picked:%H:%M} {picked:%Z}</span></p>
</section>
<ol class="stories">
{stories}
</ol>
</main>"""


def archive_html(days):
    rows = []
    for day in days:
        d = dt.date.fromisoformat(day["date"])
        heads = "".join(f'<li><a href="{esc(a["url"])}" rel="noopener">{esc(a["title"])}</a></li>'
                        for a in day["articles"])
        rows.append(f"""<li class="day">
  <a class="date" href="{day["date"]}.html">{esc(long_date(d))}</a>
  <ol>{heads}</ol>
</li>""")
    return f"""<main>
<section class="intro">
  <p class="kicker">Archive</p>
  <h1>Every day's five</h1>
</section>
<ul class="archive">
{"".join(rows)}
</ul>
</main>"""


def render():
    days = [json.loads(p.read_text()) for p in sorted(PICKS_DIR.glob("*.json"), reverse=True)]
    if not days:
        raise SystemExit("no picks saved yet; run without --render-only first")
    (SITE_DIR / "archive").mkdir(parents=True, exist_ok=True)
    latest = days[0]
    (SITE_DIR / "index.html").write_text(page(
        f"The Daily Five · {long_date(dt.date.fromisoformat(latest['date']))}",
        day_html(latest, "Today's five"),
        description="; ".join(a["title"] for a in latest["articles"]),
    ))
    for day in days:
        (SITE_DIR / "archive" / f"{day['date']}.html").write_text(page(
            f"The Daily Five · {long_date(dt.date.fromisoformat(day['date']))}",
            day_html(day, "From the archive"), depth=1,
        ))
    (SITE_DIR / "archive" / "index.html").write_text(page(
        "The Daily Five · Archive", archive_html(days), depth=1))
    print(f"rendered {len(days)} day(s); latest {latest['date']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--render-only", action="store_true")
    args = ap.parse_args()

    if not args.render_only:
        now = dt.datetime.now(TZ)
        today = now.date()
        items = [it for url in FEEDS for it in parse(fetch(url))]
        picks = choose(items, now, today)
        if len(picks) < COUNT:
            raise SystemExit(f"only {len(picks)} usable stories in the feeds; keeping yesterday's page")
        for p in picks:
            p.pop("_words", None)
        PICKS_DIR.mkdir(parents=True, exist_ok=True)
        (PICKS_DIR / f"{today}.json").write_text(json.dumps({
            "date": today.isoformat(),
            "generated": now.isoformat(timespec="seconds"),
            "source": FEEDS,
            "articles": picks,
        }, ensure_ascii=False, indent=2) + "\n")
        print(f"picked {len(picks)} from {len(items)} feed items for {today}:")
        for p in picks:
            print(f"  [{p['section']}] {p['title']}")
    render()


if __name__ == "__main__":
    main()
