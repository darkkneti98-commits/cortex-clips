@echo off
chcp 65001 >nul
title CORTEX CLIPS
cd /d "%~dp0"
color 0A
echo.
echo    C O R T E X   C L I P S   (modo desenvolvedor)
echo    ----------------------------------------
echo.

REM 1-2. Python + dependencias (instala se for a primeira vez)
if not exist ".venv\Scripts\python.exe" (
  echo  [!] Primeira execucao: rodando o instalador...
  call INSTALAR.bat
  if not exist ".venv\Scripts\python.exe" (echo  [ERRO] Instalacao incompleta. & pause & exit /b 1)
)
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, sqlalchemy, cv2, scenedetect, faster_whisper" >nul 2>nul
if errorlevel 1 (
  echo  [..] Dependencias faltando - reinstalando
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo  [ERRO] Falha nas dependencias & pause & exit /b 1)
)
echo  [OK] Python e dependencias

REM 3. FFmpeg
set "HASFF="
if exist "tools\ffmpeg\bin\ffmpeg.exe" set "HASFF=1"
where ffmpeg >nul 2>nul && set "HASFF=1"
if not defined HASFF (
  echo  [ERRO] FFmpeg nao encontrado. Rode INSTALAR.bat.
  pause
  exit /b 1
)
echo  [OK] FFmpeg

REM 4. Interface compilada
if not exist "frontend\dist\index.html" (
  echo  [ERRO] Interface nao encontrada em frontend\dist. Rode scripts\build_frontend.bat ^(requer Node.js^).
  pause
  exit /b 1
)

REM 5-7. Inicia o backend (serve a interface). O proprio app:
REM   - detecta se ja esta rodando e so abre o navegador;
REM   - escolhe outra porta se a do .env estiver ocupada (e salva no .env);
REM   - abre o navegador quando estiver pronto.
echo  [..] Iniciando servicos...
echo      Mantenha esta janela aberta. Feche-a para desligar o sistema.
echo.
".venv\Scripts\python.exe" backend\main.py
if errorlevel 1 (
  echo.
  echo  [ERRO] O servidor parou. Veja logs\cortex_clips.log
  pause
)
