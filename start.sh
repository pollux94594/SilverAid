#!/bin/bash

# ========================================
# 银发Agent助手 - Linux一键启动脚本
# 快速启动所有服务（依赖已通过setup-env.sh安装）
# ========================================

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() { echo -e "${BLUE}[INFO]${NC} $1"; }
log_success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
log_warning() { echo -e "${YELLOW}[WARNING]${NC} $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "========================================"
echo "  银发Agent助手 - 启动服务"
echo "========================================"
echo ""

# ========================================
# Xvfb启动（用于无头浏览器）
# ========================================
if ! pgrep Xvfb > /dev/null; then
    log_info "启动Xvfb虚拟显示..."
    export DISPLAY=:99
    Xvfb :99 -screen 0 1024x768x24 > /dev/null 2>&1 &
    sleep 2
    log_success "Xvfb已启动 (DISPLAY=:99)"
fi
export DISPLAY=:99

# ========================================
# Chrome/Chromium环境变量
# ========================================
export CHROME_PATH=/usr/bin/google-chrome
export CHROMIUM_PATH=/usr/bin/google-chrome

# ========================================
# 环境检查
# ========================================
log_info "检查运行环境..."

# 加载nvm
export NVM_DIR="$HOME/.nvm"
if [ -d "$NVM_DIR" ]; then
    [ -s "$NVM_DIR/nvm.sh" ] && source "$NVM_DIR/nvm.sh"
fi

# 检查Python虚拟环境
if [ ! -d ".venv" ]; then
    log_info "创建Python虚拟环境..."
    python3 -m venv .venv
    log_success "虚拟环境创建成功"
fi

# 激活虚拟环境
source .venv/bin/activate

# 检查Python依赖
if [ -f "requirements.txt" ]; then
    log_info "检查Python依赖..."
    pip install --upgrade pip > /dev/null 2>&1
    pip install -r requirements.txt 2>&1 | tail -5
    log_success "Python依赖就绪"
fi

# 检查Node.js依赖
install_npm_deps() {
    local dir=$1
    local name=$2

    if [ -d "$dir" ] && [ -f "$dir/package.json" ]; then
        if [ ! -d "$dir/node_modules" ]; then
            log_info "安装 $name 依赖..."
            cd "$dir"
            npm install > /dev/null 2>&1
            cd "$SCRIPT_DIR"
        fi
        
        if [ -f "$dir/package.json" ] && grep -q '"build"' "$dir/package.json" 2>/dev/null; then
            if [ ! -d "$dir/dist" ] && [ ! -d "$dir/build" ]; then
                log_info "构建 $name ..."
                cd "$dir"
                npm run build > /dev/null 2>&1
                cd "$SCRIPT_DIR"
            fi
        fi
        log_success "$name 就绪"
    fi
}

log_info "检查MCP服务依赖..."
install_npm_deps "12306-mcp" "12306 MCP"
install_npm_deps "china-policy-mcp" "政策检索服务"
install_npm_deps "suncture-mcp" "医疗健康服务"

echo ""

# ========================================
# 检查.env配置
# ========================================
if [ ! -f ".env" ]; then
    log_warning ".env文件不存在，正在创建..."
    cat > .env << 'EOF'
# LLM API 配置
LLM_BASE_URL=https://api.minimaxi.com/v1
LLM_API_KEY=your_api_key_here
LLM_MODEL=MiniMax-M2.7

# Embedding配置
EMBEDDING_API_URL=https://api.siliconflow.cn/v1/embeddings
EMBEDDING_API_KEY=your_api_key_here
EMBEDDING_MODEL=Qwen/Qwen3-Embedding-4B

# 百炼MCP API
BAIDLIAN_API_KEY=your_api_key_here
EOF
    log_warning "请编辑.env文件填写API Key"
else
    log_success ".env配置文件存在"
fi

echo ""

# ========================================
# 清理旧进程
# ========================================
log_info "检查并清理旧进程..."

cleanup_process() {
    local port=$1
    local name=$2
    if lsof -Pi :$port -sTCP:LISTEN -t >/dev/null 2>&1; then
        log_warning "$name (端口$port) 已在运行，正在停止..."
        kill $(lsof -t -i:$port) 2>/dev/null
        sleep 1
    fi
}

cleanup_process 8000 "主API服务"
cleanup_process 8080 "12306 MCP"

echo ""

# ========================================
# 启动服务
# ========================================
echo "========================================"
echo "  启动服务"
echo "========================================"
echo ""

mkdir -p logs

# 加载nvm（如果使用nvm安装的node）
export NVM_DIR="$HOME/.nvm"
if [ -d "$NVM_DIR" ]; then
    [ -s "$NVM_DIR/nvm.sh" ] && source "$NVM_DIR/nvm.sh"
fi

# 12306服务
log_info "[1/4] 启动12306火车票服务..."
cd "$SCRIPT_DIR/12306-mcp"

# 确定node路径（优先使用nvm的node）
NODE_BIN="node"
if [ -x "$NVM_DIR/versions/node/v20.20.2/bin/node" ]; then
    NODE_BIN="$NVM_DIR/versions/node/v20.20.2/bin/node"
elif [ -x "$NVM_DIR/versions/node/$(nvm version 2>/dev/null | tr -d 'v')/bin/node" ]; then
    NODE_BIN="$NVM_DIR/versions/node/$(nvm version 2>/dev/null | tr -d 'v')/bin/node"
fi

if [ -f "build/index.js" ]; then
    nohup $NODE_BIN build/index.js --port 8080 > "$SCRIPT_DIR/logs/12306-mcp.log" 2>&1 &
    echo $! > "$SCRIPT_DIR/logs/12306-mcp.pid"
    log_info "12306服务已启动 (使用: $(which node 2>/dev/null || echo $NODE_BIN))"
else
    log_warning "12306服务未构建，先构建..."
    npm install > /dev/null 2>&1
    npm run build > /dev/null 2>&1
    if [ -f "build/index.js" ]; then
        nohup $NODE_BIN build/index.js --port 8080 > "$SCRIPT_DIR/logs/12306-mcp.log" 2>&1 &
        echo $! > "$SCRIPT_DIR/logs/12306-mcp.pid"
        log_success "12306服务已构建并启动"
    else
        log_error "12306服务构建失败"
    fi
fi

for i in {1..30}; do
    if lsof -Pi :8080 -sTCP:LISTEN -t >/dev/null 2>&1; then
        log_success "12306服务已就绪 (端口8080)"
        break
    fi
    sleep 1
done

# 医疗健康服务
log_info "[2/4] 启动医疗健康服务..."
cd "$SCRIPT_DIR/suncture-mcp"
if [ -f "dist/index.js" ]; then
    nohup npm start > "$SCRIPT_DIR/logs/suncture-mcp.log" 2>&1 &
    echo $! > "$SCRIPT_DIR/logs/suncture-mcp.pid"
    log_info "医疗健康服务已启动"
fi

# 政策检索服务
log_info "[3/4] 启动政策检索服务..."
cd "$SCRIPT_DIR/china-policy-mcp"
if [ -f "build/index.js" ]; then
    nohup $NODE_BIN build/index.js > "$SCRIPT_DIR/logs/china-policy-mcp.log" 2>&1 &
    echo $! > "$SCRIPT_DIR/logs/china-policy-mcp.pid"
    log_info "政策检索服务已启动"
fi

# 主API服务
log_info "[4/4] 启动主API服务..."
cd "$SCRIPT_DIR"
nohup python3 fastapi_server_langchain.py > "$SCRIPT_DIR/logs/main-api.log" 2>&1 &
echo $! > "$SCRIPT_DIR/logs/main-api.pid"

for i in {1..30}; do
    if curl -s http://localhost:8000/health > /dev/null 2>&1; then
        log_success "主API服务已就绪"
        break
    fi
    [ $i -eq 30 ] && log_warning "主API服务启动超时"
    sleep 1
done

echo ""
echo "========================================"
log_success "银发Agent助手启动完成！"
echo "========================================"
echo ""
log_info "服务地址："
echo "  - 对话界面: http://localhost:8000/chat"
echo "  - 管理后台: http://localhost:8000/admin"
echo "  - 健康检查: http://localhost:8000/health"
echo ""
log_info "日志目录: $SCRIPT_DIR/logs/"
echo ""
log_info "停止服务: ./stop.sh"

deactivate 2>/dev/null

