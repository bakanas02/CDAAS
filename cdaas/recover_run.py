"""Rebuild the result files of an interrupted cdaas_run.py run directly from the blockchain."""
import argparse, glob, hashlib, json, os, re
import joblib
import numpy as np
import pandas as pd
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

ap = argparse.ArgumentParser()
ap.add_argument("--fold", type=int, default=1)
ap.add_argument("--c", type=float, default=0.10)
ap.add_argument("--R", type=int, default=1)
ap.add_argument("--policy", default="cdaas", choices=["cdaas", "batch", "perevent"])
ap.add_argument("--speed", type=float, default=60.0)
ap.add_argument("--rpc", default="http://127.0.0.1:21001")
args = ap.parse_args()
W, OUT = 10, "results/onchain"
tag = f"fold{args.fold}_{args.policy}" + (f"_c{args.c}_R{args.R}" if args.policy == "cdaas" else "")
sf = sorted(glob.glob(f"{OUT}/{tag}_*_senders.json"))[-1]
RUN_ID = int(re.search(r"_(\d{9,})_senders\.json$", sf).group(1))
print(f"[{tag}] RUN_ID={RUN_ID} (from {sf})")
sha = lambda b: hashlib.sha256(b).digest()


def merkle(leaves):
    lv = list(leaves)
    while len(lv) > 1:
        if len(lv) % 2: lv.append(lv[-1])
        lv = [sha(lv[i] + lv[i + 1]) for i in range(0, len(lv), 2)]
    return lv[0]


# ---- identical plan to cdaas_run.py ----
s = pd.read_csv(f"data/processed/test_fold{args.fold}.csv.gz")
win = pd.read_csv(f"results/windows_fold{args.fold}.csv").sort_values("w").reset_index(drop=True)
thr = joblib.load(f"models/oracle_fold{args.fold}.joblib")["thresholds"][args.c]
n_w = len(win)
s = s.iloc[:n_w * W].reset_index(drop=True)
flag = (win.score.to_numpy()[:n_w] >= thr)
s["h"] = [sha(f"{RUN_ID}|{args.fold}|{r.pos}|{r.ts}|{r.severity}|{r.component}|{r.source}".encode())
          for r in s.itertuples()]
ts = s.ts.to_numpy().astype(float)
actions, ev_action, state, cnt = [], np.full(len(s), -1), "STANDARD", 0
for w in range(n_w):
    idx = range(w * W, (w + 1) * W)
    if args.policy == "batch" or (args.policy == "cdaas" and state == "STANDARD" and not flag[w]):
        ev_action[list(idx)] = len(actions)
        actions.append((ts[idx[-1]], "batch", merkle(s.h[list(idx)]), 0, W, idx[0]))
        continue
    if args.policy == "cdaas" and state == "STANDARD":
        for i in idx:
            ev_action[i] = len(actions); actions.append((ts[idx[-1]], "flush", s.h[i], 1, 1, i))
        state, cnt = "THREAT", 0
        continue
    for i in idx:
        ev_action[i] = len(actions); actions.append((ts[i], "threat", s.h[i], 1, 1, i))
    if args.policy == "cdaas":
        cnt = 0 if flag[w] else cnt + 1
        if cnt >= args.R:
            state = "STANDARD"
A = pd.DataFrame(actions, columns=["t_data", "mode", "root", "mode_code", "count", "first_pos"])
A = A.sort_values("t_data", kind="stable").reset_index().rename(columns={"index": "action_id"})
print(f"  plan rebuilt: {len(A):,} anchors {A['mode'].value_counts().to_dict()}")

# ---- read Anchored events from the chain ----
w3 = Web3(Web3.HTTPProvider(args.rpc, request_kwargs={"timeout": 120}))
w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
info = json.load(open("build/contract.json"))
C = w3.eth.contract(address=info["address"], abi=info["abi"])
head = w3.eth.block_number
lo, hi = 0, head
while lo < hi:
    mid = (lo + hi) // 2
    if w3.eth.get_block(mid).timestamp < RUN_ID: lo = mid + 1
    else: hi = mid
