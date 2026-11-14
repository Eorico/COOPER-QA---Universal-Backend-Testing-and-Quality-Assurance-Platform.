# COOPER QA

**Cooper Quality Assurance** — Universal Backend Testing and Quality Assurance Platform.

A standalone PyQt5 desktop application that analyses, tests and scores backend projects regardless of
framework. No server, no database, no stored history: everything lives in memory and one temporary
folder that is erased when a run ends and when the application closes.

## Run

```bash
pip install -r requirements.txt
```

```bash
python main.py
```

Python 3.12 or newer. Docker Desktop is optional but needed to execute a project's unit tests.

## Workflow

1. **Project Selection** — pick a folder, a ZIP archive or a Git repository. COOPER QA copies it into a
   temporary workspace and detects the framework.
2. **Testing Configuration** — choose modules. Optionally enter the base URL of the running application,
   test credentials and a database connection string to enable the live modules.
3. **Testing Progress** — watch modules run; cancel safely at any time.
4. **Results Dashboard** — scores per category, findings by severity with explanations and suggested fixes.
5. **Report Viewer** — preview, then export PDF, HTML or JSON to a location you choose.

## Supported frameworks

Spring Boot, FastAPI, Django, ASP.NET Core, Laravel, Express.js, NestJS, plus a generic adapter for
anything else (Flask, Go and Rails routes are recognised).

## Testing modules

| Module | Works from source | Needs a running app |
|---|---|---|
| System Layer Analyzer | yes | – |
| Vulnerability Scanner | yes | – |
| Security Analyzer | yes | adds live header / CORS checks |
| Unit Testing | static test inventory | needs Docker to execute tests |
| API Testing | endpoint discovery, docs check | status, method, parameter, schema checks |
| Functional Testing | – | yes |
| Authentication & Authorization | code review | login, token, access-control checks |
| Database Connection Tester | connection strings, queries | live test needs a connection string |
| Authorized Penetration Testing | exposure analysis | yes, and explicit authorization |
| Performance Testing | – | yes |

Modules that cannot run report **Not Tested** or **Inconclusive** with the reason; they never guess.

## Safety model

- The selected project is never modified; work happens on a disposable copy.
- Project code is executed **only** inside a Docker container with no network, all capabilities dropped,
  a read-only root filesystem, CPU / memory / PID limits and a timeout. Without Docker, tests are not run.
- Host tools (git, docker, node `--check`, php `-l`) start with a scrubbed environment.
- Penetration probes need an explicit authorization tick and a confirmation, and are non-destructive.
- Database tests are read-only (`SELECT 1` in a rolled-back transaction). Connection strings found in a
  project are validated for format only and are never connected to automatically.
- Credentials are held in memory for one run and wiped afterwards. Secrets in findings are masked.
- Dependency lookups send package names and versions to OSV.dev; this can be switched off.

## Adding a framework

Create `adapters/<name>/adapter.py` with a `BaseAdapter` subclass (`detect`, `dependencies`,
`discover_endpoints`, `test_plan`, `validate`) and register it in `adapters/__init__.py`. No engine
changes are needed: engines only use the adapter interface.

## Project layout

```
main.py            entry point
ui/                PyQt5 screens, theme, background workers
core/              scanner, detector, orchestrator, execution manager, scoring
adapters/          one adapter per framework + shared manifest parsers
engines/           ten independent testing engines
reporting/         JSON, HTML and PDF reports
utils/             temporary storage, cleanup, validation, secret handling
```
