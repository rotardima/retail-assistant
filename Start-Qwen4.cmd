@echo off
title Retail Assistant - Qwen4 35B
powershell.exe -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0run.ps1" -Engine llama -OpenBrowser
if errorlevel 1 pause
