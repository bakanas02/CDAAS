"""Step 8: window features + Isolation Forest oracle."""
import json, os
import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import (average_precision_score, classification_report, confusion_matrix, f1_score,
                             precision_recall_curve, roc_auc_score, roc_curve)
from sklearn.preprocessing import StandardScaler

P, W, SEED = "data/processed", 10, 42
FPR_BUDGET = 0.05   # CDAAS operating point: max recall with FPR <= 5 % on VAL
os.makedirs("models", exist_ok=True); os.makedirs("results", exist_ok=True)
FEATS = ["f", "s", "H"]
BLUE, ORANGE, INK, MUTED, GRID = "#2a78d6", "#eb6834", "#1f1f1e", "#6b6a64", "#e4e3dd"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": INK,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
                     "grid.linewidth": 0.6, "legend.frameon": False, "savefig.dpi": 300})


def windows(path):
    s = pd.read_csv(path, dtype={"component": str, "category": str})
    s["w"] = s.pos // W
    full = s.groupby("w").size()
    s = s[s.w.isin(full[full == W].index)]
    g = s.groupby("w")
    df = pd.DataFrame({"t0": g.ts.min(), "t1": g.ts.max(), "s": g.severity.mean(),
                       "n_attack": g.is_anomaly.sum(),
                       "episode": g.episode.max(),
                       "category": g.category.agg(lambda c: c.dropna().mode().iat[0]
                                                  if c.notna().any() else "")})
    df["f"] = W / (df.t1 - df.t0 + 1)
    c = s.groupby(["w", "component"]).size().rename("n").reset_index()
    c["p"] = c.n / W
    df["H"] = (-(c.p * np.log2(c.p)).groupby(c.w).sum())
    df["y"] = (df.n_attack > 0).astype(int)
    return df.reset_index()


tr, va, te = (windows(f"{P}/{n}_stream.csv.gz") for n in ("train", "val", "test"))
print(f"windows: TRAIN {len(tr):,} | VAL {len(va):,} ({va.y.sum()} attack) | "
      f"TEST {len(te):,} ({te.y.sum()} attack)")
print("TRAIN feature means:", tr[FEATS].mean().round(3).to_dict(), "| std:", tr[FEATS].std().round(3).to_dict())
assert (tr[FEATS].std() > 0).all(), "a feature is constant in TRAIN -> Isolation Forest ignores it"

sc = StandardScaler().fit(tr[FEATS])
m = IsolationForest(n_estimators=200, contamination="auto", random_state=SEED, n_jobs=-1)
m.fit(sc.transform(tr[FEATS]))                       # normal windows only, labels unused
score = lambda d: -m.score_samples(sc.transform(d[FEATS]))   # higher = more anomalous
tr["score"], va["score"], te["score"] = score(tr), score(va), score(te)

thr_A = float(np.quantile(tr.score, 1 - 0.16))
p, r, t = precision_recall_curve(va.y, va.score)
f1 = 2 * p * r / np.clip(p + r, 1e-12, None)
thr_C = float(t[np.nanargmax(f1[:-1])])                          # max-F1 on VAL (reported only)
thr_B = float(np.quantile(va.score[va.y == 0], 1 - FPR_BUDGET))  # VAL-calibrated (reported only)
print(f"thresholds: A contamination=0.16 -> {thr_A:.4f} | B VAL FPR<={FPR_BUDGET} -> {thr_B:.4f} | C VAL max-F1 -> {thr_C:.4f}")


