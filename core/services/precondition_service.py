# core/services/precondition_service.py — 前置条件检查执行服务
import json
import re
import httpx
from typing import Dict, Any, Optional


# ==================== 变量替换 ====================

def substitute_vars(text: str, step_results: dict) -> str:
    """替换 {{stepN.result}} 变量"""
    if not text:
        return text
    pattern = re.compile(r'\{\{step(\d+)\.result\}\}')
    def replacer(m):
        idx = int(m.group(1))
        return str(step_results.get(idx, ''))
    return pattern.sub(replacer, text)


# ==================== 断言逻辑 ====================

def evaluate_assertion(actual_value: Any, assertion: str, expected: str = None) -> dict:
    """
    评估断言
    返回: {passed: bool, actual: str, message: str}
    """
    actual_str = str(actual_value) if actual_value is not None else ''

    if assertion == 'not_empty':
        passed = actual_value is not None and actual_str.strip() != '' and actual_str != 'None'
        return {'passed': passed, 'actual': actual_str or '(空)',
                'message': '有值' if passed else '值为空'}

    elif assertion == 'equals':
        passed = actual_str.strip() == expected.strip() if expected else False
        return {'passed': passed, 'actual': actual_str,
                'message': f'等于 {expected}' if passed else f'实际 {actual_str} != 期望 {expected}'}

    elif assertion == 'contains':
        passed = expected in actual_str if expected else False
        return {'passed': passed, 'actual': actual_str,
                'message': f'包含 {expected}' if passed else f'{actual_str} 不包含 {expected}'}

    elif assertion == 'has_rows':
        try:
            count = int(actual_value)
            passed = count > 0
            return {'passed': passed, 'actual': str(count),
                    'message': f'{count} 行' if passed else '无数据'}
        except (ValueError, TypeError):
            return {'passed': False, 'actual': actual_str, 'message': '无法判断行数'}

    elif assertion == 'value >=':
        try:
            threshold = float(expected) if expected else 0
            actual_num = float(actual_value)
            passed = actual_num >= threshold
            return {'passed': passed, 'actual': str(actual_num),
                    'message': f'{actual_num} >= {threshold}' if passed else f'{actual_num} < {threshold}'}
        except (ValueError, TypeError):
            return {'passed': False, 'actual': actual_str, 'message': '无法进行数值比较'}

    elif assertion == 'status_code':
        try:
            expected_code = int(expected) if expected else 200
            actual_code = int(actual_value)
            passed = actual_code == expected_code
            return {'passed': passed, 'actual': str(actual_code),
                    'message': f'状态码 {actual_code}' if passed else f'状态码 {actual_code} != {expected_code}'}
        except (ValueError, TypeError):
            return {'passed': False, 'actual': actual_str, 'message': '无法判断状态码'}

    else:
        return {'passed': False, 'actual': actual_str, 'message': f'未知断言类型: {assertion}'}


# ==================== DB 检查 ====================

def _connect_db(config: dict):
    """建立数据库连接，返回 (conn, cursor) 或抛异常"""
    db_type = config.get('db_type', 'postgresql')

    if db_type in ('postgresql', 'highgo'):
        import psycopg2
        conn = psycopg2.connect(
            host=config.get('host', 'localhost'),
            port=int(config.get('port', 5432)),
            dbname=config.get('dbname', ''),
            user=config.get('user', ''),
            password=config.get('password', ''),
        )
        conn.autocommit = True
        cur = conn.cursor()
        return conn, cur

    elif db_type == 'mysql':
        import pymysql
        conn = pymysql.connect(
            host=config.get('host', 'localhost'),
            port=int(config.get('port', 3306)),
            database=config.get('dbname', ''),
            user=config.get('user', ''),
            password=config.get('password', ''),
            charset='utf8mb4',
        )
        cur = conn.cursor()
        return conn, cur

    elif db_type == 'sqlite':
        import sqlite3
        db_path = config.get('dbname', '')
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        return conn, cur

    elif db_type == 'dm':
        try:
            import dmPython
            conn = dmPython.connect(
                user=config.get('user', ''),
                password=config.get('password', ''),
                server=config.get('host', 'localhost'),
                port=int(config.get('port', 5236)),
            )
            cur = conn.cursor()
            return conn, cur
        except ImportError:
            raise RuntimeError('dmPython 驱动未安装')

    else:
        raise RuntimeError(f'不支持的数据库类型: {db_type}')


