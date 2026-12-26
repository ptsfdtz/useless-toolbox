from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QWidget, QGridLayout, QPushButton

from classification import PhotoOrganizer
from drawing import DrawingApp
from eveToPdf import ConverterApp
from jpgToPdf import ImageToPDFConverter
from sendMessage import EmailSenderApp
from signIn import SignInApp
from ui import launch

TOOLS = [
    ("图片分类", PhotoOrganizer), ("图片转 PDF", ImageToPDFConverter),
    ("办公文档转 PDF", ConverterApp), ("随机抽签", DrawingApp),
    ("现场签到", SignInApp), ("邮件发送", EmailSenderApp)
]


class ToolBox(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("秃子的工具箱")
        self.resize(530, 260)
        self.windows = {}
        grid = QGridLayout(self)
        for index, (label, tool) in enumerate(TOOLS):
            button = QPushButton(label)
            button.setMinimumHeight(66)
            button.clicked.connect(lambda checked, cls=tool: self.open_tool(cls))
            grid.addWidget(button, index // 2, index % 2)

    def open_tool(self, cls):
        if cls not in self.windows:
            window = cls()
            window.setAttribute(Qt.WA_DeleteOnClose)
            window.destroyed.connect(lambda: self.windows.pop(cls, None))
            self.windows[cls] = window
        window = self.windows[cls]
        window.showNormal()
        window.raise_()
        window.activateWindow()


if __name__ == "__main__":
    launch(ToolBox)
