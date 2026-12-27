"""PDF 电子发票解析器（基于 PyMuPDF）。"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pymupdf as fitz  # PyMuPDF

from .models import InvoiceRecord
from .parser_common import TextSpan, extract_fields_from_text_and_spans


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_pdf_file(file_path: Path) -> list[InvoiceRecord]:
    """
    解析 PDF 发票文件。
    如果一个 PDF 包含多页且多页均有独立发票信息，将自动拆分为多条 InvoiceRecord。
    """
    file_hash = compute_sha256(file_path)
    records: list[InvoiceRecord] = []

    try:
        doc = fitz.open(str(file_path))
    except Exception as exc:
        return [
            InvoiceRecord(
                file_path=str(file_path),
                file_name=file_path.name,
                file_type="PDF",
                file_hash=file_hash,
                parse_source="PDF-Error",
                parse_ok=False,
                error_message=f"无法打开 PDF：{exc}",
            )
        ]

    try:
        page_count = len(doc)
        if page_count == 0:
            return [
                InvoiceRecord(
                    file_path=str(file_path),
                    file_name=file_path.name,
                    file_type="PDF",
                    file_hash=file_hash,
                    parse_source="PDF-Empty",
                    parse_ok=False,
                    error_message="PDF 文件为空（0 页）",
                )
            ]

        for idx in range(page_count):
            page = doc[idx]
            rect = page.rect
            pw = max(rect.width, 1.0)
            ph = max(rect.height, 1.0)

            full_text = page.get_text("text") or ""
            spans: list[TextSpan] = []

            text_dict = page.get_text("dict")
            for block in text_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    line_txt = "".join(s.get("text", "") for s in line.get("spans", [])).strip()
                    if not line_txt:
                        continue
                    bx0, by0, bx1, by1 = line["bbox"]
                    spans.append(
                        TextSpan(
                            text=line_txt,
                            x0=bx0 / pw,
                            y0=by0 / ph,
                            x1=bx1 / pw,
                            y1=by1 / ph,
                        )
                    )

            display_name = file_path.name if page_count == 1 else f"{file_path.name} [第{idx + 1}页]"
            rec = InvoiceRecord(
                file_path=str(file_path),
                file_name=display_name,
                file_type="PDF",
                page_index=idx,
                page_count=page_count,
                file_hash=f"{file_hash}#p{idx}",
                parse_source="PDF-Text",
            )
            extract_fields_from_text_and_spans(full_text, spans, rec)

            # 多页 PDF 中如果后续页是销货清单/附页（无发票号且无金额），不作为独立错误发票刷屏
            if page_count > 1 and idx > 0 and not rec.parse_ok:
                continue

            records.append(rec)

        if not records:
            records.append(
                InvoiceRecord(
                    file_path=str(file_path),
                    file_name=file_path.name,
                    file_type="PDF",
                    page_count=page_count,
                    file_hash=file_hash,
                    parse_source="PDF-Text",
                    parse_ok=False,
                    error_message="未检测到可提取的发票文本（可能是纯图片扫描件）",
                )
            )
    finally:
        doc.close()

    return records
