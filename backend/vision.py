#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
视觉处理服务 - 双YOLO模型并行推理
- YOLO11x + YOLO26x 双重识别
- 直接连接摄像头RTSP流
- 发送识别数据到后端
"""
import cv2
import time
import numpy as np
import supervision as sv
from ultralytics import YOLO
import threading
import requests
import json
import os
from concurrent.futures import ThreadPoolExecutor, Future
import queue

os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp|buffer_size;1024000"
os.environ["CUDA_VISIBLE_DEVICES"] = "0"

# ==========================================
# 配置参数
# ==========================================
MODEL_FILE_1 = "yolo11x.pt"
MODEL_FILE_2 = "yolo26x.pt"

# 摄像头配置
RTSP_IP = "192.168.1.105"
RTSP_PORT = "8554"
RTSP_PATH = "/test"
RTSP_URL = f"rtsp://{RTSP_IP}:{RTSP_PORT}{RTSP_PATH}"

# 后端配置
BACKEND_HOST = "192.168.1.106"
BACKEND_PORT = 5000
BACKEND_URL = f"http://{BACKEND_HOST}:{BACKEND_PORT}/api/vision_data"

# 推理配置
USE_GPU = True
IMG_SIZE = 640
CONF_THRESHOLD = 0.25
IOU_THRESHOLD = 0.5

# 显示配置
TEXT_SCALE = 0.5
TEXT_THICKNESS = 1
BOX_THICKNESS = 2

# 服务配置
VISION_SERVER_PORT = 5001
JPEG_QUALITY = 85
MAX_DETECTIONS = 20  # 限制最大检测数

# ==========================================
# 全局变量
# ==========================================
latest_frame = None
latest_detections = []
current_fps = 0
processing_fps = 0
inference_time = 0
frame_lock = threading.Lock()
backend_connected = False
executor = ThreadPoolExecutor(max_workers=3)
send_queue = queue.Queue(maxsize=5)

# ==========================================
# 初始化模型
# ==========================================
print(f"[INIT] 正在加载模型: {MODEL_FILE_1} 和 {MODEL_FILE_2} ...")

model1 = YOLO(MODEL_FILE_1)
model2 = YOLO(MODEL_FILE_2)

if USE_GPU:
    model1.fuse()
    model2.fuse()
    model1.to('cuda').half()
    model2.to('cuda').half()
    print("[INFO] 已启用 GPU 加速 (半精度推理 + 模型融合)")
else:
    model1.to('cpu')
    model2.to('cpu')
    print("[INFO] 使用 CPU 模式")

box_annotator = sv.BoxAnnotator(thickness=BOX_THICKNESS)
label_annotator = sv.LabelAnnotator(text_scale=TEXT_SCALE, text_thickness=TEXT_THICKNESS)

print("[INIT] 模型加载完成")

# ==========================================
# 发送数据到后端
# ==========================================
def send_to_backend(detections_data):
    global backend_connected
    try:
        response = requests.post(BACKEND_URL, json=detections_data, timeout=1)
        if response.status_code == 200:
            if not backend_connected:
                print(f"[CONNECT] 后端连接恢复: {BACKEND_URL}")
                backend_connected = True
        else:
            if backend_connected:
                print(f"[WARN] 后端响应异常: {response.status_code}")
                backend_connected = False
    except requests.exceptions.ConnectionError:
        if backend_connected:
            print(f"[ERROR] 无法连接到后端: {BACKEND_URL}")
            backend_connected = False
    except Exception:
        pass

def async_send(data):
    """异步发送数据"""
    try:
        send_queue.put_nowait(data)
    except queue.Full:
        pass
    executor.submit(send_to_backend, data)

# ==========================================
# 推理函数
# ==========================================
def infer_model1(frame):
    results = model1(frame, imgsz=IMG_SIZE, conf=CONF_THRESHOLD, iou=IOU_THRESHOLD,
                     verbose=False, device=0, half=True)
    return results[0]

def infer_model2(frame):
    results = model2(frame, imgsz=IMG_SIZE, conf=CONF_THRESHOLD, iou=IOU_THRESHOLD,
                     verbose=False, device=0, half=True)
    return results[0]

# ==========================================
# 检测处理
# ==========================================
def process_detections(results1, results2):
    """处理双模型检测结果"""
    all_detections = []
    objects_data = []

    # 处理模型1结果
    if results1.boxes is not None and len(results1.boxes) > 0:
        detections1 = sv.Detections.from_ultralytics(results1)
        all_detections.append(detections1)
        for class_id, confidence in zip(detections1.class_id, detections1.confidence):
            if len(objects_data) < MAX_DETECTIONS:
                objects_data.append({
                    "name": model1.names[class_id],
                    "confidence": float(confidence),
                    "model": "YOLO11x"
                })

    # 处理模型2结果
    if results2.boxes is not None and len(results2.boxes) > 0:
        detections2 = sv.Detections.from_ultralytics(results2)
        all_detections.append(detections2)
        for class_id, confidence in zip(detections2.class_id, detections2.confidence):
            if len(objects_data) < MAX_DETECTIONS:
                objects_data.append({
                    "name": model2.names[class_id],
                    "confidence": float(confidence),
                    "model": "YOLO26x"
                })

    return all_detections, objects_data

# ==========================================
# 视频流处理线程
# ==========================================
def vision_processing():
    global latest_frame, latest_detections, current_fps, processing_fps, inference_time

    cap = cv2.VideoCapture(RTSP_URL, cv2.CAP_FFMPEG)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    cap.set(cv2.CAP_PROP_FPS, 30)
    cap.set(cv2.CAP_PROP_BRIGHTNESS, 0.5)
    cap.set(cv2.CAP_PROP_CONTRAST, 0.5)

    if not cap.isOpened():
        print(f"[ERROR] 无法打开视频流: {RTSP_URL}")
        return

    frame_count = 0
    processing_count = 0
    start_time = time.time()
    processing_start = time.time()
    last_inference_time = time.time()

    print("[INFO] 开始视觉处理...")

    while True:
        ret, frame = cap.read()
        if not ret:
            print("[WARN] 视频流读取失败，正在重连...")
            time.sleep(0.5)
            cap.open(RTSP_URL, cv2.CAP_FFMPEG)
            continue

        frame_count += 1

        current_time = time.time()
        elapsed_time = current_time - start_time
        if elapsed_time > 1.0:
            current_fps = frame_count / elapsed_time
            frame_count = 0
            start_time = current_time

        inference_start = time.time()

        try:
            # 并行推理
            future1 = executor.submit(infer_model1, frame)
            future2 = executor.submit(infer_model2, frame)

            results1 = future1.result(timeout=2)
            results2 = future2.result(timeout=2)

        except Exception as e:
            print(f"[ERROR] 推理异常: {e}")
            with frame_lock:
                latest_frame = frame.copy()
            continue

        inference_time = (time.time() - inference_start) * 1000

        processing_count += 1
        processing_elapsed = time.time() - processing_start
        if processing_elapsed > 1.0:
            processing_fps = processing_count / processing_elapsed
            processing_count = 0
            processing_start = time.time()

        # 处理检测结果
        all_detections, objects_data = process_detections(results1, results2)

        # 绘制检测框
        if all_detections:
            if len(all_detections) == 2:
                merged_detections = sv.Detections(
                    xyxy=np.concatenate((all_detections[0].xyxy, all_detections[1].xyxy), axis=0),
                    confidence=np.concatenate((all_detections[0].confidence, all_detections[1].confidence), axis=0),
                    class_id=np.concatenate((all_detections[0].class_id, all_detections[1].class_id), axis=0),
                )
            else:
                merged_detections = all_detections[0]

            labels = [
                f"{model1.names[class_id]} {confidence:0.2f}"
                for class_id, confidence in zip(merged_detections.class_id, merged_detections.confidence)
            ]

            frame = box_annotator.annotate(scene=frame, detections=merged_detections)
            frame = label_annotator.annotate(scene=frame, detections=merged_detections, labels=labels)

        # 添加状态信息
        cv2.putText(frame, f"FPS: {current_fps:.1f}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        cv2.putText(frame, f"Proc: {processing_fps:.1f}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
        cv2.putText(frame, f"Infer: {inference_time:.1f}ms", (10, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 0), 2)
        cv2.putText(frame, "YOLO11x + YOLO26x", (10, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
        cv2.putText(frame, f"Targets: {len(objects_data)}", (10, 150), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 0, 0), 2)

        # 更新全局变量
        with frame_lock:
            latest_frame = frame.copy()
            latest_detections = objects_data

        # 发送数据到后端
        detections_data = {
            "objects": objects_data,
            "timestamp": time.time(),
            "fps": current_fps,
            "processing_fps": processing_fps,
            "inference_time_ms": inference_time
        }

        executor.submit(async_send, detections_data)

# ==========================================
# HTTP视频流生成器
# ==========================================
def generate_frames():
    global latest_frame
    encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY]

    while True:
        with frame_lock:
            if latest_frame is None:
                time.sleep(0.01)
                continue
            frame = latest_frame.copy()

        ret, buffer = cv2.imencode('.jpg', frame, encode_param)
        if not ret:
            time.sleep(0.01)
            continue

        frame_bytes = buffer.tobytes()
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n'
               b'Content-Length: %d\r\n\r\n' % len(frame_bytes) + frame_bytes + b'\r\n')

# ==========================================
# Flask API服务
# ==========================================
from flask import Flask, Response, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

@app.route('/video_feed')
def video_feed():
    return Response(generate_frames(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/api/detections')
def get_detections():
    global latest_detections, current_fps, processing_fps, inference_time
    with frame_lock:
        return jsonify({
            "detections": latest_detections,
            "fps": current_fps,
            "processing_fps": processing_fps,
            "inference_time_ms": inference_time
        })

@app.route('/api/health')
def health_check():
    return jsonify({
        "status": "ok",
        "service": "vision_processor",
        "backend_connected": backend_connected,
        "detection_count": len(latest_detections),
        "fps": current_fps,
        "processing_fps": processing_fps,
        "inference_time_ms": inference_time
    })

if __name__ == '__main__':
    vision_thread = threading.Thread(target=vision_processing, daemon=True)
    vision_thread.start()

    print(f"[INFO] 启动HTTP视频流服务...")
    print(f"[INFO] 视频流地址: http://0.0.0.0:{VISION_SERVER_PORT}/video_feed")
    print(f"[INFO] API地址: http://0.0.0.0:{VISION_SERVER_PORT}/api/detections")
    print(f"[INFO] 后端地址: {BACKEND_URL}")

    app.run(host='0.0.0.0', port=VISION_SERVER_PORT, debug=False, threaded=True)