@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\activate.bat" (
  echo Virtual environment not found. Run setup.bat first.
  pause
  exit /b 1
)

start "Flex AI Backend" /min cmd /k "cd /d ""%~dp0backend"" && call ""%~dp0.venv\Scripts\activate.bat"" && python -m uvicorn main:app --host 127.0.0.1 --port 8000"
start "Flex AI Frontend" cmd /k "cd /d ""%~dp0frontend"" && call ""%~dp0.venv\Scripts\activate.bat"" && python -m http.server 5500 --bind 127.0.0.1"

timeout /t 2 /nobreak >nul
start "" "http://localhost:5500"
echo Flex AI is starting. Keep the backend and frontend windows open while using the app.
endlocal
