@echo off
rem inbox_audio 폴더 감시 모드: 파일을 넣으면 오디오만 추출 -> output 폴더 (형식 변경: watch_audio.bat wav)
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
".venv\Scripts\python.exe" watch_audio.py %*
pause
