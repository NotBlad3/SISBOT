@echo off
REM Fase 1: descarga modelos para las pruebas (una sola vez, necesita internet).
cd /d "%~dp0"
if not exist pruebas\resultados mkdir pruebas\resultados
set LOG=pruebas\resultados\log_fase1_preparar.txt
echo INICIO %DATE% %TIME% > %LOG%
docker version >> %LOG% 2>&1
docker compose -f docker-compose.pruebas.yml --profile preparar build preparar >> %LOG% 2>&1
docker compose -f docker-compose.pruebas.yml --profile preparar run --rm preparar >> %LOG% 2>&1
echo EXIT %ERRORLEVEL% >> %LOG%
echo FIN %DATE% %TIME% >> %LOG%
