# tools/pg_diff.py — PG 数据表变更比对工具
import json
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, Response
from datetime import datetime
from urllib.parse import quote

from core.models.case_model import DbConnection, DiffTask

TOOL_META = {
    "name": "PG 数据比对",
    "icon": "🔍",
    "category": "数据库工具",
    "description": "对比操作前后数据表变化，检测新增/删除/更新",
    "sort": 1,
    "endpoint": "pg_diff.index",
}

tool_bp = Blueprint('pg_diff', __name__, url_prefix='/tools/pg-diff')


# ==================== 连接管理 ====================

@tool_bp.route('/')
def index():
    from app import get_db
    db = next(get_db())
    connections = db.query(DbConnection).order_by(DbConnection.created_at.desc()).all()
    tasks = db.query(DiffTask).order_by(DiffTask.updated_at.desc()).all()
    db.close()
    return render_template('tools/pg_diff.html', connections=connections, tasks=tasks)


@tool_bp.route('/conn/add', methods=['POST'])
def conn_add():
    from app import get_db
    db = next(get_db())

    conn = DbConnection(
        name=request.form.get('name', '').strip(),
        host=request.form.get('host', '').strip(),
        port=int(request.form.get('port', 5432) or 5432),
        dbname=request.form.get('dbname', '').strip(),
        user=request.form.get('user', '').strip(),
        password=request.form.get('password', '').strip(),
    )
    db.add(conn)
    db.commit()
    db.close()

    flash(f'连接「{conn.name}」已添加', 'success')
    return redirect(url_for('pg_diff.index'))


@tool_bp.route('/conn/<int:conn_id>/delete', methods=['POST'])
def conn_delete(conn_id):
    from app import get_db
    db = next(get_db())
    conn = db.query(DbConnection).get(conn_id)
    if conn:
        db.delete(conn)
        db.commit()
        flash(f'连接「{conn.name}」已删除', 'success')
    db.close()
    return redirect(url_for('pg_diff.index'))


@tool_bp.route('/conn/<int:conn_id>/test', methods=['POST'])
def conn_test(conn_id):
    from app import get_db
    from core.services.pg_diff_service import PgDiffService
    db = next(get_db())
    conn = db.query(DbConnection).get(conn_id)
    db.close()

    if not conn:
        return jsonify({"ok": False, "error": "连接不存在"})

    db_conf = {
        "host": conn.host, "port": conn.port,
        "dbname": conn.dbname, "user": conn.user, "password": conn.password,
    }
    result = PgDiffService.test_connection(db_conf)
    return jsonify(result)


@tool_bp.route('/conn/<int:conn_id>/tables', methods=['GET'])
def conn_tables(conn_id):
    from app import get_db
    from core.services.pg_diff_service import PgDiffService
    db = next(get_db())
    conn = db.query(DbConnection).get(conn_id)
    db.close()

    if not conn:
        return jsonify({"error": "连接不存在"}), 404

    db_conf = {
        "host": conn.host, "port": conn.port,
        "dbname": conn.dbname, "user": conn.user, "password": conn.password,
    }
    try:
        tables = PgDiffService.list_tables(db_conf)
        return jsonify({"tables": tables})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ==================== 任务管理 ====================

@tool_bp.route('/task/new', methods=['POST'])
def task_new():
    from app import get_db
    db = next(get_db())

    name = request.form.get('name', '').strip()
    conn_id = request.form.get('conn_id')
    watch_tables = request.form.get('watch_tables', '[]')

    if not name or not conn_id:
        flash('任务名称和连接不能为空', 'danger')
        return redirect(url_for('pg_diff.index'))

    task = DiffTask(
        name=name,
        conn_id=int(conn_id),
        watch_tables=watch_tables,
        status="idle",
    )
    db.add(task)
    db.commit()
    db.close()

    flash(f'任务「{name}」已创建', 'success')
    return redirect(url_for('pg_diff.task_detail', task_id=task.id))


@tool_bp.route('/task/<int:task_id>')
def task_detail(task_id):
    from app import get_db
    db = next(get_db())
    task = db.query(DiffTask).get(task_id)
    conn = db.query(DbConnection).get(task.conn_id) if task else None
    db.close()

    if not task:
        flash('任务不存在', 'danger')
        return redirect(url_for('pg_diff.index'))

    watch_tables = json.loads(task.watch_tables) if task.watch_tables else []
    report = json.loads(task.report) if task.report else None

    return render_template('tools/pg_diff.html', task=task, conn=conn,
                           watch_tables=watch_tables, report=report)


@tool_bp.route('/task/<int:task_id>/snapshot-pre', methods=['POST'])
def task_snapshot_pre(task_id):
    from app import get_db
    from core.services.pg_diff_service import PgDiffService
    db = next(get_db())
    try:
        task = db.query(DiffTask).get(task_id)
        conn = db.query(DbConnection).get(task.conn_id) if task else None

        if not task or not conn:
            db.close()
            return jsonify({"error": "任务或连接不存在"}), 404

        db_conf = {
            "host": conn.host, "port": conn.port,
            "dbname": conn.dbname, "user": conn.user, "password": conn.password,
        }
        watch_tables = json.loads(task.watch_tables) if task.watch_tables else []

        result = PgDiffService.take_pre_snapshot(db_conf, watch_tables)
        task.snapshot_pre = json.dumps(result)
        task.t_pre = result["t_pre"]
        task.status = "pre_done"
        task.snapshot_post = None
        task.report = None

        db.commit()
        flash('前快照采集成功', 'success')
    except Exception as e:
        db.rollback()
        flash(f'前快照采集失败: {e}', 'danger')
    finally:
        db.close()

    return redirect(url_for('pg_diff.task_detail', task_id=task_id))


