# CaseEval architecture

CaseEval is the product shell around DSIA, a deterministic-first solution intelligence framework. It runs locally with a Next.js dashboard, Python FastAPI backend and SQLite persistence.

## Component boundaries

```mermaid
flowchart TB
  subgraph Interface
    UI[Next.js and TypeScript dashboard]
    CLI[CLI]
  end
  subgraph Core
    API[FastAPI transport]
    S[Project/run orchestration]
    I[Dataset inventory and schema profiling]
    C[Strategy discovery and compilation]
    M[Semantic validation]
    X[Production rule executor]
    R[Independent SQLite reference]
    V[Verification and verdict]
    H[Handoff export]
  end
  D[(Linked source dataset)]
  DB[(Local SQLite)]
  UI --> API --> S
  CLI --> S
  S --> I --> C --> M --> X
  D --> I
  D --> X
  D --> R
  X --> V
  R --> V
  V --> DB
  S <--> DB
  V --> H
```

| Module | Responsibility |
|---|---|
| backend/dsia_product/api.py | Local HTTP endpoints and validation |
| service.py | Project lifecycle, orchestration, progress, cache and exports |
| datasets.py | Source inventory, hashing and evidence retrieval |
| schema_intel.py | CSV column profiles and relationship candidates |
| discovery.py | Compilation of supported natural-language requirements |
| semantic.py | Checks explicit requirement obligations against compiled plans |
| rules.py | Legacy deterministic execution and reference dispatcher |
| tabular.py | Compositional CSV/JSON/SQLite strategies and independent SQL reference |
| media.py | PNG/WAV measurements with independent container validation |
| store.py | SQLite project, result, cache and usage persistence |
| providers.py | Optional provider suggestions and budget accounting |
| marketing.py | Adapter to preserved domain-specific executable strategies |
| frontend/app/page.tsx | Project and workflow dashboard |

## Execution lifecycle

```mermaid
sequenceDiagram
    participant D as Developer
    participant S as Service
    participant C as Compiler
    participant E as Executor
    participant R as Reference
    participant DB as SQLite
    D->>S: Run intelligence
    S->>S: Inventory and fingerprint sources
    S->>C: Requirements and schema
    C-->>S: Supported executable plans
    loop Each obligation
        S->>DB: Check fingerprint-bound cache
        alt Uncached executable plan
            S->>E: Execute source-derived strategy
            S->>R: Independently calculate expected values
            R-->>S: Reference results
            E-->>S: Generated results and provenance
            S->>DB: Persist result and progress
        else Unsupported or ambiguous
            S->>DB: Persist REVIEW and blocker
        end
    end
    S->>S: Verify dataset remains stable
    S->>DB: Commit eligible cache records
    S-->>D: Results, blockers and export
```

Automatic strategy compilation selects operations through requirement wording, schema and evidence characteristics. A compiled rule declares source file, operation, grouping, predicates and any operation-specific operands, join keys or cutoff. Explicit manually configured rules can override autonomous discovery.

Generation uses Python source processing. Independent references read source separately and evaluate computations through SQLite and Fraction/Decimal arithmetic. Semantic validation also checks explicit source, filters, grouping, operands and join relationships. Review remains possible where a plan cannot be safely compiled or independently verified. These checks are bounded by the supported language and reference implementations.

## Verification contract

| Verdict | Meaning |
|---|---|
| PASS | The supported executable result agrees with its independent reference and applicable implemented checks. |
| REVIEW | No verified supported result, unresolved requirement, ambiguous evidence or execution exception. |
| FAIL | Generated or imported values conflict with the independent reference or configured assertions. |
| ANALYZED | Analysis found an applicable strategy; execution and reference checks have not run. |

A mathematical agreement alone cannot establish unrestricted semantic validity. The independent external oracle results in the [qualification report](DSIA_4.2.1_QUALIFICATION_REPORT.md) measure semantic correctness for the supplied benchmark families.

## Persistence and invalidation

SQLite in WAL mode stores project metadata, individual run results, cache entries and usage. Source datasets remain linked via local paths. Generic execution cache keys bind the requirement, compiled rule, dependent source file hashes, relevant settings, implementation versions and any imported candidate. Join dependencies include both source files. Schema, semantic checker and compiler changes invalidate relevant cached computations.

Runs execute in backend background threads, with per-case persistence and cooperative cancellation. Only stable source snapshots promote pending cache entries. Recovery marks interrupted jobs and subsequently reuses committed valid results. One active job per project is enforced within the single local service process.

## Provider and security boundaries

The deterministic workflow does not require a provider. Optional suggestions are explicit requests to a configured provider, subject to budget preflight and cached prompt/schema/model fingerprints. Returned token usage is persisted when available. Optional automatic discovery batches unresolved requirements only, using the same budget and cache. Suggested strategies remain advisory and require translation into supported rules; arbitrary provider-generated code is not executed. API keys are supplied through environment variables.

The application binds to loopback and assumes a trusted user with access to local source paths. It has no multi-tenant authentication or remote execution sandbox. Imported coding-agent CSV files are treated as candidate data and verified; imported repositories are indexed without running code.

## Handoff and iteration

The exported archive includes requirements, dataset inventory, source provenance, applicable executable rules, independent reference assertions, blockers, implementation files and tests. The source dataset stays local, and a coding agent needs access to it separately. Candidate CSV results can be imported and reverified against original evidence. The generic CSV format requires rule_id and values_json.

## Scope

The generic compiler supports defined structured CSV operations and explicit source-bound compositional operations over flat JSON and SQLite tables. Cross-format compositional plans include numeric predicates, grouping, median, distinct counts, weighted means and arithmetic over paired columns. The marketing adapter reuses earlier campaign-specific algorithms from vendor/dsia31. Nested JSON, arbitrary cross-format joins, unrestricted natural-language understanding, unseen multimedia semantics and multi-tenant server deployment remain outside this qualification. PNG and PCM WAV structural measurements have independent reference checks. The prior campaign benchmark is historical context, while the 4.2.1 report records measured cross-domain experiments.
