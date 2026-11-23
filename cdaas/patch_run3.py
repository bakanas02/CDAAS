p = "cdaas_run.py"; s = open(p).read()
OLD_SETUP = s[s.index('if os.path.exists("senders.json"):'):s.index('start_block = w3.eth.block_number')]
NEW_SETUP = '''# fresh sender accounts for every run: no stale nonces / pending tx from earlier runs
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
'''
OLD_LOOP = s[s.index('fn = C.functions.anchor'):s.index('print(f"[{tag}] all {len(A):,} tx sent')]
NEW_LOOP = '''fn = C.functions.anchor
MAX_PENDING = 64                       # per sender; Besu rejects nonces too far ahead (tx-pool-max-future-by-sender)
from collections import deque
inflight = [deque() for _ in senders]
tx_hash, t_send, t_target = [None] * len(A), np.zeros(len(A)), np.zeros(len(A))
sender_ix, retries = np.zeros(len(A), int), 0
T0, t0d = time.time() + 1.0, A.t_data.iloc[0]
for j, r in enumerate(A.itertuples()):
    target = T0 + (r.t_data - t0d) / args.speed
    t_target[j] = target
    d = target - time.time()
    if d > 0: time.sleep(d)
    k = j % len(senders)
    q = inflight[k]
    while True:                                           # back-pressure
        while q and q[0] in seen: q.popleft()
        if len(q) < MAX_PENDING: break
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
            last_err = e; retries += 1; time.sleep(0.5)
    else:
        raise SystemExit(f"tx {j} could not be sent: {last_err}")
    tx_hash[j] = h; q.append(h)
    nonces[k] += 1; sender_ix[j] = k
    if j % 2000 == 0:
        print(f"  sent {j:,}/{len(A):,}  included so far {sum(1 for x in tx_hash[:j+1] if x in seen):,}  "
              f"behind schedule {time.time()-target:.1f}s  retries {retries}")
'''
assert "fresh writer" not in s, "already patched"
s = s.replace(OLD_SETUP, NEW_SETUP).replace(OLD_LOOP, NEW_LOOP)
s = s.replace('ap.add_argument("--senders", type=int, default=4)', 'ap.add_argument("--senders", type=int, default=16)')
s = s.replace('A["t_send"] = t_send\n', 'A["t_send"] = t_send\nA["send_delay_s"] = t_send - t_target\n')
s = s.replace('"confirm_fallback_tx": fallback,',
              '"confirm_fallback_tx": fallback, "send_retries": retries,\n'
              '        "send_delay_s_mean": float(A.send_delay_s.mean()), "send_delay_s_p95": float(A.send_delay_s.quantile(.95)),')
open(p, "w").write(s)
print("cdaas_run.py patched (fresh senders, back-pressure, retries)")
