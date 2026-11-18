# Dashboard (lane D)

Next.js, one page plus a phone-sized approver page. It polls lane B's API every second.

    cd dashboard
    npm install
    npm run dev          # against lane B's API at http://localhost:8000
    npm run dev:mock     # against a local mock built from fixtures/canned.json

Open http://localhost:3100 (dashboard) and http://localhost:3100/approve (approver, kill switch).

- **API base URL:** `NEXT_PUBLIC_API_URL`, default `http://localhost:8000`. The browser calls `/backend/*` and Next forwards it, so the API needs no CORS setup. `NEXT_PUBLIC_API_URL=mock` uses the mock.
- **The mock cannot run the pipeline.** `/judge` returns 501 there, and the page says so.
- **Person vs model view and provenance tags** come from `public/docs/`, built by `python dashboard/scripts/render_docs.py` (run from the repo root; re-run after fixtures change, or pass a folder of PDFs).
- **Scoreboard** reads `arena/results/latest.json`, `agent/results/baseline_runs.json` and `agent/results/protected_run.json`. A missing file shows "not measured"; there are no default numbers.

Port 3100 is used because Company Brain (lane C memory) serves its own dashboard on 3000.
