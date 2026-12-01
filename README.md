# AchieveForge

AchieveForge is a Windows desktop app for creating and tracking custom
achievements for PC games. It supports playtime and streaks, save-file
conditions, screenshots, achievement milestones, game events, system/input
conditions, and optional AND/OR compound conditions. The manager and watcher
are available as Python scripts or as standalone Windows executables.

## Requirements

- Windows 10 or later
- Python 3.10 or later

## Run from source

Open PowerShell in the project folder and run:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python manager\main.py
```

In AchieveForge, add a game folder and configure its achievements. Background
Auto-Detect is enabled by default; the manager starts the watcher daemon when
the app opens. You can turn it off using the control in the app header. The
watcher keeps a central backup of each game's configuration in the application's
local data folder and also attempts to sync `achievements.json` into the game
folder when permitted.

## Build Windows executables

With the dependencies installed, run the included build script from the project
folder:

```powershell
.\build_exe.bat
```

The script builds `AchieveForge.exe` and `AchieveForgeWatcher.exe` in `dist\`.
The generated `build\` and `dist\` folders are local build outputs and are
excluded from version control.

## Run tests

```powershell
Set-Location manager
python -m unittest discover
```

## Project layout

- `manager\main.py` — desktop achievement manager
- `manager\watcher.py` — game monitoring and achievement notifications
- `manager\test_main.py`, `manager\test_watcher.py` — automated tests
- `build_exe.bat` — PyInstaller build command for both executables

## License

AchieveForge is distributed under the MIT License. See [LICENSE](LICENSE).
