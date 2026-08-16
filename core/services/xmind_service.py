# core/services/xmind_service.py

import re
import xmindparser
from sqlalchemy.orm import Session
from core.models.case_model import TestCase, TestCaseStep, PriorityEnum, CaseStatusEnum

class XmindService:
    
    # 🛡️ 【改进】智能提取优先级的方法
    @staticmethod
    def _extract_priority(topic: dict) -> PriorityEnum:
        """
        尝试从 XMind 节点的 Marker(图标) 或 Title(文本) 中提取优先级
        """
        # 1. 优先检查 Marker (图标标记)
        # XMind中的图标ID通常以"shape:"开头
        markers = topic.get("markers", [])
        for marker in markers:
            marker_id = marker.get("markerId", "")
            # 检查常见的XMind图标ID格式
            if "priority-1" in marker_id.lower() or "priority1" in marker_id.lower():
                return PriorityEnum.P0
            if "priority-2" in marker_id.lower() or "priority2" in marker_id.lower():
                return PriorityEnum.P1
            if "priority-3" in marker_id.lower() or "priority3" in marker_id.lower():
                return PriorityEnum.P2
            if "priority-4" in marker_id.lower() or "priority4" in marker_id.lower():
                return PriorityEnum.P3
            # 检查XMind内置图标ID
            if "priority" in marker_id.lower():
                # 根据数字判断优先级
                for i in range(1, 5):
                    if f"priority{i}" in marker_id.lower():
                        return PriorityEnum[f"P{i-1}"]
            
        # 2. 其次检查标题文本 (兼容 【P0】、(P1)、P2 等写法)
        title = topic.get("title", "").upper()
        # 支持多种格式：P0、P1、P2、P3、【P0】、(P1)、P2:等
        priority_match = re.search(r'[【(]?P(\d)[】)]?', title)
        if priority_match:
            priority_num = int(priority_match.group(1))
            if 0 <= priority_num <= 3:
                return PriorityEnum[f"P{priority_num}"]
            
        # 3. 都没找到，默认返回 P2
        return PriorityEnum.P2
    
    @staticmethod
    def import_xmind(file_path: str, db: Session):
        try:
            workbook = xmindparser.xmind_to_dict(file_path)
        except Exception as e:
            raise ValueError(f"XMind 文件解析失败，请检查文件格式: {str(e)}")
            
        if not workbook:
            raise ValueError("XMind 文件为空，没有可解析的内容。")

        root_topic = workbook[0].get("topic", {})
        root_title = root_topic.get("title", "")
        
        stats = {"success_count": 0, "skipped_cases": []}
        
        XmindService._parse_topic_recursive(
            topic=root_topic, 
            current_module=root_title, 
            db=db, 
            stats=stats
        )
                
        if stats["success_count"] == 0:
            db.rollback()
            raise ValueError(
                "❌ 导入失败：未检测到任何符合规范的测试用例！\n"
                "请确保 XMind 结构为：模块 -> 用例标题 -> 操作步骤/预期结果"
            )

        try:
            db.commit()
        except Exception as e:
            db.rollback()
            raise ValueError(f"数据库写入失败: {str(e)}")
            
        return stats

    @staticmethod
    def _parse_topic_recursive(topic: dict, current_module: str, db: Session, stats: dict):
        title = topic.get("title", "").strip()
        sub_topics = topic.get("topics", [])
        
        if not sub_topics:
            return

        case_keywords = ("前置条件", "操作步骤", "预期结果", "实际结果")
        is_case_node = any(
            sub.get("title", "").startswith(case_keywords) 
            for sub in sub_topics
        )

        if is_case_node:
            case_title = title
            precondition = ""
            steps_list = []
            expected_list = []
            
            for sub in sub_topics:
                node_text = sub.get("title", "")
                sub_children = sub.get("topics", []) 
                
                if node_text.startswith("前置条件"):
                    import re
                    precondition = re.split(r'[:：]', node_text, maxsplit=1)[-1].strip()
                elif node_text.startswith("操作步骤"):
                    steps_list = [child.get("title", "") for child in sub_children]
                elif node_text.startswith("预期结果"):
                    expected_list = [child.get("title", "") for child in sub_children]

            # 🚀 【核心改动】：调用改进后的智能提取方法，替换掉硬编码的 P2
            case_priority = XmindService._extract_priority(topic)

            new_case = TestCase(
                title=case_title,
                module=current_module,
                priority=case_priority,  # 动态获取优先级
                status=CaseStatusEnum.DRAFT
            )
            db.add(new_case)
            db.flush()
            
            max_len = max(len(steps_list), len(expected_list))
            for idx in range(max_len):
                step_action = steps_list[idx] if idx < len(steps_list) else ""
                expected_result = expected_list[idx] if idx < len(expected_list) else ""
                
                if step_action: 
                    new_step = TestCaseStep(
                        case_id=new_case.id,
                        step_order=idx + 1,
                        step_action=step_action,
                        expected_result=expected_result
                    )
                    db.add(new_step)
                
            stats["success_count"] += 1
            
        else:
            for sub in sub_topics:
                sub_title = sub.get("title", "")
                new_module = f"{current_module}/{sub_title}" if current_module else sub_title
                XmindService._parse_topic_recursive(sub, new_module, db, stats)
