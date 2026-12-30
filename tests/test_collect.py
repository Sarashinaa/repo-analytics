"""Unit tests for lifetime traffic accumulation, SVG rendering, and collector validation.

All fixtures strictly use anonymized mock data (demo-org/sample-app).
"""

from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import collect  # noqa: E402
import merger  # noqa: E402
import svg_card  # noqa: E402

SAMPLE_CFG = {
    "repo": "demo-org/sample-app",
    "slug": "sample-app",
    "display_name": "Sample App",
    "accent": "#0A84FF",
}


def _make_payload(
    views_items: list[dict],
    clones_items: list[dict] | None = None,
    referrers: list[dict] | None = None,
    paths: list[dict] | None = None,
    releases: list[dict] | None = None,
    stars: int = 10,
    forks: int = 2,
    api_views_uniques: int | None = None,
    api_clones_uniques: int | None = None,
) -> dict:
    clones = clones_items or []
    return {
        "views_api": {
            # Deliberately include rolling 14-day top-level totals to prove merge_all ignores them
            "count": sum(item["count"] for item in views_items) + 99999,
            "uniques": (
                api_views_uniques
                if api_views_uniques is not None
                else sum(item["uniques"] for item in views_items)
            ),
            "views": views_items,
        },
        "clones_api": {
            "count": sum(item["count"] for item in clones) + 88888,
            "uniques": (
                api_clones_uniques
                if api_clones_uniques is not None
                else sum(item["uniques"] for item in clones)
            ),
            "clones": clones,
        },
        "referrers_api": referrers or [],
        "paths_api": paths or [],
        "repo_meta": {
            "stargazers_count": stars,
            "forks_count": forks,
            "open_issues_count": 3,
            "subscribers_count": 5,
        },
        "releases_api": releases or [],
    }


