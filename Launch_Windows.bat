@echo off
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
    python shift_corpus_dual_gui.py
) else (
    py -3 shift_corpus_dual_gui.py
)
if errorlevel 1 pause
