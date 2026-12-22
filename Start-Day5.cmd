@echo off
setlocal
pushd "%~dp0" || exit /b 1
py -3.12 -c "import sys" >nul 2>&1
if errorlevel 1 (
    python prepare.py --web
) else (
    py -3.12 prepare.py --web
)
if errorlevel 1 (
    echo Day 5 could not start. Check Python 3.12 and the error above.
    pause
)
popd
