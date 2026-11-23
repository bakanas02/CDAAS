"""Step 8 figures from the 5-fold blocked cross-validation (300 dpi PNG for the paper)."""
import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score, roc_curve

FOLD_C = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]
FOLD_LS = ["-", "--", "-.", ":", (0, (5, 1, 1, 1))]
C_VALS, C_COL = (0.05, 0.10, 0.16), ["#86b6ef", "#2a78d6", "#104281"]
INK, MUTED, GRID = "#1f1f1e", "#6b6a64", "#e4e3dd"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": INK,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
                     "grid.linewidth": 0.6, "legend.frameon": False, "savefig.dpi": 300})
cv = pd.read_csv("results/cv_folds.csv")
win = {k: pd.read_csv(f"results/windows_fold{k}.csv") for k in cv.fold}

# Fig 1: ROC per fold
fig, ax = plt.subplots(figsize=(4.6, 4.0))
ax.plot([0, 1], [0, 1], color=MUTED, lw=1, ls="--")
for k, d in win.items():
    fpr, tpr, _ = roc_curve(d.y, d.score)
    ax.plot(fpr, tpr, color=FOLD_C[k], ls=FOLD_LS[k], lw=2,
            label=f"fold {k} (WARN {cv.warn_share_test[k]:.0%}), AUC {roc_auc_score(d.y, d.score):.3f}")
ax.set(xlabel="False positive rate", ylabel="True positive rate", xlim=(0, 1), ylim=(0, 1.01),
       title=f"ROC per fold, AUC {cv.roc_auc.mean():.3f} ± {cv.roc_auc.std():.3f}")
ax.legend(loc="lower right", fontsize=8)
fig.tight_layout(); fig.savefig("results/fig8_cv_roc.png"); plt.close(fig)

# Fig 2: recall and FPR per fold for three contamination values
fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharex=True)
x, bw = np.arange(len(cv)), 0.26
for ax, metric, title in ((axes[0], "recall", "Attack-window recall"),
                          (axes[1], "FPR", "False positive rate (normal windows)")):
    for i, c in enumerate(C_VALS):
        vals = cv[f"c{c}_{metric}"]
        bars = ax.bar(x + (i - 1) * bw, vals, bw - 0.03, color=C_COL[i], label=f"contamination {c}")
        if metric == "FPR":
            for b, v in zip(bars, vals):
                if v >= 0.10:
                    ax.text(b.get_x() + b.get_width() / 2, v + 0.01, f"{v:.0%}", ha="center",
                            fontsize=7, color=INK)
    ax.set(title=title, xticks=x,
           xticklabels=[f"fold {k}\nWARN {w:.0%}" for k, w in zip(cv.fold, cv.warn_share_test)],
           ylim=(0, 1.05))
    ax.tick_params(axis="x", labelsize=8)
    ax.grid(axis="x", visible=False)
axes[0].set_ylim(0.8, 1.01)
h_, l_ = axes[0].get_legend_handles_labels()
fig.legend(h_, l_, loc="upper center", ncol=3, fontsize=8.5, bbox_to_anchor=(0.5, 1.0))
fig.tight_layout(rect=(0, 0, 1, 0.92)); fig.savefig("results/fig8_cv_recall_fpr.png"); plt.close(fig)

# Fig 3: score distributions, typical fold vs WARN-burst fold
quiet = int(cv.loc[cv.warn_share_test.idxmin(), "fold"])
burst = int(cv.loc[cv.warn_share_test.idxmax(), "fold"])
fig, axes = plt.subplots(1, 2, figsize=(8.4, 3.3), sharey=True)
for ax, k in zip(axes, (quiet, burst)):
    d, thr = win[k], joblib.load(f"models/oracle_fold{k}.joblib")["thresholds"]
    bins = np.linspace(min(d.score.min() for d in win.values()), max(d.score.max() for d in win.values()), 45)
    ax.hist(d.score[d.y == 0], bins=bins, color=FOLD_C[0], alpha=0.85, label="normal windows",
            edgecolor="white", lw=0.5)
    ax.hist(d.score[d.y == 1], bins=bins, color=FOLD_C[1], alpha=0.85, label="attack windows",
            edgecolor="white", lw=0.5)
    for i, c in enumerate(C_VALS):
        ax.axvline(thr[c], color=C_COL[i], lw=1.4, ls="--")
        ax.text(thr[c], 0.97, f" c={c}", transform=ax.get_xaxis_transform(), rotation=90,
                va="top", fontsize=7, color=INK)
    ax.set(yscale="log", xlabel="Anomaly score", title=f"fold {k}, HDFS WARN share {cv.warn_share_test[k]:.0%}")
axes[0].set_ylabel("Windows"); axes[0].legend(fontsize=8, loc="upper left")
fig.tight_layout(); fig.savefig("results/fig8_score_quiet_vs_burst.png"); plt.close(fig)

# Table for the paper
rows = []
for c in C_VALS:
    rows.append({"contamination": c, **{m: f"{cv[f'c{c}_{m}'].mean():.3f} ± {cv[f'c{c}_{m}'].std():.3f}"
                                        for m in ("recall", "precision", "F1", "FPR", "episodes")}})
tab = pd.DataFrame(rows)
tab.to_csv("results/table8_cv_metrics.csv", index=False)
print(tab.to_string(index=False))
print(f"\nROC-AUC {cv.roc_auc.mean():.3f} ± {cv.roc_auc.std():.3f} | PR-AUC {cv.pr_auc.mean():.3f} ± {cv.pr_auc.std():.3f}")
print("[+] results/fig8_cv_roc.png, fig8_cv_recall_fpr.png, fig8_score_quiet_vs_burst.png, table8_cv_metrics.csv")
