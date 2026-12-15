@echo off
chcp 65001 >nul
setlocal
set "SRC=%~dp0"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "TS=%%i"
set "BACKUP_ROOT=%~dp0..\DentalMediaContentHub_Backups"
set "DEST=%BACKUP_ROOT%\snapshot_%TS%"

echo ==================================================
echo   DentalMediaContentHub 一键安全备份工具
echo ==================================================
echo 正在将当前代码 (app, skills, tests) 与数据库 (data) 备份至:
echo   %DEST%
echo.

mkdir "%DEST%" >nul 2>&1
if exist "%SRC%app" xcopy /E /I /Y /Q "%SRC%app" "%DEST%\app" >nul
if exist "%SRC%skills" xcopy /E /I /Y /Q "%SRC%skills" "%DEST%\skills" >nul
if exist "%SRC%tests" xcopy /E /I /Y /Q "%SRC%tests" "%DEST%\tests" >nul
if exist "%SRC%data" xcopy /E /I /Y /Q "%SRC%data" "%DEST%\data" >nul

echo [完成] 备份成功！
echo 如需回滚到此版本：先关闭 启动.bat，再将上述目录中的 app、skills、data 复制覆盖回主目录即可。
echo.
pause
