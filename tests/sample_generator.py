"""生成高度仿真的脱敏测试发票集（数电票 PDF + 传统增值税 PDF + 标准 GB/T 33190 OFD + 重复发票）。"""

from __future__ import annotations

import os
import zipfile
from pathlib import Path

import pymupdf as fitz  # PyMuPDF


def _get_cjk_font() -> str:
    for p in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simsun.ttc", r"C:\Windows\Fonts\simhei.ttf"):
        if os.path.exists(p):
            return p
    return ""


def _create_digital_pdf_invoice(
    out_path: Path,
    invoice_no: str,
    issue_date: str,
    buyer_name: str,
    buyer_tax: str,
    seller_name: str,
    seller_tax: str,
    item_name: str,
    excl_tax: float,
    tax: float,
    total: float,
    upper_total: str,
) -> Path:
    """绘制一张高度逼真的脱敏“电子发票（普通发票）”数电票 PDF。"""
    doc = fitz.open()
    w, h = 595.0, 390.0
    page = doc.new_page(width=w, height=h)

    font_path = _get_cjk_font()
    fn = "cjk"
    if font_path:
        page.insert_font(fontname=fn, fontfile=font_path)
    else:
        fn = "china-s"

    red = (0.72, 0.18, 0.14)
    dark = (0.12, 0.14, 0.18)

    # 标题与双红线
    page.insert_text(fitz.Point(195, 42), "电子发票（普通发票）", fontname=fn, fontsize=18, color=red)
    sh = page.new_shape()
    sh.draw_line(fitz.Point(195, 49), fitz.Point(378, 49))
    sh.draw_line(fitz.Point(195, 52), fitz.Point(378, 52))
    # 外框与网格
    sh.draw_rect(fitz.Rect(24, 76, 571, 352))
    sh.draw_line(fitz.Point(24, 146), fitz.Point(571, 146))
    sh.draw_line(fitz.Point(298, 76), fitz.Point(298, 146))
    sh.draw_line(fitz.Point(24, 260), fitz.Point(571, 260))
    sh.draw_line(fitz.Point(24, 294), fitz.Point(571, 294))
    sh.finish(color=red, width=0.9)
    sh.commit()

    # 右上角票号与日期
    page.insert_text(fitz.Point(400, 36), f"发票号码：{invoice_no}", fontname=fn, fontsize=9.5, color=dark)
    page.insert_text(fitz.Point(400, 54), f"开票日期：{issue_date}", fontname=fn, fontsize=9.5, color=dark)

    # 购买方（左）与销售方（右）
    page.insert_text(fitz.Point(32, 95), "购买方信息", fontname=fn, fontsize=9.5, color=red)
    page.insert_text(fitz.Point(32, 114), f"名称：{buyer_name}", fontname=fn, fontsize=9.5, color=dark)
    page.insert_text(fitz.Point(32, 134), f"统一社会信用代码/纳税人识别号：{buyer_tax}", fontname=fn, fontsize=8.5, color=dark)

    page.insert_text(fitz.Point(306, 95), "销售方信息", fontname=fn, fontsize=9.5, color=red)
    page.insert_text(fitz.Point(306, 114), f"名称：{seller_name}", fontname=fn, fontsize=9.5, color=dark)
    page.insert_text(fitz.Point(306, 134), f"统一社会信用代码/纳税人识别号：{seller_tax}", fontname=fn, fontsize=8.5, color=dark)

    # 明细表头与明细行
    page.insert_text(fitz.Point(34, 165), "项目名称", fontname=fn, fontsize=9, color=red)
    page.insert_text(fitz.Point(330, 165), "金额", fontname=fn, fontsize=9, color=red)
    page.insert_text(fitz.Point(420, 165), "税率", fontname=fn, fontsize=9, color=red)
    page.insert_text(fitz.Point(490, 165), "税额", fontname=fn, fontsize=9, color=red)

    page.insert_text(fitz.Point(34, 192), item_name, fontname=fn, fontsize=9.5, color=dark)
    page.insert_text(fitz.Point(328, 192), f"{excl_tax:.2f}", fontname=fn, fontsize=9.5, color=dark)
    page.insert_text(fitz.Point(420, 192), "6%", fontname=fn, fontsize=9.5, color=dark)
    page.insert_text(fitz.Point(490, 192), f"{tax:.2f}", fontname=fn, fontsize=9.5, color=dark)

    # 合计行
    page.insert_text(fitz.Point(34, 248), f"合 计   ¥{excl_tax:.2f}   ¥{tax:.2f}", fontname=fn, fontsize=10, color=dark)

    # 价税合计行
    page.insert_text(fitz.Point(34, 281), f"价税合计（大写）  {upper_total}", fontname=fn, fontsize=10, color=dark)
    page.insert_text(fitz.Point(390, 281), f"（小写）¥{total:.2f}", fontname=fn, fontsize=10.5, color=dark)

    # 备注与脱敏说明
    page.insert_text(fitz.Point(34, 320), "备注：测试演示样本（脱敏虚构数据，仅供软件功能演示）", fontname=fn, fontsize=8.5, color=(0.45, 0.48, 0.54))
    page.insert_text(fitz.Point(34, 368), "开票人：演示测试员", fontname=fn, fontsize=9, color=dark)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        doc.subset_fonts()
    except Exception:
        pass
    doc.save(str(out_path), garbage=3, deflate=True)
    doc.close()
    return out_path


