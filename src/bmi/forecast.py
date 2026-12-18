"""Step 3 — forecasting, baseline comparison and trend-velocity evaluation.

Protocol
--------
* Strict chronological 80/20 split on the 160-week panel: origins in the first
  128 weeks train, origins in the last 32 weeks test. No shuffling.
* Two direct horizons: h = 1 and h = 4 weeks.
* For every test origin *t* the model predicts search interest at *t+h* using
  only information available at *t*. The realised velocity is
  ``(x[t+h] - x[t]) / h``.
* Metrics: RMSE, MAE, MASE, cross-sectional Spearman (mean weekly rank
  correlation across brands), time-series Spearman (mean per-brand rank
  correlation), velocity RMSE/MAE, velocity Spearman and direction accuracy.

Baselines are always evaluated before the learned models.
"""

from __future__ import annotations

import logging
import os
import warnings
from dataclasses import dataclass

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from . import config, io

warnings.filterwarnings("ignore")
warnings.simplefilter("ignore")
logging.getLogger("prophet").setLevel(logging.ERROR)
logging.getLogger("cmdstanpy").setLevel(logging.ERROR)

# --------------------------------------------------------------------------
# Feature definitions
# --------------------------------------------------------------------------
MODEL_FEATURES = [
    "z_level",
    "level_pct",
    "vel_norm",
    "growth_4w",
    "accel_norm",
    "slope_norm",
    "momentum_ratio_4w",
    "vel_pct",
    "vel_z",
    "peer_vel_pct",
    "peer_level_pct",
    "spread_vs_peer",
    "z_lag1",
    "z_lag2",
    "z_lag4",
    "z_lag8",
    "vel_lag1",
    "vel_lag2",
    "vel_lag4",
    "vel_lag8",
    "woy_sin",
    "woy_cos",
    "trend_idx",
    "x_norm",
]

SEQ_CHANNELS = [
    "x_norm",
    "vel_norm",
    "accel_norm",
    "z_level_scaled",
    "growth_4w",
    "peer_vel_scaled",
    "woy_sin",
    "woy_cos",
]


@dataclass
class Split:
    train: pd.DataFrame
    test: pd.DataFrame
    full: pd.DataFrame
    cutoff_week: pd.Timestamp
    sd_by_brand: dict
    naive_mae_by_brand: dict


# --------------------------------------------------------------------------
# Data preparation
# --------------------------------------------------------------------------
def prepare_panel(features: pd.DataFrame) -> pd.DataFrame:
    feats = features.copy().sort_values(["brand_name", "week"]).reset_index(drop=True)
    weeks = np.sort(feats["week"].unique())
    cut, _ = io.train_test_split_index(len(weeks))
    cutoff_week = pd.Timestamp(weeks[cut])

    # Brand scaling parameters estimated on TRAIN ONLY (no leakage).
    train_mask = feats["week"] < cutoff_week
    stats = (
        feats.loc[train_mask]
        .groupby("brand_name")["x_raw"]
        .agg(["mean", "std"])
        .rename(columns={"mean": "brand_mean", "std": "brand_sd"})
    )
    stats["brand_sd"] = stats["brand_sd"].replace(0, np.nan).fillna(1.0)
    feats = feats.merge(stats, left_on="brand_name", right_index=True, how="left")

    # Naive one-step MAE on train, used for MASE.
    tmp = feats.sort_values(["brand_name", "week"]).copy()
    tmp["naive_abs"] = tmp.groupby("brand_name")["x_raw"].diff().abs()
    naive = tmp.loc[tmp["week"] < cutoff_week].groupby("brand_name")["naive_abs"].mean()

    # Scale-free features
    sd = feats["brand_sd"].replace(0, np.nan).fillna(1.0)
    feats["x_norm"] = (feats["x_raw"] - feats["brand_mean"]) / sd
    feats["vel_norm"] = feats["velocity_4w"] / sd
    feats["accel_norm"] = feats["accel_1w"] / sd
    feats["slope_norm"] = feats["slope_4w"] / sd
    feats["z_level_scaled"] = feats["z_level"] / 5.0
    feats["peer_vel_scaled"] = feats["peer_vel_pct"] / 100.0
    feats["brand_code"] = feats["brand_name"].astype("category").cat.codes.astype(float)

    feats = feats.sort_values(["brand_name", "week"]).reset_index(drop=True)
    feats.attrs["cutoff_week"] = cutoff_week
    feats.attrs["sd_by_brand"] = stats["brand_sd"].to_dict()
    feats.attrs["naive_mae_by_brand"] = naive.to_dict()
    return feats


