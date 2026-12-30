"""Pure lifetime-accumulation and deduplication helpers for GitHub traffic data.

Every merge function is idempotent and NEVER sums overlapping rolling windows or
repeated same-day API responses. Totals in ``summary`` are always recomputed
from canonical date-keyed maps and release asset maps.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re
from typing import Any

SCHEMA_VERSION = 1
_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:$|[T ])")


def _non_neg_int(value: Any) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return 0
    return parsed if parsed > 0 else 0


def normalize_utc_date(timestamp: str) -> str:
    """Normalize an ISO-8601 UTC timestamp or YYYY-MM-DD string to YYYY-MM-DD."""
    if not isinstance(timestamp, str):
        raise ValueError(f"Expected string timestamp, got {type(timestamp).__name__}")
    raw = timestamp.strip()
    if not raw:
        raise ValueError("Empty timestamp")

    # Fast exact date-only check
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        date.fromisoformat(raw)
        return raw

    # Handle trailing 'Z' as UTC for full ISO parsing
    iso_candidate = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        dt = datetime.fromisoformat(iso_candidate)
    except ValueError as exc:
        match = _DATE_RE.match(raw)
        if not match:
            raise ValueError(f"Malformed timestamp: {timestamp!r}") from exc
        candidate = match.group(1)
        date.fromisoformat(candidate)
        return candidate

    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc)
    return dt.date().isoformat()


def merge_daily_traffic(
    existing: dict[str, dict[str, int]] | None,
    incoming: list[dict[str, Any]] | None,
) -> dict[str, dict[str, int]]:
    """Upsert daily traffic entries by YYYY-MM-DD using max(), never addition.

    Preserves all historical dates even after they fall off GitHub's 14-day
    rolling window.
    """
    merged: dict[str, dict[str, int]] = {}
    for raw_date, entry in (existing or {}).items():
        if not isinstance(entry, dict):
            continue
        day = normalize_utc_date(raw_date)
        merged[day] = {
            "count": _non_neg_int(entry.get("count", 0)),
            "uniques": _non_neg_int(entry.get("uniques", 0)),
        }

    for item in incoming or []:
        if not isinstance(item, dict) or "timestamp" not in item:
            continue
        day = normalize_utc_date(str(item["timestamp"]))
        count = _non_neg_int(item.get("count", 0))
        uniques = _non_neg_int(item.get("uniques", 0))
        if day not in merged:
            merged[day] = {"count": count, "uniques": uniques}
        else:
            merged[day] = {
                "count": max(merged[day]["count"], count),
                "uniques": max(merged[day]["uniques"], uniques),
            }

    return {day: merged[day] for day in sorted(merged.keys())}


def merge_releases(
    existing: dict[str, dict[str, Any]] | None,
    incoming_releases: list[dict[str, Any]] | None,
) -> dict[str, dict[str, Any]]:
    """Merge release metadata and per-asset download counts using max()."""
    merged: dict[str, dict[str, Any]] = {}
    for tag, rel in (existing or {}).items():
        if not tag or not isinstance(rel, dict):
            continue
        assets_copy = {
            str(name): _non_neg_int(dl)
            for name, dl in (rel.get("assets") or {}).items()
            if str(name)
        }
        merged[str(tag)] = {
            "name": str(rel.get("name") or tag),
            "published_at": str(rel.get("published_at") or ""),
            "html_url": str(rel.get("html_url") or ""),
            "prerelease": bool(rel.get("prerelease", False)),
            "assets": dict(sorted(assets_copy.items())),
            "total_downloads": sum(assets_copy.values()),
        }

    for rel in incoming_releases or []:
        if not isinstance(rel, dict) or rel.get("draft"):
            continue
        tag = str(rel.get("tag_name") or "").strip()
        if not tag:
            continue

        prev = merged.get(tag)
        assets: dict[str, int] = dict(prev["assets"]) if prev else {}
        for asset in rel.get("assets") or []:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name") or "").strip()
            if not name:
                continue
            dl = _non_neg_int(asset.get("download_count", 0))
            assets[name] = max(assets.get(name, 0), dl)

        sorted_assets = dict(sorted(assets.items()))
        published_at = str(rel.get("published_at") or (prev["published_at"] if prev else ""))
        html_url = str(rel.get("html_url") or (prev["html_url"] if prev else ""))
        name = str(rel.get("name") or (prev["name"] if prev else tag) or tag)

        merged[tag] = {
            "name": name,
            "published_at": published_at,
            "html_url": html_url,
            "prerelease": bool(rel.get("prerelease", prev["prerelease"] if prev else False)),
            "assets": sorted_assets,
            "total_downloads": sum(sorted_assets.values()),
        }

    # Sort releases newest-first by published_at, tie-broken by tag descending
    return dict(
        sorted(
            merged.items(),
            key=lambda kv: (kv[1].get("published_at") or "", kv[0]),
            reverse=True,
        )
    )


def merge_repo_snapshot(
    existing: dict[str, dict[str, int]] | None,
    snapshot_date: str,
    repo_meta: dict[str, Any] | None,
    total_release_downloads: int,
) -> dict[str, dict[str, int]]:
    """Upsert daily repository metadata snapshot (replace, never add)."""
    day = normalize_utc_date(snapshot_date)
    merged: dict[str, dict[str, int]] = {}
    for raw_date, snap in (existing or {}).items():
        if not isinstance(snap, dict):
            continue
        norm = normalize_utc_date(raw_date)
        merged[norm] = {
            "stars": _non_neg_int(snap.get("stars", 0)),
            "forks": _non_neg_int(snap.get("forks", 0)),
            "open_issues": _non_neg_int(snap.get("open_issues", 0)),
            "watchers": _non_neg_int(snap.get("watchers", 0)),
            "total_release_downloads": _non_neg_int(snap.get("total_release_downloads", 0)),
        }

    meta = repo_meta or {}
    watchers_raw = meta.get("subscribers_count")
    if watchers_raw is None:
        watchers_raw = meta.get("watchers_count", 0)

    prev_dl = merged[day]["total_release_downloads"] if day in merged else 0
    merged[day] = {
        "stars": _non_neg_int(meta.get("stargazers_count", 0)),
        "forks": _non_neg_int(meta.get("forks_count", 0)),
        "open_issues": _non_neg_int(meta.get("open_issues_count", 0)),
        "watchers": _non_neg_int(watchers_raw),
        "total_release_downloads": max(prev_dl, _non_neg_int(total_release_downloads)),
    }

    return {d: merged[d] for d in sorted(merged.keys())}


def _copy_archive_entry(entry: dict[str, Any], include_title: bool = False) -> dict[str, Any]:
    copied: dict[str, Any] = {
        "first_seen": str(entry.get("first_seen") or ""),
        "last_seen": str(entry.get("last_seen") or ""),
        "days_seen": max(1, _non_neg_int(entry.get("days_seen", 1))),
        "peak_14d_count": _non_neg_int(entry.get("peak_14d_count", 0)),
        "peak_14d_uniques": _non_neg_int(entry.get("peak_14d_uniques", 0)),
        "latest_14d_count": 0,
        "latest_14d_uniques": 0,
    }
    if include_title:
        copied["title"] = str(entry.get("title") or "")
    return copied


def merge_referrers_archive(
    existing: dict[str, dict[str, Any]] | None,
    incoming: list[dict[str, Any]] | None,
    snapshot_date: str,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Track 14-day overlapping referrer snapshots without summing across days."""
    day = normalize_utc_date(snapshot_date)
    archive: dict[str, dict[str, Any]] = {
        str(key): _copy_archive_entry(val, include_title=False)
        for key, val in (existing or {}).items()
        if str(key) and isinstance(val, dict)
    }

    dedup_incoming: dict[str, dict[str, int]] = {}
    for item in incoming or []:
        if not isinstance(item, dict):
            continue
        referrer = str(item.get("referrer") or "").strip()
        if not referrer:
            continue
        count = _non_neg_int(item.get("count", 0))
        uniques = _non_neg_int(item.get("uniques", 0))
        if referrer in dedup_incoming:
            dedup_incoming[referrer] = {
                "count": max(dedup_incoming[referrer]["count"], count),
                "uniques": max(dedup_incoming[referrer]["uniques"], uniques),
            }
        else:
            dedup_incoming[referrer] = {"count": count, "uniques": uniques}

    latest_list: list[dict[str, Any]] = []
    for referrer, stats in dedup_incoming.items():
        count = stats["count"]
        uniques = stats["uniques"]
        latest_list.append({"referrer": referrer, "count": count, "uniques": uniques})

        if referrer not in archive:
            archive[referrer] = {
                "first_seen": day,
                "last_seen": day,
                "days_seen": 1,
                "peak_14d_count": count,
                "peak_14d_uniques": uniques,
                "latest_14d_count": count,
                "latest_14d_uniques": uniques,
            }
        else:
            entry = archive[referrer]
            if day > entry["last_seen"] or (entry["first_seen"] and day < entry["first_seen"]):
                entry["days_seen"] += 1
            entry["first_seen"] = min(entry["first_seen"], day) if entry["first_seen"] else day
            entry["last_seen"] = max(entry["last_seen"], day) if entry["last_seen"] else day
            entry["peak_14d_count"] = max(entry["peak_14d_count"], count)
            entry["peak_14d_uniques"] = max(entry["peak_14d_uniques"], uniques)
            entry["latest_14d_count"] = count
            entry["latest_14d_uniques"] = uniques

    latest_list.sort(key=lambda item: (-item["count"], -item["uniques"], item["referrer"]))
    sorted_archive = dict(
        sorted(
            archive.items(),
            key=lambda kv: (
                -kv[1]["latest_14d_count"],
                -kv[1]["peak_14d_count"],
                kv[0],
            ),
        )
    )
    return sorted_archive, latest_list


