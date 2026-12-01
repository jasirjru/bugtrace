# CausaOps

A local Gemma 4 E4B agent (llama.cpp) doing Kubernetes root-cause analysis on the Cloud-OpsBench benchmark.
Plans and results live in `docs/`; start with `docs/RESUME.md`.

## Trace viewer and API (no model, no GPU)

A read-only FastAPI service browses saved runs in `runs/` and serves a one-page trace viewer.
It does not run the agent: `POST /investigate` returns 501 until the live agent is wired.

### Run it locally

From the repo root, with the project `.venv`:

```powershell
uv pip install --python .venv\Scripts\python.exe -r requirements-api.txt
.venv\Scripts\python.exe -m uvicorn --app-dir src causaops_api.app:app --port 8000
```

Open <http://localhost:8000>. Pick a run, pick a case, and read the steps, then the final Submit.
Observations start collapsed. The URL keeps the run and case (`#run=A7-B1&case=004581f0e1cf`), so a link opens the same view.

To browse runs in another folder, set `CAUSAOPS_RUNS_DIR` first:

```powershell
$env:CAUSAOPS_RUNS_DIR = "C:\path\to\runs"
```

Step-by-step traces are gitignored (`runs/**/traces/`). On a fresh clone the viewer shows each case's scores and verdict, and says the trace is not saved.

### Endpoints

| Method | Path | Returns |
|---|---|---|
| GET | `/` | the trace viewer page |
| GET | `/health` | `{"status": "ok", "runs_dir_exists": ..., "live_agent": false}` |
| GET | `/runs` | every run with headline metrics from `eval_summary.json` |
| GET | `/runs/{run_id}/cases` | cases with a correct/wrong flag (correct = JRA 1) |
| GET | `/runs/{run_id}/cases/{opaque_id}` | one case: scores, verdict and trace. Per-step prompts are left out unless `?include_prompts=true` |
| POST | `/investigate` | 501 for now |
| GET | `/docs` | OpenAPI docs |

`run_id` and `opaque_id` must match `^[A-Za-z0-9_-]+$`. Anything else gets 422, and no path can leave the runs folder.

### Docker (sketch)

```powershell
docker compose up --build
```

This builds `docker/Dockerfile.api` and mounts `./runs` read-only at `/data/runs`.
The `llm` service (llama.cpp `llama-server`, CUDA) is commented out in `docker-compose.yml`. When it is turned on, it mounts the gitignored `./models` folder read-only at `/models` and loads `gemma-4-E4B-it-Q4_0.gguf` with the same flags as the eval scripts.

### Tests

```powershell
.venv\Scripts\python.exe -m pytest tests/test_api.py -q
```

The tests use a small fixture under `tests/fixtures/runs/`, never the real `runs/` folder.
