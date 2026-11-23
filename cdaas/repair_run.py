"""Re-check transactions whose receipt was missing after a run and recompute the summary."""
import json, shutil, sys, time
import numpy as np
import pandas as pd
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

tag = sys.argv[1]
D = "results/onchain"
w3 = Web3(Web3.HTTPProvider("http://127.0.0.1:8545", request_kwargs={"timeout": 60}))
w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
A = pd.read_csv(f"{D}/{tag}_actions.csv")
E = pd.read_csv(f"{D}/{tag}_events.csv")
S = json.load(open(f"{D}/{tag}_summary.json"))
for f in ("actions.csv", "events.csv", "summary.json"):
    shutil.copy(f"{D}/{tag}_{f}", f"{D}/{tag}_{f}.bak")

bad = A.index[A.status != 1]
print(f"{tag}: {len(bad)} tx without a successful receipt; seen in a block by the watcher: "
      f"{A.loc[bad, 't_seen'].notna().sum()}")
found = reverted = missing = fallback = 0
blk_ts = {}
for i in bad:
    r = None
    for _ in range(10):
        try:
            r = w3.eth.get_transaction_receipt(A.at[i, "tx_hash"]); break
        except Exception:
            time.sleep(1)
    if r is None:
        missing += 1; continue
    A.at[i, "gas_used"], A.at[i, "status"], A.at[i, "block"] = r.gasUsed, r.status, r.blockNumber
    if pd.isna(A.at[i, "t_seen"]):
        if r.blockNumber not in blk_ts:
            blk_ts[r.blockNumber] = w3.eth.get_block(r.blockNumber).timestamp
        A.at[i, "t_seen"] = float(blk_ts[r.blockNumber]); fallback += 1
    found += 1; reverted += int(r.status != 1)
print(f"  receipts recovered: {found} (of which reverted: {reverted}); still missing: {missing}; "
      f"confirm time from block timestamp: {fallback}")

A["confirm_s"] = A.t_seen - A.t_send
cmap = A.set_index("action_id").confirm_s
E["confirm_s"] = cmap.loc[E.action_id].to_numpy()
E["vw_s"] = E.wait_s + E.confirm_s
A.to_csv(f"{D}/{tag}_actions.csv", index=False); E.to_csv(f"{D}/{tag}_events.csv", index=False)
a, ok = E.is_anomaly == 1, A.status == 1
S.update({"tx_ok": int(ok.sum()), "tx_failed_or_missing": int((~ok).sum()),
          "tx_reverted": int((A.status == 0).sum()), "tx_no_receipt": int(A.status.isna().sum()),
          "gas_total": float(A.gas_used.sum()),
          "gas_by_mode": A.groupby("mode").gas_used.sum().to_dict(),
          "gas_per_tx_mean": float(A.gas_used.mean()),
          "confirm_s_mean": float(A.confirm_s.mean()), "confirm_s_median": float(A.confirm_s.median()),
          "confirm_s_p95": float(A.confirm_s.quantile(.95)), "confirm_s_max": float(A.confirm_s.max()),
          "attack_vw_mean": float(E.vw_s[a].mean()), "attack_vw_median": float(E.vw_s[a].median()),
          "attack_vw_p95": float(E.vw_s[a].quantile(.95)), "attack_vw_max": float(E.vw_s[a].max()),
          "repaired": True})
json.dump(S, open(f"{D}/{tag}_summary.json", "w"), indent=2, default=float)
print(json.dumps({k: S[k] for k in ("tx", "tx_ok", "tx_reverted", "tx_no_receipt", "gas_total",
                                     "confirm_s_median", "confirm_s_p95", "attack_vw_mean",
                                     "attack_vw_median", "attack_vw_p95")}, indent=2, default=float))
