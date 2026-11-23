"""Step 10.1: tamper-detection experiment (TDR) against the anchors stored on Besu."""
import argparse, hashlib, json
import numpy as np
import pandas as pd
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

ap = argparse.ArgumentParser()
ap.add_argument("tag")
ap.add_argument("--trials", type=int, default=500)
ap.add_argument("--rpc", default="http://127.0.0.1:21001")
args = ap.parse_args()
D = "results/onchain"
rng = np.random.default_rng(7)
sha = lambda b: hashlib.sha256(b).digest()


def merkle(leaves):
    lv = list(leaves)
    while len(lv) > 1:
        if len(lv) % 2: lv.append(lv[-1])
        lv = [sha(lv[i] + lv[i + 1]) for i in range(0, len(lv), 2)]
    return lv[0]


S = json.load(open(f"{D}/{args.tag}_summary.json"))
A = pd.read_csv(f"{D}/{args.tag}_actions.csv")
E = pd.read_csv(f"{D}/{args.tag}_events.csv", dtype={"component": str, "source": str})
fold, run_id = S["fold"], int(E.run_id.iloc[0])
leaf = lambda r: sha(f"{run_id}|{fold}|{r['pos']}|{r['ts']}|{r['severity']}|{r['component']}|{r['source']}".encode())

w3 = Web3(Web3.HTTPProvider(args.rpc, request_kwargs={"timeout": 120}))
w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
info = json.load(open("build/contract.json"))
C = w3.eth.contract(address=info["address"], abi=info["abi"])
b0, b1 = int(A.block.min()), int(A.block.max())
chain = set()
for lo in range(b0, b1 + 1, 5):
    for ev in C.events.Anchored().get_logs(from_block=lo, to_block=min(lo + 4, b1)):
        chain.add(bytes(ev["args"]["root"]))
run_roots = {bytes.fromhex(x[2:]) for x in A.root}
chain &= run_roots
print(f"[{args.tag}] on-chain anchors found for this run: {len(chain):,} / {len(A):,} planned")

E = E.sort_values("pos").reset_index(drop=True)
E["leaf"] = [leaf(r) for r in E.to_dict("records")]
amode = A.set_index("action_id")["mode"]
groups = E.groupby("action_id").indices


def commitments(df):
    out = {}
    for aid, idx in df.groupby("action_id").indices.items():
        rows = df.iloc[idx]
        out[aid] = merkle(rows.leaf.tolist()) if amode[aid] == "batch" else rows.leaf.iloc[0]
    return out


com = commitments(E)
ok = sum(c in chain for c in com.values())
print(f"A) audit of untampered log: {ok:,}/{len(com):,} commitments verified on-chain "
      f"({100*ok/len(com):.2f}%), events covered: {E.action_id.ge(0).mean():.2%}")


def detected(df_new, touched):
    present = set(df_new.action_id[df_new.action_id.isin(touched)])
    for aid in touched:
        if aid not in present:
            return True
        rows = df_new[df_new.action_id == aid]
        c = merkle(rows.leaf.tolist()) if amode[aid] == "batch" else (
            rows.leaf.iloc[0] if len(rows) == 1 else None)
        if c is None or c not in chain:
            return True
    return False


res = []
for scen in ("modify", "delete", "insert", "timeshift"):
    for _ in range(args.trials):
        i = int(rng.integers(len(E)))
        aid = int(E.action_id[i])
        df = E.iloc[groups[aid]].copy()
        j = df.index.get_loc(i) if i in df.index else 0
        if scen == "modify":
            df.iloc[j, df.columns.get_loc("severity")] = (int(df.iloc[j].severity) + 1) % 4
        elif scen == "timeshift":
            df.iloc[j, df.columns.get_loc("ts")] = int(df.iloc[j].ts) - int(rng.integers(1, 3600))
        if scen in ("modify", "timeshift"):
            r = df.iloc[j].to_dict(); df.iloc[j, df.columns.get_loc("leaf")] = leaf(r)
        elif scen == "delete":
            df = df.drop(df.index[j])
        elif scen == "insert":
            fake = df.iloc[j].to_dict(); fake["pos"] = float(fake["pos"]) + 0.5
            fake["component"] = "forged"; fake["leaf"] = leaf(fake)
            df = pd.concat([df, pd.DataFrame([fake])]).sort_values("pos")
        res.append({"scenario": scen, "mode": amode[aid], "attack_event": int(E.is_anomaly[i]),
                    "detected": detected(df, [aid])})
R = pd.DataFrame(res)
tdr = R.groupby("scenario").detected.mean()
print("\nB) tamper detection after anchoring (TDR):")
print(R.pivot_table(index="scenario", columns="mode", values="detected", aggfunc="mean").round(4).to_string())
print(f"   overall TDR = {R.detected.mean():.4f} over {len(R):,} tampering trials")

att = E[E.is_anomaly == 1].vw_s.dropna().to_numpy()
ds = np.array([0, 1, 2, 5, 10, 20, 30, 60, 120, 180, 300])
expo = pd.DataFrame({"delay_s": ds, "p_undetected": [(att > d).mean() for d in ds]})
print("\nC) attack events: P(attacker rewriting after d seconds stays undetected) = P(VW > d)")
print(expo.to_string(index=False))

R.to_csv(f"{D}/{args.tag}_tamper_trials.csv", index=False)
expo.to_csv(f"{D}/{args.tag}_exposure.csv", index=False)
json.dump({"tag": args.tag, "audit_verified": ok, "audit_total": len(com),
           "tdr_overall": float(R.detected.mean()), "tdr_by_scenario": tdr.to_dict(),
           "trials": len(R)}, open(f"{D}/{args.tag}_tamper.json", "w"), indent=2)
print(f"\n[+] saved {D}/{args.tag}_tamper.json, _tamper_trials.csv, _exposure.csv")
