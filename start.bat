@echo off
chcp 65001 >nul
rem Интерактивный запуск лабораторной работы 3-2.
rem Двойной клик по этому файлу открывает меню — команды вводить не нужно.
cd /d "%~dp0order_approval"
python launch.py %*
if errorlevel 1 pause
