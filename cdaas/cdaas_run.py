"""Step 9.2: run CDAAS (or a static baseline) against the Besu QBFT network.
python cdaas_run.py --fold 0 --c 0.10 --R 1 --policy cdaas --speed 60
  policy: cdaas | batch | perevent ; speed: replay acceleration ; limit: first N events only
"""
import argparse, hashlib, json, os, threading, time
from concurrent.futures import ThreadPoolExecutor

import joblib
import numpy as np
import pandas as pd
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

ap = argparse.ArgumentParser()
ap.add_argument("--fold", type=int, default=0)
ap.add_argument("--c", type=float, default=0.10)
ap.add_argument("--R", type=int, default=1)
ap.add_argument("--policy", default="cdaas", choices=["cdaas", "batch", "perevent"])
ap.add_argument("--speed", type=float, default=60.0)
ap.add_argument("--senders", type=int, default=16)
ap.add_argument("--limit", type=int, default=0)
ap.add_argument("--rpc", default="http://127.0.0.1:8545")
args = ap.parse_args()
W = 10
tag = f"fold{args.fold}_{args.policy}" + (f"_c{args.c}_R{args.R}" if args.policy == "cdaas" else "")
if args.limit: tag += f"_limit{args.limit}"
OUT = "results/onchain"; os.makedirs(OUT, exist_ok=True)
RUN_ID = int(time.time())          # salt: makes every run's hashes unique (contract is write-once)


def w3_new():
    w3 = Web3(Web3.HTTPProvider(args.rpc, request_kwargs={"timeout": 60}))
    w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
    return w3


sha = lambda b: hashlib.sha256(b).digest()


def merkle(leaves):
    lv = list(leaves)
    while len(lv) > 1:
        if len(lv) % 2: lv.append(lv[-1])
        lv = [sha(lv[i] + lv[i + 1]) for i in range(0, len(lv), 2)]
    return lv[0]


