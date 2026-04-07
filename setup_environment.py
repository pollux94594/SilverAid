"""
银发Agent助手 - 自动环境配置脚本

功能：
1. 检查并安装Python依赖
2. 检查并安装Node.js（可选）
3. 安装Node.js项目依赖
4. 配置环境变量
5. 验证安装结果

使用方法：
    python setup_environment.py
"""

import os
import sys
import subprocess
import urllib.request
import zipfile
import shutil
from pathlib import Path


class Colors:
    """终端颜色"""
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'


def print_step(step_num, total_steps, message, color=Colors.CYAN):
    """打印步骤信息"""
    print(f"\n{color}{'='*60}{Colors.ENDC}")
    print(f"{color}步骤 {step_num}/{total_steps}: {message}{Colors.ENDC}")
    print(f"{color}{'='*60}{Colors.ENDC}\n")


def print_success(message):
    """打印成功信息"""
    print(f"{Colors.GREEN}✓ {message}{Colors.ENDC}")


def print_error(message):
    """打印错误信息"""
    print(f"{Colors.RED}✗ {message}{Colors.ENDC}")


def print_warning(message):
    """打印警告信息"""
    print(f"{Colors.YELLOW}⚠ {message}{Colors.ENDC}")


def print_info(message):
    """打印一般信息"""
    print(f"{Colors.BLUE}ℹ {message}{Colors.ENDC}")


def run_command(command, description="", check=True, shell=True):
    """运行命令并返回结果"""
    print_info(f"{description}: {command}")
    try:
        result = subprocess.run(
            command,
            shell=shell,
            capture_output=True,
            text=True,
            timeout=300
        )
        if result.returncode == 0:
            if result.stdout.strip():
                print_success(f"{description} 成功")
            return result
        else:
            if check:
                print_error(f"{description} 失败")
                if result.stderr:
                    print(f"{Colors.RED}{result.stderr}{Colors.ENDC}")
            return result
    except subprocess.TimeoutExpired:
        print_error(f"{description} 超时")
        return None
    except Exception as e:
        print_error(f"{description} 出错: {e}")
        return None


def check_python_version():
    """检查Python版本"""
    print_step(1, 5, "检查Python环境")
    
    version = sys.version_info
    print_info(f"当前Python版本: {version.major}.{version.minor}.{version.micro}")
    
    if version.major < 3 or (version.major == 3 and version.minor < 8):
        print_error("Python版本过低，需要Python 3.8或更高版本")
        return False
    
    print_success("Python版本检查通过")
    return True


def check_or_create_venv():
    """检查或创建虚拟环境"""
    print_step(2, 5, "检查虚拟环境")
    
    project_root = Path(__file__).parent
    venv_path = project_root / "venv"
    
    if venv_path.exists():
        print_success(f"虚拟环境已存在: {venv_path}")
        
        # 检查虚拟环境中的Python
        venv_python = venv_path / "Scripts" / "python.exe"
        if venv_python.exists():
            print_info("虚拟环境Python可执行")
        
        return venv_path
    else:
        print_info("正在创建虚拟环境...")
        
        try:
            result = run_command(
                f"{sys.executable} -m venv {venv_path}",
                "创建虚拟环境",
                check=False
            )
            
            if result and result.returncode == 0:
                print_success(f"虚拟环境创建成功: {venv_path}")
                return venv_path
            else:
                print_error("虚拟环境创建失败")
                return None
        except Exception as e:
            print_error(f"创建虚拟环境出错: {e}")
            return None


