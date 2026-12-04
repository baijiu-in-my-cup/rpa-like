@echo off
echo Starting Chrome with CDP on port 9222...

start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="D:\human-ai-co-build-project\rpa-like\.chrome-profile" --no-first-run --start-maximized

echo Waiting for CDP endpoint...
timeout /t 3 /nobreak >nul
curl -s http://127.0.0.1:9222/json/version
echo.
echo Done. Chrome is running with profile: .chrome-profile