def _create_standard_ofd_invoice(
    out_path: Path,
    invoice_code: str,
    invoice_no: str,
    issue_date: str,
    buyer_name: str,
    buyer_tax: str,
    seller_name: str,
    seller_tax: str,
    item_name: str,
    excl_tax: float,
    tax: float,
    total: float,
    upper_total: str,
) -> Path:
    """生成符合 GB/T 33190 + 国税发票规范的标准 OFD 文件（含 original_invoice.xml 与完整版式 Content.xml）。"""
    ofd_xml = """<?xml version="1.0" encoding="UTF-8"?>
<ofd:OFD xmlns:ofd="http://www.ofdspec.org/2016" DocType="OFD" Version="1.1">
  <ofd:DocBody>
    <ofd:DocInfo><ofd:DocID>demo-ofd-001</ofd:DocID></ofd:DocInfo>
    <ofd:DocRoot>Doc_0/Document.xml</ofd:DocRoot>
  </ofd:DocBody>
</ofd:OFD>
"""

    document_xml = """<?xml version="1.0" encoding="UTF-8"?>
<ofd:Document xmlns:ofd="http://www.ofdspec.org/2016">
  <ofd:CommonData>
    <ofd:PageArea><ofd:PhysicalBox>0 0 210 140</ofd:PhysicalBox></ofd:PageArea>
  </ofd:CommonData>
  <ofd:Pages>
    <ofd:Page ID="1" BaseLoc="Pages/Page_0/Content.xml"/>
  </ofd:Pages>
</ofd:Document>
"""

    original_invoice_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<eInvoice>
  <HeaderTitle>增值税电子普通发票</HeaderTitle>
  <InvoiceCode>{invoice_code}</InvoiceCode>
  <InvoiceNo>{invoice_no}</InvoiceNo>
  <IssueDate>{issue_date}</IssueDate>
  <InvoiceCheckCode>12345678901234567890</InvoiceCheckCode>
  <Buyer>
    <BuyerName>{buyer_name}</BuyerName>
    <BuyerTaxID>{buyer_tax}</BuyerTaxID>
  </Buyer>
  <Seller>
    <SellerName>{seller_name}</SellerName>
    <SellerTaxID>{seller_tax}</SellerTaxID>
  </Seller>
  <GoodsInfos>
    <GoodsInfo>
      <ItemName>{item_name}</ItemName>
      <Amount>{excl_tax:.2f}</Amount>
      <TaxAmount>{tax:.2f}</TaxAmount>
    </GoodsInfo>
  </GoodsInfos>
  <TaxExclusiveTotalAmount>{excl_tax:.2f}</TaxExclusiveTotalAmount>
  <TaxTotalAmount>{tax:.2f}</TaxTotalAmount>
  <TaxInclusiveTotalAmount>{total:.2f}</TaxInclusiveTotalAmount>
  <Note>脱敏演示 OFD 发票样本</Note>