def install_python_dependencies(venv_path=None):
    """安装Python依赖"""
    print_step(3, 5, "安装Python依赖")
    
    project_root = Path(__file__).parent
    requirements_file = project_root / "requirements.txt"
    
    if not requirements_file.exists():
        print_error(f"requirements.txt 文件不存在: {requirements_file}")
        return False
    
    # 确定使用哪个Python和pip
    if venv_path:
        python_exec = venv_path / "Scripts" / "python.exe"
        pip_exec = venv_path / "Scripts" / "pip.exe"
        
        if not python_exec.exists():
            print_error(f"虚拟环境Python不存在: {python_exec}")
            return False
        
        # 升级pip
        print_info("升级pip...")
        run_command(f'"{pip_exec}" install --upgrade pip', "升级pip", check=False)
        
        # 安装依赖
        print_info("安装Python依赖（这可能需要几分钟）...")
        result = run_command(
            f'"{pip_exec}" install -r "{requirements_file}"',
            "安装依赖",
            check=False
        )
        
        if result and result.returncode == 0:
            print_success("Python依赖安装成功")
            return True
        else:
            print_warning("部分依赖安装失败，尝试继续...")
            return True  # 继续执行，因为某些依赖可能不是必需的
    else:
        # 使用系统Python
        print_info("使用系统Python安装依赖...")
        result = run_command(
            f"{sys.executable} -m pip install -r {requirements_file}",
            "安装依赖",
            check=False
        )
        
        if result and result.returncode == 0:
            print_success("Python依赖安装成功")
            return True
        else:
            return False


