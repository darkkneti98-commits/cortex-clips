@echo off
chcp 65001 >nul
title Cortex Clips
cd /d "%~dp0"
color 0A
echo.
echo    C O R T E X   C L I P S
echo    -----------------------
echo    Abrindo no navegador... Mantenha esta janela aberta.
echo    Para desligar o Cortex Clips, feche esta janela.
echo.
"%~dp0python\python.exe" "%~dp0backend\main.py"
if errorlevel 1 (
  echo.
  echo  [ERRO] O Cortex Clips parou. Veja o arquivo logs\cortex_clips.log
  echo         e peça ajuda em https://github.com/darkkneti98-commits/cortex-clips/issues
  pause
)
