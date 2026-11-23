# Data

Raw data is not stored in this repository (about 4 GB).

| Dataset | Use | Source |
|---|---|---|
| HDFS v1 | Normal background traffic (first 2,000,000 lines; anomalous blocks removed) | Loghub, https://github.com/logpai/loghub — Xu et al., SOSP 2009 |
| Microsoft GUIDE (train) | Whole true-positive attack incidents (10–500 events) injected into the stream | https://www.kaggle.com/datasets/Microsoft/microsoft-security-incident-prediction — Freitas et al., 2024 |

Expected layout:
    data/hdfs/HDFS.log
    data/hdfs/preprocessed/...
    data/guide/GUIDE_Train.csv
