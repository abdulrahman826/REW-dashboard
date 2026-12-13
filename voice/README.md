# JARVIS voice

Turns speech into text for JARVIS, on the same computer as the browser. Free, no account, nothing sent over the
internet once set up. It has no access to the database or to any password.

## Set up once

About 100 MB of Python packages and a 486 MB speech model (`Systran/faster-whisper-small`, MIT licence) are
downloaded. Python 3.12 is assumed. In PowerShell, from the dashboard's folder:

```powershell
python -m venv "$env:USERPROFILE\.venvs\jarvis-voice"
& "$env:USERPROFILE\.venvs\jarvis-voice\Scripts\python.exe" -m pip install -r voice\requirements.txt
& "$env:USERPROFILE\.venvs\jarvis-voice\Scripts\python.exe" -I -c "import os; from faster_whisper import download_model; download_model('small', output_dir=os.path.expanduser('~/.venvs/jarvis-voice/models/faster-whisper-small'))"
```

## Start it

```powershell
& "$env:USERPROFILE\.venvs\jarvis-voice\Scripts\python.exe" -I voice\server.py
```

Leave the window open, then open JARVIS in the dashboard: a **Speak** button and **Listen for "Hey Jarvis"**
appear. The dashboard must be opened as `http://127.0.0.1:8000` or `http://localhost:8000` on this computer; for
another address add `--origin <address>`. Browsers allow the microphone only on such local (or https) addresses.

## Using it

- **Speak**, talk, **Stop**.
- **I speak**: choosing English, or Hindi or Urdu, roughly halves the wait. "Either" works it out each time.
- Hands-free: start each sentence with "Hey Jarvis". Only "confirm" and "cancel" work without it, for half a minute
  after JARVIS asks.
- Nothing is saved until you confirm.

If a noisy room keeps it listening, raise `LOUD` in `frontend/src/jarvis/voice.ts`.

## Test

```powershell
& "$env:USERPROFILE\.venvs\jarvis-voice\Scripts\python.exe" voice\test_server.py
```
