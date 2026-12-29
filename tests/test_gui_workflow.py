from PySide6.QtWidgets import QApplication, QInputDialog, QLabel

from src.gui.toolbars import EchogramToolBar, StandardToolBar
from src.gui.welcome_dialog import WelcomeDialog
from src.gui.i18n import get_language, set_language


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


def test_welcome_dialog_exposes_new_and_open_project_actions():
    QApplication.instance() or QApplication([])
    dialog = WelcomeDialog([])

    assert dialog.new_button.text()
    assert dialog.open_button.text()


def test_welcome_dialog_uses_compact_canvas_start_layout():
    QApplication.instance() or QApplication([])
    dialog = WelcomeDialog([])
    try:
        assert dialog.objectName() == "welcomeDialog"
        assert dialog.findChild(QLabel, "welcomeTitle").text() == "欢迎使用"
        assert dialog.new_button.objectName() == "importRawButton"
        assert dialog.open_button.objectName() == "openProjectButton"
        assert dialog.recent_list.objectName() == "recentProjects"
        assert dialog.recent_list.isHidden()
        assert not dialog.recent_empty_hint.isHidden()
        assert dialog.height() < 300
    finally:
        dialog.close()


def test_welcome_dialog_empty_state_is_bilingual():
    QApplication.instance() or QApplication([])
    previous_language = get_language()
    try:
        set_language("en")
        dialog = WelcomeDialog([])
        assert dialog.windowTitle() == "Welcome"
        assert dialog.recent_empty_hint.text() == "No recent projects"
        dialog.close()
        set_language("zh")
        dialog = WelcomeDialog([])
        assert dialog.windowTitle() == "欢迎使用"
        assert dialog.recent_empty_hint.text() == "暂无最近项目"
        dialog.close()
    finally:
        set_language(previous_language)


def test_line_manager_can_use_active_line_as_reference(monkeypatch):
    from src.gui.main_window import MainWindow

    QApplication.instance() or QApplication([])
    references = []
    monkeypatch.setattr(QInputDialog, "getText", lambda *args: ("Derived", True))

    def get_item(*args):
        references.extend(args[3])
        return "", False

    monkeypatch.setattr(QInputDialog, "getItem", get_item)
    window = MainWindow()
    try:
        window._show_line_manager()
        assert "Surface" in references
    finally:
        window.close()


def test_line_manager_avoids_reusing_existing_line_id(monkeypatch):
    from src.gui.main_window import MainWindow

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(QInputDialog, "getText", lambda *args: ("New line", True))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: ("Surface", True))
    monkeypatch.setattr(QInputDialog, "getDouble", lambda *args: (1.0, True))
    window = MainWindow()
    try:
        window.line_manager.add_line("line_3", "Existing", reference_id="surface")
        window._show_line_manager()
        assert window.line_manager.get("line_4").name == "New line"
    finally:
        window.close()


def test_line_manager_syncs_and_persists_new_line_immediately(monkeypatch):
    from src.gui.main_window import MainWindow

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(QInputDialog, "getText", lambda *args: ("Near bottom", True))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: ("Surface", True))
    monkeypatch.setattr(QInputDialog, "getDouble", lambda *args: (1.0, True))
    window = MainWindow()
    calls = []
    monkeypatch.setattr(window, "_sync_lines_to_renderer", lambda: calls.append("sync"))
    monkeypatch.setattr(window, "_save_file_state", lambda: calls.append("save"))
    try:
        window._show_line_manager()

        assert window.line_manager.get("line_2").name == "Near bottom"
        assert calls == ["sync", "save"]
    finally:
        window.close()
