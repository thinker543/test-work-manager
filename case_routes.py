# case_routes.py — 测试用例相关路由
from flask import Blueprint, render_template, request, redirect, url_for, flash, send_file, jsonify
from sqlalchemy.orm import selectinload
from datetime import datetime

from helpers import get_priority_colors
from core.services.excel_service import ExcelService
from core.models.case_model import TestCase, TestCaseStep, PriorityEnum, CaseStatusEnum

case_bp = Blueprint('cases', __name__)


@case_bp.route('/cases')
def case_list():
    from app import get_db
    db = next(get_db())
    cases = db.query(TestCase).options(selectinload(TestCase.steps)).order_by(TestCase.updated_at.desc()).all()

    # 筛选
    search = request.args.get('search', '').strip()
    modules = request.args.getlist('module')  # 多选模块（来自级联选择）
    priority = request.args.get('priority', '')
    sort_by = request.args.get('sort_by', 'updated_at')  # 排序字段
    sort_order = request.args.get('sort_order', 'desc')  # 排序方向
    
    # 解析级联选择的模块层级（用于前端恢复选中状态）
    selected_level1 = ''
    selected_level2 = ''
    selected_level3 = []
    
    if modules:
        # 从选中的模块中提取层级信息（取第一个作为代表）
        first_module = modules[0]
        parts = first_module.split('/')
        if len(parts) >= 1:
            selected_level1 = parts[0]
        if len(parts) >= 2:
            selected_level2 = parts[1]
        if len(parts) >= 3:
            # 三级可能是多个，需要从所有模块中提取
            for m in modules:
                m_parts = m.split('/')
                if len(m_parts) >= 3 and m_parts[0] == selected_level1 and m_parts[1] == selected_level2:
                    if m_parts[2] not in selected_level3:
                        selected_level3.append(m_parts[2])

    filtered = cases
    if search:
        q = search.lower()
        filtered = [c for c in filtered if q in (c.title or '').lower() or q in str(c.id)]
    
    # 多选模块筛选：支持父级包含子模块
    if modules:
        def match_any_module(case_module):
            """检查用例模块是否匹配任意一个选中的模块（包括父级）"""
            if not case_module:
                return False
            for selected_module in modules:
                # 精确匹配或子模块匹配
                if case_module == selected_module or case_module.startswith(selected_module + '/'):
                    return True
            return False
        
        filtered = [c for c in filtered if match_any_module(c.module)]
    
    if priority:
        filtered = [c for c in filtered if c.priority.value == priority]
    
    # 排序
    sort_key_map = {
        'id': lambda c: c.id,
        'title': lambda c: c.title or '',
        'priority': lambda c: c.priority.value if c.priority else '',
        'module': lambda c: c.module or '',
        'updated_at': lambda c: c.updated_at or datetime.min,
        'created_at': lambda c: c.created_at or datetime.min,
    }
    sort_func = sort_key_map.get(sort_by, sort_key_map['updated_at'])
    reverse = sort_order == 'desc'
    filtered.sort(key=sort_func, reverse=reverse)

    # 分页
    page = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 20))
    # 限制每页条数选项
    if per_page not in [10, 20, 50, 100]:
        per_page = 20
    total = len(filtered)
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, total_pages)
    start = (page - 1) * per_page
    current_page = filtered[start:start + per_page]

    # 构建模块层级树（最多三级）
    all_modules = sorted(set(c.module for c in cases if c.module))
    module_tree = _build_module_tree(all_modules)

    return render_template('case_list.html',
                           cases=current_page, all_cases=cases,
                           search=search, selected_modules=modules, selected_priority=priority,
                           selected_level1=selected_level1, selected_level2=selected_level2, selected_level3=selected_level3,
                           module_tree=module_tree, page=page, total_pages=total_pages, total=total,
                           get_priority_colors=get_priority_colors)


def _build_module_tree(modules):
    """
    将扁平的模块列表转换为三层树形结构
    例如: ['登录/注册/手机号', '登录/注册/邮箱'] 
    -> {'登录': {'注册': {'手机号': {}, '邮箱': {}}}}
    """
    tree = {}
    for module in modules:
        parts = module.split('/')
        # 最多支持三级
        level1 = parts[0] if len(parts) > 0 else None
        level2 = parts[1] if len(parts) > 1 else None
        level3 = parts[2] if len(parts) > 2 else None
        
        if level1:
            if level1 not in tree:
                tree[level1] = {}
            if level2:
                if level2 not in tree[level1]:
                    tree[level1][level2] = {}
                if level3:
                    tree[level1][level2][level3] = {}
    return tree


