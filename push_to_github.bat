@echo off
setlocal
cd /d "%~dp0"

set "PY_CMD="
where python >nul 2>nul && set "PY_CMD=python"
if not defined PY_CMD (
    where py >nul 2>nul && set "PY_CMD=py -3"
)
if not defined PY_CMD (
    echo [ERROR] Python 3 not found on PATH. Install Python 3 and retry.
    echo.
    echo ============================================================
    echo  RESULT: FAILED ^(Python not found^)
    echo ============================================================
    pause
    exit /b 1
)

%PY_CMD% "%~dp0push_to_github.py" %*
set "EXIT_CODE=%ERRORLEVEL%"

echo.
echo ============================================================
if "%EXIT_CODE%"=="0" (
    echo  RESULT: SUCCESSFUL - Updates pushed to GitHub!
) else (
    echo  RESULT: FAILED ^(exit code %EXIT_CODE%^) - See errors above.
)
echo ============================================================
echo.
pause
exit /b %EXIT_CODE%
