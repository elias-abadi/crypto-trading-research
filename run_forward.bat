@echo off
REM Forward-Paper-Engine - runs after each 4h close.
REM Call from Task Scheduler or Hermes. Logs to runs\forward.log
cd /d C:\Claude
if not exist runs mkdir runs
echo ---- %DATE% %TIME% ---- >> runs\forward.log
.venv\Scripts\python -m src.agent.forward >> runs\forward.log 2>&1
