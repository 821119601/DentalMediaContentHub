@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ==================================================
echo   牙科经营者内参 · 内容中台  V3.2.1
echo ==================================================

if not exist ".venv\Scripts\python.exe" (
    echo [首次启动] 未检测到虚拟环境，正在创建并安装依赖，约需 1-3 分钟...
    set "PYTHON=python"
    where py >nul 2>nul
    if not errorlevel 1 set "PYTHON=py -3"
    %PYTHON% -m venv .venv
    if errorlevel 1 goto :init_fail
    ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
    if errorlevel 1 goto :init_fail
    echo [首次启动] 环境就绪。
)

if not exist ".env" (
    copy /y ".env.example" ".env" >nul
    echo [首次启动] 已由 .env.example 生成 .env 配置文件；默认 Mock 模式，不调用外部服务、不产生费用。
)

echo.
echo 服务启动中，请勿关闭本窗口。
echo 浏览器访问： http://127.0.0.1:8000     接口文档： http://127.0.0.1:8000/docs
echo 停止服务： 在本窗口按 Ctrl+C，或直接关闭窗口。
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
goto :eof

:init_fail
echo [错误] 虚拟环境或依赖安装失败。请确认已安装 Python 3.10+，或先运行 初始化环境.bat 查看详细报错。
pause
