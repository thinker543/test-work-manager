// app.js — 全局交互脚本

/**
 * 显示 Bootstrap Toast 通知
 */
function showToast(message, type = 'success') {
    const container = document.getElementById('toastContainer');
    if (!container) return;

    const bgClass = type === 'success' ? 'bg-success' :
                    type === 'danger' ? 'bg-danger' :
                    type === 'warning' ? 'bg-warning' : 'bg-info';

    const toastEl = document.createElement('div');
    toastEl.className = `toast align-items-center text-white ${bgClass} border-0`;
    toastEl.setAttribute('role', 'alert');
    toastEl.innerHTML = `
        <div class="d-flex">
            <div class="toast-body">${message}</div>
            <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
        </div>
    `;
    container.appendChild(toastEl);
    const toast = new bootstrap.Toast(toastEl, { delay: 3000 });
    toast.show();
    toastEl.addEventListener('hidden.bs.toast', () => toastEl.remove());
}

/**
 * 通用 fetch POST 请求（用于 AJAX 更新）
 */
async function postForm(url, formData) {
    try {
        const resp = await fetch(url, {
            method: 'POST',
            body: formData
        });
        if (resp.redirected) {
            window.location.href = resp.url;
        } else if (resp.ok) {
            const data = await resp.json();
            if (data.success) {
                showToast(data.message || '操作成功', 'success');
            } else {
                showToast(data.message || '操作失败', 'danger');
            }
        }
    } catch (err) {
        showToast('网络错误: ' + err.message, 'danger');
    }
}

/**
 * 更新用例执行状态（AJAX）
 */
function updateStatus(planId, pcId, selectEl) {
    const formData = new FormData();
    formData.append('status', selectEl.value);
    const executorInput = document.getElementById(`executor_${pcId}`);
    if (executorInput && executorInput.value) {
        formData.append('executor', executorInput.value);
    }
    postForm(`/plans/${planId}/cases/${pcId}/status`, formData);
}

/**
 * 更新执行环境字段（AJAX - 失焦时自动保存）
 */
function updateEnvField(planId, pcId, field, value) {
    const formData = new FormData();
    formData.append(field, value || '');
    // 同时带上其他字段（避免覆盖）
    const form = document.getElementById(`env_form_${pcId}`);
    if (form) {
        const inputs = form.querySelectorAll('input, textarea');
        inputs.forEach(input => {
            if (input.name !== field) {
                formData.append(input.name, input.value || '');
            }
        });
    }
    // 静默保存，不跳转
    fetch(`/plans/${planId}/cases/${pcId}/env`, {
        method: 'POST',
        body: formData
    }).then(resp => {
        if (resp.ok) {
            showToast('已保存', 'success');
        }
    }).catch(() => {});
}

/**
 * 确认删除对话框
 */
function confirmDelete(message) {
    return confirm(message || '确定要删除吗？此操作不可恢复！');
}

// 页面加载完成后初始化
document.addEventListener('DOMContentLoaded', function() {
    // 自动关闭 alert 消息（5秒后）
    document.querySelectorAll('.alert:not(.alert-permanent)').forEach(alert => {
        setTimeout(() => {
            const bsAlert = bootstrap.Alert.getOrCreateInstance(alert);
            bsAlert.close();
        }, 5000);
    });
});
