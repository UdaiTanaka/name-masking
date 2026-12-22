@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if exist ".venv\ready.txt" goto run
py -3.13 --version >nul 2>&1
if errorlevel 1 (
  echo Python 3.13 が見つかりません。
  echo https://www.python.org/downloads/ から 3.13 を入れて、もう一度開いてください。
  pause
  exit /b 1
)
echo 最初の準備をしています。数分かかります（この1回だけネットを使います）。
if not exist ".venv\Scripts\python.exe" py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -q --disable-pip-version-check --only-binary=:all: -r requirements.txt
if errorlevel 1 (
  echo 準備に失敗しました。ネットの接続を確かめて、もう一度開いてください。
  pause
  exit /b 1
)
echo ok> ".venv\ready.txt"
:run
.venv\Scripts\python -m app %*
if errorlevel 1 pause
