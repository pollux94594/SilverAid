#!/bin/bash

# ========================================
# 银发Agent助手 - Linux环境准备脚本
# 首次运行安装Python、Node.js等系统依赖
# ========================================

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() { echo -e "${BLUE}[INFO]${NC} $1"; }
log_success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
log_warning() { echo -e "${YELLOW}[WARNING]${NC} $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "========================================"
echo "  银发Agent助手 - 环境准备"
echo "========================================"
echo ""

# ========================================
# 安装Python
# ========================================
install_python() {
    log_info "正在安装Python 3.10+..."
    
    if command -v apt-get &> /dev/null; then
        # Debian/Ubuntu
        log_info "安装Python 3.11 (Debian/Ubuntu)..."
        sudo apt-get update
        sudo apt-get install -y software-properties-common
        sudo add-apt-repository -y ppa:deadsnakes/ppa
        sudo apt-get update
        sudo apt-get install -y python3.11 python3.11-venv python3.11-dev python3.11-distutils python3-pip
        sudo ln -sf /usr/bin/python3.11 /usr/bin/python3
        sudo ln -sf /usr/bin/python3.11 /usr/bin/python
        sudo ln -sf /usr/bin/pip3 /usr/bin/pip
        
    elif command -v dnf &> /dev/null; then
        # CentOS Stream 8 / AlmaLinux 8 / Rocky 8 / Fedora
        log_info "安装Python 3.11 (CentOS Stream/RHEL 8/Fedora)..."
        sudo dnf module reset python38 2>/dev/null || true
        sudo dnf module enable python38:3.11 2>/dev/null || true
        sudo dnf install -y python3.11 python3.11-pip python3.11-devel
        sudo ln -sf /usr/bin/python3.11 /usr/bin/python3
        sudo ln -sf /usr/bin/python3.11 /usr/bin/python
        sudo ln -sf /usr/bin/pip3.11 /usr/bin/pip 2>/dev/null || true
        
    elif command -v yum &> /dev/null; then
        # CentOS 7 / RHEL 7
        log_info "安装Python 3.11 (CentOS 7/RHEL 7)..."
        sudo yum install -y yum-utils
        sudo yum install -y https://repo.ius.io/ius-release-el7.rpm 2>/dev/null || true
        sudo yum install -y python311u python311u-pip python311u-devel
        sudo ln -sf /usr/bin/python3.11 /usr/bin/python3
        sudo ln -sf /usr/bin/python3.11 /usr/bin/python
        sudo ln -sf /usr/bin/pip3.11 /usr/bin/pip
        
    elif command -v apk &> /dev/null; then
        # Alpine
        log_info "安装Python 3.11 (Alpine)..."
        sudo apk add python3 py3-pip python3-dev
        
    elif command -v pacman &> /dev/null; then
        # Arch Linux
        log_info "安装Python 3.11 (Arch Linux)..."
        sudo pacman -Sy --noconfirm python python-pip
        
    else
        log_error "不支持的Linux发行版"
        return 1
    fi
    
    if python3 --version 2>/dev/null | grep -qE "Python 3\.(1[0-9]|[2-9])"; then
        log_success "Python安装成功: $(python3 --version)"
        return 0
    else
        log_warning "Python可能未安装成功"
        return 1
    fi
}

# ========================================
# 安装Node.js
# ========================================
install_nodejs() {
    log_info "正在安装Node.js 20 LTS..."
    
    if command -v apt-get &> /dev/null; then
        # Debian/Ubuntu
        curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
        sudo apt-get install -y nodejs
        
    elif command -v dnf &> /dev/null; then
        # CentOS Stream 8 / AlmaLinux 8 / Rocky 8 / Fedora
        log_info "处理CentOS Stream/RHEL 8的Node.js安装..."
        
        sudo dnf module disable nodejs -y 2>/dev/null || true
        sudo dnf module reset nodejs 2>/dev/null || true
        sudo rm -f /etc/yum.repos.d/nodesource*.repo 2>/dev/null || true
        sudo dnf remove -y nodejs npm nsolid 2>/dev/null || true
        sudo dnf config-manager --set-disabled AppStream 2>/dev/null || true
        sudo dnf config-manager --save --setopt=AppStream.exclude='nodejs npm nsolid' 2>/dev/null || true
        sudo dnf clean all
        
        cat << 'NODESOURCE' | sudo tee /etc/yum.repos.d/nodesource.repo > /dev/null
[nodesource]
name=NodeSource Packages for Enterprise Linux 8 - x86_64
baseurl=https://rpm.nodesource.com/pub_20.x/el/8/x86_64/
enabled=1
gpgcheck=1
gpgkey=https://rpm.nodesource.com/gpgkey/nodesource-repo.asc.key
NODESOURCE
        
        sudo dnf install -y nodejs --disablerepo="*" --enablerepo="nodesource" 2>/dev/null || \
        sudo dnf install -y nodejs --allowerasing --skip-broken
        
        if ! command -v npm &> /dev/null; then
            sudo dnf install -y npm --disablerepo="*" --enablerepo="nodesource" 2>/dev/null || \
            sudo dnf install -y npm --allowerasing 2>/dev/null || true
        fi
        
    elif command -v yum &> /dev/null; then
        # CentOS 7 / RHEL 7
        log_info "处理CentOS 7/RHEL 7的Node.js安装..."
        sudo rm -f /etc/yum.repos.d/nodesource*.repo 2>/dev/null || true
        sudo yum remove -y nodejs npm nsolid 2>/dev/null || true
        sudo yum clean all
        curl -fsSL https://rpm.nodesource.com/setup_20.x | sudo bash -
        sudo yum install -y nodejs
        
    elif command -v apk &> /dev/null; then
        # Alpine
        sudo apk add --no-cache nodejs npm
        
    elif command -v pacman &> /dev/null; then
        # Arch Linux
        sudo pacman -Sy --noconfirm nodejs npm
        
    else
        log_error "不支持的Linux发行版"
        return 1
    fi
    
    if command -v node &> /dev/null && command -v npm &> /dev/null; then
        NODE_VER=$(node --version | sed 's/v//')
        NODE_MAJOR=$(echo $NODE_VER | cut -d. -f1)
        if [ "$NODE_MAJOR" -ge 18 ]; then
            log_success "Node.js安装成功: $(node --version), npm: $(npm --version)"
            return 0
        fi
    fi
    
    # dnf安装失败，使用nvm
    log_warning "dnf安装Node.js失败，使用nvm安装..."
    export NVM_DIR="$HOME/.nvm"
    curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash > /dev/null 2>&1
    [ -s "$NVM_DIR/nvm.sh" ] && source "$NVM_DIR/nvm.sh"
    nvm install 20 > /dev/null 2>&1
    nvm use 20 > /dev/null 2>&1
    
    if command -v node &> /dev/null && command -v npm &> /dev/null; then
        log_success "Node.js安装成功: $(node --version), npm: $(npm --version)"
        log_info "nvm已安装到 $NVM_DIR"
        log_info "下次登录自动加载nvm，或运行: source $NVM_DIR/nvm.sh"
        return 0
    else
        log_error "Node.js安装失败"
        return 1
    fi
}

# ========================================
# 安装Chrome/Chromium
# ========================================
install_chrome() {
    log_info "正在安装Chrome/Chromium..."
    
    if command -v apt-get &> /dev/null; then
        sudo apt-get update
        sudo apt-get install -y chromium chromium-sandbox
    elif command -v yum &> /dev/null; then
        sudo yum install -y chromium
    elif command -v dnf &> /dev/null; then
        sudo dnf install -y chromium
    elif command -v apk &> /dev/null; then
        sudo apk add --no-cache chromium
    elif command -v pacman &> /dev/null; then
        sudo pacman -Sy --noconfirm chromium
    else
        log_warning "无法自动安装Chrome"
        return 1
    fi
    return 0
}

# ========================================
# 配置防火墙
# ========================================
config_firewall() {
    log_info "检查并配置防火墙..."
    local PORTS=(8000 8080)
    
    if command -v firewall-cmd &> /dev/null && systemctl is-active --quiet firewalld; then
        log_info "检测到firewalld正在运行，正在放行端口..."
        for port in "${PORTS[@]}"; do
            sudo firewall-cmd --permanent --add-port=${port}/tcp 2>/dev/null
        done
        sudo firewall-cmd --reload
        log_success "防火墙配置完成，当前放行端口: $(sudo firewall-cmd --list-ports)"
        
    elif command -v iptables &> /dev/null; then
        log_info "检测到iptables，正在放行端口..."
        for port in "${PORTS[@]}"; do
            if ! sudo iptables -C INPUT -p tcp --dport ${port} -j ACCEPT 2>/dev/null; then
                sudo iptables -I INPUT -p tcp --dport ${port} -j ACCEPT
            fi
        done
        sudo iptables-save > /etc/sysconfig/iptables 2>/dev/null || true
        log_success "iptables配置完成"
        
    elif command -v ufw &> /dev/null && systemctl is-active --quiet ufw; then
        log_info "检测到ufw正在运行，正在放行端口..."
        for port in "${PORTS[@]}"; do
            sudo ufw allow ${port}/tcp
        done
        log_success "ufw配置完成"
    fi
}

# ========================================
# 主流程
# ========================================

log_info "开始检查系统环境..."
echo ""

# 检查Python
PYTHON_OK=false
if command -v python3 &> /dev/null; then
    PYTHON_VERSION=$(python3 --version 2>&1 | grep -oP '\d+\.\d+' | head -1)
    PYTHON_MAJOR=$(echo "$PYTHON_VERSION" | cut -d. -f1)
    PYTHON_MINOR=$(echo "$PYTHON_VERSION" | cut -d. -f2)
    if [ "$PYTHON_MAJOR" -eq 3 ] && [ "$PYTHON_MINOR" -ge 10 ]; then
        log_success "Python版本: $(python3 --version)"
        PYTHON_OK=true
    else
        log_warning "Python版本过低: $(python3 --version)"
        echo "是否安装Python 3.11? (Y/n)"
        read -t 10 -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Nn]$ ]]; then
            install_python && PYTHON_OK=true
        fi
    fi
