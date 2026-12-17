"""Training-free predictors of the arrival delay in minutes.

* ``schedule``: the train arrives on time (delay 0).
* ``persistence``: the last delay observed at a stop the ride had already left is carried
  forward unchanged; 0 if nothing has been observed for the ride yet.
* ``db_forecast``: Deutsche Bahn's own predicted arrival delay in the snapshot at time t.

All three read only feature columns, so they inherit the dataset's leakage guarantees.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

import numpy as np
import polars as pl

from stellwerk.evaluation.bootstrap import FloatArray


def schedule(frame: pl.DataFrame) -> FloatArray:
    return np.zeros(frame.height, dtype=np.float64)


def persistence(frame: pl.DataFrame) -> FloatArray:
    return frame["last_obs_delay_min"].fill_null(0.0).to_numpy().astype(np.float64)


def db_forecast(frame: pl.DataFrame) -> FloatArray:
    return frame["db_pred_delay_min"].to_numpy().astype(np.float64)


BASELINES: Final[dict[str, Callable[[pl.DataFrame], FloatArray]]] = {
    "schedule": schedule,
    "persistence": persistence,
    "db_forecast": db_forecast,
}
