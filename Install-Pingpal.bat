@echo off
cd /d "%~dp0"
python setup_pingpal.py || py setup_pingpal.py
pause
