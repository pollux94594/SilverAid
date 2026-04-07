#!/bin/bash

# ========================================
# 银发Agent助手 - 停止所有服务
# ========================================

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "========================================"
echo "  银发Agent助手 - 停止服务"
echo "========================================"
echo ""

# 停止函数
stop_service() {
    local port=$1
    local name=$2

    if lsof -Pi :$port -sTCP:LISTEN -t >/dev/null 2>&1; then
        local pid=$(lsof -t -i:$port)
        log_info "停止 $name (端口$port, PID: $pid)..."
        kill $pid 2>/dev/null

        # 等待进程结束
        for i in {1..5}; do
            if ! lsof -Pi :$port -sTCP:LISTEN -t >/dev/null 2>&1; then
                break
            fi
            sleep 1
        done

        # 如果还在运行，强制终止
        if lsof -Pi :$port -sTCP:LISTEN -t >/dev/null 2>&1; then
            log_warning "$name 未能正常停止，强制终止..."
            kill -9 $pid 2>/dev/null
        fi

        log_success "$name 已停止"
    else
        log_info "$name 未运行"
    fi
}

# 停止所有服务
log_info "正在停止所有服务..."
echo ""

stop_service 8000 "主API服务/航班MCP"
stop_service 8080 "12306 MCP"

# 清理PID文件
if [ -d "logs" ]; then
    rm -f logs/*.pid 2>/dev/null
    log_info "已清理PID文件"
fi

echo ""
log_success "所有服务已停止"
echo ""

