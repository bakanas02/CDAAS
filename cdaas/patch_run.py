p = "cdaas_run.py"; s = open(p).read()
rep = [
 ("            while last < bn:\n                last += 1\n                b = ww.eth.get_block(last)\n",
  "            while last < bn:\n                b = ww.eth.get_block(last + 1)   # may raise BlockNotFound -> retry later\n                last += 1\n"),
 ("time.time() - t_wait < 600:", "time.time() - t_wait < 120:"),
 ("A[\"tx_hash\"] = [\"0x\" + h.hex() for h in tx_hash]\n",
  "fallback = 0\n"
  "for h, r in zip(tx_hash, R_):            # tx missed by the watcher: use block timestamp\n"
  "    if h not in seen and r is not None:\n"
  "        bts = w3.eth.get_block(r.blockNumber).timestamp\n"
  "        seen[h], blk_of[h] = float(bts), (r.blockNumber, bts); fallback += 1\n"
  "A[\"tx_hash\"] = [\"0x\" + h.hex() for h in tx_hash]\n"),
 ('"attack_wait_mean": float(E.wait_s[a].mean()),',
  '"attack_wait_mean": float(E.wait_s[a].mean()), "confirm_fallback_tx": fallback,'),
]
for a, b in rep:
    assert a in s, "NOT FOUND: " + a[:60]
    s = s.replace(a, b)
open(p, "w").write(s)
print("cdaas_run.py patched")
