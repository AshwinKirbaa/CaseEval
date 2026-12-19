# DSIA 3.1 final experimental evaluation

| Metric | DSIA 3.0 | DSIA 3.1 |
|---|---:|---:|
| Dataset cases | 500 | 500 |
| Independently generated rows from source | 49 investigated incrementally | 500 |
| Local PASS | 499 | 490 |
| REVIEW | 1 | 10 |
| FAIL | 0 | 0 |
| Verification coverage | 99.8% | 98.0% |
| Independent reference checks across generated cases | scoped incremental | 498/500 |
| Worked allocations | 37/37 | 37/37 |
| Structural failures | 0 | 0 |

The new engine generates every row from source. There are 37 exercised strategy families, all 500 cases have evidence references, 428 changed rows were requalified and 62 independently reproduced equivalent previously verified rows. Nine previous PASS verdicts have unresolved verification under the standalone evaluation. No missing explicit obligation was classified as a genuine regression. Two allocation rows changed because QR audit population membership was not substantiated; the engine conservatively holds the budget in both. The 490 PASS verdicts are scoped local qualifications. The 499 target was not reached.

Original metric checks passed 488/500. Twelve cases have independently checked alternate metric attribution or calculations; the exact original metric exceptions are included. Every one of 996 budget and primary-metric negative controls was rejected. All 15 anti-hardcoding and counterfactual tests passed, including source record ID relinking, ordering, budget, outcome, cutoff, guardrail, altered asset and indivisible inventory changes. These tests establish sampled generalization, not universal absence of overfitting. Replaying the generation-only ZIP reproduced output.csv and STRATEGY_EXECUTION.jsonl byte-for-byte.

The generation-only archive contains 246 files and excludes historical scored outputs, sample answers, prior verdicts, final-answer caches and the verification suite. Fixtures and the independent verifier were introduced after generation. Source-derived visual inspection receipts include previously observed assets, and are bound to current source fingerprints and delivered windows. New solver API consumption was zero. The final generation took 44.29 seconds and verification took 37.77 seconds on this machine.

## Remaining blockers

Case 76 and case 380 require the audited QR session population to include sessions that did not submit claims. The dataset reports aggregate numerator and denominator only, with no linked session membership or independent population definition. Case 76 remains REVIEW. The earlier case 380 PASS is now unconfirmed.

Cases 189, 209, 349, 358, 382, 389, 429 and 431 require a precise audit denominator definition. The available secondary report schema contains report ID, delivery ID, metric, numerator, denominator, window, publication and settlement dates. No subject-level audit membership or independent denominator-method metadata is supplied. Exact ratio arithmetic was verified, but the stronger whole-request semantic obligation remains unresolved. The audit-based allocations are conditional on the report cohort definition. No additional evidence has been fabricated.

The original DSIA 3.0 ZIP was preserved with SHA-256 8FA1603BAC2725109CC289F1F5B5711482EE229C07A88D8BC56979388BA18AA6. The complete 500-row differential and provenance are in the run folder. This is a domain-adapted framework; cross-domain holdout validation, automatic unseen media interpretation, and official hidden-grader validation remain unperformed.
