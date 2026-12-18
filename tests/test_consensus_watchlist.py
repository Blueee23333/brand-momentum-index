"""Unit tests for the multi-lens consensus watchlist synthesis."""

from __future__ import annotations

import unittest

from src.build_consensus_watchlist import build_consensus


class TestConsensusWatchlist(unittest.TestCase):
    def test_consensus_covers_all_30_canonical_brands(self):
        df, summary = build_consensus()
        self.assertEqual(len(df), 30)
        self.assertEqual(df["brand_name"].nunique(), 30)
        self.assertEqual(summary["n_brands"], 30)
        self.assertIn("JELLYCAT", set(df["brand_name"]))
        self.assertIn("STANLEY", set(df["brand_name"]))

    def test_consensus_score_bounds_and_nullable_deep_rank(self):
        df, _ = build_consensus()
        self.assertTrue(((df["consensus_score"] >= 0.0) & (df["consensus_score"] <= 100.0)).all())
        self.assertTrue((df["lenses_observed"] >= 2).all())
        self.assertEqual(sorted(df["consensus_rank"].tolist())[0], 1)


if __name__ == "__main__":
    unittest.main()
