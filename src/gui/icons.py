"""本地 SVG 图标加载器，统一 Echogram 工作台的图标状态。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from src.gui.theme import CHROME_COLORS


_ICON_DIR = Path(__file__).with_name("assets") / "icons"
_ICON_FILES = {
    "import": "import.svg",
    "open": "folder-open.svg",
    "save": "save.svg",
    "run": "run.svg",
    "undo": "undo.svg",
    "redo": "redo.svg",
    "export": "export.svg",
    "pan_open": "pan-open.svg",
    "pan_closed": "pan-closed.svg",
    "pointer": "pointer.svg",
    "noise": "noise.svg",
    "bottom": "bottom.svg",
    "inspect": "inspect.svg",
    "reset": "reset.svg",
    "fit": "fit.svg",
    "prev": "previous.svg",
    "next": "next.svg",
    "palette": "palette.svg",
    "zoom_in": "zoom-in.svg",
    "zoom_out": "zoom-out.svg",
    "settings": "settings.svg",
    "file_info": "file-info.svg",
    "display": "display.svg",
    "processing": "processing.svg",
    "ruler": "ruler.svg",
    "advanced": "advanced.svg",
}


def icon_path(name: str) -> Path:
    """返回图标的本地资源路径，未知名称应尽早失败。"""
    try:
        return _ICON_DIR / _ICON_FILES[name]
    except KeyError as exc:
        raise KeyError(f"Unknown workbench icon: {name}") from exc


def _render_svg(svg: str, color: str, size: int) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(svg.replace("currentColor", color).encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return pixmap


@lru_cache(maxsize=None)
def icon(name: str, size: int = 22) -> QIcon:
    """构建包含默认、悬停、选中和禁用状态的 QIcon。"""
    svg = icon_path(name).read_text(encoding="utf-8")
    result = QIcon()
    result.addPixmap(_render_svg(svg, CHROME_COLORS["secondary"], size), QIcon.Mode.Normal, QIcon.State.Off)
    result.addPixmap(_render_svg(svg, CHROME_COLORS["accent"], size), QIcon.Mode.Active, QIcon.State.Off)
    result.addPixmap(_render_svg(svg, CHROME_COLORS["accent"], size), QIcon.Mode.Normal, QIcon.State.On)
    result.addPixmap(_render_svg(svg, CHROME_COLORS["disabled"], size), QIcon.Mode.Disabled, QIcon.State.Off)
    return result


ASSETS_ICON_DIR = Path(__file__).parent / "assets" / "icons"


def indicator_url(name: str) -> str:
    """返回 QSS 可用的静态 SVG 地址。"""
    return f'url("{(ASSETS_ICON_DIR / (name + ".svg")).resolve().as_posix()}")'


_TOOL_SVGS = {
    "import_raw": '<path d="M12 3v12m-4-4 4 4 4-4M4 17v3h16v-3"/>',
    "open_project": '<path d="M3 7V5h7l2 2h9v12H3z"/><path d="M3 10h18"/>',
    "run_play": '<path d="m8 5 11 7-11 7z"/>',
    "undo": '<path d="M9 7 4 12l5 5M4 12h10a6 6 0 0 1 6 6"/>',
    "redo": '<path d="m15 7 5 5-5 5m5-5H10a6 6 0 0 0-6 6"/>',
    "fit_view": '<path d="M8 3H4v4m12-4h4v4M4 17v4h4m12-4v4h-4M4 7l5 5m11-5-5 5M4 17l5-5m11 5-5-5"/>',
    "palette_sv": '<path d="M4 4h16v16H4zM4 10h16M10 4v16"/>',
    "panels": '<path d="M3 4h18v16H3zM9 4v16m0-8h12"/>',
    "export": '<path d="M12 3v12m-4-4 4 4 4-4M4 17v3h16v-3"/>',
    "chevron_down": '<path d="m5 9 7 7 7-7"/>',
    "chevron_right": '<path d="m9 5 7 7-7 7"/>',
}


def make_icon(
    name: str,
    color: str = "#334155",
    active_color: str = "#0E7480",
    disabled_color: str = "#94A3B8",
    size: int = 16,
) -> QIcon:
    """以双倍分辨率绘制常规、激活和禁用三态图标。"""
    path = _TOOL_SVGS[name]
    icon = QIcon()
    for mode, stroke in (
        (QIcon.Mode.Normal, color),
        (QIcon.Mode.Active, active_color),
        (QIcon.Mode.Disabled, disabled_color),
    ):
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
            'viewBox="0 0 24 24" fill="none" stroke="' + stroke + '" '
            'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
            + path + '</svg>'
        )
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        pixmap = QPixmap(size * 2, size * 2)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(2)
        icon.addPixmap(pixmap, mode)
    return icon
