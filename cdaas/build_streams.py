"""Step 7.3: build TRAIN / VAL / TEST event streams (disjoint, reproducible, seed=42)."""
import numpy as np
import pandas as pd

SEED = 42
N_TRAIN, N_VAL_H, N_TEST_H = 55_343, 20_000, 55_343
N_VAL_G, N_TEST_G = 2_000, 10_000
EP_MIN, EP_MAX = 10, 500          # incident size range used as attack episodes
MAX_GAP = 60                      # seconds
P = "data/processed"
rng = np.random.default_rng(SEED)
out = []
def log(s=""):
    print(s); out.append(s)

# ---------- HDFS: normal lines only, three disjoint segments ----------
h = pd.read_csv(f"{P}/hdfs_events.csv.gz", usecols=["ts", "severity", "component", "is_anomaly"],
                dtype={"component": "category", "severity": "int8", "is_anomaly": "int8"})
n_all = len(h)
h = h[h.is_anomaly == 0].reset_index(drop=True)
N = len(h)
log(f"HDFS lines: {n_all:,}; normal after removing anomalous-block lines: {N:,}")
o_val, o_test = int(N * 0.30), int(N * 0.60)
assert o_test + N_TEST_H <= N and o_val + N_VAL_H <= o_test and N_TRAIN <= o_val
train  = h.iloc[:N_TRAIN].copy()
val_h  = h.iloc[o_val:o_val + N_VAL_H].copy()
test_h = h.iloc[o_test:o_test + N_TEST_H].copy()
log(f"segments (index in normal HDFS): TRAIN [0,{N_TRAIN}), VAL [{o_val},{o_val+N_VAL_H}), "
    f"TEST [{o_test},{o_test+N_TEST_H})")
del h

# ---------- GUIDE: pick whole incidents ----------
g = pd.read_csv(f"{P}/guide_events.csv.gz",
                usecols=["ts", "severity", "component", "incident", "category"],
                dtype={"component": "category", "incident": "category",
                       "category": "category", "severity": "int8"})
sizes = g.groupby("incident", observed=True).size()
elig = sizes[(sizes >= EP_MIN) & (sizes <= EP_MAX)].index.to_numpy()
rng.shuffle(elig)
log(f"GUIDE TP incidents with {EP_MIN}-{EP_MAX} events: {len(elig):,}")
groups = g.groupby("incident", observed=True).indices

def take(budget, start):
    eps, total, i = [], 0, start
    while total < budget:
        idx = groups[elig[i]]
        e = g.iloc[idx].sort_values("ts").iloc[:budget - total]
        eps.append(e); total += len(e); i += 1
    return eps, i

test_eps, nxt = take(N_TEST_G, 0)
val_eps, _ = take(N_VAL_G, nxt)          # disjoint incidents
log(f"episodes: TEST {len(test_eps)} incidents / {sum(map(len, test_eps)):,} events; "
    f"VAL {len(val_eps)} incidents / {sum(map(len, val_eps)):,} events")

def inject(hd, eps):
    """Insert episodes at random, well-separated positions; keep time monotone."""
    n, k = len(hd), len(eps)
    gap_min = min(200, n // (k + 1) // 2)
    extra = n - gap_min * (k + 1)
    cuts = np.sort(rng.integers(0, extra + 1, size=k))
    pos = cuts + gap_min * np.arange(1, k + 1)
    order = rng.permutation(k)
    hts = hd.ts.to_numpy().astype("int64")
    parts, shift, prev = [], 0, 0
    for j, p in enumerate(pos):
        seg = hd.iloc[prev:p].copy(); seg["ts"] = hts[prev:p] + shift
        seg["source"], seg["episode"], seg["category"], seg["is_anomaly"] = "HDFS", -1, "", 0
        parts.append(seg)
        t_here = int(seg.ts.iloc[-1]) if len(seg) else int(hts[0] + shift)
        e = eps[order[j]]
        gaps = np.clip(np.diff(e.ts.to_numpy(), prepend=e.ts.iloc[0]), 0, MAX_GAP)
        ets = t_here + np.cumsum(gaps)
        parts.append(pd.DataFrame({"ts": ets, "severity": e.severity.to_numpy(),
                                   "component": e.component.astype(str).to_numpy(),
                                   "is_anomaly": 1, "source": "GUIDE", "episode": j,
                                   "category": e.category.astype(str).to_numpy()}))
        shift += int(ets[-1] - t_here) + 1
        prev = p
    seg = hd.iloc[prev:].copy(); seg["ts"] = hts[prev:] + shift
    seg["source"], seg["episode"], seg["category"], seg["is_anomaly"] = "HDFS", -1, "", 0
    parts.append(seg)
    s = pd.concat(parts, ignore_index=True)
    s["component"] = s.component.astype(str)
    s.insert(0, "pos", range(len(s)))
    return s

def describe(name, s):
    w = s.pos // 10
    wa = s.groupby(w).is_anomaly.agg(["sum", "count"])
    wa = wa[wa["count"] == 10]
    log(f"{name}: {len(s):,} events ({(s.is_anomaly==0).sum():,} normal / {s.is_anomaly.sum():,} attack, "
        f"{100*s.is_anomaly.mean():.1f}%); windows of 10: {len(wa):,}; "
        f"with >=1 attack event: {(wa['sum']>0).sum():,}; pure attack: {(wa['sum']==10).sum():,}; "
        f"mixed: {((wa['sum']>0)&(wa['sum']<10)).sum():,}; span {(s.ts.iloc[-1]-s.ts.iloc[0])/3600:.1f} h")

val, test = inject(val_h, val_eps), inject(test_h, test_eps)
train = train.assign(source="HDFS", episode=-1, category="")
train["component"] = train.component.astype(str)
train.insert(0, "pos", range(len(train)))
for name, s in (("TRAIN", train), ("VAL", val), ("TEST", test)):
    describe(name, s)
    s.to_csv(f"{P}/{name.lower()}_stream.csv.gz", index=False, compression="gzip")
cat = pd.concat(test_eps).category.astype(str).value_counts()
log(f"TEST attack categories: {cat.to_dict()}")
ep_len = np.array([len(e) for e in test_eps])
log(f"TEST episode length: median={np.median(ep_len):.0f}, mean={ep_len.mean():.1f}, "
    f"min={ep_len.min()}, max={ep_len.max()}")
open(f"{P}/streams_stats.txt", "w").write("\n".join(out) + "\n")
print(f"[+] saved {P}/train_stream.csv.gz, val_stream.csv.gz, test_stream.csv.gz, streams_stats.txt")
