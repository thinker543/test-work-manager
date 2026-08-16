# tools/log_collector.py — 日志采集工具
import json
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, Response
from datetime import datetime

from core.models.case_model import LogSource, LogCollection

TOOL_META = {
    "name": "日志采集",
    "icon": "📋",
    "category": "运维工具",
    "description": "从本地/SSH远程采集日志，支持时间和关键字过滤",
    "sort": 2,
    "endpoint": "log_collector.index",
}

tool_bp = Blueprint('log_collector', __name__, url_prefix='/tools/log-collector')


# ==================== 页面入口 ====================

@tool_bp.route('/')
def index():
    from app import get_db
    db = next(get_db())
    sources = db.query(LogSource).order_by(LogSource.created_at.desc()).all()
    collections = db.query(LogCollection).order_by(LogCollection.created_at.desc()).limit(50).all()
    db.close()
    return render_template('tools/log_collector.html', sources=sources, collections=collections)


# ==================== 日志源管理 ====================

@tool_bp.route('/source/add', methods=['POST'])
def source_add():
    from app import get_db
    db = next(get_db())

    name = request.form.get('name', '').strip()
    source_type = request.form.get('source_type', 'local')
    log_paths_raw = request.form.get('log_paths', '').strip()

    if not name:
        flash('请填写名称', 'danger')
        return redirect(url_for('log_collector.index'))

    # 解析日志路径（每行一个路径）
    paths = [p.strip() for p in log_paths_raw.split('\n') if p.strip()]
    log_paths_json = json.dumps(paths, ensure_ascii=False)

    source = LogSource(
        name=name,
        source_type=source_type,
        host=request.form.get('host', '').strip() or None,
        port=int(request.form.get('port', 22) or 22),
        username=request.form.get('username', '').strip() or None,
        password=request.form.get('password', '').strip() or None,
        key_path=request.form.get('key_path', '').strip() or None,
        log_paths=log_paths_json,
    )
    db.add(source)
    db.commit()
    flash(f'日志源「{name}」已添加', 'success')
    db.close()
    return redirect(url_for('log_collector.index'))


@tool_bp.route('/source/<int:source_id>/edit', methods=['POST'])
def source_edit(source_id):
    from app import get_db
    db = next(get_db())

    source = db.query(LogSource).get(source_id)
    if not source:
        flash('日志源不存在', 'danger')
        db.close()
        return redirect(url_for('log_collector.index'))

    source.name = request.form.get('name', '').strip() or source.name
    source.host = request.form.get('host', '').strip() or None
    source.port = int(request.form.get('port', 22) or 22)
    source.username = request.form.get('username', '').strip() or None
    source.password = request.form.get('password', '').strip() or source.password
    source.key_path = request.form.get('key_path', '').strip() or None

    log_paths_raw = request.form.get('log_paths', '').strip()
    paths = [p.strip() for p in log_paths_raw.split('\n') if p.strip()]
    source.log_paths = json.dumps(paths, ensure_ascii=False)

    db.commit()
    flash(f'日志源「{source.name}」已更新', 'success')
    db.close()
    return redirect(url_for('log_collector.index'))


@tool_bp.route('/source/<int:source_id>/delete', methods=['POST'])
def source_delete(source_id):
    from app import get_db
    db = next(get_db())

    source = db.query(LogSource).get(source_id)
    if source:
        db.delete(source)
        db.commit()
        flash(f'日志源「{source.name}」已删除', 'success')
    db.close()
    return redirect(url_for('log_collector.index'))


@tool_bp.route('/source/<int:source_id>/test', methods=['POST'])
def source_test(source_id):
    """测试 SSH 连接"""
    from app import get_db
    from core.services.log_collect_service import test_ssh_connection

    db = next(get_db())
    source = db.query(LogSource).get(source_id)
    if not source:
        return jsonify({'ok': False, 'error': '日志源不存在'})

    if source.source_type != 'ssh':
        # 本地源测试：检查路径是否存在
        import os
        paths = json.loads(source.log_paths) if source.log_paths else []
        existing = [p for p in paths if os.path.exists(p)]
        db.close()
        if existing:
            return jsonify({'ok': True, 'msg': f'路径可访问: {", ".join(existing)}'})
        else:
            return jsonify({'ok': False, 'error': '日志路径不可访问'})

    result = test_ssh_connection({
        'host': source.host,
        'port': source.port,
        'username': source.username,
        'password': source.password,
        'key_path': source.key_path,
    })
    db.close()

    if result['ok']:
        return jsonify({'ok': True, 'msg': 'SSH 连接成功'})
    else:
        return jsonify({'ok': False, 'error': result.get('error', '连接失败')})