def _with_targets(panel: pd.DataFrame, h: int) -> tuple[pd.DataFrame, int]:
    weeks = np.sort(panel["week"].unique())
    n = len(weeks)
    df = panel.copy()
    df["week_idx"] = df["week"].map({w: i for i, w in enumerate(weeks)})
    future = df[["brand_name", "week_idx", "x_raw"]].copy()
    future["week_idx"] = future["week_idx"] - h
    future = future.rename(columns={"x_raw": "y_level"})
    df = df.merge(future, on=["brand_name", "week_idx"], how="left")
    df["y_delta_norm"] = (df["y_level"] - df["x_raw"]) / df["brand_sd"]
    df["v_true"] = (df["y_level"] - df["x_raw"]) / h
    return df, n


def build_split(panel: pd.DataFrame, h: int) -> Split:
    df, n = _with_targets(panel, h)
    cut, _ = io.train_test_split_index(n)
    weeks = np.sort(panel["week"].unique())

    train = df[(df["week_idx"] + h < cut) & df["y_level"].notna()].copy()
    test = df[(df["week_idx"] >= cut) & (df["week_idx"] + h < n) & df["y_level"].notna()].copy()

    cutoff_week = pd.Timestamp(weeks[cut])
    return Split(
        train=train,
        test=test,
        full=df,
        cutoff_week=cutoff_week,
        sd_by_brand=panel.attrs["sd_by_brand"],
        naive_mae_by_brand=panel.attrs["naive_mae_by_brand"],
    )


# --------------------------------------------------------------------------
# Baseline models
# --------------------------------------------------------------------------
def predict_persistence(split: Split) -> np.ndarray:
    return split.test["x_raw"].to_numpy(dtype=float)


def predict_sarimax(panel: pd.DataFrame, h: int, cutoff_week: pd.Timestamp) -> pd.Series:
    """Per-brand SARIMAX with sequential state updates (no refitting per origin)."""
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    wide = panel.pivot(index="week", columns="brand_name", values="x_raw").sort_index()
    weeks = wide.index
    cut = int(np.searchsorted(weeks, cutoff_week))
    preds: dict[tuple[str, pd.Timestamp], float] = {}

    for brand in wide.columns:
        y = wide[brand].astype(float)
        train = y.iloc[:cut]
        order = (1, 1, 1) if len(train) >= 16 else (1, 0, 0)
        try:
            res = SARIMAX(
                train,
                order=order,
                trend="c",
                enforce_stationarity=False,
                enforce_invertibility=False,
            ).fit(disp=False, maxiter=200)
        except Exception:
            res = None

        if res is None:
            for i in range(cut, len(weeks)):
                tgt = i + h
                if tgt < len(weeks):
                    preds[(brand, weeks[tgt])] = float(y.iloc[i])
            continue

        for i in range(cut, len(weeks)):
            # Update the filter with the observed value at origin i.
            try:
                res = res.append(y.iloc[[i]], refit=False)
            except Exception:
                pass
            tgt = i + h
            if tgt >= len(weeks):
                break
            try:
                fc = float(np.asarray(res.forecast(steps=h))[-1])
                if not np.isfinite(fc):
                    fc = float(y.iloc[i])
            except Exception:
                fc = float(y.iloc[i])
            preds[(brand, weeks[tgt])] = fc

    out = pd.Series(preds)
    out.index.names = ["brand_name", "target_week"]
    return out


def predict_ets(panel: pd.DataFrame, h: int, cutoff_week: pd.Timestamp) -> pd.Series:
    """Holt linear trend baseline, refit every 8 test origins (cheap and stable)."""
    from statsmodels.tsa.holtwinters import ExponentialSmoothing

    wide = panel.pivot(index="week", columns="brand_name", values="x_raw").sort_index()
    weeks = wide.index
    cut = int(np.searchsorted(weeks, cutoff_week))
    preds: dict[tuple[str, pd.Timestamp], float] = {}

    for brand in wide.columns:
        y = wide[brand].astype(float)
        res = None
        last_fit = -99
        for i in range(cut, len(weeks)):
            tgt = i + h
            if tgt >= len(weeks):
                break
            if res is None or (i - last_fit) >= 8:
                hist = y.iloc[: i + 1]
                try:
                    res = ExponentialSmoothing(
                        hist, trend="add", seasonal=None, initialization_method="estimated"
                    ).fit(optimized=True)
                    last_fit = i
                except Exception:
                    res = None
            if res is None:
                preds[(brand, weeks[tgt])] = float(y.iloc[i])
            else:
                try:
                    preds[(brand, weeks[tgt])] = float(np.asarray(res.forecast(h))[-1])
                except Exception:
                    preds[(brand, weeks[tgt])] = float(y.iloc[i])

    out = pd.Series(preds)
    out.index.names = ["brand_name", "target_week"]
    return out


