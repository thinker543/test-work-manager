# helpers.py — 共享辅助函数（避免循环导入）
from core.models.case_model import PriorityEnum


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
