# EyeGuard Pro

Advanced eye-protection desktop tool for Windows. Forces healthy 20-20-20 breaks with a neon UI, animated eye exercises, analytics, Pomodoro mode and a tray icon.

## Features

- **System tray icon** — runs quietly in the background; click to open, right-click for menu (Take Break Now / Pause / Quit).
- **Daily analytics dashboard** — stat cards (today's breaks, completed, skipped, minutes rested) + 7-day stacked bar chart.
- **Eye exercise animation** — neon dot tracing a figure-8 lemniscate during each break (follow with eyes).
- **Break skip detection** — pressing `ESC` or the SKIP button is logged as a skipped break and shown in analytics.
- **Pomodoro mode** — 25 min work / 5 min break cycles instead of fixed interval.
- **Dark neon UI** — cyan/magenta on near-black, glow effects, custom-painted chart and icon.
- **Sound reminders** — short tones at break start and end (toggle in settings).
- **Performance mode** — disables animation and reduces redraws for ultra-low CPU usage.
- **Auto-start** — one click to add the app to Windows Startup.
- **SQLite logging** — every break is logged with timestamp, duration, completion flag, mode.

## Install

```powershell
pip install -r requirements.txt
```

## Run

```powershell
python eyeguard.py
```

To run silently without a console window:

```powershell
pythonw eyeguard.py
```

## Configuration

All settings are in the **Settings** tab of the app:

| Setting | Default | Notes |
|---|---|---|
| Break interval | 20 min | Ignored in Pomodoro mode |
| Break duration | 30 sec | |
| Pomodoro mode | off | 25 / 5 cycles |
| Performance mode | off | Disables animation |
| Sound reminders | on | Beeps at start/end |
| Eye exercise animation | on | Figure-8 dot |

## Files

- `eyeguard.py` — main application (single file)
- `eyeguard.db` — SQLite database, auto-created in app folder
- `requirements.txt` — Python dependencies

## Tray behavior

Closing the window **hides to tray** (does not quit). Use tray menu → Quit to fully exit.

## Notes on "Rust backend performance mode"

The shipped **Performance mode** is a pure-Python optimization (no animation, longer redraw intervals, minimal painting). For users wanting native speed, the timing & monitor-control routines are isolated in small functions (`minimize_all_windows`, `play_sound`, DB helpers) and can be replaced with a Rust implementation via `pyo3` without touching the UI layer. A Rust extension is **not** required for normal use — the Python build runs at well under 1% CPU in performance mode.

## Database schema

```sql
CREATE TABLE breaks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    start_time TEXT,
    duration  INTEGER,
    completed INTEGER DEFAULT 1,
    mode      TEXT DEFAULT 'normal'   -- normal | manual | pomodoro
);
```

## Platform

Windows 10 / 11. Uses `winsound` and `ctypes` Win32 calls for window minimization. Linux/macOS support would require replacing those two helpers.