def _import_prophet():
    """Import Prophet with its bundled CmdStan runtime usable on Windows.

    Prophet ships a precompiled model and CmdStan binaries. CmdStanPy locates the
    bundled tbb.dll with ``where.exe``, whose output is localised (cp950 here) and
    cannot be decoded. Putting the tbb folder on PATH avoids that lookup.
    """
    import importlib.resources
    import os

    tbb = importlib.resources.files("prophet") / "stan_model" / "cmdstan-2.37.0" / "stan" / "lib" / "stan_math" / "lib" / "tbb"
    if os.path.isdir(str(tbb)) and str(tbb) not in os.environ.get("PATH", ""):
        os.environ["PATH"] = str(tbb) + os.pathsep + os.environ.get("PATH", "")
    from prophet import Prophet

    return Prophet


def predict_prophet(panel: pd.DataFrame, h: int, cutoff_week: pd.Timestamp) -> pd.Series:
    """Prophet with yearly seasonality, fitted once on train per brand."""
    try:
        Prophet = _import_prophet()
    except Exception:
        return pd.Series(dtype=float)

    wide = panel.pivot(index="week", columns="brand_name", values="x_raw").sort_index()
    weeks = wide.index
    cut = int(np.searchsorted(weeks, cutoff_week))
    preds: dict[tuple[str, pd.Timestamp], float] = {}
    n_ok = 0

    for brand in wide.columns:
        y = wide[brand].astype(float)
        train = pd.DataFrame({"ds": weeks[:cut], "y": y.iloc[:cut].to_numpy()})
        try:
            m = Prophet(
                yearly_seasonality="auto",
                weekly_seasonality=False,
                daily_seasonality=False,
                uncertainty_samples=0,
            )
            try:
                m.fit(train, show_progress=False)
            except TypeError:
                # cmdstanpy >= 0.10 removed show_progress from optimize();
                # a failed fit can leave the instance unusable, so rebuild it.
                m = Prophet(
                    yearly_seasonality="auto",
                    weekly_seasonality=False,
                    daily_seasonality=False,
                    uncertainty_samples=0,
                )
                m.fit(train)
            fc = m.predict(pd.DataFrame({"ds": weeks}))
            fc = fc.set_index("ds")["yhat"].clip(0, 100)
            n_ok += 1
        except Exception:
            # Legitimate fallback: flat persistence from the last training value.
            # Never fall back to realised future values (that would leak).
            fc = pd.Series(float(train["y"].iloc[-1]), index=weeks)

        for i in range(cut, len(weeks)):
            tgt = i + h
            if tgt >= len(weeks):
                break
            preds[(brand, weeks[tgt])] = float(fc.iloc[tgt])

    if n_ok == 0:
        return pd.Series(dtype=float)
    out = pd.Series(preds)
    out.index.names = ["brand_name", "target_week"]
    out.attrs["n_prophet_fits"] = n_ok
    return out


_CHRONOS = None


def _chronos_pipeline():
    """Load the pre-trained Chronos-Bolt weights once (zero-shot, CPU)."""
    global _CHRONOS
    if _CHRONOS is None:
        import os
        os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
        import torch
        from chronos import BaseChronosPipeline

        torch.manual_seed(config.SEED)
        _CHRONOS = BaseChronosPipeline.from_pretrained(
            config.PRETRAINED_MODEL_ID, device_map="cpu", dtype=torch.float32
        )
    return _CHRONOS


def _chronos_median(contexts: list[np.ndarray], h: int) -> np.ndarray:
    """Median forecast h steps ahead for each context (values up to the origin only)."""
    import torch

    pipe = _chronos_pipeline()
    tensors = [torch.tensor(c, dtype=torch.float32) for c in contexts]
    quantiles, _ = pipe.predict_quantiles(tensors, prediction_length=h, quantile_levels=[0.5])
    return quantiles[:, h - 1, 0].numpy().astype(float)


def predict_chronos(panel: pd.DataFrame, h: int, cutoff_week: pd.Timestamp) -> pd.Series:
    """Zero-shot Chronos-Bolt forecasts for every test origin (no fitting, no future values)."""
    wide = panel.pivot(index="week", columns="brand_name", values="x_raw").sort_index()
    weeks = wide.index
    cut = int(np.searchsorted(weeks, cutoff_week))
    preds: dict[tuple[str, pd.Timestamp], float] = {}
    for i in range(cut, len(weeks)):
        tgt = i + h
        if tgt >= len(weeks):
            break
        contexts = [wide[b].iloc[: i + 1].to_numpy(dtype=float) for b in wide.columns]
        medians = _chronos_median(contexts, h)
        for brand, value in zip(wide.columns, medians):
            preds[(brand, weeks[tgt])] = float(np.clip(value, 0, 100))
    out = pd.Series(preds)
    out.index.names = ["brand_name", "target_week"]
    return out


