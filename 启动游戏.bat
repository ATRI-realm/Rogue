@echo off
setlocal
pushd "%~dp0"
python main.py %*
if errorlevel 1 (
    echo.
    echo Install dependencies with: python -m pip install -r requirements.txt
    pause
)
popd