# ---------------- 1. events, oracle decisions, anchoring plan ----------------
s = pd.read_csv(f"data/processed/test_fold{args.fold}.csv.gz")
win = pd.read_csv(f"results/windows_fold{args.fold}.csv").sort_values("w").reset_index(drop=True)
thr = joblib.load(f"models/oracle_fold{args.fold}.joblib")["thresholds"][args.c]
n_w = len(win) if not args.limit else min(len(win), args.limit // W)
s = s.iloc[:n_w * W].reset_index(drop=True)
flag = (win.score.to_numpy()[:n_w] >= thr)
s["h"] = [sha(f"{RUN_ID}|{args.fold}|{r.pos}|{r.ts}|{r.severity}|{r.component}|{r.source}".encode())
          for r in s.itertuples()]
ts = s.ts.to_numpy().astype(float)

actions = []
ev_action = np.full(len(s), -1)
state, cnt = "STANDARD", 0
for w in range(n_w):
    idx = range(w * W, (w + 1) * W)
    if args.policy == "batch" or (args.policy == "cdaas" and state == "STANDARD" and not flag[w]):
        ev_action[list(idx)] = len(actions)
        actions.append((ts[idx[-1]], "batch", merkle(s.h[list(idx)]), 0, W, idx[0]))
        continue
    if args.policy == "cdaas" and state == "STANDARD":                 # retroactive flush
        for i in idx:
            ev_action[i] = len(actions); actions.append((ts[idx[-1]], "flush", s.h[i], 1, 1, i))
        state, cnt = "THREAT", 0
        continue
    for i in idx:                                                       # THREAT or per-event
        ev_action[i] = len(actions); actions.append((ts[i], "threat", s.h[i], 1, 1, i))
    if args.policy == "cdaas":
        cnt = 0 if flag[w] else cnt + 1
        if cnt >= args.R:
            state = "STANDARD"
A = pd.DataFrame(actions, columns=["t_data", "mode", "root", "mode_code", "count", "first_pos"])
A = A.sort_values("t_data", kind="stable").reset_index()
print(f"[{tag}] events={len(s):,} attack={int(s.is_anomaly.sum()):,} windows={n_w:,} "
      f"anchor tx planned={len(A):,} ({A['mode'].value_counts().to_dict()})")
dur = (A.t_data.iloc[-1] - A.t_data.iloc[0]) / args.speed
print(f"[{tag}] dataset span {(A.t_data.iloc[-1]-A.t_data.iloc[0])/3600:.2f} h -> replay ~{dur/60:.1f} min at {args.speed}x")

# ---------------- 2. chain setup: contract + sender accounts ----------------
w3 = w3_new(); assert w3.is_connected(), "no connection to Besu"
info = json.load(open("build/contract.json"))
C = w3.eth.contract(address=info["address"], abi=info["abi"])
owner = w3.eth.account.from_key(open(".key").read().strip())
chain_id, gp = w3.eth.chain_id, w3.eth.gas_price
# fresh sender accounts for every run: no stale nonces / pending tx from earlier runs
keys = [w3.eth.account.create().key.hex() for _ in range(args.senders)]
json.dump(keys, open(f"{OUT}/{tag}_{RUN_ID}_senders.json", "w"))
senders = [w3.eth.account.from_key(k) for k in keys]
on = w3.eth.get_transaction_count(owner.address, "pending")
hs = []
for i, a in enumerate(senders):
    tx = C.functions.setWriter(a.address, True).build_transaction(
        {"from": owner.address, "nonce": on + i, "gas": 100_000, "gasPrice": gp, "chainId": chain_id})
    hs.append(w3.eth.send_raw_transaction(owner.sign_transaction(tx).raw_transaction))
if gp > 0:                             # paid-gas network (not our Besu): fund the writers
    for i, a in enumerate(senders):
        tx = {"to": a.address, "value": 10**18, "gas": 21_000, "gasPrice": gp, "chainId": chain_id,
              "nonce": on + len(senders) + i}
        hs.append(w3.eth.send_raw_transaction(owner.sign_transaction(tx).raw_transaction))
for h in hs:
    w3.eth.wait_for_transaction_receipt(h, timeout=180)
assert all(C.functions.writers(a.address).call() for a in senders), "setWriter failed"
print(f"  {len(senders)} fresh writer accounts registered")
nonces = [0] * len(senders)
start_block = w3.eth.block_number

# ---------------- 3. block watcher ----------------
seen, blk_of, stop = {}, {}, threading.Event()


def watcher():
    ww, last = w3_new(), start_block
    while not stop.is_set():
        try:
            bn = ww.eth.block_number
            while last < bn:
                b = ww.eth.get_block(last + 1)   # may raise BlockNotFound -> retry later
                last += 1
                t = time.time()
                for th in b.transactions:
                    k = bytes(th)
                    seen[k] = t; blk_of[k] = (last, b.timestamp)
        except Exception as e:
            print("  watcher:", type(e).__name__, e)
        time.sleep(0.1)


threading.Thread(target=watcher, daemon=True).start()

# ---------------- 4. paced replay ----------------
fn = C.functions.anchor
MAX_PENDING = 64                       # per sender; Besu rejects nonces too far ahead (tx-pool-max-future-by-sender)
from collections import deque
inflight = [deque() for _ in senders]
tx_hash, t_send, t_target = [None] * len(A), np.zeros(len(A)), np.zeros(len(A))
sender_ix, retries, rebroadcasts, raw_of = np.zeros(len(A), int), 0, 0, {}


def rebroadcast(h):
    global rebroadcasts
    try:
        w3.eth.send_raw_transaction(raw_of[h])
    except Exception:
        pass
    rebroadcasts += 1


T0, t0d = time.time() + 1.0, A.t_data.iloc[0]
for j, r in enumerate(A.itertuples()):
    target = T0 + (r.t_data - t0d) / args.speed
    t_target[j] = target
    d = target - time.time()
    if d > 0: time.sleep(d)
    k = j % len(senders)
    q = inflight[k]
    t_bp = time.time()
    while True:                                           # back-pressure
        while q and q[0] in seen: q.popleft()
        if len(q) < MAX_PENDING: break
        if time.time() - t_bp > 20:                       # head tx stuck/dropped -> resend it
            rebroadcast(q[0]); t_bp = time.time()
        time.sleep(0.05)
    tx = fn(r.root, r.mode_code, r.count, int(r.first_pos)).build_transaction(
        {"from": senders[k].address, "nonce": nonces[k], "gas": 150_000, "gasPrice": gp,
         "chainId": chain_id})
    raw = senders[k].sign_transaction(tx).raw_transaction
    for attempt in range(120):
        try:
            t_send[j] = time.time()
            h = bytes(w3.eth.send_raw_transaction(raw)); break
        except Exception as e:
            if "already known" in str(e).lower():
                h = bytes(Web3.keccak(raw)); break
            last_err = e; retries += 1
            while q and q[0] in seen: q.popleft()
            if q: rebroadcast(q[0])                       # nonce gap: resend the oldest pending tx
            time.sleep(0.5)
    else:
        raise SystemExit(f"tx {j} could not be sent: {last_err}")
    tx_hash[j] = h; q.append(h); raw_of[h] = raw
    nonces[k] += 1; sender_ix[j] = k
    if j % 2000 == 0:
        print(f"  sent {j:,}/{len(A):,}  included so far {sum(1 for x in tx_hash[:j+1] if x in seen):,}  "
              f"behind schedule {time.time()-target:.1f}s  retries {retries}  rebroadcasts {rebroadcasts}")
print(f"[{tag}] all {len(A):,} tx sent in {(time.time()-T0)/60:.1f} min; waiting for inclusion ...")
t_wait = time.time()
while sum(1 for h in tx_hash if h in seen) < len(A) and time.time() - t_wait < 180:
    time.sleep(5)
    for qq in inflight:                                   # resend anything still missing
        while qq and qq[0] in seen: qq.popleft()
        for h in list(qq)[:64]: rebroadcast(h)
stop.set()

# ---------------- 5. receipts and metrics ----------------
def rcpt(h):
    for _ in range(5):
        try:
            return w3_new().eth.get_transaction_receipt(h)
        except Exception:
            time.sleep(1)
    return None


with ThreadPoolExecutor(8) as ex:
    R_ = list(ex.map(rcpt, tx_hash))
fallback = 0
for h, r in zip(tx_hash, R_):            # tx missed by the watcher: use block timestamp
    if h not in seen and r is not None:
        bts = w3.eth.get_block(r.blockNumber).timestamp
        seen[h], blk_of[h] = float(bts), (r.blockNumber, bts); fallback += 1
A["tx_hash"] = ["0x" + h.hex() for h in tx_hash]
A["sender"] = sender_ix
A["t_send"] = t_send
A["send_delay_s"] = t_send - t_target
A["t_seen"] = [seen.get(h, np.nan) for h in tx_hash]
A["block"] = [blk_of.get(h, (np.nan, np.nan))[0] for h in tx_hash]
A["gas_used"] = [r.gasUsed if r else np.nan for r in R_]
A["status"] = [r.status if r else np.nan for r in R_]
A["confirm_s"] = A.t_seen - A.t_send
A["root"] = ["0x" + bytes(x).hex() for x in A.root]
A.rename(columns={"index": "action_id"}).to_csv(f"{OUT}/{tag}_actions.csv", index=False)

E = pd.DataFrame({"run_id": RUN_ID, "pos": s.pos, "ts": s.ts, "is_anomaly": s.is_anomaly, "episode": s.episode,
                  "hash": ["0x" + h.hex() for h in s.h], "action_id": ev_action})
E["severity"], E["component"], E["source"] = s.severity, s.component, s.source
act = A.set_index("index")
E["mode"] = act.loc[E.action_id, "mode"].to_numpy()
E["wait_s"] = act.loc[E.action_id, "t_data"].to_numpy() - E.ts
E["confirm_s"] = act.loc[E.action_id, "confirm_s"].to_numpy()
E["vw_s"] = E.wait_s + E.confirm_s
E.to_csv(f"{OUT}/{tag}_events.csv", index=False)

a = E.is_anomaly == 1
ok = A.status == 1
summ = {"tag": tag, "run_id": RUN_ID, "fold": args.fold, "policy": args.policy, "c": args.c, "R": args.R,
        "speed": args.speed, "events": len(E), "attack_events": int(a.sum()),
        "tx": len(A), "tx_ok": int(ok.sum()), "tx_failed_or_missing": int((~ok).sum()),
        "gas_total": float(A.gas_used.sum()),
        "gas_by_mode": A.groupby("mode").gas_used.sum().to_dict(),
        "tx_by_mode": A["mode"].value_counts().to_dict(),
        "gas_per_tx_mean": float(A.gas_used.mean()),
        "confirm_s_mean": float(A.confirm_s.mean()), "confirm_s_median": float(A.confirm_s.median()),
        "confirm_s_p95": float(A.confirm_s.quantile(.95)), "confirm_s_max": float(A.confirm_s.max()),
        "attack_per_event_cov": float((E["mode"][a] != "batch").mean()),
        "attack_vw_mean": float(E.vw_s[a].mean()), "attack_vw_median": float(E.vw_s[a].median()),
        "attack_vw_p95": float(E.vw_s[a].quantile(.95)), "attack_vw_max": float(E.vw_s[a].max()),
        "attack_wait_mean": float(E.wait_s[a].mean()), "confirm_fallback_tx": fallback, "send_retries": retries, "rebroadcasts": rebroadcasts,
        "send_delay_s_mean": float(A.send_delay_s.mean()), "send_delay_s_p95": float(A.send_delay_s.quantile(.95)),
        "blocks": int(A.block.max() - A.block.min() + 1) if A.block.notna().any() else 0}
json.dump(summ, open(f"{OUT}/{tag}_summary.json", "w"), indent=2, default=float)
print(json.dumps(summ, indent=2, default=float))