else
    log_warning "未找到Python3"
    echo "是否安装Python 3.11? (Y/n)"
    read -t 10 -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Nn]$ ]]; then
        install_python && PYTHON_OK=true
    fi
fi

echo ""

# 检查Node.js
NODE_OK=false
if command -v node &> /dev/null && command -v npm &> /dev/null; then
    NODE_VERSION=$(node --version 2>&1 | grep -oP 'v\d+' | head -1 | sed 's/v//')
    NODE_MAJOR=$(echo "$NODE_VERSION" | cut -d. -f1)
    if [ "$NODE_MAJOR" -ge 18 ]; then
        log_success "Node.js版本: $(node --version), npm: $(npm --version)"
        NODE_OK=true
    else
        log_warning "Node.js版本过低: $(node --version)"
        echo "是否安装Node.js 20 LTS? (Y/n)"
        read -t 10 -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Nn]$ ]]; then
            install_nodejs && NODE_OK=true
        fi
    fi
else
    log_warning "未找到Node.js/npm"
    echo "是否安装Node.js 20 LTS? (Y/n)"
    read -t 10 -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Nn]$ ]]; then
        install_nodejs && NODE_OK=true
    fi
fi

echo ""

# Chrome/Chromium
CHROME_OK=false
if command -v google-chrome &> /dev/null || command -v chromium &> /dev/null; then
    log_success "Chrome/Chromium已安装"
    CHROME_OK=true
