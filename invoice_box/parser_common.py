"""发票文本解析通用规则（同时服务于 PDF 与 OFD 文本层）。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from .models import InvoiceRecord


@dataclass
class TextSpan:
    """带页面归一化坐标的文本片段。"""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2.0

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2.0


# 常见发票品名到报销分类的智能映射
CATEGORY_KEYWORDS: list[tuple[str, list[str]]] = [
    ("餐饮费", ["餐饮", "餐费", "饮食", "外卖", "食品", "饮料", "咖啡", "酒水"]),
    ("交通出行", ["运输服务", "客运", "打车", "滴滴", "出租车", "网约车", "铁路", "火车", "机票", "航空", "通行费", "高速", "停车", "汽油", "加油", "充电"]),
    ("住宿费", ["住宿", "酒店", "宾馆", "旅馆", "民宿"]),
    ("办公用品", ["办公用品", "文具", "纸制品", "打印", "耗材", "硒鼓", "墨盒"]),
    ("通讯与网络", ["电信", "通信", "宽带", "话费", "云服务", "服务器", "信息技术", "软件服务"]),
    ("快递物流", ["快递", "物流", "收派服务", "搬运", "货运"]),
    ("电子设备", ["计算机", "电脑", "手机", "外设", "电子产品", "硬件", "数码", "显示器", "键盘", "鼠标"]),
    ("会议培训", ["会议", "会务", "培训", "教育", "咨询", "展览"]),
    ("技术与服务", ["现代服务", "技术服务", "设计服务", "广告", "推广", "维护", "修理"]),
]


def normalize_date(raw: str) -> str:
    """将多种中文/符号日期格式统一为 YYYY-MM-DD。"""
    if not raw:
        return ""
    s = raw.strip()
    m = re.search(r"(20\d{2})\s*[年/\-\.]\s*(\d{1,2})\s*[月/\-\.]\s*(\d{1,2})\s*日?", s)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m2 = re.search(r"\b(20\d{2})(\d{2})(\d{2})\b", s)
    if m2:
        return f"{m2.group(1)}-{m2.group(2)}-{m2.group(3)}"
    return s


def parse_money(raw: str) -> Optional[float]:
    """安全解析金额字符串。"""
    if raw is None:
        return None
    s = str(raw).strip()
    s = s.replace(",", "").replace("，", "").replace("¥", "").replace("￥", "").replace("元", "").strip()
    m = re.search(r"-?\d+(?:\.\d{1,2})?", s)
    if not m:
        return None
    try:
        return round(float(m.group(0)), 2)
    except ValueError:
        return None


def chinese_upper_to_float(cn: str) -> Optional[float]:
    """将中文大写金额（如 壹佰贰拾捌元伍角整）转为浮点数用于核验/兜底。"""
    if not cn:
        return None
    s = re.sub(r"[^\u4e00-\u9fa5]", "", cn)
    if not s:
        return None
    digit_map = {
        "零": 0, "壹": 1, "贰": 2, "叁": 3, "肆": 4,
        "伍": 5, "陆": 6, "柒": 7, "捌": 8, "玖": 9,
    }
    unit_map = {"拾": 10, "佰": 100, "仟": 1000}
    big_unit_map = {"万": 10000, "亿": 100000000}

    neg = False
    if s.startswith("负"):
        neg = True
        s = s[1:]
    s = s.replace("圆", "元").replace("整", "").replace("正", "")

    integer_part = s
    frac_part = ""
    if "元" in s:
        integer_part, frac_part = s.split("元", 1)

    total = 0.0
    if integer_part:
        section = 0
        number = 0
        for ch in integer_part:
            if ch in digit_map:
                number = digit_map[ch]
            elif ch in unit_map:
                if number == 0 and ch == "拾":
                    number = 1
                section += number * unit_map[ch]
                number = 0
            elif ch in big_unit_map:
                section += number
                total += section * big_unit_map[ch]
                section = 0
                number = 0
        total += section + number

    if frac_part:
        m_jiao = re.search(r"([零壹贰叁肆伍陆柒捌玖])角", frac_part)
        m_fen = re.search(r"([零壹贰叁肆伍陆柒捌玖])分", frac_part)
        if m_jiao:
            total += digit_map[m_jiao.group(1)] * 0.1
        if m_fen:
            total += digit_map[m_fen.group(1)] * 0.01

    if total == 0.0 and "零" not in s:
        return None
    return round(-total if neg else total, 2)


def infer_category(item_name: str, seller_name: str = "", invoice_type: str = "") -> str:
    """根据品名、销售方和票种推断报销费用分类。"""
    combined = f"{item_name} {seller_name} {invoice_type}"
    for cat, kws in CATEGORY_KEYWORDS:
        if any(kw in combined for kw in kws):
            return cat
    # 如果包含 *分类*品名，取星号中间部分
    m = re.search(r"\*([^*]{2,16})\*", item_name or "")
    if m:
        return m.group(1).strip()
    return "其他费用"


def clean_company_name(raw: str) -> str:
    """清洗提取到的企业/个人名称，去除尾部噪音字段。"""
    if not raw:
        return ""
    s = raw.strip()
    s = re.sub(r"^[\s:：]+", "", s)
    # 截断同行串入的常见标签
    stop_tokens = [
        "纳税人识别号", "统一社会信用代码", "销售方", "购买方", "开票日期",
        "发票号码", "发票代码", "密码区", "地址", "电话", "开户行", "账号",
    ]
    for tok in stop_tokens:
        idx = s.find(tok)
        if idx > 0:
            s = s[:idx]
    s = re.sub(r"\s+", "", s).strip("：:()（）-—")
    return s


def extract_fields_from_text_and_spans(
    full_text: str,
    spans: list[TextSpan],
    record: InvoiceRecord,
) -> InvoiceRecord:
    """
    结合全文正则与空间坐标，从 PDF 或 OFD 文本层中提取标准中国电子发票字段。
    完美兼容：
    1) 全面数字化电子发票（数电票，20位发票号码，左右分栏购销方）
    2) 传统增值税电子普通/专用发票（10/12位代码 + 8位号码，上下分栏购销方）
    3) 铁路电子客票 / 航空行程单等常见报销票据
    """
    text = full_text.replace("\u3000", " ")
    compact = re.sub(r"[ \t]+", " ", text)

    # 1. 发票类型
    if "电子发票（增值税专用发票）" in text or "电子发票(增值税专用发票)" in text:
        record.invoice_type = "数电专票"
    elif "电子发票（普通发票）" in text or "电子发票(普通发票)" in text:
        record.invoice_type = "数电普票"
    elif "增值税电子专用发票" in text:
        record.invoice_type = "增值税电子专票"
    elif "增值税电子普通发票" in text:
        record.invoice_type = "增值税电子普票"
    elif "铁路电子客票" in text or "电子客票" in text:
        record.invoice_type = "铁路电子客票"
    elif "航空运输电子客票行程单" in text:
        record.invoice_type = "航空电子行程单"
    elif "通用机打发票" in text:
        record.invoice_type = "通用机打发票"
    elif "发票" in text:
        record.invoice_type = "电子发票"

    # 2. 发票代码（传统发票 10 或 12 位）
    m_code = re.search(r"发\s*票\s*代\s*码\s*[:：]?\s*(\d{10,12})", compact)
    if m_code:
        record.invoice_code = m_code.group(1)

    # 3. 发票号码（优先 20 位全电，其次 8 位传统）
    m_num20 = re.search(r"发\s*票\s*号\s*码\s*[:：]?\s*(\d{20})", compact)
    if m_num20:
        record.invoice_number = m_num20.group(1)
    else:
        m_num8 = re.search(r"发\s*票\s*号\s*码\s*[:：]?\s*(\d{8,20})", compact)
        if m_num8:
            record.invoice_number = m_num8.group(1)
        else:
            # 兜底查找独立的 20 位全电发票号（通常以年份2位+省码2位开头）
            m_any20 = re.search(r"\b(2\d{19})\b", compact)
            if m_any20:
                record.invoice_number = m_any20.group(1)

    # 4. 开票日期
    m_date = re.search(
        r"开\s*票\s*日\s*期\s*[:：]?\s*(20\d{2}\s*[年/\-\.]\s*\d{1,2}\s*[月/\-\.]\s*\d{1,2}\s*日?)",
        compact,
    )
    if m_date:
        record.issue_date = normalize_date(m_date.group(1))
    else:
        m_any_date = re.search(r"(20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日)", compact)
        if m_any_date:
            record.issue_date = normalize_date(m_any_date.group(1))

    # 5. 校验码
    m_chk = re.search(r"校\s*验\s*码\s*[:：]?\s*([0-9 ]{20,25})", compact)
    if m_chk:
        record.check_code = re.sub(r"\s+", "", m_chk.group(1))

    # 6. 购买方 & 销售方名称、税号（优先基于坐标分栏，兜底基于正则）
    _extract_parties(compact, spans, record)

    # 7. 金额提取（价税合计、不含税金额、税额）
    _extract_amounts(compact, spans, record)

    # 8. 货物或服务名称
    m_items = re.findall(r"\*[^*\n]{1,20}\*[^\n\s]{1,40}", text)
    if m_items:
        # 去重保序
        seen: list[str] = []
        for it in m_items:
            it_clean = it.strip()
            if it_clean not in seen:
                seen.append(it_clean)
        record.item_name = "；".join(seen[:3])
        if len(seen) > 3:
            record.item_name += f" 等{len(seen)}项"
    elif record.invoice_type == "铁路电子客票":
        record.item_name = "铁路客票"
    elif record.invoice_type == "航空电子行程单":
        record.item_name = "航空机票"

    if not record.category:
        record.category = infer_category(record.item_name, record.seller_name, record.invoice_type)

    # 判断是否解析有效
    if not record.invoice_number and record.total_amount is None and not record.seller_name:
        record.parse_ok = False
        record.error_message = "未识别到标准发票文本（可能是纯图片扫描件）"

    return record


def _extract_parties(compact: str, spans: list[TextSpan], record: InvoiceRecord) -> None:
    """利用坐标分栏和文本模式精准区分购买方与销售方。"""
    # 策略 A：通过坐标寻找所有 "名称：" 和 "纳税人识别号：" 文本
    # 数电票通常：购买方在左侧 (cx < 0.52)，销售方在右侧 (cx >= 0.48)，两者 y 坐标接近
    # 传统票通常：购买方在上方 (cy < 0.45)，销售方在下方 (cy > 0.60)
    if spans:
        buyer_names: list[str] = []
        seller_names: list[str] = []
        buyer_ids: list[str] = []
        seller_ids: list[str] = []

        # 判断是否左右分栏（数电票特征：存在 “销售方信息” 或 两个 “名称” y 差值很小）
        name_spans = [
            sp for sp in spans
            if re.search(r"名\s*称\s*[:：]", sp.text)
        ]
        tax_spans = [
            sp for sp in spans
            if re.search(r"(?:统一社会信用代码|纳税人识别号).*?[:：]", sp.text)
        ]

        is_side_by_side = False
        if len(name_spans) >= 2:
            ys = sorted(sp.cy for sp in name_spans[:2])
            xs = sorted(sp.cx for sp in name_spans[:2])
            if abs(ys[1] - ys[0]) < 0.08 and (xs[1] - xs[0]) > 0.25:
                is_side_by_side = True
        if "销售方信息" in compact and "购买方信息" in compact:
            is_side_by_side = True

        for sp in name_spans:
            val = re.sub(r"^.*?名\s*称\s*[:：]\s*", "", sp.text).strip()
            if not val:
                # 查找同行右侧最近的文本片段
                val = _find_right_neighbor_text(sp, spans, max_dx=0.45)
            val = clean_company_name(val)
            if not val:
                continue
            if is_side_by_side:
                if sp.cx < 0.48:
                    buyer_names.append(val)
                else:
                    seller_names.append(val)
            else:
                if sp.cy < 0.50:
                    buyer_names.append(val)
                else:
                    seller_names.append(val)

        for sp in tax_spans:
            m_tid = re.search(r"([0-9A-Z]{15,20})", sp.text)
            tid = m_tid.group(1) if m_tid else ""
            if not tid:
                neighbor = _find_right_neighbor_text(sp, spans, max_dx=0.40)
                m_tid2 = re.search(r"([0-9A-Z]{15,20})", neighbor)
                tid = m_tid2.group(1) if m_tid2 else ""
            if not tid:
                continue
            if is_side_by_side:
                if sp.cx < 0.48:
                    buyer_ids.append(tid)
                else:
                    seller_ids.append(tid)
            else:
                if sp.cy < 0.50:
                    buyer_ids.append(tid)
                else:
                    seller_ids.append(tid)

        if buyer_names and not record.buyer_name:
            record.buyer_name = buyer_names[0]
        if seller_names and not record.seller_name:
            record.seller_name = seller_names[0]
        if buyer_ids and not record.buyer_tax_id:
            record.buyer_tax_id = buyer_ids[0]
        if seller_ids and not record.seller_tax_id:
            record.seller_tax_id = seller_ids[0]

    # 策略 B：纯文本正则兜底
    if not record.buyer_name or not record.seller_name:
        matches = re.findall(r"名\s*称\s*[:：]\s*([^\n\r]{2,50})", compact)
        cleaned = [clean_company_name(m) for m in matches]
        cleaned = [c for c in cleaned if len(c) >= 2]
        if len(cleaned) >= 1 and not record.buyer_name:
            record.buyer_name = cleaned[0]
        if len(cleaned) >= 2 and not record.seller_name:
            record.seller_name = cleaned[-1]

    if not record.buyer_tax_id or not record.seller_tax_id:
        tids = re.findall(r"(?:统一社会信用代码(?:/纳税人识别号)?|纳税人识别号)\s*[:：]?\s*([0-9A-Z]{15,20})", compact)
        if len(tids) >= 1 and not record.buyer_tax_id:
            record.buyer_tax_id = tids[0]
        if len(tids) >= 2 and not record.seller_tax_id:
            record.seller_tax_id = tids[-1]


def _find_right_neighbor_text(anchor: TextSpan, spans: list[TextSpan], max_dx: float = 0.40) -> str:
    """在同一水平行寻找紧邻锚点右侧的文本。"""
    candidates: list[tuple[float, str]] = []
    for sp in spans:
        if sp is anchor:
            continue
        if abs(sp.cy - anchor.cy) <= 0.025 and anchor.x0 < sp.x0 <= anchor.x1 + max_dx:
            candidates.append((sp.x0, sp.text.strip()))
    candidates.sort(key=lambda item: item[0])
    return "".join(t for _, t in candidates)


def _extract_amounts(compact: str, spans: list[TextSpan], record: InvoiceRecord) -> None:
    """提取价税合计、不含税金额和税额。"""
    # 1. 优先匹配“（小写）¥123.45”
    m_total = re.search(r"(?:小\s*写\s*[)）]?)\s*[¥￥]?\s*(-?\d[\d,]*\.\d{2})", compact)
    if m_total:
        record.total_amount = parse_money(m_total.group(1))

    # 2. 如果未匹配，查找含中文大写金额后的小写或直接转换大写
    m_upper = re.search(r"价\s*税\s*合\s*计[^零壹贰叁肆伍陆柒捌玖\n]{0,15}([负零壹贰叁肆伍陆柒捌玖拾佰仟万亿圆元角分整正]{2,30})", compact)
    if record.total_amount is None and m_upper:
        record.total_amount = chinese_upper_to_float(m_upper.group(1))

    # 3. 匹配“合 计”行的不含税金额和税额（通常同一行出现两个 ¥ 金额，或者一个 ¥ 金额 + ***）
    m_subtotal = re.search(
        r"合\s*计\s*[¥￥]\s*(-?\d[\d,]*\.\d{2})\s*(?:[¥￥]\s*(-?\d[\d,]*\.\d{2}))?",
        compact,
    )
    if m_subtotal:
        v1 = parse_money(m_subtotal.group(1))
        v2 = parse_money(m_subtotal.group(2)) if m_subtotal.group(2) else None
        if v1 is not None and record.amount_excl_tax is None:
            record.amount_excl_tax = v1
        if v2 is not None and record.tax_amount is None:
            record.tax_amount = v2

    # 4. 利用 ¥ 金额集合做智能校验与兜底
    all_yen = [parse_money(m) for m in re.findall(r"[¥￥]\s*(-?\d[\d,]*\.\d{2})", compact)]
    all_yen = [v for v in all_yen if v is not None]

    if record.total_amount is None and all_yen:
        # 票面中最大的金额通常是价税合计
        record.total_amount = max(all_yen, key=lambda x: abs(x))

    # 自动补齐差额关系（总价 = 不含税 + 税额）
    if record.total_amount is not None:
        if record.amount_excl_tax is not None and record.tax_amount is None:
            diff = round(record.total_amount - record.amount_excl_tax, 2)
            if diff >= 0:
                record.tax_amount = diff
        elif record.tax_amount is not None and record.amount_excl_tax is None:
            record.amount_excl_tax = round(record.total_amount - record.tax_amount, 2)
        elif record.amount_excl_tax is None and record.tax_amount is None:
            # 尝试在所有 ¥ 金额里找满足 a + b == total 的一对
            for i in range(len(all_yen)):
                for j in range(len(all_yen)):
                    if i != j and abs((all_yen[i] + all_yen[j]) - record.total_amount) <= 0.02:
                        a, b = sorted([all_yen[i], all_yen[j]], reverse=True)
                        record.amount_excl_tax = a
                        record.tax_amount = b
                        break
                if record.amount_excl_tax is not None:
                    break
