p = "cdaas_run.py"; s = open(p).read()
rep = [
 ('OUT = "results/onchain"; os.makedirs(OUT, exist_ok=True)\n',
  'OUT = "results/onchain"; os.makedirs(OUT, exist_ok=True)\n'
  'RUN_ID = int(time.time())          # salt: makes every run\'s hashes unique (contract is write-once)\n'),
 ('s["h"] = [sha(f"{args.fold}|{r.pos}|',
  's["h"] = [sha(f"{RUN_ID}|{args.fold}|{r.pos}|'),
 ('E = pd.DataFrame({"pos": s.pos,', 'E = pd.DataFrame({"run_id": RUN_ID, "pos": s.pos,'),
 ('summ = {"tag": tag, "fold": args.fold,', 'summ = {"tag": tag, "run_id": RUN_ID, "fold": args.fold,'),
]
for a, b in rep:
    assert a in s, "NOT FOUND: " + a[:60]
    s = s.replace(a, b)
open(p, "w").write(s)
print("cdaas_run.py patched (run salt)")
