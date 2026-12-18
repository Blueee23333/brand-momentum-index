"""Fast invariant tests for the Trends-only BMI pipeline.

Run from the repository root:
    python -m unittest tests.test_bmi_pipeline -v
"""

from __future__ import annotations

import unittest

import numpy as np
import pandas as pd

from src.bmi import config, features as feat_mod, forecast as fc, io


class TestPanelAndSplit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trends = io.load_trends()
        cls.feats = pd.read_parquet(config.ensure_output_dir() / config.FEATURES_PARQUET)
        cls.feats["week"] = pd.to_datetime(cls.feats["week"])
        cls.panel = fc.prepare_panel(cls.feats)

    def test_panel_shape(self):
        self.assertEqual(self.trends.shape, (160, 30))
        self.assertTrue((self.trends.index.to_series().diff().dropna() == pd.Timedelta(days=7)).all())

    def test_every_series_self_normalised(self):
        self.assertTrue(np.allclose(self.trends.max().to_numpy(), 100.0))

    def test_chronological_split(self):
        for h in (1, 4):
            split = fc.build_split(self.panel, h)
            weeks = np.sort(self.trends.index.unique())
            cut = 128
            self.assertLess(split.train["week_idx"].max() + h, cut)
            self.assertGreaterEqual(split.test["week_idx"].min(), cut)
            self.assertTrue((split.test["week_idx"] + h < len(weeks)).all())
            self.assertLess(split.train["week"].max(), split.test["week"].min())

    def test_persistence_is_last_value(self):
        split = fc.build_split(self.panel, 1)
        pred = fc.predict_persistence(split)
        self.assertTrue(np.allclose(pred, split.test["x_raw"].to_numpy()))


class TestFeatureCausality(unittest.TestCase):
    def test_velocity_uses_past_only(self):
        s = pd.Series(np.arange(1, 41, dtype=float), index=pd.date_range("2024-01-07", periods=40, freq="7D"))
        f = feat_mod.brand_features(s, "A")
        # velocity_4w at t is x_smooth[t] - x_smooth[t-4]; mutate the future and
        # confirm earlier values are unchanged.
        s2 = s.copy()
        s2.iloc[30:] = 999.0
        f2 = feat_mod.brand_features(s2, "A")
        pd.testing.assert_series_equal(f["velocity_4w"].iloc[:30], f2["velocity_4w"].iloc[:30])

    def test_level_percentile_bounds(self):
        s = pd.Series(np.random.default_rng(0).normal(50, 10, 80), index=pd.date_range("2024-01-07", periods=80, freq="7D"))
        f = feat_mod.brand_features(s, "A")
        vals = f["level_pct"].dropna()
        self.assertTrue(((vals >= 0) & (vals <= 100)).all())


class TestBMI(unittest.TestCase):
    def test_bmi_bounds_and_components(self):
        path = config.ensure_output_dir() / config.BMI_WEEKLY_PARQUET
        if not path.exists():
            self.skipTest("BMI outputs not generated yet")
        bw = pd.read_parquet(path)
        self.assertTrue(((bw["bmi"] >= 0) & (bw["bmi"] <= 100)).all())
        for c in ("c_demand", "c_velocity", "c_accel", "c_peer", "c_shift"):
            self.assertTrue(((bw[c] >= 0) & (bw[c] <= 100)).all(), c)
        # Each week must contain all 30 brands ranked.
        counts = bw.groupby("week")["brand_name"].nunique()
        self.assertTrue((counts == 30).all())


class TestPCATrainOnly(unittest.TestCase):
    def test_pca_fit_ignores_test_rows(self):
        from src.bmi import bmi as bmi_mod

        rng = np.random.default_rng(0)
        cols = ["c_demand", "c_velocity", "c_accel", "c_peer", "c_shift"]
        X = pd.DataFrame(rng.uniform(0, 100, (200, 5)), columns=cols)
        train = np.arange(200) < 128

        s1, info1 = bmi_mod._pca_composite(X, train)
        X2 = X.copy()
        X2.loc[~train, :] = rng.uniform(0, 1000, (72, 5))
        s2, info2 = bmi_mod._pca_composite(X2, train)

        self.assertEqual(info1["n_train_rows"], 128)
        for col in cols:
            self.assertAlmostEqual(info1["loadings_train"][col], info2["loadings_train"][col], places=10)
        self.assertAlmostEqual(info1["score_min_train"], info2["score_min_train"], places=10)
        self.assertAlmostEqual(info1["score_max_train"], info2["score_max_train"], places=10)
        np.testing.assert_allclose(s1[train].to_numpy(), s2[train].to_numpy())


class TestTargets(unittest.TestCase):
    def _predictions(self, rng, n_origins=10, brands=("A", "B", "C")):
        rows = []
        origins = pd.date_range("2026-04-19", periods=n_origins, freq="7D")
        for origin in origins:
            for brand in brands:
                y = float(rng.uniform(0, 100))
                rows.append({"model": "M1", "horizon": 1, "brand_name": brand, "origin_week": origin,
                             "y_true": y, "y_pred": y + float(rng.normal(0, 5))})
        return pd.DataFrame(rows)

    def test_identical_models_have_zero_bootstrap_difference(self):
        from src.bmi import targets as tg

        pred = self._predictions(np.random.default_rng(3))
        res = tg.paired_bootstrap(pred, "M1", "M1", 1, n_boot=200)
        self.assertAlmostEqual(res["rmse_diff_a_minus_b"], 0.0)
        self.assertLessEqual(res["ci95_low"], 0.0)
        self.assertGreaterEqual(res["ci95_high"], 0.0)

    def test_gain_target_flags_small_improvement(self):
        from src.bmi import targets as tg

        metrics = pd.DataFrame({
            "model": ["Persistence", "LSTM", "GRU"],
            "horizon": [1, 1, 1],
            "rmse": [10.0, 9.8, 8.0],
            "vel_spearman_cs": [np.nan, 0.4, 0.5],
            "direction_accuracy": [np.nan, 0.6, 0.7],
        })
        chk = tg.target_check(metrics)
        gain = chk[chk["metric"].str.contains("gain")].set_index("model")
        self.assertFalse(bool(gain.loc["LSTM", "met"]))  # 2% gain < 5% target
        self.assertTrue(bool(gain.loc["GRU", "met"]))    # 20% gain >= 5% target


class TestPretrainedCausality(unittest.TestCase):
    def test_chronos_forecast_uses_only_past_values(self):
        rng = np.random.default_rng(1)
        weeks = pd.date_range("2024-01-07", periods=40, freq="7D")
        panel_a = pd.DataFrame({
            "week": np.repeat(weeks, 2),
            "brand_name": np.tile(["A", "B"], 40),
            "x_raw": rng.uniform(0, 100, 80),
        })
        panel_b = panel_a.copy()
        future = panel_b["week"] > weeks[30]
        panel_b.loc[future, "x_raw"] = rng.uniform(0, 100, int(future.sum()))

        pa = fc.predict_chronos(panel_a, 2, weeks[30])
        pb = fc.predict_chronos(panel_b, 2, weeks[30])
        # The origin at week 30 (target week 32) must not see anything after week 30.
        for brand in ("A", "B"):
            self.assertAlmostEqual(pa[(brand, weeks[32])], pb[(brand, weeks[32])], places=4)


if __name__ == "__main__":
    unittest.main()