def check_node_js():
    """检查Node.js是否已安装"""
    print_step(4, 5, "检查Node.js环境")
    
    try:
        result = subprocess.run(
            ["node", "--version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        
        if result.returncode == 0:
            node_version = result.stdout.strip()
            print_success(f"Node.js已安装: {node_version}")
            
            # 检查npm
            result = subprocess.run(
                ["npm", "--version"],
                capture_output=True,
                text=True,
                timeout=5
            )
            
            if result.returncode == 0:
                npm_version = result.stdout.strip()
                print_success(f"npm已安装: {npm_version}")
                return True
            else:
                print_warning("npm未安装或不可用")
                return False
        else:
            print_warning("Node.js未安装")
            return False
            
    except (subprocess.TimeoutExpired, FileNotFoundError):
        print_warning("Node.js未安装")
        return False
    except Exception as e:
        print_warning(f"检查Node.js时出错: {e}")
        return False


def install_nodejs():
    """安装Node.js"""
    print_info("准备安装Node.js...")
    
    project_root = Path(__file__).parent
    
    # 查找项目中的Node.js安装包
    msi_files = list(project_root.glob("node-*.msi"))
    
    if msi_files:
        # 使用项目中的MSI安装包
        msi_file = msi_files[0]
        print_info(f"找到Node.js安装包: {msi_file}")
        
        try:
            # 使用msiexec静默安装
            print_info("正在安装Node.js（需要管理员权限）...")
            result = subprocess.run(
                ["msiexec", "/i", str(msi_file), "/quiet", "/norestart"],
                capture_output=True,
                text=True,
                timeout=300
            )
            
            if result.returncode == 0 or result.returncode == 3010:
                print_success("Node.js安装成功（可能需要重启终端）")
                print_info("请关闭当前终端并重新打开，然后再次运行此脚本")
                return True
            else:
                print_error(f"Node.js安装失败: {result.returncode}")
                return False
                
        except Exception as e:
            print_error(f"安装Node.js时出错: {e}")
            return False
    else:
        print_warning("未找到Node.js安装包")
        print_info("请手动下载并安装Node.js: https://nodejs.org/")
        print_info("建议安装LTS版本（18.x或更高）")
        return False


def install_npm_dependencies():
    """安装Node.js项目依赖"""
    print_step(5, 5, "安装Node.js项目依赖")
    
    project_root = Path(__file__).parent
    
    # 需要安装依赖的Node.js项目
    npm_projects = [
        "12306-mcp",
        "china-policy-mcp"
    ]
    
    all_success = True
    
    for project_name in npm_projects:
        project_path = project_root / project_name
        
        if not project_path.exists():
            print_warning(f"项目不存在: {project_name}")
            continue
        
        package_json = project_path / "package.json"
        if not package_json.exists():
            print_warning(f"package.json不存在: {project_name}")
            continue
        
        print_info(f"安装 {project_name} 的依赖...")
        
        try:
            result = subprocess.run(
                ["npm", "install"],
                cwd=str(project_path),
                capture_output=True,
                text=True,
                timeout=180
            )
            
            if result.returncode == 0:
                print_success(f"{project_name} 依赖安装成功")
            else:
                print_error(f"{project_name} 依赖安装失败")
                if result.stderr:
                    print(f"{Colors.RED}{result.stderr[:500]}{Colors.ENDC}")
                all_success = False
                
        except subprocess.TimeoutExpired:
            print_error(f"{project_name} 依赖安装超时")
            all_success = False
        except Exception as e:
            print_error(f"{project_name} 依赖安装出错: {e}")
            all_success = False
    
    return all_success


def check_env_file():
    """检查环境变量文件"""
    print_info("\n检查环境变量配置...")
    
    project_root = Path(__file__).parent
    env_file = project_root / ".env"
    env_example = project_root / ".env.example"
    
    if not env_file.exists() and env_example.exists():
        print_info("正在创建 .env 文件...")
        shutil.copy(env_example, env_file)
        print_success("已创建 .env 文件")
        print_warning("请编辑 .env 文件，填入必要的API密钥等配置")
    elif env_file.exists():
        print_success(".env 文件已存在")
    else:
        print_warning("未找到 .env.example 文件")


def main():
    """主函数"""
    print(f"\n{Colors.HEADER}{Colors.BOLD}")
    print("=" * 60)
    print("银发Agent助手 - 自动环境配置脚本")
    print("=" * 60)
    print(f"{Colors.ENDC}\n")
    
    print_info("开始自动配置环境...")
    print_info(f"项目目录: {Path(__file__).parent}")
    print_info(f"Python版本: {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")
    
    # 1. 检查Python版本
    if not check_python_version():
        sys.exit(1)
    
    # 2. 检查/创建虚拟环境
    venv_path = check_or_create_venv()
    if not venv_path:
        print_warning("虚拟环境不可用，将使用系统Python")
        venv_path = None
    
    # 3. 安装Python依赖
    install_python_dependencies(venv_path)
    
    # 4. 检查Node.js
    node_installed = check_node_js()
    
    if not node_installed:
        print_warning("\nNode.js未安装或版本过低")
        user_input = input("是否尝试自动安装Node.js？(y/n): ").strip().lower()
        
        if user_input == 'y':
            install_nodejs()
        else:
            print_info("跳过Node.js安装")
            print_info("注意：某些MCP服务需要Node.js才能运行")
    
    # 5. 安装Node.js项目依赖
    install_npm_dependencies()
    
    # 6. 检查环境变量文件
    check_env_file()
    
    # 完成
    print(f"\n{Colors.GREEN}{Colors.BOLD}")
    print("=" * 60)
    print("环境配置完成！")
    print("=" * 60)
    print(f"{Colors.ENDC}\n")
    
    print_info("后续步骤：")
    print_info("1. 编辑 .env 文件，填入必要的API密钥")
    print_info("2. 运行 python fastapi_server_langchain.py 启动服务")
    print_info("3. 访问 http://localhost:8000/chat 使用助手")
    print()
    
    # 检查是否能导入关键模块
    print_info("验证关键模块...")
    
    modules_to_check = [
        ("fastapi", "FastAPI Web框架"),
        ("uvicorn", "ASGI服务器"),
        ("langchain", "LangChain"),
        ("DrissionPage", "网页自动化")
    ]
    
    all_imports_ok = True
    for module_name, description in modules_to_check:
        try:
            __import__(module_name)
            print_success(f"{description} ({module_name})")
        except ImportError:
            print_error(f"{description} ({module_name}) - 未安装")
            all_imports_ok = False
    
    if not all_imports_ok:
        print_warning("\n部分模块未安装成功，请运行：")
        if venv_path:
            print_info(f"{venv_path}\\Scripts\\pip.exe install -r requirements.txt")
        else:
            print_info("pip install -r requirements.txt")
    
    print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n用户取消操作")
        sys.exit(0)
    except Exception as e:
        print_error(f"发生未知错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
