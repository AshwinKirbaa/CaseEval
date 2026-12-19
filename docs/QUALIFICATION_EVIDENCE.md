# Qualification evidence

Per-domain verdict counts extracted from the actual source-oracle comparison records. The external development and new held-out fixtures are archived outside the published product; the parcel fixture and regression tests are included.

| Partition | Domain | Oracle PASS | Evidence blocked | Other REVIEW | False PASS |
|---|---|---:|---:|---:|---:|
| Development | energy | 7 | 1 | 0 | 0 |
| Development | library | 7 | 1 | 0 | 0 |
| Development | manufacturing | 7 | 1 | 0 | 0 |
| Previous held-out | agriculture | 7 | 1 | 0 | 0 |
| Previous held-out | clinic appointments | 7 | 1 | 0 | 0 |
| Previous held-out | financial reconciliation | 7 | 1 | 0 | 0 |
| Previous held-out | incident response | 7 | 1 | 0 | 0 |
| New held-out, first run | education assessment | 7 | 2 | 1 | 0 |
| New held-out, first run | research facility | 7 | 2 | 1 | 0 |
| New held-out, first run | telecom support | 7 | 2 | 1 | 0 |
| New held-out, post-repair | education assessment | 8 | 2 | 0 | 0 |
| New held-out, post-repair | research facility | 8 | 2 | 0 | 0 |
| New held-out, post-repair | telecom support | 8 | 2 | 0 | 0 |
| Parcel regression | parcel logistics | 9 | 1 | 0 | 0 |

The first run of the new held-out partition and its post-repair rerun overlap. Count only the final partition when computing the combined 82/82 evidence-supported matches.

The supplied external oracles independently computed results from source records. Comparison normalized exact rational numeric values and output shape. The frozen first-run source-only output was generated before running the evaluator. See the [qualification report](../DSIA_4.2.1_QUALIFICATION_REPORT.md) for the complete scope and experimental limitations.
