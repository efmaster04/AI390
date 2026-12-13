@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || goto failed
set "PYTHON_CMD=python"
if exist ".venv\Scripts\python.exe" (
    set "PYTHON_CMD=.venv\Scripts\python.exe"
) else (
    where py >nul 2>nul && set "PYTHON_CMD=py -3"
)
%PYTHON_CMD% -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul
if errorlevel 1 (
    echo Python 3.11 veya üstünü kurup yeniden açın.
    goto failed
)
%PYTHON_CMD% -m tools.demo %*
if not errorlevel 1 exit /b 0
:failed
pause
exit /b 1
