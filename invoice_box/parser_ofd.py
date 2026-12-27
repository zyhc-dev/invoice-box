"""OFD 电子发票解析器（纯本地零外部依赖，兼容传统增值税 OFD 与全电数电票 OFD）。"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Optional

from .models import InvoiceRecord
from .parser_common import (
    TextSpan,
    clean_company_name,
    extract_fields_from_text_and_spans,
    infer_category,
    normalize_date,
    parse_money,
)
from .parser_pdf import compute_sha256


def _local_name(tag: str) -> str:
    """去除 XML 命名空间前缀，只保留标签名。"""
    if "}" in tag:
        return tag.split("}", 1)[1]
    if ":" in tag:
        return tag.split(":", 1)[1]
    return tag


def _find_first_text(root: ET.Element, candidate_tags: list[str]) -> str:
    """按候选标签顺序深度优先查找第一个非空文本。"""
    lower_set = {t.lower() for t in candidate_tags}
    # 按优先级外层循环确保准确命中
    for target in candidate_tags:
        t_low = target.lower()
        for elem in root.iter():
            if _local_name(elem.tag).lower() == t_low:
                if elem.text and elem.text.strip():
                    return elem.text.strip()
    # 模糊兜底
    for elem in root.iter():
        if _local_name(elem.tag).lower() in lower_set and elem.text and elem.text.strip():
            return elem.text.strip()
    return ""


def _find_nested_text(root: ET.Element, parent_tags: list[str], child_tags: list[str]) -> str:
    """在指定父节点（如 Buyer / Seller）内查找子节点文本。"""
    p_set = {t.lower() for t in parent_tags}
    c_list = [t.lower() for t in child_tags]
    for elem in root.iter():
        if _local_name(elem.tag).lower() in p_set:
            for c_target in c_list:
                for sub in elem.iter():
                    if _local_name(sub.tag).lower() == c_target and sub.text and sub.text.strip():
                        return sub.text.strip()
    return ""


def _try_parse_original_invoice_xml(zf: zipfile.ZipFile, record: InvoiceRecord) -> bool:
    """
    优先解析 OFD 内嵌的结构化原始发票 XML（如 Doc_0/Attachs/original_invoice.xml）。
    这是国家税务总局增值税电子发票与数电票的官方标准结构，字段准确率 100%。
    """
    xml_candidates: list[str] = []
    for name in zf.namelist():
        low = name.lower()
        if not low.endswith(".xml"):
            continue
        if "original_invoice" in low or "einvoice" in low or "attachs/" in low:
            xml_candidates.insert(0, name)
        elif "customdata" in low:
            xml_candidates.append(name)

    for xml_name in xml_candidates:
        try:
            raw_bytes = zf.read(xml_name)
            root = ET.fromstring(raw_bytes)
        except Exception:
            continue

        # 检查是否包含发票特征字段
        inv_no = _find_first_text(
            root,
            ["InvoiceNo", "InvoiceNumber", "EInvoiceNo", "Fphm", "fphm"],
        )
        total_str = _find_first_text(
            root,
            [
                "TaxInclusiveTotalAmount",
                "TotalTax-includedAmount",
                "TotalAmount",
                "Jshj",
                "jshj",
                "AmountWithTax",
            ],
        )
        seller = _find_first_text(root, ["SellerName", "Xsfmc", "xsfmc"]) or _find_nested_text(
            root, ["Seller", "SellerInfo", "Xsf"], ["SellerName", "Name", "Mc"]
        )
        buyer = _find_first_text(root, ["BuyerName", "Gmfmc", "gmfmc"]) or _find_nested_text(
            root, ["Buyer", "BuyerInfo", "Gmf"], ["BuyerName", "Name", "Mc"]
        )

        if not inv_no and not total_str and not seller:
            continue

        record.invoice_number = inv_no
        record.invoice_code = _find_first_text(root, ["InvoiceCode", "EInvoiceCode", "Fpdm", "fpdm"])
        record.issue_date = normalize_date(
            _find_first_text(root, ["IssueTime", "IssueDate", "InvoiceDate", "Kprq", "kprq"])
        )
        record.buyer_name = clean_company_name(buyer)
        record.seller_name = clean_company_name(seller)
        record.buyer_tax_id = _find_first_text(root, ["BuyerTaxID", "Gmfnsrsbh"]) or _find_nested_text(
            root, ["Buyer", "BuyerInfo", "Gmf"], ["BuyerTaxID", "TaxID", "TaxpayerId", "Nsrsbh"]
        )
        record.seller_tax_id = _find_first_text(root, ["SellerTaxID", "Xsfnsrsbh"]) or _find_nested_text(
            root, ["Seller", "SellerInfo", "Xsf"], ["SellerTaxID", "TaxID", "TaxpayerId", "Nsrsbh"]
        )
        record.total_amount = parse_money(total_str)
        record.amount_excl_tax = parse_money(
            _find_first_text(root, ["TaxExclusiveTotalAmount", "TotalAmWithoutTax", "Hjje", "hjje"])
        )
        record.tax_amount = parse_money(
            _find_first_text(root, ["TaxTotalAmount", "TotalTaxAmount", "Hjse", "hjse"])
        )
        record.check_code = _find_first_text(root, ["InvoiceCheckCode", "CheckCode", "Jym", "jym"])
        record.remarks = _find_first_text(root, ["Note", "Remarks", "Bz", "bz"])

        # 提取所有项目/货物名称
        items: list[str] = []
        item_tags = {"itemname", "goodsname", "xmmc", "hwmc", "projectname"}
        for elem in root.iter():
            if _local_name(elem.tag).lower() in item_tags and elem.text and elem.text.strip():
                val = elem.text.strip()
                if val not in items:
                    items.append(val)
        if items:
            record.item_name = "；".join(items[:3])
            if len(items) > 3:
                record.item_name += f" 等{len(items)}项"

        # 票种
        raw_type = _find_first_text(root, ["InvoiceTypeName", "EInvoiceType", "HeaderTitle", "Fplxmc"])
        if raw_type:
            record.invoice_type = raw_type
        elif len(record.invoice_number) == 20:
            record.invoice_type = "数电普票"
        else:
            record.invoice_type = "增值税电子发票(OFD)"

        # 补齐不含税/税额差值
        if record.total_amount is not None:
            if record.amount_excl_tax is not None and record.tax_amount is None:
                record.tax_amount = round(record.total_amount - record.amount_excl_tax, 2)
            elif record.tax_amount is not None and record.amount_excl_tax is None:
                record.amount_excl_tax = round(record.total_amount - record.tax_amount, 2)

        record.category = infer_category(record.item_name, record.seller_name, record.invoice_type)
        record.parse_source = f"OFD-XML ({Path(xml_name).name})"
        record.parse_ok = True
        return True

    return False


def _extract_ofd_page_text_and_spans(zf: zipfile.ZipFile) -> tuple[str, list[TextSpan]]:
    """从 OFD 页面 Content.xml 提取所有 TextObject 文本及归一化坐标。"""
    page_w, page_h = 210.0, 140.0  # 标准电子发票常见尺寸 mm

    # 尝试读取 Document.xml 获取真实 PhysicalBox
    for name in zf.namelist():
        if name.lower().endswith("document.xml"):
            try:
                doc_root = ET.fromstring(zf.read(name))
                for elem in doc_root.iter():
                    if _local_name(elem.tag) == "PhysicalBox" and elem.text:
                        parts = [float(x) for x in elem.text.strip().split()]
                        if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
                            page_w, page_h = parts[2], parts[3]
                            break
            except Exception:
                pass

    content_files = sorted(
        n for n in zf.namelist()
        if re.search(r"pages/page_\d+/content\.xml$", n.lower())
    )
    if not content_files:
        content_files = sorted(n for n in zf.namelist() if n.lower().endswith("content.xml") and "tpl" not in n.lower())

    spans: list[TextSpan] = []
    lines_for_text: list[tuple[float, float, str]] = []

    for cf in content_files:
        try:
            root = ET.fromstring(zf.read(cf))
        except Exception:
            continue
        for elem in root.iter():
            if _local_name(elem.tag) != "TextObject":
                continue
            boundary = elem.attrib.get("Boundary", "0 0 0 0")
            try:
                bx, by, bw, bh = [float(x) for x in boundary.strip().split()[:4]]
            except Exception:
                bx, by, bw, bh = 0.0, 0.0, 0.0, 0.0

            texts = []
            for sub in elem.iter():
                if _local_name(sub.tag) == "TextCode" and sub.text:
                    texts.append(sub.text)
            joined = "".join(texts).strip()
            if not joined:
                continue

            spans.append(
                TextSpan(
                    text=joined,
                    x0=bx / page_w,
                    y0=by / page_h,
                    x1=(bx + bw) / page_w,
                    y1=(by + bh) / page_h,
                )
            )
            lines_for_text.append((by, bx, joined))

    # 按 y 分行、x 排序拼接阅读文本
    lines_for_text.sort(key=lambda item: (round(item[0] / 3.0), item[1]))
    full_lines: list[str] = []
    cur_y: Optional[float] = None
    cur_buf: list[str] = []
    for y, _, txt in lines_for_text:
        if cur_y is None or abs(y - cur_y) <= 3.5:
            cur_buf.append(txt)
            if cur_y is None:
                cur_y = y
        else:
            full_lines.append(" ".join(cur_buf))
            cur_buf = [txt]
            cur_y = y
    if cur_buf:
        full_lines.append(" ".join(cur_buf))

    return "\n".join(full_lines), spans


def parse_ofd_file(file_path: Path) -> list[InvoiceRecord]:
    """解析单个 OFD 发票文件。"""
    file_hash = compute_sha256(file_path)
    rec = InvoiceRecord(
        file_path=str(file_path),
        file_name=file_path.name,
        file_type="OFD",
        file_hash=file_hash,
    )

    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            # 1) 优先尝试官方内嵌结构化发票 XML
            if _try_parse_original_invoice_xml(zf, rec):
                return [rec]

            # 2) 兜底解析 OFD 页面文本层
            full_text, spans = _extract_ofd_page_text_and_spans(zf)
            rec.parse_source = "OFD-Text"
            extract_fields_from_text_and_spans(full_text, spans, rec)
            return [rec]
    except zipfile.BadZipFile:
        rec.parse_source = "OFD-Error"
        rec.parse_ok = False
        rec.error_message = "文件不是有效的 OFD 压缩包格式"
        return [rec]
    except Exception as exc:
        rec.parse_source = "OFD-Error"
        rec.parse_ok = False
        rec.error_message = f"解析 OFD 失败：{exc}"
        return [rec]
