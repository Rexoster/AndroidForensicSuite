@echo off
setlocal EnableExtensions DisableDelayedExpansion
if not exist "%~dp0Arranque_Windows.bat" (
    echo Descomprime todo el ZIP. Falta Arranque_Windows.bat.
    pause
    exit /b 1
)
call "%~dp0Arranque_Windows.bat" setup
exit /b %ERRORLEVEL%
