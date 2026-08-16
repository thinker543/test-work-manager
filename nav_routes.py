# nav_routes.py — 网址导航相关路由
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from datetime import datetime

from core.models.case_model import NavigationLink

nav_bp = Blueprint('nav', __name__)

CATEGORIES = ['环境地址', '下载链接', '工具链接', '其他']


@nav_bp.route('/nav')
def nav_list():
    from app import get_db
    db = next(get_db())

    category = request.args.get('category', '')
    search = request.args.get('search', '').strip()

    query = db.query(NavigationLink)
    if category:
        query = query.filter(NavigationLink.category == category)
    if search:
        query = query.filter(
            (NavigationLink.name.contains(search)) |
            (NavigationLink.url.contains(search)) |
            (NavigationLink.notes.contains(search))
        )

    links = query.order_by(NavigationLink.sort_order.asc(), NavigationLink.created_at.desc()).all()
    db.close()

    return render_template('nav_list.html', links=links, categories=CATEGORIES,
                           current_category=category, search=search)


@nav_bp.route('/nav/add', methods=['POST'])
def nav_add():
    from app import get_db
    db = next(get_db())

    name = request.form.get('name', '').strip()
    url = request.form.get('url', '').strip()
    if not name or not url:
        flash('名称和网址不能为空', 'danger')
        return redirect(url_for('nav.nav_list'))

    link = NavigationLink(
        name=name,
        url=url,
        category=request.form.get('category', '其他'),
        username=request.form.get('username', '').strip(),
        password=request.form.get('password', '').strip(),
        notes=request.form.get('notes', '').strip(),
        sort_order=int(request.form.get('sort_order', 0) or 0),
    )
    db.add(link)
    db.commit()
    db.close()

    flash(f'已添加「{name}」', 'success')
    return redirect(url_for('nav.nav_list'))


@nav_bp.route('/nav/<int:link_id>/edit', methods=['POST'])
def nav_edit(link_id):
    from app import get_db
    db = next(get_db())

    link = db.query(NavigationLink).get(link_id)
    if not link:
        flash('记录不存在', 'danger')
        return redirect(url_for('nav.nav_list'))

    link.name = request.form.get('name', '').strip()
    link.url = request.form.get('url', '').strip()
    link.category = request.form.get('category', '其他')
    link.username = request.form.get('username', '').strip()
    link.password = request.form.get('password', '').strip()
    link.notes = request.form.get('notes', '').strip()
    link.sort_order = int(request.form.get('sort_order', 0) or 0)

    db.commit()
    db.close()

    flash(f'已更新「{link.name}」', 'success')
    return redirect(url_for('nav.nav_list'))


@nav_bp.route('/nav/<int:link_id>/delete', methods=['POST'])
def nav_delete(link_id):
    from app import get_db
    db = next(get_db())

    link = db.query(NavigationLink).get(link_id)
    if link:
        db.delete(link)
        db.commit()
        flash(f'已删除「{link.name}」', 'success')
    db.close()

    return redirect(url_for('nav.nav_list'))


@nav_bp.route('/nav/<int:link_id>/detail')
def nav_detail(link_id):
    from app import get_db
    db = next(get_db())
    link = db.query(NavigationLink).get(link_id)
    db.close()

    if not link:
        return jsonify({'error': '记录不存在'}), 404

    return jsonify({
        'id': link.id,
        'name': link.name,
        'url': link.url,
        'category': link.category,
        'username': link.username or '',
        'password': link.password or '',
        'notes': link.notes or '',
        'sort_order': link.sort_order,
    })
