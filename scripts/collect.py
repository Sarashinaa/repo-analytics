"""GitHub repository traffic & growth collector CLI (stdlib-only)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from merger import compute_summary, merge_all  # noqa: E402
from svg_card import build_shields_badges, render_svg_card, sanitize_accent  # noqa: E402

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_API_BASE = "https://api.github.com"
_USER_AGENT = "Sarashinaa-repo-analytics/1.0"


def validate_repo_config(entry: dict[str, Any]) -> dict[str, str]:
    """Validate repo/slug/accent entries and block path traversal."""
    repo = str(entry.get("repo") or "").strip()
    if not _REPO_RE.fullmatch(repo) or ".." in repo.split("/"):
        raise ValueError(f"Invalid repo identifier: {repo!r}")

    slug = str(entry.get("slug") or repo.split("/")[1]).strip()
    if not _SLUG_RE.fullmatch(slug) or slug in (".", "..") or ".." in slug:
        raise ValueError(f"Invalid slug identifier: {slug!r}")

    display_name = str(entry.get("display_name") or slug).strip() or slug
    accent = sanitize_accent(entry.get("accent"), "#0A84FF")
    return {
        "repo": repo,
        "slug": slug,
        "display_name": display_name,
        "accent": accent,
    }


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text via a temporary sibling file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        os.replace(tmp_path, path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _write_json(path: Path, payload: Any) -> None:
    atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def _load_json(path: Path) -> Any | None:
    if not path.is_file():
        return None
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def github_get_json(url: str, token: str, timeout: int = 20) -> Any:
    """Perform an authenticated GET request against GitHub REST API without leaking secrets."""
    parsed = urlparse(url)
    path_only = parsed.path or "/"
    req = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": _USER_AGENT,
        },
        method="GET",
    )
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except HTTPError as exc:
        hint = ""
        if exc.code == 403:
            hint = " (Ensure TRAFFIC_TOKEN has Fine-grained PAT permission: Administration -> Read-only)"
        elif exc.code == 401:
            hint = " (Check that TRAFFIC_TOKEN is valid and not expired)"
        raise RuntimeError(f"GitHub API {exc.code} on {path_only}{hint}") from None
    except URLError as exc:
        raise RuntimeError(f"Network error contacting GitHub API on {path_only}: {exc.reason}") from None


def fetch_all_releases(repo: str, token: str, max_pages: int = 20) -> list[dict[str, Any]]:
    """Fetch paginated GitHub releases for a repository."""
    owner, name = repo.split("/", 1)
    owner_q = quote(owner, safe="")
    name_q = quote(name, safe="")
    collected: list[dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        url = f"{_API_BASE}/repos/{owner_q}/{name_q}/releases?per_page=100&page={page}"
        batch = github_get_json(url, token)
        if not isinstance(batch, list) or not batch:
            break
        collected.extend(batch)
        if len(batch) < 100:
            break
    return collected


def fetch_repo_payload(repo: str, token: str) -> dict[str, Any]:
    """Fetch all traffic, metadata, and release endpoints for a repository."""
    owner, name = repo.split("/", 1)
    base = f"{_API_BASE}/repos/{quote(owner, safe='')}/{quote(name, safe='')}"
    return {
        "views_api": github_get_json(f"{base}/traffic/views?per=day", token),
        "clones_api": github_get_json(f"{base}/traffic/clones?per=day", token),
        "referrers_api": github_get_json(f"{base}/traffic/popular/referrers", token),
        "paths_api": github_get_json(f"{base}/traffic/popular/paths", token),
        "repo_meta": github_get_json(base, token),
        "releases_api": fetch_all_releases(repo, token),
    }


def render_outputs_for_doc(root: Path, doc: dict[str, Any]) -> None:
    """Write public dashboard JSON, Dark/Light SVG cards, and Shields.io badge JSONs."""
    slug = doc["slug"]
    _write_json(root / "site" / "data" / f"{slug}.json", doc)

    dark_svg = render_svg_card(doc, theme="dark")
    light_svg = render_svg_card(doc, theme="light")
    atomic_write_text(root / "site" / "cards" / f"{slug}-dark.svg", dark_svg + "\n")
    atomic_write_text(root / "site" / "cards" / f"{slug}-light.svg", light_svg + "\n")

    badges = build_shields_badges(doc)
    _write_json(root / "site" / "badges" / f"{slug}-views.json", badges["views"])
    _write_json(root / "site" / "badges" / f"{slug}-downloads.json", badges["downloads"])


def build_manifest(config: dict[str, Any], docs: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "site_title": str(config.get("site_title") or "Repo Analytics"),
        "repos": [
            {
                "slug": doc["slug"],
                "repo": doc["repo"],
                "display_name": doc["display_name"],
                "accent": doc["accent"],
                "updated_at_utc": doc.get("updated_at_utc"),
                "lifetime_views": doc.get("summary", {}).get("lifetime_views", 0),
                "lifetime_release_downloads": doc.get("summary", {}).get("lifetime_release_downloads", 0),
                "stars": doc.get("summary", {}).get("stars", 0),
            }
            for doc in docs
        ],
    }


def run(config_path: Path, root: Path, render_only: bool = False, now_utc: str | None = None) -> int:
    config = _load_json(config_path)
    if not isinstance(config, dict) or not isinstance(config.get("repos"), list):
        raise ValueError(f"Invalid config format in {config_path}")

    token = ""
    if not render_only:
        token = os.environ.get("TRAFFIC_TOKEN", "").strip()
        if not token:
            raise RuntimeError(
                "Missing TRAFFIC_TOKEN environment variable. Configure a Fine-grained PAT "
                "with Administration: Read-only in repository secrets."
            )

    timestamp = now_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rendered_docs: list[dict[str, Any]] = []

    for raw_entry in config["repos"]:
        repo_cfg = validate_repo_config(raw_entry)
        data_path = root / "data" / f"{repo_cfg['slug']}.json"
        existing_doc = _load_json(data_path)

        if render_only:
            if existing_doc is None:
                continue
            existing_doc["repo"] = repo_cfg["repo"]
            existing_doc["slug"] = repo_cfg["slug"]
            existing_doc["display_name"] = repo_cfg["display_name"]
            existing_doc["accent"] = repo_cfg["accent"]
            existing_doc["summary"] = compute_summary(existing_doc)
            doc = existing_doc
        else:
            payload = fetch_repo_payload(repo_cfg["repo"], token)
            doc = merge_all(existing_doc, payload, timestamp, repo_cfg)
            _write_json(data_path, doc)

        render_outputs_for_doc(root, doc)
        rendered_docs.append(doc)

    manifest = build_manifest(config, rendered_docs)
    _write_json(root / "site" / "data" / "manifest.json", manifest)
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect and render lifetime GitHub repository traffic.")
    parser.add_argument("--config", type=Path, default=None, help="Path to config.json")
    parser.add_argument("--root", type=Path, default=None, help="Repository root directory")
    parser.add_argument(
        "--render-only",
        action="store_true",
        help="Skip GitHub API fetch and re-render site assets from existing data/*.json",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = (args.root or SCRIPT_DIR.parent).resolve()
    config_path = (args.config or (root / "config.json")).resolve()
    try:
        return run(config_path=config_path, root=root, render_only=args.render_only)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
