"""现代浅色商务风 Qt6 样式表（QSS）。"""

APP_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #F4F6FA;
    color: #0F172A;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif;
    font-size: 13px;
}

/* 顶部栏 */
QFrame#HeaderBar {
    background-color: #FFFFFF;
    border-bottom: 1px solid #E2E8F0;
}

QLabel#AppTitle {
    font-size: 20px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#AppSubtitle {
    font-size: 12px;
    color: #64748B;
}

QLabel#OfflineBadge {
    background-color: #ECFDF5;
    color: #047857;
    border: 1px solid #A7F3D0;
    border-radius: 14px;
    padding: 4px 12px;
    font-size: 12px;
    font-weight: 600;
}

/* 统计卡片 */
QFrame#StatCard {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
}

QLabel#StatLabel {
    font-size: 12px;
    color: #64748B;
    font-weight: 500;
}

QLabel#StatValue {
    font-size: 22px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#StatValueBlue {
    font-size: 22px;
    font-weight: 700;
    color: #1D4ED8;
}

QLabel#StatValueGreen {
    font-size: 22px;
    font-weight: 700;
    color: #059669;
}

QLabel#StatValueRed {
    font-size: 22px;
    font-weight: 700;
    color: #DC2626;
}

QLabel#StatSub {
    font-size: 11px;
    color: #94A3B8;
}

/* 内容卡片 */
QFrame#PanelCard {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
}

/* 拖拽提示条 */
QFrame#DropBanner {
    background-color: #EFF6FF;
    border: 1px dashed #60A5FA;
    border-radius: 8px;
}

QLabel#DropText {
    color: #1E40AF;
    font-size: 13px;
    font-weight: 500;
}

/* 按钮体系 */
QPushButton {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 7px 14px;
    font-weight: 600;
    font-size: 13px;
}

QPushButton:hover {
    background-color: #F8FAFC;
    border-color: #94A3B8;
}

QPushButton:pressed {
    background-color: #E2E8F0;
}

QPushButton:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}

QPushButton#PrimaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #2563EB;
}

QPushButton#PrimaryBtn:hover {
    background-color: #1D4ED8;
    border-color: #1D4ED8;
}

QPushButton#PrimaryBtn:pressed {
    background-color: #1E40AF;
}

QPushButton#SuccessBtn {
    background-color: #059669;
    color: #FFFFFF;
    border: 1px solid #059669;
}

QPushButton#SuccessBtn:hover {
    background-color: #047857;
    border-color: #047857;
}

QPushButton#IndigoBtn {
    background-color: #4F46E5;
    color: #FFFFFF;
    border: 1px solid #4F46E5;
}

QPushButton#IndigoBtn:hover {
    background-color: #4338CA;
}

QPushButton#DangerGhostBtn {
    background-color: #FFFFFF;
    color: #DC2626;
    border: 1px solid #FECACA;
}

QPushButton#DangerGhostBtn:hover {
    background-color: #FEF2F2;
}

/* 输入框与下拉框 */
QLineEdit, QComboBox {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 6px 10px;
    color: #0F172A;
    selection-background-color: #BFDBFE;
}

QLineEdit:focus, QComboBox:focus {
    border: 1px solid #2563EB;
}

/* 表格 */
QTableWidget {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    gridline-color: #F1F5F9;
    selection-background-color: #EFF6FF;
    selection-color: #0F172A;
    alternate-background-color: #F8FAFC;
    outline: 0;
}

QTableWidget::item {
    padding: 6px 8px;
}

QHeaderView::section {
    background-color: #F8FAFC;
    color: #475569;
    font-weight: 700;
    font-size: 12px;
    padding: 8px 6px;
    border: none;
    border-bottom: 1px solid #E2E8F0;
    border-right: 1px solid #F1F5F9;
}

/* 预览区 */
QLabel#PreviewCanvas {
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    color: #94A3B8;
}

QTextEdit#DetailBox {
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 8px;
    color: #334155;
    font-size: 12px;
}

/* 状态栏 */
QStatusBar {
    background-color: #FFFFFF;
    border-top: 1px solid #E2E8F0;
    color: #475569;
    font-size: 12px;
}

QCheckBox {
    spacing: 6px;
    color: #334155;
}
"""
