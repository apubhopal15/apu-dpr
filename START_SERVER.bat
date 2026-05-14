@echo off
title APU DPR SERVER - SPCL Bhopal
color 0A

echo.
echo ============================================================
echo   APU DPR DASHBOARD - SPCL BHOPAL
echo   MEP Work Sequence Tracker + BOQ + DPR
echo ============================================================
echo.
echo [1] Checking Node.js...
node --version > nul 2>&1
if errorlevel 1 (
    echo ERROR: Node.js not found. Please install from https://nodejs.org
    pause
    exit /b 1
)

echo [2] Checking dependencies...
if not exist "node_modules" (
    echo Installing packages - first time only...
    npm install
)

echo [3] Starting Server on http://localhost:3000 ...
echo.
echo ===================================================
echo   DASHBOARD READY - Opening in your browser...
echo ===================================================
echo.
echo   > Work Sequence : Track MEP stages
echo   > BOQ Master    : Upload and manage BOQ
echo   > DPR           : Daily Progress Report
echo   > JMR           : Joint Measurement Record
echo   > Photos        : Upload Site Photos
echo.
echo   Press CTRL+C to stop the server.
echo.

:: Open browser after 2 seconds
ping 127.0.0.1 -n 3 > nul
start "" "http://localhost:3000"

:: Start server
node server.js

echo.
echo Server stopped. Press any key to exit.
pause > nul