</eInvoice>
"""

    content_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<ofd:Page xmlns:ofd="http://www.ofdspec.org/2016">
  <ofd:Area><ofd:PhysicalBox>0 0 210 140</ofd:PhysicalBox></ofd:Area>
  <ofd:Content>
    <ofd:Layer ID="1">
      <ofd:PathObject ID="2" Boundary="10 26 190 98" LineWidth="0.4" Stroke="true">
        <ofd:StrokeColor Value="180 42 36"/>
        <ofd:AbbreviatedData>M 0 0 L 190 0 L 190 98 L 0 98 C M 0 24 L 190 24 M 0 68 L 190 68 M 0 80 L 190 80</ofd:AbbreviatedData>
      </ofd:PathObject>
      <ofd:TextObject ID="10" Boundary="68 8 80 12" Size="6.2">
        <ofd:FillColor Value="180 42 36"/>
        <ofd:TextCode X="0" Y="7">增值税电子普通发票（OFD）</ofd:TextCode>
      </ofd:TextObject>
      <ofd:TextObject ID="11" Boundary="142 8 60 6" Size="3.0">
        <ofd:TextCode X="0" Y="4">发票代码：{invoice_code}</ofd:TextCode>
      </ofd:TextObject>
      <ofd:TextObject ID="12" Boundary="142 14 60 6" Size="3.0">
        <ofd:TextCode X="0" Y="4">发票号码：{invoice_no}</ofd:TextCode>
      </ofd:TextObject>
      <ofd:TextObject ID="13" Boundary="142 20 60 6" Size="3.0">
        <ofd:TextCode X="0" Y="4">开票日期：{issue_date}</ofd:TextCode>
      </ofd:TextObject>
      <ofd:TextObject ID="20" Boundary="14 31 110 6" Size="3.2">
        <ofd:TextCode X="0" Y="4">名称：{buyer_name}</ofd:TextCode>
      </ofd:TextObject>
      <ofd:TextObject ID="21" Boundary="14 39 110 6" Size="3.0">
        <ofd:TextCode X="0" Y="4">纳税人识别号：{buyer_tax}</ofd:TextCode>
      </ofd:TextObject>
      <ofd:TextObject ID="30" Boundary="14 56 120 6" Size="3.2">
        <ofd:TextCode X="0" Y="4">{item_name}</ofd:TextCode>
      </ofd:TextObject>
      <ofd:TextObject ID="31" Boundary="140 56 56 6" Size="3.2">
        <ofd:TextCode X="0" Y="4">金额:{excl_tax:.2f}  税额:{tax:.2f}</ofd:TextCode>
      </ofd:TextObject>
      <ofd:TextObject ID="40" Boundary="14 96 115 6" Size="3.3">
        <ofd:TextCode X="0" Y="4">价税合计（大写）{upper_total}</ofd:TextCode>
      </ofd:TextObject>
      <ofd:TextObject ID="41" Boundary="140 96 55 6" Size="3.6">
        <ofd:TextCode X="0" Y="4">（小写）¥{total:.2f}</ofd:TextCode>
      </ofd:TextObject>
      <ofd:TextObject ID="50" Boundary="14 110 130 6" Size="3.1">
        <ofd:TextCode X="0" Y="4">销售方名称：{seller_name}</ofd:TextCode>
      </ofd:TextObject>
      <ofd:TextObject ID="51" Boundary="14 117 130 6" Size="2.9">
        <ofd:TextCode X="0" Y="4">纳税人识别号：{seller_tax}</ofd:TextCode>
      </ofd:TextObject>
    </ofd:Layer>
  </ofd:Content>
</ofd:Page>
"""

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("OFD.xml", ofd_xml.encode("utf-8"))
        zf.writestr("Doc_0/Document.xml", document_xml.encode("utf-8"))
        zf.writestr("Doc_0/Pages/Page_0/Content.xml", content_xml.encode("utf-8"))
        zf.writestr("Doc_0/Attachs/original_invoice.xml", original_invoice_xml.encode("utf-8"))
    return out_path


