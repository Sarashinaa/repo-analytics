"""Pure-SVG Liquid Glass README card and Shields.io endpoint badge generator."""

from __future__ import annotations

from datetime import date, timedelta
import html
import math
import re
from typing import Any

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def sanitize_accent(color: Any, fallback: str = "#0A84FF") -> str:
    if isinstance(color, str) and _HEX_COLOR_RE.fullmatch(color.strip()):
        return color.strip().upper()
    return fallback


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def format_compact(n: int) -> str:
    """Format integers compactly: 999 -> '999', 1000 -> '1K', 4820 -> '4.8K', 1250000 -> '1.25M'."""
    val = int(n)
    sign = "-" if val < 0 else ""
    abs_val = abs(val)
    if abs_val < 1_000:
        return f"{sign}{abs_val}"
    if abs_val < 1_000_000:
        scaled = abs_val / 1_000
        if scaled >= 100:
            text = f"{scaled:.0f}"
        else:
            text = f"{scaled:.1f}".rstrip("0").rstrip(".")
        return f"{sign}{text}K"
    scaled = abs_val / 1_000_000
    text = f"{scaled:.2f}".rstrip("0").rstrip(".")
    return f"{sign}{text}M"


def build_continuous_series(
    daily_map: dict[str, dict[str, Any]] | None,
    start_date: str | None = None,
    end_date: str | None = None,
    field: str = "count",
) -> list[tuple[str, int]]:
    """Build a continuous daily (YYYY-MM-DD, value) list across the full range.

    Downsamples cleanly into ~60 bucket sums when spanning > 90 days so long-term
    SVG cards stay crisp and compact.
    """
    source = daily_map or {}
    sorted_keys = sorted(source.keys())
    if not start_date or not end_date:
        if not sorted_keys:
            return []
        start_date = start_date or sorted_keys[0]
        end_date = end_date or sorted_keys[-1]

    start_dt = date.fromisoformat(start_date[:10])
    end_dt = date.fromisoformat(end_date[:10])
    if end_dt < start_dt:
        return []

    total_days = (end_dt - start_dt).days + 1
    daily: list[tuple[str, int]] = []
    for offset in range(total_days):
        day_iso = (start_dt + timedelta(days=offset)).isoformat()
        raw_val = (source.get(day_iso) or {}).get(field, 0)
        try:
            val = max(0, int(raw_val))
        except (TypeError, ValueError):
            val = 0
        daily.append((day_iso, val))

    if len(daily) <= 90:
        return daily

    target_buckets = 60
    bucket_size = len(daily) / target_buckets
    downsampled: list[tuple[str, int]] = []
    for i in range(target_buckets):
        lo = int(math.floor(i * bucket_size))
        hi = int(math.floor((i + 1) * bucket_size))
        if hi <= lo:
            hi = lo + 1
        chunk = daily[lo:hi]
        if not chunk:
            continue
        label_date = chunk[0][0] if i == 0 else chunk[-1][0]
        downsampled.append((label_date, sum(val for _, val in chunk)))
    return downsampled


def _nice_upper_bound(max_val: int) -> int:
    if max_val <= 1:
        return 1
    magnitude = 10 ** int(math.floor(math.log10(max_val)))
    for factor in (1, 2, 5, 10):
        bound = factor * magnitude
        if bound >= max_val:
            return int(bound)
    return int(10 * magnitude)


