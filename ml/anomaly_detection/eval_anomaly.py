"""
Evaluate the IsolationForest anomaly detector's precision/recall against a
synthetic anomaly rate matched to its configured `contamination`, and print
the numbers quoted in the README's Results section.

Run from ml/anomaly_detection/:
    python eval_anomaly.py
"""
import numpy as np
import pandas as pd

from detector import RegionalAnomalyDetector


def evaluate(n: int, n_anomalies: int, seed: int = 42) -> dict:
    rng = np.random.default_rng(seed)
    df = pd.DataFrame({
        "region": rng.choice(["north", "south", "central"], size=n),
        "consumption_kwh": rng.normal(3.0, 0.5, size=n),
        "voltage": rng.normal(230, 2, size=n),
    })

    true_anomaly = np.zeros(n, dtype=bool)
    spike_idx = df.sample(n_anomalies, random_state=7).index
    df.loc[spike_idx, "consumption_kwh"] *= rng.uniform(4, 10, size=n_anomalies)
    true_anomaly[spike_idx] = True

    # Fit the unsupervised detector only on the training partition, then
    # measure it on unseen rows. Scoring the same rows used by fit would
    # produce an optimistically biased evaluation.
    indices = rng.permutation(n)
    split = int(n * 0.70)
    train_idx, test_idx = indices[:split], indices[split:]
    detector = RegionalAnomalyDetector().fit(df.iloc[train_idx])
    scored = detector.score(df.iloc[test_idx])
    pred = scored["is_anomaly"].to_numpy()
    actual = true_anomaly[test_idx]

    tp = int((pred & actual).sum())
    fp = int((pred & ~actual).sum())
    fn = int((~pred & actual).sum())

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}


if __name__ == "__main__":
    n = 2000

    print("At contamination=0.01, anomaly rate matched to 1% (as designed):")
    r = evaluate(n=n, n_anomalies=20)
    print(f"  TP={r['tp']} FP={r['fp']} FN={r['fn']}  "
          f"Precision={r['precision']:.2f} Recall={r['recall']:.2f} F1={r['f1']:.2f}")

    print("At contamination=0.01, anomaly rate mismatched to 3%:")
    r = evaluate(n=n, n_anomalies=60)
    print(f"  TP={r['tp']} FP={r['fp']} FN={r['fn']}  "
          f"Precision={r['precision']:.2f} Recall={r['recall']:.2f} F1={r['f1']:.2f}")
    print("  (recall is capped by contamination, not by detector quality --")
    print("   tune contamination to your real expected anomaly rate)")
