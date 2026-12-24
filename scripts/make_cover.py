"""将高清软件实景图合成为适合面包多/知乎/B站的 16:9 商业级封面图（自动测宽防溢出、矢量图标零豆腐块）。"""

from __future__ import annotations

import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf"]
        if bold
        else [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"]
    )
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def main() -> int:
    assets = ROOT / "docs" / "assets"
    gui_png = assets / "gui_main_preview.png"
    if not gui_png.exists():
        print("[ERR] 请先运行 capture_demo.py 生成 gui_main_preview.png")
        return 1

    W, H = 1600, 900
    canvas = Image.new("RGB", (W, H), (15, 23, 42))
    draw = ImageDraw.Draw(canvas)

    # 深蓝渐变背景
    for y in range(H):
        t = y / H
        r = int(15 + (30 - 15) * t)
        g = int(23 + (58 - 23) * t)
        b = int(42 + (118 - 42) * t)
        draw.line([(0, y), (W, y)], fill=(r, g, b))

    # 顶部标签徽章（自动测量文字宽度确保完美居中）
    badge_font = _load_font(23, bold=True)
    badge_txt = "100% 本地离线运行 · 开源可审计 · 永不续费"
    bx0, by0, bx1, by1 = draw.textbbox((0, 0), badge_txt, font=badge_font)
    bw = bx1 - bx0
    draw.rounded_rectangle((64, 54, 64 + bw + 48, 106), radius=26, fill=(16, 185, 129))
    draw.text((64 + 24, 64), badge_txt, font=badge_font, fill=(255, 255, 255))

    # 左侧主标题与副标题
    title_font = _load_font(56, bold=True)
    sub_font = _load_font(30, bold=True)
    item_font = _load_font(25, bold=False)

    draw.text((64, 136), "票小助 InvoiceBox", font=title_font, fill=(255, 255, 255))
    draw.text((64, 214), "OFD / PDF 数电票报销一站式助手", font=sub_font, fill=(147, 197, 253))

    bullets = [
        "OFD + PDF + 20位全电数电票秒级识别",
        "发票号 + 文件双层防重，杜绝重复报销",
        "一键导出财务 Excel 台账 + 分类汇总公式",
        "批量规范重命名 + OFD 离线批量转 PDF",
        "A4 二合一 / 四合一无损拼版（带裁切线）",
    ]
    y_pos = 304
    for b in bullets:
        # 矢量绘制翠绿色圆点对勾，彻底杜绝字体缺字豆腐块
        cx, cy = 78, y_pos + 16
        draw.ellipse((cx - 12, cy - 12, cx + 12, cy + 12), fill=(16, 185, 129))
        draw.line([(cx - 5, cy), (cx - 1, cy + 5), (cx + 6, cy - 5)], fill=(255, 255, 255), width=3)
        draw.text((106, y_pos), b, font=item_font, fill=(226, 232, 240))
        y_pos += 58

    # 左下角高亮行动条（自动测宽绝不越界）
    price_font = _load_font(26, bold=True)
    cta_txt = "告别 99元/年 会员  |  Win免安装双击即用"
    cx0, cy0, cx1, cy1 = draw.textbbox((0, 0), cta_txt, font=price_font)
    cw = cx1 - cx0
    draw.rounded_rectangle((64, 636, 64 + cw + 48, 708), radius=14, fill=(37, 99, 235))
    draw.text((64 + 24, 654), cta_txt, font=price_font, fill=(255, 255, 255))

    note_font = _load_font(21, bold=False)
    draw.text((66, 742), "支持 Windows 10 / 11 (64位) · 断网可用 · 核心 MIT 开源", font=note_font, fill=(148, 163, 184))

    # 右侧嵌入软件实景主界面截图
    shot = Image.open(gui_png).convert("RGBA")
    target_w = 885
    target_h = int(shot.height * target_w / shot.width)
    shot = shot.resize((target_w, target_h), Image.Resampling.LANCZOS)

    sx, sy = 670, (H - target_h) // 2 + 12
    draw.rounded_rectangle((sx - 10, sy - 10, sx + target_w + 10, sy + target_h + 10), radius=18, fill=(255, 255, 255))
    canvas.paste(shot, (sx, sy), shot)

    out_path = assets / "cover_mbd_16x9.png"
    canvas.save(str(out_path), "PNG", optimize=True)
    print(f"[OK] 商品封面图已生成: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
