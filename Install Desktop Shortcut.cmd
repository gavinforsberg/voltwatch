@echo off
setlocal
cd /d "%~dp0" || goto failed
for %%P in (python3 python py) do (
    call :probe %%P
    if not errorlevel 1 goto start
)
echo Could not run Python 3.11 or newer with python3, python, or py -3.
echo In the PowerShell window where python3 works, run: python3 .\start.py --install-desktop
goto failed

:probe
set "runner=%1"
if "%1"=="py" set "runner=py -3"
%runner% -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
exit /b %errorlevel%

:start
%runner% start.py --install-desktop
if not errorlevel 1 exit /b 0

:failed
pause
exit /b 1
