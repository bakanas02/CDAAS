import pandas as pd, numpy as np
r = pd.read_csv("results/oracle_test_windows.csv")
exec(open("train_oracle.py").read().split("tr, va, te =")[0])   # reuse windows()
tr, va, te = (windows(f"data/processed/{n}_stream.csv.gz") for n in ("train", "val", "test"))
for name, d in (("TRAIN", tr), ("VAL normal", va[va.y == 0]), ("TEST normal", te[te.y == 0]),
                ("TEST attack", te[te.y == 1])):
    q = d[["f", "s", "H"]].quantile([.1, .5, .9]).round(3)
    print(f"\n{name}: {len(d)} windows | share of windows with s>0: {(d.s > 0).mean():.3f} | "
          f"share with H>0: {(d.H > 0).mean():.3f}")
    print(q.to_string())
for name, p in (("VAL", "val"), ("TEST", "test")):
    s = pd.read_csv(f"data/processed/{p}_stream.csv.gz")
    h = s[s.source == "HDFS"]
    print(f"\n{name} HDFS part: WARN share={(h.severity > 0).mean():.3f}, "
          f"lines/s={len(h) / max(h.ts.iloc[-1] - h.ts.iloc[0], 1):.1f}, "
          f"top components={h.component.value_counts(normalize=True).head(4).round(3).to_dict()}")
t = pd.read_csv("data/processed/train_stream.csv.gz")
print(f"\nTRAIN: WARN share={(t.severity > 0).mean():.3f}, "
      f"top components={t.component.value_counts(normalize=True).head(4).round(3).to_dict()}")
