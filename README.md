# CDAAS — Cross-Domain Adaptive Anchoring System

Code and results for the article:

> Baltagazin Ye.N. *Adaptive Blockchain Anchoring of Security Logs Guided by an Unsupervised Anomaly Oracle.* Narxoz University, 2026 (submitted).

CDAAS anchors security-log commitments on a Hyperledger Besu QBFT network.
An Isolation Forest oracle, trained on normal telemetry only, scores every window of 10 events
and switches the anchoring policy between one Merkle root per window (Standard Mode)
and per-event commitments (Global Threat Mode).

**Archive note:** this repository was created on 2026-11-24 as an archive of the code
used for the article experiments; the experiments themselves were run earlier.

## Repository layout

| Path | Content |
|---|---|
| `cdaas/contracts/Anchor.sol` | Anchor smart contract (`anchor`, `verify`) |
| `cdaas/build/` | Compiled contract (ABI, bytecode) |
| `cdaas/*.py` | Data preparation, oracle cross-validation, deployment, on-chain replay, figures |
| `cdaas/models/` | Trained Isolation Forest models (per fold) |
| `cdaas/results/` | Cross-validation results and on-chain run logs (transaction hashes, roots, timings) |
| `cdaas/data/README.md` | Datasets and where to obtain them |
| `besu-test-network/` | Besu network (4 QBFT validators + RPC node), based on Besu Dev Quickstart |

## Testbed

Hyperledger Besu 26.2.0, QBFT, 4 validators + 1 RPC node, chain id 1337, ~5 s block period, zero gas price.
Kali Linux VM (VirtualBox), Docker; Python 3.14, web3.py 8.0.0, scikit-learn 1.9.1.

## Security note

Private keys (node keys, account keys, writer keys, Paladin keys) were removed before publishing.
To run the network again, regenerate keys with Besu Dev Quickstart and create new writer accounts.