def _select_release_markers(
    releases: dict[str, dict[str, Any]],
    start_iso: str,
    end_iso: str,
    chart_x0: float,
    chart_x1: float,
) -> list[tuple[float, str]]:
    start_dt = date.fromisoformat(start_iso)
    end_dt = date.fromisoformat(end_iso)
    span_days = (end_dt - start_dt).days
    if span_days <= 0:
        return []

    candidates: list[tuple[str, float, str]] = []
    for tag, rel in releases.items():
        pub = str(rel.get("published_at") or "")[:10]
        if len(pub) != 10:
            continue
        try:
            pub_dt = date.fromisoformat(pub)
        except ValueError:
            continue
        if pub_dt < start_dt or pub_dt > end_dt:
            continue
        ratio = (pub_dt - start_dt).days / span_days
        px = chart_x0 + ratio * (chart_x1 - chart_x0)
        candidates.append((pub, px, str(tag)))

    # Prefer most recent releases first, keeping >= 65px horizontal spacing
    candidates.sort(key=lambda item: (item[0], item[2]), reverse=True)
    chosen: list[tuple[float, str]] = []
    for _, px, tag in candidates:
        if any(abs(px - existing_px) < 65.0 for existing_px, _ in chosen):
            continue
        chosen.append((px, tag))
        if len(chosen) >= 3:
            break
    chosen.sort(key=lambda item: item[0])
    return chosen


