@echo off
chcp 65001 >nul
echo ================================
echo  银发Agent助手 - 一键启动
echo ================================

REM 启动12306 MCP服务
echo.
echo [1/2] 启动12306火车票服务...
start "12306-MCP" cmd /k "cd /d %~dp012306-mcp && npx 12306-mcp --port 8080"

REM 等待12306服务完全启动（检测8080端口）
echo  等待12306服务启动...
:wait_loop
ping -n 2 127.0.0.1 >nul 2>&1
netstat -an | find ":8080" | find "LISTENING" >nul 2>&1
if errorlevel 1 (
    echo  等待中...
    goto wait_loop
)
echo  12306服务已就绪！

REM 启动FastAPI服务
echo.
echo [2/2] 启动银发Agent服务...
echo.
cd /d %~dp0
python fastapi_server_langchain.py

pause
