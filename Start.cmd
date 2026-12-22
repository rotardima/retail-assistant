@echo off
title Retail Assistant - Qwen3 4B
powershell.exe -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0run.ps1" -Engine ollama -OpenBrowser
if errorlevel 1 pause