def execute_db_check(config: dict, step_results: dict) -> dict:
    """
    执行 DB 检查（支持多断言）
    config: {db_type, host, port, dbname, user, password, sql, assertions: [{field, assertion, expected}]}
    兼容旧格式: {db_type, ..., sql, assertion, expected}
    """
    sql = substitute_vars(config.get('sql', ''), step_results)

    # 兼容新旧格式
    assertions = config.get('assertions')
    if not assertions:
        # 旧格式：单个断言
        assertions = [{
            'field': '',
            'assertion': config.get('assertion', 'not_empty'),
            'expected': config.get('expected', ''),
        }]

    conn = None
    try:
        conn, cur = _connect_db(config)
        cur.execute(sql)
        rows = cur.fetchall()
        # 获取列名
        col_names = [desc[0] for desc in cur.description] if cur.description else []
        cur.close()

        # 对每个断言分别评估
        assertion_results = []
        all_passed = True
        for ast in assertions:
            field = ast.get('field', '').strip()
            ast_type = ast.get('assertion', 'not_empty')
            expected = ast.get('expected', '')

            # 根据 field 确定实际值
            if field == '' or field == 'row_count':
                # 默认用行数
                actual_value = len(rows)
            elif field == 'first_value':
                actual_value = rows[0][0] if rows else None
            elif field in col_names:
                # 按列名取第一行
                idx = col_names.index(field)
                actual_value = rows[0][idx] if rows else None
            else:
                actual_value = len(rows)

            result = evaluate_assertion(actual_value, ast_type, expected)
            label = field if field else 'row_count'
            assertion_results.append({
                'field': label,
                'assertion': ast_type,
                'expected': expected,
                **result,
            })
            if not result['passed']:
                all_passed = False

        return {
            'passed': all_passed,
            'assertions': assertion_results,
            'actual': assertion_results[0]['actual'] if assertion_results else '',
            'message': '; '.join(a['message'] for a in assertion_results),
        }

    except Exception as e:
        return {'passed': False, 'actual': '', 'message': f'执行失败: {str(e)}', 'assertions': []}
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass


# ==================== 接口检查 ====================

