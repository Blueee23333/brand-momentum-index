"""Models for the v2 momentum experiment.

Every model predicts the same quantitative target ``y_h(t)`` (log-ratio of the
next h weeks of search interest to the last h weeks) and is trained only on
origins whose target window ends on or before the training cutoff.

Baselines (no learning):      ZeroChange, SeasonalNaive, MomentumContinuation
Composite indices (course):   EqualWeightIndex, PCAIndex  (calibrated to y on train)
Supervised ML:                Ridge, GradientBoosting
Statistical / deep (optional; need extra packages, run locally):
                              SARIMAX (statsmodels), Prophet (prophet),
                              LSTM (torch), Chronos-2 (chronos-forecasting, pre-trained)
"""

from __future__ import annotations

import logging
from typing import Callable, Dict, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LinearRegression, RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

LOG = logging.getLogger("momentum_models_v2")
INDEX_SIGNALS = ("mom_4w", "mom_8w", "mom_12w", "yoy_momentum")


# ------------------------------------------------------------------ baselines
def zero_change(train: pd.DataFrame, test: pd.DataFrame, horizon: int, **_) -> np.ndarray:
    """Persistence: interest stays at its recent level (y = 0)."""
    return np.zeros(len(test))


def seasonal_naive(train: pd.DataFrame, test: pd.DataFrame, horizon: int, **_) -> np.ndarray:
    """Last year's realised change over the same calendar window."""
    return test["yoy_momentum"].to_numpy(float)


def momentum_continuation(train: pd.DataFrame, test: pd.DataFrame, horizon: int, **_) -> np.ndarray:
    """Recent h-week momentum continues unchanged."""
    col = f"mom_{horizon}w" if f"mom_{horizon}w" in test else "mom_8w"
    return test[col].to_numpy(float)


# ---------------------------------------------------------- composite indices
class CompositeIndex:
    """Unsupervised composite of momentum signals, then a 1-D linear calibration.

    ``kind='equal'`` averages training-standardised signals; ``kind='pca'`` uses
    the first principal component (sign aligned so higher = stronger target on
    the training set).  The calibration y ~ a + b*index is fitted on training
    rows only, which gives the index a quantitative target and makes MAE and
    direction comparable with the other models.
    """

    def __init__(self, kind: str, signals: Sequence[str] = INDEX_SIGNALS):
        self.kind, self.signals = kind, list(signals)

    def fit(self, train: pd.DataFrame) -> "CompositeIndex":
        x = train[self.signals].to_numpy(float)
        self.scaler = StandardScaler().fit(x)
        z = self.scaler.transform(x).clip(-6, 6)
        if self.kind == "pca":
            self.pca = PCA(n_components=1, random_state=42).fit(z)
            self.explained_variance = float(self.pca.explained_variance_ratio_[0])
        raw = self._raw(z)
        y = train["target"].to_numpy(float)
        self.sign = 1.0 if np.corrcoef(raw, y)[0, 1] >= 0 else -1.0
        self.calib = LinearRegression().fit((self.sign * raw)[:, None], y)
        return self

    def _raw(self, z: np.ndarray) -> np.ndarray:
        return self.pca.transform(z)[:, 0] if self.kind == "pca" else z.mean(axis=1)

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        z = self.scaler.transform(frame[self.signals].to_numpy(float)).clip(-6, 6)
        return self.sign * self._raw(z)

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        return self.calib.predict(self.score(frame)[:, None])

    def loadings(self) -> Dict[str, float]:
        if self.kind == "pca":
            weights = self.sign * self.pca.components_[0]
        else:
            weights = self.sign * np.repeat(1 / len(self.signals), len(self.signals))
        return dict(zip(self.signals, map(float, weights)))


class MomentumIndex:
    """Descriptive Brand Momentum Index (course brief: PCA combines correlated
    signals into one weighted momentum score).

    First principal component of the standardised *current* search-momentum
    signals, signed so that higher = stronger recent momentum, and expressed on
    a T-score scale fitted on the training window: 50 = a typical week, every 10
    points = one standard deviation, clipped to 0-100.  (A percentile scale was
    tried first; it squashed the many brands now in the bottom tail to 0-4 and
    hid their week-to-week changes.)
    Unlike ``CompositeIndex`` it is not calibrated to the future target: it
    describes where momentum is now.  Its relation to future change is measured
    separately (it is negative: momentum in these series mean-reverts).
    """

    SIGNALS = ("mom_4w", "mom_8w", "mom_12w", "level_z")

    def fit(self, frame: pd.DataFrame) -> "MomentumIndex":
        x = frame[list(self.SIGNALS)].to_numpy(float)
        self.scaler = StandardScaler().fit(x)
        z = self.scaler.transform(x).clip(-6, 6)
        self.pca = PCA(n_components=1, random_state=42).fit(z)
        w = self.pca.components_[0]
        self.sign = 1.0 if w[list(self.SIGNALS).index("mom_8w")] >= 0 else -1.0
        fit = self.sign * self.pca.transform(z)[:, 0]
        self.mu, self.sd = float(fit.mean()), float(fit.std()) or 1.0
        self.explained_variance = float(self.pca.explained_variance_ratio_[0])
        return self

    def raw(self, frame: pd.DataFrame) -> np.ndarray:
        z = self.scaler.transform(frame[list(self.SIGNALS)].to_numpy(float)).clip(-6, 6)
        return self.sign * self.pca.transform(z)[:, 0]

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        """T-score: 50 + 10 * standardised raw score, clipped to 0-100."""
        return np.clip(50.0 + 10.0 * (self.raw(frame) - self.mu) / self.sd, 0.0, 100.0)

    def loadings(self) -> Dict[str, float]:
        return dict(zip(self.SIGNALS, map(float, self.sign * self.pca.components_[0])))


