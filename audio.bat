@echo off
rem 영상 파일을 이 파일 위로 끌어다 놓으면 오디오(mp3)만 추출해 output 폴더에 저장한다.
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
".venv\Scripts\python.exe" -m autoedit.audio %*
pause
