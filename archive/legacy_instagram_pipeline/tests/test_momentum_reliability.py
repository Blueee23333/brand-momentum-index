import unittest

import numpy as np
import pandas as pd

from src.build_momentum_index import add_alerts, target_window_fit_mask
from src.forecast_and_backtest import build_watchlist, evaluate
from src.sample_and_fetch_trends import validate_anchored_matrix


class MomentumReliabilityTests(unittest.TestCase):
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
        self.assertEqual(result["top_driving_signal"], "Not estimated")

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
        self.assertEqual(result.loc[0, "top_driving_signal"], "Insufficient evidence")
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

    def test_index_fit_excludes_targets_that_extend_past_cutoff(self):
        weeks = pd.date_range("2026-01-04", periods=4, freq="7D")
        frame = pd.DataFrame({"week": weeks})
        cutoff = weeks[2]
        requested = pd.Series([True, True, True, False])

        result = target_window_fit_mask(frame, requested, cutoff)

        self.assertEqual(result.tolist(), [True, False, False, False])


if __name__ == "__main__":
    unittest.main()
