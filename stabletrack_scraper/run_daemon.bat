@echo off
cd /d "C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper"
:loop
"C:\Users\ASUS\AppData\Local\Programs\Python\Python314\python.exe" daemon_resultados.py
timeout /t 5 /nobreak >nul
goto loop
