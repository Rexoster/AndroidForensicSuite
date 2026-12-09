@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "AFS_ROOT=%~dp0"
set "AFS_MODE=%~1"
if "%AFS_MODE%"=="setup" goto begin
if "%AFS_MODE%"=="app" goto begin
if "%AFS_MODE%"=="update" goto begin
if "%AFS_MODE%"=="diagnostic" goto begin
if "%AFS_MODE%"=="selftest" goto begin
if "%AFS_MODE%"=="tests" goto begin
echo Modo de arranque no valido.
goto failed
:begin
if not exist "%AFS_ROOT%startup_checked.py" (
    echo Faltan archivos. Descomprime el ZIP completo en una carpeta local.
    goto failed
)
echo Android Forensic Suite - inicio supervisado
echo Mantenga Norton activo. No restaure archivos bloqueados ni cree exclusiones.
call :find_python
if defined AFS_PY goto review
if not "%AFS_MODE%"=="setup" (
    echo Python no localizado. Ejecute Instalar.bat para preparar el entorno.
    goto failed
)
echo Python no localizado en las ubicaciones habituales.
echo Puede instalar Python 3.13 desde https://www.python.org/downloads/windows/
echo O usar el Administrador de paquetes de Windows oficial, de manera interactiva.
echo Esta accion instala Python solamente; no autoriza ni ejecuta AFS.
"%SystemRoot%\System32\choice.exe" /C SN /N /M "Desea instalar Python oficial con WinGet ahora? [S/N] "
if errorlevel 2 goto failed
if not errorlevel 1 goto failed
set "AFS_WINGET=%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe"
if not exist "%AFS_WINGET%" (
    echo WinGet no localizado. Instale Python desde python.org, con Tcl/Tk incluido.
    goto failed
)
echo Revise el editor y los avisos del instalador oficial. No ignore alertas.
pushd "%SystemRoot%\System32"
"%AFS_WINGET%" install --id Python.Python.3.13 --exact --source winget --interactive
set "AFS_RC=%ERRORLEVEL%"
popd
if not "%AFS_RC%"=="0" (
    echo WinGet finalizo con codigo %AFS_RC%.
    echo Consulte sus registros en LocalState\DiagOutputDir de Microsoft.DesktopAppInstaller.
    goto failed
)
call :find_python
if not defined AFS_PY (
    echo Python no localizado despues de instalar. Revise el instalador y vuelva a ejecutar Instalar.bat.
    goto failed
)
:review
echo Interprete localizado: "%AFS_PY%"
echo Localizar no verifica la autenticidad. Revise la firma de Python y el paquete AFS.
echo No continue si Norton mantiene una alerta o la revision independiente sigue pendiente.
"%SystemRoot%\System32\choice.exe" /C SN /N /M "Python y esta version de AFS fueron revisados y autorizados? [S/N] "
if errorlevel 2 goto failed
if not errorlevel 1 goto failed
if "%AFS_MODE%"=="selftest" goto review_tools
if "%AFS_MODE%"=="tests" goto review_tools
goto launch
:review_tools
echo Las pruebas pueden ejecutar dependencias externas.
"%SystemRoot%\System32\choice.exe" /C SN /N /M "Todas las dependencias han sido revisadas y autorizadas? [S/N] "
if errorlevel 2 goto failed
if not errorlevel 1 goto failed
:launch
pushd "%AFS_ROOT%"
"%AFS_PY%" -E "%AFS_ROOT%startup_checked.py" %AFS_MODE%
set "AFS_RC=%ERRORLEVEL%"
popd
if not "%AFS_RC%"=="0" (
    echo El arranque termino con codigo %AFS_RC%. Revise el mensaje y el registro indicado.
    goto failed
)
if "%AFS_MODE%"=="diagnostic" pause
if "%AFS_MODE%"=="selftest" pause
if "%AFS_MODE%"=="tests" pause
exit /b 0
:find_python
set "AFS_PY="
for %%V in (313 312 311 310 314) do if not defined AFS_PY if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" set "AFS_PY=%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
for %%V in (313 312 311 310 314) do if not defined AFS_PY if exist "%ProgramFiles%\Python%%V\python.exe" set "AFS_PY=%ProgramFiles%\Python%%V\python.exe"
exit /b 0
:failed
echo.
echo No se inicio el programa. La consola permanece abierta para revisar el resultado.
pause
exit /b 1
