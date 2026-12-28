@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0poner_clave_deepseek.ps1"
if errorlevel 1 pause
