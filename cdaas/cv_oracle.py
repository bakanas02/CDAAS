"""Step 8.5: blocked time-series cross-validation of the Isolation Forest oracle."""
import json, os
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.preprocessing import StandardScaler

P, W, SEED, K = "data/processed", 10, 42, 5
N_TEST_H, N_TEST_G, CH, N_CH, GUARD = 55_343, 10_000, 1_000, 56, 10_000
EP_MIN, EP_MAX, MAX_GAP = 10, 500, 60
CONTAM = (0.05, 0.10, 0.16)
OPER_C = 0.16
FEATS = ["f", "s", "H"]
rng = np.random.default_rng(SEED)
os.makedirs("models", exist_ok=True); os.makedirs("results", exist_ok=True)

h = pd.read_csv(f"{P}/hdfs_events.csv.gz", usecols=["ts", "severity", "component", "is_anomaly"],
                dtype={"severity": "int8", "is_anomaly": "int8"})
h = h[h.is_anomaly == 0].reset_index(drop=True)
N = len(h)
warn_all = float((h.severity > 0).mean())
print(f"normal HDFS lines: {N:,}; WARN share overall: {warn_all:.3f}")

g = pd.read_csv(f"{P}/guide_events.csv.gz", usecols=["ts", "severity", "component", "incident", "category"],
                dtype={"component": "category", "incident": "category", "category": "category", "severity": "int8"})
sizes = g.groupby("incident", observed=True).size()
elig = sizes[(sizes >= EP_MIN) & (sizes <= EP_MAX)].index.to_numpy()
rng.shuffle(elig)
groups = g.groupby("incident", observed=True).indices
ptr = 0


def take(budget):
    global ptr
    eps, total = [], 0
    while total < budget:
        e = g.iloc[groups[elig[ptr]]].sort_values("ts").iloc[:budget - total]
        eps.append(e); total += len(e); ptr += 1
    return eps


