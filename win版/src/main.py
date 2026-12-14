# -*- coding: utf-8 -*-
"""
Levi Extract - TVBox 接口本地包提取器
图形界面入口。
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QThread, Signal, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QPalette, QColor, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QProgressBar, QPushButton, QSpinBox, QTextEdit, QVBoxLayout, QWidget,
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
        self.setWindowTitle(f"{APP_NAME}  ·  TVBox 接口本地包提取器  v{APP_VERSION}")
        self.resize(920, 720)
        self.setMinimumSize(780, 620)

        self.cancel_event = threading.Event()
        self.thread: QThread | None = None
        self.worker: ExtractWorker | None = None
        self.last_result = None

        self._build_ui()
        self._apply_light_theme()
        self._load_settings()

    # ---------------- UI ---------------- #
    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 16, 20, 18)
        layout.setSpacing(14)

        # 标题
        title = QLabel("Levi Extract")
        title.setObjectName("title")
        sub = QLabel("填入 TVBox 接口 JSON 地址，一键提取该配置引用的全部本地包文件")
        sub.setObjectName("subtitle")
        layout.addWidget(title)
        layout.addWidget(sub)

        # 输入区
        group = QGroupBox("提取设置")
        form = QFormLayout(group)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("例如：https://example.com/tvbox/config.json")
        self.url_edit.setMinimumHeight(34)
        form.addRow("接口地址：", self.url_edit)

        url_buttons = QHBoxLayout()
        paste_btn = QPushButton("从剪贴板粘贴")
        paste_btn.clicked.connect(self._paste_url)
        example_btn = QPushButton("填入示例")
        example_btn.clicked.connect(lambda: self.url_edit.setText("https://example.com/tvbox/config.json"))
        url_buttons.addWidget(paste_btn)
        url_buttons.addWidget(example_btn)
        url_buttons.addStretch(1)
        form.addRow("", url_buttons)

        out_layout = QHBoxLayout()
        self.out_edit = QLineEdit()
        self.out_edit.setPlaceholderText("留空则保存到软件所在目录下的 output 文件夹")
        self.out_edit.setMinimumHeight(34)
        browse_btn = QPushButton("浏览…")
        browse_btn.clicked.connect(self._browse_output)
        out_layout.addWidget(self.out_edit, 1)
        out_layout.addWidget(browse_btn)
        form.addRow("输出目录：", out_layout)

        # 参数行
        param_row = QHBoxLayout()
        param_row.addWidget(QLabel("超时(秒)"))
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(5, 120)
        self.timeout_spin.setValue(20)
        self.timeout_spin.setFixedWidth(80)
        param_row.addWidget(self.timeout_spin)
        param_row.addSpacing(18)
        param_row.addWidget(QLabel("并发数"))
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(1, 32)
        self.workers_spin.setValue(8)
        self.workers_spin.setFixedWidth(80)
        param_row.addWidget(self.workers_spin)
        param_row.addSpacing(18)
        param_row.addWidget(QLabel("单文件上限(MB)"))
        self.size_spin = QSpinBox()
        self.size_spin.setRange(10, 2048)
        self.size_spin.setValue(200)
        self.size_spin.setFixedWidth(90)
        param_row.addWidget(self.size_spin)
        param_row.addStretch(1)
        form.addRow("下载参数：", param_row)

        self.rewrite_check = QCheckBox("把配置中的远程地址重写为本地相对路径（推荐）")
        self.rewrite_check.setChecked(True)
        self.api_check = QCheckBox("为每个站点接口保存 JSON 快照（推荐，无此文件接口不可用）")
        self.api_check.setChecked(True)
        self.zip_check = QCheckBox("提取完成后打包为 ZIP")
        self.zip_check.setChecked(True)
        form.addRow("选项：", self.rewrite_check)
        form.addRow("", self.api_check)
        form.addRow("", self.zip_check)

        layout.addWidget(group)

        # 操作按钮
        btn_row = QHBoxLayout()
        self.start_btn = QPushButton("开始提取")
        self.start_btn.setObjectName("primary")
        self.start_btn.setMinimumHeight(40)
        self.start_btn.clicked.connect(self._start)

        self.stop_btn = QPushButton("停止")
        self.stop_btn.setMinimumHeight(40)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop)

        self.open_btn = QPushButton("打开输出目录")
        self.open_btn.setMinimumHeight(40)
        self.open_btn.clicked.connect(self._open_output)

        clear_btn = QPushButton("清空日志")
        clear_btn.setMinimumHeight(40)
        clear_btn.clicked.connect(lambda: self.log_edit.clear())

        btn_row.addWidget(self.start_btn, 2)
        btn_row.addWidget(self.stop_btn, 1)
        btn_row.addWidget(self.open_btn, 1)
        btn_row.addWidget(clear_btn, 1)
        layout.addLayout(btn_row)

        # 进度
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.status_label = QLabel("就绪")
        self.status_label.setObjectName("status")
        layout.addWidget(self.progress)
        layout.addWidget(self.status_label)

        # 日志
        log_group = QGroupBox("运行日志")
        log_box = QVBoxLayout(log_group)
        self.log_edit = QTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setLineWrapMode(QTextEdit.NoWrap)
        self.log_edit.setFont(QFont("Consolas", 9))
        log_box.addWidget(self.log_edit)
        layout.addWidget(log_group, 1)

        self._append_log("Levi Extract 已就绪。粘贴接口地址后点击「开始提取」。", "INFO")

    def _apply_light_theme(self) -> None:
        palette = QPalette()
        palette.setColor(QPalette.Window, QColor("#f4f6fa"))
        palette.setColor(QPalette.WindowText, QColor("#1f2937"))
        palette.setColor(QPalette.Base, QColor("#ffffff"))
        palette.setColor(QPalette.AlternateBase, QColor("#f8fafc"))
        palette.setColor(QPalette.Text, QColor("#1f2937"))
        palette.setColor(QPalette.Button, QColor("#ffffff"))
        palette.setColor(QPalette.ButtonText, QColor("#1f2937"))
        self.setPalette(palette)

        self.setStyleSheet("""
            QMainWindow { background: #f4f6fa; }
            QLabel#title { font-size: 26px; font-weight: 700; color: #1d4ed8; }
            QLabel#subtitle { font-size: 12px; color: #6b7280; margin-bottom: 4px; }
            QLabel#status { color: #4b5563; font-size: 12px; }
            QGroupBox {
                background: #ffffff;
                border: 1px solid #e5e7eb;
                border-radius: 10px;
                margin-top: 12px;
                padding-top: 18px;
                font-weight: 600;
                color: #374151;
            }
            QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 4px; }
            QLineEdit, QSpinBox {
                background: #ffffff;
                border: 1px solid #d1d5db;
                border-radius: 6px;
                padding: 6px 10px;
                color: #1f2937;
                selection-background-color: #93c5fd;
            }
            QLineEdit:focus, QSpinBox:focus { border: 1px solid #3b82f6; }
            QPushButton {
                background: #ffffff;
                border: 1px solid #d1d5db;
                border-radius: 6px;
                padding: 8px 12px;
                color: #374151;
            }
            QPushButton:hover { background: #f3f4f6; border-color: #9ca3af; }
            QPushButton:disabled { color: #9ca3af; background: #f9fafb; }
            QPushButton#primary {
                background: #2563eb; color: #ffffff; border: 1px solid #2563eb;
                font-weight: 700; font-size: 14px;
            }
            QPushButton#primary:hover { background: #1d4ed8; }
            QPushButton#primary:disabled { background: #93c5fd; border-color: #93c5fd; }
            QProgressBar {
                border: 1px solid #e5e7eb; border-radius: 6px;
                background: #ffffff; height: 18px; text-align: center;
            }
            QProgressBar::chunk { background: #3b82f6; border-radius: 5px; }
            QTextEdit {
                background: #ffffff; border: 1px solid #e5e7eb;
                border-radius: 8px; padding: 8px; color: #1f2937;
            }
            QCheckBox { color: #374151; spacing: 8px; }
        """)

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
        start = self.out_edit.text().strip() or str(Path.cwd())
        path = QFileDialog.getExistingDirectory(self, "选择输出目录", start)
        if path:
            self.out_edit.setText(path)

    def _default_output(self) -> Path:
        custom = self.out_edit.text().strip()
        if custom:
            return Path(custom).expanduser().resolve()
        # macOS App Bundle 位于只读目录，默认写到用户文稿目录
        if sys.platform == "darwin":
            return Path.home() / "Documents" / "Levi Extract" / "output"
        env_dir = os.environ.get("LEVI_OUTPUT_DIR")
        if env_dir:
            return Path(env_dir).expanduser().resolve()
        # Windows exe 运行时 sys.executable 指向 exe；源码运行时指向 python.exe
        base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
        return base / "output"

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
            "INFO": "#374151",
            "OK": "#15803d",
            "WARN": "#b45309",
            "ERROR": "#dc2626",
        }
        color = colors.get(level, "#374151")
        prefix = {"INFO": "·", "OK": "✔", "WARN": "!", "ERROR": "✘"}.get(level, "·")
        self.log_edit.append(f'<span style="color:{color}">[{prefix}] {self._escape(message)}</span>')
        self.log_edit.moveCursor(QTextCursor.End)

    @staticmethod
    def _escape(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# --------------------------------------------------------------------------- #
def main() -> None:
    # Qt6 默认启用高 DPI 缩放，无需设置已废弃的 AA_EnableHighDpiScaling
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setFont(QFont("Microsoft YaHei UI", 10))
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
