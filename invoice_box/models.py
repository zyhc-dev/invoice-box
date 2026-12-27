"""数据模型定义。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class InvoiceRecord:
    """单张电子发票的结构化记录。"""

    file_path: str
    file_name: str
    file_type: str  # "PDF" | "OFD"
    page_index: int = 0  # 在原文件中的页码（0-based）
    page_count: int = 1
    file_hash: str = ""

    # 核心票面字段
    invoice_type: str = ""          # 如：电子发票（普通发票）/ 增值税电子普通发票 / 铁路电子客票
    invoice_code: str = ""          # 发票代码（传统票10~12位，数电票为空）
    invoice_number: str = ""        # 发票号码（数电票20位 / 传统票8位）
    issue_date: str = ""            # 开票日期 YYYY-MM-DD
    buyer_name: str = ""            # 购买方名称
    buyer_tax_id: str = ""          # 购买方税号
    seller_name: str = ""           # 销售方名称
    seller_tax_id: str = ""         # 销售方税号
    category: str = ""              # 费用大类（如：餐饮服务、运输服务、住宿服务、办公用品等）
    item_name: str = ""             # 货物或应税劳务/服务名称（主项）
    amount_excl_tax: Optional[float] = None  # 不含税金额
    tax_amount: Optional[float] = None       # 税额
    total_amount: Optional[float] = None     # 价税合计（含税总额）
    check_code: str = ""            # 校验码
    remarks: str = ""               # 备注

    # 解析与查重状态
    parse_source: str = ""          # 如 "OFD-XML" / "OFD-Text" / "PDF-Text"
    parse_ok: bool = True
    error_message: str = ""
    is_duplicate: bool = False
    duplicate_of: str = ""          # 首次出现的同名/同号发票文件名
    duplicate_reason: str = ""      # 如 "发票号码重复" / "文件内容完全相同"
    selected: bool = True           # GUI/导出时是否勾选参与处理

    @property
    def dedup_key(self) -> Optional[str]:
        """用于逻辑查重的主键：优先发票代码+号码。"""
        num = (self.invoice_number or "").strip()
        code = (self.invoice_code or "").strip()
        if num and len(num) >= 8:
            return f"{code}#{num}"
        return None

    @property
    def display_amount(self) -> str:
        if self.total_amount is None:
            return "-"
        return f"{self.total_amount:.2f}"

    @property
    def path_obj(self) -> Path:
        return Path(self.file_path)


@dataclass
class ScanSummary:
    """扫描结果汇总统计。"""

    total_files: int = 0
    valid_count: int = 0
    duplicate_count: int = 0
    failed_count: int = 0
    unique_total_amount: float = 0.0
    unique_excl_tax_amount: float = 0.0
    unique_tax_amount: float = 0.0
    pdf_count: int = 0
    ofd_count: int = 0
    records: list[InvoiceRecord] = field(default_factory=list)
