"""Pure-SVG editorial telemetry README card and Shields.io endpoint badge generator."""

from __future__ import annotations

from datetime import date, timedelta
import html
import math
import re
from typing import Any

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def sanitize_accent(color: Any, fallback: str = "#0A84FF") -> str:
    if isinstance(color, str) and _HEX_COLOR_RE.fullmatch(color.strip()):
        return color.strip().upper()
    return fallback


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _format_short_date(iso: str) -> str:
    if len(iso) >= 10:
        try:
            d = date.fromisoformat(iso[:10])
            return f"{_MONTHS[d.month - 1]} {d.day}"
        except ValueError:
            pass
    return iso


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


def _monotone_cubic_path(pts: list[tuple[float, float]], min_y: float, max_y: float) -> str:
    """Build a clamped Fritsch-Carlson monotone cubic SVG path with no overshoot."""
    n = len(pts)
    if n == 0:
        return ""
    if n == 1:
        return f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"
    if n == 2:
        return f"M {pts[0][0]:.1f} {pts[0][1]:.1f} L {pts[1][0]:.1f} {pts[1][1]:.1f}"

    dx: list[float] = []
    slopes: list[float] = []
    for i in range(n - 1):
        h = pts[i + 1][0] - pts[i][0]
        dx.append(h)
        slopes.append(0.0 if h == 0 else (pts[i + 1][1] - pts[i][1]) / h)

    tangents = [0.0] * n
    tangents[0] = slopes[0]
    tangents[-1] = slopes[-1]
    for i in range(1, n - 1):
        if slopes[i - 1] * slopes[i] <= 0:
            tangents[i] = 0.0
        else:
            m0, m1 = slopes[i - 1], slopes[i]
            avg = (m0 + m1) / 2.0
            limit = 3.0 * min(abs(m0), abs(m1))
            if abs(avg) > limit:
                avg = math.copysign(limit, avg)
            tangents[i] = avg

    parts = [f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"]
    for i in range(n - 1):
        h = dx[i]
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        cx1 = x0 + h / 3.0
        cy1 = max(min_y, min(max_y, y0 + (tangents[i] * h) / 3.0))
        cx2 = x1 - h / 3.0
        cy2 = max(min_y, min(max_y, y1 - (tangents[i + 1] * h) / 3.0))
        parts.append(f"C {cx1:.1f} {cy1:.1f}, {cx2:.1f} {cy2:.1f}, {x1:.1f} {y1:.1f}")
    return " ".join(parts)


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

    candidates.sort(key=lambda item: (item[0], item[2]), reverse=True)
    chosen: list[tuple[float, str]] = []
    for _, px, tag in candidates:
        if any(abs(px - existing_px) < 72.0 for existing_px, _ in chosen):
            continue
        chosen.append((px, tag))
        if len(chosen) >= 3:
            break
    chosen.sort(key=lambda item: item[0])
    return chosen


def render_svg_card(doc: dict[str, Any], theme: str = "dark") -> str:
    """Render a matte editorial telemetry SVG card (Dark & Light)."""
    if theme not in ("dark", "light"):
        raise ValueError(f"Unsupported theme {theme!r}; expected 'dark' or 'light'")

    display_name = str(doc.get("display_name") or doc.get("slug") or "Repository")
    repo_full = str(doc.get("repo") or "")
    raw_accent = sanitize_accent(doc.get("accent"), "#0A84FF")
    summary = doc.get("summary") or {}
    views_daily = doc.get("views_daily") or {}
    releases = doc.get("releases") or {}

    if theme == "dark":
        accent = "#3B82F6" if raw_accent in ("#0A84FF", "#3B82F6", "#0066CC") else raw_accent
        pal = {
            "bg": "#0A0A0D",
            "frame": "#FFFFFF",
            "frame_op": "0.10",
            "hairline": "#FFFFFF",
            "hairline_op": "0.09",
            "ink": "#F4F4F5",
            "ink_2": "#A1A1AA",
            "ink_3": "#7C7C86",
            "delta": "#34D399",
            "marker": "#A1A1AA",
            "marker_line_op": "0.28",
            "area_top": "0.16",
            "area_bot": "0.00",
        }
    else:
        accent = "#0066CC" if raw_accent in ("#0A84FF", "#3B82F6", "#0066CC") else raw_accent
        pal = {
            "bg": "#FAFAFB",
            "frame": "#09090B",
            "frame_op": "0.10",
            "hairline": "#09090B",
            "hairline_op": "0.09",
            "ink": "#09090B",
            "ink_2": "#52525B",
            "ink_3": "#63636E",
            "delta": "#15803D",
            "marker": "#52525B",
            "marker_line_op": "0.28",
            "area_top": "0.14",
            "area_bot": "0.00",
        }

    w, h = 840, 244
    chart_x0, chart_x1 = 46.0, 808.0
    chart_y0, chart_y1 = 138.0, 208.0
    chart_w = chart_x1 - chart_x0
    chart_h = chart_y1 - chart_y0

    lifetime_views = int(summary.get("lifetime_views", 0))
    last_14d_views = int(summary.get("last_14d_views", 0))
    lifetime_daily_u = int(summary.get("lifetime_views_daily_uniques", 0))
    lifetime_clones = int(summary.get("lifetime_clones", 0))
    last_14d_clones = int(summary.get("last_14d_clones", 0))
    lifetime_dl = int(summary.get("lifetime_release_downloads", 0))
    latest_tag = summary.get("latest_release_tag") or "—"
    stars = int(summary.get("stars", 0))
    forks = int(summary.get("forks", 0))

    if "/" in repo_full and display_name == repo_full.split("/", 1)[1]:
        owner_part, name_part = repo_full.split("/", 1)
        header_title = (
            f'<tspan fill="{pal["ink_3"]}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
            f'font-size="12.5" font-weight="400">{_esc(owner_part)} / </tspan>'
            f'<tspan fill="{pal["ink"]}" font-weight="650">{_esc(name_part)}</tspan>'
        )
    else:
        header_title = f'<tspan fill="{pal["ink"]}" font-weight="650">{_esc(display_name)}</tspan>'

    series = build_continuous_series(views_daily)
    svg_id = f"ra-{theme}"
    mono = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

    # Chart primitives
    chart_markup: list[str] = []
    for frac in (0.0, 0.5, 1.0):
        gy = chart_y1 - frac * chart_h
        chart_markup.append(
            f'<line x1="{chart_x0:.1f}" y1="{gy:.1f}" x2="{chart_x1:.1f}" y2="{gy:.1f}" '
            f'stroke="{pal["hairline"]}" stroke-opacity="{pal["hairline_op"]}" stroke-width="1"/>'
        )

    if not series:
        chart_markup.append(
            f'<text x="{(chart_x0 + chart_x1) / 2:.1f}" y="{(chart_y0 + chart_y1) / 2 + 4:.1f}" '
            f'text-anchor="middle" font-size="12" fill="{pal["ink_3"]}">No traffic data yet</text>'
        )
    else:
        raw_max = max(v for _, v in series)
        y_max = _nice_upper_bound(raw_max)
        start_iso = series[0][0]
        end_iso = series[-1][0]

        chart_markup.append(
            f'<text x="{chart_x0 - 8:.1f}" y="{chart_y0 + 3.5:.1f}" text-anchor="end" '
            f'font-family="{mono}" font-size="9.5" fill="{pal["ink_3"]}">{_esc(format_compact(y_max))}</text>'
            f'<text x="{chart_x0 - 8:.1f}" y="{chart_y1 + 3.5:.1f}" text-anchor="end" '
            f'font-family="{mono}" font-size="9.5" fill="{pal["ink_3"]}">0</text>'
        )

        # Dedicated release-marker band strictly above top gridline (y=128 vs gridline y=138)
        markers = _select_release_markers(releases, start_iso, end_iso, chart_x0, chart_x1)
        for mx, tag in markers:
            short_tag = tag if len(tag) <= 12 else tag[:11] + "…"
            if mx > chart_x1 - 36:
                anchor = "end"
            elif mx < chart_x0 + 36:
                anchor = "start"
            else:
                anchor = "middle"
            chart_markup.append(
                f'<line x1="{mx:.1f}" y1="{chart_y0 - 4:.1f}" x2="{mx:.1f}" y2="{chart_y1:.1f}" '
                f'stroke="{pal["hairline"]}" stroke-opacity="{pal["marker_line_op"]}" stroke-width="1" stroke-dasharray="3 3"/>'
                f'<text x="{mx:.1f}" y="128" text-anchor="{anchor}" '
                f'font-family="{mono}" font-size="9.5" font-weight="600" fill="{pal["marker"]}">{_esc(short_tag)}</text>'
            )

        if len(series) == 1:
            cx = (chart_x0 + chart_x1) / 2.0
            cy = chart_y1 - (series[0][1] / y_max) * chart_h
            chart_markup.append(
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4.5" fill="{pal["bg"]}" stroke="{accent}" stroke-width="2.2"/>'
            )
        else:
            denom = len(series) - 1
            pts = [
                (
                    chart_x0 + (idx / denom) * chart_w,
                    chart_y1 - (val / y_max) * chart_h,
                )
                for idx, (_, val) in enumerate(series)
            ]
            line_d = _monotone_cubic_path(pts, chart_y0, chart_y1)
            area_d = f"{line_d} L {pts[-1][0]:.1f} {chart_y1:.1f} L {pts[0][0]:.1f} {chart_y1:.1f} Z"
            chart_markup.append(
                f'<path d="{area_d}" fill="url(#{svg_id}-area)"/>'
                f'<path d="{line_d}" fill="none" stroke="{accent}" '
                f'stroke-width="2.1" stroke-linejoin="round" stroke-linecap="round"/>'
                f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3.6" '
                f'fill="{pal["bg"]}" stroke="{accent}" stroke-width="2"/>'
            )

        # Dates strictly below baseline (y=226), never overlapping markers
        chart_markup.append(
            f'<text x="{chart_x0:.1f}" y="226" font-family="{mono}" font-size="9.5" fill="{pal["ink_3"]}">{_esc(_format_short_date(start_iso))}</text>'
            f'<text x="{chart_x1:.1f}" y="226" text-anchor="end" font-family="{mono}" font-size="9.5" fill="{pal["ink_3"]}">{_esc(_format_short_date(end_iso))}</text>'
        )

    title_text = f"{display_name} Traffic"
    desc_text = (
        f"Views: {lifetime_views}, Clones: {lifetime_clones}, "
        f"Downloads: {lifetime_dl}, Stars: {stars}."
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-labelledby="{svg_id}-title {svg_id}-desc">'
        f'<title id="{svg_id}-title">{_esc(title_text)}</title>'
        f'<desc id="{svg_id}-desc">{_esc(desc_text)}</desc>'
        f'<defs>'
        f'<linearGradient id="{svg_id}-area" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="{accent}" stop-opacity="{pal["area_top"]}"/>'
        f'<stop offset="100%" stop-color="{accent}" stop-opacity="{pal["area_bot"]}"/>'
        f'</linearGradient>'
        f'</defs>'
        f'<g font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', Roboto, Helvetica, Arial, sans-serif">'
        f'<rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="16" fill="{pal["bg"]}" '
        f'stroke="{pal["frame"]}" stroke-opacity="{pal["frame_op"]}" stroke-width="1"/>'
        f'<text x="28" y="32" font-size="14">{header_title}</text>'
        f'<text x="812" y="31" text-anchor="end" font-size="11.5" font-weight="500" fill="{pal["ink_2"]}">Dashboard ↗</text>'
        # Top & bottom hairlines of metric strip
        f'<line x1="28" y1="48" x2="812" y2="48" stroke="{pal["hairline"]}" stroke-opacity="{pal["hairline_op"]}" stroke-width="1"/>'
        f'<line x1="28" y1="112" x2="812" y2="112" stroke="{pal["hairline"]}" stroke-opacity="{pal["hairline_op"]}" stroke-width="1"/>'
        # Active top accent rule on lead Views column
        f'<line x1="28" y1="48" x2="292" y2="48" stroke="{accent}" stroke-width="2"/>'
        # Vertical dividers
        f'<line x1="292" y1="58" x2="292" y2="102" stroke="{pal["hairline"]}" stroke-opacity="{pal["hairline_op"]}" stroke-width="1"/>'
        f'<line x1="476" y1="58" x2="476" y2="102" stroke="{pal["hairline"]}" stroke-opacity="{pal["hairline_op"]}" stroke-width="1"/>'
        f'<line x1="660" y1="58" x2="660" y2="102" stroke="{pal["hairline"]}" stroke-opacity="{pal["hairline_op"]}" stroke-width="1"/>'
        # Lead column: VIEWS
        f'<text x="28" y="65" font-family="{mono}" font-size="9.5" font-weight="600" letter-spacing="0.08em" fill="{accent}">VIEWS</text>'
        f'<text x="28" y="96" font-size="30" font-weight="650" letter-spacing="-0.03em" fill="{pal["ink"]}">{_esc(format_compact(lifetime_views))}</text>'
        f'<text x="116" y="83" font-family="{mono}" font-size="10.5" font-weight="600" fill="{pal["delta"]}">{_esc(f"+{format_compact(last_14d_views)} (14d)")}</text>'
        f'<text x="116" y="98" font-family="{mono}" font-size="9.5" fill="{pal["ink_3"]}">{_esc(f"{format_compact(lifetime_daily_u)} daily uniques")}</text>'
        # Column 2: CLONES
        f'<text x="310" y="65" font-family="{mono}" font-size="9.5" font-weight="600" letter-spacing="0.08em" fill="{pal["ink_3"]}">CLONES</text>'
        f'<text x="310" y="92" font-size="22" font-weight="600" letter-spacing="-0.02em" fill="{pal["ink"]}">{_esc(format_compact(lifetime_clones))}</text>'
        f'<text x="310" y="106" font-family="{mono}" font-size="9.5" fill="{pal["delta"]}">{_esc(f"+{format_compact(last_14d_clones)} (14d)")}</text>'
        # Column 3: DOWNLOADS
        f'<text x="494" y="65" font-family="{mono}" font-size="9.5" font-weight="600" letter-spacing="0.08em" fill="{pal["ink_3"]}">DOWNLOADS</text>'
        f'<text x="494" y="92" font-size="22" font-weight="600" letter-spacing="-0.02em" fill="{pal["ink"]}">{_esc(format_compact(lifetime_dl))}</text>'
        f'<text x="494" y="106" font-family="{mono}" font-size="9.5" fill="{pal["ink_3"]}">{_esc(latest_tag)}</text>'
        # Column 4: STARS
        f'<text x="678" y="65" font-family="{mono}" font-size="9.5" font-weight="600" letter-spacing="0.08em" fill="{pal["ink_3"]}">STARS</text>'
        f'<text x="678" y="92" font-size="22" font-weight="600" letter-spacing="-0.02em" fill="{pal["ink"]}">{_esc(format_compact(stars))}</text>'
        f'<text x="678" y="106" font-family="{mono}" font-size="9.5" fill="{pal["ink_3"]}">{_esc(f"{format_compact(forks)} forks")}</text>'
        # Chart section label
        f'<text x="46" y="128" font-family="{mono}" font-size="9.5" font-weight="600" letter-spacing="0.06em" fill="{pal["ink_3"]}">DAILY VIEWS</text>'
        + "".join(chart_markup)
        + f'</g></svg>'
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
