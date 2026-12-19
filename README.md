# DSIA 4.2.1 — Dataset-Aware Solution Intelligence Agent

A local-first development workbench for importing a problem and dataset, assigning or discovering executable strategies, running independent verification, and handing evidence-grounded intelligence to a coding agent.

## Start on Windows

Requirements are Python 3.11+, Node.js 20+ and npm. In PowerShell from the product directory:

    .\setup.ps1
    .\start.ps1

Open http://127.0.0.1:3000. FastAPI documentation is at http://127.0.0.1:8000/docs. Both servers bind only to loopback. Ctrl+C stops both child processes. Startup logs and project SQLite storage are under .dsia. Setup requires access to the Python and npm registries, and is only needed initially or when dependencies change.

To start the already installed workspace, run start.ps1 directly. Alternatively, use two terminals:

    $env:PYTHONPATH = (Resolve-Path backend).Path
    .venv\Scripts\python.exe -m uvicorn dsia_product.api:app --host 127.0.0.1 --port 8000

    npm --prefix frontend run dev

For a production frontend, use npm --prefix frontend run build followed by npm --prefix frontend run start. A custom backend URL is configured with DSIA_BACKEND_URL before building the frontend.

## First project

Create a project in the dashboard. The dataset can be a local file or folder. The problem statement can be pasted or linked as a local text/Markdown file. An optional solution repository is indexed read-only; DSIA records file paths and hashes without executing imported source. Project data is stored in .dsia/dsia.sqlite. Source paths are linked rather than copied, and content fingerprints are checked on each run.

Try the bundled small fixture in examples/inventory. Point the dataset at that directory and the problem statement at problem.md. Leave Strategies empty for autonomous compilation, or paste rules.json to override discovery. Inspect the dataset, analyze the requirements, then execute and verify. The fixture should calculate a fulfilled order count of 3 and quantities of 8 hardware and 2 software. The generic adapter supports exact string filters, grouping, count, sum, mean, min, max, ratio of sums, capacity joins, temporal latest-record selection, utilization ranking and roster anti-joins. Unsupported or ambiguous requests remain REVIEW. Numeric values are serialized as decimal strings. A rule may optionally specify an expected list of group/value records to check against an independent SQL/Fraction calculation.

The generic adapter extracts requirements by non-empty lines (headings are ignored). Each configured rule targets a requirement ID. With no configured rules, automatic strategy compilation checks schema and semantic obligations before independent numerical execution; uncovered requirements remain REVIEW. Dataset inspection supports CSV, JSON, SQLite, text and fingerprinted binary/media files; shared ID column matches are explicitly hints rather than proven joins.

For the DSIA 3.1 campaign archive, select Auto or Marketing and link the dataset directory containing marketing_requests.csv and the eight original SQLite tables. The source-only generation adapter uses the preserved strategies and original independent checkers. The default whole-request setting retains REVIEW until a fresh semantic audit is available; reference-only scope can record PASS for supported reference checks with no unresolved blockers. Neither setting imports historical final recommendations or the benchmark verdicts. Media observations are source-bound, and automatic analysis of unseen multimedia is outside this product release.

## CLI

The CLI uses the same storage and workflow. Set PYTHONPATH to backend, then:

    .venv\Scripts\python.exe -m dsia_product.cli create --name Inventory --problem examples/inventory/problem.md --dataset examples/inventory
    .venv\Scripts\python.exe -m dsia_product.cli list
    .venv\Scripts\python.exe -m dsia_product.cli rules PROJECT_ID examples/inventory/rules.json
    .venv\Scripts\python.exe -m dsia_product.cli inspect PROJECT_ID
    .venv\Scripts\python.exe -m dsia_product.cli run PROJECT_ID --mode execute
    .venv\Scripts\python.exe -m dsia_product.cli export PROJECT_ID RUN_ID handoff.zip

For an installed shell entry point, install the project in editable mode with .venv\Scripts\python.exe -m pip install -e . and use .venv\Scripts\dsia.exe. Run the CLI when the backend is idle if modifying the same project, and use --data-dir to select a separate workspace.

## Provider configuration

No API calls are required for deterministic execution. Set DSIA_LLM_API_KEY, DSIA_LLM_MODEL and optionally DSIA_LLM_ENDPOINT in the backend environment before startup. The optional OpenAI-compatible Chat Completions provider sends only the project problem and file/column names on an explicit Request suggestions action. Configure positive input and output rates, per-project token and cost limits, and maximum output tokens first. The preflight budget uses a conservative reserved input allowance; it is a reservation, not measured usage. The usage ledger records actual returned token counts and calculates cost using configured rates. Unknown usage stops further calls until the workspace is reviewed. Failed calls are not retried automatically. Suggested strategies are unverified and must be explicitly converted to supported rules. The sample uses a fake provider only inside tests.

## Coding-agent handoff and iteration

After a completed run, use Handoff to export a ZIP containing problem requirements, dataset schema and relationship hints, evidence references, strategy declarations, executable code and reference assertions, limitations and tests. Source files remain at their original paths and can be supplied alongside the package as needed. The handoff includes derived intermediate reference calculations, not an executable final-answer cache.

Import an agent CSV in Execution. Generic candidates require rule_id and values_json, with values_json shaped as an array of group/value objects. Marketing candidates use the normal 3.1 output schema. Reverify import validates against original source records rather than trusting the agent's output. Source, rule, relevant verification settings, implementation and candidate fingerprints control cache reuse. Generic rules invalidate per dependent file. The campaign adapter conservatively invalidates across the entire archive. Changed source during generation prevents a completed qualification. Interrupted jobs remain inspectable and can be rerun. Cancellation is cooperative between cases.

## Testing

    $env:PYTHONPATH = (Resolve-Path backend).Path
    .venv\Scripts\python.exe -m pip install httpx
    .venv\Scripts\python.exe -m unittest discover -s tests -v
    .venv\Scripts\python.exe tests/marketing_smoke.py "C:/path/to/original/dataset"
    npm --prefix frontend run build
    .venv\Scripts\python.exe scripts/start_local.py --smoke

The marketing smoke test copies only records for a single existing source request to a temporary fixture, executes and checks one case, then discards the fixture. It does not run the full benchmark. The live proxy smoke test launches both production servers, creates an example project through the frontend proxy, verifies two rules and checks a ZIP export.

See ARCHITECTURE.md and TEST_RESULTS.md for capabilities and measured qualification.

