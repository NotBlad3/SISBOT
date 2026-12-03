@echo off
REM Prueba el chatbot que tienes corriendo (servidor.py) con el golden dataset.
REM Antes: inicia servidor.py en otra ventana.
cd /d "%~dp0"
if not exist pruebas\resultados mkdir pruebas\resultados
set LOG=pruebas\resultados\log_pruebas_local.txt
echo INICIO %DATE% %TIME% > %LOG%
.\venv\Scripts\python.exe -m pip install -q pytest >> %LOG% 2>&1
.\venv\Scripts\python.exe -m pytest pruebas -q -rA --tb=short -p no:cacheprovider >> %LOG% 2>&1
echo EXIT %ERRORLEVEL% >> %LOG%
echo FIN %DATE% %TIME% >> %LOG%
