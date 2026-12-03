@echo off
title justforuser - Cross-Stack ^& AST Analyzer
cd /d "%~dp0"
echo ========================================================
echo   justforuser sunucusu baslatiliyor...
echo   Adres: http://127.0.0.1:8765
echo   Kapatmak icin bu pencereyi kapatabilirsiniz.
echo ========================================================
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:8765"
".\.venv\Scripts\jfu.exe" serve examples/demo-shop --port 8765
pause
