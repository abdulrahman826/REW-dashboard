# If something goes wrong with RINAAZ - one page

**First: your data is not lost when the program stops or crashes.** All of it is in one file on this computer
(`C:\Users\<your name>\AppData\Local\rew-dashboard\data\rinaaz.db`). Every save is written completely or not at all, so a
crash cannot leave a half-saved order or payment.

## The page does not open

1. Open **PowerShell** in the program folder (the one you installed from) and run:
   `powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\status.ps1`
2. If it says the process is **not running**, start it:
   `powershell -NoProfile -ExecutionPolicy Bypass -File ops\windows\start.ps1`
   Then open <http://127.0.0.1:8000/> again. (If the start-at-login task is installed, logging out and in does the same.)
3. If it still does not start, run `ops\windows\diagnose.ps1`. It writes a report with all passwords and secrets removed
   (in `...\rew-dashboard\logs\`). Send that file to whoever looks after the program.

## The program starts but says the data is damaged, or you restored the wrong thing

1. Stop the program: `ops\windows\stop.ps1`.
2. Look at the newest backup: open `...\rew-dashboard\backups` (the files are named `rinaaz-DATE-TIME.db`).
3. Restore it: `ops\windows\restore.ps1 -Name rinaaz-DATE-TIME.db` (it asks you to confirm, keeps a copy of what it replaces,
   and checks the backup before using it).
4. Start the program again. You lose only what was entered **after** that backup.

## You entered something wrong

You do not need a backup for that. Open the entry and use **Void** (or **Delete**, **Remove**, **Restore expense**).
It stays in the history with who did it and why, and every total corrects itself. Only the owner can void or delete;
a worker can correct an entry with **Edit**, or ask the owner.

## Keep it safe (once a week, two minutes)

- Open **Backups**: the **Safety check** at the top must say **ALL GOOD**. If it says *needs attention*, read the lines in
  colour - they tell you exactly what to fix (no recent backup, no second copy, little disk space ...).
- Plug in the USB drive that holds the second copy and check the newest backup file is there.
- A backup on the same disk does **not** protect against the disk failing or the PC being stolen. The USB copy does.

## Never

- Never delete or move the `rew-dashboard` folder, or put it inside OneDrive.
- Never copy `rinaaz.db` by hand while the program runs: use **Back up now**.
- Never share the file `config\rinaaz.env` (it holds the secret).
