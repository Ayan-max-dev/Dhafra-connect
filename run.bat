@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv
call .venv\Scripts\activate
pip install -r requirements.txt
echo.
echo Site:  http://127.0.0.1:5000
echo Admin access requires ADMIN_EMAIL and ADMIN_PASSWORD environment variables.
echo Optional demo owner login requires DEMO_OWNER_PASSWORD before initial seeding.
echo.
start "" http://127.0.0.1:5000
python app.py
pause
