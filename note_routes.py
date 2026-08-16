# note_routes.py — Markdown 笔记相关路由
import os
import uuid
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, Response
from datetime import datetime

from core.models.case_model import Note

note_bp = Blueprint('notes', __name__)


@note_bp.route('/notes')
def note_list():
    from app import get_db
    db = next(get_db())

    search = request.args.get('search', '').strip()
    tag = request.args.get('tag', '').strip()

    query = db.query(Note)
    if search:
        query = query.filter(
            (Note.title.contains(search)) |
            (Note.content.contains(search))
        )
    if tag:
        query = query.filter(Note.tags.contains(tag))

    notes = query.order_by(Note.updated_at.desc()).all()
    db.close()

    # 收集所有标签
    all_tags = set()
    for n in notes:
        if n.tags:
            for t in n.tags.split(','):
                t = t.strip()
                if t:
                    all_tags.add(t)

    return render_template('note_list.html', notes=notes, all_tags=sorted(all_tags),
                           current_tag=tag, search=search)


@note_bp.route('/notes/new', methods=['GET', 'POST'])
def note_new():
    if request.method == 'POST':
        from app import get_db
        db = next(get_db())

        title = request.form.get('title', '').strip()
        content = request.form.get('content', '').strip()
        tags = request.form.get('tags', '').strip()

        if not title:
            flash('标题不能为空', 'danger')
            return render_template('note_edit.html', note=None, title=title,
                                   content=content, tags=tags)

        note = Note(title=title, content=content, tags=tags)
        db.add(note)
        db.commit()
        db.close()

        flash(f'已创建笔记「{title}」', 'success')
        return redirect(url_for('notes.note_list'))

    return render_template('note_edit.html', note=None, title='', content='', tags='')


@note_bp.route('/notes/<int:note_id>', methods=['GET', 'POST'])
def note_edit(note_id):
    from app import get_db
    db = next(get_db())
    note = db.query(Note).get(note_id)

    if not note:
        db.close()
        flash('笔记不存在', 'danger')
        return redirect(url_for('notes.note_list'))

    if request.method == 'POST':
        note.title = request.form.get('title', '').strip()
        note.content = request.form.get('content', '').strip()
        note.tags = request.form.get('tags', '').strip()
        note.updated_at = datetime.now()

        db.commit()
        db.close()

        flash('笔记已更新', 'success')
        return redirect(url_for('notes.note_list'))

    db.close()
    return render_template('note_edit.html', note=note,
                           title=note.title, content=note.content or '', tags=note.tags or '')


@note_bp.route('/notes/<int:note_id>/delete', methods=['POST'])
def note_delete(note_id):
    from app import get_db
    db = next(get_db())
    note = db.query(Note).get(note_id)

    if note:
        db.delete(note)
        db.commit()
        flash(f'已删除笔记「{note.title}」', 'success')
    db.close()

    return redirect(url_for('notes.note_list'))


@note_bp.route('/notes/<int:note_id>/export')
def note_export(note_id):
    from app import get_db
    db = next(get_db())
    note = db.query(Note).get(note_id)

    if not note:
        db.close()
        flash('笔记不存在', 'danger')
        return redirect(url_for('notes.note_list'))

    db.close()

    # 生成 Markdown 文件内容
    md_content = f"# {note.title}\n\n"
    if note.tags:
        md_content += f"> 标签：{note.tags}\n\n"
    md_content += note.content or ''

    from urllib.parse import quote
    safe_filename = quote(f'{note.title}.md')

    return Response(
        md_content,
        mimetype='text/markdown',
        headers={'Content-Disposition': f"attachment; filename*=UTF-8''{safe_filename}"}
    )


@note_bp.route('/notes/upload', methods=['POST'])
def note_upload_image():
    from app import UPLOAD_DIR
    if 'image' not in request.files:
        return jsonify({'error': '没有图片'}), 400

    file = request.files['image']
    if not file.filename:
        return jsonify({'error': '文件名为空'}), 400

    # 生成唯一文件名
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp'):
        return jsonify({'error': '不支持的图片格式'}), 400

    filename = f"note_{uuid.uuid4().hex[:8]}{ext}"
    filepath = os.path.join(UPLOAD_DIR, filename)
    file.save(filepath)

    image_url = f'/uploads/{filename}'
    return jsonify({'url': image_url, 'filename': filename})


@note_bp.route('/notes/<int:note_id>/preview')
def note_preview(note_id):
    from app import get_db
    db = next(get_db())
    note = db.query(Note).get(note_id)
    db.close()

    if not note:
        return jsonify({'error': '笔记不存在'}), 404

    return jsonify({
        'id': note.id,
        'title': note.title,
        'content': note.content or '',
        'tags': note.tags or '',
    })
