"""Step 8.1: representative TRAIN set = 56 chunks of 1,000 normal HDFS lines spread evenly
over the first 30 % of the log (VAL/TEST segments untouched)."""
import numpy as np
import pandas as pd

P, CH, N = "data/processed", 1000, 55_340
h = pd.read_csv(f"{P}/hdfs_events.csv.gz", usecols=["ts", "severity", "component", "is_anomaly"])
h = h[h.is_anomaly == 0].reset_index(drop=True)
o_val = int(len(h) * 0.30)                       # same boundary as build_streams.py
k = int(np.ceil(N / CH))
starts = np.linspace(0, o_val - CH, k).astype(int)
tr = pd.concat([h.iloc[s:s + CH] for s in starts]).iloc[:N].reset_index(drop=True)
tr = tr.assign(source="HDFS", episode=-1, category="")
tr.insert(0, "pos", range(len(tr)))
tr.to_csv(f"{P}/train_stream.csv.gz", index=False, compression="gzip")
print(f"TRAIN: {len(tr):,} lines in {k} chunks of {CH}, from normal-HDFS index 0..{o_val:,}")
print(f"time covered: {(h.ts.iloc[o_val-1]-h.ts.iloc[0])/3600:.1f} h of log")
print(f"severity distribution: {tr.severity.value_counts().sort_index().to_dict()}")
print(f"distinct components: {tr.component.nunique()}")
