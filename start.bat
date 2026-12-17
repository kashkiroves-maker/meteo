@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    py -3.12 -m venv .venv || goto fail
)
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto fail
start "" http://127.0.0.1:5000
.venv\Scripts\python.exe app.py
pause
exit /b
:fail
echo Install Python 3.12 and try again.
pause
