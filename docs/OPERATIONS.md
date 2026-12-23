# RINAAZ operations manual

For the person who looks after the PC that runs RINAAZ. Everything here was derived from the scripts in `ops\windows\`. Items marked **not verified here** could not be run in the development environment (they need Administrator rights, a real reboot, a second device or a printer); `docs/VERIFICATION.md` lists the manual check for each.

## 1. How it is laid out

One Windows PC runs the program and holds the data. Other devices only use a browser. Everything lives in one folder, by default `%LOCALAPPDATA%\rew-dashboard` (written `<home>` below):

| Folder | Content |
|---|---|
| `<home>\app` | the installed program (backend and built web pages), copied from the repository by the scripts |
| `<home>\app.previous` | the program before the last update (for roll-back) |
| `<home>\ops` | a copy of `ops\windows` (without the drills) that the **scheduled tasks run**; refreshed by `install.ps1`, `update.ps1`, `task-install.ps1` and `backup-task-install.ps1` |
| `<home>\venv` | the Python environment |
| `<home>\data\rinaaz.db` | **the database: all orders, payments, customers, users** |
| `<home>\backups` | verified backup copies, `rinaaz-YYYYMMDD-HHMMSS.db` (+ a small manifest) |
| `<home>\config\rinaaz.env` | settings including the secret; readable by your Windows user and SYSTEM only. Never copy, e-mail or commit it |
| `<home>\logs` | `server.log`, `backup.log`, `diagnose-*.txt` |
| `<home>\run` | `server.pid`, and `stopped.flag` after a deliberate stop |

The repository (this source folder) is only needed to install, update or rebuild: the scheduled tasks run the scripts in `<home>\ops`, not the repository, so the repository can be moved or deleted without stopping the server or the nightly backup (to refresh the copy after pulling new scripts, run `update.ps1`). The commands below can be run from the repository or from `<home>\ops` (except `install`, `update`, `build` and `deploy`, which need the repository). Commands below are shown as run from the repository folder. Every script is started like this (this form also works when script execution is disabled on the PC, and changes nothing permanently):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\<script>.ps1 [options]
```

Every script accepts `-HomeDir <folder>` to work on a different installation (used for trials); without it `%RINAAZ_HOME%` or `%LOCALAPPDATA%\rew-dashboard` is used. Scripts print `[ok]`, `[skip]`, `[info]`, `[WARN]` or `[FAIL]` and exit non-zero on failure.

## 2. Prerequisites

- Windows 10 or 11, a normal (not Administrator) Windows user that stays the same.
- **Python 3.12 or newer** on the PATH (python.org; tick "Add python.exe to PATH"). The installer finds it with `py -3.12` or `python`.
- **Node.js 20 or newer**, needed only to build the web pages (install and update), not to run the program. Internet access is needed for `npm ci` and `pip install` during install and update.
- Git, only to fetch the repository and updates.
- Do not install or run from inside OneDrive if you can avoid it (section 12). The data folder is already outside OneDrive; a database inside OneDrive can be corrupted by sync (`doctor` warns about it).

## 3. One-time setup

```powershell
git clone <address of the repository> C:\rinaaz
cd C:\rinaaz
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\install.ps1
```

`install.ps1` (safe to repeat; it never regenerates the secret or touches data): finds Python, creates the folders and the virtual environment, builds the web pages in a temporary folder (`build.ps1`), copies the backend and installs the Python packages (`deploy.ps1`), writes `config\rinaaz.env` with a newly generated 64-character secret (access restricted to you and SYSTEM), creates the database, and asks for the owner's user name and password (8 to 128 characters, typed twice). If an owner already exists the question is skipped.

Options: `-Port 8080` (default 8000), `-Lan` (listen on the shop network too, section 8), `-HomeDir D:\rinaaz-data`, `-NoOwner` (do not create the owner now), `-SkipBuild` (reuse an existing `frontend\dist` instead of building). For unattended installs `-OwnerName <name> -OwnerPassword <SecureString>` (a SecureString cannot be given on a `-File` command line: call the script from inside a PowerShell session or a `-Command` string). The questions are asked on the console; they cannot be answered by piping text into the script.

