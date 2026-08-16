# plan_routes.py — 测试计划相关路由
import os
import json
import time
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from sqlalchemy.orm import selectinload, joinedload
from datetime import datetime

from helpers import get_priority_colors
from core.models.case_model import (
    TestPlan, TestPlanCase, TestLog, TestCase,
    PlanStatusEnum, ExecutionStatusEnum
)

plan_bp = Blueprint('plans', __name__)

STATUS_COLORS = {
    "未开始": {"color": "#6b7280", "bg": "#f3f4f6"},
    "进行中": {"color": "#2563eb", "bg": "#dbeafe"},
    "已完成": {"color": "#16a34a", "bg": "#dcfce7"},
    "已阻塞": {"color": "#dc2626", "bg": "#fee2e2"},
}


# ==================== 计划列表 ====================

@plan_bp.route('/plans')
def plan_list():
    from app import get_db
    db = next(get_db())
    plans = db.query(TestPlan).options(
        selectinload(TestPlan.plan_cases).joinedload(TestPlanCase.case),
        selectinload(TestPlan.plan_cases)
    ).order_by(TestPlan.created_at.desc()).all()

    plan_data = []
    for p in plans:
        total = len(p.plan_cases)
        passed = len([pc for pc in p.plan_cases if pc.execution_status == ExecutionStatusEnum.PASSED])
        progress = passed / total if total > 0 else 0
        sv = p.status.value
        plan_data.append({
            'plan': p, 'total': total, 'passed': passed,
            'progress': progress,
            'status_color': STATUS_COLORS.get(sv, {"color": "#6b7280", "bg": "#f3f4f6"})
        })

    return render_template('plan_list.html', plan_data=plan_data, status_colors=STATUS_COLORS)


# ==================== 创建计划 ====================

@plan_bp.route('/plans/new', methods=['POST'])
def plan_create():
    from app import get_db
    db = next(get_db())
    try:
        name = request.form.get('name', '').strip()
        if not name:
            flash('计划名称不能为空', 'warning')
            return redirect(url_for('plans.plan_list'))

        plan = TestPlan(
            name=name,
            sprint=request.form.get('sprint') or None,
            owner=request.form.get('owner') or None,
            environment=request.form.get('environment', 'TEST'),
            plan_type=request.form.get('plan_type') or None,
            description=request.form.get('description') or None,
            start_date=datetime.strptime(request.form.get('start_date'), '%Y-%m-%d').date() if request.form.get('start_date') else None,
            end_date=datetime.strptime(request.form.get('end_date'), '%Y-%m-%d').date() if request.form.get('end_date') else None,
            actual_end_date=datetime.strptime(request.form.get('actual_end_date'), '%Y-%m-%d').date() if request.form.get('actual_end_date') else None,
            status=PlanStatusEnum.NOT_STARTED
        )
        db.add(plan)
        db.commit()
        flash(f'计划 "{name}" 创建成功', 'success')
    except Exception as e:
        db.rollback()
        flash(f'创建失败: {e}', 'danger')
    finally:
        db.close()
    return redirect(url_for('plans.plan_list'))


# ==================== 删除计划 ====================

@plan_bp.route('/plans/<int:plan_id>/delete', methods=['POST'])
def plan_delete(plan_id):
    from app import get_db
    db = next(get_db())
    try:
        plan = db.get(TestPlan, plan_id)
        if plan:
            db.delete(plan)
            db.commit()
            flash('计划已删除', 'success')
    except Exception as e:
        db.rollback()
        flash(f'删除失败: {e}', 'danger')
    finally:
        db.close()
    return redirect(url_for('plans.plan_list'))


# ==================== 编辑计划 ====================

@plan_bp.route('/plans/<int:plan_id>/edit', methods=['GET', 'POST'])
def plan_edit(plan_id):
    from app import get_db
    db = next(get_db())
    try:
        plan = db.get(TestPlan, plan_id)
        if not plan:
            flash('计划不存在', 'danger')
            return redirect(url_for('plans.plan_list'))
        
        if request.method == 'POST':
            # 更新计划信息
            plan.name = request.form.get('name', '').strip()
            plan.sprint = request.form.get('sprint') or None
            plan.owner = request.form.get('owner') or None
            plan.environment = request.form.get('environment', 'TEST')
            plan.plan_type = request.form.get('plan_type') or None
            plan.description = request.form.get('description') or None
            plan.start_date = datetime.strptime(request.form.get('start_date'), '%Y-%m-%d').date() if request.form.get('start_date') else None
            plan.end_date = datetime.strptime(request.form.get('end_date'), '%Y-%m-%d').date() if request.form.get('end_date') else None
            plan.actual_end_date = datetime.strptime(request.form.get('actual_end_date'), '%Y-%m-%d').date() if request.form.get('actual_end_date') else None
            
            db.commit()
            flash(f'计划 "{plan.name}" 更新成功', 'success')
            return redirect(url_for('plans.plan_list'))
        
        # GET 请求：返回编辑页面（使用与创建相同的 Modal，但需要填充数据）
        # 这里我们直接重定向到列表页，前端通过 JavaScript 打开 Modal 并填充数据
        return redirect(url_for('plans.plan_list'))
    except Exception as e:
        db.rollback()
        flash(f'更新失败: {e}', 'danger')
    finally:
        db.close()
    return redirect(url_for('plans.plan_list'))


