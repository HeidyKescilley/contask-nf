@echo off
setlocal
title Contask NF - demonstracao
cd /d "%~dp0"
set "DEMOS_PORTA=8797"
set "DEMOS_DIR=%TEMP%\contask-ver-cliente"
set "URL=http://127.0.0.1:%DEMOS_PORTA%/demo"

call :pronto 1
if %errorlevel%==0 goto abrir
if not exist ".venv\Scripts\python.exe" goto erro
if not exist "frontend\dist\index.html" goto erro

echo Preparando as empresas ficticias (leva cerca de 1 minuto)...
if not exist "%DEMOS_DIR%" mkdir "%DEMOS_DIR%"
start "Contask NF - demonstracao (feche para encerrar)" /min cmd /c ".venv\Scripts\python.exe ferramentas\demos\instancia.py > "%DEMOS_DIR%\servidor.log" 2>&1"
call :pronto 180
if errorlevel 1 goto erro

:abrir
start "" "%URL%"
exit /b 0

:pronto
powershell -NoProfile -Command "for($i=0;$i -lt %1;$i++){try{Invoke-WebRequest -UseBasicParsing '%URL%' -TimeoutSec 2 | Out-Null; exit 0}catch{Start-Sleep -Seconds 1}}; exit 1"
exit /b %errorlevel%

:erro
echo.
echo A demonstracao nao abriu. Rode o iniciar.bat uma vez e tente de novo.
if exist "%DEMOS_DIR%\servidor.log" powershell -NoProfile -Command "Get-Content '%DEMOS_DIR%\servidor.log' -Tail 15"
pause
exit /b 1
