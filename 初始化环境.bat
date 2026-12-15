@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ==================================================
echo   牙科经营者内参 · 内容中台  环境初始化
echo ==================================================

set "PYTHON=python"
where py >nul 2>nul
if not errorlevel 1 set "PYTHON=py -3"

%PYTHON% --version >nul 2>nul
if errorlevel 1 (
    echo [错误] 未找到可用的 Python。请先安装 Python 3.10 或更新版本，安装时勾选 "Add Python to PATH"。
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/2] 正在创建虚拟环境 .venv ...
    %PYTHON% -m venv .venv
    if errorlevel 1 (
        echo [错误] 虚拟环境创建失败，请确认 Python 版本为 3.10 或更新。
        pause
        exit /b 1
    )
) else (
    echo [1/2] 虚拟环境已存在，跳过创建。
)

echo [2/2] 正在安装依赖（首次可能需要几分钟）...
".venv\Scripts\python.exe" -m pip install -q --upgrade pip
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
    echo [错误] 依赖安装失败，请检查网络后重新运行本脚本。
    pause
    exit /b 1
)

echo.
echo [完成] 环境初始化成功！请双击 启动.bat 启动系统。
pause
