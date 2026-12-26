@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 (
    echo Failed to create the virtual environment. Install Python 3 and try again.
    pause
    exit /b 1
  )
)

".venv\Scripts\python.exe" -m pip install -r "backend\requirements.txt"
if errorlevel 1 (
  echo Dependency installation failed.
  pause
  exit /b 1
)

if not exist "backend\.env" (
  copy "backend\.env.example" "backend\.env" >nul
  if errorlevel 1 (
    echo Could not create backend\.env from backend\.env.example.
    pause
    exit /b 1
  )
)

echo Setup complete. Add your Groq API key to backend\.env, then run run.bat.
endlocal
