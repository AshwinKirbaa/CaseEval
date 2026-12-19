# DSIA 4.2.1 Qualification Report

## Observed results

| Dataset partition | Requirements | Evidence-supported | Oracle matches | REVIEW | False PASS |
|---|---:|---:|---:|---:|---:|
| Three development domains | 24 | 21 | 21 | 3 | 0 |
| Four previously held-out domains | 32 | 28 | 28 | 4 | 0 |
| Three new domains, frozen first run | 30 | 24 | 21 | 9 | 0 |
| Three new domains, after temporal repair | 30 | 24 | 24 | 6 | 0 |
| Parcel regression | 10 | 9 | 9 | 1 | 0 |
| Final combined, excluding duplicate first run | 96 | 82 | 82 | 14 | 0 |

The prior seven-domain scored baseline was 33/49 evidence-supported matches. The final run reaches 49/49 on the same domains. Oracle comparisons normalize exact numeric representations and map output schema explicitly; they compare generated results to separately executed supplied source oracles. Three new-domain temporal obligations initially remained REVIEW. Their shared wording uses "latest timestamp per entity", now supported by the compiler and semantic checker. The final new-domain score is a post-exposure repair result, not a fresh independent held-out estimate. The initial freeze is the generalization measurement. The supplied new source and oracle were excluded from the generation process; the prior conversation included fixture design context.

## Changes

- Schema-bound source selection, explicit equality predicates, grouping and measure selection.
- Reusable ratio-of-sums, roster capacity, ranking, anti-join and latest cutoff selection.
- Independent semantic checks for requested operations, explicit predicates, source files, grouping, ratio operands, cutoff, and join relationships.
- Exact ratio SQL reference and safer provenance line indexing.
- Cache fingerprints include compiler, schema profiler and semantic verifier versions.
- Handoff includes discovered executable rules.
- Missing contractual requirements and ambiguous objectives remain REVIEW.
- Automated regression suite 10/10, including negative semantic-plan controls.

The product made zero solver/provider API calls across qualification runs. No provider-reported tokens were consumed. Development assistant usage and cost were not instrumented. These tests use bounded structured CSV requirements, and do not establish unrestricted semantic understanding, arbitrary-domain correctness, multimodal discovery, or an absence of false positives outside the evaluated fixtures. The deterministic compiler has limited language and operation coverage. Temporal handling assumes sortable ISO timestamps, and capacity arithmetic is currently integer-based. A new oracle-hidden dataset is needed for another independent generalization estimate.

Detailed generated records and oracle comparisons are in the adjacent dsia-43-work directory. The release distribution contains runtime code, test fixtures, and this report; external benchmark oracles and generated answers are excluded.

## Release validation

- Next.js production build completed successfully, including TypeScript checking and static page generation.
- ZIP integrity check passed and 190 entries were extracted.
- The extracted product passed the full 10-test backend suite using the existing installed Python environment (21.175 seconds). A fresh dependency installation and browser walkthrough were not repeated.
- The original DSIA baseline archives were retained.
