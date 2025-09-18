# Repository Guidelines

## Project Structure & Module Organization
`backend/` hosts the Python WebSocket service; core flight logic lives in `server.py` and `core/`, API shims in `api/`, and persistence helpers in `database/`. The toddler UI sits in `frontend/src/` (HTML, ES modules, CSS), with production bundles in `frontend/dist/`. Ops utilities land in `scripts/`, while shared configuration and secrets templates are collected in `config/` (requirements, pytest profile, SSL assets, `.env` seed). Tests are grouped beneath `tests/` with dedicated `unit/`, `integration/`, and `frontend/` packages.

## Build, Test, and Development Commands
- `pip install -r config/requirements.txt` installs backend and tooling dependencies.
- `python backend/app.py` plus `python serve.py` start the standard HTTP stack at `localhost:8080`.
- `python backend/app_ssl.py` with `python serve_https.py` enables the iOS-friendly HTTPS flow (`https://localhost:8443`).
- `python scripts/run_tests.py` mirrors the CI suite (pytest, coverage, markers).
- `./setup_mkcert.sh` bootstraps trusted certs before running the HTTPS servers.

## Coding Style & Naming Conventions
Format Python with Black (4-space indent, 88-character lines) and keep modules, functions, and fixtures in `snake_case`. JavaScript exports prefer `camelCase`, while CSS classes and asset filenames stay `kebab-case`. Add or preserve type hints, favour f-strings for string assembly, and surface constants in `UPPER_SNAKE_CASE`. Run `pre-commit run --all-files` before pushing to ensure formatters and lint checks succeed.

## Testing Guidelines
`pytest` is configured via `config/pytest.ini`; retain the `test_*.py` file pattern and `Test*` class naming for discovery. The suite enforces 80% coverage with HTML output in `htmlcov/`; inspect gaps before landing complex features. Use the registered markers (`unit`, `integration`, `slow`, `requires_api`) to classify cases so CI remains predictable, and isolate OpenSky-dependent tests behind the API marker.

## Commit & Pull Request Guidelines
Write imperative, present-tense commit subjects—prefix the scope when helpful (`docs: add screenshots`). Consolidate related changes, and leave refactors separate from feature work. Pull requests should outline intent, list verification steps, and include UI screenshots or log snippets when behaviour changes. Link issues where available and confirm `python scripts/run_tests.py` passes prior to requesting review.

## Environment & Configuration Tips
Copy `config/.env.example` to `.env`, supply coordinates and OpenSky credentials, and avoid committing secrets. Local HTTPS can reuse `config/ssl/` or fresh mkcert output; keep keys out of source control history. For targeted debugging, rely on the helpers in `scripts/` (e.g., `debug_filtering.py`) and disable temporary logging before merging.
