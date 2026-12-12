@echo off
rem 음원(wav/mp3...)과 가사(.txt)를 이 파일 위로 함께 끌어다 놓으면 가사 기준 SRT 를 output 폴더에 만든다.
rem 가사를 생략하면 음원과 같은 폴더의 <음원이름>.txt 또는 가사.txt 를 찾는다.
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
".venv\Scripts\python.exe" -m autoedit.lyrics_srt %*
pause