# ==================== 计划详情 ====================

@plan_bp.route('/plans/<int:plan_id>')
def plan_detail(plan_id):
    from app import get_db
    from flask import abort
    db = next(get_db())
    plan = db.query(TestPlan).options(
        selectinload(TestPlan.plan_cases).joinedload(TestPlanCase.case),
        selectinload(TestPlan.plan_cases)
    ).filter(TestPlan.id == plan_id).first()
    
    if not plan:
        abort(404)

    logs = db.query(TestLog).filter(TestLog.plan_id == plan_id).order_by(TestLog.created_at.desc()).all()
    all_cases = db.query(TestCase).order_by(TestCase.id.desc()).all()
    existing_ids = {pc.case_id for pc in plan.plan_cases}
    available_cases = [c for c in all_cases if c.id not in existing_ids]

    status_options = [s.value for s in ExecutionStatusEnum]

    return render_template('plan_detail.html',
                           plan=plan, logs=logs, available_cases=available_cases,
                           status_options=status_options,
                           get_priority_colors=get_priority_colors)


# ==================== 添加用例到计划 ====================

@plan_bp.route('/plans/<int:plan_id>/cases/add', methods=['POST'])
def plan_case_add(plan_id):
    from app import get_db
    db = next(get_db())
    try:
        selected = request.form.getlist('case_ids')
        if not selected:
            flash('请至少选择一条用例', 'warning')
            return redirect(url_for('plans.plan_detail', plan_id=plan_id))

        existing = {pc.case_id for pc in db.query(TestPlanCase).filter(TestPlanCase.plan_id == plan_id).all()}
        added = 0
        for cid in selected:
            cid = int(cid)
            if cid not in existing:
                db.add(TestPlanCase(plan_id=plan_id, case_id=cid))
                added += 1
        db.commit()
        flash(f'成功添加 {added} 条用例', 'success')
    except Exception as e:
        db.rollback()
        flash(f'添加失败: {e}', 'danger')
    finally:
        db.close()
    return redirect(url_for('plans.plan_detail', plan_id=plan_id))


# ==================== 更新用例执行状态 ====================

@plan_bp.route('/plans/<int:plan_id>/cases/<int:pc_id>/status', methods=['POST'])
def plan_case_status(plan_id, pc_id):
    from app import get_db
    db = next(get_db())
    try:
        pc = db.get(TestPlanCase, pc_id)
        if pc:
            pc.execution_status = ExecutionStatusEnum(request.form.get('status', '未执行'))
            executor = request.form.get('executor')
            if executor:
                pc.executor = executor
                pc.executed_at = func_now()
            db.commit()
            
            # 自动更新计划状态
            _update_plan_status(db, plan_id)
    except Exception as e:
        db.rollback()
        flash(f'更新失败: {e}', 'danger')
    finally:
        db.close()
    return redirect(url_for('plans.plan_detail', plan_id=plan_id))


def func_now():
    return datetime.now()


