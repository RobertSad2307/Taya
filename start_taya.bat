
@echo off
chcp 65001 > nul
title Taya Assistant

cd /d G:\Taya

echo =================================
echo       ЗАПУСК АССИСТЕНТА ТАЯ
echo =================================
echo.

call .venv\Scripts\activate.bat

python -m app.main

echo.
echo Тая остановлена.
pause
