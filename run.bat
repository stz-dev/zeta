@echo off
cd /d "%~dp0"
if "%1"=="" (start "" pythonw -m zeta) else (chcp 65001 >nul & python -m zeta %*)
