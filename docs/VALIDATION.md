# Validation — 0.5.0

## Completed checks

- **28 Python unit/API tests** cover normalized weight/volume/count units, ambiguous headers, explicit unit confirmation, absolute financial arithmetic, buyer-specific costs, exact calendar targets, purged chronological splits, future-data perturbation, causal long-window features, same-dimension defaults, confirmed-outcome learning, synthetic separation in shortlists, read-only migration, source protocol and archive-match conflict resolution, and atomic paper cash.
- **Seven DOM/HTTP checks** (one parent and six workflow subtests) exercise the actual new frontend module against an actual FastAPI HTTP server: upload-first entry; a milk CSV inspection/import/model flow; litre profit and waiting arithmetic; buyer-specific costs and recording Offer B; expanded model evidence; stock long-window charts, strategy tests and paper fills. These are jsdom checks, not visual browser QA.
- Vite production assets build successfully. The guide is a one-page PDF. Production assets, API, one-page guide and empty initial storage passed HTTP checks; development mode served the Vite HMR client and proxied API. Both launchers shut down cleanly. The release ZIP was extracted into a fresh folder and passed production startup, API, guide and empty-database checks.
- Actual official company search, TCS daily/five-minute and Reliance daily retrieval were checked. See `SOURCE_AND_MODEL_AUDIT.md` for the request-format repair, conflict reconciliation, current-source model errors and coverage failures.

The separately hosted synthetic frontend preview also passed DOM checks for guided entry, sample milk/litre decisions, buyer view, stock search/loading, 200-candle context, strategy evidence and browser-local paper operations. It is explicitly not a hosted Python training service.

## Reproduce

```sh
python -m unittest discover -s tests -v
npm ci --prefix web
npm run build --prefix web
```

For deterministic/efficient numerical tests set `OPENBLAS_NUM_THREADS=1` and `OMP_NUM_THREADS=1`. The normal launcher sets both by default.

Use an empty **disposable** test database. The DOM suite imports synthetic histories and writes a test sale, analysis and paper fill. Never point this suite at your own real database.

Terminal 1, from project root:

```sh
PRICEWISE_DB=work/ui-test.sqlite3 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m uvicorn backend.app:app --host 127.0.0.1 --port 8016
```

Terminal 2:

```sh
cd web
node --test test-ui.mjs
```

PowerShell: set `$env:PRICEWISE_DB="work/ui-test.sqlite3"` before starting the server; set numerical environment variables similarly. `PRICEWISE_TEST_URL` can change the DOM suite's target port. Source search/download checks require internet and can be affected by provider availability; core tests mock those contracts.

## Verification limits

Browser-control infrastructure is unavailable in this environment; no visual, phone-device, keyboard-through-real-browser or screen-reader certification is claimed. Responsive layouts and accessible controls are implemented, with DOM workflows checked. The Docker recipe is supplied but not built here. No external authentication, multi-user data isolation, licensed low-latency feed or broker execution has been added; those are later deployment work. No test or licensed source quote history is installed in the initial application database. Synthetic files are generated only when explicitly requested or in the separate labelled frontend preview.
