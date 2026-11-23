"""Step 7: normalise HDFS v1 and Microsoft GUIDE into one event schema."""
import csv, gzip, json, os, re, sys, time
from collections import Counter
from datetime import datetime, timezone
import pandas as pd

HDFS_LOG    = "data/hdfs/HDFS.log"
HDFS_LABELS = "data/hdfs/preprocessed/anomaly_label.csv"
GUIDE_CSV   = "data/guide/GUIDE_Train.csv"
OUT         = "data/processed"
HDFS_MAX_LINES = int(sys.argv[1]) if len(sys.argv) > 1 else 2_000_000

HDFS_SEV = {"INFO": 0, "WARN": 1, "WARNING": 1, "ERROR": 2, "FATAL": 3}
# IncidentGrade is the ground-truth label -> must NOT be a feature. Severity from MITRE tactic.
GUIDE_SEV = {
    "Discovery": 1, "SuspiciousActivity": 1, "UnwantedSoftware": 1,
    "InitialAccess": 2, "Execution": 2, "Persistence": 2, "DefenseEvasion": 2,
    "Collection": 2, "Malware": 2, "Exploit": 2, "WebExploit": 2,
    "PrivilegeEscalation": 3, "CredentialAccess": 3, "CredentialStealing": 3,
    "LateralMovement": 3, "CommandAndControl": 3, "Exfiltration": 3,
    "Impact": 3, "Ransomware": 3,
}
GUIDE_SEV_DEFAULT = 2
BLK = re.compile(r"blk_-?\d+")

os.makedirs(OUT, exist_ok=True)
stats = []
def log(s=""):
    print(s); stats.append(s)

# ---------------- HDFS ----------------
t0 = time.time()
labels = pd.read_csv(HDFS_LABELS)
anom_blocks = set(labels.loc[labels.Label == "Anomaly", "BlockId"])
log(f"HDFS labels: {len(labels):,} blocks, {len(anom_blocks):,} anomalous "
    f"({100*len(anom_blocks)/len(labels):.2f}%)")

lv, n, n_anom, n_bad = Counter(), 0, 0, 0
with open(HDFS_LOG, errors="replace") as f, gzip.open(f"{OUT}/hdfs_events.csv.gz", "wt", newline="") as g:
    w = csv.writer(g)
    w.writerow(["seq", "ts", "severity", "component", "is_anomaly", "source"])
    for line in f:
        if n >= HDFS_MAX_LINES:
            break
        p = line.split(None, 4)
        if len(p) < 5:
            n_bad += 1; continue
        d, t, _pid, level, rest = p
        try:
            ts = datetime.strptime("20" + d + t, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            n_bad += 1; continue
        comp = rest.split(":", 1)[0].strip()
        is_anom = int(any(b in anom_blocks for b in BLK.findall(rest)))
        w.writerow([n, int(ts), HDFS_SEV.get(level, 0), comp, is_anom, "HDFS"])
        lv[level] += 1; n_anom += is_anom; n += 1
log(f"HDFS parsed: {n:,} lines (limit {HDFS_MAX_LINES:,}), skipped {n_bad}, {time.time()-t0:.0f}s")
log(f"HDFS levels: {dict(lv)}")
log(f"HDFS lines touching anomalous blocks: {n_anom:,} ({100*n_anom/max(n,1):.2f}%)")

# ---------------- GUIDE (memory-lean) ----------------
t0 = time.time()
cols = ["OrgId", "IncidentId", "AlertId", "Timestamp", "DetectorId", "Category", "IncidentGrade"]
EPOCH = pd.Timestamp("1970-01-01", tz="UTC")
grades, cats, parts = Counter(), Counter(), []
for ch in pd.read_csv(GUIDE_CSV, usecols=cols, chunksize=500_000):
    grades.update(ch.IncidentGrade.fillna("NA"))
    cats.update(ch.Category.fillna("NA"))
    tp = ch[ch.IncidentGrade == "TruePositive"]
    parts.append(pd.DataFrame({
        "org": tp.OrgId.astype("int32"), "inc": tp.IncidentId.astype("int64"),
        "alert": tp.AlertId.astype("int64"), "det": tp.DetectorId.astype("int32"),
        "ts": ((pd.to_datetime(tp.Timestamp, utc=True) - EPOCH) // pd.Timedelta(seconds=1)).astype("int64"),
        "category": tp.Category.astype("category"),
        "severity": tp.Category.map(GUIDE_SEV).fillna(GUIDE_SEV_DEFAULT).astype("int8"),
    }))
    del ch, tp
gd = pd.concat(parts, ignore_index=True); del parts
gd["category"] = gd.category.astype("category")
gd = gd.sort_values(["org", "inc", "ts", "alert"]).reset_index(drop=True)
gz = gzip.open(f"{OUT}/guide_events.csv.gz", "wt", newline="")
gz.write("seq,ts,severity,component,is_anomaly,source,incident,category\n")
STEP = 200_000
for i in range(0, len(gd), STEP):
    b = gd.iloc[i:i + STEP]
    pd.DataFrame({"seq": range(i, i + len(b)), "ts": b.ts.values, "severity": b.severity.values,
                  "component": "det_" + b.det.astype(str).values, "is_anomaly": 1, "source": "GUIDE",
                  "incident": b.org.astype(str).values + "_" + b.inc.astype(str).values,
                  "category": b.category.astype(str).values}).to_csv(gz, index=False, header=False)
gz.close()
gd["incident"] = gd.org.astype("int64") * 10**9 + gd.inc

log(f"\nGUIDE rows total: {sum(grades.values()):,}  ({time.time()-t0:.0f}s)")
log(f"GUIDE IncidentGrade: {dict(grades)}")
log(f"GUIDE TruePositive rows kept: {len(gd):,}")
log(f"GUIDE categories (all rows, top 20): {dict(cats.most_common(20))}")
sizes = gd.groupby("incident").size()
log(f"GUIDE TP incidents: {len(sizes):,}; events per incident: "
    f"median={sizes.median():.0f}, mean={sizes.mean():.1f}, max={sizes.max()}; "
    f">=10 events: {(sizes >= 10).sum():,}; >=50 events: {(sizes >= 50).sum():,}")
log(f"GUIDE TP severity distribution: {gd.severity.value_counts().sort_index().to_dict()}")
unk = sorted(set(gd.category.dropna().astype(str)) - set(GUIDE_SEV))
log(f"GUIDE categories mapped to default severity {GUIDE_SEV_DEFAULT}: {unk}")

json.dump({"HDFS": HDFS_SEV, "GUIDE_by_category": GUIDE_SEV, "GUIDE_default": GUIDE_SEV_DEFAULT},
          open(f"{OUT}/severity_map.json", "w"), indent=2)
open(f"{OUT}/stats.txt", "w").write("\n".join(stats) + "\n")
print(f"\n[+] saved to {OUT}/: hdfs_events.csv.gz, guide_events.csv.gz, severity_map.json, stats.txt")
