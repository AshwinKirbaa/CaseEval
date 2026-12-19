# CaseEval 5.0 qualification

## New independent source-oracle experiment

The first source-only run used four newly constructed datasets, without manual rule configuration or solver provider calls. The candidate production module hashes were recorded before creating the source fixtures. The independent oracle was written after the first generated output was saved. The source fixtures, production compiler and evaluation were authored in the same development effort; this is a controlled new-fixture evaluation rather than an externally blinded assessment.

| Dataset | Format | Requirements | Independent PASS | REVIEW | False PASS |
|---|---|---:|---:|---:|---:|
| Observatory | CSV | 6 | 5 | 1 | 0 |
| Archaeology | JSON | 6 | 5 | 1 | 0 |
| Aquaculture | SQLite | 6 | 5 | 1 | 0 |
| Audio-visual archive | PNG/WAV | 6 | 4 | 2 | 0 |
| Total | | 24 | 19 | 5 | 0 |

All five open obligations require unavailable evidence, prediction or semantic interpretation beyond the validated operation families. The new test suites verify weighted/median arithmetic, distinct counts, numeric comparison predicates, grouped calculations, product and difference composition, source format execution and media container measurements.

The separate oracle imports no production code and reads source data directly using standard-library calculations. Reproduction from the repository uses separate generation and comparison stages.

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.venv\Scripts\python.exe tests/qualification_v5/create_sources.py
.venv\Scripts\python.exe tests/qualification_v5/generate.py
.venv\Scripts\python.exe tests/qualification_v5/oracle.py
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The fixture source and generated output are under .dsia/qualification_v5. Source generation and solution generation do not load oracle answers. The latter creates a fresh service store. The comparison output records exact expected and actual rational values. See [the recorded oracle comparison](CASEEVAL_5_ORACLE_RESULTS.json). This qualification uses no real LLM calls; the mock-provider regression checks budgeted advisory caching separately.

## Regression

The prior three development domains reproduced 21/21 evidence-supported matches and three blockers. The four earlier held-out domains reproduced 28/28 with four blockers. The three later held-out domains reproduced 24/24 with six blockers. The parcel regression independently matched 9/9 with one evidence blocker. Combined final qualification across the 15 tested domains: 101/101 evidence-supported requirements, 19 REVIEW, zero observed false PASS; 120 total requirements. All 13 automated tests passed.

## Scope

New operations include median, distinct count, weighted mean, sum of products, sum of differences and filtered aggregates with numeric comparisons. The cross-format adapter supports explicit source bindings for flat CSV, JSON arrays and SQLite tables. Media execution is restricted to PNG and PCM WAV metadata with source integrity checks. LLM fallback is advisory and budget controlled; no real provider was configured for the experiment. The system does not independently verify arbitrary natural-language interpretations, novel unbounded algorithms or image/audio semantics, and cannot guarantee universal accuracy.

## Product verification

- Locked frontend dependency installation completed successfully.
- Next.js production build and separate TypeScript checking completed successfully.
- Backend automated suite passed 13/13.
- Fresh source-oracle qualification passed 19/19 supported obligations.