start = lo
want = {bytes(r): i for i, r in enumerate(A.root)}
found, blk_ts = {}, {}
for b in range(start, head + 1, 5):
    for ev in C.events.Anchored().get_logs(from_block=b, to_block=min(b + 4, head)):
        r = bytes(ev["args"]["root"])
        if r in want:
            found[r] = (ev["blockNumber"], "0x" + bytes(ev["transactionHash"]).hex())
print(f"  scanned blocks {start:,}..{head:,}: {len(found):,}/{len(A):,} anchors of this run found on-chain")
for bn in sorted({v[0] for v in found.values()}):
    blk_ts[bn] = w3.eth.get_block(bn).timestamp

A["block"] = [found.get(bytes(r), (np.nan, None))[0] for r in A.root]
A["tx_hash"] = [found.get(bytes(r), (None, None))[1] for r in A.root]
A["status"] = A.block.notna().astype(float)
A["t_seen"] = [float(blk_ts[b]) if b == b else np.nan for b in A.block]
T0 = np.nanmin(A.t_seen) - 1.0
A["t_send"] = T0 + (A.t_data - A.t_data.iloc[0]) / args.speed
A["confirm_s"] = A.t_seen - A.t_send
samp = A.dropna(subset=["tx_hash"]).sample(min(300, int(A.status.sum())), random_state=0)
gas = [w3.eth.get_transaction_receipt(h).gasUsed for h in samp.tx_hash]
g_mean = float(np.mean(gas))
A["gas_used"] = np.where(A.status == 1, g_mean, np.nan)
A["root"] = ["0x" + bytes(x).hex() for x in A.root]
A.to_csv(f"{OUT}/{tag}_actions.csv", index=False)

E = pd.DataFrame({"run_id": RUN_ID, "pos": s.pos, "ts": s.ts, "is_anomaly": s.is_anomaly, "episode": s.episode,
                  "hash": ["0x" + h.hex() for h in s.h], "action_id": ev_action,
                  "severity": s.severity, "component": s.component, "source": s.source})
act = A.set_index("action_id")
E["mode"] = act.loc[E.action_id, "mode"].to_numpy()
E["wait_s"] = act.loc[E.action_id, "t_data"].to_numpy() - E.ts
E["confirm_s"] = act.loc[E.action_id, "confirm_s"].to_numpy()
E["vw_s"] = E.wait_s + E.confirm_s
E.to_csv(f"{OUT}/{tag}_events.csv", index=False)
a, ok = E.is_anomaly == 1, A.status == 1
S = {"tag": tag, "run_id": RUN_ID, "fold": args.fold, "policy": args.policy, "c": args.c, "R": args.R,
     "speed": args.speed, "events": len(E), "attack_events": int(a.sum()), "tx": len(A),
     "tx_ok": int(ok.sum()), "tx_failed_or_missing": int((~ok).sum()),
     "gas_total": float(A.gas_used.sum()), "gas_per_tx_mean": g_mean, "gas_sampled_receipts": len(gas),
     "gas_by_mode": A.groupby("mode").gas_used.sum().to_dict(), "tx_by_mode": A["mode"].value_counts().to_dict(),
     "confirm_s_mean": float(A.confirm_s.mean()), "confirm_s_median": float(A.confirm_s.median()),
     "confirm_s_p95": float(A.confirm_s.quantile(.95)), "confirm_s_max": float(A.confirm_s.max()),
     "attack_per_event_cov": float((E["mode"][a] != "batch").mean()),
     "attack_vw_mean": float(E.vw_s[a].mean()), "attack_vw_median": float(E.vw_s[a].median()),
     "attack_vw_p95": float(E.vw_s[a].quantile(.95)), "attack_vw_max": float(E.vw_s[a].max()),
     "attack_wait_mean": float(E.wait_s[a].mean()),
     "blocks": int(A.block.max() - A.block.min() + 1) if ok.any() else 0,
     "reconstructed_from_chain": True,
     "note": "send times estimated from schedule (T0 = first anchor block ts - 1 s); confirm includes backlog"}
json.dump(S, open(f"{OUT}/{tag}_summary.json", "w"), indent=2, default=float)
print(json.dumps(S, indent=2, default=float))
