#!/usr/bin/env python3
"""
日志格式检测模块
自动检测日志格式类型，判断是否需要转换
"""

import re
from pathlib import Path

# Hadoop/YARN 日志特征
HADOOP_PATTERNS = [
    re.compile(r'container_\d+_\d+_\d+_\d+_\d+'),  # container_xxx_xxx_xxx_xxx_xxx
    re.compile(r'org\.apache\.hadoop'),  # Hadoop包名
    re.compile(r'MapTask|ReduceTask|YarnChild'),  # Hadoop任务类名
    re.compile(r'application_\d+_\d+'),  # application_xxx_xxx
    re.compile(r'^container_\d+'),  # 以container开头的文件名
]

# 标准日志特征
STANDARD_PATTERNS = [
    re.compile(r'^[A-Z]+\s+\[\d{4}-\d{2}-\d{2}'),  # 标准格式: LEVEL [2024-...
    re.compile(r'pengyun-'),  # pengyun服务
]


def detect_log_format(file_path: Path) -> str:
    """
    检测日志格式类型
    返回: 'hadoop', 'standard', 'unknown'
    """
    file_path = Path(file_path)
    filename = file_path.name

    # 1. 从文件名检测
    for pattern in HADOOP_PATTERNS:
        if pattern.search(filename):
            return 'hadoop'

    # 2. 从文件内容检测（读取前50行）
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read(5000)  # 读前5000字符

            # 检查Hadoop特征
            hadoop_score = 0
            for pattern in HADOOP_PATTERNS:
                if pattern.search(content):
                    hadoop_score += 1

            # 检查标准格式特征
            standard_score = 0
            for pattern in STANDARD_PATTERNS:
                if pattern.search(content):
                    standard_score += 1

            # 判断
            if hadoop_score >= 2 and standard_score == 0:
                return 'hadoop'
            elif standard_score >= 1:
                return 'standard'
    except Exception:
        pass

    return 'unknown'


def detect_and_convert_directory(event_dir: Path, output_dir: Path = None) -> bool:
    """
    检测目录中的日志格式，如果需要则转换
    返回: True表示已转换, False表示无需转换
    """
    event_dir = Path(event_dir)
    if not event_dir.exists():
        return False

    if output_dir is None:
        output_dir = event_dir.parent / f"{event_dir.name}_converted"

    # 查找所有日志文件
    log_files = list(event_dir.rglob('*.log')) + list(event_dir.rglob('*.txt'))
    if not log_files:
        return False

    # 检测前几个文件的格式
    formats = []
    for log_file in log_files[:5]:  # 检测前5个文件
        fmt = detect_log_format(log_file)
        if fmt != 'unknown':
            formats.append(fmt)

    # 如果大多数是hadoop格式，需要转换
    if formats and formats.count('hadoop') > len(formats) / 2:
        print(f"[检测] 检测到Hadoop日志格式，自动转换中...")
        return True
    else:
        print(f"[检测] 日志格式为 standard，无需转换")
        return False