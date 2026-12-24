"""A4 智能拼版打印 PDF 生成器（支持 2合1 / 4合1 / 原样合并 + 虚线裁切线 + 无缝兼容 OFD）。"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Literal

import pymupdf as fitz  # PyMuPDF

from .models import InvoiceRecord
from .ofd_renderer import render_ofd_to_pdf_bytes

LayoutMode = Literal["2in1", "4in1", "1in1"]

# A4 标准尺寸（points: 595.28 x 841.89）
A4_PORTRAIT_W = 595.28
A4_PORTRAIT_H = 841.89
A4_LANDSCAPE_W = 841.89
A4_LANDSCAPE_H = 595.28


def _open_invoice_doc(record: InvoiceRecord) -> tuple[fitz.Document, int]:
    """统一打开 PDF 或 OFD（离线渲染为内存 PDF）并返回 (doc, page_index)。"""
    p = Path(record.file_path)
    if record.file_type == "OFD" or p.suffix.lower() == ".ofd":
        pdf_bytes = render_ofd_to_pdf_bytes(p)
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        return doc, 0
    doc = fitz.open(str(p))
    idx = min(max(record.page_index, 0), max(len(doc) - 1, 0))
    return doc, idx


def _fit_rect_inside(src_w: float, src_h: float, box: fitz.Rect) -> fitz.Rect:
    """等比缩放并居中放置于目标格子内，不拉伸、不裁边。"""
    if src_w <= 0 or src_h <= 0:
        return box
    scale = min(box.width / src_w, box.height / src_h)
    w = src_w * scale
    h = src_h * scale
    x0 = box.x0 + (box.width - w) / 2.0
    y0 = box.y0 + (box.height - h) / 2.0
    return fitz.Rect(x0, y0, x0 + w, y0 + h)


def _draw_cut_guides(page: fitz.Page, mode: LayoutMode, margin: float) -> None:
    """绘制淡灰色虚线裁切参考线，方便财务剪贴报销单。"""
    w = page.rect.width
    h = page.rect.height
    shape = page.new_shape()
    color = (0.62, 0.65, 0.70)

    if mode == "2in1":
        # A4 竖向，中间水平裁切线
        mid_y = h / 2.0
        shape.draw_line(fitz.Point(margin * 0.5, mid_y), fitz.Point(w - margin * 0.5, mid_y))
    elif mode == "4in1":
        # A4 横向，十字裁切线
        mid_x = w / 2.0
        mid_y = h / 2.0
        shape.draw_line(fitz.Point(margin * 0.5, mid_y), fitz.Point(w - margin * 0.5, mid_y))
        shape.draw_line(fitz.Point(mid_x, margin * 0.5), fitz.Point(mid_x, h - margin * 0.5))

    shape.finish(color=color, width=0.65, dashes="[4 4] 0")
    shape.commit()


def create_imposed_pdf(
    records: Iterable[InvoiceRecord],
    output_path: str | Path,
    layout: LayoutMode = "2in1",
    draw_cut_lines: bool = True,
    exclude_duplicates: bool = True,
    margin_mm: float = 8.0,
) -> tuple[Path, int, int]:
    """
    将多张 PDF / OFD 发票无损矢量拼版成 A4 打印 PDF。
    返回: (输出路径, 实际拼入发票张数, 生成总页数)
    """
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    valid_list = [
        r for r in records
        if (not exclude_duplicates or not r.is_duplicate) and Path(r.file_path).exists()
    ]
    if not valid_list:
        raise ValueError("没有可供拼版打印的有效发票")

    margin = margin_mm * 72.0 / 25.4
    gap = 6.0 * 72.0 / 25.4  # 格子间距 6mm

    if layout == "2in1":
        page_w, page_h = A4_PORTRAIT_W, A4_PORTRAIT_H
        per_page = 2
        half_h = (page_h - 2 * margin - gap) / 2.0
        slot_boxes = [
            fitz.Rect(margin, margin, page_w - margin, margin + half_h),
            fitz.Rect(margin, margin + half_h + gap, page_w - margin, page_h - margin),
        ]
    elif layout == "4in1":
        page_w, page_h = A4_LANDSCAPE_W, A4_LANDSCAPE_H
        per_page = 4
        half_w = (page_w - 2 * margin - gap) / 2.0
        half_h = (page_h - 2 * margin - gap) / 2.0
        slot_boxes = [
            fitz.Rect(margin, margin, margin + half_w, margin + half_h),
            fitz.Rect(margin + half_w + gap, margin, page_w - margin, margin + half_h),
            fitz.Rect(margin, margin + half_h + gap, margin + half_w, page_h - margin),
            fitz.Rect(margin + half_w + gap, margin + half_h + gap, page_w - margin, page_h - margin),
        ]
    else:  # 1in1 原样每张一页 A4 居中
        page_w, page_h = A4_PORTRAIT_W, A4_PORTRAIT_H
        per_page = 1
        slot_boxes = [fitz.Rect(margin, margin, page_w - margin, page_h - margin)]

    out_doc = fitz.open()
    placed = 0

    try:
        for i in range(0, len(valid_list), per_page):
            chunk = valid_list[i : i + per_page]
            a4_page = out_doc.new_page(width=page_w, height=page_h)

            if draw_cut_lines and layout in ("2in1", "4in1"):
                _draw_cut_guides(a4_page, layout, margin)

            for slot_idx, rec in enumerate(chunk):
                src_doc, src_page_idx = _open_invoice_doc(rec)
                try:
                    if len(src_doc) == 0:
                        continue
                    src_rect = src_doc[src_page_idx].rect
                    target_box = _fit_rect_inside(src_rect.width, src_rect.height, slot_boxes[slot_idx])
                    a4_page.show_pdf_page(target_box, src_doc, src_page_idx)
                    placed += 1
                finally:
                    src_doc.close()

        out_doc.save(str(out), garbage=3, deflate=True)
        total_pages = len(out_doc)
    finally:
        out_doc.close()

    return out, placed, total_pages


def render_preview_png(record: InvoiceRecord, max_width: int = 720) -> bytes:
    """将单张 PDF 或 OFD 发票渲染为高清 PNG 字节流用于界面预览。"""
    src_doc, src_page_idx = _open_invoice_doc(record)
    try:
        if len(src_doc) == 0:
            return b""
        page = src_doc[src_page_idx]
        zoom = max_width / max(page.rect.width, 1.0)
        zoom = max(0.5, min(zoom, 2.5))
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes("png")
    finally:
        src_doc.close()
