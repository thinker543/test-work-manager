# app.py — Flask 测试工作台入口
import os
import json
import yaml
from flask import Flask, render_template, request, redirect, url_for, flash, send_from_directory, jsonify
from sqlalchemy.orm import Session, selectinload, joinedload

from core.database.db_session import SessionLocal
from core.models.case_model import (
    TestCase, TestCaseStep, TestPlan, TestPlanCase, TestLog,
    PriorityEnum, CaseStatusEnum, PlanStatusEnum, ExecutionStatusEnum
)
from core.services.xmind_service import XmindService
from core.services.excel_service import ExcelService

app = Flask(__name__)
app.secret_key = 'test-workspace-secret-key-2024'

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, 'uploads')
os.makedirs(UPLOAD_DIR, exist_ok=True)

CONFIG_PATH = os.path.join(BASE_DIR, 'config.yaml')


# ==================== 自定义模板过滤器 ====================

@app.template_filter('from_json')
def from_json_filter(value):
    """解析 JSON 字符串为 Python 对象"""
    if not value:
        return []
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return []


@app.template_filter('relative_path')
def relative_path_filter(value):
    """将绝对路径转为相对于 uploads 目录的路径"""
    if not value:
        return ''
    if value.startswith(UPLOAD_DIR):
        return value[len(UPLOAD_DIR):].lstrip('/')
    return value


# ==================== 辅助函数 ====================

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def enum_value(e):
    """获取枚举的显示值"""
    if e is None:
        return ''
    return e.value if hasattr(e, 'value') else str(e)


def get_priority_colors(priority):
    """根据优先级返回颜色字典"""
    p_level = priority.value.split(" - ")[0] if " - " in priority.value else priority.value
    colors = {
        "P0": {"color": "#dc2626", "bg": "#fee2e2"},
        "P1": {"color": "#ea580c", "bg": "#ffedd5"},
        "P2": {"color": "#16a34a", "bg": "#dcfce7"},
        "P3": {"color": "#2563eb", "bg": "#dbeafe"},
    }
    return p_level, colors.get(p_level, {"color": "#6b7280", "bg": "#f3f4f6"})


# ==================== 首页 ====================

@app.route('/')
def home():
    db = SessionLocal()
    try:
        total_cases = db.query(TestCase).count()
        p0_count = db.query(TestCase).filter(TestCase.priority == PriorityEnum.P0).count()
        p1_count = db.query(TestCase).filter(TestCase.priority == PriorityEnum.P1).count()
        p2_count = db.query(TestCase).filter(TestCase.priority == PriorityEnum.P2).count()

        plans = db.query(TestPlan).options(selectinload(TestPlan.plan_cases)).all()
        total_plans = len(plans)
        in_progress = len([p for p in plans if p.status == PlanStatusEnum.IN_PROGRESS])
        completed = len([p for p in plans if p.status == PlanStatusEnum.COMPLETED])

        total_logs = db.query(TestLog).count()

        config = {}
        if os.path.exists(CONFIG_PATH):
            with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f) or {}
        current_env = config.get('app', {}).get('current_env', 'Local')

        return render_template('home.html',
                               total_cases=total_cases,
                               p0_count=p0_count, p1_count=p1_count, p2_count=p2_count,
                               total_plans=total_plans, in_progress=in_progress, completed=completed,
                               total_logs=total_logs, current_env=current_env)
    finally:
        db.close()


# ==================== XMind 导入 ====================

@app.route('/xmind', methods=['GET'])
def xmind_page():
    return render_template('xmind_import.html')


@app.route('/xmind/import', methods=['POST'])
def xmind_import():
    if 'file' not in request.files:
        flash('请选择要上传的 XMind 文件', 'danger')
        return redirect(url_for('xmind_page'))

    file = request.files['file']
    if not file.filename.endswith('.xmind'):
        flash('仅支持 .xmind 格式文件', 'danger')
        return redirect(url_for('xmind_page'))

    temp_path = os.path.join(UPLOAD_DIR, f"temp_{file.filename}")
    file.save(temp_path)

    db = SessionLocal()
    try:
        stats = XmindService.import_xmind(temp_path, db)
        flash(f"成功导入 {stats['success_count']} 条测试用例！", 'success')
    except ValueError as e:
        flash(str(e), 'danger')
    except Exception as e:
        flash(f'导入失败: {e}', 'danger')
    finally:
        db.close()
        if os.path.exists(temp_path):
            os.remove(temp_path)

    return redirect(url_for('xmind_page'))


# ==================== 静态文件服务（上传图片） ====================

@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)


# ==================== 注册蓝图（延迟导入避免循环）====================

def register_blueprints():
    from case_routes import case_bp
    from plan_routes import plan_bp
    from nav_routes import nav_bp
    from note_routes import note_bp
    from tools import get_tool_blueprints, get_tool_list
    app.register_blueprint(case_bp)
    app.register_blueprint(plan_bp)
    app.register_blueprint(nav_bp)
    app.register_blueprint(note_bp)
    # 自动注册工具库蓝图
    for bp in get_tool_blueprints():
        app.register_blueprint(bp)

register_blueprints()


# ==================== 工具库首页 ====================

@app.route('/tools')
def tools_index():
    from tools import get_tool_list
    tool_list = get_tool_list()
    return render_template('tools/index.html', tools=tool_list)


if __name__ == '__main__':
    app.run(debug=True, port=5000)
