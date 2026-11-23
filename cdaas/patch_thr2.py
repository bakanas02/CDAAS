p = "train_oracle.py"; s = open(p).read()
rep = [
 ('# recall-oriented, used by CDAAS', '# VAL-calibrated (reported only)'),
 ('resB, predB = evaluate(te, thr_B, f"B: VAL FPR<={FPR_BUDGET} (CDAAS operating point)")',
  'resB, predB_val = evaluate(te, thr_B, f"B: VAL FPR<={FPR_BUDGET}")'),
 ('resA, _ = evaluate(te, thr_A, "A: contamination=0.16")',
  'resA, predB = evaluate(te, thr_A, "A: contamination=0.16 (CDAAS operating point)")'),
 ('print("recall by category (B):", {k: float(v["recall"]) for k, v in resB["recall_by_category"].items()})',
  'print("recall by category (A):", {k: float(v["recall"]) for k, v in resA["recall_by_category"].items()})\n'
  'rows = []\n'
  'for c in (0.01, 0.02, 0.05, 0.08, 0.10, 0.12, 0.16, 0.20, 0.25):\n'
  '    th = float(np.quantile(tr.score, 1 - c))\n'
  '    row = {"contamination": c, "threshold": round(th, 4)}\n'
  '    for nm, d in (("VAL", va), ("TEST", te)):\n'
  '        pr = d.score >= th\n'
  '        tp = int((pr & (d.y == 1)).sum()); fp = int((pr & (d.y == 0)).sum())\n'
  '        row[f"{nm}_recall"] = round(tp / max((d.y == 1).sum(), 1), 3)\n'
  '        row[f"{nm}_FPR"] = round(fp / max((d.y == 0).sum(), 1), 3)\n'
  '        row[f"{nm}_F1"] = round(f1_score(d.y, pr), 3)\n'
  '    rows.append(row)\n'
  'sweep = pd.DataFrame(rows); sweep.to_csv("results/threshold_sweep.csv", index=False)\n'
  'print("\\nThreshold sensitivity (threshold = TRAIN score quantile, no attack labels used):")\n'
  'print(sweep.to_string(index=False))\n'
  'print("VAL normal-score quantiles 50/90/95/99:", np.quantile(va.score[va.y == 0], [.5, .9, .95, .99]).round(3),\n'
  '      "| TEST normal:", np.quantile(te.score[te.y == 0], [.5, .9, .95, .99]).round(3))'),
 ('joblib.dump({"scaler": sc, "model": m, "threshold": thr_B,',
  'joblib.dump({"scaler": sc, "model": m, "threshold": thr_A, "contamination": 0.16,'),
 ('cm = np.array([[resB["TN"], resB["FP"]], [resB["FN"], resB["TP"]]])',
  'cm = np.array([[resA["TN"], resA["FP"]], [resA["FN"], resA["TP"]]])'),
 ('ax.scatter([resB["FPR"]], [resB["recall_attack"]]', 'ax.scatter([resA["FPR"]], [resA["recall_attack"]]'),
 ('f"operating point (VAL FPR ≤ 5%)\\nTPR {resB[\'recall_attack\']:.2f}, FPR {resB[\'FPR\']:.3f}",\n            (resB["FPR"], resB["recall_attack"]),',
  'f"operating point (contamination 0.16)\\nTPR {resA[\'recall_attack\']:.3f}, FPR {resA[\'FPR\']:.3f}",\n            (resA["FPR"], resA["recall_attack"]),'),
 ('xytext=(min(resB["FPR"] + 0.12, 0.6), max(resB["recall_attack"] - 0.2, 0.1))',
  'xytext=(min(resA["FPR"] + 0.12, 0.6), max(resA["recall_attack"] - 0.2, 0.1))'),
 ('ax.axvline(thr_B, color=INK', 'ax.axvline(thr_A, color=INK'),
 ('ax.text(thr_B, ax.get_ylim()', 'ax.text(thr_A, ax.get_ylim()'),
]
for a, b in rep:
    assert a in s, "NOT FOUND: " + a[:60]
    s = s.replace(a, b)
open(p, "w").write(s)
print("train_oracle.py patched (v3)")
