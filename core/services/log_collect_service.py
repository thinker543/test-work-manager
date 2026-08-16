# core/services/log_collect_service.py — 日志采集服务
import os
import re
import json
import glob
import paramiko
from datetime import datetime, timedelta
from typing import List, Dict, Optional


# 行首时间戳正则（匹配常见格式）
TIME_PATTERN = re.compile(
    r'^(\d{4}-\d{2}-\d{2}[\sT]\d{2}:\d{2}:\d{2})'
)


def parse_line_time(line: str) -> Optional[datetime]:
    """从行首提取时间戳"""
    m = TIME_PATTERN.match(line.strip())
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1).replace('T', ' '), '%Y-%m-%d %H:%M:%S')
    except ValueError:
        return None


def filter_lines_by_time(lines: List[str], start_time: str, end_time: str) -> List[str]:
    """按时间范围过滤日志行"""
    try:
        st = datetime.strptime(start_time, '%Y-%m-%d %H:%M')
        et = datetime.strptime(end_time, '%Y-%m-%d %H:%M')
    except ValueError:
        return lines

    result = []
    for line in lines:
        lt = parse_line_time(line)
        if lt is None:
            # 没有时间戳的行，如果在时间范围内就保留
            if result:  # 只有在已有匹配行之后才保留上下文行
                result.append(line)
            continue
        if st <= lt <= et:
            result.append(line)
        elif lt > et:
            break
    return result


def filter_lines_by_keyword(lines: List[str], keyword: str) -> List[str]:
    """按关键字过滤日志行"""
    return [line for line in lines if keyword in line]


# ==================== 本地日志采集 ====================

def collect_local(source: dict, mode: str, start_time: str = None,
                  end_time: str = None, keyword: str = None) -> dict:
    """
    采集本地日志
    source: {name, log_paths: [...]}
    """
    folder = source.get('log_paths', '')
    if not folder:
        return {'source_name': source['name'], 'error': '未配置日志路径', 'lines': []}

    # folder 可能是文件夹路径，找到对应的日志文件
    all_lines = []
    files_read = []

    if os.path.isdir(folder):
        # 按天滚动的日志：根据时间范围定位文件
        log_files = _locate_local_files(folder, start_time, end_time)
    elif os.path.isfile(folder):
        log_files = [folder]
    else:
        # 可能是具体文件路径的列表（JSON数组）
        try:
            paths = json.loads(folder) if isinstance(folder, str) else folder
            log_files = [p for p in paths if os.path.isfile(p)]
        except (json.JSONDecodeError, TypeError):
            log_files = []

    for fpath in log_files:
        try:
            with open(fpath, 'r', encoding='utf-8', errors='ignore') as f:
                lines = f.readlines()
            all_lines.extend(lines)
            files_read.append(os.path.basename(fpath))
        except Exception as e:
            all_lines.append(f"[读取失败] {fpath}: {e}\n")

    # 过滤
    if mode in ('time', 'both') and start_time and end_time:
        all_lines = filter_lines_by_time(all_lines, start_time, end_time)
    if mode in ('keyword', 'both') and keyword:
        all_lines = filter_lines_by_keyword(all_lines, keyword)

    return {
        'source_name': source['name'],
        'source_type': 'local',
        'files_read': files_read,
        'total_lines': len(all_lines),
        'lines': all_lines[:2000],  # 限制最大行数
        'truncated': len(all_lines) > 2000,
    }


def _locate_local_files(folder: str, start_time: str = None, end_time: str = None) -> List[str]:
    """根据时间范围定位本地日志文件（按天滚动）"""
    all_files = sorted(glob.glob(os.path.join(folder, '*.log')))

    if not start_time or not end_time:
        return all_files

    try:
        st = datetime.strptime(start_time, '%Y-%m-%d %H:%M')
        et = datetime.strptime(end_time, '%Y-%m-%d %H:%M')
    except ValueError:
        return all_files

    # 匹配文件名中的日期
    date_pattern = re.compile(r'(\d{4}-\d{2}-\d{2})')
    matched = []
    for f in all_files:
        m = date_pattern.search(os.path.basename(f))
        if m:
            try:
                file_date = datetime.strptime(m.group(1), '%Y-%m-%d')
                if st.date() <= file_date.date() <= et.date():
                    matched.append(f)
            except ValueError:
                continue
        else:
            # 没有时间信息的文件也包含（可能是当前活跃日志）
            matched.append(f)

    return matched if matched else all_files


