@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
title DARK MEDIA ENGINE - Instalacao
cd /d "%~dp0"
color 0A
echo.
echo  ==========================================================
echo     D.A.R.K   M.E.D.I.A   E.N.G.I.N.E   -   INSTALACAO
echo  ==========================================================
echo.

REM ---------- 1. Python 3.11+ ----------
set "PY="
where py >nul 2>nul && (py -3.12 -c "1" >nul 2>nul && set "PY=py -3.12")
if not defined PY where py >nul 2>nul && (py -3.11 -c "1" >nul 2>nul && set "PY=py -3.11")
if not defined PY where py >nul 2>nul && (py -3.13 -c "1" >nul 2>nul && set "PY=py -3.13")
if not defined PY where python >nul 2>nul && (python -c "import sys; sys.exit(0 if sys.version_info>=(3,11) else 1)" >nul 2>nul && set "PY=python")
if not defined PY (
  echo  [ERRO] Python 3.11 ou superior nao encontrado.
  echo         Tentando instalar com o winget...
  winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
  echo.
  echo  Feche esta janela e rode INSTALAR.bat de novo.
  echo  Se o winget nao existir, baixe em https://www.python.org/downloads/ e marque "Add python.exe to PATH".
  pause
  exit /b 1
)
echo  [OK] Python: !PY!

REM ---------- 2. Ambiente virtual + dependencias ----------
if not exist ".venv\Scripts\python.exe" (
  echo  [..] Criando ambiente virtual .venv
  !PY! -m venv .venv || (echo  [ERRO] Falha ao criar .venv & pause & exit /b 1)
)
echo  [..] Instalando dependencias ^(pode levar alguns minutos na primeira vez^)
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (echo  [ERRO] Falha ao instalar dependencias. Verifique sua internet. & pause & exit /b 1)
echo  [OK] Dependencias instaladas

REM ---------- 3. FFmpeg ----------
set "HASFF="
if exist "tools\ffmpeg\bin\ffmpeg.exe" set "HASFF=1"
where ffmpeg >nul 2>nul && set "HASFF=1"
if not defined HASFF (
  echo  [..] FFmpeg nao encontrado. Baixando build oficial essentials ^(gyan.dev^)...
  if not exist tools mkdir tools
  powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$ErrorActionPreference='Stop'; $u='https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip'; $z='tools\ffmpeg.zip';" ^
    "Invoke-WebRequest -Uri $u -OutFile $z; Expand-Archive $z -DestinationPath tools\ffx -Force;" ^
    "$d=Get-ChildItem tools\ffx -Directory | Select-Object -First 1; if(Test-Path tools\ffmpeg){Remove-Item tools\ffmpeg -Recurse -Force};" ^
    "Move-Item $d.FullName tools\ffmpeg; Remove-Item tools\ffx -Recurse -Force; Remove-Item $z"
  if not exist "tools\ffmpeg\bin\ffmpeg.exe" (
    echo  [AVISO] Download automatico falhou. Tentando winget...
    winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
  )
)
if exist "tools\ffmpeg\bin\ffmpeg.exe" (echo  [OK] FFmpeg em tools\ffmpeg) else (where ffmpeg >nul 2>nul && echo  [OK] FFmpeg no PATH || echo  [ERRO] Instale o FFmpeg manualmente e coloque em tools\ffmpeg\bin)

REM ---------- 4. Configuracao ----------
if not exist ".env" (
  ".venv\Scripts\python.exe" -c "import sys; sys.path.insert(0,'.'); import backend.core.config" && echo  [OK] Arquivo .env criado com chaves de seguranca
)
".venv\Scripts\python.exe" -c "import sys; sys.path.insert(0,'.'); from backend.database.db import init_db; init_db(); print('  [OK] Banco de dados pronto')"

REM ---------- 5. Atalho na area de trabalho ----------
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Dark Media Engine.lnk'); $s.TargetPath='%~dp0START_DARK_ENGINE.bat'; $s.WorkingDirectory='%~dp0'; $s.Save()" >nul 2>nul && echo  [OK] Atalho criado na area de trabalho

echo.
echo  ==========================================================
echo   Instalacao concluida. Use START_DARK_ENGINE.bat para abrir.
echo  ==========================================================
pause
