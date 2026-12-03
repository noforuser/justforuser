@echo off
title justforuser - Cross-Stack ^& AST Analyzer
cd /d "%~dp0"
echo ========================================================
echo   Starting justforuser server...
echo   URL: http://127.0.0.1:8765
echo   Close this window or press Ctrl+C to stop.
echo ========================================================
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:8765"
".\.venv\Scripts\jfu.exe" serve examples/demo-shop --port 8765
pause
