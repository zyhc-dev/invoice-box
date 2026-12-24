"""财务级报销汇总 Excel 台账导出器（基于 openpyxl）。"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .models import InvoiceRecord

HEADERS = [
    ("序号", 7),
    ("状态", 11),
    ("格式", 7),
    ("开票日期", 13),
    ("费用分类", 12),
    ("发票类型", 16),
    ("发票代码", 15),
    ("发票号码", 24),
    ("价税合计(元)", 15),
    ("不含税金额(元)", 15),
    ("税额(元)", 12),
    ("销售方名称", 28),
    ("销售方税号", 22),
    ("购买方名称", 26),
    ("货物或服务名称", 32),
    ("原文件名", 30),
    ("备注/查重说明", 28),
]


def export_to_excel(
    records: Iterable[InvoiceRecord],
    output_path: str | Path,
    exclude_duplicates: bool = True,
) -> Path:
    """
    导出双 Sheet 专业报销台账：
    - Sheet 1: 发票报销明细（含自动 SUM 合计公式、异常/重复标红、冻结表头、金额千分位格式）
    - Sheet 2: 按费用分类统计（SUMIF 动态公式汇总各类报销额，方便直接填报销单）
    """
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    rec_list = list(records)
    if exclude_duplicates:
        export_list = [r for r in rec_list if not r.is_duplicate]
    else:
        export_list = rec_list

    wb = Workbook()
    ws = wb.active
    ws.title = "发票报销明细"

    # 样式定义
    title_font = Font(name="微软雅黑", size=14, bold=True, color="1E293B")
    header_font = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="微软雅黑", size=10, color="1E293B")
    dup_font = Font(name="微软雅黑", size=10, bold=True, color="B91C1C")
    ok_font = Font(name="微软雅黑", size=10, color="15803D")
    sum_font = Font(name="微软雅黑", size=11, bold=True, color="0F172A")

    header_fill = PatternFill("solid", fgColor="1E3A8A")
    zebra_fill = PatternFill("solid", fgColor="F8FAFC")
    dup_fill = PatternFill("solid", fgColor="FEE2E2")
    warn_fill = PatternFill("solid", fgColor="FEF3C7")
    sum_fill = PatternFill("solid", fgColor="EFF6FF")

    thin_side = Side(style="thin", color="CBD5E1")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # 标题行
    total_cols = len(HEADERS)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=total_cols)
    title_cell = ws.cell(row=1, column=1, value="电子发票报销汇总台账（由 票小助 InvoiceBox 本地离线生成）")
    title_cell.font = title_font
    title_cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 30

    # 表头行（第 2 行）
    ws.row_dimensions[2].height = 24
    for col_idx, (title, width) in enumerate(HEADERS, start=1):
        c = ws.cell(row=2, column=col_idx, value=title)
        c.font = header_font
        c.fill = header_fill
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    # 明细数据行（从第 3 行开始）
    start_row = 3
    for idx, r in enumerate(export_list, start=1):
        row_num = start_row + idx - 1
        ws.row_dimensions[row_num].height = 21

        if not r.parse_ok:
            status_text = "解析异常"
        elif r.is_duplicate:
            status_text = "重复发票"
        else:
            status_text = "正常"

        note_text = r.duplicate_reason or r.error_message or r.remarks or ""

        row_values = [
            idx,
            status_text,
            r.file_type,
            r.issue_date or "",
            r.category or "其他费用",
            r.invoice_type or "",
            r.invoice_code or "",
            r.invoice_number or "",
            r.total_amount,
            r.amount_excl_tax,
            r.tax_amount,
            r.seller_name or "",
            r.seller_tax_id or "",
            r.buyer_name or "",
            r.item_name or "",
            r.file_name,
            note_text,
        ]

        row_fill = None
        if r.is_duplicate:
            row_fill = dup_fill
        elif not r.parse_ok:
            row_fill = warn_fill
        elif idx % 2 == 0:
            row_fill = zebra_fill

        for col_idx, val in enumerate(row_values, start=1):
            cell = ws.cell(row=row_num, column=col_idx, value=val)
            cell.font = body_font
            cell.border = border
            if row_fill:
                cell.fill = row_fill

            if col_idx in (1, 2, 3, 4, 5):
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx in (9, 10, 11):
                cell.alignment = Alignment(horizontal="right", vertical="center")
                cell.number_format = "#,##0.00"
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

            # 发票代码与号码保持纯文本避免科学计数法
            if col_idx in (7, 8, 13):
                cell.number_format = "@"

            if col_idx == 2:
                if status_text == "重复发票":
                    cell.font = dup_font
                elif status_text == "正常":
                    cell.font = ok_font

    # 合计行
    end_data_row = start_row + len(export_list) - 1
    sum_row = end_data_row + 1 if export_list else start_row
    ws.row_dimensions[sum_row].height = 25

    for col_idx in range(1, total_cols + 1):
        c = ws.cell(row=sum_row, column=col_idx)
        c.fill = sum_fill
        c.border = border
        c.font = sum_font

    ws.cell(row=sum_row, column=1, value="合计").alignment = Alignment(horizontal="center", vertical="center")
    ws.cell(row=sum_row, column=2, value=f"共 {len(export_list)} 张").alignment = Alignment(horizontal="center", vertical="center")

    if export_list:
        for col_idx, col_letter in ((9, "I"), (10, "J"), (11, "K")):
            c = ws.cell(row=sum_row, column=col_idx)
            # 若包含重复项，用 SUMIFS 排除“重复发票”，避免误算
            c.value = f'=SUMIFS({col_letter}{start_row}:{col_letter}{end_data_row},B{start_row}:B{end_data_row},"<>重复发票")'
            c.number_format = "#,##0.00"
            c.alignment = Alignment(horizontal="right", vertical="center")

    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:{get_column_letter(total_cols)}{max(end_data_row, 2)}"

    # Sheet 2: 按费用分类汇总
    ws_cat = wb.create_sheet(title="费用分类汇总")
    cat_headers = [("费用分类", 18), ("有效张数", 12), ("价税合计(元)", 18), ("占比", 12)]
    ws_cat.row_dimensions[1].height = 24
    for col_idx, (t, w) in enumerate(cat_headers, start=1):
        c = ws_cat.cell(row=1, column=col_idx, value=t)
        c.font = header_font
        c.fill = header_fill
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border
        ws_cat.column_dimensions[get_column_letter(col_idx)].width = w

    categories_count: dict[str, int] = defaultdict(int)
    for r in export_list:
        if r.parse_ok and not r.is_duplicate:
            categories_count[r.category or "其他费用"] += 1

    sorted_cats = sorted(categories_count.keys())
    cat_start = 2
    cat_end = cat_start + len(sorted_cats) - 1
    cat_sum_row = cat_end + 1 if sorted_cats else cat_start

    for idx, cat in enumerate(sorted_cats, start=0):
        rn = cat_start + idx
        ws_cat.row_dimensions[rn].height = 21

        c1 = ws_cat.cell(row=rn, column=1, value=cat)
        c2 = ws_cat.cell(row=rn, column=2)
        c3 = ws_cat.cell(row=rn, column=3)
        c4 = ws_cat.cell(row=rn, column=4)

        if export_list:
            c2.value = f'=COUNTIFS(发票报销明细!$E${start_row}:$E${end_data_row},A{rn},发票报销明细!$B${start_row}:$B${end_data_row},"<>重复发票")'
            c3.value = f'=SUMIFS(发票报销明细!$I${start_row}:$I${end_data_row},发票报销明细!$E${start_row}:$E${end_data_row},A{rn},发票报销明细!$B${start_row}:$B${end_data_row},"<>重复发票")'
            c4.value = f"=IF($C${cat_sum_row}=0,0,C{rn}/$C${cat_sum_row})"
        else:
            c2.value = 0
            c3.value = 0
            c4.value = 0

        for c in (c1, c2, c3, c4):
            c.font = body_font
            c.border = border
        c1.alignment = Alignment(horizontal="left", vertical="center")
        c2.alignment = Alignment(horizontal="center", vertical="center")
        c3.alignment = Alignment(horizontal="right", vertical="center")
        c3.number_format = "#,##0.00"
        c4.alignment = Alignment(horizontal="right", vertical="center")
        c4.number_format = "0.0%"

    # 分类汇总合计行
    ws_cat.row_dimensions[cat_sum_row].height = 24
    for col_idx in range(1, 5):
        c = ws_cat.cell(row=cat_sum_row, column=col_idx)
        c.font = sum_font
        c.fill = sum_fill
        c.border = border

    ws_cat.cell(row=cat_sum_row, column=1, value="总计").alignment = Alignment(horizontal="center", vertical="center")
    if sorted_cats:
        c_cnt = ws_cat.cell(row=cat_sum_row, column=2, value=f"=SUM(B{cat_start}:B{cat_end})")
        c_cnt.alignment = Alignment(horizontal="center", vertical="center")
        c_amt = ws_cat.cell(row=cat_sum_row, column=3, value=f"=SUM(C{cat_start}:C{cat_end})")
        c_amt.alignment = Alignment(horizontal="right", vertical="center")
        c_amt.number_format = "#,##0.00"
        c_pct = ws_cat.cell(row=cat_sum_row, column=4, value=f"=SUM(D{cat_start}:D{cat_end})")
        c_pct.alignment = Alignment(horizontal="right", vertical="center")
        c_pct.number_format = "0.0%"

    wb.save(str(out))
    return out
