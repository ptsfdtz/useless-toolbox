import sys
from contextlib import closing

import openpyxl
from PyQt5.QtWidgets import QLabel
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

from fileops import access_path, check_path, folder, is_link, save_new
from ui import TaskWindow, launch


def wrapped(value, width, font, size):
    line, used = "", 0
    for char in str(value if value is not None else "").replace("\r", ""):
        advance = pdfmetrics.stringWidth(char, font, size)
        if char == "\n" or used + advance > width:
            yield line
            line, used = "", 0
            if char == "\n":
                continue
        line += char
        used += advance
    yield line


def spreadsheet_pdf(source, output):
    """Export visible cells as paginated data tables, not a native print preview."""
    font = "STSong-Light"
    pdfmetrics.registerFont(UnicodeCIDFont(font))
    width, height = landscape(A4)
    pdf = canvas.Canvas(str(output), pagesize=(width, height), pageCompression=1)
    margin, gap = 32, 16
    pages = 0
    with closing(openpyxl.load_workbook(source, read_only=True)) as book:
        for sheet in book.worksheets:
            if sheet.sheet_state != "visible":
                continue
            # Make a second horizontal band instead of clipping very wide sheets.
            total = sheet.max_column or 1
            for start in range(1, total + 1, 7):
                end = min(total, start + 6)
                cell_width = (width - margin * 2) / (end - start + 1)
                y = 0
                for row in sheet.iter_rows(min_col=start, max_col=end, values_only=True):
                    cols = [list(wrapped(value, cell_width - 10, font, 10)) for value in row]
                    for line in range(max(map(len, cols), default=1)):
                        if y < margin + gap:
                            if pages:
                                pdf.showPage()
                            pages += 1
                            pdf.setFont(font, 13)
                            pdf.drawString(margin, height - margin, f"{sheet.title}    第 {start}–{end} 列")
                            pdf.drawRightString(width - margin, height - margin, f"第 {pages} 页")
                            pdf.setFont(font, 10)
                            pdf.setStrokeColorRGB(0.74, 0.78, 0.82)
                            y = height - margin - 16
                        for index, text in enumerate(cols):
                            x = margin + index * cell_width
                            pdf.rect(x, y - gap, cell_width, gap)
                            if line < len(text):
                                pdf.drawString(x + 5, y - 12, text[line])
                        y -= gap
    if not pages:
        raise ValueError("没有可导出的工作表。")
    pdf.save()


def word_pdf(source, output):
    import docx2pdf
    if sys.platform not in {"win32", "darwin"}:
        raise RuntimeError("DOCX 导出需要 Windows 或 macOS 和 Microsoft Word。")
    if source.suffix.lower() != ".docx" or output.suffix != ".pdf":
        raise ValueError("仅支持从 DOCX 转换为 PDF。")
    if sys.platform == "win32":
        import pythoncom
        pythoncom.CoInitialize()
    try:
        if source.suffix == ".docx":
            docx2pdf.convert(str(source), str(output), keep_active=True)
        else:
            # docx2pdf 0.1.8 asserts a lowercase extension after resolving the path.
            # Use its single-file backend with the original, case-preserving name.
            convert = docx2pdf.windows if sys.platform == "win32" else docx2pdf.macos
            convert({"batch": False, "input": str(source), "output": str(output)}, keep_active=True)
    finally:
        if sys.platform == "win32":
            pythoncom.CoUninitialize()


def convert_documents(source, destination, progress=lambda _: None):
    src, dest = folder(source), folder(destination)
    output_folder = dest.stat()
    converters = {".xlsx": spreadsheet_pdf, ".docx": word_pdf}
    files = sorted((p, p.stat()) for p in map(access_path, src.iterdir()) if p.suffix.lower() in converters
                   and not p.name.startswith("~$") and not is_link(p) and p.is_file())
    if not files:
        raise ValueError("没有找到 XLSX 或 DOCX 文件。")
    errors = []
    for i, (path, original) in enumerate(files, 1):
        try:
            check_path(dest, output_folder)
            check_path(path, original)

            def render(tmp):
                converters[path.suffix.lower()](path, tmp)
                check_path(path, original)
                check_path(dest, output_folder)
                with tmp.open("rb") as stream:
                    if stream.read(5) != b"%PDF-":
                        raise ValueError("转换未生成 PDF。")
            save_new(dest / (path.stem + ".pdf"), render)
        except Exception as exc:
            errors.append(f"{path.name} · {exc}")
        progress(i * 100 // len(files))
    result = f"已生成 {len(files) - len(errors)} 份 PDF，失败 {len(errors)} 份。"
    return "\n".join([result, str(dest)] + errors[:4])


class ConverterApp(TaskWindow):
    def __init__(self):
        super().__init__("办公文档转 PDF", "开始转换")
        label = QLabel("XLSX 按数据表分页，显示公式文本，不保留图表和原样式。DOCX 需要安装 Microsoft Word。")
        label.setWordWrap(True)
        self.fields.addWidget(label)
        self.source = self.folder_input("文档目录")
        self.destination = self.folder_input("输出目录")
        self.start_button.clicked.connect(self.convert_files)

    def convert_files(self):
        source, dest = self.source.text(), self.destination.text()
        self.start_task(lambda progress: convert_documents(source, dest, progress))


def main():
    return launch(ConverterApp)


if __name__ == "__main__":
    main()
