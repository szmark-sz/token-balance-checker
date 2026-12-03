@echo off
REM 一键打包为单文件 exe（需要先安装 Python 3.9+ 和 PyInstaller）
REM pip install pyinstaller
python -m PyInstaller --onefile --windowed --name TokenBalanceChecker app.py
echo.
echo 打包完成：dist\TokenBalanceChecker.exe
pause
