@echo off
rem ================================================================
rem  giaima.bat - He thong tu dong giai ma CAPTCHA
rem  Site: https://gialapcaptcha.web.app/
rem  LUU Y: file nay phai giu 100% ASCII (khong BOM).
rem  Toan bo noi dung tieng Viet co dau do giaima_v2.0.py
rem  xu ly (UTF-8 + doi font Consolas tu dong).
rem ================================================================
chcp 65001 >nul 2>&1
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "SCRIPT_DIR=%~dp0"

where python >nul 2>&1
if %errorlevel%==0 (
    python "%SCRIPT_DIR%giaima_v2.0.py" %*
) else (
    py -3 "%SCRIPT_DIR%giaima_v2.0.py" %*
)
exit /b %errorlevel%
