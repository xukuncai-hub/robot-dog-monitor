#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
简单的静态文件服务器
"""
import os
import sys

try:
    from http.server import HTTPServer, SimpleHTTPRequestHandler
except ImportError:
    from BaseHTTPServer import HTTPServer
    from SimpleHTTPServer import SimpleHTTPRequestHandler

PORT = 8080
HOST = "0.0.0.0"

# 获取前端目录的绝对路径
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.join(os.path.dirname(SCRIPT_DIR), "frontend")
print(f"[INFO] 前端目录: {FRONTEND_DIR}")

# 切换到前端目录
os.chdir(FRONTEND_DIR)

# 检查文件是否存在
if not os.path.exists("control-center.html"):
    print(f"[ERROR] 文件 control-center.html 不存在于目录: {FRONTEND_DIR}")
    print("[INFO] 请确保 control-center.html 文件在 frontend/ 目录下")
    sys.exit(1)
else:
    print(f"[OK] 找到 control-center.html")

class MyHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        SimpleHTTPRequestHandler.end_headers(self)
    
    def log_message(self, format, *args):
        print(f"[{self.address_string()}] {format % args}")

def main():
    print("="*60)
    print("机器狗控制中心 - HTTP服务器")
    print("="*60)
    
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
    except:
        local_ip = "192.168.1.106"
    
    print(f"脚本目录: {SCRIPT_DIR}")
    print(f"本地访问: http://localhost:{PORT}/control-center.html")
    print(f"局域网访问: http://{local_ip}:{PORT}/control-center.html")
    print(f"备用地址: http://192.168.1.106:{PORT}/control-center.html")
    print("="*60)
    
    try:
        server = HTTPServer((HOST, PORT), MyHandler)
        print(f"服务器已启动，监听端口 {PORT}...")
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务器已停止")
        server.socket.close()
    except OSError as e:
        if e.errno == 48:
            print(f"错误: 端口 {PORT} 已被占用")
        elif e.errno == 13:
            print(f"错误: 权限不足")
        else:
            print(f"启动失败: {e}")
        sys.exit(1)

if __name__ == '__main__':
    main()
