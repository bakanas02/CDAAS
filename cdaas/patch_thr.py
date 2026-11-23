p = "train_oracle.py"; s = open(p).read()
rep = [
 ('P, W, SEED = "data/processed", 10, 42',
  'P, W, SEED = "data/processed", 10, 42\nFPR_BUDGET = 0.05   # CDAAS operating point: max recall with FPR <= 5 % on VAL'),
 ('thr_B = float(t[np.nanargmax(f1[:-1])])\nprint(f"threshold A (contamination=0.16): {thr_A:.4f} | threshold B (VAL max-F1): {thr_B:.4f}")',
  'thr_C = float(t[np.nanargmax(f1[:-1])])                          # max-F1 on VAL (reported only)\n'
  'thr_B = float(np.quantile(va.score[va.y == 0], 1 - FPR_BUDGET))  # recall-oriented, used by CDAAS\n'
  'print(f"thresholds: A contamination=0.16 -> {thr_A:.4f} | B VAL FPR<={FPR_BUDGET} -> {thr_B:.4f} | C VAL max-F1 -> {thr_C:.4f}")'),
 ('resB, predB = evaluate(te, thr_B, "B: VAL-tuned threshold")',
  'resB, predB = evaluate(te, thr_B, f"B: VAL FPR<={FPR_BUDGET} (CDAAS operating point)")\nresC, _ = evaluate(te, thr_C, "C: VAL max-F1")'),
 ('"A_contamination_0.16": resA, "B_val_tuned": resB}',
  '"A_contamination_0.16": resA, "B_val_fpr_budget": resB, "C_val_max_f1": resC, "fpr_budget": FPR_BUDGET}'),
 ('f"VAL-tuned threshold\\nTPR', 'f"operating point (VAL FPR ≤ 5%)\\nTPR'),
]
for a, b in rep:
    assert a in s, a[:50]
    s = s.replace(a, b)
open(p, "w").write(s)
print("train_oracle.py patched")
