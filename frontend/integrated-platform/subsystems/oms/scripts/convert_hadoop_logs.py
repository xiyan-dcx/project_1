#!/usr/bin/env python3
"""
Hadoop/YARN 日志格式转换脚本
自动从日志内容中提取主机IP，按IP组织目录结构
"""

import re
import os
import shutil
from pathlib import Path
from datetime import datetime
from collections import defaultdict

# IP地址正则模式
IP_PATTERN = re.compile(r'\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b')

# Hadoop日志行解析模式
HADOOP_LOG_PATTERN = re.compile(
    r'^(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2},\d{3})\s+'
    r'(\w+)\s+'
    r'\[([^\]]+)\]\s+'
    r'(.*)$'
)

# 服务名映射（可根据实际情况调整）
SERVICE_NAME_MAP = {
    'metrics2': 'pengyun-monitor_server',
    'mapred': 'pengyun-datanode',
    'yarn': 'pengyun-system_daemon',
    'hadoop': 'pengyun-system_daemon',
    'Task': 'pengyun-datanode',
    'MapTask': 'pengyun-datanode',
    'YarnChild': 'pengyun-deployment_daemon',
}


def extract_ip_from_text(text):
    """从文本中提取所有IP地址"""
    return list(set(IP_PATTERN.findall(text)))


def process_event_directory(event_dir, output_base_dir, verbose=True):
    """
    处理整个事件目录，按IP重新组织日志
    返回转换后的目录路径，如果转换失败返回None
    """
    event_dir = Path(event_dir)
    if not event_dir.exists():
        print(f"错误: 事件目录不存在 {event_dir}")
        return None

    event_id = event_dir.name
    output_event_dir = output_base_dir / event_id

    # 如果已经存在转换后的目录，直接返回
    if output_event_dir.exists():
        print(f"使用已存在的转换目录: {output_event_dir}")
        return output_event_dir

    # 收集所有日志文件
    log_files = []
    for file_path in event_dir.rglob('*'):
        if file_path.is_file() and file_path.suffix in ['.log', '.txt']:
            log_files.append(file_path)

    if not log_files:
        print(f"警告: 在 {event_dir} 中未找到日志文件")
        return None
def extract_ips_from_file(file_path, sample_size=50):
    """从日志文件中提取IP地址（读取前N行以提高效率）"""
    ips = set()
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            for i, line in enumerate(f):
                if i >= sample_size:  # 只读取前50行
                    break
                found_ips = IP_PATTERN.findall(line)
                ips.update(found_ips)
    except Exception as e:
        print(f"警告: 读取文件 {file_path} 失败: {e}")
    return ips


def determine_host_ip(file_path, content_lines):
    """
    从日志文件内容中确定主机IP
    优先级：1. 日志内容中的IP  2. 文件名中的IP  3. 默认IP
    """
    # 1. 从日志内容中提取IP
    all_ips = set()
    for line in content_lines[:100]:  # 检查前100行
        found_ips = IP_PATTERN.findall(line)
        all_ips.update(found_ips)

    # 过滤掉私有IP和特殊IP（如果不想过滤，可以注释掉这部分）
    filtered_ips = []
    for ip in all_ips:
        # 优先选择非私有IP（10.x.x.x 或 172.x.x.x 或 192.168.x.x）
        parts = ip.split('.')
        if parts[0] not in ['127', '0']:
            filtered_ips.append(ip)

    if filtered_ips:
        return filtered_ips[0]  # 返回第一个找到的IP

    # 2. 尝试从文件名中提取IP
    filename = file_path.name
    filename_ips = IP_PATTERN.findall(filename)
    if filename_ips:
        return filename_ips[0]

    # 3. 返回默认IP
    return 'unknown_host'


def detect_service_name_from_line(line):
    """从日志行中检测服务名"""
    # 匹配包名或类名
    match = re.search(r'org\.apache\.hadoop\.([^.]+)', line)
    if match:
        service = match.group(1).lower()
        for key, value in SERVICE_NAME_MAP.items():
            if key in service:
                return value
        return f'pengyun-{service}'

    # 匹配任务类型
    if 'MapTask' in line:
        return 'pengyun-datanode'
    if 'YarnChild' in line:
        return 'pengyun-deployment_daemon'
    if 'Task' in line:
        return 'pengyun-datanode'

    return 'pengyun-system_daemon'


def convert_line_to_standard(line, host_ip, service_name):
    """将Hadoop日志行转换为标准格式"""
    match = HADOOP_LOG_PATTERN.match(line.strip())
    if match:
        ts, level, thread, message = match.groups()
        # 转换为系统期望的格式: "LEVEL [timestamp][thread] module(line):message"
        # 注意：时间格式从 "2015-10-17 15:38:16,220" 转为 "2015-10-17T15:38:16.220"
        ts_formatted = ts.replace(',', '.')
        return f"{level} [{ts_formatted}][{thread}] {service_name}(-1):{message}"

    # 如果是空行，跳过
    if not line.strip():
        return None

    # 无法解析的行，作为INFO级别保留
    return f"INFO [unknown][unknown] {service_name}(-1):{line.strip()}"


