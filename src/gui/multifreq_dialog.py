"""多频率分析结果展示对话框

功能：
- 显示通道摘要表格（channel, frequency_Hz, n_pings, n_samples）
- 显示多频率 ABC 对比表格（channel, frequency_Hz, mean_abc, std_abc, max_abc）
- 少于2个通道时 ABC 对比区域显示提示信息
- 支持导出为 CSV
"""

import math
from pathlib import Path

import pandas as pd
from src.gui.i18n import T
from src.gui.theme import THEME_TOKENS
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.core.export import _atomic_file_target
from src.core.multifreq import (
    compare_frequencies,
    get_channel_summary,
)


class MultifreqDialog(QDialog):
    """多频率分析结果展示对话框"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(T("multifreq_title"))
        self.setMinimumSize(600, 400)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)

        # 存储原始数据，用于导出
        self._summary_df: pd.DataFrame | None = None
        self._compare_df: pd.DataFrame | None = None

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(12, 12, 12, 12)

        # ── 标签页 ──
        self.tabs = QTabWidget()

        # 标签页 1: 通道摘要
        self.summary_tab = QWidget()
        self._setup_summary_tab()
        self.tabs.addTab(self.summary_tab, T("multifreq_tab_summary"))

        # 标签页 2: 频率对比
        self.compare_tab = QWidget()
        self._setup_compare_tab()
        self.tabs.addTab(self.compare_tab, T("multifreq_tab_compare"))

        layout.addWidget(self.tabs, 1)

        # ── 底部按钮 ──
        btn_layout = QHBoxLayout()
        self.btn_export_csv = QPushButton(T("multifreq_btn_csv"))
        self.btn_export_csv.setToolTip(T("multifreq_btn_csv"))
        self.btn_export_csv.clicked.connect(self._on_export_csv)

        self.btn_export_all = QPushButton(T("multifreq_btn_all"))
        self.btn_export_all.setToolTip(T("multifreq_btn_all"))
        self.btn_export_all.clicked.connect(self._on_export_all)

        self.btn_copy = QPushButton(T("multifreq_btn_copy"))
        self.btn_copy.setToolTip(T("multifreq_btn_copy"))
        self.btn_copy.clicked.connect(self._on_copy)

        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_copy)
        btn_layout.addWidget(self.btn_export_csv)
        btn_layout.addWidget(self.btn_export_all)
        layout.addLayout(btn_layout)

    # ── 标签页构建 ──────────────────────────────────────────

    def _setup_summary_tab(self):
        """构建通道摘要标签页"""
        layout = QVBoxLayout(self.summary_tab)
        layout.setSpacing(8)
        layout.setContentsMargins(0, 8, 0, 0)

        group = QGroupBox(T("multifreq_tab_summary"))
        g_layout = QVBoxLayout()
        g_layout.setContentsMargins(8, 12, 8, 8)

        self.summary_table = QTableWidget()
        self.summary_table.setColumnCount(4)
        self.summary_table.setHorizontalHeaderLabels(T("multifreq_summary_headers"))
        self.summary_table.setAlternatingRowColors(True)
        self.summary_table.verticalHeader().hide()
        self.summary_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.summary_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.summary_table.horizontalHeader().setStretchLastSection(True)
        self.summary_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)

        g_layout.addWidget(self.summary_table)
        group.setLayout(g_layout)
        layout.addWidget(group)

    def _setup_compare_tab(self):
        """构建频率对比标签页"""
        layout = QVBoxLayout(self.compare_tab)
        layout.setSpacing(8)
        layout.setContentsMargins(0, 8, 0, 0)

        group = QGroupBox(T("multifreq_compare_group"))
        g_layout = QVBoxLayout()
        g_layout.setContentsMargins(8, 12, 8, 8)

        # 提示标签：少于 2 个通道时显示
        self.lbl_compare_hint = QLabel(T("multifreq_need_2channels"))
        self.lbl_compare_hint.setAlignment(Qt.AlignCenter)
        self.lbl_compare_hint.setStyleSheet(
            f"font-size: 13px; color: {THEME_TOKENS['text_secondary']}; padding: 20px;"
        )
        self.lbl_compare_hint.setVisible(False)
        g_layout.addWidget(self.lbl_compare_hint)

        self.compare_table = QTableWidget()
        self.compare_table.setColumnCount(5)
        self.compare_table.setHorizontalHeaderLabels(T("multifreq_compare_headers"))
        self.compare_table.setAlternatingRowColors(True)
        self.compare_table.verticalHeader().hide()
        self.compare_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.compare_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.compare_table.horizontalHeader().setStretchLastSection(True)
        self.compare_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)

        g_layout.addWidget(self.compare_table)
        group.setLayout(g_layout)
        layout.addWidget(group)

    # ── 数据加载 ──────────────────────────────────────────

    def load_data(self, ds_Sv, config):
        """加载数据并填充表格。

        Parameters
        ----------
        ds_Sv : xr.Dataset
            包含 Sv 数据的数据集
        config : dict
            分析配置参数
        """
        summary_df = get_channel_summary(ds_Sv)
        compare_df = compare_frequencies(ds_Sv, config) if len(summary_df) >= 2 else pd.DataFrame()
        self.load_results(summary_df, compare_df)

    def load_results(self, summary_df, compare_df):
        """显示后台线程已计算的通道摘要和频率对比。"""
        self._summary_df = summary_df
        self._compare_df = compare_df if compare_df is not None else pd.DataFrame()
        self._populate_summary_table(self._summary_df)
        has_comparison = len(self._summary_df) >= 2
        if has_comparison:
            self._populate_compare_table(self._compare_df)
        else:
            self.compare_table.setRowCount(0)
        self.lbl_compare_hint.setVisible(not has_comparison)
        self.compare_table.setVisible(has_comparison)

    def _populate_summary_table(self, df: pd.DataFrame):
        """填充通道摘要表格"""
        self.summary_table.setRowCount(len(df))
        for row_idx, row in df.iterrows():
            self._set_item(self.summary_table, row_idx, 0, str(row["channel"]))
            self._set_item(self.summary_table, row_idx, 1, self._fmt_number(row["frequency_Hz"]))
            self._set_item(self.summary_table, row_idx, 2, str(int(row["n_pings"])))
            self._set_item(self.summary_table, row_idx, 3, str(int(row["n_samples"])))

    def _populate_compare_table(self, df: pd.DataFrame):
        """填充频率对比表格"""
        self.compare_table.setRowCount(len(df))
        for row_idx, row in df.iterrows():
            self._set_item(self.compare_table, row_idx, 0, str(row["channel"]))
            self._set_item(self.compare_table, row_idx, 1, self._fmt_number(row["frequency_Hz"]))
            self._set_item(self.compare_table, row_idx, 2, self._fmt_number(row["mean_abc"]))
            self._set_item(self.compare_table, row_idx, 3, self._fmt_number(row["std_abc"]))
            self._set_item(self.compare_table, row_idx, 4, self._fmt_number(row["max_abc"]))

    # ── 导出功能 ──────────────────────────────────────────

    def _on_export_csv(self):
        """导出当前标签页数据为 CSV"""
        current_tab = self.tabs.currentIndex()
        if current_tab == 0:
            df = self._summary_df
            name = T("multifreq_tab_summary")
        else:
            df = self._compare_df
            name = T("multifreq_tab_compare")

        if df is None or df.empty:
            QMessageBox.warning(self, T("dialog_warning"), T("stats_no_data_warn", name=name))
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self, f"{name}", f"{name}.csv",
            "CSV (*.csv)"
        )
        if not file_path:
            return

        try:
            with _atomic_file_target(Path(file_path)) as tmp_path:
                df.to_csv(tmp_path, index=False, encoding="utf-8-sig")
            QMessageBox.information(self, T("stats_export_success"), f"{file_path}")
        except Exception as e:
            QMessageBox.critical(self, T("stats_export_failed"), f"{e!s}")

    def _on_export_all(self):
        """导出所有数据到 Excel"""
        has_summary = self._summary_df is not None and not self._summary_df.empty
        has_compare = self._compare_df is not None and not self._compare_df.empty

        if not has_summary and not has_compare:
            QMessageBox.warning(self, T("dialog_warning"), T("stats_no_data_export"))
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self, T("stats_btn_export_all"), "multifreq.xlsx",
            "Excel (*.xlsx)"
        )
        if not file_path:
            return

        try:
            with _atomic_file_target(Path(file_path)) as tmp_path, pd.ExcelWriter(tmp_path) as writer:
                if has_summary:
                    self._summary_df.to_excel(writer, sheet_name=T("multifreq_tab_summary"), index=False)
                if has_compare:
                    self._compare_df.to_excel(writer, sheet_name=T("multifreq_tab_compare"), index=False)
            QMessageBox.information(self, T("stats_export_success"), f"{file_path}")
        except Exception as e:
            QMessageBox.critical(self, T("stats_export_failed"), f"{e!s}")

    def _on_copy(self):
        """复制当前表格到剪贴板"""
        current_tab = self.tabs.currentIndex()
        table = self.summary_table if current_tab == 0 else self.compare_table

        rows = []
        # 表头
        headers = []
        for col in range(table.columnCount()):
            header = table.horizontalHeaderItem(col)
            headers.append(header.text() if header else "")
        rows.append("\t".join(headers))

        # 数据行
        for r in range(table.rowCount()):
            cells = []
            for c in range(table.columnCount()):
                item = table.item(r, c)
                cells.append(item.text() if item else "")
            rows.append("\t".join(cells))

        QApplication.clipboard().setText("\n".join(rows))
        QMessageBox.information(self, T("stats_copy_success"), "")

    # ── 工具方法 ──────────────────────────────────────────

    @staticmethod
    def _set_item(table: QTableWidget, row: int, col: int, text: str):
        """设置表格单元格内容"""
        item = QTableWidgetItem(text)
        item.setTextAlignment(Qt.AlignCenter)
        table.setItem(row, col, item)

    @staticmethod
    def _fmt_number(val) -> str:
        """格式化数值，NaN 显示为 '--'"""
        try:
            if val is None or (isinstance(val, float) and math.isnan(val)):
                return "--"
            return f"{val:,.2f}"
        except (TypeError, ValueError):
            return str(val)
