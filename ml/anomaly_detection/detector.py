"""
Batch anomaly detector.

The Kafka consumer (kafka/consumers/db_writer.py) already flags obvious
spikes online with a rolling z-score for sub-second alerting. This module is
the heavier, more accurate pass that Airflow runs periodically (see
airflow/dags/retrain_pipeline_dag.py) over recent history in Postgres/S3:
it fits an Isolation Forest per region so it can catch subtler multivariate
anomalies (odd consumption *and* voltage combinations) that a single-feature
z-score would miss, and it's used to recalibrate what "normal" looks like as
usage patterns drift over time.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest


class RegionalAnomalyDetector:
    def __init__(self, contamination: float = 0.01, random_state: int = 42):
        self.contamination = contamination
        self.random_state = random_state
        self.models: dict[str, IsolationForest] = {}

    def fit(self, readings: pd.DataFrame) -> "RegionalAnomalyDetector":
        """
        readings columns required: region, consumption_kwh, voltage
        Fits one IsolationForest per region so regional load baselines
        (e.g. an industrial zone vs. a residential zone) aren't conflated.
        """
        for region, group in readings.groupby("region"):
            features = group[["consumption_kwh", "voltage"]].to_numpy()
            if len(features) < 20:
                continue
            model = IsolationForest(
                n_estimators=200,
                contamination=self.contamination,
                random_state=self.random_state,
            )
            model.fit(features)
            self.models[region] = model
        return self

    def score(self, readings: pd.DataFrame) -> pd.DataFrame:
        """Returns the input frame with `anomaly_score` and `is_anomaly` columns."""
        out = readings.copy()
        out["anomaly_score"] = 0.0
        out["is_anomaly"] = False

        for region, group in out.groupby("region"):
            model = self.models.get(region)
            if model is None:
                continue
            features = group[["consumption_kwh", "voltage"]].to_numpy()
            scores = model.decision_function(features)     # higher = more normal
            predictions = model.predict(features)           # -1 = anomaly, 1 = normal
            out.loc[group.index, "anomaly_score"] = scores
            out.loc[group.index, "is_anomaly"] = predictions == -1

        return out


def score_recent_readings(readings: pd.DataFrame) -> pd.DataFrame:
    """Convenience entrypoint used by the Airflow task."""
    detector = RegionalAnomalyDetector().fit(readings)
    return detector.score(readings)


if __name__ == "__main__":
    # quick smoke test with synthetic data
    rng = np.random.default_rng(0)
    n = 500
    df = pd.DataFrame({
        "region": rng.choice(["north", "south", "central"], size=n),
        "consumption_kwh": rng.normal(3.0, 0.6, size=n),
        "voltage": rng.normal(230, 2, size=n),
    })
    # inject a few obvious anomalies
    df.loc[df.sample(5, random_state=1).index, "consumption_kwh"] *= 8

    scored = score_recent_readings(df)
    print(scored[scored["is_anomaly"]])
