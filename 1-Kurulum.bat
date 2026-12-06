@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title Karaoke Studio - Kurulum
echo ==================================================
echo   Karaoke Studio kurulumu  -  yaklasik 10-20 dk
echo   Indirilecek toplam boyut: ~5 GB
echo ==================================================
echo.

rem ---------- 1) Python 3.11
set "PYEXE="
for /f "delims=" %%i in ('py -3.11 -c "import sys;print(sys.executable)" 2^>nul') do set "PYEXE=%%i"
if not defined PYEXE if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if defined PYEXE goto :py_ok
echo [1/6] Python 3.11 kuruluyor...
winget install -e --id Python.Python.3.11 --scope user --accept-package-agreements --accept-source-agreements
if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PYEXE (
  echo.
  echo Python kurulamadi. python.org adresinden Python 3.11 kurup bu dosyayi tekrar calistir.
  goto :fail
)
:py_ok
echo [1/6] Python: %PYEXE%

rem ---------- 2) ffmpeg ve deno
set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%USERPROFILE%\.deno\bin;%PATH%"
where ffmpeg >nul 2>&1
if errorlevel 1 (
  echo [2/6] ffmpeg kuruluyor...
  winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
) else (
  echo [2/6] ffmpeg bulundu.
)
where deno >nul 2>&1
if errorlevel 1 (
  echo [2/6] Deno kuruluyor - YouTube indirmeleri icin gerekli...
  winget install -e --id DenoLand.Deno --accept-package-agreements --accept-source-agreements
)

rem ---------- 3) sanal ortam
if not exist ".venv\Scripts\python.exe" (
  echo [3/6] Sanal ortam olusturuluyor...
  "%PYEXE%" -m venv .venv
  if errorlevel 1 goto :fail
)
set "VPY=.venv\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip -q

rem ---------- 4) PyTorch (CUDA 12.4, RTX 4060 icin)
echo [4/6] PyTorch CUDA surumu kuruluyor - buyuk indirme, biraz surebilir...
"%VPY%" -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu124
if errorlevel 1 goto :fail

rem ---------- 5) diger paketler
echo [5/6] Diger paketler kuruluyor...
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 goto :fail
"%VPY%" -m pip install demucs==4.0.1 --no-deps
if errorlevel 1 goto :fail

rem ---------- 6) modelleri onceden indir
echo [6/6] Yapay zeka modelleri indiriliyor - Demucs + Whisper turbo...
"%VPY%" -m app.ml
if errorlevel 1 goto :fail

echo.
echo ==================================================
echo   Kurulum tamam!  Simdi 2-Baslat.bat dosyasini ac.
echo ==================================================
pause
exit /b 0

:fail
echo.
echo *** Kurulum yarida kaldi. Yukaridaki hata mesajini Claude'a gonderebilirsin.
pause
exit /b 1
