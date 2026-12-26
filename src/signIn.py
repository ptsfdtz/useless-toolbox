from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QWidget, QLabel, QLineEdit, QPushButton, QVBoxLayout, QFileDialog

from roster import Attendance
from ui import launch


class SignInApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("现场签到")
        self.resize(480, 260)
        self.session = None
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("请输入姓名")
        choose = QPushButton("选择 XLSX 名单")
        self.sign_button = QPushButton("签到")
        self.path_label = QLabel("首次签到时会在原目录创建副本，原名单保留。")
        self.result = QLabel()
        for label in [self.path_label, self.result]:
            label.setWordWrap(True)
            label.setTextFormat(Qt.PlainText)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout = QVBoxLayout(self)
        for w in [choose, self.path_label, self.name_input, self.sign_button, self.result]:
            layout.addWidget(w)
        choose.clicked.connect(self.choose)
        self.name_input.returnPressed.connect(self.perform_sign_in)
        self.sign_button.clicked.connect(self.perform_sign_in)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择名单", "", "名单 (*.xlsx)")
        if path:
            self.session = None
            self.path_label.clear()
            try:
                self.session = Attendance(path)
                self.path_label.setText("输入名单 · " + path)
                self.result.clear()
                self.name_input.setFocus()
            except Exception as exc:
                self.result.setText(str(exc))

    def perform_sign_in(self):
        if self.session is None:
            self.result.setText("请先选择名单。")
            return
        try:
            self.result.setText(self.session.sign(self.name_input.text()))
            if self.session.output:
                self.path_label.setText(f"当前签到副本 · {self.session.output}")
            self.name_input.clear()
            self.name_input.setFocus()
        except Exception as exc:
            self.result.setText(str(exc))


def main():
    return launch(SignInApp)


if __name__ == "__main__":
    main()
