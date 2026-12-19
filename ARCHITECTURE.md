# DSIA 4.0 architecture

## Runtime

The Next.js app uses a same-origin /api rewrite to the local FastAPI server. The backend exposes project management, dataset inspection, requirements, strategies, evidence, execution, verification, cancellation, usage and handoff endpoints. SQLite with WAL stores project records, run progress, individual outcomes, source-keyed verification cache, provider usage and discovery cache. No external database is required. The CLI uses the same service and storage.

## Intelligence

The service prepares requirements and dispatches through one of two adapters. Generic CSV rule execution has a separate reference path using SQLite filtering/grouping and rational-number aggregates, with source hashes and example line references. Generic verification covers user-assigned executable requirements; it does not establish arbitrary natural-language correctness. Missing rules remain REVIEW.

The vendor/dsia31 folder is a copied domain-specific executable foundation. Source retrieval and output generation use the existing Engine, including campaign allocation, cohort, creative and audit strategies. The independent Checker is invoked after generation. Prior checkpoint-dependent semantic qualification is unavailable to this product, so whole-request verification does not inherit old PASS outcomes. The vendor copy changes the checker constructor to close its source database connection; a source-only peer observation input with a null previous hypothesis permits its existing fresh semantic comparison. This avoids including prior proposed answers.

## State and execution

Runs are background threads in one backend process. Each case is persisted individually with progress. Cancellation is checked between cases. The run computes a source fingerprint before execution and rechecks after completion; only a stable source promotes pending cache entries. A restart marks unfinished jobs interrupted and a new run can reuse previously committed cache results. Concurrent same-project job submission is blocked within the service. Use a single local backend process and avoid modifying a project's source during execution. Large inspection and hashing are synchronous and can take time.

The generic cache fingerprint binds the individual requirement, rule, dependent file bytes, implementation, verification scope and imported candidate. The marketing cache uses the full archive fingerprint because per-case cross-table dependencies are not yet fully tracked. Discovery uses a separate prompt/schema/model fingerprint and usage ledger. The provider abstraction is opt-in, budget checked and has a bounded response cap; no provider calls are made automatically during analysis or execution.

Handoff archives contain instructions, schema, executable strategies, independent verification code, source evidence references, intermediate results and blocker records. The dataset remains local. Source repository metadata is indexed without execution. Imported CSV outputs are checked; importing and running arbitrary code is not supported. No arbitrary code from provider suggestions is executed.

## Limitations

The first product release supports deterministic generic CSV aggregation and the existing marketing domain adapter. It does not autonomously synthesize arbitrary algorithms, verify unrestricted natural-language answers, run unknown solution repositories, resolve unseen media semantically, or infer confirmed foreign keys from matching column names alone. Generic SQLite and JSON structures can be explored but do not yet have executable generic rule adapters. Verification cache dependencies are conservative in the marketing adapter. Long provider requests cannot be cancelled mid-call. Server-side local paths require a trusted local user, and the app intentionally binds to loopback without multiuser authentication. Source-linked projects need access to their original dataset paths. The historical DSIA 3.1 evaluation is preserved separately and is not a live product metric.
