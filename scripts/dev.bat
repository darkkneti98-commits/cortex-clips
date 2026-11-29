@echo off
REM Modo desenvolvimento: backend + Vite com recarga automática (http://localhost:5173)
cd /d "%~dp0\.."
for /f "tokens=2 delims==" %%a in ('findstr /b DME_ACCESS_TOKEN .env') do set VITE_DME_TOKEN=%%a
start "DME backend" cmd /k ".venv\Scripts\python.exe backend\main.py"
cd frontend
call npm run dev