@case_bp.route('/cases/export')
def case_export():
    from app import get_db
    db = next(get_db())
    cases = db.query(TestCase).options(selectinload(TestCase.steps)).order_by(TestCase.updated_at.desc()).all()

    search = request.args.get('search', '').strip()
    module = request.args.get('module', '')
    priority = request.args.get('priority', '')

    filtered = cases
    if search:
        q = search.lower()
        filtered = [c for c in filtered if q in (c.title or '').lower() or q in str(c.id)]
    if module:
        filtered = [c for c in filtered if c.module == module]
    if priority:
        filtered = [c for c in filtered if c.priority.value == priority]

    excel = ExcelService.export_cases_to_excel(filtered)
    return send_file(excel, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                     as_attachment=True, download_name=f'测试用例_{len(filtered)}条.xlsx')


@case_bp.route('/cases/new', methods=['POST'])
def case_create():
    from app import get_db
    db = next(get_db())
    try:
        title = request.form.get('title', '').strip()
        if not title:
            flash('用例标题不能为空', 'warning')
            return redirect(url_for('cases.case_list'))

        new_case = TestCase(
            title=title,
            module=request.form.get('module') or None,
            priority=PriorityEnum[request.form.get('priority', 'P2')],
            precondition=request.form.get('precondition') or None,
            status=CaseStatusEnum.DRAFT
        )
        db.add(new_case)
        db.commit()
        flash(f'用例 "{title}" 创建成功', 'success')
    except Exception as e:
        db.rollback()
        flash(f'创建失败: {e}', 'danger')
    finally:
        db.close()
    return redirect(url_for('cases.case_list'))


@case_bp.route('/cases/<int:case_id>/edit')
def case_edit(case_id):
    from app import get_db
    db = next(get_db())
    case = db.query(TestCase).options(selectinload(TestCase.steps)).filter(TestCase.id == case_id).first()
    if not case:
        flash('用例不存在', 'danger')
        return redirect(url_for('cases.case_list'))
    return render_template('case_form.html', case=case)


@case_bp.route('/cases/<int:case_id>/update', methods=['POST'])
def case_update(case_id):
    from app import get_db
    db = next(get_db())
    try:
        case = db.get(TestCase, case_id)
        if not case:
            flash('用例不存在', 'danger')
            return redirect(url_for('cases.case_list'))

        case.title = request.form.get('title', case.title).strip()
        case.module = request.form.get('module') or None
        case.precondition = request.form.get('precondition') or None
        case.priority = PriorityEnum[request.form.get('priority', 'P2')]

        # 重建步骤
        db.query(TestCaseStep).filter(TestCaseStep.case_id == case_id).delete()
        actions = [l.strip() for l in request.form.get('steps', '').split('\n') if l.strip()]
        expects = [l.strip() for l in request.form.get('expected', '').split('\n')]
        for i, action in enumerate(actions):
            exp = expects[i] if i < len(expects) else ''
            db.add(TestCaseStep(case_id=case_id, step_order=i + 1, step_action=action, expected_result=exp))

        db.commit()
        flash('保存成功', 'success')
    except Exception as e:
        db.rollback()
        flash(f'保存失败: {e}', 'danger')
    finally:
        db.close()
    return redirect(url_for('cases.case_list'))


@case_bp.route('/cases/<int:case_id>/delete', methods=['POST'])
def case_delete(case_id):
    from app import get_db
    db = next(get_db())
    try:
        case = db.get(TestCase, case_id)
        if case:
            db.delete(case)
            db.commit()
            flash('删除成功', 'success')
    except Exception as e:
        db.rollback()
        flash(f'删除失败: {e}', 'danger')
    finally:
        db.close()
    return redirect(url_for('cases.case_list'))


@case_bp.route('/cases/<int:case_id>/detail')
def case_detail(case_id):
    """API: 获取用例详情（JSON格式，用于抽屉展示）"""
    from app import get_db
    db = next(get_db())
    try:
        case = db.query(TestCase).options(selectinload(TestCase.steps)).filter(TestCase.id == case_id).first()
        if not case:
            return jsonify({'error': '用例不存在'}), 404
        
        p_level, p_colors = get_priority_colors(case.priority)
        
        return jsonify({
            'id': case.id,
            'title': case.title,
            'module': case.module,
            'priority': p_level,
            'priority_color': p_colors,
            'precondition': case.precondition,
            'updated_at': case.updated_at.strftime('%Y-%m-%d %H:%M') if case.updated_at else '',
            'steps': [
                {
                    'step_order': step.step_order,
                    'step_action': step.step_action,
                    'expected_result': step.expected_result
                }
                for step in sorted(case.steps, key=lambda s: s.step_order)
            ] if case.steps else []
        })
    finally:
        db.close()
