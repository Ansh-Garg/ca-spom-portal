@echo off
cd /d "%~dp0"
python "%~dp0push_to_github.py"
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
