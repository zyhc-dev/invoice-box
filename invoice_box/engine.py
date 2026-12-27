"""统一扫描与查重引擎。"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Iterable, Optional

from .models import InvoiceRecord, ScanSummary
from .parser_ofd import parse_ofd_file
from .parser_pdf import parse_pdf_file

SUPPORTED_EXTS = {".pdf", ".ofd"}


def collect_invoice_files(paths: Iterable[str | Path], recursive: bool = True) -> list[Path]:
    """从文件或文件夹列表中收集所有 PDF / OFD 文件（去重且稳定排序）。"""
    found: list[Path] = []
    seen: set[str] = set()

    for raw in paths:
        p = Path(raw)
        if not p.exists():
            continue
        if p.is_file():
            if p.suffix.lower() in SUPPORTED_EXTS:
                key = str(p.resolve()).lower()
                if key not in seen:
                    seen.add(key)
                    found.append(p)
        elif p.is_dir():
            iterator = p.rglob("*") if recursive else p.glob("*")
            for item in iterator:
                if item.is_file() and item.suffix.lower() in SUPPORTED_EXTS:
                    key = str(item.resolve()).lower()
                    if key not in seen:
                        seen.add(key)
                        found.append(item)

    found.sort(key=lambda x: str(x).lower())
    return found


def mark_duplicates(records: list[InvoiceRecord]) -> None:
    """
    执行双层精准查重：
    1) 优先依据“发票代码 + 发票号码”查重（跨格式 PDF/OFD 重复也能抓出来！）
    2) 若未识别到发票号，则依据文件内容 SHA256 查重
    """
    seen_keys: dict[str, InvoiceRecord] = {}
    seen_hashes: dict[str, InvoiceRecord] = {}

    for rec in records:
        rec.is_duplicate = False
        rec.duplicate_of = ""
        rec.duplicate_reason = ""

        dkey = rec.dedup_key
        if dkey:
            if dkey in seen_keys:
                origin = seen_keys[dkey]
                rec.is_duplicate = True
                rec.duplicate_of = origin.file_name
                rec.duplicate_reason = f"发票号码重复（与 {origin.file_name} 相同）"
                rec.selected = False
                continue
            seen_keys[dkey] = rec

        if rec.file_hash:
            if rec.file_hash in seen_hashes:
                origin = seen_hashes[rec.file_hash]
                rec.is_duplicate = True
                rec.duplicate_of = origin.file_name
                rec.duplicate_reason = f"文件内容完全相同（与 {origin.file_name} 相同）"
                rec.selected = False
                continue
            seen_hashes[rec.file_hash] = rec


def summarize_records(records: list[InvoiceRecord]) -> ScanSummary:
    """统计汇总数据（只把非重复有效发票计入报销总额）。"""
    summary = ScanSummary(total_files=len(records), records=records)
    for rec in records:
        if rec.file_type == "PDF":
            summary.pdf_count += 1
        elif rec.file_type == "OFD":
            summary.ofd_count += 1

        if not rec.parse_ok:
            summary.failed_count += 1
            continue

        if rec.is_duplicate:
            summary.duplicate_count += 1
            continue

        summary.valid_count += 1
        if rec.total_amount is not None:
            summary.unique_total_amount = round(summary.unique_total_amount + rec.total_amount, 2)
        if rec.amount_excl_tax is not None:
            summary.unique_excl_tax_amount = round(summary.unique_excl_tax_amount + rec.amount_excl_tax, 2)
        if rec.tax_amount is not None:
            summary.unique_tax_amount = round(summary.unique_tax_amount + rec.tax_amount, 2)

    return summary


def scan_invoices(
    paths: Iterable[str | Path],
    recursive: bool = True,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
) -> ScanSummary:
    """扫描、解析、查重并汇总所有发票。"""
    files = collect_invoice_files(paths, recursive=recursive)
    records: list[InvoiceRecord] = []
    total = len(files)

    for idx, fp in enumerate(files, start=1):
        if progress_cb:
            progress_cb(idx, total, fp.name)
        ext = fp.suffix.lower()
        if ext == ".pdf":
            records.extend(parse_pdf_file(fp))
        elif ext == ".ofd":
            records.extend(parse_ofd_file(fp))

    mark_duplicates(records)
    return summarize_records(records)
