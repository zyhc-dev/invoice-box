"""票小助 (InvoiceBox) 端到端自动化测试。"""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz
import openpyxl

from invoice_box.engine import scan_invoices
from invoice_box.exporter import export_to_excel
from invoice_box.ofd_renderer import convert_ofd_to_pdf
from invoice_box.printer import create_imposed_pdf, render_preview_png
from invoice_box.renamer import batch_rename_and_organize
from tests.sample_generator import generate_demo_dataset


def test_full_pipeline(tmp_path: Path) -> None:
    sample_dir = tmp_path / "samples"
    generate_demo_dataset(sample_dir)

    # 1. 扫描与查重
    summary = scan_invoices([sample_dir])
    assert summary.total_files == 6
    assert summary.pdf_count == 4
    assert summary.ofd_count == 2
    assert summary.valid_count == 5
    assert summary.duplicate_count == 1
    assert summary.failed_count == 0
    # 有效金额合计：85.50 + 580.00 + 328.00 + 299.00 + 46.00 = 1338.50
    assert summary.unique_total_amount == 1338.50

    # 验证 PDF 与 OFD 核心字段精准提取
    by_num = {r.invoice_number: r for r in summary.records if not r.is_duplicate}
    assert by_num["26442000000881234501"].seller_name == "滴滴出行科技有限公司"
    assert by_num["26442000000881234501"].category == "交通出行"
    assert by_num["26312000000991234502"].category == "住宿费"
    assert by_num["55129801"].seller_name == "北京京东世纪信息技术有限公司"
    assert by_num["55129801"].file_type == "OFD"
    assert by_num["88310294"].category == "快递物流"

    # 2. 导出 Excel 台账并检查公式与双 Sheet
    excel_out = tmp_path / "report.xlsx"
    export_to_excel(summary.records, excel_out, exclude_duplicates=True)
    assert excel_out.exists()
    wb = openpyxl.load_workbook(excel_out, data_only=False)
    assert "发票报销明细" in wb.sheetnames
    assert "费用分类汇总" in wb.sheetnames
    ws = wb["发票报销明细"]
    # 5 条有效数据在 3~7 行，合计在第 8 行
    assert ws["A8"].value == "合计"
    assert str(ws["I8"].value).startswith("=SUMIFS(")

    # 3. 批量规范重命名 + OFD 转 PDF + 按分类建文件夹
    renamed_dir = tmp_path / "renamed"
    results = batch_rename_and_organize(
        summary.records,
        renamed_dir,
        convert_ofd=True,
        group_by_category=True,
        exclude_duplicates=True,
    )
    assert len(results) == 5
    assert all(r.ok for r in results)
    out_pdfs = list(renamed_dir.rglob("*.pdf"))
    assert len(out_pdfs) == 5  # 3 PDF + 2 OFD->PDF

    # 4. A4 2合1 和 4合1 混合拼版打印测试
    pdf_2in1, placed2, pages2 = create_imposed_pdf(summary.records, tmp_path / "a4_2in1.pdf", layout="2in1")
    assert placed2 == 5
    assert pages2 == 3  # 5 张发票 2合1 -> 3 页 A4
    with fitz.open(str(pdf_2in1)) as doc:
        assert len(doc) == 3

    pdf_4in1, placed4, pages4 = create_imposed_pdf(summary.records, tmp_path / "a4_4in1.pdf", layout="4in1")
    assert placed4 == 5
    assert pages4 == 2  # 5 张发票 4合1 -> 2 页 A4
    with fitz.open(str(pdf_4in1)) as doc:
        assert len(doc) == 2

    # 5. OFD 单独转 PDF 与预览渲染
    ofd_rec = next(r for r in summary.records if r.file_type == "OFD")
    png_bytes = render_preview_png(ofd_rec)
    assert png_bytes.startswith(b"\x89PNG")
    converted = convert_ofd_to_pdf(Path(ofd_rec.file_path), tmp_path / "single.pdf")
    assert converted.exists() and converted.stat().st_size > 1000