class TestLifetimeMerger(unittest.TestCase):
    def test_same_day_update_replaces_never_adds(self) -> None:
        day = "2026-12-01T00:00:00Z"
        doc = merger.merge_all(
            None,
            _make_payload(
                views_items=[{"timestamp": day, "count": 14, "uniques": 9}],
                clones_items=[{"timestamp": day, "count": 4, "uniques": 3}],
            ),
            "2026-12-01T06:00:00Z",
            SAMPLE_CFG,
        )
        # Later same-day run: 14 -> 15 must become 15, NEVER 29
        doc = merger.merge_all(
            doc,
            _make_payload(
                views_items=[{"timestamp": day, "count": 15, "uniques": 10}],
                clones_items=[{"timestamp": day, "count": 7, "uniques": 5}],
            ),
            "2026-12-01T20:00:00Z",
            SAMPLE_CFG,
        )
        self.assertEqual(doc["views_daily"]["2026-12-01"], {"count": 15, "uniques": 10})
        self.assertEqual(doc["summary"]["lifetime_views"], 15)
        self.assertEqual(doc["summary"]["lifetime_views_daily_uniques"], 10)
        self.assertEqual(doc["summary"]["lifetime_clones"], 7)
        self.assertEqual(doc["summary"]["lifetime_clones_daily_uniques"], 5)

    def test_idempotent_repeated_runs(self) -> None:
        payload = _make_payload(
            views_items=[
                {"timestamp": "2026-12-01T00:00:00Z", "count": 20, "uniques": 12},
                {"timestamp": "2026-12-02T00:00:00Z", "count": 30, "uniques": 18},
            ],
            clones_items=[{"timestamp": "2026-12-02T00:00:00Z", "count": 5, "uniques": 4}],
            referrers=[{"referrer": "example.org", "count": 40, "uniques": 22}],
            paths=[{"path": "/demo-org/sample-app", "title": "Home", "count": 50, "uniques": 30}],
            releases=[
                {
                    "tag_name": "v1.0.0",
                    "name": "Release 1.0",
                    "published_at": "2026-12-01T12:00:00Z",
                    "html_url": "https://github.com/demo-org/sample-app/releases/tag/v1.0.0",
                    "prerelease": False,
                    "draft": False,
                    "assets": [{"name": "app.zip", "download_count": 42}],
                }
            ],
        )
        doc = None
        for _ in range(5):
            doc = merger.merge_all(doc, payload, "2026-12-02T00:30:00Z", SAMPLE_CFG)

        assert doc is not None
        self.assertEqual(doc["summary"]["lifetime_views"], 50)
        self.assertEqual(doc["summary"]["lifetime_clones"], 5)
        self.assertEqual(doc["summary"]["lifetime_release_downloads"], 42)
        self.assertEqual(doc["referrers_archive"]["example.org"]["days_seen"], 1)
        self.assertEqual(doc["paths_archive"]["/demo-org/sample-app"]["days_seen"], 1)

    def test_rolling_14_day_window_preserves_expired_days(self) -> None:
        start = date(2026, 12, 1)
        # Window 1: Day 1..14 with count = 10 on each day except Day 15 = 25
        # Specifically: Day 1..14 each = 10 (total 140)
        # Actually make Day 1..14 counts = 10 each -> 140, and wait to match plan:
        # Plan: Day 1..14 then Day 2..15 -> exact lifetime = 165, last_14d_views = 155
        # That happens when Day 1..14 = 10 (sum 140) and Day 15 = 25 (sum 165; last 14 = 13*10 + 25 = 155)
        window1 = [
            {"timestamp": (start + timedelta(days=i)).isoformat() + "T00:00:00Z", "count": 10, "uniques": 6}
            for i in range(14)
        ]
        window2 = [
            {
                "timestamp": (start + timedelta(days=i)).isoformat() + "T00:00:00Z",
                "count": 25 if i == 14 else 10,
                "uniques": 15 if i == 14 else 6,
            }
            for i in range(1, 15)
        ]
        doc = merger.merge_all(None, _make_payload(window1), "2026-12-14T23:55:00Z", SAMPLE_CFG)
        doc = merger.merge_all(doc, _make_payload(window2), "2026-12-15T23:55:00Z", SAMPLE_CFG)

        self.assertIn("2026-12-01", doc["views_daily"])
        self.assertIn("2026-12-15", doc["views_daily"])
        self.assertEqual(len(doc["views_daily"]), 15)
        self.assertEqual(doc["summary"]["lifetime_views"], 165)
        self.assertEqual(doc["summary"]["last_14d_views"], 155)
        self.assertEqual(doc["summary"]["total_days_tracked"], 15)

    def test_30_day_simulated_daily_cron_with_partial_day_updates(self) -> None:
        start = date(2026, 11, 1)
        ground_truth = {i: (i + 1) * 3 for i in range(30)}
        doc = None

        for current in range(30):
            # Rolling 14-day window ending at `current`
            lo = max(0, current - 13)
            # Mid-day partial run: current day has half its final count
            mid_items = []
            for d in range(lo, current + 1):
                cnt = ground_truth[d] // 2 if d == current else ground_truth[d]
                mid_items.append(
                    {
                        "timestamp": (start + timedelta(days=d)).isoformat() + "T00:00:00Z",
                        "count": cnt,
                        "uniques": max(1, cnt // 2),
                    }
                )
            mid_ts = (start + timedelta(days=current)).isoformat() + "T08:00:00Z"
            doc = merger.merge_all(doc, _make_payload(mid_items), mid_ts, SAMPLE_CFG)

            # End-of-day final run
            final_items = [
                {
                    "timestamp": (start + timedelta(days=d)).isoformat() + "T00:00:00Z",
                    "count": ground_truth[d],
                    "uniques": max(1, ground_truth[d] // 2),
                }
                for d in range(lo, current + 1)
            ]
            end_ts = (start + timedelta(days=current)).isoformat() + "T23:30:00Z"
            doc = merger.merge_all(doc, _make_payload(final_items), end_ts, SAMPLE_CFG)

        assert doc is not None
        expected_lifetime = sum(ground_truth.values())
        expected_last_14 = sum(ground_truth[d] for d in range(16, 30))
        self.assertEqual(doc["summary"]["lifetime_views"], expected_lifetime)
        self.assertEqual(doc["summary"]["last_14d_views"], expected_last_14)
        self.assertEqual(doc["summary"]["last_30d_views"], expected_lifetime)
        self.assertEqual(doc["summary"]["total_days_tracked"], 30)

    def test_monotonic_guard_prevents_regression_on_lower_value(self) -> None:
        existing = {"2026-12-01": {"count": 50, "uniques": 25}}
        merged = merger.merge_daily_traffic(
            existing,
            [{"timestamp": "2026-12-01T00:00:00Z", "count": 48, "uniques": 20}],
        )
        self.assertEqual(merged["2026-12-01"], {"count": 50, "uniques": 25})

    def test_release_downloads_never_double_counted_and_preserves_old_releases(self) -> None:
        rel_v1 = {
            "tag_name": "v1.0.0",
            "name": "v1.0.0",
            "published_at": "2026-11-10T00:00:00Z",
            "html_url": "https://github.com/demo-org/sample-app/releases/tag/v1.0.0",
            "prerelease": False,
            "draft": False,
            "assets": [{"name": "sample.zip", "download_count": 150}],
        }
        rel_draft = {
            "tag_name": "v9.9.9-draft",
            "draft": True,
            "assets": [{"name": "draft.zip", "download_count": 999}],
        }
        doc = merger.merge_all(
            None,
            _make_payload([], releases=[rel_v1, rel_draft]),
            "2026-12-01T01:00:00Z",
            SAMPLE_CFG,
        )
        # Same day, v1.0.0 grows 150 -> 175 (must be 175, NOT 325)
        rel_v1_updated = dict(rel_v1, assets=[{"name": "sample.zip", "download_count": 175}])
        doc = merger.merge_all(
            doc,
            _make_payload([], releases=[rel_v1_updated]),
            "2026-12-01T18:00:00Z",
            SAMPLE_CFG,
        )
        self.assertNotIn("v9.9.9-draft", doc["releases"])
        self.assertEqual(doc["summary"]["lifetime_release_downloads"], 175)
        self.assertEqual(doc["snapshots"]["2026-12-01"]["total_release_downloads"], 175)

        # Next day, older release disappears from payload; v2.0.0 added with 25 downloads
        rel_v2 = {
            "tag_name": "v2.0.0",
            "name": "v2.0.0",
            "published_at": "2026-12-02T00:00:00Z",
            "html_url": "https://github.com/demo-org/sample-app/releases/tag/v2.0.0",
            "prerelease": False,
            "draft": False,
            "assets": [{"name": "sample.zip", "download_count": 25}],
        }
        doc = merger.merge_all(
            doc,
            _make_payload([], releases=[rel_v2]),
            "2026-12-02T01:00:00Z",
            SAMPLE_CFG,
        )
        self.assertIn("v1.0.0", doc["releases"])
        self.assertIn("v2.0.0", doc["releases"])
        self.assertEqual(doc["summary"]["lifetime_release_downloads"], 200)
        self.assertEqual(doc["summary"]["latest_release_tag"], "v2.0.0")

    def test_referrers_and_paths_archive_preserve_peak_without_summing_overlap(self) -> None:
        doc = merger.merge_all(
            None,
            _make_payload(
                [],
                referrers=[{"referrer": "news.example", "count": 300, "uniques": 150}],
                paths=[{"path": "/demo-org/sample-app/releases", "title": "Releases", "count": 300, "uniques": 120}],
            ),
            "2026-12-01T00:30:00Z",
            SAMPLE_CFG,
        )
        # Day 2: overlapping 14-day total nudges 300 -> 310 (peak MUST be 310, NOT 610)
        doc = merger.merge_all(
            doc,
            _make_payload(
                [],
                referrers=[{"referrer": "news.example", "count": 310, "uniques": 155}],
                paths=[{"path": "/demo-org/sample-app/releases", "title": "Releases", "count": 310, "uniques": 125}],
            ),
            "2026-12-02T00:30:00Z",
            SAMPLE_CFG,
        )
        ref = doc["referrers_archive"]["news.example"]
        self.assertEqual(ref["peak_14d_count"], 310)
        self.assertEqual(ref["latest_14d_count"], 310)
        self.assertEqual(ref["days_seen"], 2)

        # Day 3: drops out of top 10
        doc = merger.merge_all(
            doc,
            _make_payload(
                [],
                referrers=[{"referrer": "other.example", "count": 50, "uniques": 25}],
                paths=[],
            ),
            "2026-12-03T00:30:00Z",
            SAMPLE_CFG,
        )
        ref_after = doc["referrers_archive"]["news.example"]
        self.assertEqual(ref_after["latest_14d_count"], 0)
        self.assertEqual(ref_after["peak_14d_count"], 310)
        self.assertEqual(ref_after["days_seen"], 2)
        path_after = doc["paths_archive"]["/demo-org/sample-app/releases"]
        self.assertEqual(path_after["latest_14d_count"], 0)
        self.assertEqual(path_after["peak_14d_count"], 310)


class TestSvgAndValidation(unittest.TestCase):
    def test_svg_card_dark_and_light_valid_xml_and_escapes_xss(self) -> None:
        xss_cfg = {
            "repo": "demo-org/sample-app",
            "slug": "sample-app",
            "display_name": "<script>alert(1)</script> & \"demo\" 'app'",
            "accent": "#0A84FF",
        }
        doc = merger.merge_all(
            None,
            _make_payload(
                views_items=[
                    {"timestamp": "2026-12-01T00:00:00Z", "count": 100, "uniques": 50},
                    {"timestamp": "2026-12-05T00:00:00Z", "count": 240, "uniques": 120},
                ],
                releases=[
                    {
                        "tag_name": "v1.0<img src=x>",
                        "published_at": "2026-12-03T00:00:00Z",
                        "draft": False,
                        "assets": [{"name": "a.zip", "download_count": 33}],
                    }
                ],
            ),
            "2026-12-05T00:30:00Z",
            xss_cfg,
        )
        for theme in ("dark", "light"):
            svg = svg_card.render_svg_card(doc, theme=theme)
            self.assertNotIn("<script>", svg)
            self.assertNotIn("<img ", svg)
            self.assertIn("&lt;script&gt;", svg)
            for slop in ("Zero double-counting", "Auto-updated daily", "Tracking since", "✦"):
                self.assertNotIn(slop, svg)
            # Strict XML parse must succeed with zero errors
            root = ET.fromstring(svg)
            self.assertTrue(root.tag.endswith("svg"))

    def test_svg_card_zero_and_single_day_edge_cases(self) -> None:
        # 0 days
        empty_doc = merger.merge_all(None, _make_payload([]), "2026-12-01T00:00:00Z", SAMPLE_CFG)
        svg0 = svg_card.render_svg_card(empty_doc, theme="dark")
        ET.fromstring(svg0)
        self.assertIn("No traffic data yet", svg0)

        # 1 day with count > 0
        one_doc = merger.merge_all(
            None,
            _make_payload([{"timestamp": "2026-12-01T00:00:00Z", "count": 12, "uniques": 8}]),
            "2026-12-01T00:00:00Z",
            SAMPLE_CFG,
        )
        ET.fromstring(svg_card.render_svg_card(one_doc, theme="light"))

        # Multiple days all zeros
        zero_doc = merger.merge_all(
            None,
            _make_payload([
                {"timestamp": "2026-12-01T00:00:00Z", "count": 0, "uniques": 0},
                {"timestamp": "2026-12-03T00:00:00Z", "count": 0, "uniques": 0},
            ]),
            "2026-12-03T00:00:00Z",
            SAMPLE_CFG,
        )
        ET.fromstring(svg_card.render_svg_card(zero_doc, theme="dark"))

    def test_repo_and_slug_validation_blocks_path_traversal(self) -> None:
        for bad in ({"repo": "../evil"}, {"repo": "a/b/c"}, {"repo": "demo-org/app", "slug": "../escape"}):
            with self.assertRaises(ValueError):
                collect.validate_repo_config(bad)

        ok = collect.validate_repo_config(
            {"repo": "demo-org/sample-app", "slug": "sample-app", "accent": "javascript:alert(1)"}
        )
        self.assertEqual(ok["accent"], "#0A84FF")

    def test_shields_badges_schema_and_formatting(self) -> None:
        self.assertEqual(svg_card.format_compact(0), "0")
        self.assertEqual(svg_card.format_compact(999), "999")
        self.assertEqual(svg_card.format_compact(1000), "1K")
        self.assertEqual(svg_card.format_compact(4820), "4.8K")
        self.assertEqual(svg_card.format_compact(1_250_000), "1.25M")

        doc = merger.merge_all(
            None,
            _make_payload(
                [{"timestamp": "2026-12-01T00:00:00Z", "count": 4820, "uniques": 1200}],
                releases=[
                    {
                        "tag_name": "v1.0.0",
                        "published_at": "2026-12-01T00:00:00Z",
                        "draft": False,
                        "assets": [{"name": "app.zip", "download_count": 1000}],
                    }
                ],
            ),
            "2026-12-01T00:00:00Z",
            SAMPLE_CFG,
        )
        badges = svg_card.build_shields_badges(doc)
        self.assertEqual(badges["views"]["schemaVersion"], 1)
        self.assertEqual(badges["views"]["message"], "4.8K")
        self.assertEqual(badges["views"]["color"], "0a84ff")
        self.assertEqual(badges["downloads"]["schemaVersion"], 1)
        self.assertEqual(badges["downloads"]["message"], "1K")

    def test_render_only_cli_in_temp_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_path = root / "config.json"
            cfg_path.write_text(
                json.dumps({"site_title": "Test Analytics", "repos": [SAMPLE_CFG]}),
                encoding="utf-8",
            )
            data_dir = root / "data"
            data_dir.mkdir(parents=True)
            sample_doc = merger.merge_all(
                None,
                _make_payload([{"timestamp": "2026-12-01T00:00:00Z", "count": 77, "uniques": 40}]),
                "2026-12-01T00:00:00Z",
                SAMPLE_CFG,
            )
            (data_dir / "sample-app.json").write_text(json.dumps(sample_doc), encoding="utf-8")

            exit_code = collect.main(["--config", str(cfg_path), "--root", str(root), "--render-only"])
            self.assertEqual(exit_code, 0)
            self.assertTrue((root / "site" / "data" / "manifest.json").is_file())
            self.assertTrue((root / "site" / "data" / "sample-app.json").is_file())
            self.assertTrue((root / "site" / "cards" / "sample-app-dark.svg").is_file())
            self.assertTrue((root / "site" / "cards" / "sample-app-light.svg").is_file())
            self.assertTrue((root / "site" / "badges" / "sample-app-views.json").is_file())
            self.assertTrue((root / "site" / "badges" / "sample-app-downloads.json").is_file())
            ET.fromstring((root / "site" / "cards" / "sample-app-dark.svg").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
