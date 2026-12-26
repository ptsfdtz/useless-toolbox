import random

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QWidget, QLabel, QPushButton, QVBoxLayout, QFileDialog

from roster import roster
from ui import launch


class DrawingApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("随机抽签")
        self.resize(460, 230)
        self.names = []
        self.label = QLabel("请先选择包含「姓名」列的 XLSX 名单。")
        self.label.setTextFormat(Qt.PlainText)
        self.label.setWordWrap(True)
        choose = QPushButton("选择名单")
        self.draw_button = QPushButton("随机抽取一名")
        self.draw_button.setEnabled(False)
        choose.clicked.connect(self.choose_file)
        self.draw_button.clicked.connect(self.draw)
        layout = QVBoxLayout(self)
        for control in [choose, self.label, self.draw_button]:
            layout.addWidget(control)

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择名单", "", "名单 (*.xlsx)")
        if not path:
            return
        self.names = []
        try:
            self.names = roster(path, ["姓名"])
            self.label.setText(f"名单共 {len(self.names)} 行。每行一票，每次独立抽取。")
        except Exception as exc:
            self.label.setText(str(exc))
        self.draw_button.setEnabled(bool(self.names))

    def draw(self):
        if self.names:
            number, (name,) = random.choice(self.names)
            self.label.setText(f"抽中第 {number} 行 · {name}")


def main():
    return launch(DrawingApp)


if __name__ == "__main__":
    main()
