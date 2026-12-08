@echo off
title CA Final SPOM 100 Marks Testing Portal
color 0A
echo =====================================================================
echo           CA FINAL SPOM TESTING ENGINE (SET A & SET B)
echo           Official ICAI Weightage ^& 100 Marks MCQ Simulator
echo =====================================================================
echo.
echo Starting Python backend server on port 8080...
echo Opening Web Portal in your default browser...
echo.

start "" "http://localhost:8080"

python server.py 8080

pause
