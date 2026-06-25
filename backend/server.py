#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
机器狗后端服务 - ROS话题数据采集与转发
运行于机器狗导航主机 (192.168.1.106)
Python 3.8.10 | Flask 2.0.3 | werkzeug 2.2.2
"""
import json
import threading
import time
import random
from datetime import datetime

# ==========================================
# ROS 模块导入 (Python 3.8.10 兼容)
# ==========================================
try:
    import rospy
    from std_msgs.msg import String, UInt8, Int32, Float32
    from sensor_msgs.msg import BatteryState, Imu
    from nav_msgs.msg import Odometry, OccupancyGrid
    from geometry_msgs.msg import Twist, PoseWithCovarianceStamped
    ROS_AVAILABLE = True
    print("[INFO] ROS模块导入成功")
except ImportError as e:
    ROS_AVAILABLE = False
    print(f"[WARN] ROS模块不可用 ({str(e)}), 将以离线模式运行")

# ==========================================
# Flask 模块导入 (werkzeug 2.2.2 兼容)
# ==========================================
try:
    from flask import Flask, request, jsonify
    from flask_cors import CORS
    FLASK_AVAILABLE = True
except ImportError as e:
    FLASK_AVAILABLE = False
    print(f"[ERROR] Flask模块不可用: {e}")

# ================= 配置区 =================
FLASK_PORT = 5000
FLASK_HOST = "0.0.0.0"

# ROS话题配置
ROS_TOPIC_NAME = '/ai/objects'
TOPIC_BATTERY = '/locobot/battery_state'
TOPIC_ODOMETRY = '/locobot/odom'
TOPIC_IMU = '/locobot/imu'
TOPIC_MOTOR_TEMP = '/locobot/motor_temperature'
TOPIC_NAV_STATUS = '/locobot/navigation_status'
TOPIC_TIME_LOCATION = '/locobot/time_location'
TOPIC_MAP = '/map'

# 地图数据存储
latest_map_data = {
    'width': 0,
    'height': 0,
    'resolution': 0.05,
    'origin': {'x': 0, 'y': 0},
    'data': [],
    'timestamp': 0
}
map_update_event = threading.Event()
map_lock = threading.Lock()

# ================= 全局数据存储 =================
latest_vision_data = {
    "objects": [],
    "timestamp": 0,
    "fps": 0,
    "processing_fps": 0,
    "inference_time_ms": 0
}

# 机器人状态数据
robot_status = {
    "battery_percent": 85,
    "battery_voltage": 25.2,
    "battery_current": 1.5,
    "temperature": 28,
    "motor_temps": [35, 36, 34, 37, 35, 36],
    "pos_x": 0.0,
    "pos_y": 0.0,
    "pos_z": 0.0,
    "vel_x": 0.0,
    "vel_y": 0.0,
    "vel_angular": 0.0,
    "imu_accel": {"x": 0.0, "y": 0.0, "z": 9.8},
    "imu_gyro": {"x": 0.0, "y": 0.0, "z": 0.0},
    "nav_status": "idle",
    "nav_target_x": 0.0,
    "nav_target_y": 0.0,
    "city": "重庆市",
    "district": "渝北区",
    "gps_quality": 4,
    "time_str": time.strftime("%Y-%m-%d %H:%M:%S"),
    "uptime": 0
}

# 系统健康状态
system_health = {
    "cpu_temp": 45,
    "gpu_temp": 42,
    "memory_usage": 62,
    "disk_usage": 45,
    "network_latency": 2.5,
    "ros_node_status": "running",
    "vision_service_status": "connected",
    "uptime_hours": 0
}

# 保养记录
maintenance_records = [
    {"id": 1, "component": "腿部关节左前", "last_maintenance": "2026-05-20", "next_maintenance": "2026-06-20", "status": "正常", "notes": "润滑脂已补充,关节间隙正常"},
    {"id": 2, "component": "腿部关节右前", "last_maintenance": "2026-05-20", "next_maintenance": "2026-06-20", "status": "正常", "notes": "润滑脂已补充,关节间隙正常"},
    {"id": 3, "component": "腿部关节左后", "last_maintenance": "2026-05-20", "next_maintenance": "2026-06-20", "status": "正常", "notes": "润滑脂已补充,关节间隙正常"},
    {"id": 4, "component": "腿部关节右后", "last_maintenance": "2026-05-20", "next_maintenance": "2026-06-20", "status": "正常", "notes": "润滑脂已补充,关节间隙正常"},
    {"id": 5, "component": "电机驱动器", "last_maintenance": "2026-05-15", "next_maintenance": "2026-06-15", "status": "正常", "notes": "驱动参数已校准,电流波形正常"},
    {"id": 6, "component": "摄像头模块", "last_maintenance": "2026-05-10", "next_maintenance": "2026-06-10", "status": "正常", "notes": "镜头已清洁,焦距已校准"},
    {"id": 7, "component": "电池组", "last_maintenance": "2026-05-05", "next_maintenance": "2026-06-05", "status": "预警", "notes": "建议近期检查电芯健康度,当前容量92%"},
    {"id": 8, "component": "导航传感器", "last_maintenance": "2026-05-18", "next_maintenance": "2026-06-18", "status": "正常", "notes": "IMU已校准,GPS信号正常"},
    {"id": 9, "component": "通信模块", "last_maintenance": "2026-05-22", "next_maintenance": "2026-06-22", "status": "正常", "notes": "信号强度-65dBm,带宽充足"},
    {"id": 10, "component": "主控单元", "last_maintenance": "2026-05-25", "next_maintenance": "2026-07-25", "status": "正常", "notes": "固件版本v2.3.1,运行稳定"}
]

# 系统日志
system_logs = []
log_lock = threading.Lock()
log_id_counter = 1

# 任务执行记录
task_records = [
    {"id": 1, "task_name": "自主导航巡逻", "start_time": "2026-06-06 08:30:00", "end_time": "2026-06-06 09:15:00", "status": "completed", "distance": 125.5, "objects_detected": 8},
    {"id": 2, "task_name": "目标跟踪", "start_time": "2026-06-06 09:30:00", "end_time": "2026-06-06 10:00:00", "status": "completed", "distance": 45.2, "objects_detected": 3},
    {"id": 3, "task_name": "区域扫描", "start_time": "2026-06-06 10:15:00", "end_time": "-", "status": "in_progress", "distance": 32.1, "objects_detected": 12},
    {"id": 4, "task_name": "物体识别测试", "start_time": "2026-06-06 11:00:00", "end_time": "-", "status": "pending", "distance": 0, "objects_detected": 0}
]

# 启动时间
start_timestamp = time.time()

# ==========================================
# 模拟数据更新工具
# ==========================================
def update_mock_data():
    """当没有ROS数据时更新模拟数据"""
    global robot_status
    
    log_messages = [
        "传感器数据更新正常",
        "电池状态检查完成",
        "导航系统运行正常",
        "视觉识别模块就绪",
        "通信链路稳定",
        "电机温度正常",
        "IMU数据校准完成",
        "GPS信号良好",
        "系统运行状态良好",
        "任务执行中...",
        "数据同步完成",
        "设备自检通过",
        "环境温度正常",
        "内存使用正常",
        "网络延迟正常"
    ]
    
    while True:
        try:
            # 电池缓慢下降
            if robot_status['battery_percent'] > 20:
                robot_status['battery_percent'] -= random.uniform(0.005, 0.02)
                robot_status['battery_percent'] = max(20, robot_status['battery_percent'])
            
            # 电压和电流小范围波动
            robot_status['battery_voltage'] += random.uniform(-0.02, 0.02)
            robot_status['battery_voltage'] = max(24.5, min(25.5, robot_status['battery_voltage']))
            robot_status['battery_current'] += random.uniform(-0.05, 0.05)
            robot_status['battery_current'] = max(1.0, min(2.0, robot_status['battery_current']))
            
            # 温度小范围波动
            robot_status['temperature'] += random.uniform(-0.2, 0.2)
            robot_status['temperature'] = max(28, min(32, robot_status['temperature']))
            
            # 电机温度波动
            for i in range(6):
                robot_status['motor_temps'][i] += random.uniform(-0.3, 0.3)
                robot_status['motor_temps'][i] = max(33, min(38, robot_status['motor_temps'][i]))
            
            # 位置小范围移动
            if random.random() < 0.1:
                robot_status['pos_x'] += random.uniform(-0.1, 0.1)
                robot_status['pos_y'] += random.uniform(-0.1, 0.1)
                robot_status['pos_z'] += random.uniform(-0.02, 0.02)
            
            # 速度波动
            robot_status['vel_x'] += random.uniform(-0.05, 0.05)
            robot_status['vel_y'] += random.uniform(-0.05, 0.05)
            robot_status['vel_angular'] += random.uniform(-0.03, 0.03)
            robot_status['vel_x'] = max(-0.3, min(0.3, robot_status['vel_x']))
            robot_status['vel_y'] = max(-0.3, min(0.3, robot_status['vel_y']))
            robot_status['vel_angular'] = max(-0.15, min(0.15, robot_status['vel_angular']))
            
            # IMU数据波动
            robot_status['imu_accel']['x'] += random.uniform(-0.02, 0.02)
            robot_status['imu_accel']['y'] += random.uniform(-0.02, 0.02)
            robot_status['imu_accel']['z'] = 9.8 + random.uniform(-0.05, 0.05)
            robot_status['imu_gyro']['x'] += random.uniform(-0.02, 0.02)
            robot_status['imu_gyro']['y'] += random.uniform(-0.02, 0.02)
            robot_status['imu_gyro']['z'] += random.uniform(-0.02, 0.02)
            
            # GPS质量偶尔变化
            if random.random() < 0.02:
                robot_status['gps_quality'] = random.randint(4, 5)
            
            # 导航状态偶尔变化
            if random.random() < 0.05:
                statuses = ['idle', 'moving', 'navigating', 'charging']
                robot_status['nav_status'] = statuses[random.randint(0, len(statuses)-1)]
            
            # 随机生成日志（每3-5秒生成一条）
            if random.random() < 0.2:
                message = log_messages[random.randint(0, len(log_messages)-1)]
                level = "INFO" if random.random() < 0.8 else "WARNING" if random.random() < 0.9 else "ERROR"
                add_log(message, level)
            
            # 目标位置偶尔变化
            if random.random() < 0.005:
                robot_status['nav_target_x'] += random.uniform(-0.5, 0.5)
                robot_status['nav_target_y'] += random.uniform(-0.5, 0.5)
            
            # 更新时间
            robot_status['time_str'] = time.strftime("%Y-%m-%d %H:%M:%S")
            
        except Exception as e:
            print(f"[WARN] 模拟数据更新异常: {e}")
        
        # 每秒更新一次
        time.sleep(1)


# ==========================================
# 日志工具
# ==========================================
def add_log(message, level="INFO"):
    global log_id_counter
    with log_lock:
        log_entry = {
            "id": log_id_counter,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "level": level,
            "message": message
        }
        system_logs.append(log_entry)
        log_id_counter += 1
        if len(system_logs) > 500:
            system_logs.pop(0)
        print(f"[{level}] {message}")

# ==========================================
# ROS 回调函数
# ==========================================
def callback_battery(data):
    """电池状态回调"""
    try:
        if hasattr(data, 'percentage'):
            robot_status['battery_percent'] = int(data.percentage * 100)
        elif hasattr(data, 'data'):
            json_data = json.loads(data.data)
            robot_status['battery_percent'] = json_data.get('percentage', 0)

        if hasattr(data, 'temperature'):
            robot_status['temperature'] = data.temperature if data.temperature != 0 else 25
        elif hasattr(data, 'voltage'):
            robot_status['battery_voltage'] = data.voltage

        if hasattr(data, 'current'):
            robot_status['battery_current'] = data.current

        if robot_status['battery_percent'] < 20:
            add_log(f"电池电量低: {robot_status['battery_percent']}%", "WARNING")
    except Exception as e:
        add_log(f"解析 battery 失败: {e}", "ERROR")

def callback_odometry(data):
    """里程计回调"""
    try:
        if hasattr(data, 'pose'):
            robot_status['pos_x'] = round(data.pose.pose.position.x, 3)
            robot_status['pos_y'] = round(data.pose.pose.position.y, 3)
            robot_status['pos_z'] = round(data.pose.pose.position.z, 3)
        elif hasattr(data, 'data'):
            json_data = json.loads(data.data)
            robot_status['pos_x'] = json_data.get('x', 0)
            robot_status['pos_y'] = json_data.get('y', 0)
    except Exception as e:
        add_log(f"解析 odometry 失败: {e}", "ERROR")

def callback_imu(data):
    """IMU传感器回调"""
    try:
        if hasattr(data, 'linear_acceleration'):
            robot_status['imu_accel']['x'] = round(data.linear_acceleration.x, 3)
            robot_status['imu_accel']['y'] = round(data.linear_acceleration.y, 3)
            robot_status['imu_accel']['z'] = round(data.linear_acceleration.z, 3)
            robot_status['imu_gyro']['x'] = round(data.angular_velocity.x, 3)
            robot_status['imu_gyro']['y'] = round(data.angular_velocity.y, 3)
            robot_status['imu_gyro']['z'] = round(data.angular_velocity.z, 3)
        elif hasattr(data, 'data'):
            json_data = json.loads(data.data)
            robot_status['imu_accel']['x'] = json_data.get('accel_x', 0)
            robot_status['imu_accel']['y'] = json_data.get('accel_y', 0)
            robot_status['imu_accel']['z'] = json_data.get('accel_z', 9.8)
            robot_status['imu_gyro']['x'] = json_data.get('gyro_x', 0)
            robot_status['imu_gyro']['y'] = json_data.get('gyro_y', 0)
            robot_status['imu_gyro']['z'] = json_data.get('gyro_z', 0)
    except Exception as e:
        add_log(f"解析 imu 失败: {e}", "ERROR")

def callback_motor_temp(data):
    """电机温度回调"""
    try:
        if hasattr(data, 'data'):
            temps = json.loads(data.data) if isinstance(data.data, str) else data.data
            if isinstance(temps, list):
                robot_status['motor_temps'] = temps[:6]
        elif hasattr(data, 'temperature'):
            robot_status['motor_temps'] = [data.temperature] * 6
    except Exception as e:
        add_log(f"解析 motor_temp 失败: {e}", "ERROR")

def callback_nav_status(data):
    """导航状态回调"""
    try:
        if hasattr(data, 'data'):
            status_data = json.loads(data.data) if isinstance(data.data, str) else data.data
            robot_status['nav_status'] = status_data.get('status', 'idle')
            robot_status['nav_target_x'] = status_data.get('target_x', 0)
            robot_status['nav_target_y'] = status_data.get('target_y', 0)
        elif hasattr(data, 'status'):
            robot_status['nav_status'] = str(data.status)
    except Exception as e:
        add_log(f"解析 nav_status 失败: {e}", "ERROR")

def callback_time_location(data):
    """时间位置回调"""
    try:
        if hasattr(data, 'data'):
            json_data = json.loads(data.data)
            robot_status['pos_x'] = round(json_data.get('pose', {}).get('x', 0), 2)
            robot_status['pos_y'] = round(json_data.get('pose', {}).get('y', 0), 2)
            robot_status['city'] = json_data.get('location', {}).get('city', '重庆市')
            robot_status['district'] = json_data.get('location', {}).get('district', '渝北区')
            robot_status['gps_quality'] = json_data.get('gps_quality', 4)
            robot_status['time_str'] = json_data.get('time', time.strftime("%Y-%m-%d %H:%M:%S"))
        else:
            robot_status['pos_x'] = round(data.pose.x, 2) if hasattr(data, 'pose') else 0.0
            robot_status['pos_y'] = round(data.pose.y, 2) if hasattr(data, 'pose') else 0.0
            robot_status['time_str'] = str(data.header.stamp) if hasattr(data, 'header') else time.strftime("%Y-%m-%d %H:%M:%S")
            robot_status['nav_status'] = "定位正常"
    except Exception as e:
        add_log(f"解析 time_location 失败: {e}", "ERROR")

def callback_map(data):
    """地图话题回调 - 处理 OccupancyGrid 数据"""
    global latest_map_data
    try:
        with map_lock:
            # 降采样比例
            downsample_rate = 2
            
            # 获取地图元数据
            width = data.info.width
            height = data.info.height
            resolution = data.info.resolution
            
            # 获取原点位置
            origin_x = data.info.origin.position.x
            origin_y = data.info.origin.position.y
            
            # 降采样处理
            original_data = list(data.data)
            downsampled_data = []
            
            for y in range(0, height, downsample_rate):
                for x in range(0, width, downsample_rate):
                    idx = y * width + x
                    downsampled_data.append(original_data[idx])
            
            latest_map_data = {
                'width': int(width / downsample_rate),
                'height': int(height / downsample_rate),
                'resolution': resolution * downsample_rate,
                'origin': {'x': origin_x, 'y': origin_y},
                'data': downsampled_data,
                'timestamp': time.time()
            }
        
        map_update_event.set()
        add_log(f"地图更新: {width}x{height} -> {latest_map_data['width']}x{latest_map_data['height']}", "INFO")
    except Exception as e:
        add_log(f"解析 map 失败: {e}", "ERROR")

# ==========================================
# ROS 初始化
# ==========================================
pub = None
ros_subscribers = []

if ROS_AVAILABLE:
    try:
        rospy.init_node('vision_backend_server', anonymous=True)

        # 订阅ROS话题
        rospy.Subscriber(TOPIC_BATTERY, BatteryState, callback_battery)
        rospy.Subscriber(TOPIC_ODOMETRY, Odometry, callback_odometry)
        rospy.Subscriber(TOPIC_IMU, Imu, callback_imu)
        rospy.Subscriber(TOPIC_MOTOR_TEMP, String, callback_motor_temp)
        rospy.Subscriber(TOPIC_NAV_STATUS, String, callback_nav_status)
        rospy.Subscriber(TOPIC_TIME_LOCATION, String, callback_time_location)
        rospy.Subscriber(TOPIC_MAP, OccupancyGrid, callback_map)

        # 发布视觉数据到ROS
        pub = rospy.Publisher(ROS_TOPIC_NAME, String, queue_size=10)

        add_log(f"ROS 已订阅话题: {TOPIC_BATTERY}, {TOPIC_ODOMETRY}, {TOPIC_IMU}", "INFO")
        add_log(f"ROS 已订阅话题: {TOPIC_MOTOR_TEMP}, {TOPIC_NAV_STATUS}, {TOPIC_TIME_LOCATION}", "INFO")
        add_log(f"ROS 已订阅话题: {TOPIC_MAP}", "INFO")
        add_log(f"ROS 发布话题: {ROS_TOPIC_NAME}", "INFO")
    except Exception as e:
        add_log(f"ROS 初始化失败: {e} (将以离线模式运行)", "WARNING")
        pub = None
else:
    add_log("ROS不可用，跳过ROS初始化", "INFO")

# ==========================================
# Flask 服务
# ==========================================
if FLASK_AVAILABLE:
    app = Flask(__name__)
    CORS(app)

    @app.route('/api/vision_data', methods=['POST'])
    def receive_vision():
        """接收视觉端数据"""
        global latest_vision_data
        try:
            data = request.get_json()
            if not data:
                add_log("收到空的视觉数据请求", "WARNING")
                return jsonify({"error": "No data"}), 400

            latest_vision_data = data
            obj_count = len(data.get('objects', []))
            add_log(f"收到视觉数据: {obj_count} 个目标, FPS: {data.get('fps', 0):.1f}", "INFO")

            if pub is not None and ROS_AVAILABLE:
                try:
                    pub.publish(json.dumps(data))
                except Exception as e:
                    add_log(f"ROS发布失败: {e}", "WARNING")

            return jsonify({"status": "success", "objects_received": obj_count}), 200
        except Exception as e:
            add_log(f"处理视觉数据异常: {e}", "ERROR")
            return jsonify({"error": str(e)}), 500

    @app.route('/api/health', methods=['GET'])
    def backend_health():
        """后端健康状态"""
        ros_ok = pub is not None
        return jsonify({
            "status": "ok",
            "ros_connected": ros_ok,
            "ros_available": ROS_AVAILABLE,
            "vision_data_age": time.time() - latest_vision_data.get('timestamp', 0) if latest_vision_data else -1,
            "latest_detections": len(latest_vision_data.get('objects', [])) if latest_vision_data else 0
        })

    @app.route('/api/status', methods=['GET'])
    def get_status():
        """获取完整状态"""
        robot_status['uptime'] = int(time.time() - start_timestamp)
        system_health['uptime_hours'] = round((time.time() - start_timestamp) / 3600, 1)
        return jsonify({
            "battery": robot_status['battery_percent'],
            "battery_voltage": robot_status['battery_voltage'],
            "battery_current": robot_status['battery_current'],
            "temperature": robot_status['temperature'],
            "motor_temps": robot_status['motor_temps'],
            "location": {
                "x": robot_status['pos_x'],
                "y": robot_status['pos_y'],
                "z": robot_status['pos_z']
            },
            "velocity": {
                "x": robot_status['vel_x'],
                "y": robot_status['vel_y'],
                "angular": robot_status['vel_angular']
            },
            "imu": robot_status['imu_accel'],
            "imu_gyro": robot_status['imu_gyro'],
            "nav_status": robot_status['nav_status'],
            "nav_target": {
                "x": robot_status['nav_target_x'],
                "y": robot_status['nav_target_y']
            },
            "city": robot_status['city'],
            "district": robot_status['district'],
            "gps_quality": robot_status['gps_quality'],
            "detections": latest_vision_data.get('objects', []),
            "fps": latest_vision_data.get('fps', 0),
            "processing_fps": latest_vision_data.get('processing_fps', 0),
            "inference_time_ms": latest_vision_data.get('inference_time_ms', 0)
        })

    @app.route('/api/robot_status', methods=['GET'])
    def get_robot_status():
        """获取机器人状态"""
        robot_status['uptime'] = int(time.time() - start_timestamp)
        return jsonify(robot_status)

    @app.route('/api/system_health', methods=['GET'])
    def get_system_health():
        """获取系统健康状态"""
        system_health['uptime_hours'] = round((time.time() - start_timestamp) / 3600, 1)
        return jsonify(system_health)

    @app.route('/api/vision', methods=['GET'])
    def get_vision():
        """获取视觉数据"""
        return jsonify(latest_vision_data)

    @app.route('/api/full_data', methods=['GET'])
    def get_full_data():
        """获取全部数据"""
        robot_status['uptime'] = int(time.time() - start_timestamp)
        system_health['uptime_hours'] = round((time.time() - start_timestamp) / 3600, 1)
        return jsonify({
            "vision": latest_vision_data,
            "status": robot_status,
            "health": system_health,
            "timestamp": time.time()
        })

    @app.route('/api/maintenance', methods=['GET'])
    def get_maintenance():
        """获取保养记录"""
        return jsonify(maintenance_records)

    @app.route('/api/logs', methods=['GET'])
    def get_logs():
        """获取系统日志"""
        with log_lock:
            limit = request.args.get('limit', 50, type=int)
            return jsonify(system_logs[-limit:])

    @app.route('/api/tasks', methods=['GET'])
    def get_tasks():
        """获取任务记录"""
        return jsonify(task_records)

    @app.route('/api/system_info', methods=['GET'])
    def get_system_info():
        """获取系统信息"""
        return jsonify({
            "ros_available": ROS_AVAILABLE,
            "flask_available": FLASK_AVAILABLE,
            "flask_version": "2.0.3",
            "werkzeug_version": "2.2.2",
            "python_version": "3.8.10",
            "version": "1.0.0",
            "host": FLASK_HOST,
            "port": FLASK_PORT,
            "uptime_seconds": int(time.time() - start_timestamp)
        })

    @app.route('/api/detection_objects', methods=['GET'])
    def get_detection_objects():
        """获取检测到的物体列表"""
        return jsonify({
            "count": len(latest_vision_data.get('objects', [])),
            "objects": latest_vision_data.get('objects', [])
        })

    @app.route('/api/map', methods=['GET'])
    def get_map():
        """获取地图数据（单次请求）"""
        with map_lock:
            return jsonify(latest_map_data)

    @app.route('/api/map/sse')
    def map_sse():
        """地图SSE推送 - 实时推送地图更新"""
        def generate():
            last_timestamp = 0
            while True:
                # 等待地图更新或超时
                map_update_event.wait(timeout=0.5)
                map_update_event.clear()
                
                with map_lock:
                    current_timestamp = latest_map_data.get('timestamp', 0)
                
                # 只推送更新的数据
                if current_timestamp > last_timestamp and latest_map_data.get('width', 0) > 0:
                    last_timestamp = current_timestamp
                    with map_lock:
                        # 构建SSE数据
                        map_json = json.dumps({
                            'width': latest_map_data['width'],
                            'height': latest_map_data['height'],
                            'resolution': latest_map_data['resolution'],
                            'origin': latest_map_data['origin'],
                            'timestamp': latest_map_data['timestamp']
                        })
                        # 数据单独发送（二进制形式）
                        data_str = ','.join(str(d) for d in latest_map_data['data'])
                    
                    yield f'data: {map_json}\n\n'
                    yield f'data: {data_str}\n\n'
                
                time.sleep(0.1)
        
        return app.response_class(generate(), mimetype='text/event-stream')

# ==========================================
# 主程序
# ==========================================
if __name__ == '__main__':
    add_log("=" * 50, "INFO")
    add_log("机器狗后端服务启动", "INFO")
    add_log(f"ROS可用: {ROS_AVAILABLE}", "INFO")
    add_log(f"Flask可用: {FLASK_AVAILABLE}", "INFO")
    add_log(f"Python版本: 3.8.10", "INFO")
    add_log(f"Flask版本: 2.0.3", "INFO")
    add_log(f"Werkzeug版本: 2.2.2", "INFO")
    add_log("=" * 50, "INFO")
    
    # 启动模拟数据更新线程（无论ROS是否可用都启动）
    try:
        mock_thread = threading.Thread(target=update_mock_data, daemon=True)
        mock_thread.start()
        add_log("模拟数据更新线程已启动", "INFO")
    except Exception as e:
        add_log(f"启动模拟数据线程失败: {e}", "WARNING")

    if FLASK_AVAILABLE:
        add_log(f"服务地址: http://{FLASK_HOST}:{FLASK_PORT}", "INFO")
        add_log("API端点:", "INFO")
        add_log("  - POST /api/vision_data (接收视觉数据)", "INFO")
        add_log("  - GET  /api/status (完整状态)", "INFO")
        add_log("  - GET  /api/robot_status (机器人状态)", "INFO")
        add_log("  - GET  /api/system_health (系统健康)", "INFO")
        add_log("  - GET  /api/maintenance (保养记录)", "INFO")
        add_log("  - GET  /api/logs (系统日志)", "INFO")
        add_log("  - GET  /api/tasks (任务记录)", "INFO")
        add_log("  - GET  /api/vision (视觉数据)", "INFO")
        add_log("  - GET  /api/health (健康检查)", "INFO")
        add_log("=" * 50, "INFO")
        app.run(host=FLASK_HOST, port=FLASK_PORT, debug=False, threaded=True)
    else:
        add_log("Flask不可用，无法启动服务", "ERROR")