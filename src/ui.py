"""Small, shared Qt helpers. UI updates always run on the Qt event loop."""
import sys
from pathlib import Path

import PyQt5
from PyQt5.QtCore import QCoreApplication, QThread, Qt, pyqtSignal, pyqtSlot
from PyQt5.QtWidgets import (
    QApplication, QWidget, QPushButton, QLabel, QVBoxLayout,
    QHBoxLayout, QLineEdit, QFileDialog, QProgressBar
)


# Some Windows wheels resolve Qt's default plugin directory relative to the
# current working directory. Prefer the platform plugins in the installed wheel.
_platforms = Path(PyQt5.__file__).parent / "Qt5" / "plugins"
if (_platforms / "platforms").is_dir():
    QCoreApplication.addLibraryPath(str(_platforms))


def launch(widget):
    app = QApplication.instance() or QApplication(sys.argv)
    window = widget()
    window.show()
    return app.exec_()


class Task(QThread):
    progress = pyqtSignal(int)
    result = pyqtSignal(str)

    def __init__(self, work, parent):
        super().__init__(parent)
        self.work = work

    def run(self):
        try:
            self.result.emit(str(self.work(self.progress.emit)))
        except Exception as exc:
            self.result.emit(f"未完成 · {exc}")
        finally:
            self.work = None


class TaskWindow(QWidget):
    def __init__(self, title, action):
        super().__init__()
        self.setWindowTitle(title)
        self.resize(520, 260)
        self.worker = None
        self.form = QWidget()
        self.fields = QVBoxLayout(self.form)
        self.fields.setContentsMargins(0, 0, 0, 0)
        self.start_button = QPushButton(action)
        self.progress_bar = QProgressBar()
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.message.setWordWrap(True)
        layout = QVBoxLayout(self)
        for w in [self.form, self.start_button, self.progress_bar, self.message]:
            layout.addWidget(w)

    def folder_input(self, label):
        row = QHBoxLayout()
        path = QLineEdit()
        path.setPlaceholderText(label)
        select = QPushButton("浏览…")

        def choose():
            selected = QFileDialog.getExistingDirectory(self, label, path.text())
            if selected:
                path.setText(selected)

        select.clicked.connect(choose)
        row.addWidget(QLabel(label))
        row.addWidget(path)
        row.addWidget(select)
        self.fields.addLayout(row)
        return path

    def start_task(self, work):
        if self.worker is not None:
            return
        self.form.setDisabled(True)
        self.start_button.setDisabled(True)
        self.message.setText("正在处理…")
        self.progress_bar.setValue(0)
        self.worker = Task(work, self)
        self.worker.progress.connect(self.progress_bar.setValue)
        self.worker.result.connect(self.message.setText)
        self.worker.finished.connect(self._finished)
        self.worker.start()

    @pyqtSlot()
    def _finished(self):
        self.worker.deleteLater()
        self.worker = None
        self.form.setEnabled(True)
        self.start_button.setEnabled(True)

    def closeEvent(self, event):
        if self.worker is not None:
            event.ignore()
            self.message.setText("请等待当前任务完成后关闭此窗口。")
        else:
            event.accept()
