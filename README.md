# The Daily Five

Five Bloomberg stories, picked every morning and published at
**https://krishanu8219.github.io/bloomberg-daily/**.

## How it works

- A GitHub Actions workflow (`.github/workflows/daily.yml`) runs every day at about
  06:30 Rome time.
- `scripts/update.py` reads the [QuanwenRSS](https://quanwenrss.com/) Bloomberg feeds
  (`bloomberg-latest` and `bloomberg-technology-ai`). It drops non-English stories,
  near-duplicates and anything featured in the past week, then keeps the longest story
  from each of five different sections (Markets, Economics, Technology, Politics and so on).
- The picks are saved to `data/picks/YYYY-MM-DD.json`. The static site in `docs/` is
  rebuilt from them (today's page plus an archive) and deployed to GitHub Pages.

The site shows only each story's headline, a short summary, its byline and section, and a
link to bloomberg.com. The feeds also carry the full article text. The script uses it to
estimate reading time and never saves or publishes it.

## Run it locally

```bash
python3 scripts/update.py                # fetch, pick today's five, rebuild docs/
python3 scripts/update.py --render-only  # rebuild docs/ from saved picks
python3 -m http.server -d docs 8000      # preview at http://localhost:8000
```

No dependencies beyond Python 3.9+.

To get new picks without waiting for the morning run, go to **Actions → Daily five →
Run workflow**.

Not affiliated with or endorsed by Bloomberg L.P.
