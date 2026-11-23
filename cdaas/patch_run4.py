p = "cdaas_run.py"; s = open(p).read()
assert "fresh writer" in s, "apply patch_run3.py first"
assert "rebroadcast" not in s, "already patched"
rep = [
 ("sender_ix, retries = np.zeros(len(A), int), 0\n",
  "sender_ix, retries, rebroadcasts, raw_of = np.zeros(len(A), int), 0, 0, {}\n\n\n"
  "def rebroadcast(h):\n"
  "    global rebroadcasts\n"
  "    try:\n"
  "        w3.eth.send_raw_transaction(raw_of[h])\n"
  "    except Exception:\n"
  "        pass\n"
  "    rebroadcasts += 1\n\n\n"),
 ("    while True:                                           # back-pressure\n"
  "        while q and q[0] in seen: q.popleft()\n"
  "        if len(q) < MAX_PENDING: break\n"
  "        time.sleep(0.05)\n",
  "    t_bp = time.time()\n"
  "    while True:                                           # back-pressure\n"
  "        while q and q[0] in seen: q.popleft()\n"
  "        if len(q) < MAX_PENDING: break\n"
  "        if time.time() - t_bp > 20:                       # head tx stuck/dropped -> resend it\n"
  "            rebroadcast(q[0]); t_bp = time.time()\n"
  "        time.sleep(0.05)\n"),
 ("            last_err = e; retries += 1; time.sleep(0.5)\n",
  "            last_err = e; retries += 1\n"
  "            while q and q[0] in seen: q.popleft()\n"
  "            if q: rebroadcast(q[0])                       # nonce gap: resend the oldest pending tx\n"
  "            time.sleep(0.5)\n"),
 ("    tx_hash[j] = h; q.append(h)\n", "    tx_hash[j] = h; q.append(h); raw_of[h] = raw\n"),
 ("while sum(1 for h in tx_hash if h in seen) < len(A) and time.time() - t_wait < 120:\n    time.sleep(1)\n",
  "while sum(1 for h in tx_hash if h in seen) < len(A) and time.time() - t_wait < 180:\n"
  "    time.sleep(5)\n"
  "    for qq in inflight:                                   # resend anything still missing\n"
  "        while qq and qq[0] in seen: qq.popleft()\n"
  "        for h in list(qq)[:64]: rebroadcast(h)\n"),
 ('"send_retries": retries,', '"send_retries": retries, "rebroadcasts": rebroadcasts,'),
 ('f"behind schedule {time.time()-target:.1f}s  retries {retries}")',
  'f"behind schedule {time.time()-target:.1f}s  retries {retries}  rebroadcasts {rebroadcasts}")'),
]
for a, b in rep:
    assert a in s, "NOT FOUND: " + a[:70]
    s = s.replace(a, b)
open(p, "w").write(s)
print("cdaas_run.py patched (rebroadcast of stuck/dropped tx)")