def evaluate(d, thr, name):
    pred = (d.score >= thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(d.y, pred, labels=[0, 1]).ravel()
    rep = classification_report(d.y, pred, target_names=["normal", "attack"],
                                output_dict=True, zero_division=0)
    ep = d[d.episode >= 0].groupby("episode")
    det = ep.apply(lambda e: (e.score >= thr).any(), include_groups=False)
    delay = ep.apply(lambda e: int(np.argmax((e.sort_values("w").score >= thr).to_numpy()))
                     if (e.score >= thr).any() else np.nan, include_groups=False)
    cat = d[d.y == 1].assign(pred=pred[d.y == 1]).groupby("category").pred.agg(["mean", "size"])
    res = {"threshold": thr, "TN": int(tn), "FP": int(fp), "FN": int(fn), "TP": int(tp),
           "accuracy": rep["accuracy"], "FPR": fp / (fp + tn),
           "precision_attack": rep["attack"]["precision"], "recall_attack": rep["attack"]["recall"],
           "f1_attack": rep["attack"]["f1-score"], "f1_normal": rep["normal"]["f1-score"],
           "f1_weighted": rep["weighted avg"]["f1-score"],
           "episodes": int(len(det)), "episode_detection_rate": float(det.mean()),
           "delay_windows_median": float(np.nanmedian(delay)), "delay_windows_mean": float(np.nanmean(delay)),
           "recall_by_category": {k: {"recall": round(float(v["mean"]), 3), "windows": int(v["size"])}
                                  for k, v in cat.iterrows()}}
    print(f"\n== TEST, {name} ==")
    print(f"TN={tn} FP={fp} FN={fn} TP={tp} | acc={res['accuracy']:.3f} FPR={res['FPR']:.3f} "
          f"P={res['precision_attack']:.3f} R={res['recall_attack']:.3f} F1={res['f1_attack']:.3f} "
          f"F1w={res['f1_weighted']:.3f}")
    print(f"episodes detected: {det.sum()}/{len(det)} ({100*det.mean():.1f}%), "
          f"delay median={res['delay_windows_median']:.0f} mean={res['delay_windows_mean']:.2f} windows")
    return res, pred


auc, ap = roc_auc_score(te.y, te.score), average_precision_score(te.y, te.score)
print(f"\nTEST ROC-AUC={auc:.4f}  PR-AUC={ap:.4f}  (threshold-free)")
resA, predB = evaluate(te, thr_A, "A: contamination=0.16 (CDAAS operating point)")
resB, predB_val = evaluate(te, thr_B, f"B: VAL FPR<={FPR_BUDGET}")
resC, _ = evaluate(te, thr_C, "C: VAL max-F1")
print("recall by category (A):", {k: float(v["recall"]) for k, v in resA["recall_by_category"].items()})
rows = []
for c in (0.01, 0.02, 0.05, 0.08, 0.10, 0.12, 0.16, 0.20, 0.25):
    th = float(np.quantile(tr.score, 1 - c))
    row = {"contamination": c, "threshold": round(th, 4)}
    for nm, d in (("VAL", va), ("TEST", te)):
        pr = d.score >= th
        tp = int((pr & (d.y == 1)).sum()); fp = int((pr & (d.y == 0)).sum())
        row[f"{nm}_recall"] = round(tp / max((d.y == 1).sum(), 1), 3)
        row[f"{nm}_FPR"] = round(fp / max((d.y == 0).sum(), 1), 3)
        row[f"{nm}_F1"] = round(f1_score(d.y, pr), 3)
    rows.append(row)
sweep = pd.DataFrame(rows); sweep.to_csv("results/threshold_sweep.csv", index=False)
print("\nThreshold sensitivity (threshold = TRAIN score quantile, no attack labels used):")
print(sweep.to_string(index=False))
print("VAL normal-score quantiles 50/90/95/99:", np.quantile(va.score[va.y == 0], [.5, .9, .95, .99]).round(3),
      "| TEST normal:", np.quantile(te.score[te.y == 0], [.5, .9, .95, .99]).round(3))

json.dump({"roc_auc": auc, "pr_auc": ap, "n_estimators": 200, "seed": SEED,
           "A_contamination_0.16": resA, "B_val_fpr_budget": resB, "C_val_max_f1": resC, "fpr_budget": FPR_BUDGET},
          open("results/oracle_metrics.json", "w"), indent=2, default=float)
joblib.dump({"scaler": sc, "model": m, "threshold": thr_A, "contamination": 0.16, "features": FEATS, "window": W},
            "models/oracle.joblib")
te.assign(pred=predB).to_csv("results/oracle_test_windows.csv", index=False)

# ---------- figures ----------
fpr, tpr, _ = roc_curve(te.y, te.score)
fig, ax = plt.subplots(figsize=(4.2, 3.6))
ax.plot([0, 1], [0, 1], color=MUTED, lw=1, ls="--")
ax.plot(fpr, tpr, color=BLUE, lw=2)
ax.scatter([resA["FPR"]], [resA["recall_attack"]], s=40, color=BLUE, edgecolor="white", lw=2, zorder=3)
ax.annotate(f"operating point (contamination 0.16)\nTPR {resA['recall_attack']:.3f}, FPR {resA['FPR']:.3f}",
            (resA["FPR"], resA["recall_attack"]),
            xytext=(min(resA["FPR"] + 0.12, 0.6), max(resA["recall_attack"] - 0.2, 0.1)),
            color=INK, fontsize=9, arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8))
ax.set(xlabel="False positive rate", ylabel="True positive rate", xlim=(0, 1), ylim=(0, 1.01),
       title=f"ROC, TEST windows (AUC = {auc:.3f})")
fig.tight_layout(); fig.savefig("results/fig_roc.png"); plt.close(fig)

cm = np.array([[resA["TN"], resA["FP"]], [resA["FN"], resA["TP"]]])
fig, ax = plt.subplots(figsize=(3.8, 3.4))
ax.imshow(cm, cmap=matplotlib.colors.LinearSegmentedColormap.from_list("b", ["#cde2fb", "#184f95"]))
for i in range(2):
    for j in range(2):
        ax.text(j, i, f"{cm[i, j]:,}", ha="center", va="center", fontsize=12,
                color="white" if cm[i, j] > cm.max() / 2 else INK)
ax.set(xticks=[0, 1], yticks=[0, 1], xticklabels=["normal", "attack"], yticklabels=["normal", "attack"],
       xlabel="Predicted", ylabel="Actual", title="Confusion matrix, TEST windows")
ax.grid(False); fig.tight_layout(); fig.savefig("results/fig_confusion.png"); plt.close(fig)

fig, ax = plt.subplots(figsize=(5.2, 3.4))
bins = np.linspace(te.score.min(), te.score.max(), 50)
ax.hist(te.score[te.y == 0], bins=bins, color=BLUE, alpha=0.85, label="normal windows", edgecolor="white", lw=0.5)
ax.hist(te.score[te.y == 1], bins=bins, color=ORANGE, alpha=0.85, label="attack windows", edgecolor="white", lw=0.5)
ax.axvline(thr_A, color=INK, lw=1.2, ls="--")
ax.text(thr_A, ax.get_ylim()[1] * 0.95, " threshold", color=INK, fontsize=9, va="top")
ax.set(xlabel="Anomaly score (higher = more anomalous)", ylabel="Windows", yscale="log",
       title="Isolation Forest scores, TEST")
ax.legend(); fig.tight_layout(); fig.savefig("results/fig_score_hist.png"); plt.close(fig)
print("\n[+] saved models/oracle.joblib, results/oracle_metrics.json, results/oracle_test_windows.csv")
print("[+] figures: results/fig_roc.png, fig_confusion.png, fig_score_hist.png")