# --------------------------------------------------------------------------
# Learned models
# --------------------------------------------------------------------------
def _xy(df: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    X = df[MODEL_FEATURES + ["brand_code"]].fillna(0.0).astype(float)
    y = df["y_delta_norm"].to_numpy(dtype=float)
    return X, y


def _time_validation_mask(train: pd.DataFrame, frac: float = 0.20) -> np.ndarray:
    origins = np.sort(train["week_idx"].unique())
    cut = origins[int(len(origins) * (1 - frac))]
    return (train["week_idx"] >= cut).to_numpy()


def _fit_tree_model(train: pd.DataFrame, kind: str = "xgboost"):
    """Fit a pooled gradient-boosting model on a labelled origin table."""
    Xtr, ytr = _xy(train)
    val = _time_validation_mask(train)
    fit_idx = ~val
    if fit_idx.sum() < 50:
        fit_idx = np.ones(len(Xtr), dtype=bool)
        val = np.zeros(len(Xtr), dtype=bool)

    if kind == "xgboost":
        from xgboost import XGBRegressor

        model = XGBRegressor(
            n_estimators=800,
            learning_rate=0.03,
            max_depth=4,
            subsample=0.8,
            colsample_bytree=0.8,
            reg_lambda=1.0,
            min_child_weight=3,
            random_state=config.SEED,
            n_jobs=1,
            early_stopping_rounds=50 if val.any() else None,
        )
        if val.any():
            model.fit(Xtr[fit_idx], ytr[fit_idx], eval_set=[(Xtr[val], ytr[val])], verbose=False)
        else:
            model.fit(Xtr, ytr, verbose=False)
    elif kind == "lightgbm":
        import lightgbm as lgb

        model = lgb.LGBMRegressor(
            n_estimators=800,
            learning_rate=0.03,
            num_leaves=15,
            subsample=0.8,
            colsample_bytree=0.8,
            reg_lambda=1.0,
            min_child_samples=20,
            random_state=config.SEED,
            n_jobs=1,
            verbose=-1,
        )
        if val.any():
            model.fit(
                Xtr[fit_idx],
                ytr[fit_idx],
                eval_set=[(Xtr[val], ytr[val])],
                callbacks=[lgb.early_stopping(50, verbose=False)],
            )
        else:
            model.fit(Xtr, ytr)
    else:
        from sklearn.ensemble import HistGradientBoostingRegressor

        model = HistGradientBoostingRegressor(
            max_iter=500,
            learning_rate=0.05,
            max_depth=4,
            l2_regularization=1.0,
            early_stopping=True,
            validation_fraction=0.2,
            random_state=config.SEED,
        )
        model.fit(Xtr, ytr)
    return model


def predict_tree(split: Split, kind: str = "xgboost") -> np.ndarray:
    model = _fit_tree_model(split.train, kind)
    Xte, _ = _xy(split.test)
    delta = model.predict(Xte)
    return split.test["x_raw"].to_numpy(dtype=float) + delta * split.test["brand_sd"].to_numpy(dtype=float)


def _sequence_dataset(
    full: pd.DataFrame, select_index: set, seq_len: int, channels: list[str]
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build sequences over the full panel, keeping only selected target rows.

    Using the full panel (not the split subset) means a test-origin sequence can
    look back into training history, which is legitimate and avoids losing the
    first ``seq_len`` test weeks per brand.
    """
    X_list, y_list, pos_list, week_list = [], [], [], []
    for _, g in full.groupby("brand_name", sort=False):
        g = g.sort_values("week_idx")
        arr = g[channels].fillna(0.0).to_numpy(dtype=np.float32)
        target = g["y_delta_norm"].to_numpy(dtype=np.float32)
        idx = g.index.to_numpy()
        wks = g["week_idx"].to_numpy()
        for i in range(seq_len - 1, len(g)):
            if idx[i] in select_index:
                X_list.append(arr[i - seq_len + 1 : i + 1])
                y_list.append(target[i])
                pos_list.append(idx[i])
                week_list.append(wks[i])
    if not X_list:
        return (
            np.empty((0, seq_len, len(channels)), dtype=np.float32),
            np.empty(0, dtype=np.float32),
            np.empty(0, dtype=int),
            np.empty(0, dtype=int),
        )
    return (
        np.stack(X_list),
        np.array(y_list, dtype=np.float32),
        np.array(pos_list, dtype=int),
        np.array(week_list, dtype=int),
    )


def predict_sequence(split: Split, kind: str = "lstm", seq_len: int = 12, epochs: int = 220) -> np.ndarray:
    import torch
    import torch.nn as nn

    torch.manual_seed(config.SEED)
    np.random.seed(config.SEED)
    torch.set_num_threads(1)

    Xtr, ytr, _, tr_week = _sequence_dataset(
        split.full, set(split.train.index), seq_len, SEQ_CHANNELS
    )
    Xte, _, te_pos, _ = _sequence_dataset(
        split.full, set(split.test.index), seq_len, SEQ_CHANNELS
    )
    if len(Xtr) < 100 or len(Xte) == 0:
        return split.test["x_raw"].to_numpy(dtype=float)

    # Chronological validation tail (by origin week, across all brands).
    origins = np.sort(np.unique(tr_week))
    vcut = origins[int(len(origins) * 0.85)] if len(origins) > 2 else origins[-1] + 1
    val = tr_week >= vcut
    fit = ~val
    if fit.sum() < 50:
        fit = np.ones(len(Xtr), dtype=bool)
        val = np.zeros(len(Xtr), dtype=bool)

    mean = Xtr[fit].mean(axis=(0, 1))
    std = Xtr[fit].std(axis=(0, 1)) + 1e-6
    Xtr_n = (Xtr - mean) / std
    Xte_n = (Xte - mean) / std

    class Net(nn.Module):
        def __init__(self, cell: str):
            super().__init__()
            rnn_cls = nn.LSTM if cell == "lstm" else nn.GRU
            self.rnn = rnn_cls(len(SEQ_CHANNELS), 32, batch_first=True)
            self.drop = nn.Dropout(0.10)
            self.head = nn.Linear(32, 1)

        def forward(self, x):
            out, _ = self.rnn(x)
            return self.head(self.drop(out[:, -1])).squeeze(-1)

    net = Net(kind)
    opt = torch.optim.Adam(net.parameters(), lr=1e-3, weight_decay=1e-4)
    loss_fn = nn.SmoothL1Loss()
    Xt = torch.tensor(Xtr_n[fit], dtype=torch.float32)
    yt = torch.tensor(ytr[fit], dtype=torch.float32)
    if val.any():
        Xv = torch.tensor(Xtr_n[val], dtype=torch.float32)
        yv = torch.tensor(ytr[val], dtype=torch.float32)
    else:
        Xv, yv = Xt, yt

    best_state, best_val, patience = None, np.inf, 0
    for _ in range(epochs):
        net.train()
        perm = torch.randperm(len(Xt))
        for start in range(0, len(Xt), 128):
            idx = perm[start : start + 128]
            opt.zero_grad()
            loss = loss_fn(net(Xt[idx]), yt[idx])
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
        net.eval()
        with torch.no_grad():
            vloss = float(loss_fn(net(Xv), yv))
        if vloss < best_val - 1e-5:
            best_val, patience = vloss, 0
            best_state = {k: v.detach().clone() for k, v in net.state_dict().items()}
        else:
            patience += 1
            if patience >= 25:
                break

    if best_state is not None:
        net.load_state_dict(best_state)
    net.eval()
    with torch.no_grad():
        delta = net(torch.tensor(Xte_n, dtype=torch.float32)).numpy()

    # Map sequence predictions back onto the test rows by dataframe position.
    pred_map = dict(zip(te_pos, delta))
    test = split.test.copy()
    delta_full = test.index.map(lambda i: pred_map.get(i, 0.0)).to_numpy(dtype=float)
    return test["x_raw"].to_numpy(dtype=float) + delta_full * test["brand_sd"].to_numpy(dtype=float)


def _target_keys(test: pd.DataFrame, h: int) -> pd.MultiIndex:
    """MultiIndex of (brand, target_week) used to join baseline forecasts."""
    target_week = test["week"].to_numpy() + np.timedelta64(h * 7, "D")
    return pd.MultiIndex.from_arrays([test["brand_name"].to_numpy(), target_week])


def _lookup(series: pd.Series, keys: pd.MultiIndex) -> np.ndarray:
    if series is None or len(series) == 0:
        return np.full(len(keys), np.nan)
    return np.array([series.get(k, np.nan) for k in keys], dtype=float)


# --------------------------------------------------------------------------
# Live forecasts from the final observed week
# --------------------------------------------------------------------------
def _live_sarimax(panel: pd.DataFrame, h: int) -> pd.Series:
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    wide = panel.pivot(index="week", columns="brand_name", values="x_raw").sort_index()
    out: dict[str, float] = {}
    for brand in wide.columns:
        y = wide[brand].astype(float)
        try:
            res = SARIMAX(
                y,
                order=(1, 1, 1),
                trend="c",
                enforce_stationarity=False,
                enforce_invertibility=False,
            ).fit(disp=False, maxiter=200)
            fc = float(np.asarray(res.forecast(h))[-1])
        except Exception:
            fc = float(y.iloc[-1])
        out[brand] = float(np.clip(fc, 0, 100)) if np.isfinite(fc) else float(y.iloc[-1])
    return pd.Series(out)


def _live_prophet(panel: pd.DataFrame, h: int) -> pd.Series:
    try:
        Prophet = _import_prophet()
    except Exception:
        return pd.Series(dtype=float)

    wide = panel.pivot(index="week", columns="brand_name", values="x_raw").sort_index()
    weeks = wide.index
    future = pd.DataFrame(
        {"ds": pd.date_range(weeks[-1] + pd.Timedelta(days=7), periods=h, freq="7D")}
    )
    out: dict[str, float] = {}
    n_ok = 0
    for brand in wide.columns:
        y = wide[brand].astype(float)
        train = pd.DataFrame({"ds": weeks, "y": y.to_numpy()})
        try:
            m = Prophet(
                yearly_seasonality="auto",
                weekly_seasonality=False,
                daily_seasonality=False,
                uncertainty_samples=0,
            )
            try:
                m.fit(train, show_progress=False)
            except TypeError:
                m = Prophet(
                    yearly_seasonality="auto",
                    weekly_seasonality=False,
                    daily_seasonality=False,
                    uncertainty_samples=0,
                )
                m.fit(train)
            fc = float(m.predict(future)["yhat"].iloc[-1])
            n_ok += 1
        except Exception:
            fc = float(y.iloc[-1])
        out[brand] = float(np.clip(fc, 0, 100)) if np.isfinite(fc) else float(y.iloc[-1])
    return pd.Series(out) if n_ok else pd.Series(dtype=float)


def _live_chronos(panel: pd.DataFrame, h: int) -> pd.Series:
    wide = panel.pivot(index="week", columns="brand_name", values="x_raw").sort_index()
    contexts = [wide[b].to_numpy(dtype=float) for b in wide.columns]
    medians = _chronos_median(contexts, h)
    return pd.Series(np.clip(medians, 0, 100), index=wide.columns)


def _live_split(panel: pd.DataFrame, h: int) -> Split:
    """Split-like object whose 'test' is the final observed week (no labels)."""
    df, n = _with_targets(panel, h)
    train = df[df["week_idx"] + h < n].copy()
    last = df[df["week_idx"] == n - 1].copy()
    return Split(
        train=train,
        test=last,
        full=df,
        cutoff_week=pd.Timestamp(last["week"].iloc[0]),
        sd_by_brand=panel.attrs["sd_by_brand"],
        naive_mae_by_brand=panel.attrs["naive_mae_by_brand"],
    )


def run_live(features: pd.DataFrame | None = None, horizons: tuple[int, ...] = config.HORIZONS) -> pd.DataFrame:
    """Forecast h weeks beyond the last observed week using all available data."""
    if features is None:
        features = pd.read_parquet(config.ensure_output_dir() / config.FEATURES_PARQUET)
        features["week"] = pd.to_datetime(features["week"])

    panel = prepare_panel(features)
    frames: list[pd.DataFrame] = []

    for h in horizons:
        df, n = _with_targets(panel, h)
        train = df[df["week_idx"] + h < n].copy()
        last = df[df["week_idx"] == n - 1].copy()
        origin = last["week"].iloc[0]
        target = origin + pd.Timedelta(days=7 * h)

        base = pd.DataFrame(
            {
                "model": "",
                "horizon": h,
                "brand_name": last["brand_name"].to_numpy(),
                "origin_week": origin,
                "target_week": target,
                "last_level": last["x_raw"].to_numpy(dtype=float),
            }
        )

        def add(name: str, pred: np.ndarray) -> None:
            f = base.copy()
            f["model"] = name
            f["forecast_level"] = np.clip(np.asarray(pred, dtype=float), 0, 100)
            f["forecast_change"] = f["forecast_level"] - f["last_level"]
            f["forecast_velocity"] = f["forecast_change"] / h
            frames.append(f)

        add("Persistence", last["x_raw"].to_numpy(dtype=float))

        for kind, name in [
            ("lightgbm", "LightGBM"),
            ("xgboost", "XGBoost"),
            ("hist", "HistGradientBoosting"),
        ]:
            try:
                model = _fit_tree_model(train, kind)
                X_last, _ = _xy(last)
                delta = model.predict(X_last)
                add(
                    name,
                    last["x_raw"].to_numpy(dtype=float)
                    + delta * last["brand_sd"].to_numpy(dtype=float),
                )
            except Exception as exc:  # pragma: no cover
                print(f"  live {name} failed: {exc}")

        try:
            sar = _live_sarimax(panel, h)
            add("SARIMAX", last["brand_name"].map(sar).to_numpy(dtype=float))
        except Exception as exc:  # pragma: no cover
            print(f"  live SARIMAX failed: {exc}")

        for kind, name in [("lstm", "LSTM"), ("gru", "GRU")]:
            try:
                add(name, predict_sequence(_live_split(panel, h), kind))
            except Exception as exc:  # pragma: no cover
                print(f"  live {name} failed: {exc}")

        try:
            pro = _live_prophet(panel, h)
            if len(pro):
                add("Prophet", last["brand_name"].map(pro).to_numpy(dtype=float))
        except Exception as exc:  # pragma: no cover
            print(f"  live Prophet failed: {exc}")

        try:
            ch = _live_chronos(panel, h)
            add(config.PRETRAINED_MODEL_NAME, last["brand_name"].map(ch).to_numpy(dtype=float))
        except Exception as exc:  # pragma: no cover
            print(f"  live Chronos failed: {exc}")

    live = pd.concat(frames, ignore_index=True)
    io.save_table(live, "live_forecast.csv")
    return live


# --------------------------------------------------------------------------
# Evaluation
# --------------------------------------------------------------------------
def _safe_spearman(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) < 5 or np.unique(a).size < 2 or np.unique(b).size < 2:
        return np.nan
    return float(spearmanr(a, b).statistic)


def evaluate(pred_df: pd.DataFrame, naive_mae_by_brand: dict) -> dict:
    y, p = pred_df["y_true"].to_numpy(float), pred_df["y_pred"].to_numpy(float)
    v, vp = pred_df["v_true"].to_numpy(float), pred_df["v_pred"].to_numpy(float)

    rmse = float(np.sqrt(np.mean((y - p) ** 2)))
    mae = float(np.mean(np.abs(y - p)))

    cs = []
    for _, g in pred_df.groupby("target_week"):
        r = _safe_spearman(g["y_true"].to_numpy(float), g["y_pred"].to_numpy(float))
        if np.isfinite(r):
            cs.append(r)
    ts = []
    for _, g in pred_df.groupby("brand_name"):
        r = _safe_spearman(g["y_true"].to_numpy(float), g["y_pred"].to_numpy(float))
        if np.isfinite(r):
            ts.append(r)

    v_cs = []
    for _, g in pred_df.groupby("target_week"):
        r = _safe_spearman(g["v_true"].to_numpy(float), g["v_pred"].to_numpy(float))
        if np.isfinite(r):
            v_cs.append(r)

    mask = np.abs(v) > 1e-9
    has_direction = bool(mask.any() and np.any(np.abs(vp[mask]) > 1e-12))
    direction = float(np.mean(np.sign(v[mask]) == np.sign(vp[mask]))) if has_direction else np.nan

    naive = float(np.mean(list(naive_mae_by_brand.values()))) if naive_mae_by_brand else np.nan

    return {
        "rmse": rmse,
        "mae": mae,
        "mase": mae / naive if naive and naive > 0 else np.nan,
        "spearman_cs": float(np.nanmean(cs)) if cs else np.nan,
        "spearman_ts": float(np.nanmean(ts)) if ts else np.nan,
        "vel_rmse": float(np.sqrt(np.mean((v - vp) ** 2))),
        "vel_mae": float(np.mean(np.abs(v - vp))),
        "vel_spearman_cs": float(np.nanmean(v_cs)) if v_cs else np.nan,
        "direction_accuracy": direction,
        "n_obs": int(len(pred_df)),
    }


def metrics_by_brand(pred_df: pd.DataFrame, naive_mae_by_brand: dict) -> pd.DataFrame:
    rows = []
    for brand, g in pred_df.groupby("brand_name"):
        y, p = g["y_true"].to_numpy(float), g["y_pred"].to_numpy(float)
        v, vp = g["v_true"].to_numpy(float), g["v_pred"].to_numpy(float)
        mask = np.abs(v) > 1e-9
        naive = naive_mae_by_brand.get(brand, np.nan)
        rows.append(
            {
                "brand_name": brand,
                "n_obs": len(g),
                "rmse": float(np.sqrt(np.mean((y - p) ** 2))),
                "mae": float(np.mean(np.abs(y - p))),
                "mase": float(np.mean(np.abs(y - p)) / naive) if naive and naive > 0 else np.nan,
                "spearman_ts": _safe_spearman(y, p),
                "vel_mae": float(np.mean(np.abs(v - vp))),
                "direction_accuracy": float(np.mean(np.sign(v[mask]) == np.sign(vp[mask])))
                if (mask.any() and np.any(np.abs(vp[mask]) > 1e-12))
                else np.nan,
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------
def run(features: pd.DataFrame | None = None, horizons: tuple[int, ...] = config.HORIZONS) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    if features is None:
        features = pd.read_parquet(config.ensure_output_dir() / config.FEATURES_PARQUET)
        features["week"] = pd.to_datetime(features["week"])

    panel = prepare_panel(features)
    all_preds: list[pd.DataFrame] = []
    metric_rows: list[dict] = []
    brand_rows: list[pd.DataFrame] = []

    for h in horizons:
        split = build_split(panel, h)
        test = split.test
        print(f"[h={h}] train rows={len(split.train)} test rows={len(test)} cutoff={split.cutoff_week.date()}")

        model_preds: dict[str, np.ndarray] = {}
        model_preds["Persistence"] = predict_persistence(split)
        keys = _target_keys(test, h)

        try:
            sar = predict_sarimax(panel, h, split.cutoff_week)
            model_preds["SARIMAX"] = _lookup(sar, keys)
        except Exception as exc:  # pragma: no cover - defensive
            print(f"  SARIMAX failed: {exc}")

        try:
            ets = predict_ets(panel, h, split.cutoff_week)
            model_preds["ETS (Holt)"] = _lookup(ets, keys)
        except Exception as exc:
            print(f"  ETS failed: {exc}")

        try:
            pro = predict_prophet(panel, h, split.cutoff_week)
            if len(pro):
                model_preds["Prophet"] = _lookup(pro, keys)
        except Exception as exc:
            print(f"  Prophet failed: {exc}")

        for kind, name in [("xgboost", "XGBoost"), ("lightgbm", "LightGBM"), ("hist", "HistGradientBoosting")]:
            try:
                model_preds[name] = predict_tree(split, kind)
            except Exception as exc:
                print(f"  {name} failed: {exc}")

        for kind, name in [("lstm", "LSTM"), ("gru", "GRU")]:
            try:
                model_preds[name] = predict_sequence(split, kind)
            except Exception as exc:
                print(f"  {name} failed: {exc}")

        try:
            chr_preds = predict_chronos(panel, h, split.cutoff_week)
            model_preds[config.PRETRAINED_MODEL_NAME] = _lookup(chr_preds, keys)
        except Exception as exc:
            print(f"  Chronos failed: {exc}")

        for model, pred in model_preds.items():
            pred = np.asarray(pred, dtype=float)
            ok = np.isfinite(pred)
            frame = pd.DataFrame(
                {
                    "model": model,
                    "horizon": h,
                    "brand_name": test["brand_name"].to_numpy(),
                    "origin_week": test["week"].to_numpy(),
                    "target_week": test["week"].to_numpy() + pd.to_timedelta(h * 7, unit="D"),
                    "y_true": test["y_level"].to_numpy(float),
                    "y_pred": pred,
                    "v_true": test["v_true"].to_numpy(float),
                    "v_pred": (pred - test["x_raw"].to_numpy(float)) / h,
                }
            ).loc[ok]
            all_preds.append(frame)
            metrics = evaluate(frame, split.naive_mae_by_brand)
            metrics.update({"model": model, "horizon": h, "split": "80/20 chronological"})
            metric_rows.append(metrics)

            bb = metrics_by_brand(frame, split.naive_mae_by_brand)
            bb["model"] = model
            bb["horizon"] = h
            brand_rows.append(bb)

    predictions = pd.concat(all_preds, ignore_index=True)
    metrics = pd.DataFrame(metric_rows)
    by_brand = pd.concat(brand_rows, ignore_index=True)

    order = ["model", "horizon", "split", "rmse", "mae", "mase", "spearman_cs", "spearman_ts",
             "vel_rmse", "vel_mae", "vel_spearman_cs", "direction_accuracy", "n_obs"]
    metrics = metrics[order].sort_values(["horizon", "rmse"]).reset_index(drop=True)

    io.save_table(predictions, config.PREDICTIONS_PARQUET)
    io.save_table(metrics, config.METRICS_CSV)
    io.save_table(by_brand, config.METRICS_BY_BRAND_CSV)
    from . import targets

    targets.run(predictions, metrics)
    return predictions, metrics, by_brand


if __name__ == "__main__":
    feats = pd.read_parquet(config.ensure_output_dir() / config.FEATURES_PARQUET)
    feats["week"] = pd.to_datetime(feats["week"])
    _, m, _ = run(feats)
    print(m.to_string(index=False))