# ==================== SSH 日志采集 ====================

def collect_ssh(source: dict, mode: str, start_time: str = None,
                end_time: str = None, keyword: str = None) -> dict:
    """
    采集 SSH 远程日志
    source: {name, host, port, username, password, key_path, log_paths: [...]}
    """
    host = source.get('host', '')
    port = source.get('port', 22)
    username = source.get('username', '')
    password = source.get('password', '')
    key_path = source.get('key_path', '')

    # 解析日志路径列表
    try:
        log_paths = json.loads(source.get('log_paths', '[]'))
    except (json.JSONDecodeError, TypeError):
        log_paths = [source.get('log_paths', '')] if source.get('log_paths') else []

    if not log_paths:
        return {'source_name': source['name'], 'error': '未配置日志路径', 'lines': []}

    # 构建 SSH 命令
    all_lines = []
    files_read = []

    try:
        client = _ssh_connect(host, port, username, password, key_path)
    except Exception as e:
        return {'source_name': source['name'], 'error': f'SSH连接失败: {e}', 'lines': []}

    try:
        for log_path in log_paths:
            log_path = log_path.strip()
            if not log_path:
                continue

            cmd = _build_ssh_cmd(log_path, mode, start_time, end_time, keyword)
            try:
                stdin, stdout, stderr = client.exec_command(cmd, timeout=30)
                output = stdout.read().decode('utf-8', errors='ignore')
                err = stderr.read().decode('utf-8', errors='ignore')

                if output:
                    lines = output.split('\n')
                    all_lines.extend([l + '\n' for l in lines if l])
                    files_read.append(log_path)
                elif err:
                    all_lines.append(f"[命令错误] {log_path}: {err}\n")
            except Exception as e:
                all_lines.append(f"[执行失败] {log_path}: {e}\n")
    finally:
        client.close()

    return {
        'source_name': source['name'],
        'source_type': 'ssh',
        'host': host,
        'files_read': files_read,
        'total_lines': len(all_lines),
        'lines': all_lines[:2000],
        'truncated': len(all_lines) > 2000,
    }


def _ssh_connect(host, port, username, password, key_path) -> paramiko.SSHClient:
    """建立 SSH 连接"""
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    connect_kwargs = {
        'hostname': host,
        'port': port,
        'username': username,
        'timeout': 10,
    }

    if key_path and os.path.isfile(key_path):
        connect_kwargs['key_filename'] = key_path
    elif password:
        connect_kwargs['password'] = password

    client.connect(**connect_kwargs)
    return client


def _build_ssh_cmd(log_path: str, mode: str, start_time: str = None,
                   end_time: str = None, keyword: str = None) -> str:
    """构建 SSH 远程执行命令"""
    if mode == 'keyword' and keyword:
        # 纯关键字模式
        return f'grep "{keyword}" {log_path}'
    elif mode == 'time' and start_time and end_time:
        # 纯时间模式：用 awk 按行首时间戳截取
        st = start_time.replace(' ', 'T') if ' ' in start_time else start_time
        et = end_time.replace(' ', 'T') if ' ' in end_time else end_time
        return f'awk \'$1 >= "{st}" && $1 <= "{et}"\' {log_path}'
    elif mode == 'both' and keyword:
        # 组合模式：先 grep 再按时间过滤
        cmd = f'grep "{keyword}" {log_path}'
        if start_time and end_time:
            st = start_time.replace(' ', 'T') if ' ' in start_time else start_time
            et = end_time.replace(' ', 'T') if ' ' in end_time else end_time
            cmd += f' | awk \'$1 >= "{st}" && $1 <= "{et}"\''
        return cmd
    else:
        # 默认：cat 全部
        return f'cat {log_path}'


def test_ssh_connection(source: dict) -> dict:
    """测试 SSH 连接"""
    try:
        client = _ssh_connect(
            source.get('host', ''),
            source.get('port', 22),
            source.get('username', ''),
            source.get('password', ''),
            source.get('key_path', ''),
        )
        stdin, stdout, stderr = client.exec_command('echo ok', timeout=5)
        result = stdout.read().decode().strip()
        client.close()
        return {'ok': result == 'ok'}
    except Exception as e:
        return {'ok': False, 'error': str(e)}
