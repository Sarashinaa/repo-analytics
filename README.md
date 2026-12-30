# Repo Analytics

Lightweight, zero-dependency lifetime GitHub traffic archive and Liquid Glass dashboard hosted on GitHub Pages.

## Features

- **True Lifetime Accumulation (Zero Double-Counting)**: GitHub only retains 14 days of traffic (`views`, `clones`, `referrers`, `paths`). Every daily run merges by UTC date using monotonic `max()` upsert — overlapping 14-day windows and repeated same-day runs never inflate totals.
- **Release Downloads & Star History**: Tracks per-asset download counts across every published release, plus daily stars, forks, watchers, and open issues.
- **Zero Dependencies & Zero CDNs**: Pure Python 3.11+ standard library collector + pure HTML/CSS/Vanilla JS dashboard with custom SVG charts.
- **Auto-Adaptive README Cards & Badges**: Generates Obsidian Dark and Crystal Light Liquid Glass SVG cards (`site/cards/`) and Shields.io endpoint JSONs (`site/badges/`).
- **Multi-Repo Ready**: Add more repositories in `config.json` to track them inside the same dashboard with a repository switcher.
- **Hardened GitHub Actions**: Triggers strictly on `schedule` and `workflow_dispatch` (never `pull_request`), using a scoped Fine-grained PAT (`Administration: Read-only`).

## Quick Test & Local Render

```bash
python -m unittest discover -s tests -v
python scripts/collect.py --render-only
```

## Setup Guide

See [SETUP.md](SETUP.md) for step-by-step setup instructions (Indonesian).