def inject(hd, eps):
    n, k = len(hd), len(eps)
    gap_min = min(200, n // (k + 1) // 2)
    cuts = np.sort(rng.integers(0, n - gap_min * (k + 1) + 1, size=k))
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
                                   "component": e.component.astype(str).to_numpy(), "is_anomaly": 1,
                                   "source": "GUIDE", "episode": j,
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


def windows(s):
    s = s.copy(); s["w"] = s.pos // W
    full = s.groupby("w").size(); s = s[s.w.isin(full[full == W].index)]
    gr = s.groupby("w")
    df = pd.DataFrame({"t0": gr.ts.min(), "t1": gr.ts.max(), "s": gr.severity.mean(),
                       "n_attack": gr.is_anomaly.sum(), "episode": gr.episode.max()})
    df["f"] = W / (df.t1 - df.t0 + 1)
    c = s.groupby(["w", "component"]).size().rename("n").reset_index()
    c["p"] = c.n / W
    df["H"] = (-(c.p * np.log2(c.p)).groupby(c.w).sum()).clip(lower=0)
    df["y"] = (df.n_attack > 0).astype(int)
    return df.reset_index()


rows, folds = [], {}
blk = N // K
for k in range(K):
    t0 = k * blk + (blk - N_TEST_H) // 2
    test_h = h.iloc[t0:t0 + N_TEST_H]
    lo, hi = max(0, t0 - GUARD), t0 + N_TEST_H + GUARD
    cand = np.linspace(0, N - CH, 400).astype(int)
    cand = cand[(cand + CH <= lo) | (cand >= hi)]
    starts = cand[np.linspace(0, len(cand) - 1, N_CH).astype(int)]
    train = pd.concat([h.iloc[s:s + CH] for s in starts]).reset_index(drop=True)
    train = train.assign(source="HDFS", episode=-1, category="")
    train.insert(0, "pos", range(len(train)))
    test = inject(test_h.reset_index(drop=True), take(N_TEST_G))

    tr, te = windows(train), windows(test)
    if not (tr[FEATS].std() > 0).all():
        print(f"[!] fold {k}: constant feature in TRAIN: {tr[FEATS].std().to_dict()}")
    sc = StandardScaler().fit(tr[FEATS])
    m = IsolationForest(n_estimators=200, contamination="auto", random_state=SEED, n_jobs=-1)
    m.fit(sc.transform(tr[FEATS]))
    tr["score"] = -m.score_samples(sc.transform(tr[FEATS]))
    te["score"] = -m.score_samples(sc.transform(te[FEATS]))
    thr_by_c = {c: float(np.quantile(tr.score, 1 - c)) for c in (0.01, 0.02, 0.05, 0.08, 0.10, 0.12, 0.16, 0.20)}
    joblib.dump({"scaler": sc, "model": m, "thresholds": thr_by_c, "features": FEATS, "window": W,
                 "fold": k}, f"models/oracle_fold{k}.joblib")
    test.to_csv(f"{P}/test_fold{k}.csv.gz", index=False, compression="gzip")
    te.to_csv(f"results/windows_fold{k}.csv", index=False)

    warn = float((test_h.severity > 0).mean())
    row = {"fold": k, "test_hdfs_from": t0, "warn_share_test": round(warn, 3),
           "warn_share_train": round(float((train.severity > 0).mean()), 3),
           "roc_auc": roc_auc_score(te.y, te.score), "pr_auc": average_precision_score(te.y, te.score)}
    for c in CONTAM:
        thr = float(np.quantile(tr.score, 1 - c))
        pr = te.score >= thr
        tp = int((pr & (te.y == 1)).sum()); fp = int((pr & (te.y == 0)).sum())
        fn = int((~pr & (te.y == 1)).sum()); tn = int((~pr & (te.y == 0)).sum())
        prec, rec = tp / max(tp + fp, 1), tp / max(tp + fn, 1)
        ep = te[te.episode >= 0].groupby("episode")
        det = ep.apply(lambda e: (e.score >= thr).any(), include_groups=False)
        row.update({f"c{c}_recall": rec, f"c{c}_FPR": fp / max(fp + tn, 1), f"c{c}_precision": prec,
                    f"c{c}_F1": 2 * prec * rec / max(prec + rec, 1e-12),
                    f"c{c}_acc": (tp + tn) / len(te), f"c{c}_episodes": float(det.mean())})
        if c == OPER_C:
            folds[k] = (sc, m, thr, train, test, te.assign(pred=pr.astype(int)))
    rows.append(row)
    print(f"fold {k}: WARN test={warn:.3f} train={row['warn_share_train']:.3f} | AUC={row['roc_auc']:.3f} | "
          + " | ".join(f"c={c}: R={row[f'c{c}_recall']:.3f} FPR={row[f'c{c}_FPR']:.3f} "
                       f"F1={row[f'c{c}_F1']:.3f}" for c in CONTAM))

cv = pd.DataFrame(rows)
cv.to_csv("results/cv_folds.csv", index=False)
num = cv.drop(columns=["fold", "test_hdfs_from"])
summ = pd.DataFrame({"mean": num.mean(), "std": num.std()}).round(3)
summ.to_csv("results/cv_summary.csv")
print("\n=== mean ± std over", K, "folds ===")
for key in ["roc_auc", "pr_auc"] + [f"c{c}_{m}" for c in CONTAM
                                     for m in ("recall", "FPR", "precision", "F1", "episodes")]:
    print(f"{key:22s} {summ.loc[key, 'mean']:.3f} ± {summ.loc[key, 'std']:.3f}")

rep = int(cv.iloc[(cv.warn_share_test - warn_all).abs().argsort()].fold.iloc[0])
sc, m, thr, train, test, tew = folds[rep]
print(f"\nrepresentative fold (WARN share closest to {warn_all:.3f}): fold {rep}")
joblib.dump({"scaler": sc, "model": m, "threshold": thr, "contamination": OPER_C,
             "features": FEATS, "window": W, "fold": rep}, "models/oracle.joblib")
train.to_csv(f"{P}/train_stream.csv.gz", index=False, compression="gzip")
test.to_csv(f"{P}/test_stream.csv.gz", index=False, compression="gzip")
tew.to_csv("results/oracle_test_windows.csv", index=False)
json.dump({"representative_fold": rep, "warn_share_all": warn_all, "operating_contamination": OPER_C,
           "threshold": thr}, open("results/cv_choice.json", "w"), indent=2)
print("[+] saved results/cv_folds.csv, cv_summary.csv, cv_choice.json")
print(f"[+] models/oracle.joblib + data/processed/test_stream.csv.gz now = fold {rep} (input for step 9)")
