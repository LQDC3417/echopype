import pytest
from PySide6.QtWidgets import QApplication

from src.gui.i18n import T, get_language, set_language
from src.gui.main_window import MainWindow

from src.gui.toolbars import EchogramToolBar, StandardToolBar


def test_echogram_toolbar_keeps_line_selector_and_groups_range_in_popover():
    QApplication.instance() or QApplication([])
    toolbar = EchogramToolBar()

    assert hasattr(toolbar, "line_combo")
    assert hasattr(toolbar, "draw_line_action")
    assert toolbar.cmap_combo is toolbar.display_popover.cmap_combo
    assert toolbar.slider_vmin is toolbar.display_popover.slider_vmin
    assert toolbar.slider_vmax is toolbar.display_popover.slider_vmax
    assert toolbar._display_button.menu() is toolbar._display_menu


def test_standard_toolbar_exposes_single_run_all_action():
    QApplication.instance() or QApplication([])
    toolbar = StandardToolBar()

    assert toolbar.actions().count(toolbar._run_act) == 1
    assert toolbar._run_act.shortcut().toString() == "F5"
    requests = []
    toolbar.run_clicked.connect(lambda: requests.append(True))
    toolbar._run_act.trigger()
    assert requests == [True]


@pytest.mark.parametrize("language, titles", [
    ("zh", ["文件(&F)", "编辑(&E)", "视图(&V)", "线段", "帮助(&H)"]),
    ("en", ["&File", "&Edit", "&View", "Lines", "&Help"]),
])
def test_menus_and_advanced_project_actions(language, titles):
    QApplication.instance() or QApplication([])
    previous = get_language()
    try:
        set_language(language)
        window = MainWindow()
        menus = window.menuBar().actions()
        assert [a.text() for a in menus] == titles
        files = menus[0].menu().actions()
        advanced = next(a.menu() for a in files if a.text() == T("menu_advanced"))
        assert [a.text() for a in advanced.actions()] == [T("menu_manifest"), T("menu_replay")]
        for bar in (menus[2].menu(), window.echo_toolbar):
            assert [a.text() for a in bar.actions()].count(T("reset_view")) == 1
        window.close()
    finally:
        set_language(previous)


def test_manage_lines_reopens_tab_and_focuses_list():
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    try:
        window.show()
        panel = window.property_panel
        panel.line_section.set_expanded(False)
        window.dock_right.hide()
        app.processEvents()
        menus = window.menuBar().actions()
        lines_menu = menus[3].menu()
        lines_menu.actions()[0].trigger()
        app.processEvents()
        assert window.dock_right.isVisible()
        assert panel._tabs.tabText(panel._tabs.currentIndex()) == T("task_lines")
        assert panel.line_list.isVisible() and window.focusWidget() is panel.line_list
    finally:
        window.close()


def test_add_line_keeps_unique_id_and_syncs_immediately(monkeypatch):
    QApplication.instance() or QApplication([])
    window = MainWindow()
    calls = []
    monkeypatch.setattr(window, "_sync_lines_to_renderer", lambda: calls.append("sync"))
    monkeypatch.setattr(window, "_save_file_state", lambda: calls.append("save"))
    try:
        window.line_manager.add_line("line_3", "Existing", reference_id="surface")
        window._add_line("Near bottom", "surface", 1.0)
        assert window.line_manager.get("line_4").name == "Near bottom"
        assert calls == ["sync", "save"]
    finally:
        window.close()