def execute_api_check(config: dict, step_results: dict) -> dict:
    """
    执行接口检查（支持多断言）
    config: {url, method, headers, body, assertions: [{field, assertion, expected}]}
    兼容旧格式: {url, ..., assertion_field, assertion, expected}
    """
    url = substitute_vars(config.get('url', ''), step_results)
    method = config.get('method', 'GET').upper()

    # 解析 headers
    headers_raw = config.get('headers', {})
    if isinstance(headers_raw, str):
        try:
            headers_raw = json.loads(headers_raw)
        except json.JSONDecodeError:
            headers_raw = {}

    # 替换 headers 中的变量
    headers = {}
    for k, v in headers_raw.items():
        headers[substitute_vars(str(k), step_results)] = substitute_vars(str(v), step_results)

    body = substitute_vars(config.get('body', ''), step_results)

    # 兼容新旧格式
    assertions = config.get('assertions')
    if not assertions:
        assertions = [{
            'field': config.get('assertion_field', ''),
            'assertion': config.get('assertion', 'not_empty'),
            'expected': config.get('expected', ''),
        }]

    try:
        # 发送请求
        kwargs = {'headers': headers, 'timeout': 15}
        if method in ('POST', 'PUT', 'PATCH') and body:
            kwargs['content'] = body
            if 'Content-Type' not in headers:
                headers['Content-Type'] = 'application/json'
                kwargs['headers'] = headers

        resp = httpx.request(method, url, **kwargs)

        # 解析响应 JSON
        try:
            resp_json = resp.json()
        except Exception:
            resp_json = None

        # 对每个断言分别评估
        assertion_results = []
        all_passed = True
        for ast in assertions:
            field = ast.get('field', '').strip()
            ast_type = ast.get('assertion', 'not_empty')
            expected = ast.get('expected', '')

            if ast_type == 'status_code':
                result = evaluate_assertion(resp.status_code, ast_type, expected)
            elif resp_json is None:
                result = {'passed': False, 'actual': resp.text[:200], 'message': '响应不是有效 JSON'}
            else:
                actual_value = extract_json_path(resp_json, field)
                result = evaluate_assertion(actual_value, ast_type, expected)

            label = field if field else 'status_code' if ast_type == 'status_code' else ''
            assertion_results.append({
                'field': label,
                'assertion': ast_type,
                'expected': expected,
                **result,
            })
            if not result['passed']:
                all_passed = False

        return {
            'passed': all_passed,
            'assertions': assertion_results,
            'actual': assertion_results[0]['actual'] if assertion_results else '',
            'message': '; '.join(a['message'] for a in assertion_results),
        }

    except httpx.TimeoutException:
        return {'passed': False, 'actual': '', 'message': '请求超时', 'assertions': []}
    except httpx.ConnectError:
        return {'passed': False, 'actual': '', 'message': f'连接失败: {url}', 'assertions': []}
    except Exception as e:
        return {'passed': False, 'actual': '', 'message': f'执行失败: {str(e)}', 'assertions': []}


def extract_json_path(data: Any, path: str) -> Any:
    """
    从 JSON 数据中按 path 提取值
    支持: data.field, data.list[0].name
    """
    if not path:
        return data

    parts = re.split(r'\.', path)
    current = data

    for part in parts:
        if current is None:
            return None

        # 处理数组索引: field[0]
        array_match = re.match(r'^(\w+)\[(\d+)\]$', part)
        if array_match:
            field = array_match.group(1)
            index = int(array_match.group(2))
            if isinstance(current, dict):
                current = current.get(field)
            if isinstance(current, list) and index < len(current):
                current = current[index]
            else:
                return None
        else:
            if isinstance(current, dict):
                current = current.get(part)
            else:
                return None

    return current


# ==================== 日志检查 ====================

