import io
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side
from core.models.case_model import TestCase, TestCaseStep

class ExcelService:
    @staticmethod
    def export_cases_to_excel(cases: list[TestCase]) -> io.BytesIO:
        """
        将测试用例列表导出为 Excel 文件流
        """
        wb = Workbook()
        ws = wb.active
        ws.title = "测试用例导出"

        # 1. 定义表头
        headers = ["模块", "用例标题", "优先级", "前置条件", "操作步骤", "预期结果"]
        ws.append(headers)

        # 2. 设置表头样式 (加粗、居中)
        header_font = Font(bold=True, color="FFFFFF")
        header_alignment = Alignment(horizontal="center", vertical="center")
        thin_border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )

        for cell in ws[1]:
            cell.font = header_font
            cell.alignment = header_alignment
            cell.border = thin_border

        # 3. 填充数据
        for case in cases:
            # 格式化步骤：将多条步骤拼接成带序号的字符串
            steps_text = ""
            expected_text = ""
            if case.steps:
                sorted_steps = sorted(case.steps, key=lambda x: x.step_order)
                steps_text = "\n".join([f"{s.step_order}. {s.step_action}" for s in sorted_steps])
                expected_text = "\n".join([f"{s.step_order}. {s.expected_result}" for s in sorted_steps])

            row_data = [
                case.module,
                case.title,
                case.priority.value,
                case.precondition or "",
                steps_text,
                expected_text
            ]
            ws.append(row_data)

        # 4. 调整列宽和自动换行
        for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=len(headers)):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                cell.border = thin_border

        # 手动设置合适的列宽
        ws.column_dimensions['A'].width = 25
        ws.column_dimensions['B'].width = 35
        ws.column_dimensions['C'].width = 12
        ws.column_dimensions['D'].width = 30
        ws.column_dimensions['E'].width = 40
        ws.column_dimensions['F'].width = 40

        # 5. 写入内存流
        output = io.BytesIO()
        wb.save(output)
        output.seek(0)  # 指针回到开头
        return output