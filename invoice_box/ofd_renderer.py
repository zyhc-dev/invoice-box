"""纯本地离线 OFD 转 PDF 渲染器（基于标准库 XML/Zip + PyMuPDF，零外部服务依赖）。"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Optional

import pymupdf as fitz  # PyMuPDF

MM_TO_PT = 72.0 / 25.4


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    if ":" in tag:
        return tag.split(":", 1)[1]
    return tag


def _find_windows_cjk_font() -> Optional[str]:
    """寻找 Windows 系统内置中文字体（优先宋体/微软雅黑，兼顾发票版式美感）。"""
    candidates = [
        r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


def _parse_color(color_str: Optional[str], default: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> tuple[float, float, float]:
    if not color_str:
        return default
    parts = [p for p in color_str.strip().split() if p]
    if len(parts) >= 3:
        try:
            r, g, b = float(parts[0]), float(parts[1]), float(parts[2])
            if r > 1.0 or g > 1.0 or b > 1.0:
                return (min(r / 255.0, 1.0), min(g / 255.0, 1.0), min(b / 255.0, 1.0))
            return (r, g, b)
        except ValueError:
            return default
    return default


def _resolve_zip_path(zf_names: set[str], base_dir: str, rel_path: str) -> Optional[str]:
    """智能解析 OFD 内部的相对/绝对资源路径。"""
    clean = rel_path.replace("\\", "/").lstrip("/")
    candidates = [
        clean,
        f"{base_dir.rstrip('/')}/{clean}" if base_dir else clean,
        f"Doc_0/{clean}",
        f"Doc_0/Res/{clean}",
    ]
    lower_map = {n.lower(): n for n in zf_names}
    for c in candidates:
        norm = "/".join(p for p in c.split("/") if p and p != ".")
        if norm in zf_names:
            return norm
        if norm.lower() in lower_map:
            return lower_map[norm.lower()]
    return None


def _draw_path_object(page: fitz.Page, elem: ET.Element) -> None:
    """绘制 OFD PathObject（表格线、方框、分隔线等）。"""
    boundary = elem.attrib.get("Boundary", "0 0 0 0")
    try:
        bx, by, bw, bh = [float(v) for v in boundary.strip().split()[:4]]
    except Exception:
        return

    abbr = ""
    stroke_color = (0.62, 0.16, 0.12)  # 发票默认暗红棕/黑色线框
    fill_color: Optional[tuple[float, float, float]] = None
    has_stroke = elem.attrib.get("Stroke", "true").lower() != "false"
    has_fill = elem.attrib.get("Fill", "false").lower() == "true"

    for child in elem:
        lname = _local_name(child.tag)
        if lname == "AbbreviatedData" and child.text:
            abbr = child.text.strip()
        elif lname == "StrokeColor":
            stroke_color = _parse_color(child.attrib.get("Value"), stroke_color)
        elif lname == "FillColor":
            fill_color = _parse_color(child.attrib.get("Value"), (0.0, 0.0, 0.0))

    if not abbr:
        return

    line_w = float(elem.attrib.get("LineWidth", "0.35")) * MM_TO_PT
    tokens = abbr.split()
    shape = page.new_shape()

    def to_pt(x_mm: float, y_mm: float) -> fitz.Point:
        return fitz.Point((bx + x_mm) * MM_TO_PT, (by + y_mm) * MM_TO_PT)

    i = 0
    cur_pt: Optional[fitz.Point] = None
    start_pt: Optional[fitz.Point] = None
    drew = False

    while i < len(tokens):
        cmd = tokens[i]
        try:
            if cmd in ("M", "S") and i + 2 < len(tokens):
                cur_pt = to_pt(float(tokens[i + 1]), float(tokens[i + 2]))
                start_pt = cur_pt
                i += 3
            elif cmd == "L" and i + 2 < len(tokens):
                nxt = to_pt(float(tokens[i + 1]), float(tokens[i + 2]))
                if cur_pt is not None:
                    shape.draw_line(cur_pt, nxt)
                    drew = True
                cur_pt = nxt
                i += 3
            elif cmd == "Q" and i + 4 < len(tokens):
                p1 = to_pt(float(tokens[i + 1]), float(tokens[i + 2]))
                p2 = to_pt(float(tokens[i + 3]), float(tokens[i + 4]))
                if cur_pt is not None:
                    shape.draw_quad_bezier(cur_pt, p1, p2)
                    drew = True
                cur_pt = p2
                i += 5
            elif cmd == "B" and i + 6 < len(tokens):
                p1 = to_pt(float(tokens[i + 1]), float(tokens[i + 2]))
                p2 = to_pt(float(tokens[i + 3]), float(tokens[i + 4]))
                p3 = to_pt(float(tokens[i + 5]), float(tokens[i + 6]))
                if cur_pt is not None:
                    shape.draw_bezier(cur_pt, p1, p2, p3)
                    drew = True
                cur_pt = p3
                i += 7
            elif cmd == "C":
                if cur_pt is not None and start_pt is not None and cur_pt != start_pt:
                    shape.draw_line(cur_pt, start_pt)
                    drew = True
                cur_pt = start_pt
                i += 1
            else:
                i += 1
        except (ValueError, IndexError):
            i += 1

    if drew:
        shape.finish(
            color=stroke_color if has_stroke else None,
            fill=fill_color if has_fill else None,
            width=max(line_w, 0.35),
        )
        shape.commit()


def _draw_text_object(page: fitz.Page, elem: ET.Element, font_name: str) -> None:
    """绘制 OFD TextObject。"""
    boundary = elem.attrib.get("Boundary", "0 0 0 0")
    try:
        bx, by, bw, bh = [float(v) for v in boundary.strip().split()[:4]]
    except Exception:
        return

    size_mm = float(elem.attrib.get("Size", "3.2"))
    font_size = max(size_mm * MM_TO_PT * 0.92, 5.0)
    color = (0.0, 0.0, 0.0)

    for child in elem:
        if _local_name(child.tag) == "FillColor":
            color = _parse_color(child.attrib.get("Value"), color)

    for child in elem:
        if _local_name(child.tag) != "TextCode" or not child.text:
            continue
        tx_mm = float(child.attrib.get("X", "0"))
        ty_mm = float(child.attrib.get("Y", str(size_mm)))
        px = (bx + tx_mm) * MM_TO_PT
        py = (by + ty_mm) * MM_TO_PT
        try:
            page.insert_text(
                fitz.Point(px, py),
                child.text,
                fontname=font_name,
                fontsize=font_size,
                color=color,
            )
        except Exception:
            pass


def _draw_image_object(
    page: fitz.Page,
    elem: ET.Element,
    zf: zipfile.ZipFile,
    media_map: dict[str, str],
) -> None:
    """绘制 OFD ImageObject（二维码、印章图等）。"""
    res_id = elem.attrib.get("ResourceID", "")
    img_path = media_map.get(res_id)
    if not img_path:
        return
    boundary = elem.attrib.get("Boundary", "0 0 0 0")
    try:
        bx, by, bw, bh = [float(v) for v in boundary.strip().split()[:4]]
        img_bytes = zf.read(img_path)
        rect = fitz.Rect(
            bx * MM_TO_PT,
            by * MM_TO_PT,
            (bx + bw) * MM_TO_PT,
            (by + bh) * MM_TO_PT,
        )
        page.insert_image(rect, stream=img_bytes)
    except Exception:
        pass


def render_ofd_to_pdf_bytes(ofd_path: Path) -> bytes:
    """将 OFD 发票离线渲染为标准 PDF 字节流。"""
    doc = fitz.open()
    font_file = _find_windows_cjk_font()
    font_alias = "cjk_main"

    try:
        with zipfile.ZipFile(ofd_path, "r") as zf:
            names_set = set(zf.namelist())

            # 1. 收集默认页面尺寸、模板页、媒体资源表
            page_w, page_h = 210.0, 140.0
            tpl_files: dict[str, str] = {}
            media_map: dict[str, str] = {}

            for name in zf.namelist():
                low = name.lower()
                if low.endswith("document.xml"):
                    try:
                        droot = ET.fromstring(zf.read(name))
                        base_dir = str(Path(name).parent).replace("\\", "/")
                        for el in droot.iter():
                            ln = _local_name(el.tag)
                            if ln == "PhysicalBox" and el.text:
                                parts = [float(x) for x in el.text.strip().split()]
                                if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
                                    page_w, page_h = parts[2], parts[3]
                            elif ln == "TemplatePage":
                                tid = el.attrib.get("ID", "")
                                loc = el.attrib.get("BaseLoc", "")
                                resolved = _resolve_zip_path(names_set, base_dir, loc)
                                if tid and resolved:
                                    tpl_files[tid] = resolved
                    except Exception:
                        pass
                elif low.endswith("res.xml") or low.endswith("documentres.xml") or low.endswith("publicres.xml"):
                    try:
                        rroot = ET.fromstring(zf.read(name))
                        base_dir = str(Path(name).parent).replace("\\", "/")
                        res_base = rroot.attrib.get("BaseLoc", "Res")
                        for el in rroot.iter():
                            if _local_name(el.tag) == "MultiMedia":
                                mid = el.attrib.get("ID", "")
                                for sub in el:
                                    if _local_name(sub.tag) == "MediaFile" and sub.text:
                                        resolved = _resolve_zip_path(
                                            names_set, f"{base_dir}/{res_base}", sub.text.strip()
                                        )
                                        if mid and resolved:
                                            media_map[mid] = resolved
                    except Exception:
                        pass

            # 2. 找到所有内容页
            content_pages = sorted(
                n for n in zf.namelist()
                if re.search(r"pages/page_\d+/content\.xml$", n.lower())
            )
            if not content_pages:
                content_pages = sorted(
                    n for n in zf.namelist()
                    if n.lower().endswith("content.xml") and "tpl" not in n.lower()
                )

            if not content_pages:
                # 若无页面 Content.xml，至少输出一张摘要页避免报错
                page = doc.new_page(width=page_w * MM_TO_PT, height=page_h * MM_TO_PT)
                if font_file:
                    page.insert_font(fontname=font_alias, fontfile=font_file)
                page.insert_text(
                    fitz.Point(24, 48),
                    f"OFD 文件缺少页面版式数据：{ofd_path.name}",
                    fontname=font_alias if font_file else "helv",
                    fontsize=12,
                )
                return doc.tobytes()

            for cp in content_pages:
                croot = ET.fromstring(zf.read(cp))

                # 页级尺寸覆盖
                pw, ph = page_w, page_h
                used_tpl_ids: list[str] = []
                for el in croot.iter():
                    ln = _local_name(el.tag)
                    if ln == "PhysicalBox" and el.text:
                        parts = [float(x) for x in el.text.strip().split()]
                        if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
                            pw, ph = parts[2], parts[3]
                    elif ln == "Template":
                        tid = el.attrib.get("TemplateID", "")
                        if tid:
                            used_tpl_ids.append(tid)

                page = doc.new_page(width=pw * MM_TO_PT, height=ph * MM_TO_PT)
                if font_file:
                    page.insert_font(fontname=font_alias, fontfile=font_file)
                    active_font = font_alias
                else:
                    active_font = "china-s"

                # 先绘制关联模板层（例如红框发票底板）
                layers_to_render: list[ET.Element] = []
                for tid in used_tpl_ids:
                    tpath = tpl_files.get(tid)
                    if tpath:
                        try:
                            layers_to_render.append(ET.fromstring(zf.read(tpath)))
                        except Exception:
                            pass
                # 如果未显式声明 Template 但存在 Tpl，按需跳过避免重影；仅渲染显式引用的模板 + 本页
                layers_to_render.append(croot)

                for layer_root in layers_to_render:
                    for el in layer_root.iter():
                        ln = _local_name(el.tag)
                        if ln == "PathObject":
                            _draw_path_object(page, el)
                        elif ln == "ImageObject":
                            _draw_image_object(page, el, zf, media_map)
                        elif ln == "TextObject":
                            _draw_text_object(page, el, active_font)

        try:
            doc.subset_fonts()
        except Exception:
            pass
        return doc.tobytes(garbage=3, deflate=True)
    finally:
        doc.close()


def convert_ofd_to_pdf(ofd_path: Path, pdf_out_path: Path) -> Path:
    """将 OFD 文件转换并保存为 PDF 文件。"""
    pdf_bytes = render_ofd_to_pdf_bytes(ofd_path)
    pdf_out_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_out_path.write_bytes(pdf_bytes)
    return pdf_out_path
