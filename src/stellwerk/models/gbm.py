"""LightGBM on the tabular snapshot features (EXP-002).

Two target parameterisations are supported:

* ``direct``: predict the arrival delay itself;
* ``residual``: predict the correction to DB's forecast (``label - db_pred_delay_min``) and add
  it back. This lets the model spend its capacity on where DB is wrong.

Categorical vocabularies are fitted on the training split only; unseen values map to code 0.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, Literal

import lightgbm as lgb
import numpy as np
import polars as pl
from numpy.typing import NDArray

from stellwerk.dataset.snapshots import CATEGORICAL, FEATURES
from stellwerk.evaluation.bootstrap import FloatArray

Target = Literal["direct", "residual"]
MAX_STATIONS: Final = 500

BASE_PARAMS: Final[dict[str, Any]] = {
    "learning_rate": 0.05,
    "num_leaves": 127,
    "min_data_in_leaf": 200,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 1.0,
    "max_cat_to_onehot": 8,
    "cat_smooth": 20.0,
    "deterministic": True,
    "verbose": -1,
}


@dataclass
class FeatureEncoder:
    """Turn a dataset frame into a float32 matrix with integer-coded categoricals."""

    features: Sequence[str] = FEATURES
    categorical: Sequence[str] = CATEGORICAL
    vocab: dict[str, dict[str, int]] = field(default_factory=dict)

    def fit(self, frame: pl.DataFrame) -> FeatureEncoder:
        for col in self.categorical:
            counts = frame[col].cast(pl.Utf8).fill_null("unknown").value_counts(sort=True)
            limit = MAX_STATIONS if col == "station" else None
            values = counts[col].to_list()[:limit]
            self.vocab[col] = {v: i + 1 for i, v in enumerate(values)}  # 0 = unseen
        return self

    def transform(self, frame: pl.DataFrame) -> NDArray[np.float32]:
        cols = []
        for col in self.features:
            if col in self.categorical:
                mapping = self.vocab[col]
                coded = (
                    frame[col]
                    .cast(pl.Utf8)
                    .fill_null("unknown")
                    .replace_strict(mapping, default=0, return_dtype=pl.Int32)
                )
                cols.append(coded.to_numpy().astype(np.float32))
            else:
                cols.append(frame[col].cast(pl.Float32).to_numpy().astype(np.float32))
        return np.column_stack(cols)

    @property
    def categorical_indices(self) -> list[int]:
        return [i for i, f in enumerate(self.features) if f in self.categorical]


def make_target(frame: pl.DataFrame, target: Target) -> FloatArray:
    y: FloatArray = frame["label_delay_min"].to_numpy().astype(np.float64)
    if target == "residual":
        y = y - frame["db_pred_delay_min"].to_numpy().astype(np.float64)
    return y


def to_delay(frame: pl.DataFrame, raw: FloatArray, target: Target) -> FloatArray:
    """Convert model output back to a predicted delay in minutes."""
    if target == "residual":
        db: FloatArray = frame["db_pred_delay_min"].to_numpy().astype(np.float64)
        return raw + db
    return raw


@dataclass
class TrainedModel:
    booster: lgb.Booster
    target: Target
    objective: str
    best_iteration: int
    params: dict[str, Any]


def train(
    x_train: NDArray[np.float32],
    y_train: FloatArray,
    x_val: NDArray[np.float32],
    y_val: FloatArray,
    categorical: list[int],
    feature_names: Sequence[str],
    objective: str,
    target: Target,
    seed: int,
    alpha: float | None = None,
    max_rounds: int = 3000,
    early_stopping: int = 100,
    extra: Mapping[str, Any] | None = None,
) -> TrainedModel:
    """Fit one booster with early stopping on the validation split."""
    params = {**BASE_PARAMS, "objective": objective, "seed": seed, **(extra or {})}
    if alpha is not None:
        params["alpha"] = alpha
        params["metric"] = "quantile"
    else:
        params["metric"] = "l1"
    dtrain = lgb.Dataset(
        x_train,
        label=y_train,
        feature_name=list(feature_names),
        categorical_feature=categorical,
        free_raw_data=False,
    )
    dval = lgb.Dataset(x_val, label=y_val, reference=dtrain)
    booster = lgb.train(
        params,
        dtrain,
        num_boost_round=max_rounds,
        valid_sets=[dval],
        callbacks=[lgb.early_stopping(early_stopping, verbose=False)],
    )
    return TrainedModel(
        booster=booster,
        target=target,
        objective=objective,
        best_iteration=int(booster.best_iteration or max_rounds),
        params=params,
    )


def predict(model: TrainedModel, x: NDArray[np.float32]) -> FloatArray:
    raw = model.booster.predict(x, num_iteration=model.best_iteration)
    return np.asarray(raw, dtype=np.float64)


def importance(model: TrainedModel, feature_names: Sequence[str]) -> list[dict[str, Any]]:
    """Gain importance, largest first, as share of total gain."""
    gain = np.asarray(model.booster.feature_importance(importance_type="gain"), dtype=np.float64)
    total = gain.sum() or 1.0
    order = np.argsort(-gain)
    return [{"feature": feature_names[i], "gain_share": float(gain[i] / total)} for i in order]