# ==================== 日志采集 ====================

@tool_bp.route('/collect', methods=['POST'])
def collect():
    from app import get_db
    from core.services.log_collect_service import collect_local, collect_ssh

    db = next(get_db())

    source_ids = request.form.getlist('source_ids')
    mode = request.form.get('mode', 'time')
    start_time = request.form.get('start_time', '').strip()
    end_time = request.form.get('end_time', '').strip()
    keyword = request.form.get('keyword', '').strip()

    if not source_ids:
        flash('请至少选择一个日志源', 'danger')
        db.close()
        return redirect(url_for('log_collector.index'))

    # 创建采集记录
    collection = LogCollection(
        source_ids=json.dumps(source_ids),
        mode=mode,
        start_time=start_time or None,
        end_time=end_time or None,
        keyword=keyword or None,
        status='running',
    )
    db.add(collection)
    db.commit()

    # 执行采集
    all_results = []
    has_error = False

    for sid in source_ids:
        source = db.query(LogSource).get(int(sid))
        if not source:
            all_results.append({'source_name': f'ID={sid}', 'error': '日志源不存在', 'lines': []})
            continue

        source_dict = {
            'name': source.name,
            'source_type': source.source_type,
            'host': source.host,
            'port': source.port,
            'username': source.username,
            'password': source.password,
            'key_path': source.key_path,
            'log_paths': source.log_paths,
        }

        try:
            if source.source_type == 'local':
                result = collect_local(source_dict, mode, start_time, end_time, keyword)
            else:
                result = collect_ssh(source_dict, mode, start_time, end_time, keyword)
            all_results.append(result)
        except Exception as e:
            all_results.append({
                'source_name': source.name,
                'error': str(e),
                'lines': [],
            })
            has_error = True

    # 保存结果
    collection.results = json.dumps(all_results, ensure_ascii=False)
    collection.status = 'failed' if has_error else 'done'
    db.commit()

    db.close()
    return redirect(url_for('log_collector.index'))


# ==================== 采集历史 ====================

@tool_bp.route('/collection/<int:collection_id>')
def collection_detail(collection_id):
    from app import get_db
    db = next(get_db())
    collection = db.query(LogCollection).get(collection_id)
    if not collection:
        flash('采集记录不存在', 'danger')
        db.close()
        return redirect(url_for('log_collector.index'))

    results = json.loads(collection.results) if collection.results else []
    db.close()
    return render_template('tools/log_collector.html',
                           sources=db.query(LogSource).all(),
                           collections=db.query(LogCollection).order_by(LogCollection.created_at.desc()).limit(50).all(),
                           detail=collection, detail_results=results)


@tool_bp.route('/collection/<int:collection_id>/download/<int:result_index>')
def collection_download(collection_id, result_index):
    """下载单个采集结果"""
    from app import get_db
    db = next(get_db())
    collection = db.query(LogCollection).get(collection_id)
    if not collection or not collection.results:
        flash('记录不存在', 'danger')
        db.close()
        return redirect(url_for('log_collector.index'))

    results = json.loads(collection.results)
    if result_index >= len(results):
        flash('结果索引无效', 'danger')
        db.close()
        return redirect(url_for('log_collector.index'))

    result = results[result_index]
    content = ''.join(result.get('lines', []))
    source_name = result.get('source_name', 'unknown')

    db.close()
    return Response(
        content,
        mimetype='text/plain',
        headers={'Content-Disposition': f'attachment; filename="{source_name}_log.txt"'}
    )


@tool_bp.route('/collection/<int:collection_id>/delete', methods=['POST'])
def collection_delete(collection_id):
    from app import get_db
    db = next(get_db())
    collection = db.query(LogCollection).get(collection_id)
    if collection:
        db.delete(collection)
        db.commit()
        flash('采集记录已删除', 'success')
    db.close()
    return redirect(url_for('log_collector.index'))


@tool_bp.route('/collection/batch-delete', methods=['POST'])
def collection_batch_delete():
    from app import get_db
    db = next(get_db())
    ids = request.form.getlist('ids')
    count = 0
    for cid in ids:
        collection = db.query(LogCollection).get(int(cid))
        if collection:
            db.delete(collection)
            count += 1
    db.commit()
    flash(f'已删除 {count} 条采集记录', 'success')
    db.close()
    return redirect(url_for('log_collector.index'))


@tool_bp.route('/collection/clear-all', methods=['POST'])
def collection_clear_all():
    from app import get_db
    db = next(get_db())
    count = db.query(LogCollection).delete()
    db.commit()
    flash(f'已清空 {count} 条采集记录', 'success')
    db.close()
    return redirect(url_for('log_collector.index'))
