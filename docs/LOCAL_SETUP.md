# Local setup and CLI

## Installation

Install Python 3.11 or later, Node.js 20 or later, and npm. From the repository root in Windows PowerShell run setup.ps1 followed by start.ps1. Setup installs dependencies, initializes the virtual environment and builds the Next.js production frontend. SQLite is initialized automatically at application startup.

The frontend listens at http://127.0.0.1:3000 and FastAPI at http://127.0.0.1:8000. The API docs are at /docs. Keep these ports available. The application expects a trusted local user; API paths may access the linked local dataset.

For macOS or Linux, install the same prerequisites and use two terminals from the repository root.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm ci --prefix frontend
npm run build --prefix frontend
PYTHONPATH=backend python -m uvicorn dsia_product.api:app --host 127.0.0.1 --port 8000
```

In the second terminal:

```bash
npm --prefix frontend run start
```

## Command-line workflow

Run from the project root. On Windows, set PYTHONPATH to the backend path and use the virtual environment Python executable.

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.venv\Scripts\python.exe -m dsia_product.cli create --name Inventory --problem examples/inventory/problem.md --dataset examples/inventory
.venv\Scripts\python.exe -m dsia_product.cli list
.venv\Scripts\python.exe -m dsia_product.cli inspect PROJECT_ID
.venv\Scripts\python.exe -m dsia_product.cli run PROJECT_ID --mode execute
.venv\Scripts\python.exe -m dsia_product.cli export PROJECT_ID RUN_ID handoff.zip
```

Replace PROJECT_ID and RUN_ID with values returned by the CLI. Optionally configure explicit rules using the CLI rules subcommand. Use --data-dir for a separate local workspace. Avoid simultaneously modifying the same project through the CLI and backend.

## Provider configuration

Deterministic analysis works without an API key. Optional OpenAI-compatible suggestions are enabled using environment variables DSIA_LLM_API_KEY, DSIA_LLM_MODEL and DSIA_LLM_ENDPOINT. Configure token and cost budgets before sending a request. The provider reports token usage when available; the product calculates costs using configured pricing. Provider suggestions are unverified until translated into supported rules and checked.

## Troubleshooting

| Symptom | Check |
|---|---|
| Python or npm cannot be found | Install the prerequisites and open a new terminal. |
| Frontend cannot connect | Ensure both servers are running and port 8000 is available. |
| Source path unavailable | Use an existing absolute path accessible to the local process. |
| Requirement remains REVIEW | Inspect its blocker and confirm evidence and operation are supported. |
| Data changed during execution | Rerun the affected project against a stable source. |
| Build fails with missing packages | Run npm ci --prefix frontend, then npm run build --prefix frontend. |

The source dataset is linked rather than copied. Local run state, cache and usage are stored under .dsia by default. Do not commit that directory or actual API keys.