def convert_hadoop_log(input_file, output_file, host_ip, service_name):
    """转换单个Hadoop日志文件"""
    converted_lines = []
    with open(input_file, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()

    for line in lines:
        converted = convert_line_to_standard(line, host_ip, service_name)
        if converted:
            converted_lines.append(converted)

    if converted_lines:
        output_file.parent.mkdir(parents=True, exist_ok=True)
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write('\n'.join(converted_lines))
        return len(converted_lines)
    return 0


def process_event_directory(event_dir, output_base_dir, verbose=True):
    """
    处理整个事件目录，按IP重新组织日志
    event_dir: data/raw/dbsLogs/{event_id}/
    output_base_dir: data/processed/dbsLogs_formatted/
    """
    event_dir = Path(event_dir)
    if not event_dir.exists():
        print(f"错误: 事件目录不存在 {event_dir}")
        return

    event_id = event_dir.name
    output_event_dir = output_base_dir / event_id

    # 如果已经存在转换后的目录，直接返回
    if output_event_dir.exists():
        print(f"使用已存在的转换目录: {output_event_dir}")
        return output_event_dir
    # 收集所有日志文件
    log_files = []
    for file_path in event_dir.rglob('*'):
        if file_path.is_file() and file_path.suffix in ['.log', '.txt']:
            log_files.append(file_path)

    if not log_files:
        print(f"警告: 在 {event_dir} 中未找到日志文件")
        return None

    print(f"发现 {len(log_files)} 个日志文件")

    # 按IP分组日志文件
    ip_groups = defaultdict(list)

    for file_path in log_files:
        # 从日志内容中提取IP
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                first_lines = [f.readline() for _ in range(50) if f]
        except:
            first_lines = []

        host_ip = determine_host_ip(file_path, first_lines)
        ip_groups[host_ip].append(file_path)
        if verbose:
            print(f"  文件 {file_path.name} -> 主机 {host_ip}")

    print(f"\n按IP分组完成，共 {len(ip_groups)} 个主机:")
    for ip, files in ip_groups.items():
        print(f"  {ip}: {len(files)} 个文件")

    # 转换每个文件
    total_converted = 0
    for host_ip, files in ip_groups.items():
        for file_path in files:
            # 确定服务名
            service_name = 'pengyun-system_daemon'

            # 尝试从文件内容中检测服务
            try:
                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    first_lines = f.readlines(10)
                for line in first_lines:
                    detected = detect_service_name_from_line(line)
                    if detected != 'pengyun-system_daemon':
                        service_name = detected
                        break
            except:
                pass

            # 从文件名提取服务名
            filename = file_path.stem
            if 'container' in filename:
                # 从container ID中提取任务类型
                if '_01_' in filename:
                    service_name = 'pengyun-datanode'
                elif '_02_' in filename:
                    service_name = 'pengyun-deployment_daemon'
                else:
                    service_name = 'pengyun-system_daemon'

            # 构建输出路径
            relative_path = file_path.relative_to(event_dir)
            output_file = output_event_dir / host_ip / service_name / f"{file_path.stem}.log"

            converted_count = convert_hadoop_log(file_path, output_file, host_ip, service_name)
            total_converted += converted_count

            if verbose and converted_count > 0:
                print(f"  转换: {file_path.name} -> {output_file} ({converted_count}行)")

    print(f"\n转换完成！共处理 {total_converted} 行日志")
    print(f"输出目录: {output_event_dir}")
    return output_event_dir if output_event_dir.exists() else None


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="将Hadoop/YARN日志转换为系统期望的格式"
    )
    parser.add_argument(
        "--input-dir",
        required=True,
        help="输入日志目录路径，如 data/raw/dbsLogs/application_1445062781478_0013"
    )
    parser.add_argument(
        "--output-dir",
        default="data/processed/dbsLogs_formatted",
        help="输出目录路径"
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="显示详细处理信息"
    )
    parser.add_argument(
        "--copy-original",
        action="store_true",
        help="是否保留原始文件（复制而非移动）"
    )

    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)

    if not input_dir.exists():
        print(f"错误: 输入目录不存在 {input_dir}")
        return 1

    print("=" * 60)
    print("Hadoop 日志格式转换工具")
    print(f"输入目录: {input_dir}")
    print(f"输出目录: {output_dir}")
    print("=" * 60)

    # 创建输出目录
    output_dir.mkdir(parents=True, exist_ok=True)

    # 处理事件目录
    process_event_directory(input_dir, output_dir, verbose=args.verbose)

    print("\n转换完成！")
    print(f"请使用以下命令解析转换后的日志:")
    print(
        f"uv run python scripts/parse_dbslogs.py --event-dir {output_dir / input_dir.name} --dst-root experiments/output/parse/parsed")

    return 0


if __name__ == "__main__":
    exit(main())