Check the result:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\start.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\status.ps1
```

Open `http://127.0.0.1:8000/` in a browser and log in as the owner. Then, in the app: Settings > Business (name, address and phone for printouts), Settings > Rates & density (default sheet cost and scrap price per kg; the assistant's orders use these), Settings > Users (add the assistant).

## 4. Starting, stopping, restarting, status

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\start.ps1     # hidden background process; waits until healthy
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\stop.ps1      # graceful (Ctrl+Break), forced after 10 s
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\restart.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\status.ps1    # exit 0 only when running and healthy
```

- Starting an already running, healthy server does nothing (`[skip] already running`). The window can be closed: the server keeps running. Add `-Foreground` to `start.ps1` to run it in the console and see its output; then Ctrl+C **or closing the window** stops it. `start.ps1` warns when no scheduled task would start the server again (section 5).
- `status.ps1` shows the process, health and schema version, the listening address, the URLs (this PC and, in LAN mode, the shop-network address), database size, age of the newest backup and the state of the two scheduled tasks.
- The server log is `<home>\logs\server.log`.
- `stop.ps1` also writes `<home>\run\stopped.flag` (see 5.2).

## 5. Starting automatically

### 5.1 Two choices

| | At log on (default) | At startup (elevated) |
|---|---|---|
| Command | `ops\windows\task-install.ps1` | `ops\windows\task-install.ps1 -AtStartup` |
| Needs Administrator | no | yes; asks for your Windows password (stored by Windows Task Scheduler, not by RINAAZ) |
| Server runs | from when you log on to Windows | from boot, even if nobody has logged on |
| Verified here | yes, with a temporary task started by `Start-ScheduledTask` and by its every-minute trigger | **not verified here** (registration refused without elevation; code path read only) |

Use "at log on" if the shop PC is normally logged in. Use "at startup" if the PC may restart (power cut) and nobody logs in. Install, as a normal user:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\task-install.ps1
```

or, in an Administrator PowerShell, for start-up:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\task-install.ps1 -AtStartup
```

`-DryRun` prints exactly what would be registered and changes nothing. Remove with `ops\windows\task-uninstall.ps1`. Start it now with `Start-ScheduledTask -TaskName 'RINAAZ Server'` (or `start.ps1`).

### 5.2 The watchdog and `stopped.flag`

The task "RINAAZ Server" has two triggers: at log on (or startup) and **once every minute, forever**. The second one is the watchdog: Windows Task Scheduler's own "restart on failure" setting does not fire when the program exits with an error code (shown by the crash drill), so every minute the task is started again. While the server runs, the extra start is ignored (one instance only); if the server has crashed or was killed, it is running again within about a minute (measured: 55 s).

So that a deliberate stop is respected, `stop.ps1` writes `run\stopped.flag`. The scheduled start sees the flag and does nothing (`[skip] stopped on purpose`). Any normal `start.ps1` (or `restart.ps1`) removes the flag. A flag older than the last boot is ignored, so after a power cut or reboot the server starts by itself again. Consequence: if you ran `stop.ps1` and want the server back, run `start.ps1`; the watchdog will not do it.

## 6. Backups

- **Nightly**: register once, as the normal user, `powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\backup-task-install.ps1` (daily 22:00; `-At 20:30` changes the time, `-DryRun` previews). If the PC was off at 22:00, the backup runs when it is next available. It works while the server runs.
- **On demand**: Backups page in the app (owner) > Back up now, or `powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\backup.ps1`.
- Each backup is a consistent copy made through SQLite, then verified (integrity check, checksum, schema version). `backup.ps1` writes `logs\backup.log` and exits non-zero if anything failed.
- **Retention** (`prune`, run after every `backup.ps1`): the newest backup is always kept, plus the **newest backup of each of the last 30 days** and the **newest of each of the last 12 months**. So two backups on the same day replace each other: only the later one stays (the update script's safety backup therefore replaces the earlier backup of that day). `pre-restore-*` files are never deleted automatically.
- **Second copy (for example a USB drive)**: open `<home>\config\rinaaz.env` in Notepad, add a line `RINAAZ_BACKUP_COPY_DIR=E:\rinaaz-backups`, save, and run `restart.ps1`. Each backup is then also copied there; if the drive is missing, the backup still succeeds and the failed copy is reported (the app shows a message, `backup.log` records it). Keep a copy off the PC regularly: a backup on the same disk does not survive a disk failure or theft.
- **How to check**: `status.ps1` shows the age of the newest backup; the Backups page lists each backup with a verified mark; `python -m rinaaz.cli list-backups` (run as in section 11) lists them; `logs\backup.log` shows each run. A healthy shop has a backup less than a day old.
- **Practice** a restore on a trial installation (section 7 with `-HomeDir`) at least once.

## 7. Restoring a backup, step by step

Restoring replaces the whole database with an older copy: everything entered after that backup is lost from the live database (it is kept in the pre-restore copy). Restore is deliberately **offline only** (a live SQLite file cannot be swapped safely from a web request).

1. List the backups (newest first) and note the exact file name:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\restore.ps1
   ```

   With no `-Name` it prints the available backups and stops (exit 2). Each line: name, time (UTC), size, schema version, verified. The Backups page shows the same list.
