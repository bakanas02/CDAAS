"""Step 10.2: final figures and tables for the paper (on-chain runs + simulation)."""
import json, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

D, OUT = "results/onchain", "results/paper"
os.makedirs(OUT, exist_ok=True)
RUNS = [("fold0_batch", "Static batch (fold 0)"),
        ("fold0_cdaas_c0.1_R1", "CDAAS (fold 0, quiet)"),
        ("fold1_cdaas_c0.1_R1", "CDAAS (fold 1, WARN burst, chain saturated)")]
COL = {"fold0_batch": "#eb6834", "fold0_cdaas_c0.1_R1": "#2a78d6", "fold1_cdaas_c0.1_R1": "#1baf7a"}
LS = {"fold0_batch": "--", "fold0_cdaas_c0.1_R1": "-", "fold1_cdaas_c0.1_R1": "-."}
INK, MUTED, GRID = "#1f1f1e", "#6b6a64", "#e4e3dd"
GAS_TX = 55_290
plt.rcParams.update({"font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": INK,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
                     "grid.linewidth": 0.6, "legend.frameon": False, "savefig.dpi": 300})
runs = [(t, l) for t, l in RUNS if os.path.exists(f"{D}/{t}_summary.json")]

rows = []
for t, lab in runs:
    S = json.load(open(f"{D}/{t}_summary.json"))
    E = pd.read_csv(f"{D}/{t}_events.csv", usecols=["is_anomaly", "vw_s", "wait_s"])
    a = E[E.is_anomaly == 1]
    tam = json.load(open(f"{D}/{t}_tamper.json")) if os.path.exists(f"{D}/{t}_tamper.json") else {}
    rows.append({"run": lab, "events": S["events"], "attack events": S["attack_events"],
                 "anchor tx": S["tx"], "tx ok": S["tx_ok"], "gas total (M)": round(S["gas_total"] / 1e6, 1),
                 "gas saving vs per-event": f"{1 - S['tx'] / S['events']:.1%}",
                 "attack events anchored per-event": f"{S['attack_per_event_cov']:.1%}",
                 "attack wait mean (s)": round(a.wait_s.mean(), 1),
                 "confirm median / p95 (s)": f"{S['confirm_s_median']:.1f} / {S['confirm_s_p95']:.1f}",
                 "attack VW mean (s)": round(a.vw_s.mean(), 1), "attack VW median (s)": round(a.vw_s.median(), 1),
                 "attack VW p95 (s)": round(a.vw_s.quantile(.95), 1), "attack VW max (s)": round(a.vw_s.max(), 1),
                 "TDR after anchoring": f"{tam['tdr_overall']:.1%}" if tam else "n/a"})
E0 = json.load(open(f"{D}/{runs[0][0]}_summary.json"))
rows.append({"run": "Static per-event (computed)", "events": E0["events"], "attack events": E0["attack_events"],
             "anchor tx": E0["events"], "gas total (M)": round(E0["events"] * GAS_TX / 1e6, 1),
             "gas saving vs per-event": "0.0%", "attack events anchored per-event": "100.0%",
             "attack wait mean (s)": 0.0})
T = pd.DataFrame(rows)
T.to_csv(f"{OUT}/table_onchain_results.csv", index=False)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(T.to_string(index=False))

fig, ax = plt.subplots(figsize=(5.6, 3.8))
d = np.logspace(0, np.log10(400), 200)
for t, lab in runs:
    vw = pd.read_csv(f"{D}/{t}_events.csv", usecols=["is_anomaly", "vw_s"]).query("is_anomaly == 1").vw_s.dropna()
    ax.plot(d, [(vw > x).mean() for x in d], color=COL[t], ls=LS[t], lw=2, label=lab)
ax.set(xscale="log", xlabel="Attacker delay after the event is logged, d (s)",
       ylabel="P(tampering stays undetected)", ylim=(0, 1.02),
       title="Exposure of attack events = P(vulnerability window > d)")
ax.legend(fontsize=8)
fig.tight_layout(); fig.savefig(f"{OUT}/fig10_exposure_curve.png"); plt.close(fig)

labels = [l for _, l in runs] + ["Static per-event\n(computed)"]
vals = [json.load(open(f"{D}/{t}_summary.json"))["tx"] for t, _ in runs] + [E0["events"]]
cols = [COL[t] for t, _ in runs] + ["#6b6a64"]
fig, ax = plt.subplots(figsize=(6.8, 3.8))
bars = ax.bar(range(len(vals)), vals, color=cols, width=0.6)
for b, v in zip(bars, vals):
    ax.text(b.get_x() + b.get_width() / 2, v + max(vals) * 0.01, f"{v:,}", ha="center", fontsize=8.5, color=INK)
ax.set(xticks=range(len(vals)), xticklabels=[l.replace(" (", "\n(").replace(", chain", ",\nchain") for l in labels],
       ylabel="Anchor transactions (65,340 events)", title="On-chain cost per anchoring policy")
ax.tick_params(axis="x", labelsize=8); ax.grid(axis="x", visible=False)
fig.tight_layout(); fig.savefig(f"{OUT}/fig10_tx_per_policy.png"); plt.close(fig)

if os.path.exists("results/sim_grid.csv"):
    g = pd.read_csv("results/sim_grid.csv").groupby(["c", "R"])[["gas_saving_vs_perevent", "attack_per_event_cov"]].mean().reset_index()
    fig, ax = plt.subplots(figsize=(7.0, 3.8))
    mk = {1: "o", 3: "s", 5: "^", 10: "D"}
    ccol = {0.02: "#86b6ef", 0.05: "#5598e7", 0.10: "#2a78d6", 0.16: "#104281"}
    for _, r in g.iterrows():
        ax.scatter(r.gas_saving_vs_perevent, r.attack_per_event_cov, marker=mk[int(r.R)], s=46,
                   color=ccol.get(round(r.c, 2), "#2a78d6"), edgecolor="white", lw=1.5, zorder=3)
    for R_, m in mk.items():
        ax.scatter([], [], marker=m, color=MUTED, label=f"R = {R_}")
    for c_, cc in ccol.items():
        ax.scatter([], [], marker="o", color=cc, label=f"c = {c_}")
    op = g[(g.c.round(2) == 0.10) & (g.R == 1)]
    if len(op):
        ax.annotate("operating point\nc = 0.10, R = 1", (op.gas_saving_vs_perevent.iat[0], op.attack_per_event_cov.iat[0]),
                    xytext=(-110, -45), textcoords="offset points", fontsize=8.5, color=INK,
                    arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8))
    ax.axhline(0.995, color=MUTED, lw=1, ls=":")
    ax.text(1.0, 0.995, "coverage target 99.5 % ", transform=ax.get_yaxis_transform(), ha="right",
            fontsize=7.5, color=MUTED, va="bottom")
    ax.set(xlabel="Gas saving vs per-event anchoring (mean of 5 folds)",
           ylabel="Attack events anchored per-event", title="CDAAS trade-off (simulation, 5 folds)")
    ax.legend(fontsize=7.5, loc="center left", bbox_to_anchor=(1.01, 0.5))
    fig.tight_layout(); fig.savefig(f"{OUT}/fig10_tradeoff_simulation.png"); plt.close(fig)

print(f"\n[+] {OUT}/table_onchain_results.csv, fig10_exposure_curve.png, fig10_tx_per_policy.png, "
      f"fig10_tradeoff_simulation.png")
