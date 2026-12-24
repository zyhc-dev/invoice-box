"""票小助 (InvoiceBox) 开源命令行入口。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .engine import scan_invoices
from .exporter import export_to_excel
from .printer import create_imposed_pdf
from .renamer import DEFAULT_TEMPLATE, batch_rename_and_organize


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="invoice-box",
        description="票小助 (InvoiceBox) - 纯本地离线 OFD/PDF 电子发票解析、查重、汇总、重命名与 A4 拼版工具",
    )
    parser.add_argument("-v", "--version", action="version", version=f"InvoiceBox {__version__}")
    parser.add_argument("inputs", nargs="+", help="要扫描的发票文件或文件夹路径")
    parser.add_argument("--no-recursive", action="store_true", help="不递归子文件夹")
    parser.add_argument("--excel", type=str, default="", help="导出报销汇总 Excel 路径，例如 report.xlsx")
    parser.add_argument("--rename-dir", type=str, default="", help="规范重命名输出文件夹路径")
    parser.add_argument("--template", type=str, default=DEFAULT_TEMPLATE, help="重命名模板")
    parser.add_argument("--ofd-to-pdf", action="store_true", help="重命名归档时自动将 OFD 转为 PDF")
    parser.add_argument("--group-category", action="store_true", help="重命名归档时按费用分类建子文件夹")
    parser.add_argument("--impose", type=str, default="", help="导出 A4 拼版打印 PDF 路径，例如 print_a4.pdf")
    parser.add_argument("--layout", choices=["2in1", "4in1", "1in1"], default="2in1", help="A4 拼版布局（默认 2in1）")
    parser.add_argument("--include-duplicates", action="store_true", help="导出/拼版时包含重复发票（默认自动跳过）")

    args = parser.parse_args(argv)
    summary = scan_invoices(args.inputs, recursive=not args.no_recursive)

    print(
        f"\n[扫描完成] 共 {summary.total_files} 项 "
        f"(PDF: {summary.pdf_count}, OFD: {summary.ofd_count}) | "
        f"有效: {summary.valid_count} | 重复: {summary.duplicate_count} | 异常: {summary.failed_count}"
    )
    print(f"[报销总额] 去重后价税合计: ¥{summary.unique_total_amount:,.2f}\n")

    for i, r in enumerate(summary.records, start=1):
        flag = "重复" if r.is_duplicate else ("异常" if not r.parse_ok else "正常")
        print(
            f"{i:>2}. [{flag}] [{r.file_type}] {r.issue_date or '-':10} | "
            f"¥{r.display_amount:>9} | {r.category:6} | "
            f"{(r.seller_name or r.file_name)[:24]}"
        )

    exclude_dup = not args.include_duplicates

    if args.excel:
        out = export_to_excel(summary.records, args.excel, exclude_duplicates=exclude_dup)
        print(f"\n[OK] 报销台账 Excel 已生成: {out.resolve()}")

    if args.rename_dir:
        res = batch_rename_and_organize(
            summary.records,
            args.rename_dir,
            template=args.template,
            convert_ofd=args.ofd_to_pdf,
            group_by_category=args.group_category,
            exclude_duplicates=exclude_dup,
        )
        ok_cnt = sum(1 for item in res if item.ok)
        print(f"[OK] 规范重命名归档完成: {ok_cnt}/{len(res)} -> {Path(args.rename_dir).resolve()}")

    if args.impose:
        out_pdf, placed, pages = create_imposed_pdf(
            summary.records,
            args.impose,
            layout=args.layout,
            exclude_duplicates=exclude_dup,
        )
        print(f"[OK] A4 拼版打印 PDF 已生成 ({args.layout}): {placed} 张发票 -> {pages} 页 -> {out_pdf.resolve()}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