def execute_log_check(config: dict, step_results: dict) -> dict:
    """
    执行日志检查（本地 + SSH 远程）
    config: {source_type, log_path, keyword, assertions: [{assertion, expected}], 
             host, port, username, password, key_path}
    支持日期变量: {date} = 今天日期, {yesterday} = 昨天日期
    """
    from datetime import datetime, timedelta
    import re
    import os

    source_type = config.get('source_type', 'local')
    log_path = config.get('log_path', '')
    keyword = substitute_vars(config.get('keyword', ''), step_results)

    # 替换日期变量
    today = datetime.now()
    yesterday = today - timedelta(days=1)
    log_path = log_path.replace('{date}', today.strftime('%Y-%m-%d'))
    log_path = log_path.replace('{yesterday}', yesterday.strftime('%Y-%m-%d'))

    # 兼容新旧格式
    assertions = config.get('assertions')
    if not assertions:
        assertions = [{
            'assertion': config.get('assertion', 'contains'),
            'expected': config.get('expected', keyword),
        }]

    try:
        # 获取日志内容
        if source_type == 'ssh':
            content = _read_log_via_ssh(config, log_path)
            if content is None:
                return {
                    'passed': False,
                    'actual': '',
                    'message': f'SSH 连接失败或文件不存在: {log_path}',
                    'assertions': [],
                }
        else:
            # 本地文件
            if not os.path.exists(log_path):
                return {
                    'passed': False,
                    'actual': '',
                    'message': f'日志文件不存在: {log_path}',
                    'assertions': [],
                }
            with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()

        # 对每个断言分别评估
        assertion_results = []
        all_passed = True

        for ast in assertions:
            ast_type = ast.get('assertion', 'contains')
            expected = substitute_vars(ast.get('expected', ''), step_results)

            if ast_type == 'contains':
                passed = expected in content
                actual = '找到' if passed else '未找到'
                message = f'包含 "{expected}"' if passed else f'不包含 "{expected}"'

            elif ast_type == 'not_contains':
                passed = expected not in content
                actual = '未找到' if passed else '找到'
                message = f'不包含 "{expected}"' if passed else f'包含了 "{expected}"'

            elif ast_type == 'regex':
                try:
                    match = re.search(expected, content)
                    passed = match is not None
                    actual = match.group(0) if match else '未匹配'
                    message = f'匹配 "{expected}"' if passed else f'不匹配 "{expected}"'
                except re.error as e:
                    passed = False
                    actual = ''
                    message = f'正则错误: {e}'

            elif ast_type == 'line_count':
                # 统计包含关键字的行数
                lines = content.split('\n')
                count = sum(1 for line in lines if expected in line)
                try:
                    threshold = int(ast.get('expected_value', '1'))
                    passed = count >= threshold
                    actual = str(count)
                    message = f'{count} 行 >= {threshold}' if passed else f'{count} 行 < {threshold}'
                except ValueError:
                    passed = False
                    actual = str(count)
                    message = f'{count} 行，阈值无效'

            else:
                passed = False
                actual = ''
                message = f'未知断言类型: {ast_type}'

            assertion_results.append({
                'field': keyword or 'log',
                'assertion': ast_type,
                'expected': expected,
                'passed': passed,
                'actual': actual,
                'message': message,
            })
            if not passed:
                all_passed = False

        source_label = f'SSH:{config.get("host", "")}' if source_type == 'ssh' else '本地'
        return {
            'passed': all_passed,
            'assertions': assertion_results,
            'actual': f'{source_label} {log_path} ({len(content)} 字节)',
            'message': '; '.join(a['message'] for a in assertion_results),
        }

    except Exception as e:
        return {'passed': False, 'actual': '', 'message': f'执行失败: {str(e)}', 'assertions': []}


def _read_log_via_ssh(config: dict, log_path: str) -> Optional[str]:
    """通过 SSH 读取远程日志文件内容"""
    import paramiko

    host = config.get('host', '')
    port = int(config.get('port', 22))
    username = config.get('username', '')
    password = config.get('password', '')
    key_path = config.get('key_path', '')

    try:
        # 建立 SSH 连接
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        connect_kwargs = {
            'hostname': host,
            'port': port,
            'username': username,
            'timeout': 10,
        }
        if key_path:
            connect_kwargs['key_filename'] = key_path
        elif password:
            connect_kwargs['password'] = password

        client.connect(**connect_kwargs)

        # 检查文件是否存在并读取
        cmd = f'cat "{log_path}" 2>/dev/null'
        stdin, stdout, stderr = client.exec_command(cmd, timeout=30)
        content = stdout.read().decode('utf-8', errors='ignore')
        exit_code = stdout.channel.recv_exit_status()

        client.close()

        if exit_code != 0 or not content:
            return None
        return content

    except Exception:
        return None


# ==================== 统一执行入口 ====================

def execute_check(check_type: str, config: dict, step_results: dict) -> dict:
    """根据类型执行对应检查"""
    if check_type == 'db':
        return execute_db_check(config, step_results)
    elif check_type == 'api':
        return execute_api_check(config, step_results)
    elif check_type == 'log':
        return execute_log_check(config, step_results)
    else:
        return {'passed': False, 'actual': '', 'message': f'未知检查类型: {check_type}'}