2. Choose the backup. Normally the newest one before the problem happened.
3. Restore it:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\restore.ps1 -Name rinaaz-20261021-220000.db
   ```

   The script verifies the backup first (a damaged, newer-than-the-program or unsupported-version backup is refused and nothing changes), then asks you to type `RESTORE` (`-Yes` skips the question), stops the server and restores in **stages** (below), then starts the server again. A backup made by an **older** program version (for example schema 3) is accepted: it is upgraded on a temporary copy, never in place.
4. Verify: the script ends with `server is running again on the restored data`; open the app, log in, check the newest order, the dues and the dashboard. `status.ps1` should be healthy.
5. If it was the wrong backup or you want the discarded data: run `restore.ps1 -Name pre-restore-<time>.db` the same way (the file name was printed at the end of step 3, and is listed by `list-backups`).

If the restore fails, the old database is untouched and the script starts the server on it again. If the server does not come up afterwards, run `diagnose.ps1` (section 13) and keep the pre-restore file.

### Staged restore and upgrade (what happens inside, in order)

The live database is **never restored over and migrated afterwards**. The same nine steps serve `restore` and `migrate --yes`:

1. Verify the source backup (manifest, SHA-256, integrity check, schema version known and not newer than the program). The application must be stopped (an exclusive-lock probe refuses otherwise).
2. Copy it to a temporary database in a `.staging-<time>` folder beside the live file (same drive, so the final rename is atomic).
3. Verify the copy (integrity, foreign keys, schema version).
4. Run the ordered migration steps on the copy, each in one transaction.
5. Validate: every existing table has the same row count, and the legacy totals (billed, collected, outstanding, credit, margin, scrap sold, audit rows) are identical; a backup made by this program version must also match the counts and totals recorded in its manifest. Any difference stops everything.
6. Preserve the current live database as a verified `pre-restore-<time>.db` (made through SQLite's backup API, so changes still in the write-ahead log are included), then fold the write-ahead log into the main file.
7. Move the live `rinaaz.db`, `-wal` and `-shm` together into a kept `replaced-<time>` folder beside the database (never deleted automatically), then rename the staged file into place. No old `-wal`/`-shm` is ever left next to the new file.
8. Confirm the placed file (hash equals the staged file, integrity check, schema version). If this fails, the replaced files are moved back automatically.
9. Rollback is always available: `restore.ps1 -Name <pre-restore-file>` (the same procedure) or moving the files in `replaced-<time>` back by hand. Data entered after the replacement is lost on rollback unless exported first.

Steps 1-5 never touch the live file. Not yet covered: the payment-history reconstruction check of the specification (C.4) belongs to the phase that creates payment adjustments.

`replaced-<time>` folders and `pre-restore-*` files take disk space; delete old ones yourself once the new database has proved itself.

## 8. Using it from other devices in the shop (LAN)

1. Install or re-configure in LAN mode: `powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\install.ps1 -Lan` (on an existing installation this only changes the listening address in `rinaaz.env`; the secret and data are kept), then `restart.ps1`. The server now listens on all addresses of the PC.
2. Set the shop network to **Private** (Settings > Network & internet > Wi-Fi or Ethernet > your network > Network profile type > Private). `firewall.ps1` refuses to continue while the only network is Public, because on a Public network Windows must not share anything.
3. In an **Administrator** PowerShell, open the rule:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\firewall.ps1
   ```

   It creates the inbound rule "RINAAZ Dashboard (LAN)": TCP on the server port, **Private profile only, local subnet only**. `-DryRun` prints the exact `New-NetFirewallRule` command and changes nothing (works without Administrator); `-Remove` deletes the rule. **Creating the rule is not verified here** (needs elevation; this PC's only network was Public).
4. Find the PC's address: `status.ps1` prints `shop network: http://192.168.x.y:8000/` (only for adapters on a Private/Domain network). `ipconfig` also shows it.
5. In the router, **reserve that address** for this PC (DHCP reservation / static lease, by its MAC address), otherwise the address can change and the second device's bookmark stops working.
6. On the second device (same Wi-Fi or cable network), open `http://<that address>:8000/` and log in. **Not verified here** (no second device).

What not to do:
- **Never port-forward** the port in the router and never expose the app to the internet. There is no HTTPS and login throttling is not a defence against the whole internet.
- Do not open the firewall for the Public profile, and do not turn LAN mode on at a network you do not control (cafe, hotel).
- Do not run it on guest Wi-Fi shared with customers.

The first time Windows sees the program listen on the network it may show an "allow python.exe" prompt that creates a broader rule than `firewall.ps1`: choose **Cancel** (deny) and use `firewall.ps1` instead.

Plain HTTP on a private LAN: passwords and session cookies cross the shop network unencrypted. This is acceptable only if everybody on that network is trusted: the router has a strong Wi-Fi password (WPA2/WPA3), no guest devices share the network, and the rule is limited to the local subnet. If that is not the case: keep loopback-only mode and use the PC itself; or put a reverse proxy with a certificate (for example Caddy with an internal CA) in front of the app; or use a private VPN such as Tailscale (the app then still listens on the LAN address; keep the firewall rule restricted). These alternatives are options, not set up here.

Back to PC-only mode: open `<home>\config\rinaaz.env` in Notepad, set `RINAAZ_HOST=127.0.0.1`, save, run `restart.ps1` (verified: the listener is then on 127.0.0.1 only), and run `firewall.ps1 -Remove` as Administrator (not verified here). (`install.ps1 -Lan:$false` only works when called from inside PowerShell, not through `powershell -File`.)

## 9. Updating

From the repository folder:

```powershell
git pull
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\update.ps1
```

**With an icon.** Run this once; it puts **Update RINAAZ** on the desktop. A double-click asks first, downloads the newest version of the default branch from GitHub and runs that version's `update.ps1`. It needs the internet and Node.js, but not Git or this folder. Whoever can push to that GitHub repository decides what runs on the PC: protect the account with two-factor sign-in.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\update-online.ps1 -MakeIcon
```

`update.ps1`: (1) takes a safety backup (aborts if that fails), (2) keeps the running program as `app.previous\`, (3) builds the new web pages while the old server still runs (a failed build changes nothing), (4) stops the server, (5) copies the new backend and installs packages, (6) upgrades the database if the new program needs a newer schema (`migrate --yes`: its own verified backup first, then the staged procedure above), (7) starts it and checks health. `-SkipBuild` keeps the web pages that are already installed: use it only when nothing under `frontend\` changed.

**Roll-back is automatic**: if the new version does not come up healthy, `app\` is replaced by `app.previous\`, the server is started again, and the script reports failure with the version that is running. Python packages are not rolled back (they are pinned in `requirements.txt`). If even the old version fails, restore the safety backup (the newest file in `backups`) as in section 7. To go back to an older release deliberately: `git checkout <older commit>` then run `update.ps1`. A schema change makes the app refuse to start on an older database (see the troubleshooting table) until `migrate --yes` has upgraded it; `update.ps1` does that for you and always takes a backup first. If the upgrade succeeds but the new program then fails to start, the roll-back also puts the pre-upgrade database back (the old program only reads the old schema). Schema 4 adds the `schema_migrations` table and changes no data; schema 5 (order lifecycle and payment history) adds columns and tables, five payment modes (only if absent) and a history for every payment rebuilt from the audit log, and changes no existing figure: orders already recorded become `legacy`, payments `part`; `migrate --dry-run` prints how many payments had no complete audit history; schema 6 (suppliers, expenses, workers and salaries, owner drawings) only ADDS tables, indexes and triggers and seeds the 19 expense categories: no existing row or figure changes, so `migrate --dry-run` shows every old table with the same row count; schemas 7 to 9 (inventory and the stock ledger, shortages and closeouts, receipts and recurring expenses) likewise only ADD tables, columns with defaults (`materials.kind`, `materials.active`), indexes and triggers: every existing row and report figure is unchanged and `migrate --dry-run` shows each old table with the same row count; receipts are stored inside the database, so a backup is the only thing to copy; schema 10 only adds three columns to estimates (a removed estimate keeps who removed it and why); backups made at schema 2 to 9 are still restorable by the new program (they are upgraded on a temporary copy). From this version the program also makes a backup in the background after the day's changes when the newest is over 4 hours old (the Backups page shows a Safety check); `docs/IF_SOMETHING_GOES_WRONG.md` is the one-page guide to print.

## 10. Uninstalling

`ops\windows\uninstall.ps1` stops the server, removes both scheduled tasks and the firewall rule (the last needs Administrator), and deletes `app`, `app.previous`, `venv`, `run`, `ops`, but **keeps** data, backups, logs and config. `uninstall.ps1 -PurgeData` also deletes the database and all backups, and only after you type `DELETE ALL DATA`.

## 11. Command line, configuration and passwords

The command-line tool runs against an installed copy. In PowerShell:

```powershell
$h = "$env:LOCALAPPDATA\rew-dashboard"
$env:RINAAZ_ENV_FILE = "$h\config\rinaaz.env"
cd "$h\app\backend"
& "$h\venv\Scripts\python.exe" -m rinaaz.cli doctor          # checks the installation; never prints the secret
& "$h\venv\Scripts\python.exe" -m rinaaz.cli list-backups
```

Other commands: `init-db`, `health-url`, `backup`, `verify-backup <name>`, `prune`, `restore <name> --yes` (offline), `migrate --dry-run` (migrates a disposable copy and prints row counts and totals before and after; never changes the live file), `migrate --yes` (offline staged upgrade), `create-user <name> owner|assistant [--password-stdin]` (asks for the password if `--password-stdin` is not given).

Settings come from `config\rinaaz.env` (`KEY=VALUE` lines). Do not edit casually; restart after changes:

| Variable | Meaning | Default |
|---|---|---|
| `RINAAZ_DB` | `sqlite:///C:/.../rinaaz.db` | set by install |
| `RINAAZ_SECRET` | signs session cookies, at least 32 characters; changing it only signs everybody out | generated |
| `RINAAZ_SESSION_HOURS` | absolute session length | 12 |
| `RINAAZ_HTTPS` | `1` only behind an HTTPS proxy (docs/VPS.md): the login cookie is then never sent over plain http, so logging in at an `http://` address stops working | 0 |
| `RINAAZ_BACKUP_DIR` / `RINAAZ_BACKUP_COPY_DIR` | backup folder / optional second copy folder | `<home>\backups` / none |
| `RINAAZ_LOG_DIR` | logs | `<home>\logs` |
| `RINAAZ_FRONTEND_DIST` | built web pages | `<home>\app\frontend\dist` |
| `RINAAZ_HOST` / `RINAAZ_PORT` | `127.0.0.1` (this PC) or `0.0.0.0` (LAN) / port | `127.0.0.1` / 8000 |

### Adding the assistant, resetting passwords

- In the app (owner): Settings > Users. **Add assistant** (user name, temporary password of 8 or more characters; tell them to change it under Account). **Reset password** on any user row; **Deactivate** removes access (you cannot deactivate yourself or the last active owner). Resetting or deactivating signs that user out everywhere.
- A user changes their own password under Account.
- Only an assistant can be added in the app. Another owner can be added with `create-user <name> owner` (above).

### Changing the default rates and density

Settings > Rates & density (owner): density (8.2 by default), default sheet cost per kg and default scrap price per kg. The assistant's orders and estimates use the defaults and are flagged "rates to review" for the owner. A changed density applies to orders created afterwards; existing orders keep the density they were saved with. The owner can also add thickness values and payment modes under Settings.

## 12. Moving the repository out of OneDrive

The repository may sit under `C:\Users\...\OneDrive\Desktop` while it is being developed. For running it that is a bad place: OneDrive syncs thousands of small files (`node_modules`, build output, git objects), slows every command, and can lock or conflict with files. The running installation already lives outside OneDrive (`%LOCALAPPDATA%`), and `build.ps1` builds from a copy in `%TEMP%`. To move the source:

1. The installation does not depend on the repository folder: the scheduled tasks run the copy of the scripts in `<home>\ops`. Moving the repository therefore does not break the server task or the nightly backup.
2. Copy or `git clone` into a normal folder, for example `C:\rinaaz`, and use that from now on.
3. From the new folder run `update.ps1` once (it refreshes `<home>\ops` and the program from the new folder and checks that the server is healthy).
4. After checking `status.ps1`, delete the old OneDrive copy.

For development only: this repository keeps `frontend\node_modules` out of OneDrive by making it a junction to a folder outside it: `cmd /c mklink /J frontend\node_modules C:\Users\<you>\.rew-build\frontend-node_modules`. This is not needed for running or installing.

## 13. Troubleshooting

First run `powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\status.ps1`, then look at `<home>\logs\server.log`. `diagnose.ps1` writes `logs\diagnose-<time>.txt` (versions, health, listener, tasks, firewall rule, doctor output, recent log lines, disk space) with secrets redacted; send that to whoever supports you.

| Symptom | Cause and fix |
|---|---|
| `start.ps1`: "port 8000 is already used by ..." | Another program holds the port (or an old server). Close it, or install with another port: `install.ps1 -Port 8001`, then `restart.ps1`. `Get-NetTCPConnection -LocalPort 8000` shows the owner. |
| Server starts but health fails / "did not become healthy" | Read the last log lines `start.ps1` prints. Typical: schema mismatch (below), broken `rinaaz.env` (a one-line message names the missing variable), database folder missing. Run `cli doctor` (section 11). |
| Cannot log in ("wrong username or password") | Check the user name and caps lock. Passwords are case-sensitive. The owner can reset an assistant's password; for the owner see "forgot owner password". A deactivated user cannot log in. |
| Login says too many attempts (HTTP 429) | 5 wrong passwords per user name and address within 10 minutes lock that user from that device. Wait 10 minutes, or restart the server (the counter lives in memory). |
| Second device cannot connect | In order: is the server in LAN mode (`status.ps1` shows `0.0.0.0`)? Did you restart after `install.ps1 -Lan`? Is the network profile Private? Does the firewall rule exist (`Get-NetFirewallRule -DisplayName 'RINAAZ Dashboard (LAN)'`)? Is the address the current one (router reservation)? Same network, not a guest Wi-Fi with client isolation? Try `http://<address>:8000/api/health` on the second device. **Not verified here.** |
| Blank page or "Frontend not built" | The web pages are missing or stale: run `build.ps1` then `restart.ps1` (or `update.ps1`). Hard-refresh the browser (Ctrl+F5). A "Frontend not built" page means `app\frontend\dist\index.html` is missing. |
| Backup failed | `logs\backup.log` has the reason. Common: disk full, backup folder not writable, second-copy folder (USB) missing (the main backup is still made). `cli doctor` checks the folder. Fix and run `backup.ps1` again. |
| "database is locked" / restore says "database is in use" | Something else has the database open. For restore: run `stop.ps1` first and make sure no other program (a DB viewer, an old server, an antivirus scan) opens the file. Short-lived locks during a heavy save clear by themselves; retry. |
| Server refuses to start: schema version mismatch | The database was written by a different program version. Do not delete it. If the message says the database must be upgraded, stop the application and run `migrate --dry-run` then `migrate --yes` (or `update.ps1`). Otherwise restore a backup with a supported schema (`list-backups` shows the schema number) or update/roll back the program to the matching version (section 9). The app deliberately does not migrate silently at startup. |
| Forgot owner password | Stop the server (`stop.ps1`). There is no "reset" command, so create a second owner: set `$h`, `$env:RINAAZ_ENV_FILE` and `cd` as in section 11, then `& "$h\venv\Scripts\python.exe" -m rinaaz.cli create-user ownerreset owner` (asks for a password). Run `start.ps1`, log in as `ownerreset`, go to Settings > Users, **Reset password** for your real owner account, log out, log in as the real owner, then **Deactivate** `ownerreset`. Everything is in the audit log. |
| Scheduled task not running | `Get-ScheduledTask -TaskName 'RINAAZ Server' | Get-ScheduledTaskInfo` shows the last result. An at-log-on task only runs while that user is logged on. If you ran `stop.ps1`, the task intentionally does nothing until `start.ps1` (5.2). If the tasks were registered by an older version of these scripts (they pointed into the repository), run `task-install.ps1` and `backup-task-install.ps1` once to re-register them against `<home>\ops`. |
| `install.ps1`/`build.ps1` fails | "Python 3.12 not found": install it with "Add to PATH". "Node.js 20 or newer is required": install the LTS version. `npm ci failed` / `pip install failed`: no internet or a proxy; retry. The messages from npm/pip are printed above the `[FAIL]` line. |
| Scripts refuse to run ("running scripts is disabled") | Always start them with `powershell -NoProfile -ExecutionPolicy Bypass -File ...` as shown. |
| Printout looks wrong | Use the browser print dialog: untick "Headers and footers", choose "Save as PDF" to check the layout without paper. A physical printer is **not verified here**. |

## 14. Security notes

- **What is exposed**: by default only this PC (`127.0.0.1`). In LAN mode, port 8000 on the shop network, Private profile and local subnet only. Nothing else listens. Never forward it through the router.
- **Accounts**: two roles. Owner-only data (profit, margin, cost, rates, scrap value, audit, exports, backups, settings) is blocked by the server for the assistant, not merely hidden. Passwords are stored as scrypt hashes; the API never returns them. Login is throttled (5 failures per 10 minutes per user name and address, and 30 per address whatever the name; an IPv6 /64 network counts as one address).
- **Sessions**: signed cookie, absolute 12-hour life (`RINAAZ_SESSION_HOURS`); the cookie cannot be revoked individually, but a password reset or deactivation ends all of that user's sessions. Log out on shared devices. Logging out does not revoke a copy of the cookie that someone has already taken: to end every session of a user, change that user's password (Settings > Users > Reset password, or Account for yourself).
- **Secret**: in `config\rinaaz.env`, readable by your Windows user and SYSTEM only. Anyone with the file can forge sessions. Do not copy it into backups of other systems, chat or git (`*.env` is git-ignored). Changing it just signs everyone out.
- **HTTPS**: none on a shop PC (an internet server has it: `docs/VPS.md`), see section 8 for why plain HTTP on a trusted private LAN is acceptable here and the options when it is not.
- **Data**: the database and backups are not encrypted. Protect the PC (Windows login, disk encryption such as BitLocker is recommended) and any USB copy.
- Responses carry `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin` and `Cache-Control: no-store` for API calls. The interactive API docs are disabled.
- Keep Windows, Python and the repository updated; packages are pinned in `backend\requirements.txt` and `frontend\package-lock.json`.
