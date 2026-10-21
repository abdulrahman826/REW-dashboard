# Operations and Deployment Plan (Plan 3)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax. Depends on Plan 2A (config, backup module, static serving) and Plan 2B (built frontend).

**Goal:** Run RINAAZ reliably on the shop PC (Windows 10/11): installed with one documented script, started automatically, reachable only from the private shop network, backed up every night with a tested restore, and recoverable after a crash or restart - with no Docker, no cloud, no extra services.

**Architecture:** One `uvicorn` process (FastAPI serving API + built frontend) launched by a hidden PowerShell wrapper. Windows Task Scheduler provides auto-start and restart-on-failure and the nightly backup. Everything mutable lives in `%LOCALAPPDATA%\rew-dashboard\` (override `RINAAZ_HOME`), which is not synced by OneDrive. Secrets live only in `config\rinaaz.env` with an ACL limited to the current user. Windows Firewall gets one rule scoped to the Private profile and the local subnet.

**Tech Stack:** PowerShell 5.1 (built into Windows), Python 3.12 venv, the Plan 2A CLI, Node 20+ only when (re)building the frontend.

## Global Constraints
- Runtime layout under `RINAAZ_HOME` (default `%LOCALAPPDATA%\rew-dashboard`): `app\` (copied release: `backend\`, `frontend\dist\`, `VERSION`), `venv\`, `data\rinaaz.db`, `backups\`, `logs\`, `config\rinaaz.env`, `run\server.pid`. The repository folder is never used as the runtime location (it lives in OneDrive).
- Defaults: bind `127.0.0.1:8000` until the owner runs the install with `-Lan`; LAN mode binds `0.0.0.0` **and** requires the firewall rule step. Nothing is ever port-forwarded or published.
- Secrets: generated at install (32 random bytes hex), written only to `config\rinaaz.env`; never printed, logged, committed, or passed on a command line. Passwords are read as secure input / stdin only. `.gitignore` already excludes `*.db`; add `*.env` and `ops/**/*.local.*`.
- Scripts are idempotent (safe to re-run), print one plain-language line per step (`[ok]`, `[skip]`, `[FAIL] reason + what to do`), use `$ErrorActionPreference='Stop'`, and exit non-zero on failure. They accept `-HomeDir` and `-Port` so drills can run in a temporary location without touching the real installation.
- Windows PowerShell 5.1 compatible syntax only (no `&&`, `??`, ternary).
- Backup rules: nightly at 22:00 with catch-up after a missed run, integrity-checked, retention 30 daily + 12 monthly, optional second copy folder (e.g. a USB drive) from `RINAAZ_BACKUP_COPY_DIR`. Restore is offline only (DECISIONS D-14).
- Nothing in this plan may be reported as verified unless the drill was actually run; elevated-only steps (firewall rule, "run at startup", real reboot, second LAN device) are marked **unverified** in `docs/VERIFICATION.md` if they could not be run.

## File Structure
```
ops/windows/
  common.ps1  install.ps1  build.ps1  deploy.ps1  start.ps1  stop.ps1  restart.ps1  status.ps1
  task-install.ps1  task-uninstall.ps1  backup.ps1  backup-task-install.ps1  restore.ps1
  firewall.ps1  update.ps1  uninstall.ps1  diagnose.ps1
  drills/ Test-Lifecycle.ps1  Test-BackupRestore.ps1  Test-CrashRecovery.ps1  Test-Lan.ps1
docs/ OPERATIONS.md  USER_GUIDE.md  VERIFICATION.md   (README.md at repo root)
backend/rinaaz/ cli.py (extended)  envfile.py
```

---

### Task 1: CLI additions and env-file loader
**Files:** `backend/rinaaz/envfile.py`, `backend/rinaaz/cli.py`, tests `backend/tests/test_cli_ops.py`, `test_envfile.py`.
**Interfaces:** `envfile.load(path) -> dict` (KEY=VALUE lines, `#` comments, quotes optional, no expansion; ignores blank lines; error with line number on malformed lines) and `envfile.apply(path, environ)` which does not override variables already set. CLI additions: `init-db` (create tables/seed, print schema version), `create-user USER ROLE --password-stdin` (reads one line from stdin; same rules as the API), `serve` (loads `RINAAZ_ENV_FILE` if set, builds config via `config.load_config`, configures logging, runs uvicorn with `host/port` from config, handles Ctrl-C/CTRL_BREAK gracefully, writes `run\server.pid` when `RINAAZ_PID_FILE` is set and removes it on exit), `doctor` (prints sanity checks - config found, db path outside OneDrive warning if the path contains `OneDrive`, schema version, backup dir writable, frontend dist present, last backup age - never prints secrets), `health-url` (prints the URL).
- [ ] Tests first (temp dirs only): env-file parsing cases and errors, no-override rule, `init-db` idempotent, `create-user --password-stdin` creates and rejects short/duplicate, `doctor` output contains the OneDrive warning for such a path and never contains the secret value, `serve` starts in a subprocess on a free port, `/api/health` answers, SIGTERM/CTRL_BREAK stops it and the pid file is removed. Commit "feat: CLI for installation and operations".

