# tools/precondition.py — 前置条件检查器
import json
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify

from core.models.case_model import PreconditionGroup, PreconditionCheck
from core.services.precondition_service import execute_check

TOOL_META = {
    "name": "前置条件检查",
    "icon": "✅",
    "category": "测试工具",
    "description": "检查数据库/接口前置条件，确认环境就绪",
    "sort": 3,
    "endpoint": "precondition.index",
}

tool_bp = Blueprint('precondition', __name__, url_prefix='/tools/precondition')


# ==================== 页面入口 ====================

@tool_bp.route('/')
def index():
    from app import get_db
    db = next(get_db())
    groups = db.query(PreconditionGroup).order_by(PreconditionGroup.sort_order).all()
    checks = db.query(PreconditionCheck).order_by(PreconditionCheck.sort_order).all()
    db.close()

    # 按组组织检查项
    group_checks = {}
    for c in checks:
        if c.group_id not in group_checks:
            group_checks[c.group_id] = []
        group_checks[c.group_id].append(c)

    return render_template('tools/precondition.html',
                           groups=groups, group_checks=group_checks)


# ==================== 检查组管理 ====================

@tool_bp.route('/group/add', methods=['POST'])
def group_add():
    from app import get_db
    db = next(get_db())
    name = request.form.get('name', '').strip()
    if not name:
        flash('请填写组名称', 'danger')
        db.close()
        return redirect(url_for('precondition.index'))

    group = PreconditionGroup(
        name=name,
        description=request.form.get('description', '').strip(),
        sort_order=int(request.form.get('sort_order', 0) or 0),
    )
    db.add(group)
    db.commit()
    flash(f'检查组「{name}」已创建', 'success')
    db.close()
    return redirect(url_for('precondition.index'))


@tool_bp.route('/group/<int:group_id>/edit', methods=['POST'])
def group_edit(group_id):
    from app import get_db
    db = next(get_db())
    group = db.query(PreconditionGroup).get(group_id)
    if not group:
        flash('检查组不存在', 'danger')
        db.close()
        return redirect(url_for('precondition.index'))

    group.name = request.form.get('name', '').strip() or group.name
    group.description = request.form.get('description', '').strip()
    group.sort_order = int(request.form.get('sort_order', 0) or 0)
    db.commit()
    flash(f'检查组「{group.name}」已更新', 'success')
    db.close()
    return redirect(url_for('precondition.index'))


@tool_bp.route('/group/<int:group_id>/delete', methods=['POST'])
def group_delete(group_id):
    from app import get_db
    db = next(get_db())
    group = db.query(PreconditionGroup).get(group_id)
    if group:
        # 删除组内所有检查项
        db.query(PreconditionCheck).filter(PreconditionCheck.group_id == group_id).delete()
        db.delete(group)
        db.commit()
        flash(f'检查组「{group.name}」已删除', 'success')
    db.close()
    return redirect(url_for('precondition.index'))


# ==================== 检查项管理 ====================

@tool_bp.route('/check/add', methods=['POST'])
def check_add():
    from app import get_db
    db = next(get_db())

    group_id = request.form.get('group_id')
    name = request.form.get('name', '').strip()
    check_type = request.form.get('check_type', 'db')

    if not group_id or not name:
        flash('请填写完整信息', 'danger')
        db.close()
        return redirect(url_for('precondition.index'))

    # 构建 config JSON
    config = _build_config_from_form(request.form, check_type)

    check = PreconditionCheck(
        group_id=int(group_id),
        name=name,
        check_type=check_type,
        config=json.dumps(config, ensure_ascii=False),
        expected=request.form.get('expected', '').strip(),
        sort_order=int(request.form.get('sort_order', 0) or 0),
    )
    db.add(check)
    db.commit()
    flash(f'检查项「{name}」已添加', 'success')
    db.close()
    return redirect(url_for('precondition.index'))


@tool_bp.route('/check/<int:check_id>/edit', methods=['POST'])
def check_edit(check_id):
    from app import get_db
    db = next(get_db())
    check = db.query(PreconditionCheck).get(check_id)
    if not check:
        flash('检查项不存在', 'danger')
        db.close()
        return redirect(url_for('precondition.index'))

    check.name = request.form.get('name', '').strip() or check.name
    check.check_type = request.form.get('check_type', check.check_type)
    check.expected = request.form.get('expected', '').strip()
    check.sort_order = int(request.form.get('sort_order', 0) or 0)
    check.config = json.dumps(
        _build_config_from_form(request.form, check.check_type),
        ensure_ascii=False
    )
    db.commit()
    flash(f'检查项「{check.name}」已更新', 'success')
    db.close()
    return redirect(url_for('precondition.index'))