def render_svg_card(doc: dict[str, Any], theme: str = "dark") -> str:
    """Render a self-contained Dark/Light Liquid Glass SVG summary card."""
    if theme not in ("dark", "light"):
        raise ValueError(f"Unsupported theme {theme!r}; expected 'dark' or 'light'")

    display_name = str(doc.get("display_name") or doc.get("slug") or "Repository")
    accent = sanitize_accent(doc.get("accent"), "#0A84FF")
    summary = doc.get("summary") or {}
    views_daily = doc.get("views_daily") or {}
    releases = doc.get("releases") or {}
    updated_raw = str(doc.get("updated_at_utc") or "")
    updated_date = updated_raw[:10] if len(updated_raw) >= 10 else "pending"

    if theme == "dark":
        pal = {
            "bg_a": "#0B0F19",
            "bg_b": "#111827",
            "frame_stroke": "#FFFFFF",
            "frame_stroke_op": "0.14",
            "card_fill": "#FFFFFF",
            "card_fill_op": "0.055",
            "card_stroke": "#FFFFFF",
            "card_stroke_op": "0.12",
            "text_primary": "#F8FAFC",
            "text_secondary": "#94A3B8",
            "text_muted": "#64748B",
            "grid": "#FFFFFF",
            "grid_op": "0.08",
            "pill_bg": "#FFFFFF",
            "pill_bg_op": "0.08",
            "accent_2": "#6E6BFF",
            "positive": "#30D158",
            "marker": "#A78BFA",
            "glow_op": "0.22",
            "chart_fill_top": "0.34",
            "chart_fill_bot": "0.01",
            "star_color": "#FBBF24",
        }
    else:
        pal = {
            "bg_a": "#F4F7FC",
            "bg_b": "#E9EEF8",
            "frame_stroke": "#0F172A",
            "frame_stroke_op": "0.11",
            "card_fill": "#FFFFFF",
            "card_fill_op": "0.78",
            "card_stroke": "#0F172A",
            "card_stroke_op": "0.08",
            "text_primary": "#0F172A",
            "text_secondary": "#475569",
            "text_muted": "#64748B",
            "grid": "#0F172A",
            "grid_op": "0.08",
            "pill_bg": "#0F172A",
            "pill_bg_op": "0.05",
            "accent_2": "#4F46E5",
            "positive": "#15803D",
            "marker": "#6D28D9",
            "glow_op": "0.14",
            "chart_fill_top": "0.22",
            "chart_fill_bot": "0.02",
            "star_color": "#B45309",
        }

    # Layout metrics
    w, h = 840, 292
    chart_x0, chart_x1 = 44.0, 804.0
    chart_y0, chart_y1 = 160.0, 244.0
    chart_w = chart_x1 - chart_x0
    chart_h = chart_y1 - chart_y0

    lifetime_views = int(summary.get("lifetime_views", 0))
    last_14d_views = int(summary.get("last_14d_views", 0))
    lifetime_daily_u = int(summary.get("lifetime_views_daily_uniques", 0))
    api_14d_u = int(summary.get("latest_14d_api_views_uniques", 0))
    lifetime_clones = int(summary.get("lifetime_clones", 0))
    last_14d_clones = int(summary.get("last_14d_clones", 0))
    lifetime_dl = int(summary.get("lifetime_release_downloads", 0))
    stars = int(summary.get("stars", 0))
    tracking_since = summary.get("tracking_since")
    total_days = int(summary.get("total_days_tracked", 0))

    series = build_continuous_series(views_daily)
    svg_id = f"ndi-{theme}"

    # KPI card definitions
    kpis = [
        (
            "LIFETIME VIEWS",
            format_compact(lifetime_views),
            f"+{format_compact(last_14d_views)} (14d)",
            pal["positive"],
        ),
        (
            "DAILY UNIQUES",
            format_compact(lifetime_daily_u),
            f"{format_compact(api_14d_u)} (14d exact)",
            pal["text_secondary"],
        ),
        (
            "LIFETIME CLONES",
            format_compact(lifetime_clones),
            f"+{format_compact(last_14d_clones)} (14d)",
            pal["positive"],
        ),
        (
            "RELEASE DOWNLOADS",
            format_compact(lifetime_dl),
            f"★ {format_compact(stars)} stars",
            pal["star_color"],
        ),
    ]

    kpi_markup: list[str] = []
    card_w = 186.0
    card_gap = 12.0
    card_x = 30.0
    for label, value, sub, sub_color in kpis:
        kpi_markup.append(
            f'<g transform="translate({card_x:.1f}, 60)">'
            f'<rect width="{card_w:.1f}" height="74" rx="14" '
            f'fill="{pal["card_fill"]}" fill-opacity="{pal["card_fill_op"]}" '
            f'stroke="{pal["card_stroke"]}" stroke-opacity="{pal["card_stroke_op"]}" stroke-width="1"/>'
            f'<line x1="14" y1="1" x2="{card_w - 14:.1f}" y2="1" stroke="#FFFFFF" stroke-opacity="{"0.28" if theme == "dark" else "0.9"}" stroke-width="1"/>'
            f'<text x="16" y="22" font-size="10" font-weight="600" letter-spacing="0.08em" fill="{pal["text_secondary"]}">{_esc(label)}</text>'
            f'<text x="16" y="48" font-size="22" font-weight="700" fill="{pal["text_primary"]}" style="font-variant-numeric:tabular-nums">{_esc(value)}</text>'
            f'<text x="16" y="64" font-size="11" font-weight="500" fill="{sub_color}">{_esc(sub)}</text>'
            f'</g>'
        )
        card_x += card_w + card_gap

    # Chart markup
    chart_markup: list[str] = []
    # Subtle horizontal grid lines
    for frac in (0.0, 0.5, 1.0):
        gy = chart_y1 - frac * chart_h
        chart_markup.append(
            f'<line x1="{chart_x0:.1f}" y1="{gy:.1f}" x2="{chart_x1:.1f}" y2="{gy:.1f}" '
            f'stroke="{pal["grid"]}" stroke-opacity="{pal["grid_op"]}" stroke-width="1"/>'
        )

    if not series:
        chart_markup.append(
            f'<text x="{(chart_x0 + chart_x1) / 2:.1f}" y="{(chart_y0 + chart_y1) / 2 + 4:.1f}" '
            f'text-anchor="middle" font-size="12" fill="{pal["text_muted"]}">'
            f'Collecting initial traffic snapshot...'
            f'</text>'
        )
        axis_range_label = "Waiting for first snapshot"
    else:
        raw_max = max(v for _, v in series)
        y_max = _nice_upper_bound(raw_max)
        start_label = series[0][0]
        end_label = series[-1][0]
        axis_range_label = f"{start_label} → {end_label}"

        chart_markup.append(
            f'<text x="{chart_x0 - 6:.1f}" y="{chart_y0 + 4:.1f}" text-anchor="end" '
            f'font-size="9.5" fill="{pal["text_muted"]}">{_esc(format_compact(y_max))}</text>'
            f'<text x="{chart_x0 - 6:.1f}" y="{chart_y1 + 3:.1f}" text-anchor="end" '
            f'font-size="9.5" fill="{pal["text_muted"]}">0</text>'
        )

        # Release markers (if range > 1 day)
        markers = _select_release_markers(releases, start_label, end_label, chart_x0, chart_x1)
        for mx, tag in markers:
            short_tag = tag if len(tag) <= 12 else tag[:11] + "…"
            chart_markup.append(
                f'<line x1="{mx:.1f}" y1="{chart_y0 - 4:.1f}" x2="{mx:.1f}" y2="{chart_y1:.1f}" '
                f'stroke="{pal["marker"]}" stroke-opacity="0.65" stroke-width="1" stroke-dasharray="3 3"/>'
                f'<text x="{mx:.1f}" y="{chart_y0 - 7:.1f}" text-anchor="middle" '
                f'font-size="9" font-weight="600" fill="{pal["marker"]}">{_esc(short_tag)}</text>'
            )

        if len(series) == 1:
            cx = (chart_x0 + chart_x1) / 2
            cy = chart_y1 - (series[0][1] / y_max) * chart_h
            chart_markup.append(
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="9" fill="{accent}" fill-opacity="0.24"/>'
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4.5" fill="{accent}" stroke="{pal["bg_a"]}" stroke-width="1.5"/>'
            )
        else:
            pts: list[tuple[float, float]] = []
            denom = len(series) - 1
            for idx, (_, val) in enumerate(series):
                px = chart_x0 + (idx / denom) * chart_w
                py = chart_y1 - (val / y_max) * chart_h
                pts.append((px, py))

            line_d = "M " + " L ".join(f"{px:.1f} {py:.1f}" for px, py in pts)
            area_d = (
                line_d
                + f" L {pts[-1][0]:.1f} {chart_y1:.1f} L {pts[0][0]:.1f} {chart_y1:.1f} Z"
            )
            chart_markup.append(
                f'<path d="{area_d}" fill="url(#{svg_id}-area)"/>'
                f'<path d="{line_d}" fill="none" stroke="url(#{svg_id}-line)" '
                f'stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>'
                f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="6" fill="{accent}" fill-opacity="0.28"/>'
                f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3.2" fill="{accent}"/>'
            )

        # X-axis start & end dates
        chart_markup.append(
            f'<text x="{chart_x0:.1f}" y="{chart_y1 + 14:.1f}" font-size="9.5" fill="{pal["text_muted"]}">{_esc(start_label)}</text>'
            f'<text x="{chart_x1:.1f}" y="{chart_y1 + 14:.1f}" text-anchor="end" font-size="9.5" fill="{pal["text_muted"]}">{_esc(end_label)}</text>'
        )

    if tracking_since:
        footer_text = f"Tracking since {tracking_since} · {total_days}d archived · Updated {updated_date} UTC"
    else:
        footer_text = f"Awaiting first GitHub Actions snapshot · Updated {updated_date} UTC"

    title_text = f"{display_name} Lifetime Traffic & Growth"
    desc_text = (
        f"Lifetime views: {lifetime_views}, daily uniques sum: {lifetime_daily_u}, "
        f"lifetime clones: {lifetime_clones}, release downloads: {lifetime_dl}, stars: {stars}."
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-labelledby="{svg_id}-title {svg_id}-desc">'
        f'<title id="{svg_id}-title">{_esc(title_text)}</title>'
        f'<desc id="{svg_id}-desc">{_esc(desc_text)}</desc>'
        f'<defs>'
        f'<linearGradient id="{svg_id}-bg" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="{pal["bg_a"]}"/>'
        f'<stop offset="100%" stop-color="{pal["bg_b"]}"/>'
        f'</linearGradient>'
        f'<radialGradient id="{svg_id}-glow1" cx="15%" cy="10%" r="55%">'
        f'<stop offset="0%" stop-color="{accent}" stop-opacity="{pal["glow_op"]}"/>'
        f'<stop offset="100%" stop-color="{accent}" stop-opacity="0"/>'
        f'</radialGradient>'
        f'<radialGradient id="{svg_id}-glow2" cx="88%" cy="82%" r="50%">'
        f'<stop offset="0%" stop-color="{pal["accent_2"]}" stop-opacity="{pal["glow_op"]}"/>'
        f'<stop offset="100%" stop-color="{pal["accent_2"]}" stop-opacity="0"/>'
        f'</radialGradient>'
        f'<linearGradient id="{svg_id}-line" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0%" stop-color="{accent}"/>'
        f'<stop offset="100%" stop-color="{pal["accent_2"]}"/>'
        f'</linearGradient>'
        f'<linearGradient id="{svg_id}-area" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="{accent}" stop-opacity="{pal["chart_fill_top"]}"/>'
        f'<stop offset="100%" stop-color="{accent}" stop-opacity="{pal["chart_fill_bot"]}"/>'
        f'</linearGradient>'
        f'<clipPath id="{svg_id}-clip"><rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="20"/></clipPath>'
        f'</defs>'
        f'<g font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', Roboto, Helvetica, Arial, sans-serif">'
        f'<g clip-path="url(#{svg_id}-clip)">'
        f'<rect width="{w}" height="{h}" rx="20" fill="url(#{svg_id}-bg)"/>'
        f'<rect width="{w}" height="{h}" fill="url(#{svg_id}-glow1)"/>'
        f'<rect width="{w}" height="{h}" fill="url(#{svg_id}-glow2)"/>'
        f'</g>'
        f'<rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="20" fill="none" '
        f'stroke="{pal["frame_stroke"]}" stroke-opacity="{pal["frame_stroke_op"]}" stroke-width="1.2"/>'
        f'<text x="32" y="36" font-size="15" font-weight="700" fill="{pal["text_primary"]}">'
        f'<tspan fill="{accent}">✦ </tspan>{_esc(display_name)}'
        f'<tspan font-weight="400" fill="{pal["text_secondary"]}"> · Lifetime Traffic &amp; Growth</tspan>'
        f'</text>'
        f'<g transform="translate(626, 17)">'
        f'<rect width="184" height="26" rx="13" fill="{pal["pill_bg"]}" fill-opacity="{pal["pill_bg_op"]}" '
        f'stroke="{pal["card_stroke"]}" stroke-opacity="{pal["card_stroke_op"]}" stroke-width="1"/>'
        f'<text x="92" y="17" text-anchor="middle" font-size="11" font-weight="600" fill="{pal["text_primary"]}">Interactive Dashboard ↗</text>'
        f'</g>'
        + "".join(kpi_markup)
        + f'<text x="32" y="151" font-size="10.5" font-weight="600" letter-spacing="0.06em" fill="{pal["text_secondary"]}">'
        f'LIFETIME VIEWS TIMELINE</text>'
        f'<text x="804" y="151" text-anchor="end" font-size="10.5" fill="{pal["text_muted"]}">{_esc(axis_range_label)}</text>'
        + "".join(chart_markup)
        + f'<text x="32" y="276" font-size="10.5" fill="{pal["text_muted"]}">{_esc(footer_text)}</text>'
        f'<text x="808" y="276" text-anchor="end" font-size="10.5" fill="{pal["text_muted"]}">Zero double-counting · Auto-updated daily</text>'
        f'</g></svg>'
    )


def build_shields_badges(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Build Shields.io Endpoint v1 JSON objects for views and release downloads."""
    summary = doc.get("summary") or {}
    accent = sanitize_accent(doc.get("accent"), "#0A84FF").lstrip("#").lower()
    views = int(summary.get("lifetime_views", 0))
    downloads = int(summary.get("lifetime_release_downloads", 0))

    return {
        "views": {
            "schemaVersion": 1,
            "label": "lifetime views",
            "message": format_compact(views),
            "color": accent,
            "cacheSeconds": 3600,
        },
        "downloads": {
            "schemaVersion": 1,
            "label": "downloads",
            "message": format_compact(downloads),
            "color": "30d158",
            "cacheSeconds": 3600,
        },
    }