def _update_plan_status(db, plan_id):
    """根据用例执行情况自动更新计划状态"""
    plan = db.get(TestPlan, plan_id)
    if not plan:
        return
    
    total = len(plan.plan_cases)
    if total == 0:
        plan.status = PlanStatusEnum.NOT_STARTED
        return
    
    # 统计各种状态的用例数
    executed_statuses = [ExecutionStatusEnum.PASSED, ExecutionStatusEnum.FAILED, 
                         ExecutionStatusEnum.BLOCKED]
    executed_count = len([pc for pc in plan.plan_cases 
                          if pc.execution_status in executed_statuses])
    
    passed = len([pc for pc in plan.plan_cases if pc.execution_status == ExecutionStatusEnum.PASSED])
    failed = len([pc for pc in plan.plan_cases if pc.execution_status == ExecutionStatusEnum.FAILED])
    blocked = len([pc for pc in plan.plan_cases if pc.execution_status == ExecutionStatusEnum.BLOCKED])
    
    # 状态判断逻辑
    if executed_count == 0:
        # 没有任何用例被执行 → 未开始
        plan.status = PlanStatusEnum.NOT_STARTED
    elif executed_count == total:
        # 所有用例都已执行 → 已完成
        plan.status = PlanStatusEnum.COMPLETED
        # 记录实际完成时间（只在第一次完成时记录，不覆盖）
        if not plan.actual_end_date:
            plan.actual_end_date = func_now()
    else:
        # 部分用例已执行 → 进行中
        plan.status = PlanStatusEnum.IN_PROGRESS
        # 如果之前记录了完成时间，但现在有部分未执行，清空它
        if plan.actual_end_date and executed_count < total:
            plan.actual_end_date = None
    
    db.commit()


# ==================== 更新执行环境 ====================

@plan_bp.route('/plans/<int:plan_id>/cases/<int:pc_id>/env', methods=['POST'])
def plan_case_env(plan_id, pc_id):
    from app import get_db
    db = next(get_db())
    try:
        pc = db.get(TestPlanCase, pc_id)
        if pc:
            pc.machine_name = request.form.get('machine_name') or None
            pc.os_system = request.form.get('os_system') or None
            pc.browser = request.form.get('browser') or None
            pc.env_notes = request.form.get('env_notes') or None
            pc.actual_result = request.form.get('actual_result') or None
            pc.bug_link = request.form.get('bug_link') or None
            db.commit()
    except Exception as e:
        db.rollback()
        flash(f'更新失败: {e}', 'danger')
    finally:
        db.close()
    return redirect(url_for('plans.plan_detail', plan_id=plan_id))


# ==================== 移除用例 ====================

@plan_bp.route('/plans/<int:plan_id>/cases/<int:pc_id>/remove', methods=['POST'])
def plan_case_remove(plan_id, pc_id):
    from app import get_db
    db = next(get_db())
    try:
        pc = db.get(TestPlanCase, pc_id)
        if pc:
            db.delete(pc)
            db.commit()
            flash('已移除', 'success')
    except Exception as e:
        db.rollback()
        flash(f'移除失败: {e}', 'danger')
    finally:
        db.close()
    return redirect(url_for('plans.plan_detail', plan_id=plan_id))


# ==================== 测试记录 ====================

@plan_bp.route('/plans/<int:plan_id>/logs/new', methods=['POST'])
def plan_log_create(plan_id):
    from app import get_db, UPLOAD_DIR
    db = next(get_db())
    try:
        content = request.form.get('content', '').strip()
        saved_paths = []

        files = request.files.getlist('images')
        for f in files:
            if f and f.filename:
                plan_dir = os.path.join(UPLOAD_DIR, str(plan_id))
                os.makedirs(plan_dir, exist_ok=True)
                fname = f"{int(time.time())}_{f.filename}"
                fpath = os.path.join(plan_dir, fname)
                f.save(fpath)
                saved_paths.append(fpath)

        if not content and not saved_paths:
            flash('请至少填写文字记录或上传截图', 'warning')
            return redirect(url_for('plans.plan_detail', plan_id=plan_id))

        log = TestLog(
            plan_id=plan_id,
            machine_name=request.form.get('machine_name') or None,
            os_system=request.form.get('os_system') or None,
            browser=request.form.get('browser') or None,
            content=content or None,
            image_paths=json.dumps(saved_paths) if saved_paths else None
        )
        db.add(log)
        db.commit()
        flash('测试记录已保存', 'success')
    except Exception as e:
        db.rollback()
        flash(f'保存失败: {e}', 'danger')
    finally:
        db.close()
    return redirect(url_for('plans.plan_detail', plan_id=plan_id))


@plan_bp.route('/logs/<int:log_id>/delete', methods=['POST'])
def plan_log_delete(log_id):
    from app import get_db
    db = next(get_db())
    try:
        log = db.get(TestLog, log_id)
        if log:
            if log.image_paths:
                for p in json.loads(log.image_paths):
                    if os.path.exists(p):
                        os.remove(p)
            plan_id = log.plan_id
            db.delete(log)
            db.commit()
            flash('记录已删除', 'success')
            return redirect(url_for('plans.plan_detail', plan_id=plan_id))
    except Exception as e:
        db.rollback()
        flash(f'删除失败: {e}', 'danger')
    finally:
        db.close()
    return redirect(url_for('plans.plan_list'))