else
    log_warning "未检测到Chrome/Chromium"
    echo "是否安装Chromium? (y/N)"
    read -t 10 -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        install_chrome && CHROME_OK=true
    fi
fi

echo ""

# 防火墙配置
echo "是否配置防火墙放行端口8000/8080? (Y/n)"
read -t 10 -n 1 -r
echo
if [[ ! $REPLY =~ ^[Nn]$ ]]; then
    config_firewall
fi

# 配置nvm自动加载
if [ -d "$HOME/.nvm" ]; then
    echo ""
    log_info "配置nvm自动加载..."
    if ! grep -q "NVM_DIR" ~/.bashrc 2>/dev/null; then
        cat >> ~/.bashrc << 'EOF'
export NVM_DIR="$HOME/.nvm"
[ -s "$NVM_DIR/nvm.sh" ] && source "$NVM_DIR/nvm.sh"
[ -s "$NVM_DIR/bash_completion" ] && source "$NVM_DIR/bash_completion"
EOF
        log_success "nvm已配置为自动加载（下次登录生效）"
    fi
fi

echo ""
echo "========================================"

# 总结
if [ "$PYTHON_OK" = true ] && [ "$NODE_OK" = true ]; then
    log_success "环境准备完成！"
    echo ""
    log_info "下一步运行: ./start.sh"
else
    log_warning "部分环境未准备好，但可以继续"
fi

echo ""