def merge_paths_archive(
    existing: dict[str, dict[str, Any]] | None,
    incoming: list[dict[str, Any]] | None,
    snapshot_date: str,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Track 14-day overlapping popular path snapshots without summing across days."""
    day = normalize_utc_date(snapshot_date)
    archive: dict[str, dict[str, Any]] = {
        str(key): _copy_archive_entry(val, include_title=True)
        for key, val in (existing or {}).items()
        if str(key) and isinstance(val, dict)
    }

    dedup_incoming: dict[str, dict[str, Any]] = {}
    for item in incoming or []:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "").strip()
        if not path:
            continue
        title = str(item.get("title") or "").strip()
        count = _non_neg_int(item.get("count", 0))
        uniques = _non_neg_int(item.get("uniques", 0))
        if path in dedup_incoming:
            prev = dedup_incoming[path]
            dedup_incoming[path] = {
                "title": title or prev["title"],
                "count": max(prev["count"], count),
                "uniques": max(prev["uniques"], uniques),
            }
        else:
            dedup_incoming[path] = {"title": title, "count": count, "uniques": uniques}

    latest_list: list[dict[str, Any]] = []
    for path, stats in dedup_incoming.items():
        count = stats["count"]
        uniques = stats["uniques"]
        title = stats["title"]
        latest_list.append(
            {"path": path, "title": title, "count": count, "uniques": uniques}
        )

        if path not in archive:
            archive[path] = {
                "title": title,
                "first_seen": day,
                "last_seen": day,
                "days_seen": 1,
                "peak_14d_count": count,
                "peak_14d_uniques": uniques,
                "latest_14d_count": count,
                "latest_14d_uniques": uniques,
            }
        else:
            entry = archive[path]
            if title:
                entry["title"] = title
            if day > entry["last_seen"] or (entry["first_seen"] and day < entry["first_seen"]):
                entry["days_seen"] += 1
            entry["first_seen"] = min(entry["first_seen"], day) if entry["first_seen"] else day
            entry["last_seen"] = max(entry["last_seen"], day) if entry["last_seen"] else day
            entry["peak_14d_count"] = max(entry["peak_14d_count"], count)
            entry["peak_14d_uniques"] = max(entry["peak_14d_uniques"], uniques)
            entry["latest_14d_count"] = count
            entry["latest_14d_uniques"] = uniques

    latest_list.sort(key=lambda item: (-item["count"], -item["uniques"], item["path"]))
    sorted_archive = dict(
        sorted(
            archive.items(),
            key=lambda kv: (
                -kv[1]["latest_14d_count"],
                -kv[1]["peak_14d_count"],
                kv[0],
            ),
        )
    )
    return sorted_archive, latest_list


def _window_sum(daily_map: dict[str, dict[str, int]], ref_day: date, days: int, field: str) -> int:
    start_iso = (ref_day - timedelta(days=days - 1)).isoformat()
    end_iso = ref_day.isoformat()
    return sum(
        _non_neg_int(entry.get(field, 0))
        for day_str, entry in daily_map.items()
        if start_iso <= day_str <= end_iso
    )


def _pick_latest_release_tag(releases: dict[str, dict[str, Any]]) -> str | None:
    if not releases:
        return None
    stable = [
        (tag, rel)
        for tag, rel in releases.items()
        if not rel.get("prerelease", False)
    ]
    pool = stable if stable else list(releases.items())
    pool.sort(key=lambda kv: (kv[1].get("published_at") or "", kv[0]), reverse=True)
    return pool[0][0]


def compute_summary(
    doc: dict[str, Any],
    reference_date: str | None = None,
    latest_14d_api_views_uniques: int | None = None,
    latest_14d_api_clones_uniques: int | None = None,
) -> dict[str, Any]:
    """Recompute all lifetime & windowed metrics from canonical maps."""
    views_daily: dict[str, dict[str, int]] = doc.get("views_daily") or {}
    clones_daily: dict[str, dict[str, int]] = doc.get("clones_daily") or {}
    snapshots: dict[str, dict[str, int]] = doc.get("snapshots") or {}
    releases: dict[str, dict[str, Any]] = doc.get("releases") or {}
    prev_summary: dict[str, Any] = doc.get("summary") or {}

    all_dates = sorted(set(views_daily.keys()) | set(clones_daily.keys()) | set(snapshots.keys()))

    if reference_date is not None:
        ref_iso = normalize_utc_date(reference_date)
    elif all_dates:
        ref_iso = all_dates[-1]
    else:
        ref_iso = datetime.now(timezone.utc).date().isoformat()
    ref_day = date.fromisoformat(ref_iso)

    if all_dates:
        tracking_since: str | None = all_dates[0]
        latest_date: str | None = all_dates[-1]
        days_with_data = len(all_dates)
        total_days_tracked = (date.fromisoformat(all_dates[-1]) - date.fromisoformat(all_dates[0])).days + 1
    else:
        tracking_since = None
        latest_date = None
        days_with_data = 0
        total_days_tracked = 0

    latest_snap: dict[str, int] = {}
    if snapshots:
        latest_snap_key = sorted(snapshots.keys())[-1]
        latest_snap = snapshots[latest_snap_key]

    api_views_u = (
        _non_neg_int(latest_14d_api_views_uniques)
        if latest_14d_api_views_uniques is not None
        else _non_neg_int(prev_summary.get("latest_14d_api_views_uniques", 0))
    )
    api_clones_u = (
        _non_neg_int(latest_14d_api_clones_uniques)
        if latest_14d_api_clones_uniques is not None
        else _non_neg_int(prev_summary.get("latest_14d_api_clones_uniques", 0))
    )

    return {
        "lifetime_views": sum(_non_neg_int(v.get("count", 0)) for v in views_daily.values()),
        "lifetime_views_daily_uniques": sum(_non_neg_int(v.get("uniques", 0)) for v in views_daily.values()),
        "lifetime_clones": sum(_non_neg_int(v.get("count", 0)) for v in clones_daily.values()),
        "lifetime_clones_daily_uniques": sum(_non_neg_int(v.get("uniques", 0)) for v in clones_daily.values()),
        "lifetime_release_downloads": sum(_non_neg_int(r.get("total_downloads", 0)) for r in releases.values()),
        "last_14d_views": _window_sum(views_daily, ref_day, 14, "count"),
        "last_14d_views_daily_uniques": _window_sum(views_daily, ref_day, 14, "uniques"),
        "last_14d_clones": _window_sum(clones_daily, ref_day, 14, "count"),
        "last_14d_clones_daily_uniques": _window_sum(clones_daily, ref_day, 14, "uniques"),
        "last_30d_views": _window_sum(views_daily, ref_day, 30, "count"),
        "last_30d_clones": _window_sum(clones_daily, ref_day, 30, "count"),
        "latest_14d_api_views_uniques": api_views_u,
        "latest_14d_api_clones_uniques": api_clones_u,
        "stars": _non_neg_int(latest_snap.get("stars", 0)),
        "forks": _non_neg_int(latest_snap.get("forks", 0)),
        "open_issues": _non_neg_int(latest_snap.get("open_issues", 0)),
        "watchers": _non_neg_int(latest_snap.get("watchers", 0)),
        "tracking_since": tracking_since,
        "latest_date": latest_date,
        "days_with_data": days_with_data,
        "total_days_tracked": total_days_tracked,
        "latest_release_tag": _pick_latest_release_tag(releases),
    }


def merge_all(
    existing_doc: dict[str, Any] | None,
    payload: dict[str, Any],
    now_utc: str,
    repo_config: dict[str, Any],
) -> dict[str, Any]:
    """Merge a full GitHub API snapshot payload into the canonical archive document."""
    base = existing_doc or {}
    snapshot_date = normalize_utc_date(now_utc)

    views_api = payload.get("views_api") or {}
    clones_api = payload.get("clones_api") or {}
    referrers_api = payload.get("referrers_api") or []
    paths_api = payload.get("paths_api") or []
    repo_meta = payload.get("repo_meta") or {}
    releases_api = payload.get("releases_api") or []

    views_daily = merge_daily_traffic(base.get("views_daily"), views_api.get("views"))
    clones_daily = merge_daily_traffic(base.get("clones_daily"), clones_api.get("clones"))
    releases = merge_releases(base.get("releases"), releases_api)
    total_release_downloads = sum(_non_neg_int(r.get("total_downloads", 0)) for r in releases.values())
    snapshots = merge_repo_snapshot(
        base.get("snapshots"),
        snapshot_date,
        repo_meta,
        total_release_downloads,
    )
    referrers_archive, latest_referrers = merge_referrers_archive(
        base.get("referrers_archive"),
        referrers_api,
        snapshot_date,
    )
    paths_archive, latest_paths = merge_paths_archive(
        base.get("paths_archive"),
        paths_api,
        snapshot_date,
    )

    doc: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "repo": str(repo_config["repo"]),
        "slug": str(repo_config["slug"]),
        "display_name": str(repo_config.get("display_name") or repo_config["slug"]),
        "accent": str(repo_config.get("accent") or "#0A84FF"),
        "updated_at_utc": str(now_utc),
        "summary": {},
        "views_daily": views_daily,
        "clones_daily": clones_daily,
        "snapshots": snapshots,
        "releases": releases,
        "latest_referrers": latest_referrers,
        "referrers_archive": referrers_archive,
        "latest_paths": latest_paths,
        "paths_archive": paths_archive,
    }

    doc["summary"] = compute_summary(
        doc,
        latest_14d_api_views_uniques=views_api.get("uniques", 0),
        latest_14d_api_clones_uniques=clones_api.get("uniques", 0),
    )
    return doc
