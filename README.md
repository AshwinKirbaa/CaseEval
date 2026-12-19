<div align="center">

# CaseEval

### Dataset-aware solution intelligence and verification for AI coding agents

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-15-000000?logo=nextdotjs)
![TypeScript](https://img.shields.io/badge/TypeScript-Frontend-3178C6?logo=typescript&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Local%20storage-003B57?logo=sqlite&logoColor=white)
![Version](https://img.shields.io/badge/release-5.0.0-0F766E)

[Quick start](#quick-start) · [Architecture](#architecture) · [Evaluation](#measured-results) · [Screenshots](#product-tour) · [Limitations](#limitations)

</div>

CaseEval is a local-first developer workbench powered by the Dataset-Aware Solution Intelligence Agent (DSIA). It converts structured datasets and natural-language requirements into executable strategies, independently checks their results, and exports evidence-backed implementation guidance for coding agents such as Codex and Antigravity.

Dataset-intensive coding tasks often require repeated investigation of source records, business rules and edge cases. CaseEval makes supported reasoning reusable through a schema-aware compiler, deterministic execution, independent references and fingerprint-based verification caching.

## Highlights

| Capability | Implementation |
|---|---|
| Dataset intelligence | CSV schema profiling, source fingerprints, relationship candidates and evidence inspection |
| Autonomous strategy discovery | Compiles supported natural-language requirements into schema-bound rules |
| Independent verification | Separate SQLite and exact rational arithmetic references, semantic checks, explicit REVIEW outcomes |
| Incremental execution | Dependency-aware cache invalidation, progress, cancellation and persistent run history |
| Coding-agent handoff | ZIP with requirements, executable rules, evidence, reference assertions and blockers |
| Local-first operation | FastAPI, Next.js, SQLite and optional budget-controlled LLM suggestions |

## CaseEval 5.0

The new engine supports CSV, flat JSON arrays, and read-only SQLite tables with compositional calculations, exact rational arithmetic, numeric predicates and grouping. PNG dimensions and PCM WAV duration, sample rate, and channel count have separate container verification. The optional automatic provider mode batches unresolved requirements into one budget-checked advisory request. Suggestions remain REVIEW pending a verified executable strategy.

| New domain | Correct / solvable | REVIEW | False PASS |
|---|---:|---:|---:|
| Observatory | 5/5 | 1 | 0 |
| Archaeology | 5/5 | 1 | 0 |
| Aquaculture | 5/5 | 1 | 0 |
| Audio-visual archive | 4/4 | 2 | 0 |
| **Total** | **19/19** | **5** | **0** |

The source-only first run generated all 24 obligations with zero solver provider calls. A separate oracle, written without importing production modules, checked the results after generation. The fixtures and oracle were authored within the same development effort. These results validate the tested strategy families and are not an external blind evaluation.

[CaseEval 5.0 qualification and reproduction instructions](docs/CASEEVAL_5_QUALIFICATION.md)

## Earlier 4.2.1 measured results

The qualified 4.2.1 release was evaluated using supplied source-based independent oracles across 11 domains.

| Evaluation partition | Correct / solvable | REVIEW | False PASS |
|---|---:|---:|---:|
| Development (3 domains) | 21/21 | 3 | 0 |
| Previously held-out (4 domains) | 28/28 | 4 | 0 |
| New held-out (3 domains), final repaired run | 24/24 | 6 | 0 |
| Parcel logistics regression | 9/9 | 1 | 0 |
| **Final combined** | **82/82** | **14** | **0** |

The new held-out first run independently matched **21/24** evidence-supported obligations (87.5%). A generalized temporal selection repair subsequently brought that partition to 24/24. The post-repair result has dataset exposure. Across the seven earlier domains, oracle matches improved from 33/49 to 49/49. All 14 final REVIEW outcomes correspond to missing evidence or ambiguous objectives in these fixtures.

- **10/10** automated tests passed in the workspace and in the extracted release.
- Next.js production build, TypeScript checking and ZIP integrity passed.
- Zero solver/provider API calls were made during these qualification runs.

These are measured local results for structured CSV fixtures. They do not establish hidden-grader accuracy or correctness across arbitrary domains. See [per-domain evidence](docs/QUALIFICATION_EVIDENCE.md). Read the [full qualification report](DSIA_4.2.1_QUALIFICATION_REPORT.md) for methodology, first-run versus post-repair coverage, and limitations.

## Product tour

The dashboard supports project creation, dataset exploration, execution, verification, evidence inspection and handoff. Screenshots show the 4.2.1 local demonstration using the included parcel logistics fixture.

![CaseEval verification dashboard showing 9 PASS, 1 REVIEW and 0 FAIL](docs/screenshots/verification.png)

<details>
<summary>More application screenshots</summary>

### Project overview

![Project overview with dataset and execution metrics](docs/screenshots/overview.png)

### Dataset and evidence explorer

![Source file schema and SHA-256 evidence fingerprint](docs/screenshots/dataset.png)

### Coding-agent handoff

![Export interface for a verified solution intelligence ZIP](docs/screenshots/handoff.png)

</details>

## Architecture

```mermaid
flowchart LR
    U[Developer] --> UI[Next.js dashboard]
    U --> CLI[Python CLI]
    UI --> API[FastAPI]
    API --> S[Project and run service]
    CLI --> S
    D[Local problem and dataset] --> P[Schema profiler]
    S --> P
    P --> C[Strategy compiler]
    C --> M[Semantic checks]
    M --> E[Deterministic executor]
    D --> E
    D --> R[Independent reference solver]
    E --> V[Verification]
    R --> V
    V --> DB[(SQLite runs and cache)]
    DB --> S
    V --> H[Handoff ZIP]
    H --> A[Coding agent]
    A -->|Candidate CSV| S
```

Compilation, generation and verification are separate components. The source and strategy fingerprints determine whether cached results remain valid. Optional provider suggestions use explicit user-controlled budgets and do not execute arbitrary generated code.

For module responsibilities, lifecycle, persistence and trust boundaries, see [architecture documentation](ARCHITECTURE.md).

## Quick start

**Prerequisites:** Python 3.11+, Node.js 20+ and npm. The supplied setup and startup scripts target Windows PowerShell.

```powershell
git clone https://github.com/AshwinKirbaa/CaseEval.git
cd CaseEval
.\setup.ps1
.\start.ps1
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000) for the dashboard and [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) for the API documentation. The first setup downloads dependencies and builds the frontend. Both servers bind to loopback; Ctrl+C stops them.

### Manual setup

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci --prefix frontend
npm.cmd run build --prefix frontend
.\start.ps1
```

On another platform, use the equivalent virtual-environment commands, set PYTHONPATH to the backend directory and start Uvicorn and Next.js in separate terminals. See [local setup and CLI](docs/LOCAL_SETUP.md) for commands, environment variables and troubleshooting.

### Try it in two minutes

1. Create a project named **Parcel logistics demo**.
2. Enter an absolute path to the included problem statement at unseen_dataset/source/problem.md.
3. Set the dataset directory to unseen_dataset/source/dataset using its absolute path.
4. Leave manual rules empty and select **Run intelligence**.
5. Inspect the Verification and Blockers tabs. The qualified fixture produces nine correct executable results and one REVIEW for unavailable contractual evidence.
6. Export the handoff ZIP from Handoff.

For a smaller example, use examples/inventory/problem.md and examples/inventory as the dataset. The expected fulfilled count is 3, with grouped quantities of 8 hardware and 2 software.

## Supported strategies

| Family | Example use |
|---|---|
| Count, sum, mean, minimum, maximum | Filtered totals and grouped metrics |
| Ratio of sums | Aggregate numerator and denominator before division |
| Capacity join | Full-roster utilization and remaining limits |
| Latest cutoff selection | Select most recent eligible record per entity, then aggregate |
| Utilization ranking | Rank ratios with deterministic tie-breaking |
| Roster anti-join | Identify roster members without matching eligible facts |

The compiler supports a bounded vocabulary and structured operations with CSV, JSON and SQLite source adapters. Explicit compositional requests include median, distinct counts, weighted means, sum of products or differences, and numeric filters. Unresolved obligations are surfaced for review. The optional marketing adapter preserves the earlier domain-specific executable foundation under vendor/dsia31.

## Development and testing

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.venv\Scripts\python.exe -m pip install httpx
.venv\Scripts\python.exe -m unittest discover -s tests -v
npm.cmd --prefix frontend run build
.venv\Scripts\python.exe scripts/start_local.py --smoke
```

The test suite covers project workflows, persistent cache reuse and invalidation, cancellation and recovery, provider budgets, autonomous compilation, negative semantic checks and source counterfactuals. The live smoke command uses an isolated local store and requires ports 3000 and 8000 to be free.

## Repository structure

```text
backend/dsia_product/   FastAPI, project service, compiler, rules and verification
frontend/               Next.js and TypeScript dashboard
vendor/dsia31/          Preserved domain-specific generator and verifier
examples/               Small inventory example
unseen_dataset/source/  Parcel logistics regression fixture
tests/                  Automated smoke and regression tests
scripts/                Local startup tooling
docs/                   Setup documentation and product screenshots
```

## Limitations

- Natural-language compilation supports a constrained set of structured operations and schemas. Arbitrary algorithms and open-ended objectives still require a verified strategy.
- Flat JSON and SQLite tabular calculations and PNG/WAV metadata are supported. Arbitrary cross-format joins, nested JSON, visual interpretation, speech semantics and unrestricted multimodal reasoning remain unsupported.
- A local PASS represents the implemented semantic and reference checks. External oracles remain valuable for measuring semantic correctness.
- Optional LLM suggestions can be requested or automatically batched for unresolved requirements, subject to user configuration and budgets. They remain advisory until independently verified. Provider usage is tracked when actual token counts are returned.
- The application assumes a trusted local user and is not a hosted multi-tenant service.

## Author

Built by [Ashwin Kirbaa](https://github.com/AshwinKirbaa) as a developer tooling and software verification project.
