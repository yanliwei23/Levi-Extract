# -*- coding: utf-8 -*-
"""
Levi Extract (macOS) - TVBox 接口本地包提取器
符合 Apple macOS 设计规范的图形界面入口。
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QThread, Signal, Qt, QUrl, QSize
from PySide6.QtGui import QDesktopServices, QFont, QPalette, QColor, QTextCursor, QIcon
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QProgressBar, QPushButton, QSpinBox, QTextEdit, QVBoxLayout, QWidget,
    QSizePolicy,
)

from extractor import DEFAULT_UA, TVBoxExtractor

APP_NAME = "Levi Extract"
APP_VERSION = "1.1.0"
SETTINGS = QSettings("LeviExtract", "Levi Extract")


# --------------------------------------------------------------------------- #
# 后台工作线程
# --------------------------------------------------------------------------- #
class ExtractWorker(QObject):
    log_sig = Signal(str, str)
    progress_sig = Signal(int, int, str)
    done_sig = Signal(object)

    def __init__(self, url: str, output: Path, options: dict, cancel: threading.Event):
        super().__init__()
        self.url = url
        self.output = output
        self.options = options
        self.cancel = cancel

    def run(self) -> None:
        extractor = TVBoxExtractor(
            log_cb=lambda m, l="INFO": self.log_sig.emit(m, l),
            progress_cb=lambda d, t, m: self.progress_sig.emit(d, t, m),
            cancel_event=self.cancel,
            timeout=self.options["timeout"],
            workers=self.options["workers"],
            max_size_mb=self.options["max_size_mb"],
            user_agent=self.options.get("user_agent") or DEFAULT_UA,
            rewrite_paths=self.options["rewrite_paths"],
            make_zip=self.options["make_zip"],
            snapshot_apis=self.options.get("snapshot_apis", True),
        )
        result = extractor.extract(self.url, self.output)
        self.done_sig.emit(result)


# --------------------------------------------------------------------------- #
# 主窗口
# --------------------------------------------------------------------------- #
class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} · TVBox 接口本地包提取器")
        self.resize(900, 720)
        self.setMinimumSize(760, 600)
        # 在 macOS 上显示为原生标题栏 + 无边框内容
        self.setUnifiedTitleAndToolBarOnMac(True)

        self.cancel_event = threading.Event()
        self.thread: QThread | None = None
        self.worker: ExtractWorker | None = None
        self.last_result = None

        self._build_ui()
        self._apply_macos_theme()
        self._load_settings()

    # ---------------- UI ---------------- #
    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        # 标题
        title = QLabel("Levi Extract")
        title.setObjectName("title")
        sub = QLabel("填入 TVBox 接口 JSON 地址，一键提取该配置引用的全部本地包文件")
        sub.setObjectName("subtitle")
        layout.addWidget(title)
        layout.addWidget(sub)
        layout.addSpacing(4)

        # 输入区（卡片 + 内部标题标签，避免标题与边框重叠）
        group = QFrame()
        group.setObjectName("card")
        group_layout = QVBoxLayout(group)
        group_layout.setContentsMargins(16, 14, 16, 16)
        group_layout.setSpacing(10)

        group_title = QLabel("提取设置")
        group_title.setObjectName("cardTitle")
        group_layout.addWidget(group_title)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(11)
        form.setContentsMargins(0, 0, 0, 0)
        group_layout.addLayout(form)

        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("例如：https://example.com/tvbox/config.json")
        self.url_edit.setMinimumHeight(32)
        self.url_edit.setClearButtonEnabled(True)
        form.addRow("接口地址", self.url_edit)

        url_buttons = QHBoxLayout()
        paste_btn = QPushButton("从剪贴板粘贴")
        paste_btn.setObjectName("secondary")
        paste_btn.clicked.connect(self._paste_url)
        url_buttons.addWidget(paste_btn)
        url_buttons.addStretch(1)
        form.addRow("", url_buttons)

        out_layout = QHBoxLayout()
        self.out_edit = QLineEdit()
        self.out_edit.setPlaceholderText("留空则保存到「文稿/Levi Extract/output」")
        self.out_edit.setMinimumHeight(32)
        self.out_edit.setClearButtonEnabled(True)
        browse_btn = QPushButton("选择…")
        browse_btn.setObjectName("secondary")
        browse_btn.clicked.connect(self._browse_output)
        out_layout.addWidget(self.out_edit, 1)
        out_layout.addWidget(browse_btn)
        form.addRow("输出目录", out_layout)

        # 参数行
        param_row = QHBoxLayout()
        param_row.setSpacing(8)
        param_row.addWidget(QLabel("超时"))
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(5, 120)
        self.timeout_spin.setValue(20)
        self.timeout_spin.setSuffix(" 秒")
        self.timeout_spin.setFixedWidth(96)
        param_row.addWidget(self.timeout_spin)
        param_row.addSpacing(16)
        param_row.addWidget(QLabel("并发数"))
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(1, 32)
        self.workers_spin.setValue(8)
        self.workers_spin.setFixedWidth(76)
        param_row.addWidget(self.workers_spin)
        param_row.addSpacing(16)
        param_row.addWidget(QLabel("单文件上限"))
        self.size_spin = QSpinBox()
        self.size_spin.setRange(10, 2048)
        self.size_spin.setValue(200)
        self.size_spin.setSuffix(" MB")
        self.size_spin.setFixedWidth(100)
        param_row.addWidget(self.size_spin)
        param_row.addStretch(1)
        form.addRow("下载参数", param_row)

        self.rewrite_check = QCheckBox("把配置中的远程地址重写为本地相对路径")
        self.rewrite_check.setChecked(True)
        self.api_check = QCheckBox("为每个站点接口保存 JSON 快照")
        self.api_check.setChecked(True)
        self.zip_check = QCheckBox("提取完成后打包为 ZIP")
        self.zip_check.setChecked(True)
        form.addRow("选项", self.rewrite_check)
        form.addRow("", self.api_check)
        form.addRow("", self.zip_check)

        layout.addWidget(group)

        # 操作按钮
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.start_btn = QPushButton("开始提取")
        self.start_btn.setObjectName("primary")
        self.start_btn.setMinimumHeight(36)
        self.start_btn.setMinimumWidth(120)
        self.start_btn.clicked.connect(self._start)

        self.stop_btn = QPushButton("停止")
        self.stop_btn.setMinimumHeight(36)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop)

        self.open_btn = QPushButton("打开输出目录")
        self.open_btn.setMinimumHeight(36)
        self.open_btn.clicked.connect(self._open_output)

        clear_btn = QPushButton("清空日志")
        clear_btn.setMinimumHeight(36)
        clear_btn.clicked.connect(lambda: self.log_edit.clear())

        btn_row.addWidget(self.start_btn)
        btn_row.addWidget(self.stop_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(self.open_btn)
        btn_row.addWidget(clear_btn)
        layout.addLayout(btn_row)

        # 进度
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        self.status_label = QLabel("就绪")
        self.status_label.setObjectName("status")
        layout.addWidget(self.progress)
        layout.addWidget(self.status_label)

        # 日志（卡片 + 内部标题标签）
        log_group = QFrame()
        log_group.setObjectName("card")
        log_box = QVBoxLayout(log_group)
        log_box.setContentsMargins(16, 14, 16, 14)
        log_box.setSpacing(10)

        log_title = QLabel("运行日志")
        log_title.setObjectName("cardTitle")
        log_box.addWidget(log_title)

        self.log_edit = QTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setLineWrapMode(QTextEdit.NoWrap)
        self.log_edit.setFont(QFont("Menlo", 11))
        log_box.addWidget(self.log_edit)
        layout.addWidget(log_group, 1)

        self._append_log("Levi Extract 已就绪。粘贴接口地址后点击「开始提取」。", "INFO")

    def _apply_macos_theme(self) -> None:
        # 适配 macOS 浅色/深色模式：让系统自动跟随，仅微调控件细节
        is_dark = self._is_dark_mode()
        if is_dark:
            bg = "#1e1e1e"
            card = "#2a2a2a"
            text = "#f5f5f7"
            sub = "#a1a1a6"
            border = "#3a3a3c"
        else:
            bg = "#f5f5f7"
            card = "#ffffff"
            text = "#1d1d1f"
            sub = "#6e6e73"
            border = "#d2d2d7"

        self.setStyleSheet(f"""
            QMainWindow {{ background: {bg}; }}
            QWidget {{ color: {text}; font-family: ".AppleSystemUIFont", "Helvetica Neue"; }}
            QLabel#title {{ font-size: 24px; font-weight: 700; color: {text}; }}
            QLabel#subtitle {{ font-size: 13px; color: {sub}; }}
            QLabel#status {{ color: {sub}; font-size: 12px; }}
            QLabel#cardTitle {{
                font-size: 13px; font-weight: 600; color: {text};
            }}
            QFrame#card {{
                background: {card};
                border: 1px solid {border};
                border-radius: 12px;
            }}
            QLineEdit, QSpinBox {{
                background: {card};
                border: 1px solid {border};
                border-radius: 8px;
                padding: 5px 10px;
                color: {text};
                selection-background-color: #007aff;
            }}
            QLineEdit:focus, QSpinBox:focus {{ border: 1px solid #007aff; }}
            QPushButton {{
                background: {card};
                border: 1px solid {border};
                border-radius: 8px;
                padding: 7px 14px;
                color: {text};
            }}
            QPushButton:hover {{ background: rgba(0,122,255,0.08); }}
            QPushButton:disabled {{ color: {sub}; background: transparent; border-color: {border}; }}
            QPushButton#primary {{
                background: #007aff; color: #ffffff; border: none;
                font-weight: 600; font-size: 14px;
            }}
            QPushButton#primary:hover {{ background: #0071e3; }}
            QPushButton#primary:disabled {{ background: #5aa8ff; }}
            QPushButton#secondary {{ border: none; background: transparent; color: #007aff; }}
            QPushButton#secondary:hover {{ background: rgba(0,122,255,0.08); }}
            QProgressBar {{
                border: none; border-radius: 3px;
                background: {border}; height: 6px;
            }}
            QProgressBar::chunk {{ background: #007aff; border-radius: 3px; }}
            QTextEdit {{
                background: {card}; border: 1px solid {border};
                border-radius: 10px; padding: 8px; color: {text};
            }}
            QCheckBox {{ color: {text}; spacing: 8px; }}
        """)

    @staticmethod
    def _is_dark_mode() -> bool:
        # 通过系统 AppleInterfaceStyle 判断深色模式
        try:
            import subprocess
            out = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True, text=True, timeout=2,
            )
            return "Dark" in out.stdout
        except Exception:  # noqa: BLE001
            return False

    # ---------------- 设置 ---------------- #
    def _load_settings(self) -> None:
        self.out_edit.setText(SETTINGS.value("output_dir", "", str))
        self.timeout_spin.setValue(int(SETTINGS.value("timeout", 20)))
        self.workers_spin.setValue(int(SETTINGS.value("workers", 8)))
        self.size_spin.setValue(int(SETTINGS.value("max_size_mb", 200)))
        self.rewrite_check.setChecked(SETTINGS.value("rewrite", "true") == "true")
        self.api_check.setChecked(SETTINGS.value("snapshot_apis", "true") == "true")
        self.zip_check.setChecked(SETTINGS.value("zip", "true") == "true")

    def _save_settings(self) -> None:
        SETTINGS.setValue("output_dir", self.out_edit.text().strip())
        SETTINGS.setValue("timeout", self.timeout_spin.value())
        SETTINGS.setValue("workers", self.workers_spin.value())
        SETTINGS.setValue("max_size_mb", self.size_spin.value())
        SETTINGS.setValue("rewrite", "true" if self.rewrite_check.isChecked() else "false")
        SETTINGS.setValue("snapshot_apis", "true" if self.api_check.isChecked() else "false")
        SETTINGS.setValue("zip", "true" if self.zip_check.isChecked() else "false")

    # ---------------- 交互 ---------------- #
    def _paste_url(self) -> None:
        text = QApplication.clipboard().text().strip()
        if text:
            self.url_edit.setText(text.splitlines()[0].strip())
        else:
            self._append_log("剪贴板中没有内容。", "WARN")

    def _browse_output(self) -> None:
        start = self.out_edit.text().strip() or str(Path.home())
        path = QFileDialog.getExistingDirectory(self, "选择输出目录", start)
        if path:
            self.out_edit.setText(path)

    def _default_output(self) -> Path:
        custom = self.out_edit.text().strip()
        if custom:
            return Path(custom).expanduser().resolve()
        # macOS 默认写到用户文稿目录，避免只读的 App Bundle 目录
        return Path.home() / "Documents" / "Levi Extract" / "output"

    def _open_output(self) -> None:
        path = self._default_output()
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _start(self) -> None:
        url = self.url_edit.text().strip()
        if not url:
            QMessageBox.warning(self, "提示", "请先填写接口 JSON 地址。")
            return
        if not (url.lower().startswith(("http://", "https://", "file://"))):
            QMessageBox.warning(self, "提示", "地址需要以 http://、https:// 或 file:// 开头。")
            return

        self._save_settings()
        self.cancel_event = threading.Event()
        output = self._default_output()
        output.mkdir(parents=True, exist_ok=True)

        options = {
            "timeout": self.timeout_spin.value(),
            "workers": self.workers_spin.value(),
            "max_size_mb": self.size_spin.value(),
            "user_agent": DEFAULT_UA,
            "rewrite_paths": self.rewrite_check.isChecked(),
            "make_zip": self.zip_check.isChecked(),
            "snapshot_apis": self.api_check.isChecked(),
        }

        self.thread = QThread(self)
        self.worker = ExtractWorker(url, output, options, self.cancel_event)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.log_sig.connect(self._append_log)
        self.worker.progress_sig.connect(self._on_progress)
        self.worker.done_sig.connect(self._on_done)
        self.worker.done_sig.connect(self.thread.quit)
        self.thread.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)

        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.progress.setValue(0)
        self.status_label.setText("正在提取…")
        self._append_log(f"开始提取：{url}", "INFO")
        self.thread.start()

    def _stop(self) -> None:
        self.cancel_event.set()
        self.stop_btn.setEnabled(False)
        self._append_log("已请求停止，正在等待当前任务结束…", "WARN")

    def _on_progress(self, done: int, total: int, message: str) -> None:
        if total:
            self.progress.setValue(int(done * 100 / total))
        self.status_label.setText(message)

    def _on_done(self, result) -> None:
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress.setValue(100 if result.success else 0)
        self.last_result = result
        self.status_label.setText(result.message)
        self._append_log(result.message, "OK" if result.success else "ERROR")
        if result.success:
            folder = str(result.package_dir) if result.package_dir else str(self._default_output())
            box = QMessageBox(self)
            box.setWindowTitle("提取完成")
            box.setIcon(QMessageBox.Information)
            box.setText(f"{result.message}\n\n本地包目录：\n{folder}")
            open_btn = box.addButton("打开输出目录", QMessageBox.AcceptRole)
            box.addButton("关闭", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is open_btn:
                self._open_output()

    def _append_log(self, message: str, level: str = "INFO") -> None:
        colors = {
            "INFO": "#6e6e73",
            "OK": "#248a3d",
            "WARN": "#b25000",
            "ERROR": "#d70015",
        }
        if self._is_dark_mode():
            colors = {
                "INFO": "#98989d",
                "OK": "#32d74b",
                "WARN": "#ff9f0a",
                "ERROR": "#ff453a",
            }
        color = colors.get(level, "#6e6e73")
        prefix = {"INFO": "·", "OK": "✔", "WARN": "!", "ERROR": "✘"}.get(level, "·")
        self.log_edit.append(f'<span style="color:{color}">[{prefix}] {self._escape(message)}</span>')
        self.log_edit.moveCursor(QTextCursor.End)

    @staticmethod
    def _escape(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# --------------------------------------------------------------------------- #
def resource_path(rel: str) -> str:
    """兼容 PyInstaller 打包后的资源路径。"""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return str(Path(base) / rel)
    return str(Path(__file__).resolve().parent / rel)


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName("LeviExtract")

    # macOS 原生字体
    app.setFont(QFont(".AppleSystemUIFont", 13))

    # 设置 Dock 图标
    if sys.platform == "darwin":
        icns = resource_path("LeviExtract.icns")
        if Path(icns).exists():
            app.setWindowIcon(QIcon(icns))

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
