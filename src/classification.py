from PyQt5.QtWidgets import QLabel

from organizer import organize
from ui import TaskWindow, launch


class PhotoOrganizer(TaskWindow):
    def __init__(self):
        super().__init__("图片分类", "开始复制")
        self.fields.addWidget(QLabel("按拍摄日期复制 JPEG 和 RAW 文件。保留原件，重名自动编号。"))
        self.source = self.folder_input("输入目录")
        self.destination = self.folder_input("输出目录")
        self.start_button.clicked.connect(self.organizePhotos)

    def organizePhotos(self):
        source, dest = self.source.text(), self.destination.text()
        self.start_task(lambda progress: organize(source, dest, progress))


def main():
    return launch(PhotoOrganizer)


if __name__ == "__main__":
    main()
