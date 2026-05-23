@echo off
cd /d "%~dp0"

if not exist "web_app.py" (
    echo ERROR: web_app.py not found!
    echo Current directory: %CD%
    dir /b *.py
    pause
    exit /b 1
)

echo Starting server...
echo File: %CD%\web_app.py
echo URL: http://localhost:8501
echo Press Ctrl+C to stop
echo.

python -m streamlit run "web_app.py" --server.port 8501

pause
