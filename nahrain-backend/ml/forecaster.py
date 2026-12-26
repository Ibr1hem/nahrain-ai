"""Lightweight seasonal flow forecaster.

Lives in its own module (separate from the training script) so joblib can
unpickle the artifact reliably from any entry point.
"""
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge


def build_features(dates: pd.Series, t0: pd.Timestamp) -> np.ndarray:
    """Fourier seasonal features + linear trend, anchored at `t0`."""
    days_since = (dates - t0).dt.days.values.astype(float)
    doy = dates.dt.dayofyear.values.astype(float)
    fourier = []
    for k in (1, 2, 3):
        fourier.append(np.sin(2 * np.pi * k * doy / 365.0))
        fourier.append(np.cos(2 * np.pi * k * doy / 365.0))
    return np.column_stack([days_since] + fourier)


class SeasonalForecaster:
    """Ridge regression with Fourier seasonal features + linear trend.

    `predict(future_df)` returns a DataFrame with columns
    `ds`, `yhat`, `yhat_lower`, `yhat_upper` — same shape as Prophet.
    """

    def __init__(self, alpha: float = 1.0):
        self.alpha = alpha
        self.model = Ridge(alpha=alpha)
        self.t0: pd.Timestamp | None = None
        self.residual_std: float = 0.0
        self.last_history_date: pd.Timestamp | None = None
        self.last_history_value: float = 0.0

    def fit(self, df: pd.DataFrame) -> "SeasonalForecaster":
        df = df.sort_values("ds").reset_index(drop=True)
        self.t0 = df["ds"].iloc[0]
        X = build_features(df["ds"], self.t0)
        y = df["y"].values
        self.model.fit(X, y)
        residuals = y - self.model.predict(X)
        self.residual_std = float(np.std(residuals))
        self.last_history_date = df["ds"].iloc[-1]
        self.last_history_value = float(y[-1])
        return self

    def make_future_dataframe(self, periods: int) -> pd.DataFrame:
        if self.last_history_date is None:
            raise RuntimeError("Model not fitted yet")
        start = self.last_history_date + pd.Timedelta(days=1)
        future = pd.date_range(start=start, periods=periods, freq="D")
        return pd.DataFrame({"ds": future})

    def predict(self, future_df: pd.DataFrame) -> pd.DataFrame:
        X = build_features(future_df["ds"], self.t0)
        yhat = self.model.predict(X)
        delta = 1.96 * self.residual_std
        return pd.DataFrame(
            {
                "ds": future_df["ds"].values,
                "yhat": yhat,
                "yhat_lower": yhat - delta,
                "yhat_upper": yhat + delta,
            }
        )
