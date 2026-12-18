import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src.build_momentum_index import (
    add_alerts,
    add_observed_signal_attribution,
    target_window_fit_mask,
)
from src.extract_multimodal_features import download_image
from src.fetch_brand_social import (
    is_no_account_status,
    is_verified_status,
    rebuild_from_cache,
)
from src.forecast_and_backtest import _ndcg, build_watchlist, evaluate
from src.sample_and_fetch_trends import (
    request_matrix,
    validate_anchored_matrix,
    weekly_index,
)


class MomentumReliabilityTests(unittest.TestCase):
    def test_handle_status_aliases_keep_user_table_compatible(self):
        self.assertTrue(is_verified_status("verified"))
        self.assertTrue(is_verified_status("manually_verified"))
        self.assertTrue(is_no_account_status("no_official_account"))
        self.assertTrue(is_no_account_status("no_ig_account"))
        self.assertFalse(is_verified_status("needs_manual_review"))

    def test_watchlist_hides_change_when_forecast_is_fallback(self):
        weeks = pd.date_range("2026-01-04", periods=12, freq="7D")
        full = pd.DataFrame(
            {
                "week": weeks,
                "brand_name": "BRAND",
                "trend_interest": np.arange(1, 13, dtype=float),
                "trend_change_4w": 1.0,
                "deep_index": 80.0,
                "is_active_week": 1,
            }
        )
        future = pd.DataFrame(
            {
                "week": pd.date_range(weeks[-1] + pd.Timedelta(weeks=1), periods=12, freq="7D"),
                "brand_name": "BRAND",
                "prediction": np.repeat(12.0, 12),
            }
        )

        result = build_watchlist(
            full, future, 12, forecast_status="fallback:chronos-unavailable"
        ).iloc[0]

        self.assertEqual(result["alert"], "Insufficient evidence")
        self.assertTrue(np.isnan(result["forecast_12w"]))
        self.assertTrue(np.isnan(result["forecast_change_12w"]))
        self.assertTrue(np.isnan(result["forecast_velocity_12w"]))
        self.assertEqual(result["top_driving_signal"], "Insufficient signal history")

    def test_observed_signal_attribution_selects_largest_standardized_shift(self):
        weeks = pd.date_range("2026-01-04", periods=20, freq="7D")
        engagement_velocity = [0.0, 2.0] * 6 + [0.0] * 4 + [4.0] * 4
        frame = pd.DataFrame(
            {
                "week": weeks,
                "brand_name": "BRAND",
                "trend_interest": 5.0,
                "is_active_week": 1,
                "engagement_velocity": engagement_velocity,
                "engagement_rate": 0.1,
                "nlp_hype_score": 0.0,
                "nlp_semantic_drift": 0.0,
                "visual_novelty_score": 0.0,
            }
        )

        result = add_observed_signal_attribution(frame).iloc[-1]

        self.assertEqual(result["top_driving_signal"], "Engagement velocity (rising)")
        self.assertGreater(result["top_driving_signal_change_z"], 0.25)

    def test_observed_search_signal_remains_available_without_social_posts(self):
        weeks = pd.date_range("2026-01-04", periods=20, freq="7D")
        frame = pd.DataFrame(
            {
                "week": weeks,
                "brand_name": "BRAND",
                "trend_interest": [0.0, 2.0] * 6 + [0.0] * 4 + [4.0] * 4,
                "is_active_week": 0,
                "engagement_velocity": 0.0,
                "engagement_rate": 0.0,
                "nlp_hype_score": 0.0,
                "nlp_semantic_drift": 0.0,
                "visual_novelty_score": 0.0,
            }
        )

        result = add_observed_signal_attribution(frame).iloc[-1]

        self.assertEqual(result["top_driving_signal"], "Search interest (rising)")
        self.assertGreater(result["top_driving_signal_change_z"], 0.25)

    def test_watchlist_uses_latest_observation_as_change_baseline(self):
        weeks = pd.date_range("2026-01-04", periods=12, freq="7D")
        full = pd.DataFrame(
            {
                "week": weeks,
                "brand_name": "BRAND",
                "trend_interest": np.repeat(10.0, 12),
                "trend_change_4w": 0.0,
                "deep_index": 80.0,
                "is_active_week": 1,
            }
        )
        future = pd.DataFrame(
            {
                "week": pd.date_range(weeks[-1] + pd.Timedelta(weeks=1), periods=12, freq="7D"),
                "brand_name": "BRAND",
                "prediction": np.arange(11.0, 23.0),
            }
        )

        result = build_watchlist(full, future, 12, forecast_status="native").iloc[0]

        self.assertEqual(result["forecast_change_12w"], 12.0)
        self.assertEqual(result["forecast_velocity_12w"], 1.0)
        self.assertEqual(result["alert"], "Green Alert")

    def test_velocity_metrics_compare_forecast_change_to_training_endpoint(self):
        training = pd.DataFrame(
            {
                "brand_name": ["BRAND"] * 3,
                "week": pd.date_range("2026-01-04", periods=3, freq="7D"),
                "trend_interest": [0.1, 0.2, 0.3],
            }
        )
        actual = pd.DataFrame(
            {
                "brand_name": ["BRAND"] * 3,
                "week": pd.date_range("2026-01-25", periods=3, freq="7D"),
                "trend_interest": [0.4, 0.7, 1.2],
            }
        )
        predictions = actual[["brand_name", "week"]].assign(
            prediction=[0.35, 0.6, 1.0]
        )

        result = evaluate("test", predictions, actual, training, "native")
        brand = result[result["brand_name"] == "BRAND"].iloc[0]

        self.assertAlmostEqual(brand["velocity_spearman"], 1.0)
        self.assertAlmostEqual(brand["velocity_mae"], (0.05 + 0.05 + (1 / 15)) / 3)
        self.assertAlmostEqual(brand["velocity_direction_accuracy"], 1.0)
        self.assertAlmostEqual(brand["mase"], 7 / 6)

    def test_ndcg_uses_linear_nonnegative_relevance_for_trends_scale(self):
        actual = np.array([100.0, 50.0, 1.0, 0.0])

        best = _ndcg(actual, np.array([4.0, 3.0, 2.0, 1.0]))
        poor = _ndcg(actual, np.array([2.0, 1.0, 4.0, 3.0]))

        self.assertAlmostEqual(best, 1.0)
        self.assertLess(poor, best)

    def test_velocity_ndcg_ranks_future_change_not_brand_scale(self):
        weeks = pd.date_range("2026-01-04", periods=4, freq="7D")
        training = pd.DataFrame(
            {
                "brand_name": ["A", "A", "A", "B", "B", "B"],
                "week": [*weeks[:3], *weeks[:3]],
                "trend_interest": [90.0, 95.0, 100.0, 0.0, 0.0, 1.0],
            }
        )
        actual = pd.DataFrame(
            {
                "brand_name": ["A", "B"],
                "week": [weeks[3], weeks[3]],
                "trend_interest": [101.0, 5.0],
            }
        )
        predictions = pd.DataFrame(
            {
                "brand_name": ["A", "B"],
                "week": [weeks[3], weeks[3]],
                "prediction": [105.0, 4.0],
            }
        )

        result = evaluate("test", predictions, actual, training, "native")
        aggregate = result[result["brand_name"] == "__ALL__"].iloc[0]

        self.assertLess(aggregate["velocity_ndcg_at_10"], 1.0)

    def test_alerts_do_not_score_unobserved_social_weeks(self):
        frame = pd.DataFrame(
            {
                "deep_index": [100.0, 20.0],
                "trend_change_4w": [1.0, -1.0],
                "is_active_week": [0, 1],
                "trend_score": [50.0, 50.0],
                "baseline_1_index": [90.0, 90.0],
                "visual_novelty_score": [5.0, 5.0],
            }
        )

        result = add_alerts(frame)

        self.assertEqual(result.loc[0, "alert"], "Insufficient evidence")
        self.assertEqual(result.loc[0, "top_driving_signal"], "Insufficient signal history")
        self.assertEqual(result.loc[1, "alert"], "Red Alert")

    def test_anchor_validation_rejects_erased_nonzero_series(self):
        source = {"BRAND": pd.Series([0, 30, 0], dtype=float)}
        anchored = pd.DataFrame({"BRAND": [0.0, 0.0, 0.0]})

        with self.assertRaisesRegex(ValueError, "erased observed Google Trends"):
            validate_anchored_matrix(anchored, source)

    def test_anchor_validation_accepts_nonzero_series(self):
        source = {"BRAND": pd.Series([0, 30, 0], dtype=float)}
        anchored = pd.DataFrame({"BRAND": [0.0, 4.0, 0.0]})

        validate_anchored_matrix(anchored, source)

    def test_anchor_matrix_retries_underrepresented_series_pairwise(self):
        names = [
            "STANLEY",
            "A",
            "B",
            "C",
            "D",
            "E",
            "F",
            "G",
            "H",
        ]
        selected = [
            {
                "brand_name": name,
                "search_query": name,
                "is_compulsory": name == "STANLEY",
                "nonzero_week_ratio": 1.0,
            }
            for name in names
        ]
        source = {
            name: pd.Series(1.0, index=weekly_index())
            for name in names
        }

        def fake_fetch(queries, **_kwargs):
            values = {
                frozenset(("A", "B", "C", "D", "STANLEY")): {
                    "A": 5,
                    "B": 10,
                    "C": 20,
                    "D": 30,
                    "STANLEY": 100,
                },
                frozenset(("E", "F", "G", "H", "STANLEY")): {
                    "E": 40,
                    "F": 50,
                    "G": 60,
                    "H": 70,
                    "STANLEY": 100,
                },
                frozenset(("STANLEY", "E")): {"STANLEY": 100, "E": 40},
                frozenset(("E", "A")): {"E": 100, "A": 25},
                frozenset(("G", "H", "STANLEY")): {
                    "G": 50,
                    "H": 25,
                    "STANLEY": 100,
                },
                frozenset(("D", "F", "E")): {"D": 0, "F": 20, "E": 100},
                frozenset(("B", "C", "A")): {"B": 50, "C": 25, "A": 100},
                frozenset(("D", "E")): {"D": 5, "E": 100},
            }
            row = values[frozenset(queries)]
            frame = pd.DataFrame(
                {query: [row.get(query, 0)] * len(weekly_index()) for query in queries},
                index=weekly_index(),
            )
            return frame

        with patch("src.sample_and_fetch_trends.fetch_trends", side_effect=fake_fetch):
            anchored = request_matrix(
                selected,
                source,
                delay_rng=random.Random(42),
                cooldown_seconds=0,
                max_cooldowns=0,
            )

        self.assertTrue(anchored["D"].gt(0).all())
        self.assertAlmostEqual(float(anchored["D"].iloc[0]), 2.0)

    def test_index_fit_excludes_targets_that_extend_past_cutoff(self):
        weeks = pd.date_range("2026-01-04", periods=4, freq="7D")
        frame = pd.DataFrame({"week": weeks})
        cutoff = weeks[2]
        requested = pd.Series([True, True, True, False])

        result = target_window_fit_mask(frame, requested, cutoff)

        self.assertEqual(result.tolist(), [True, False, False, False])

    def test_download_image_offline_cache_skips_network_for_missing_or_mp4(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            self.assertIsNone(
                download_image(
                    "https://example.com/missing.jpg",
                    cache_dir=cache_dir,
                    offline_cache=True,
                )
            )
            self.assertIsNone(
                download_image(
                    "https://example.com/clip.mp4?token=1",
                    cache_dir=cache_dir,
                    pace=False,
                )
            )

    def test_rebuild_from_cache_filters_to_current_roster(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            cache_dir = tmp_root / "ig_cache"
            cache_dir.mkdir()
            (cache_dir / "keep_brand.json").write_text(
                json.dumps(
                    {
                        "brand_name": "KEEP BRAND",
                        "posts": [
                            {
                                "brand_name": "KEEP BRAND",
                                "timestamp": "2026-11-01T12:00:00+00:00",
                                "caption": "hello",
                                "like_count": 10,
                                "comments_count": 1,
                                "media_type": "IMAGE",
                                "media_url": "https://example.com/a.jpg",
                                "followers_count": 100,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (cache_dir / "old_roster.json").write_text(
                json.dumps(
                    {
                        "brand_name": "OLD ROSTER",
                        "posts": [
                            {
                                "brand_name": "OLD ROSTER",
                                "timestamp": "2026-11-01T12:00:00+00:00",
                                "caption": "stale",
                                "like_count": 5,
                                "comments_count": 0,
                                "media_type": "IMAGE",
                                "media_url": "https://example.com/b.jpg",
                                "followers_count": 50,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            handles = pd.DataFrame(
                {
                    "brand_name": ["KEEP BRAND", "MISSING BRAND"],
                    "instagram_handle": ["keep", "missing"],
                    "verified_status": ["manually_verified", "manually_verified"],
                }
            )
            output = tmp_root / "clean.parquet"
            import src.fetch_brand_social as social

            original_cache_dir = social.CACHE_DIR
            social.CACHE_DIR = cache_dir
            try:
                # cache_file uses default CACHE_DIR bound at definition time unless passed;
                # patch cache_file temporarily to point at tmp cache_dir.
                orig_cache_file = social.cache_file
                social.cache_file = lambda brand, d=cache_dir: orig_cache_file(brand, d)
                try:
                    frame = rebuild_from_cache(handles, output)
                finally:
                    social.cache_file = orig_cache_file
            finally:
                social.CACHE_DIR = original_cache_dir

            self.assertEqual(frame["brand_name"].tolist(), ["KEEP BRAND"])

    def test_targeted_refresh_preserves_other_brand_caches_in_clean_output(self):
        import src.fetch_brand_social as social

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache_dir = root / "ig_cache"
            cache_dir.mkdir()
            handles_path = root / "handles.csv"
            output_path = root / "clean.parquet"
            handles = pd.DataFrame(
                [
                    {
                        "brand_name": "CORSI DESIGN",
                        "instagram_handle": "corsidesign",
                        "verified_status": "verified",
                    },
                    {
                        "brand_name": "VITRA",
                        "instagram_handle": "vitra",
                        "verified_status": "verified",
                    },
                ]
            )
            handles.to_csv(handles_path, index=False)
            for brand, timestamp in [
                ("CORSI DESIGN", "2026-08-27T08:20:52+00:00"),
                ("VITRA", "2026-11-20T08:20:52+00:00"),
            ]:
                social.atomic_write_json(
                    {
                        "brand_name": brand,
                        "collection_complete": True,
                        "posts": [
                            {
                                "brand_name": brand,
                                "timestamp": timestamp,
                                "caption": "existing",
                                "like_count": 1,
                                "comments_count": 0,
                                "media_type": "IMAGE",
                                "media_url": f"https://example.com/{brand}.jpg",
                                "followers_count": 100,
                            }
                        ],
                    },
                    social.cache_file(brand, cache_dir),
                )

            refreshed = {
                "brand_name": "CORSI DESIGN",
                "cached_at": "2026-11-25T00:00:00+00:00",
                "collection_complete": True,
                "posts": [
                    {
                        "brand_name": "CORSI DESIGN",
                        "timestamp": "2026-11-24T08:20:52+00:00",
                        "caption": "new",
                        "like_count": 2,
                        "comments_count": 1,
                        "media_type": "IMAGE",
                        "media_url": "https://example.com/corsi-new.jpg",
                        "followers_count": 101,
                    }
                ],
            }
            argv = [
                "fetch_brand_social.py",
                "--handles",
                str(handles_path),
                "--output",
                str(output_path),
                "--brand",
                "CORSI DESIGN",
                "--refresh",
            ]
            with patch("src.fetch_brand_social.CACHE_DIR", cache_dir), patch(
                "src.fetch_brand_social.collect_graph_brand", return_value=refreshed
            ) as collect, patch(
                "src.fetch_brand_social.time.sleep"
            ), patch.dict(
                os.environ,
                {
                    "INSTAGRAM_ACCESS_TOKEN": "test-token",
                    "IG_BUSINESS_ACCOUNT_ID": "test-account",
                },
            ), patch.object(sys, "argv", argv):
                social.main()

            collect.assert_called_once()
            result = pd.read_parquet(output_path)
            self.assertEqual(set(result["brand_name"]), {"CORSI DESIGN", "VITRA"})
            self.assertIn(
                "new",
                result.loc[result["brand_name"] == "CORSI DESIGN", "caption"].tolist(),
            )
            self.assertIn(
                "existing",
                result.loc[result["brand_name"] == "VITRA", "caption"].tolist(),
            )

    def test_public_ugc_aggregates_do_not_retain_post_or_author_identifiers(self):
        import src.fetch_public_ugc as public_ugc

        result = public_ugc._aggregate_media(
            [
                {
                    "id": "post-id",
                    "username": "public-user",
                    "text": "Herman Miller chair",
                    "timestamp": "2026-11-25T08:20:52+00:00",
                    "like_count": 12,
                    "comments_count": 3,
                }
            ],
            brand="HERMAN MILLER",
            platform="threads_keyword",
            query="Herman Miller",
            collected_at="2026-11-27T00:00:00+00:00",
            sample_limit=100,
        )

        self.assertEqual(result[0]["sampled_post_count"], 1)
        self.assertEqual(result[0]["likes_sum"], 12)
        self.assertNotIn("id", result[0])
        self.assertNotIn("username", result[0])
        self.assertNotIn("text", result[0])

    def test_instagram_ugc_refuses_to_exceed_rolling_hashtag_limit(self):
        import src.fetch_public_ugc as public_ugc

        class FakeResponse:
            status_code = 200
            headers = {}

            def json(self):
                return {
                    "data": [
                        {"id": str(index), "name": f"existing{index}"}
                        for index in range(25)
                    ]
                }

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append(url)
                return FakeResponse()

        queries = pd.DataFrame(
            {
                "brand_name": [f"BRAND {index}" for index in range(8)],
                "instagram_hashtag": [f"newtag{index}" for index in range(8)],
                "threads_query": ["" for _ in range(8)],
                "threads_match_terms": ["" for _ in range(8)],
            }
        )
        session = FakeSession()

        with self.assertRaisesRegex(public_ugc.UGCRequestError, "30-hashtag limit"):
            public_ugc.fetch_instagram_ugc(
                queries,
                token="test-token",
                account_id="test-account",
                graph_version="v27.0",
                session=session,
            )
        self.assertEqual(len(session.calls), 1)
        self.assertIn("recently_searched_hashtags", session.calls[0])

    def test_public_ugc_api_errors_do_not_echo_secret_response_text(self):
        import src.fetch_public_ugc as public_ugc

        class FakeResponse:
            status_code = 401
            headers = {}

            def json(self):
                return {
                    "error": {
                        "code": 190,
                        "message": "expired test-token-secret",
                    }
                }

        class FakeSession:
            def get(self, *_args, **_kwargs):
                return FakeResponse()

        with self.assertRaises(public_ugc.UGCRequestError) as raised:
            public_ugc.graph_get(
                FakeSession(),
                url="https://graph.example.test/me",
                params={"fields": "id"},
                token="test-token-secret",
                platform="Instagram",
            )
        self.assertNotIn("test-token-secret", str(raised.exception))
        self.assertEqual(raised.exception.error_code, 190)

    def test_rolling_origin_backtest_reports_multiple_origins_and_horizons(self):
        from src.rolling_origin_backtest import evaluate_rolling_origins

        weeks = pd.date_range("2025-01-05", periods=60, freq="7D")
        frame = pd.DataFrame(
            {
                "week": weeks,
                "brand_name": "BRAND",
                "trend_interest": np.linspace(1.0, 20.0, len(weeks)),
            }
        )

        metrics = evaluate_rolling_origins(
            frame,
            origins=4,
            stride=4,
            min_train_weeks=20,
            include_chronos=False,
        )

        self.assertEqual(set(metrics["horizon_weeks"]), {4, 8, 12})
        self.assertEqual(metrics["origin"].nunique(), 4)
        self.assertEqual(
            set(metrics["model"]),
            {"Persistence", "Seasonal_Naive", "Drift_13w"},
        )
        self.assertEqual(
            len(metrics[metrics["brand_name"] == "__ALL__"]),
            4 * 3 * 3,
        )


if __name__ == "__main__":
    unittest.main()
