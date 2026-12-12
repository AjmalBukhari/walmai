@echo off
rem Starts WalmAI in its own window. First run poochta hai ke aap apne AI ka
rem naam kya rakhna chahte hain — phir har jagah wahi naam use hota hai
rem (tray tooltip, orb, voice, HUD, chat persona).
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Pehli baar setup ho raha hai... (uv sync)
    uv sync
)
start "" ".venv\Scripts\pythonw.exe" -m walmai.desktop --open