@tool_bp.route('/check/<int:check_id>/delete', methods=['POST'])
def check_delete(check_id):
    from app import get_db
    db = next(get_db())
    check = db.query(PreconditionCheck).get(check_id)
    if check:
        db.delete(check)
        db.commit()
        flash(f'检查项「{check.name}」已删除', 'success')
    db.close()
    return redirect(url_for('precondition.index'))


# ==================== 检查项 API（编辑回填） ====================

@tool_bp.route('/check/<int:check_id>/data')
def check_data(check_id):
    """返回检查项数据（JSON），用于编辑回填"""
    from app import get_db
    db = next(get_db())
    check = db.query(PreconditionCheck).get(check_id)
    if not check:
        db.close()
        return jsonify({'error': 'not found'}), 404

    config = json.loads(check.config) if check.config else {}
    db.close()
    return jsonify({
        'id': check.id,
        'group_id': check.group_id,
        'name': check.name,
        'check_type': check.check_type,
        'expected': check.expected or '',
        'sort_order': check.sort_order or 0,
        'config': config,
    })


# ==================== 执行检查 ====================

@tool_bp.route('/execute', methods=['POST'])
def execute():
    """执行检查（整组或全部）"""
    from app import get_db
    db = next(get_db())

    group_id = request.form.get('group_id')  # 为空则执行全部
    check_id = request.form.get('check_id')  # 单条执行

    results = []
    step_results = {}

    if check_id:
        # 单条执行
        check = db.query(PreconditionCheck).get(int(check_id))
        if check:
            config = json.loads(check.config) if check.config else {}
            result = execute_check(check.check_type, config, step_results)
            results.append({
                'check_id': check.id,
                'name': check.name,
                'type': check.check_type,
                **result,
            })
            if result.get('passed'):
                step_results[1] = result.get('actual', '')
    else:
        # 组执行或全部执行
        query = db.query(PreconditionCheck)
        if group_id:
            query = query.filter(PreconditionCheck.group_id == int(group_id))
        checks = query.order_by(PreconditionCheck.sort_order).all()

        step_idx = 1
        for check in checks:
            config = json.loads(check.config) if check.config else {}
            result = execute_check(check.check_type, config, step_results)
            results.append({
                'check_id': check.id,
                'name': check.name,
                'type': check.check_type,
                **result,
            })
            if result.get('passed'):
                step_results[step_idx] = result.get('actual', '')
            step_idx += 1

    db.close()
    return jsonify({'results': results})


# ==================== 辅助函数 ====================

def _build_config_from_form(form, check_type: str) -> dict:
    """从表单构建 config JSON（支持多断言）"""
    # 收集断言列表（表单字段名: assertion_0_field, assertion_0_assertion, assertion_0_expected ...）
    assertions = []
    idx = 0
    while True:
        ast_type = form.get(f'assertion_{idx}_assertion')
        if ast_type is None:
            break
        assertions.append({
            'field': form.get(f'assertion_{idx}_field', '').strip(),
            'assertion': ast_type,
            'expected': form.get(f'assertion_{idx}_expected', '').strip(),
        })
        idx += 1

    # 兼容：如果没有断言（旧表单），尝试读单断言字段
    if not assertions:
        assertions = [{
            'field': form.get('assertion_field', '').strip(),
            'assertion': form.get('assertion', 'not_empty'),
            'expected': form.get('assertion_expected', '').strip(),
        }]

    if check_type == 'db':
        return {
            'db_type': form.get('db_type', 'postgresql'),
            'host': form.get('host', '').strip(),
            'port': form.get('port', '').strip(),
            'dbname': form.get('dbname', '').strip(),
            'user': form.get('user', '').strip(),
            'password': form.get('password', '').strip(),
            'sql': form.get('sql', '').strip(),
            'assertions': assertions,
        }
    elif check_type == 'api':
        # 解析 headers
        headers = {}
        headers_raw = form.get('api_headers', '').strip()
        if headers_raw:
            for line in headers_raw.split('\n'):
                if ':' in line:
                    k, v = line.split(':', 1)
                    headers[k.strip()] = v.strip()

        return {
            'url': form.get('api_url', '').strip(),
            'method': form.get('api_method', 'GET'),
            'headers': headers,
            'body': form.get('api_body', '').strip(),
            'assertions': assertions,
        }
    elif check_type == 'log':
        config = {
            'source_type': form.get('log_source_type', 'local'),
            'log_path': form.get('log_path', '').strip(),
            'keyword': form.get('log_keyword', '').strip(),
            'assertions': assertions,
        }
        # SSH 配置（仅当 source_type=ssh 时）
        if config['source_type'] == 'ssh':
            config['host'] = form.get('ssh_host', '').strip()
            config['port'] = form.get('ssh_port', '22').strip()
            config['username'] = form.get('ssh_username', '').strip()
            config['password'] = form.get('ssh_password', '').strip()
            config['key_path'] = form.get('ssh_key_path', '').strip()
        return config
    return {}
