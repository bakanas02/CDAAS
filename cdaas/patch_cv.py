p = "cv_oracle.py"; s = open(p).read()
a = '    te["score"] = -m.score_samples(sc.transform(te[FEATS]))\n'
b = a + ('    thr_by_c = {c: float(np.quantile(tr.score, 1 - c)) for c in (0.01, 0.02, 0.05, 0.08, 0.10, 0.12, 0.16, 0.20)}\n'
         '    joblib.dump({"scaler": sc, "model": m, "thresholds": thr_by_c, "features": FEATS, "window": W,\n'
         '                 "fold": k}, f"models/oracle_fold{k}.joblib")\n'
         '    test.to_csv(f"{P}/test_fold{k}.csv.gz", index=False, compression="gzip")\n'
         '    te.to_csv(f"results/windows_fold{k}.csv", index=False)\n')
assert a in s and "oracle_fold" not in s, "already patched or line not found"
s = s.replace(a, b)
open(p, "w").write(s)
print("cv_oracle.py patched: every fold is saved")
