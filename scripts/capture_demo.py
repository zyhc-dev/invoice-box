"""自动渲染并保存高颜值软件实景截图、A4 拼版预览图及商品主图素材。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pymupdf as fitz
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from gui.app import InvoiceBoxWindow
from gui.styles import APP_STYLESHEET
from invoice_box.engine import scan_invoices
from invoice_box.exporter import export_to_excel
from invoice_box.printer import create_imposed_pdf
from tests.sample_generator import generate_demo_dataset


def main() -> int:
    assets_dir = ROOT / "docs" / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    demo_dir = ROOT / "tests" / "demo_invoices"
    generate_demo_dataset(demo_dir)

    summary = scan_invoices([demo_dir])

    # 生成演示用 A4 二合一拼版 PDF 并渲染第一页为 PNG 展示图
    imposed_pdf = assets_dir / "_tmp_a4_2in1.pdf"
    create_imposed_pdf(summary.records, imposed_pdf, layout="2in1", draw_cut_lines=True, exclude_duplicates=True)
    with fitz.open(str(imposed_pdf)) as doc:
        pix = doc[0].get_pixmap(matrix=fitz.Matrix(2.0, 2.0), alpha=False)
        pix.save(str(assets_dir / "a4_impose_preview.png"))
    imposed_pdf.unlink(missing_ok=True)

    # 导出示例 Excel 到 release_output 方便验证
    excel_demo = ROOT / "release_output" / "示例_报销汇总台账.xlsx"
    export_to_excel(summary.records, excel_demo, exclude_duplicates=True)

    # 离屏/真实窗口启动 GUI 加载数据并自动截图
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(APP_STYLESHEET)

    win = InvoiceBoxWindow()
    win.resize(1340, 820)
    win.show()

    def populate_and_capture() -> None:
        win._on_scan_finished(summary.records)
        # 选中一张 OFD 发票展示离线渲染能力
        for row_i, rec_idx in enumerate(win._filtered_indices):
            if win.records[rec_idx].file_type == "OFD":
                win.table.selectRow(row_i)
                break
        app.processEvents()

        def grab_shot() -> None:
            pixmap = win.grab()
            out_png = assets_dir / "gui_main_preview.png"
            pixmap.save(str(out_png), "PNG")
            print(f"[OK] 主界面高清截图已保存: {out_png}")
            app.quit()

        QTimer.singleShot(350, grab_shot)

    QTimer.singleShot(250, populate_and_capture)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
