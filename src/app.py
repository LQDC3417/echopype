"""Echogram GUI 应用入口"""

import os
import sys

# 修复 Windows 中文环境
os.environ["PYTHONUTF8"] = "1"

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from src import __version__
from src.gui.main_window import MainWindow
from src.gui.theme import LIGHT_THEME


def _smoke_test(raw_path: str, report_path: str) -> int:
    """发布自检：不启动 GUI，用真实 RAW 跑通导入 → Sv，结果写入报告文件。

    用法：Echogram.exe --smoke-test <file.raw> <report.txt>
    """
    import traceback
    from pathlib import Path

    lines = [f"Echogram {__version__} smoke test", f"raw: {raw_path}"]
    code = 1
    try:
        from src.core.acoustic import open_single_file, process_single_file
        from src.core.utils import load_config

        root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        config = load_config(root / "configs" / "example.yaml")
        echodata = open_single_file(Path(raw_path), config)
        ds_sv = process_single_file(echodata, config)
        lines.append(f"Sv dims: {dict(ds_sv['Sv'].sizes)}")
        if "bottom_depth" in ds_sv:
            import numpy as np

            bottom = np.asarray(ds_sv["bottom_depth"].values, dtype=float)
            valid = bottom[np.isfinite(bottom)]
            max_d = f"{float(valid.max()):.3f} m" if valid.size else "none"
            lines.append(f"bottom_depth: {valid.size}/{bottom.size} valid (max {max_d})")
        lines.append("RESULT: OK")
        code = 0
    except Exception:
        lines.append(traceback.format_exc())
        lines.append("RESULT: FAIL")
    Path(report_path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return code


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--smoke-test":
        sys.exit(_smoke_test(sys.argv[2], sys.argv[3]))

    # 高 DPI 适配
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    families = QFontDatabase.families()
    family = next((name for name in ("Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans CJK SC") if name in families), app.font().family())
    app.setFont(QFont(family, 9))
    app.setApplicationName("Echogram")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("FishAcoustics")
    app.setStyleSheet(LIGHT_THEME)

    window = MainWindow()
    window.show()
    from src.gui.handlers.file_handlers import _load_recent
    from src.gui.welcome_dialog import WelcomeDialog

    def show_welcome():
        dialog = WelcomeDialog(_load_recent(), window)
        dialog.new_project_requested.connect(window._new_project)
        dialog.open_project_requested.connect(window._open_project)
        dialog.recent_project_requested.connect(window._open_recent)
        dialog.show()
        window._welcome_dialog = dialog

    QTimer.singleShot(0, show_welcome)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
