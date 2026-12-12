@echo off
chcp 65001 >nul
rem Двойной клик по этому файлу открывает меню запуска (см. launch.py).
python "%~dp0launch.py" %*
if errorlevel 1 pause
