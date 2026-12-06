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
.venv\Scripts\python.exe -c "import googleapiclient, google_auth_oauthlib" >nul 2>&1 || .venv\Scripts\python.exe -m pip install -q google-api-python-client google-auth-oauthlib --disable-pip-version-check

echo Karaoke Studio aciliyor, tarayici birazdan acilacak...
echo Kapatmak icin uygulamadaki "Kapat" butonunu kullan.
start "" ".venv\Scripts\pythonw.exe" -m app.run
timeout /t 3 >nul
exit /b 0
