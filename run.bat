@echo off
rem Run telegram-api-monitor from a checkout (Windows).
rem   run.bat --demo          simulated demo, no token/network/deps
rem   run.bat --check URL     one real check, recorded to SQLite
rem   run.bat                 live Telegram bot (needs token + requirements)
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src;%PYTHONPATH%"
python -m telegram_api_monitor %*
exit /b %ERRORLEVEL%