def generate_demo_dataset(output_dir: Path) -> list[Path]:
    """生成 6 份涵盖 PDF 数电票、OFD 电子发票及 1 份跨文件名重复票的完整演示包。"""
    output_dir.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    created.append(
        _create_digital_pdf_invoice(
            output_dir / "inv_9918273610.pdf",
            invoice_no="26442000000881234501",
            issue_date="2026年12月18日",
            buyer_name="星辰未来科技有限公司",
            buyer_tax="91440300MA5Ddemo01X",
            seller_name="滴滴出行科技有限公司",
            seller_tax="911201163409833307",
            item_name="*运输服务*客运服务费",
            excl_tax=83.01,
            tax=2.49,
            total=85.50,
            upper_total="捌拾伍元伍角整",
        )
    )

    created.append(
        _create_digital_pdf_invoice(
            output_dir / "dzfp_20261219_a82c.pdf",
            invoice_no="26312000000991234502",
            issue_date="2026年12月19日",
            buyer_name="星辰未来科技有限公司",
            buyer_tax="91440300MA5Ddemo01X",
            seller_name="上海希尔顿商务酒店有限公司",
            seller_tax="91310104660789112K",
            item_name="*住宿服务*住宿费",
            excl_tax=547.17,
            tax=32.83,
            total=580.00,
            upper_total="伍佰捌拾元整",
        )
    )

    created.append(
        _create_digital_pdf_invoice(
            output_dir / "wechat_download_003.pdf",
            invoice_no="26112000000771234503",
            issue_date="2026年12月20日",
            buyer_name="星辰未来科技有限公司",
            buyer_tax="91440300MA5Ddemo01X",
            seller_name="北京京味轩餐饮管理有限公司",
            seller_tax="91110105MA0188923P",
            item_name="*餐饮服务*团队聚餐费",
            excl_tax=309.43,
            tax=18.57,
            total=328.00,
            upper_total="叁佰贰拾捌元整",
        )
    )

    # 故意放一张不同文件名、但发票号码与第1张完全相同的重复发票，演示查重拦截！
    created.append(
        _create_digital_pdf_invoice(
            output_dir / "报销补发_滴滴发票(重复件).pdf",
            invoice_no="26442000000881234501",
            issue_date="2026年12月18日",
            buyer_name="星辰未来科技有限公司",
            buyer_tax="91440300MA5Ddemo01X",
            seller_name="滴滴出行科技有限公司",
            seller_tax="911201163409833307",
            item_name="*运输服务*客运服务费",
            excl_tax=83.01,
            tax=2.49,
            total=85.50,
            upper_total="捌拾伍元伍角整",
        )
    )

    # 两份标准 OFD 发票
    created.append(
        _create_standard_ofd_invoice(
            output_dir / "044032000111_55129801.ofd",
            invoice_code="044032000111",
            invoice_no="55129801",
            issue_date="2026-12-21",
            buyer_name="星辰未来科技有限公司",
            buyer_tax="91440300MA5Ddemo01X",
            seller_name="北京京东世纪信息技术有限公司",
            seller_tax="91110108562134916R",
            item_name="*办公用品*A4打印纸及碳粉耗材",
            excl_tax=264.60,
            tax=34.40,
            total=299.00,
            upper_total="贰佰玖拾玖元整",
        )
    )

    created.append(
        _create_standard_ofd_invoice(
            output_dir / "031002000222_88310294.ofd",
            invoice_code="031002000222",
            invoice_no="88310294",
            issue_date="2026-12-22",
            buyer_name="星辰未来科技有限公司",
            buyer_tax="91440300MA5Ddemo01X",
            seller_name="顺丰速运有限公司",
            seller_tax="91440300192238231K",
            item_name="*物流辅助服务*文件快递费",
            excl_tax=43.40,
            tax=2.60,
            total=46.00,
            upper_total="肆拾陆元整",
        )
    )

    return created


if __name__ == "__main__":
    out = Path(__file__).parent / "demo_invoices"
    files = generate_demo_dataset(out)
    print(f"已生成 {len(files)} 份脱敏演示发票到: {out.resolve()}")
