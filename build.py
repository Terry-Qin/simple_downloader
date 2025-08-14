import os
import shutil
import subprocess
import sys
import time
from datetime import datetime

class Builder:
    def __init__(self):
        self.dist_dir = "dist"
        self.build_dir = "build"
        self.spec_file = "downloader.spec"
        self.version = "1.0.0"
        
    def _remove_path(self, path, retries=3, delay=1):
        """安全删除文件或目录，支持重试"""
        for i in range(retries):
            try:
                if os.path.isfile(path):
                    os.unlink(path)
                elif os.path.isdir(path):
                    shutil.rmtree(path, ignore_errors=True)
                return True
            except Exception as e:
                if i == retries - 1:  # 最后一次尝试
                    print(f"警告: 无法删除 {path}: {str(e)}")
                    return False
                print(f"删除 {path} 失败，等待重试...")
                time.sleep(delay)
        return False

    def clean(self):
        """清理旧的构建文件"""
        print("清理旧的构建文件...")
        paths = [self.dist_dir, self.build_dir, self.spec_file]
        
        # 先结束可能占用文件的进程
        if os.name == 'nt':  # Windows系统
            try:
                subprocess.run(['taskkill', '/F', '/IM', 'SimpleDownloader*.exe'], 
                             stderr=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL)
            except Exception:
                pass
        
        # 删除文件
        for path in paths:
            if os.path.exists(path):
                self._remove_path(path)

    def build(self):
        """执行构建过程"""
        try:
            print("开始构建...")
            
            # 确保目录存在
            os.makedirs("assets", exist_ok=True)
            
            # PyInstaller 命令行参数
            cmd = [
                "pyinstaller",
                "--noconfirm",
                "--clean",
                "--name", f"SimpleDownloader_{self.version}",
                "--noconsole",  # 启用这个选项去掉黑窗口
                "--add-data", "downloader.py;.",  # 添加 downloader.py 作为依赖
                "--add-data", "logger.py;.",  # 添加 logger.py
                "downloader_gui.py"  # 改成 GUI 程序入口
            ]
            
            # 如果存在图标文件，添加图标
            icon_path = os.path.join("assets", "icon.ico")
            if os.path.exists(icon_path):
                cmd.extend(["--icon", icon_path])
            
            # 如果存在资源文件夹，添加资源
            if os.path.exists("assets"):
                cmd.extend(["--add-data", "assets;assets"])
            
            # 执行构建
            subprocess.run(cmd, check=True)
            
            # 构建成功后，创建发布包
            self.create_release()
            
            print("构建完成!")
            return True
            
        except subprocess.CalledProcessError as e:
            print(f"构建失败: {str(e)}")
            return False
        except Exception as e:
            print(f"发生错误: {str(e)}")
            return False

    def create_release(self):
        """创建发布包"""
        try:
            # 创建发布目录
            release_dir = os.path.join(
                "releases", 
                f"SimpleDownloader_{self.version}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            )
            os.makedirs(release_dir, exist_ok=True)
            
            # 复制构建文件到发布目录
            dist_path = os.path.join(self.dist_dir, f"SimpleDownloader_{self.version}")
            if os.path.isdir(dist_path):
                shutil.copytree(dist_path, release_dir, dirs_exist_ok=True)
            
            # 复制其他必要文件
            files_to_copy = [
                "README.md",
                "LICENSE",
            ]
            
            for file in files_to_copy:
                if os.path.exists(file):
                    shutil.copy2(file, release_dir)
            
            print(f"发布包已创建: {release_dir}")
            
        except Exception as e:
            print(f"创建发布包时出错: {str(e)}")

def main():
    builder = Builder()
    
    # 解析命令行参数
    if len(sys.argv) > 1:
        if sys.argv[1] == "clean":
            builder.clean()
            return
        elif sys.argv[1] == "version":
            version = sys.argv[2] if len(sys.argv) > 2 else None
            if version:
                builder.version = version
    
    # 执行构建
    builder.clean()
    if builder.build():
        print("构建过程完成")
    else:
        print("构建过程失败")
        sys.exit(1)

if __name__ == "__main__":
    main() 