def equal_weight_index(train, test, horizon, **_):
    return CompositeIndex("equal").fit(train).predict(test)


def pca_index(train, test, horizon, **_):
    return CompositeIndex("pca").fit(train).predict(test)


# ------------------------------------------------------------ supervised ML
def ridge(train, test, horizon, features: Sequence[str], **_):
    model = make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 4, 25)))
    model.fit(train[list(features)].to_numpy(float), train["target"].to_numpy(float))
    return model.predict(test[list(features)].to_numpy(float))


def gradient_boosting(train, test, horizon, features: Sequence[str], seed: int = 42, **_):
    model = HistGradientBoostingRegressor(
        max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=40,
        l2_regularization=1.0, random_state=seed,
    )
    model.fit(train[list(features)].to_numpy(float), train["target"].to_numpy(float))
    return model.predict(test[list(features)].to_numpy(float))


# ------------------------------------------------ helpers for series models
def _target_from_path(path_raw: np.ndarray, past_raw: np.ndarray) -> float:
    """Convert a forecast path of raw interest into the y_h target scale."""
    future = float(np.mean(np.clip(path_raw, 0, None)))
    return float(np.log1p(future) - np.log1p(np.mean(past_raw)))


def _series_loop(
    trends: pd.DataFrame, test: pd.DataFrame, horizon: int,
    forecast_fn: Callable[[np.ndarray, pd.DatetimeIndex, int], np.ndarray],
    name: str,
) -> np.ndarray:
    """Refit a per-brand forecaster at every test origin (rolling origin)."""
    raw = trends.to_numpy(float)
    cols = {b: i for i, b in enumerate(trends.columns)}
    out = np.full(len(test), np.nan)
    for pos, (brand, t) in enumerate(zip(test["brand_name"], test["origin_idx"])):
        series = raw[: t + 1, cols[brand]]
        try:
            path = forecast_fn(series, trends.index[: t + 1], horizon)
        except Exception as exc:  # pragma: no cover - library specific
            LOG.warning("%s failed for %s at %s: %s", name, brand, t, exc)
            path = np.repeat(series[-horizon:].mean(), horizon)
        out[pos] = _target_from_path(path, series[-horizon:])
    return out


# ---------------------------------------------------------------- SARIMAX
def sarimax(train, test, horizon, trends: pd.DataFrame, **_):
    from statsmodels.tsa.statespace.sarimax import SARIMAX
    import warnings

    def fc(series, weeks, h):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            res = SARIMAX(np.log1p(series), order=(1, 1, 1), trend="n",
                          enforce_stationarity=False,
                          enforce_invertibility=False).fit(disp=False)
        return np.expm1(np.asarray(res.forecast(h)))

    return _series_loop(trends, test, horizon, fc, "SARIMAX")


# ---------------------------------------------------------------- Prophet
def prophet(train, test, horizon, trends: pd.DataFrame, **_):
    from prophet import Prophet

    logging.getLogger("cmdstanpy").setLevel(logging.WARNING)
    logging.getLogger("prophet").setLevel(logging.WARNING)

    def fc(series, weeks, h):
        df = pd.DataFrame({"ds": weeks, "y": np.log1p(series)})
        m = Prophet(yearly_seasonality=True, weekly_seasonality=False,
                    daily_seasonality=False, changepoint_prior_scale=0.05)
        m.fit(df)
        future = m.make_future_dataframe(periods=h, freq="7D", include_history=False)
        return np.expm1(m.predict(future)["yhat"].to_numpy())

    return _series_loop(trends, test, horizon, fc, "Prophet")


# ------------------------------------------------------------------- LSTM
LSTM_LOOKBACK = 16


