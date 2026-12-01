@echo off
py -m PyInstaller --noconsole --onefile --name "AchieveForgeWatcher" manager/watcher.py
py -m PyInstaller --noconsole --onefile --name "AchieveForge" manager/main.py
echo Done! Updated .exe files are inside the dist folder.
pause