@echo off
powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0MaxToBlender.ps1" %*