def _lstm_inputs(trends: pd.DataFrame, social_wide: Optional[Dict[str, np.ndarray]],
                 stats_end_idx: int) -> np.ndarray:
    """Per-week, per-brand input channels: standardised log level and weekly change
    (+ optional social channels).  Shape: weeks x brands x channels."""
    logs = np.log1p(trends.to_numpy(float))
    hist = logs[: stats_end_idx + 1]
    z = (logs - hist.mean(0)) / np.where(hist.std(0) < 1e-8, 1, hist.std(0))
    d = np.vstack([np.zeros((1, logs.shape[1])), np.diff(logs, axis=0)])
    channels = [z, d]
    if social_wide is not None:
        for key in ("is_active_week", "post_count", "engagement_rate",
                    "nlp_hype_score", "visual_novelty_score"):
            arr = social_wide[key]
            if key == "post_count":
                arr = np.log1p(arr)
            ref = arr[: stats_end_idx + 1]
            sd = ref.std() if ref.std() > 1e-8 else 1.0
            channels.append((arr - ref.mean()) / sd)
    return np.stack(channels, axis=-1)


def lstm(train, test, horizon, trends: pd.DataFrame, cutoff_idx: int,
         social_wide: Optional[Dict[str, np.ndarray]] = None, epochs: int = 60,
         seed: int = 42, **_):
    """Pooled direct-horizon LSTM: 16-week input window -> y_h(t)."""
    import torch
    from torch import nn

    torch.manual_seed(seed)
    np.random.seed(seed)
    x_all = _lstm_inputs(trends, social_wide, cutoff_idx)
    cols = {b: i for i, b in enumerate(trends.columns)}

    def windows(frame):
        return np.stack([x_all[t - LSTM_LOOKBACK + 1 : t + 1, cols[b]]
                         for b, t in zip(frame["brand_name"], frame["origin_idx"])])

    xtr = torch.tensor(windows(train), dtype=torch.float32)
    ytr = torch.tensor(train["target"].to_numpy(float), dtype=torch.float32)

    class Net(nn.Module):
        def __init__(self, n_in):
            super().__init__()
            self.rnn = nn.LSTM(n_in, 32, batch_first=True)
            self.head = nn.Sequential(nn.Dropout(0.2), nn.Linear(32, 1))

        def forward(self, x):
            out, _ = self.rnn(x)
            return self.head(out[:, -1]).squeeze(-1)

    net = Net(xtr.shape[-1])
    opt = torch.optim.AdamW(net.parameters(), lr=3e-3, weight_decay=1e-3)
    loss_fn = nn.SmoothL1Loss(beta=0.2)
    gen = torch.Generator().manual_seed(seed)
    net.train()
    for _ in range(epochs):
        perm = torch.randperm(len(xtr), generator=gen)
        for i in range(0, len(xtr), 128):
            idx = perm[i : i + 128]
            loss = loss_fn(net(xtr[idx]), ytr[idx])
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
    net.eval()
    with torch.no_grad():
        return net(torch.tensor(windows(test), dtype=torch.float32)).numpy()


# --------------------------------------------------------------- Chronos-2
_CHRONOS = {}


def _chronos_pipeline():
    if "pipe" not in _CHRONOS:
        import torch
        from chronos import BaseChronosPipeline

        _CHRONOS["pipe"] = BaseChronosPipeline.from_pretrained(
            "amazon/chronos-2",
            device_map="cuda" if torch.cuda.is_available() else "cpu",
        )
    return _CHRONOS["pipe"]


def chronos2(train, test, horizon, trends: pd.DataFrame,
             social_long: Optional[pd.DataFrame] = None, **_):
    """Zero-shot pre-trained Chronos-2 (amazon/chronos-2), rolling origin.

    With ``social_long`` the weekly social features are passed as *past-only*
    covariates (columns in the context but not in a future frame), so no future
    social values are assumed.
    """
    pipe = _chronos_pipeline()
    raw = trends
    out = pd.Series(np.nan, index=test.index)
    cov_cols = ["post_count", "engagement_rate", "nlp_hype_score", "visual_novelty_score"]
    for t, group in test.groupby("origin_idx"):
        ctx = raw.iloc[: t + 1].reset_index().melt(
            id_vars="week", var_name="item_id", value_name="target")
        ctx = ctx[ctx["item_id"].isin(group["brand_name"])].rename(
            columns={"week": "timestamp"})
        if social_long is not None:
            soc = social_long.rename(columns={"brand_name": "item_id", "week": "timestamp"})
            ctx = ctx.merge(soc[["item_id", "timestamp", *cov_cols]],
                            on=["item_id", "timestamp"], how="left")
            ctx[cov_cols] = ctx[cov_cols].fillna(0.0)
        pred = pipe.predict_df(ctx, prediction_length=horizon, quantile_levels=[0.5],
                               id_column="item_id", timestamp_column="timestamp",
                               target="target")
        col = "0.5" if "0.5" in pred.columns else "predictions"
        for idx, brand in zip(group.index, group["brand_name"]):
            path = pred.loc[pred["item_id"] == brand, col].to_numpy(float)
            past = raw[brand].to_numpy(float)[t - horizon + 1 : t + 1]
            out[idx] = _target_from_path(path, past)
    return out.to_numpy()


# ------------------------------------------------------------------ registry
OPTIONAL_REQUIREMENTS = {
    "SARIMAX": "statsmodels",
    "Prophet": "prophet",
    "LSTM": "torch",
    "Chronos2": "chronos",
}


def available(module: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(module) is not None
