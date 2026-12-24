"""票小助 InvoiceBox 桌面版入口（供直接运行或 PyInstaller 打包）。"""

from gui.app import run_gui

if __name__ == "__main__":
    raise SystemExit(run_gui())
