@echo off
rem Double-click to install Game Rumble; "Install.cmd -Uninstall" undoes it. Why a .cmd: Windows does not run a .ps1
rem on double-click, and this run of it must not depend on the script execution policy. [Claude Sonnet 5.6, 2026-12-23]
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\Install.ps1" %*
pause
