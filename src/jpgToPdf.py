from PIL import Image, ImageOps
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from PyQt5.QtWidgets import QLabel

from fileops import access_path, check_path, folder, is_link, save_new
from ui import TaskWindow, launch


def image_pdf(source, destination, progress=lambda _: None):
    src, dest = folder(source), folder(destination)
    output_folder = dest.stat()
    photos = sorted(((p, p.stat()) for p in map(access_path, src.iterdir())
                     if p.suffix.lower() in {".jpg", ".jpeg", ".png"}
                     and not is_link(p) and p.is_file()), key=lambda item: item[0].name.casefold())
    if not photos:
        raise ValueError("没有找到 JPG、JPEG 或 PNG 文件。")

    def render(tmp):
        doc = canvas.Canvas(str(tmp), pageCompression=1)
        for i, (path, original) in enumerate(photos, 1):
            check_path(path, original)
            with Image.open(path) as raw, ImageOps.exif_transpose(raw) as photo:
                width, height = photo.size
                scale = min(1.0, 14400 / max(width, height))
                width, height = width * scale, height * scale
                doc.setPageSize((width, height))
                doc.drawImage(ImageReader(photo), 0, 0, width, height, mask="auto")
                doc.showPage()
            check_path(path, original)
            progress(i * 100 // len(photos))
        check_path(dest, output_folder)
        doc.save()

    result, _ = save_new(dest / "output.pdf", render)
    return result


class ImageToPDFConverter(TaskWindow):
    def __init__(self):
        super().__init__("图片转 PDF", "转换为 PDF")
        self.fields.addWidget(QLabel("按文件名排序，一张图片一页。同名文件自动编号。"))
        self.source = self.folder_input("图片目录")
        self.destination = self.folder_input("输出目录")
        self.start_button.clicked.connect(self.convert_to_pdf)

    def convert_to_pdf(self):
        source, dest = self.source.text(), self.destination.text()
        self.start_task(lambda progress: "已生成 " + str(image_pdf(source, dest, progress)))


def main():
    return launch(ImageToPDFConverter)


if __name__ == "__main__":
    main()
