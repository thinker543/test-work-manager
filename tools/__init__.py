# tools/__init__.py — 工具库自动发现与注册
import os
import importlib
from flask import Blueprint

# 收集所有工具的元信息和蓝图
_tool_registry = []


def discover_tools():
    """扫描 tools/ 目录下所有工具模块，收集 TOOL_META 和 tool_bp"""
    global _tool_registry
    _tool_registry = []

    tools_dir = os.path.dirname(os.path.abspath(__file__))
    for filename in sorted(os.listdir(tools_dir)):
        if filename.startswith('_') or not filename.endswith('.py'):
            continue

        module_name = filename[:-3]
        try:
            module = importlib.import_module(f'tools.{module_name}')
            if hasattr(module, 'TOOL_META') and hasattr(module, 'tool_bp'):
                _tool_registry.append({
                    'meta': module.TOOL_META,
                    'blueprint': module.tool_bp,
                })
        except Exception as e:
            print(f"[工具库] 加载 {module_name} 失败: {e}")


def get_tool_blueprints():
    """返回所有工具的蓝图，用于注册到 Flask app"""
    return [t['blueprint'] for t in _tool_registry]


def get_tool_list():
    """返回所有工具的元信息列表，用于前端展示"""
    return sorted(
        [t['meta'] for t in _tool_registry],
        key=lambda x: (x.get('category', ''), x.get('sort', 99))
    )


# 执行发现
discover_tools()
