@echo off
setlocal EnableExtensions DisableDelayedExpansion
if not exist "%~dp0Arranque_Windows.bat" (
    echo Descomprime el ZIP completo.
    pause
    exit /b 1
)
call "%~dp0Arranque_Windows.bat" diagnostic
exit /b %ERRORLEVEL%
