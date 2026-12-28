@echo off
title Kostki - katalog lokalny
python "%~dp0master.py"
if errorlevel 1 pause