### Task 2: Install, build, deploy, start/stop/status scripts
**Files:** `ops/windows/{common,install,build,deploy,start,stop,restart,status}.ps1`, `ops/windows/drills/Test-Lifecycle.ps1`.
**Behaviour:**
- `common.ps1`: `Get-RinaazHome`, `Read-EnvFile`, `Test-Admin`, `Write-Step`, `Get-LanAddresses` (IPv4 of Up adapters on Private/Domain profiles), `Wait-Health -Url -TimeoutSec`, `Protect-File` (icacls: remove inheritance, grant only current user + SYSTEM).
- `install.ps1 [-HomeDir] [-Port 8000] [-Lan] [-NoOwner]`: checks Python >= 3.12 (`py -3.12`/`python`) and prints the install link if missing; creates the folders; creates `venv\` and installs `backend\requirements.txt`; runs `build.ps1` unless `frontend\dist` is already built and `-SkipBuild`; runs `deploy.ps1`; generates the secret and writes `config\rinaaz.env` (`RINAAZ_DB`, `RINAAZ_SECRET`, `RINAAZ_SESSION_HOURS=12`, `RINAAZ_BACKUP_DIR`, `RINAAZ_LOG_DIR`, `RINAAZ_FRONTEND_DIST`, `RINAAZ_HOST`, `RINAAZ_PORT`) with `Protect-File`; `init-db`; prompts for the owner username and password (secure string -> stdin) unless `-NoOwner`; prints next steps. Re-running never regenerates an existing secret or touches the database.
- `build.ps1`: robocopy `frontend\` (excluding `node_modules`, `dist`) to `%TEMP%\rinaaz-build\`, `npm ci`, `npm run build`, copy `dist\` to `$Home\app\frontend\dist\`. Requires Node 20+, explains clearly otherwise.
- `deploy.ps1`: robocopy `backend\` (excluding tests, caches, `*.db`) to `$Home\app\backend\`, write `VERSION` (git short hash or timestamp), `pip install -r` into the venv.
- `start.ps1 [-Foreground]`: loads the env file, refuses if a healthy instance is already running or the port is taken by another process, starts `venv\Scripts\python.exe -m rinaaz.cli serve` (hidden window by default) with stdout/stderr to `logs\server.log`, waits for `/api/health`, prints the local and (LAN mode) LAN URLs. `stop.ps1`: graceful stop via pid file (CTRL_BREAK / `Stop-Process` after 10 s), removes stale pid. `restart.ps1`. `status.ps1`: process, health, schema version, port listener, URLs, DB size, newest backup age, scheduled-task states; exit code 0 only when healthy.
- [ ] Drill `Test-Lifecycle.ps1 -HomeDir <temp> -Port <free>`: install with a scripted owner (stdin), start, assert health and login works with the real HTTP API, create an order through the API, stop, assert port closed and pid removed, start again and assert the order **persisted**, confirm the env file ACL has no entries besides the current user/SYSTEM, confirm the secret is not in any log, confirm install re-run is a no-op. Run it; fix failures. Commit "feat(ops): install, build, deploy and lifecycle scripts".

### Task 3: Scheduled tasks, backup, restore, firewall, update, uninstall, diagnose
**Files:** remaining scripts and the three other drills.
**Behaviour:**
- `task-install.ps1 [-AtStartup]`: registers "RINAAZ Server": trigger *At log on* of the current user (default, no elevation needed) or *At startup* with `-AtStartup` (elevated; asks for the Windows password via `Get-Credential` so it runs whether or not anyone is logged on); action `powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File start.ps1 -Foreground`; settings: restart on failure every 1 minute x 5, no execution time limit, `MultipleInstances IgnoreNew`, start when available, battery-friendly off. `task-uninstall.ps1` removes tasks.
- `backup.ps1`: loads env, runs `cli backup` then `cli prune`, copies to the optional second folder (done by the CLI), logs to `logs\backup.log`, non-zero exit on any failure. `backup-task-install.ps1`: daily 22:00 task "RINAAZ Backup" with *run as soon as possible after a missed start*.
- `restore.ps1 -Name <backup file> [-Yes]`: shows backup details (time, size, schema), asks for typed confirmation (`RESTORE`) unless `-Yes`, runs `stop.ps1`, `cli restore --yes`, verifies health after `start.ps1`, prints where the pre-restore safety copy is. Fails safe: if restore fails the previous database is untouched and the server is restarted on it.
- `firewall.ps1 [-Remove]` (elevated): rule "RINAAZ Dashboard (LAN)": inbound TCP on the configured port, Profile Private, RemoteAddress LocalSubnet, Allow; refuses to create it when the active network profile is Public and says how to change the profile; prints the LAN URLs.
- `update.ps1`: `backup.ps1`, `stop.ps1`, `deploy.ps1` (+ `build.ps1`), `start.ps1`, verifies health, and on failure restores the previous app folder copy (kept as `app.previous\`) and restarts, printing what happened. `uninstall.ps1 [-PurgeData]`: removes tasks/firewall rule/app/venv; **keeps** data, backups and config unless `-PurgeData` and a typed confirmation. `diagnose.ps1`: one text report (versions, paths, health JSON, listener, tasks, firewall rule, last 100 log lines with `SECRET=`-style values redacted, disk space) saved under `logs\` for sending to a maintainer.
- [ ] Drills (temp home, random port): `Test-BackupRestore.ps1` (create data via API, run `backup.ps1`, mutate/delete data through the API, `restore.ps1 -Yes`, assert the original data is back and the app answers; also assert a corrupted backup is refused and the live DB is untouched); `Test-CrashRecovery.ps1` (kill the server process hard, assert the task / `start.ps1` recovers within 2 minutes using the real Scheduled Task registered for the current user when permitted, otherwise run `start.ps1` and say so); `Test-Lan.ps1` (start in LAN mode, assert the listener is on `0.0.0.0`, request `/api/health` through the machine's own LAN IP, assert loopback-only mode refuses LAN IP connections; report firewall/second-device checks as skipped when not elevated or no second device). Run all; fix failures. Commit "feat(ops): tasks, backup, restore, firewall, update, diagnose".

### Task 4: Documentation
**Files:** `docs/OPERATIONS.md`, `docs/USER_GUIDE.md`, `README.md` (repo root).
**Content:** `OPERATIONS.md` - prerequisites; one-time Windows setup with exact commands (including how to allow script execution for the session: `powershell -ExecutionPolicy Bypass -File ...`); starting/stopping/restarting; auto-start options; LAN access (find the PC's address with `status.ps1`, reserve it in the router, URL for the second device, firewall rule, Private profile requirement, what *not* to do: no port forwarding); backups (what, where, nightly task, USB copy, how to check last backup); **restore procedure step by step** (list, choose, run `restore.ps1`, verify) and what the pre-restore copy is for; update procedure; moving the repository out of OneDrive (the build uses a temp copy, but development under OneDrive is slow); changing passwords/adding the assistant; troubleshooting table (port in use, health fails, cannot log in, locked out 429, second device cannot connect, blank page, backup failed, database locked, schema mismatch, forgot owner password - reset via CLI with the server stopped); security notes (what is exposed, session length, no HTTPS on LAN and why that is acceptable here and the options). `USER_GUIDE.md` - owner and assistant task guides with screenshots-free numbered steps. `README.md` - what it is, features, quick start, links.
- [ ] Every command in the docs is executed once in the drills or copied from a script that was run; anything not run is marked "not verified here". Commit "docs: operations manual, user guide and README".

### Task 5: Final verification record
**Files:** `docs/VERIFICATION.md`.
- [ ] Run and record (command, date, result): full backend suite, frontend typecheck/lint/unit tests/build, Playwright suite, all four drills, a fresh clone install into a temp `RINAAZ_HOME` using only the README instructions. List every item that could not be verified (elevated steps, real reboot, second LAN device, printing to a physical printer) with the reason and the exact manual check the owner should perform. Commit "docs: verification record".
