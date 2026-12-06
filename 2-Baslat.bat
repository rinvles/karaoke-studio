@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title Karaoke Studio
if not exist ".venv\Scripts\python.exe" (
  echo Once 1-Kurulum.bat dosyasini calistir.
  pause
  exit /b 1
)

rem winget ile kurulan ffmpeg / deno yeni pencere acilmadan PATH'te olmayabilir
set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%USERPROFILE%\.deno\bin;%PATH%"
for /d %%d in ("%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*") do for /d %%e in ("%%d\ffmpeg-*") do set "PATH=%%e\bin;%PATH%"
where ffmpeg >nul 2>&1
if errorlevel 1 (
  echo ffmpeg bulunamadi. 1-Kurulum.bat dosyasini tekrar calistir ya da bilgisayari yeniden baslat.
  pause
  exit /b 1
)

echo yt-dlp guncelleniyor - YouTube sik degistigi icin her acilista...
.venv\Scripts\python.exe -m pip install -U "yt-dlp[default]" -q --disable-pip-version-check

echo.
echo Karaoke Studio aciliyor: http://127.0.0.1:8765
echo Kapatmak icin bu pencereyi kapat.
echo.
start "" cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8765"
.venv\Scripts\python.exe -m uvicorn app.server:app --host 127.0.0.1 --port 8765
pause
