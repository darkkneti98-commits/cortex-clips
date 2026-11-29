@echo off
REM Recompila a interface (só necessário se você alterar frontend\src). Requer Node.js 18+.
cd /d "%~dp0\..\frontend"
where npm >nul 2>nul || (echo Instale o Node.js LTS em https://nodejs.org & pause & exit /b 1)
call npm install
call npm run build
echo Interface compilada em frontend\dist
pause
