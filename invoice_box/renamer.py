"""发票一键规范重命名与 OFD 批量转 PDF 归档器。"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .models import InvoiceRecord
from .ofd_renderer import convert_ofd_to_pdf

DEFAULT_TEMPLATE = "{date}_{category}_{seller}_{amount}元_{number}"

PRESET_TEMPLATES: dict[str, str] = {
    "推荐：日期_分类_销售方_金额_号末6位": "{date}_{category}_{seller}_{amount}元_{num6}",
    "财务规范：日期_销售方_金额元_完整发票号": "{date}_{seller}_{amount}元_{number}",
    "极简报销：分类_金额元_销售方_日期": "{category}_{amount}元_{seller}_{date}",
    "按购买方归档：购买方_日期_金额元_销售方": "{buyer}_{date}_{amount}元_{seller}",
}

INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


@dataclass
class RenameResult:
    source_path: str
    target_path: str
    ok: bool
    message: str = ""


def sanitize_filename_part(val: str, max_len: int = 24) -> str:
    """清洗文件名非法字符并截断过长文本。"""
    s = INVALID_FILENAME_CHARS.sub("", (val or "").strip())
    s = re.sub(r"\s+", "", s)
    if len(s) > max_len:
        s = s[:max_len]
    return s


def format_target_stem(record: InvoiceRecord, template: str = DEFAULT_TEMPLATE) -> str:
    """根据模板渲染规范文件名（不含扩展名）。"""
    num = record.invoice_number or "无号"
    num6 = num[-6:] if len(num) >= 6 else num
    amt = f"{record.total_amount:.2f}" if record.total_amount is not None else "未知金额"

    mapping = {
        "date": sanitize_filename_part(record.issue_date or "未知日期", 16),
        "category": sanitize_filename_part(record.category or "其他费用", 12),
        "seller": sanitize_filename_part(record.seller_name or "未知销售方", 20),
        "buyer": sanitize_filename_part(record.buyer_name or "未知购买方", 20),
        "amount": amt,
        "number": sanitize_filename_part(num, 24),
        "num6": sanitize_filename_part(num6, 10),
        "code": sanitize_filename_part(record.invoice_code or "", 14),
        "item": sanitize_filename_part(record.item_name or "发票", 18),
        "type": sanitize_filename_part(record.invoice_type or "发票", 12),
    }

    try:
        rendered = template.format(**mapping)
    except Exception:
        rendered = f"{mapping['date']}_{mapping['seller']}_{mapping['amount']}元_{mapping['num6']}"

    rendered = INVALID_FILENAME_CHARS.sub("_", rendered)
    rendered = re.sub(r"_{2,}", "_", rendered).strip("_ .")
    if not rendered:
        rendered = record.path_obj.stem
    return rendered


def batch_rename_and_organize(
    records: Iterable[InvoiceRecord],
    output_dir: str | Path,
    template: str = DEFAULT_TEMPLATE,
    convert_ofd: bool = False,
    group_by_category: bool = False,
    exclude_duplicates: bool = True,
) -> list[RenameResult]:
    """
    安全复制并规范重命名所有选中发票到目标目录（绝不破坏用户原始文件！）。
    - convert_ofd=True 时，自动将 OFD 发票离线转为高清 PDF 一并归档
    - group_by_category=True 时，按费用分类自动建子文件夹（餐饮费/交通出行/住宿费...）
    """
    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    results: list[RenameResult] = []
    processed_sources: set[str] = set()

    for rec in records:
        if exclude_duplicates and rec.is_duplicate:
            continue

        src = Path(rec.file_path)
        src_key = str(src.resolve()).lower()
        # 多页 PDF 同源只复制一次避免重名覆盖冲突
        if src_key in processed_sources:
            continue
        processed_sources.add(src_key)

        if not src.exists():
            results.append(RenameResult(rec.file_path, "", False, "原文件不存在"))
            continue

        target_dir = out_root / sanitize_filename_part(rec.category or "其他费用", 14) if group_by_category else out_root
        target_dir.mkdir(parents=True, exist_ok=True)

        stem = format_target_stem(rec, template)
        is_ofd = src.suffix.lower() == ".ofd"
        target_ext = ".pdf" if (is_ofd and convert_ofd) else src.suffix.lower()

        candidate = target_dir / f"{stem}{target_ext}"
        counter = 2
        while candidate.exists():
            candidate = target_dir / f"{stem}({counter}){target_ext}"
            counter += 1

        try:
            if is_ofd and convert_ofd:
                convert_ofd_to_pdf(src, candidate)
                results.append(RenameResult(rec.file_path, str(candidate), True, "OFD 已转 PDF 并重命名"))
            else:
                shutil.copy2(src, candidate)
                results.append(RenameResult(rec.file_path, str(candidate), True, "已重命名归档"))
        except Exception as exc:
            results.append(RenameResult(rec.file_path, str(candidate), False, f"处理失败：{exc}"))

    return results
