@echo off
chcp 65001 >nul
schtasks /Delete /TN "NFeDownloaderV7" /F
pause
