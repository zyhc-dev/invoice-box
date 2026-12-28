"""票小助 (InvoiceBox) 现代桌面图形界面（PySide6）。"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QDragEnterEvent, QDropEvent, QFont, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from invoice_box import __app_name__, __version__
from invoice_box.engine import mark_duplicates, scan_invoices, summarize_records
from invoice_box.exporter import export_to_excel
from invoice_box.models import InvoiceRecord
from invoice_box.ofd_renderer import convert_ofd_to_pdf
from invoice_box.printer import LayoutMode, create_imposed_pdf, render_preview_png
from invoice_box.renamer import (
    DEFAULT_TEMPLATE,
    PRESET_TEMPLATES,
    batch_rename_and_organize,
    format_target_stem,
)
from .styles import APP_STYLESHEET


class ScanWorker(QThread):
    """后台扫描线程，保证界面在导入上百张发票时丝滑不卡顿。"""

    progress = Signal(int, int, str)
    finished_records = Signal(list)
    failed = Signal(str)

    def __init__(self, paths: list[str], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.paths = paths

    def run(self) -> None:
        try:
            summary = scan_invoices(
                self.paths,
                recursive=True,
                progress_cb=lambda cur, total, name: self.progress.emit(cur, total, name),
            )
            self.finished_records.emit(summary.records)
        except Exception as exc:
            self.failed.emit(str(exc))


class RenameDialog(QDialog):
    """规范重命名配置与实时预览弹窗。"""

    def __init__(self, sample_record: Optional[InvoiceRecord], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("一键规范重命名与归档设置")
        self.resize(560, 320)
        self.sample_record = sample_record

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        tip = QLabel("安全提示：重命名将采用“复制归档”模式输出到新文件夹，绝不修改或破坏您的原始发票文件。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #047857; background: #ECFDF5; border: 1px solid #A7F3D0; border-radius: 6px; padding: 8px;")
        layout.addWidget(tip)

        form = QFormLayout()
        form.setSpacing(10)

        self.preset_combo = QComboBox()
        for label, tpl in PRESET_TEMPLATES.items():
            self.preset_combo.addItem(label, tpl)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        form.addRow("常用命名方案：", self.preset_combo)

        self.tpl_edit = QLineEdit(list(PRESET_TEMPLATES.values())[0])
        self.tpl_edit.textChanged.connect(self._update_preview)
        form.addRow("自定义模板：", self.tpl_edit)

        vars_label = QLabel("可用变量：{date}日期  {category}分类  {seller}销售方  {buyer}购买方  {amount}金额  {number}完整号  {num6}号末6位")
        vars_label.setWordWrap(True)
        vars_label.setStyleSheet("color: #64748B; font-size: 11px;")
        form.addRow("", vars_label)

        self.preview_label = QLabel()
        self.preview_label.setStyleSheet(
            "background: #F8FAFC; border: 1px solid #CBD5E1; border-radius: 6px; padding: 8px; font-weight: 600; color: #1E40AF;"
        )
        form.addRow("命名效果预览：", self.preview_label)

        self.chk_ofd_pdf = QCheckBox("归档时自动将 OFD 发票离线转换为 PDF 格式（推荐）")
        self.chk_ofd_pdf.setChecked(True)
        self.chk_ofd_pdf.stateChanged.connect(self._update_preview)
        form.addRow("", self.chk_ofd_pdf)

        self.chk_group_cat = QCheckBox("按费用分类自动建立子文件夹（如：餐饮费 / 交通出行 / 住宿费）")
        self.chk_group_cat.setChecked(False)
        form.addRow("", self.chk_group_cat)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("选择输出文件夹并执行")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._update_preview()

    def _on_preset_changed(self, idx: int) -> None:
        tpl = self.preset_combo.itemData(idx)
        if tpl:
            self.tpl_edit.setText(tpl)

    def _update_preview(self) -> None:
        tpl = self.tpl_edit.text().strip() or DEFAULT_TEMPLATE
        if self.sample_record:
            stem = format_target_stem(self.sample_record, tpl)
            ext = ".pdf" if (self.sample_record.file_type == "OFD" and self.chk_ofd_pdf.isChecked()) else f".{self.sample_record.file_type.lower()}"
        else:
            stem = "2026-12-23_交通出行_滴滴出行科技有限公司_85.50元_123456"
            ext = ".pdf"
        self.preview_label.setText(f"{stem}{ext}")

    @property
    def template(self) -> str:
        return self.tpl_edit.text().strip() or DEFAULT_TEMPLATE

    @property
    def convert_ofd(self) -> bool:
        return self.chk_ofd_pdf.isChecked()

    @property
    def group_by_category(self) -> bool:
        return self.chk_group_cat.isChecked()


class InvoiceBoxWindow(QMainWindow):
    """票小助主窗口。"""

    COLS = [
        ("选择", 46),
        ("状态", 78),
        ("格式", 54),
        ("开票日期", 98),
        ("费用分类", 88),
        ("价税合计(元)", 104),
        ("销售方名称", 210),
        ("发票号码", 176),
        ("货物/服务名称", 180),
        ("原文件名", 180),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{__app_name__} v{__version__} - 纯本地离线 OFD/PDF 发票报销助手")
        self.resize(1320, 820)
        self.setMinimumSize(1060, 680)
        self.setAcceptDrops(True)

        self.records: list[InvoiceRecord] = []
        self._filtered_indices: list[int] = []
        self._updating_table = False
        self._worker: Optional[ScanWorker] = None

        self._build_ui()
        self._refresh_stats()

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. 顶部品牌栏
        header = QFrame()
        header.setObjectName("HeaderBar")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(20, 12, 20, 12)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_lbl = QLabel("票小助 InvoiceBox")
        title_lbl.setObjectName("AppTitle")
        sub_lbl = QLabel("OFD / PDF / 数电票一键解析 · 自动查重 · 财务台账 · 规范重命名 · A4 拼版打印")
        sub_lbl.setObjectName("AppSubtitle")
        title_box.addWidget(title_lbl)
        title_box.addWidget(sub_lbl)
        h_layout.addLayout(title_box)
        h_layout.addStretch()

        badge = QLabel("🔒 100% 本地离线运行 · 绝不上传发票数据")
        badge.setObjectName("OfflineBadge")
        h_layout.addWidget(badge)
        main_layout.addWidget(header)

        # 主体内容容器
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 14, 18, 14)
        body_layout.setSpacing(12)

        # 2. 统计卡片行
        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)
        self.card_total, self.lbl_total_val, self.lbl_total_sub = self._create_stat_card(
            "已选有效报销总额", "¥ 0.00", "已自动剔除重复发票", "StatValueBlue"
        )
        self.card_count, self.lbl_count_val, self.lbl_count_sub = self._create_stat_card(
            "有效发票张数", "0 张", "PDF: 0  |  OFD: 0", "StatValue"
        )
        self.card_dup, self.lbl_dup_val, self.lbl_dup_sub = self._create_stat_card(
            "智能查重拦截", "0 张", "暂无重复发票", "StatValueGreen"
        )
        self.card_tax, self.lbl_tax_val, self.lbl_tax_sub = self._create_stat_card(
            "合计税额 / 不含税", "¥ 0.00", "不含税合计: ¥ 0.00", "StatValue"
        )
        for card in (self.card_total, self.card_count, self.card_dup, self.card_tax):
            stats_row.addWidget(card, 1)
        body_layout.addLayout(stats_row)

        # 3. 导入操作栏 & 拖拽提示
        import_banner = QFrame()
        import_banner.setObjectName("DropBanner")
        ib_layout = QHBoxLayout(import_banner)
        ib_layout.setContentsMargins(14, 10, 14, 10)
        ib_layout.setSpacing(10)

        drop_lbl = QLabel("📂 直接将 PDF / OFD 发票文件或整个文件夹拖入窗口，或点击右侧导入：")
        drop_lbl.setObjectName("DropText")
        ib_layout.addWidget(drop_lbl)
        ib_layout.addStretch()

        btn_add_files = QPushButton("+ 添加发票文件")
        btn_add_files.setObjectName("PrimaryBtn")
        btn_add_files.clicked.connect(self._on_add_files)

        btn_add_dir = QPushButton("+ 导入文件夹")
        btn_add_dir.setObjectName("PrimaryBtn")
        btn_add_dir.clicked.connect(self._on_add_folder)

        btn_clear = QPushButton("清空列表")
        btn_clear.setObjectName("DangerGhostBtn")
        btn_clear.clicked.connect(self._on_clear)

        ib_layout.addWidget(btn_add_files)
        ib_layout.addWidget(btn_add_dir)
        ib_layout.addWidget(btn_clear)
        body_layout.addWidget(import_banner)

        # 4. 中间左右分栏（左：发票明细表，右：高清票面预览与详情）
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)

        # 左侧卡片
        left_card = QFrame()
        left_card.setObjectName("PanelCard")
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(12, 10, 12, 12)
        left_layout.setSpacing(8)

        filter_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("🔍 按销售方、发票号码、品名、分类或文件名实时筛选...")
        self.search_edit.textChanged.connect(self._populate_table)
        filter_row.addWidget(self.search_edit, 1)

        self.chk_only_issue = QCheckBox("仅看重复/异常")
        self.chk_only_issue.stateChanged.connect(self._populate_table)
        filter_row.addWidget(self.chk_only_issue)

        btn_sel_valid = QPushButton("全选有效项")
        btn_sel_valid.clicked.connect(self._select_all_valid)
        filter_row.addWidget(btn_sel_valid)

        btn_sel_none = QPushButton("取消全选")
        btn_sel_none.clicked.connect(self._deselect_all)
        filter_row.addWidget(btn_sel_none)

        left_layout.addLayout(filter_row)

        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels([c[0] for c in self.COLS])
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_table_context_menu)
        self.table.itemChanged.connect(self._on_table_item_changed)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.cellDoubleClicked.connect(self._on_row_double_clicked)

        header_view = self.table.horizontalHeader()
        for col_i, (_, width) in enumerate(self.COLS):
            self.table.setColumnWidth(col_i, width)
        header_view.setStretchLastSection(True)
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)

        left_layout.addWidget(self.table, 1)
        splitter.addWidget(left_card)

        # 右侧预览与详情卡片
        right_card = QFrame()
        right_card.setObjectName("PanelCard")
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(12, 10, 12, 12)
        right_layout.setSpacing(8)

        prev_title = QLabel("👁 票面实时预览与字段核对（支持 OFD / PDF 离线渲染）")
        prev_title.setStyleSheet("font-weight: 700; color: #1E293B; font-size: 13px;")
        right_layout.addWidget(prev_title)

        self.preview_label = QLabel("点击左侧任意发票即可在此预览票面\n\n无需安装数科/福昕即可预览 OFD")
        self.preview_label.setObjectName("PreviewCanvas")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setMinimumHeight(230)
        right_layout.addWidget(self.preview_label, 5)

        self.detail_box = QTextEdit()
        self.detail_box.setObjectName("DetailBox")
        self.detail_box.setReadOnly(True)
        self.detail_box.setPlaceholderText("此处显示选中发票的完整结构化字段、税号与查重说明...")
        right_layout.addWidget(self.detail_box, 4)

        splitter.addWidget(right_card)
        splitter.setSizes([860, 410])
        body_layout.addWidget(splitter, 1)

        # 5. 底部核心输出操作区
        action_card = QFrame()
        action_card.setObjectName("PanelCard")
        act_layout = QHBoxLayout(action_card)
        act_layout.setContentsMargins(14, 10, 14, 10)
        act_layout.setSpacing(10)

        self.btn_excel = QPushButton("📊 导出财务 Excel 台账")
        self.btn_excel.setObjectName("SuccessBtn")
        self.btn_excel.clicked.connect(self._on_export_excel)

        self.btn_rename = QPushButton("📝 一键规范重命名归档")
        self.btn_rename.setObjectName("PrimaryBtn")
        self.btn_rename.clicked.connect(self._on_batch_rename)

        # A4 拼版组合控件
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setStyleSheet("color: #CBD5E1;")

        self.layout_combo = QComboBox()
        self.layout_combo.addItem("A4 二合一拼版（推荐省纸）", "2in1")
        self.layout_combo.addItem("A4 四合一拼版（高密度）", "4in1")
        self.layout_combo.addItem("A4 每张一页居中合并", "1in1")

        self.chk_cut_line = QCheckBox("裁切虚线")
        self.chk_cut_line.setChecked(True)

        self.btn_impose = QPushButton("🖨️ 生成 A4 拼版打印 PDF")
        self.btn_impose.setObjectName("IndigoBtn")
        self.btn_impose.clicked.connect(self._on_impose_pdf)

        self.btn_ofd2pdf = QPushButton("🔄 批量 OFD 转 PDF")
        self.btn_ofd2pdf.clicked.connect(self._on_ofd_to_pdf)

        act_layout.addWidget(self.btn_excel)
        act_layout.addWidget(self.btn_rename)
        act_layout.addWidget(sep)
        act_layout.addWidget(self.layout_combo)
        act_layout.addWidget(self.chk_cut_line)
        act_layout.addWidget(self.btn_impose)
        act_layout.addStretch()
        act_layout.addWidget(self.btn_ofd2pdf)

        body_layout.addWidget(action_card)
        main_layout.addWidget(body, 1)

        # 状态栏与进度条
        status_bar = QStatusBar()
        self.setStatusBar(status_bar)
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(200)
        self.progress_bar.setVisible(False)
        status_bar.addPermanentWidget(self.progress_bar)

        link_style = (
            "QPushButton { border: none; background: transparent; color: #2563EB; "
            "font-size: 12px; font-weight: 600; padding: 2px 8px; } "
            "QPushButton:hover { color: #1D4ED8; text-decoration: underline; }"
        )
        btn_site = QPushButton("🌐 更多免费工具与模板(官网) ↗")
        btn_site.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_site.setStyleSheet(link_style)
        btn_site.setToolTip("访问轻效工具箱官网获取更新与全部免费学习/求职模板")
        btn_site.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://zyhc-dev.github.io/")))

        btn_bili = QPushButton("📺 作者 B 站教程 ↗")
        btn_bili.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_bili.setStyleSheet(link_style)
        btn_bili.setToolTip("前往 B 站查看使用视频与新工具上新通知")
        btn_bili.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://space.bilibili.com/357812388")))

        status_bar.addPermanentWidget(btn_site)
        status_bar.addPermanentWidget(btn_bili)
        status_bar.showMessage("就绪 · 拖入 PDF 或 OFD 电子发票即可开始")

    def _create_stat_card(self, title: str, value: str, sub: str, value_obj: str) -> tuple[QFrame, QLabel, QLabel]:
        card = QFrame()
        card.setObjectName("StatCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 10, 14, 10)
        v.setSpacing(3)

        lbl_t = QLabel(title)
        lbl_t.setObjectName("StatLabel")
        lbl_v = QLabel(value)
        lbl_v.setObjectName(value_obj)
        lbl_s = QLabel(sub)
        lbl_s.setObjectName("StatSub")

        v.addWidget(lbl_t)
        v.addWidget(lbl_v)
        v.addWidget(lbl_s)
        return card, lbl_v, lbl_s

    # --- 拖放事件 ---
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self._start_scan(paths)

    # --- 导入与扫描 ---
    def _on_add_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "选择电子发票文件（支持多选）",
            "",
            "电子发票 (*.pdf *.ofd);;PDF 发票 (*.pdf);;OFD 发票 (*.ofd)",
        )
        if files:
            self._start_scan(files)

    def _on_add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择包含发票的文件夹（自动扫描子文件夹）")
        if folder:
            self._start_scan([folder])

    def _on_clear(self) -> None:
        if not self.records:
            return
        self.records.clear()
        self._populate_table()
        self._refresh_stats()
        self.preview_label.setPixmap(QPixmap())
        self.preview_label.setText("点击左侧任意发票即可在此预览票面\n\n无需安装数科/福昕即可预览 OFD")
        self.detail_box.clear()
        self.statusBar().showMessage("列表已清空")

    def _start_scan(self, paths: list[str]) -> None:
        if self._worker and self._worker.isRunning():
            QMessageBox.information(self, "提示", "正在解析发票中，请稍候...")
            return

        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.statusBar().showMessage("正在离线扫描并解析发票...")

        self._worker = ScanWorker(paths, self)
        self._worker.progress.connect(self._on_scan_progress)
        self._worker.finished_records.connect(self._on_scan_finished)
        self._worker.failed.connect(self._on_scan_failed)
        self._worker.start()

    def _on_scan_progress(self, cur: int, total: int, name: str) -> None:
        self.progress_bar.setRange(0, max(total, 1))
        self.progress_bar.setValue(cur)
        self.statusBar().showMessage(f"正在解析 ({cur}/{total})：{name}")

    def _on_scan_finished(self, new_records: list[InvoiceRecord]) -> None:
        self.progress_bar.setVisible(False)
        if not new_records:
            self.statusBar().showMessage("未发现新的 PDF 或 OFD 文件")
            QMessageBox.information(self, "提示", "所选路径中未找到 PDF 或 OFD 格式的发票文件。")
            return

        # 合并已有记录并去重同一物理路径+页码，再统一重跑全局逻辑查重
        existing_slots = {(str(Path(r.file_path).resolve()).lower(), r.page_index) for r in self.records}
        added = 0
        for rec in new_records:
            slot = (str(Path(rec.file_path).resolve()).lower(), rec.page_index)
            if slot not in existing_slots:
                self.records.append(rec)
                existing_slots.add(slot)
                added += 1

        mark_duplicates(self.records)
        self._populate_table()
        self._refresh_stats()

        summary = summarize_records(self.records)
        msg = (
            f"本次新增 {added} 项 · 当前共 {summary.total_files} 项"
            f"（有效 {summary.valid_count}，重复 {summary.duplicate_count}，异常 {summary.failed_count}）"
        )
        self.statusBar().showMessage(msg)

        if self.table.rowCount() > 0 and self.table.currentRow() < 0:
            self.table.selectRow(0)

    def _on_scan_failed(self, err: str) -> None:
        self.progress_bar.setVisible(False)
        QMessageBox.critical(self, "解析出错", f"扫描发票时发生错误：\n{err}")
        self.statusBar().showMessage("扫描失败")

    # --- 表格刷新与状态联动 ---
    def _populate_table(self) -> None:
        self._updating_table = True
        try:
            kw = self.search_edit.text().strip().lower()
            only_issue = self.chk_only_issue.isChecked()

            self._filtered_indices = []
            for idx, r in enumerate(self.records):
                if only_issue and (not r.is_duplicate and r.parse_ok):
                    continue
                if kw:
                    hay = f"{r.seller_name} {r.buyer_name} {r.invoice_number} {r.item_name} {r.category} {r.file_name} {r.issue_date}".lower()
                    if kw not in hay:
                        continue
                self._filtered_indices.append(idx)

            self.table.setRowCount(len(self._filtered_indices))
            bold_font = QFont()
            bold_font.setBold(True)

            for row_i, rec_idx in enumerate(self._filtered_indices):
                r = self.records[rec_idx]
                self.table.setRowHeight(row_i, 34)

                # Col 0: 勾选框
                chk_item = QTableWidgetItem()
                chk_item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                chk_item.setCheckState(Qt.CheckState.Checked if r.selected else Qt.CheckState.Unchecked)
                chk_item.setData(Qt.ItemDataRole.UserRole, rec_idx)
                self.table.setItem(row_i, 0, chk_item)

                # Col 1: 状态
                if not r.parse_ok:
                    st_txt, st_fg, st_bg = "解析异常", QColor("#B45309"), QColor("#FEF3C7")
                elif r.is_duplicate:
                    st_txt, st_fg, st_bg = "重复发票", QColor("#DC2626"), QColor("#FEE2E2")
                else:
                    st_txt, st_fg, st_bg = "正常", QColor("#047857"), QColor("#ECFDF5")

                st_item = QTableWidgetItem(st_txt)
                st_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                st_item.setForeground(st_fg)
                st_item.setBackground(st_bg)
                st_item.setFont(bold_font)
                self.table.setItem(row_i, 1, st_item)

                # Col 2: 格式
                fmt_item = QTableWidgetItem(r.file_type)
                fmt_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                fmt_item.setForeground(QColor("#4F46E5") if r.file_type == "OFD" else QColor("#0369A1"))
                fmt_item.setFont(bold_font)
                self.table.setItem(row_i, 2, fmt_item)

                # Col 3: 日期
                date_item = QTableWidgetItem(r.issue_date or "-")
                date_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row_i, 3, date_item)

                # Col 4: 分类
                cat_item = QTableWidgetItem(r.category or "其他费用")
                cat_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row_i, 4, cat_item)

                # Col 5: 金额
                amt_item = QTableWidgetItem(r.display_amount)
                amt_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                amt_item.setFont(bold_font)
                if r.is_duplicate:
                    amt_item.setForeground(QColor("#94A3B8"))
                self.table.setItem(row_i, 5, amt_item)

                # Col 6~9
                self.table.setItem(row_i, 6, QTableWidgetItem(r.seller_name or "-"))
                self.table.setItem(row_i, 7, QTableWidgetItem(r.invoice_number or "-"))
                self.table.setItem(row_i, 8, QTableWidgetItem(r.item_name or "-"))
                self.table.setItem(row_i, 9, QTableWidgetItem(r.file_name))
        finally:
            self._updating_table = False

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating_table or item.column() != 0:
            return
        rec_idx = item.data(Qt.ItemDataRole.UserRole)
        if rec_idx is not None and 0 <= rec_idx < len(self.records):
            self.records[rec_idx].selected = item.checkState() == Qt.CheckState.Checked
            self._refresh_stats()

    def _refresh_stats(self) -> None:
        summary = summarize_records(self.records)
        selected_valid = [r for r in self.records if r.selected and not r.is_duplicate]
        sel_total = round(sum(r.total_amount or 0.0 for r in selected_valid), 2)
        sel_excl = round(sum(r.amount_excl_tax or 0.0 for r in selected_valid), 2)
        sel_tax = round(sum(r.tax_amount or 0.0 for r in selected_valid), 2)

        self.lbl_total_val.setText(f"¥ {sel_total:,.2f}")
        self.lbl_total_sub.setText(f"已勾选 {len(selected_valid)} 张 · 已排除重复项")

        self.lbl_count_val.setText(f"{summary.valid_count} 张")
        self.lbl_count_sub.setText(f"PDF: {summary.pdf_count} 张  |  OFD: {summary.ofd_count} 张")

        self.lbl_dup_val.setText(f"{summary.duplicate_count} 张")
        if summary.duplicate_count > 0:
            self.lbl_dup_val.setObjectName("StatValueRed")
            self.lbl_dup_sub.setText("已自动取消勾选，防止重复报销")
        else:
            self.lbl_dup_val.setObjectName("StatValueGreen")
            self.lbl_dup_sub.setText("全部票号唯一，无重复报销风险")
        self.lbl_dup_val.style().unpolish(self.lbl_dup_val)
        self.lbl_dup_val.style().polish(self.lbl_dup_val)

        self.lbl_tax_val.setText(f"¥ {sel_tax:,.2f}")
        self.lbl_tax_sub.setText(f"不含税总额：¥ {sel_excl:,.2f}")

        has_any = len(self.records) > 0
        self.btn_excel.setEnabled(has_any)
        self.btn_rename.setEnabled(has_any)
        self.btn_impose.setEnabled(has_any)
        self.btn_ofd2pdf.setEnabled(any(r.file_type == "OFD" for r in self.records))

    def _select_all_valid(self) -> None:
        for r in self.records:
            r.selected = not r.is_duplicate
        self._populate_table()
        self._refresh_stats()

    def _deselect_all(self) -> None:
        for r in self.records:
            r.selected = False
        self._populate_table()
        self._refresh_stats()

    def _get_selected_records(self) -> list[InvoiceRecord]:
        chosen = [r for r in self.records if r.selected]
        if not chosen:
            QMessageBox.warning(self, "提示", "请先勾选至少一张需要处理的发票。")
        return chosen

    # --- 预览与右键菜单 ---
    def _on_selection_changed(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._filtered_indices):
            return
        rec = self.records[self._filtered_indices[row]]
        self._render_record_preview(rec)

    def _render_record_preview(self, rec: InvoiceRecord) -> None:
        try:
            png_bytes = render_preview_png(rec, max_width=640)
            if png_bytes:
                pix = QPixmap()
                pix.loadFromData(png_bytes, "PNG")
                scaled = pix.scaled(
                    max(self.preview_label.width() - 12, 320),
                    max(self.preview_label.height() - 12, 220),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self.preview_label.setPixmap(scaled)
            else:
                self.preview_label.setPixmap(QPixmap())
                self.preview_label.setText("无法渲染此发票预览")
        except Exception as exc:
            self.preview_label.setPixmap(QPixmap())
            self.preview_label.setText(f"预览渲染失败：{exc}")

        lines = [
            f"<b>文件名：</b>{rec.file_name} （{rec.file_type} / 来源：{rec.parse_source}）",
            f"<b>发票类型：</b>{rec.invoice_type or '-'}",
            f"<b>发票号码：</b>{rec.invoice_number or '-'}　<b>发票代码：</b>{rec.invoice_code or '-'}",
            f"<b>开票日期：</b>{rec.issue_date or '-'}　<b>费用分类：</b>{rec.category or '-'}",
            f"<b>价税合计：</b><span style='color:#1D4ED8;font-weight:bold;'>¥ {rec.display_amount}</span>"
            f"（不含税：{rec.amount_excl_tax if rec.amount_excl_tax is not None else '-'} / "
            f"税额：{rec.tax_amount if rec.tax_amount is not None else '-'}）",
            f"<b>销售方：</b>{rec.seller_name or '-'} （税号：{rec.seller_tax_id or '-'}）",
            f"<b>购买方：</b>{rec.buyer_name or '-'} （税号：{rec.buyer_tax_id or '-'}）",
            f"<b>项目名称：</b>{rec.item_name or '-'}",
        ]
        if rec.is_duplicate:
            lines.insert(0, f"<span style='color:#DC2626;font-weight:bold;'>⚠ {rec.duplicate_reason}</span>")
        elif not rec.parse_ok:
            lines.insert(0, f"<span style='color:#B45309;font-weight:bold;'>⚠ {rec.error_message}</span>")

        self.detail_box.setHtml("<br>".join(lines))

    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._filtered_indices):
            rec = self.records[self._filtered_indices[row]]
            QDesktopServices.openUrl(QUrl.fromLocalFile(rec.file_path))

    def _on_table_context_menu(self, pos) -> None:
        row = self.table.rowAt(pos.y())
        if row < 0 or row >= len(self._filtered_indices):
            return
        rec = self.records[self._filtered_indices[row]]

        menu = QMenu(self)
        act_open = menu.addAction("打开原文件")
        act_dir = menu.addAction("打开所在文件夹")
        act_pdf = menu.addAction("将此 OFD 转为 PDF...") if rec.file_type == "OFD" else None

        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen == act_open:
            QDesktopServices.openUrl(QUrl.fromLocalFile(rec.file_path))
        elif chosen == act_dir:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(rec.file_path).parent)))
        elif act_pdf and chosen == act_pdf:
            out_path, _ = QFileDialog.getSaveFileName(
                self, "保存转换后的 PDF", f"{Path(rec.file_path).stem}.pdf", "PDF 文件 (*.pdf)"
            )
            if out_path:
                convert_ofd_to_pdf(Path(rec.file_path), Path(out_path))
                QMessageBox.information(self, "转换完成", f"已成功离线转换为 PDF：\n{out_path}")

    # --- 四大核心输出功能 ---
    def _on_export_excel(self) -> None:
        chosen = self._get_selected_records()
        if not chosen:
            return
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出报销汇总 Excel 台账",
            "发票报销汇总台账.xlsx",
            "Excel 工作簿 (*.xlsx)",
        )
        if not out_path:
            return
        try:
            export_to_excel(chosen, out_path, exclude_duplicates=False)
            self.statusBar().showMessage(f"Excel 报销台账已导出：{out_path}")
            ans = QMessageBox.question(
                self,
                "导出成功",
                f"已导出 {len(chosen)} 张发票到报销台账（含分类汇总与自动 SUM 公式）：\n{out_path}\n\n是否立即打开查看？",
            )
            if ans == QMessageBox.StandardButton.Yes:
                QDesktopServices.openUrl(QUrl.fromLocalFile(out_path))
        except Exception as exc:
            QMessageBox.critical(self, "导出失败", f"生成 Excel 时出错：\n{exc}")

    def _on_batch_rename(self) -> None:
        chosen = self._get_selected_records()
        if not chosen:
            return
        dlg = RenameDialog(chosen[0], self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        out_dir = QFileDialog.getExistingDirectory(self, "选择规范重命名后的输出文件夹")
        if not out_dir:
            return
        try:
            results = batch_rename_and_organize(
                chosen,
                out_dir,
                template=dlg.template,
                convert_ofd=dlg.convert_ofd,
                group_by_category=dlg.group_by_category,
                exclude_duplicates=False,
            )
            ok_cnt = sum(1 for item in results if item.ok)
            self.statusBar().showMessage(f"重命名归档完成：{ok_cnt}/{len(results)} -> {out_dir}")
            ans = QMessageBox.question(
                self,
                "归档完成",
                f"已安全复制并规范重命名 {ok_cnt}/{len(results)} 个发票文件至：\n{out_dir}\n（原文件未做任何改动）\n\n是否打开输出文件夹？",
            )
            if ans == QMessageBox.StandardButton.Yes:
                QDesktopServices.openUrl(QUrl.fromLocalFile(out_dir))
        except Exception as exc:
            QMessageBox.critical(self, "归档失败", f"重命名归档出错：\n{exc}")

    def _on_impose_pdf(self) -> None:
        chosen = self._get_selected_records()
        if not chosen:
            return
        layout_mode: LayoutMode = self.layout_combo.currentData()
        default_name = f"发票A4拼版打印_{layout_mode}.pdf"
        out_path, _ = QFileDialog.getSaveFileName(
            self, "保存 A4 拼版打印 PDF", default_name, "PDF 文件 (*.pdf)"
        )
        if not out_path:
            return
        try:
            out_file, placed, pages = create_imposed_pdf(
                chosen,
                out_path,
                layout=layout_mode,
                draw_cut_lines=self.chk_cut_line.isChecked(),
                exclude_duplicates=False,
            )
            self.statusBar().showMessage(f"拼版完成：{placed} 张发票 -> {pages} 页 A4")
            ans = QMessageBox.question(
                self,
                "A4 拼版打印文件已生成",
                f"已将 {placed} 张发票（PDF + OFD 自动混排）无损拼版为 {pages} 页 A4 打印 PDF：\n{out_file}\n\n是否立即打开预览/打印？",
            )
            if ans == QMessageBox.StandardButton.Yes:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_file)))
        except Exception as exc:
            QMessageBox.critical(self, "拼版失败", f"生成 A4 拼版 PDF 失败：\n{exc}")

    def _on_ofd_to_pdf(self) -> None:
        ofds = [r for r in self.records if r.selected and r.file_type == "OFD"]
        if not ofds:
            ofds = [r for r in self.records if r.file_type == "OFD"]
        if not ofds:
            QMessageBox.information(self, "提示", "当前列表中没有 OFD 格式发票。")
            return
        out_dir = QFileDialog.getExistingDirectory(self, "选择 OFD 转 PDF 的输出文件夹")
        if not out_dir:
            return
        ok_cnt = 0
        for rec in ofds:
            src = Path(rec.file_path)
            dst = Path(out_dir) / f"{src.stem}.pdf"
            try:
                convert_ofd_to_pdf(src, dst)
                ok_cnt += 1
            except Exception:
                pass
        self.statusBar().showMessage(f"批量 OFD 转 PDF 完成：{ok_cnt}/{len(ofds)}")
        ans = QMessageBox.question(
            self,
            "转换完成",
            f"已将 {ok_cnt}/{len(ofds)} 份 OFD 发票离线转换为 PDF：\n{out_dir}\n\n是否打开文件夹？",
        )
        if ans == QMessageBox.StandardButton.Yes:
            QDesktopServices.openUrl(QUrl.fromLocalFile(out_dir))


def run_gui() -> int:
    # 高 DPI 清晰渲染
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(APP_STYLESHEET)

    win = InvoiceBoxWindow()
    win.show()
    return app.exec()
