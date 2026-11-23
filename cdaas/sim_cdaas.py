"""Step 9.1: offline simulation of the CDAAS adaptive state machine (Algorithm 4), all folds."""
import joblib
import numpy as np
import pandas as pd

W, GAS_TX = 10, 55_300            # gas per anchor() tx measured on Besu in step 6
C_LIST, R_LIST = (0.02, 0.05, 0.10, 0.16), (1, 3, 5, 10)
FOLDS = range(5)


def simulate(ev_ts, ev_att, flagged, R):
    n_w = len(flagged)
    mode = np.empty(n_w * W, dtype="<U6")
    submit = np.empty(n_w * W)
    tx, state, cnt, switches, threat_w = 0, "STANDARD", 0, 0, 0
    for w in range(n_w):
        sl = slice(w * W, (w + 1) * W)
        t_end = ev_ts[sl][-1]
        if state == "STANDARD":
            if not flagged[w]:
                mode[sl], submit[sl] = "batch", t_end; tx += 1
            else:
                mode[sl], submit[sl] = "flush", t_end; tx += W
                state, cnt = "THREAT", 0; switches += 1
        else:
            threat_w += 1
            mode[sl], submit[sl] = "threat", ev_ts[sl]; tx += W
            cnt = 0 if flagged[w] else cnt + 1
            if cnt >= R:
                state = "STANDARD"
    wait = submit - ev_ts
    a = ev_att.astype(bool)
    per_event = mode != "batch"
    return {"tx": tx, "gas": tx * GAS_TX, "switches": switches,
            "threat_window_share": threat_w / n_w,
            "attack_per_event_cov": per_event[a].mean(),
            "attack_on_arrival": (mode[a] == "threat").mean(),
            "normal_per_event_share": per_event[~a].mean(),
            "attack_wait_mean": wait[a].mean(), "attack_wait_median": np.median(wait[a]),
            "attack_wait_p95": np.quantile(wait[a], 0.95), "attack_wait_max": wait[a].max()}


rows = []
for k in FOLDS:
    s = pd.read_csv(f"data/processed/test_fold{k}.csv.gz", usecols=["pos", "ts", "is_anomaly"])
    win = pd.read_csv(f"results/windows_fold{k}.csv").sort_values("w")
    thr = joblib.load(f"models/oracle_fold{k}.joblib")["thresholds"]
    n_w = len(win)
    s = s.iloc[:n_w * W]
    ts, att = s.ts.to_numpy().astype(float), s.is_anomaly.to_numpy()
    batch_wait = np.repeat(ts.reshape(-1, W)[:, -1], W) - ts
    a = att.astype(bool)
    base = {"fold": k, "events": len(s), "attack_events": int(a.sum()), "windows": n_w,
            "batch_tx": n_w, "perevent_tx": len(s),
            "batch_attack_wait_mean": batch_wait[a].mean(),
            "batch_attack_wait_median": np.median(batch_wait[a]),
            "batch_attack_wait_p95": np.quantile(batch_wait[a], 0.95),
            "batch_attack_wait_max": batch_wait[a].max()}
    for c in C_LIST:
        flagged = (win.score.to_numpy() >= thr[c])
        for R in R_LIST:
            r = simulate(ts, att, flagged, R)
            r.update(base, c=c, R=R,
                     gas_saving_vs_perevent=1 - r["tx"] / len(s),
                     tx_vs_batch=r["tx"] / n_w)
            rows.append(r)

df = pd.DataFrame(rows)
df.to_csv("results/sim_grid.csv", index=False)
b = df.drop_duplicates("fold")
print("Baselines (mean over folds):")
print(f"  static batch    : {b.batch_tx.mean():,.0f} tx, attack wait mean {b.batch_attack_wait_mean.mean():.1f}s "
      f"median {b.batch_attack_wait_median.mean():.1f}s p95 {b.batch_attack_wait_p95.mean():.1f}s "
      f"max {b.batch_attack_wait_max.mean():.0f}s")
print(f"  static per-event: {b.perevent_tx.mean():,.0f} tx, attack wait 0 s")

cols = ["tx", "gas_saving_vs_perevent", "tx_vs_batch", "attack_per_event_cov", "attack_on_arrival",
        "normal_per_event_share", "attack_wait_mean", "attack_wait_p95", "switches"]
g = df.groupby(["c", "R"])[cols]
summ = g.mean().round(3).astype(str) + " ± " + g.std().round(3).astype(str)
summ.to_csv("results/sim_summary.csv")
pd.set_option("display.width", 250)
print("\nCDAAS, mean ± std over 5 folds:")
print(g.mean().round(3).to_string())
print("\nPer fold, R=5:")
print(df[df.R == 5].pivot_table(index="fold", columns="c",
      values=["gas_saving_vs_perevent", "attack_per_event_cov"]).round(3).to_string())
print("\n[+] saved results/sim_grid.csv, results/sim_summary.csv")
