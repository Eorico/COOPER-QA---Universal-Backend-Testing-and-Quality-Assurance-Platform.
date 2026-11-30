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
5. **Report Viewer** — preview, then export PDF, HTML or JSON to a location you choose. The report includes
   a failure diagnosis for every failed check.

Tools:

- **API Client** — a Postman-style tool. Build requests (method, URL with `{{variables}}`, query params,
  headers, JSON / text / form bodies, bearer / basic / API-key auth), send them and read the response
  (pretty JSON, headers, status, time, size). Add tests (status, response time, body text, JSON path,
  headers) and extract values from responses into variables, so requests chain into workflows
  (login → token → create → read ...). Endpoints are discovered from the project's code and from the
  running API's OpenAPI/Swagger description. Run a whole collection, copy any request as cURL, and import
  or export Postman v2.1 collections (secrets are never exported). Requests marked *Include in assessment*
  run as Custom Tests. History and variables live in memory for the session only.
- **Custom Tests** — write your own test files. A test must match the project's language, use a test
  package the project declares (pytest, unittest, Jest, Mocha, Vitest, JUnit 4/5, xUnit, NUnit, MSTest,
  PHPUnit), follow that framework's file naming, parse cleanly and contain a real test; its imports must be
  declared. Validation never runs the code; valid tests run only inside the isolated container.

Explore:

- **Testing Flow** — an animated map of how a project travels through intake, the isolated workspace,
  the scanner and framework adapter into the orchestrator, out to every testing module and back through
  scoring, results, report and cleanup. Modules light up live during an assessment.
- **Cat Workshop** — a pixel-art isometric building with one cat worker per testing module. The office
  (one desk per module) and four rooms (kitchen, coffee area, lobby, playground) are joined by a
  cross-shaped hallway with doorways. Drag to explore, scroll to zoom, click a cat to follow it. Cats with
  nothing to do stroll the hallways and visit the rooms (snacking, sipping coffee, napping on the sofa or
  the cat tree, playing) and come back to their desk when they feel like it, or hurry back as soon as an
  assessment needs their module. During a run each cat follows its module live: typing while
  it runs, cheering on a pass, drooping on a failure. "Demo" animates a pretend run without testing anything.

Look and feel: the whole interface is pixel art in yellow, white and black (chunky borders, hard shadows,
segmented bars, pixel icons, a pixel Cooper). Light and dark mode: the app starts in the mode Windows uses
and can be switched from the sidebar. The choice is not saved.

The pixel font is [VT323](https://fonts.google.com/specimen/VT323), bundled in `assets/fonts` under the
SIL Open Font License (`assets/fonts/OFL-VT323.txt`). It is loaded by the app only; nothing is installed.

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
| Authentication & Authorization | code review | missing / invalid / expired / forged tokens, roles, other users' records |
| Database Connection Tester | connection strings, queries | live test needs a connection string |
| CRUD Lifecycle Tester | – | yes, and the test-environment confirmation |
| Business Workflow Tester | – | yes, and the test-environment confirmation |
| Data Consistency Tester | – | yes, plus the test database connection string |
| Custom Tests | your validated test files (in Docker) | your API checks from the API Client |
| Authorized Penetration Testing | exposure analysis | yes, and explicit authorization |
| Performance Testing | – | yes |

Modules that cannot run report **Not Tested** or **Inconclusive** with the reason; they never guess.

What the newer modules cover:

- **Automatic endpoint discovery** — routes from the framework adapter plus the running API's OpenAPI/Swagger
  description, shared by every module and by the API Client.
- **CRUD lifecycle** — valid payloads generated from the request schema; create, read back and compare,
  list, update and re-read, delete and confirm 404; invalid payloads (empty, missing required fields,
  wrong types, too long, malformed JSON) must be rejected with 4xx; unknown ids must return 404.
- **Business workflows** — Register → Login → Profile → Create → Read → Update → Delete → Logout, passing the
  token and record id from step to step; later steps are reported as blocked when an earlier one fails.
- **Authentication and authorization** — missing, invalid, expired (optional token) and forged tokens;
  administrative routes with a second low-privilege account; access to another user's records (IDOR).
- **Database consistency** — after each API create / update / delete, a read-only query confirms the row
  exists with the sent values, holds the new value, and is gone (or soft-deleted); foreign keys are scanned
  for orphaned rows.
- **Performance and stress** — response time, throughput, error rate and concurrent users.
- **Intelligent error diagnosis** — every failed check shows the affected endpoint, the failed assertion
  (expected and actual), likely causes and what to check next (Results → Passed and failed checks, the API
  Client's Diagnosis tab, and the report).

## Safety model

- The selected project is never modified; work happens on a disposable copy.
- Project code is executed **only** inside a Docker container with no network, all capabilities dropped,
  a read-only root filesystem, CPU / memory / PID limits and a timeout. Without Docker, tests are not run.
- Host tools (git, docker, node `--check`, php `-l`) start with a scrubbed environment.
- Penetration probes need an explicit authorization tick and a confirmation, and are non-destructive.
- Database tests are read-only (`SELECT 1` in a rolled-back transaction). Connection strings found in a
  project are validated for format only and are never connected to automatically.
- Write tests (CRUD, workflows, data consistency, IDOR) only run after you confirm the target is a test
  environment. They change only records COOPER QA created in that run, mark them with `cooperqa-…`, and
  delete them again afterwards; the database session they use stays read-only.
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
tools/             make_icons.py regenerates the pixel logo, app icon and checkbox tick
```

The mascot, logo, icons and cat-worker sprites are all drawn in code (`ui/mascot.py`, `ui/icons.py`,
`ui/sprites.py`), rendered on a small pixel grid and enlarged without smoothing (`ui/pixel.py`). After
changing Cooper's artwork, run `python tools/make_icons.py` to refresh `assets/logo.png`, `assets/icon.png`,
`assets/icon.ico` and `assets/check.png`.

When building the .exe with PyInstaller, include the assets folder, for example
`--add-data "assets;assets"`, so the font and icons are bundled.
