import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "ml", "anomaly_detection"))

import numpy as np
import pandas as pd
from detector import RegionalAnomalyDetector, score_recent_readings


def _make_readings(n=300, seed=0):
    rng = np.random.default_rng(seed)
    df = pd.DataFrame({
        "region": rng.choice(["north", "south", "central"], size=n),
        "consumption_kwh": rng.normal(3.0, 0.5, size=n),
        "voltage": rng.normal(230, 2, size=n),
    })
    return df


def test_fit_creates_one_model_per_region():
    df = _make_readings()
    detector = RegionalAnomalyDetector().fit(df)
    assert set(detector.models.keys()) == set(df["region"].unique())


def test_score_flags_injected_spike():
    df = _make_readings(n=400, seed=1)
    spike_idx = df.sample(5, random_state=2).index
    df.loc[spike_idx, "consumption_kwh"] *= 10

    scored = score_recent_readings(df)

    assert "is_anomaly" in scored.columns
    assert "anomaly_score" in scored.columns
    # with contamination=0.01 spread across 3 regions, most (not necessarily
    # every) 10x spike should be caught -- this is a statistical detector,
    # not a threshold rule, so demand a strong majority rather than 100%.
    caught_fraction = scored.loc[spike_idx, "is_anomaly"].mean()
    assert caught_fraction >= 0.8
    # anomaly rate should stay low overall (not flagging everything)
    assert scored["is_anomaly"].mean() < 0.15


def test_score_handles_small_region_gracefully():
    """Regions with too few samples to fit a model should just come back unflagged,
    not raise."""
    df = pd.DataFrame({
        "region": ["tiny"] * 5,
        "consumption_kwh": [1.0, 1.1, 0.9, 1.2, 1.0],
        "voltage": [230, 231, 229, 230, 230],
    })
    scored = score_recent_readings(df)
    assert not scored["is_anomaly"].any()
