@echo off
REM Taeglicher Datensammler. Einrichten mit:
REM   schtasks /create /tn "FundCollector" /tr "C:\Claude\collect_daily.bat" /sc daily /st 03:00
cd /d C:\Claude
set PYTHONPATH=C:\Claude
.venv\Scripts\python.exe -m src.fund.collect.binance_collector --symbols 300 --depth 40 >> runs\collector.log 2>&1