@tool_bp.route('/task/<int:task_id>/snapshot-post', methods=['POST'])
def task_snapshot_post(task_id):
    from app import get_db
    from core.services.pg_diff_service import PgDiffService
    db = next(get_db())
    try:
        task = db.query(DiffTask).get(task_id)
        conn = db.query(DbConnection).get(task.conn_id) if task else None

        if not task or not conn:
            db.close()
            return jsonify({"error": "任务或连接不存在"}), 404

        if not task.snapshot_pre:
            db.close()
            flash('请先先采集前快照', 'warning')
            return redirect(url_for('pg_diff.task_detail', task_id=task_id))

        db_conf = {
            "host": conn.host, "port": conn.port,
            "dbname": conn.dbname, "user": conn.user, "password": conn.password,
        }
        watch_tables = json.loads(task.watch_tables) if task.watch_tables else []
        snapshot_pre = json.loads(task.snapshot_pre)

        result_post = PgDiffService.take_post_snapshot(db_conf, watch_tables, task.t_pre)
        report = PgDiffService.generate_report(snapshot_pre, result_post)

        task.snapshot_post = json.dumps(result_post)
        task.report = json.dumps(report)
        task.status = "done"

        db.commit()
        flash('后快照采集完成，报告已生成', 'success')
    except Exception as e:
        db.rollback()
        flash(f'后快照采集失败: {e}', 'danger')
    finally:
        db.close()

    return redirect(url_for('pg_diff.task_detail', task_id=task_id))


@tool_bp.route('/task/<int:task_id>/delete', methods=['POST'])
def task_delete(task_id):
    from app import get_db
    db = next(get_db())
    task = db.query(DiffTask).get(task_id)
    if task:
        db.delete(task)
        db.commit()
        flash(f'任务「{task.name}」已删除', 'success')
    db.close()
    return redirect(url_for('pg_diff.index'))


# ==================== 导出 ====================

@tool_bp.route('/task/<int:task_id>/export/json')
def task_export_json(task_id):
    from app import get_db
    db = next(get_db())
    task = db.query(DiffTask).get(task_id)
    if not task or not task.report:
        db.close()
        return jsonify({"error": "无报告可导出"}), 404

    report = json.loads(task.report)
    db.close()

    safe_name = quote(f'{task.name}_比对报告.json')
    return Response(
        json.dumps(report, ensure_ascii=False, indent=2),
        mimetype='application/json',
        headers={'Content-Disposition': f"attachment; filename*=UTF-8''{safe_name}"}
    )


@tool_bp.route('/task/<int:task_id>/export/markdown')
def task_export_markdown(task_id):
    from app import get_db
    db = next(get_db())
    task = db.query(DiffTask).get(task_id)
    if not task or not task.report:
        db.close()
        return Response("无报告可导出", status=404)

    report = json.loads(task.report)
    db.close()

    # 生成 Markdown 内容
    lines = [f'# PG 数据比对报告 — {task.name}', '']
    lines.append(f'> 生成时间：{datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
    lines.append('')

    changed = {k: v for k, v in report.items() if v.get('has_change')}
    lines.append(f'## 总览：共 {len(changed)} 张表发生变更')
    lines.append('')

    if changed:
        lines.append('| 表名 | 新增 | 软删除 | 恢复 | 普通更新 | 物理删除 |')
        lines.append('|------|------|--------|------|----------|----------|')
        for tname, res in changed.items():
            lines.append(f'| {tname} | {res["insert_cnt"]} | {res["soft_del_cnt"]} | {res["recover_cnt"]} | {res["normal_update_cnt"]} | {res["physical_del_cnt"]} |')
        lines.append('')

        for tname, res in changed.items():
            lines.append(f'### {tname}')
            lines.append(f'- 记录数：{res["pre_count"]} → {res["post_count"]}')
            if res['insert_cnt']:
                lines.append(f'- **新增 ({res["insert_cnt"]})**：{res["insert_ids"]}')
            if res['soft_del_cnt']:
                lines.append(f'- **软删除 ({res["soft_del_cnt"]})**：{res["soft_del_ids"]}')
            if res['recover_cnt']:
                lines.append(f'- **恢复 ({res["recover_cnt"]})**：{res["recover_ids"]}')
            if res['normal_update_cnt']:
                lines.append(f'- **普通更新 ({res["normal_update_cnt"]})**：{res["normal_update_ids"]}')
            if res['physical_del_cnt']:
                lines.append(f'- **物理删除 ({res["physical_del_cnt"]})**')
            lines.append('')

    md_content = '\n'.join(lines)
    safe_name = quote(f'{task.name}_比对报告.md')
    return Response(
        md_content,
        mimetype='text/markdown; charset=utf-8',
        headers={'Content-Disposition': f"attachment; filename*=UTF-8''{safe_name}"}
    )
