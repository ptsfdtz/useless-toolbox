import os
import re
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

from fileops import is_link, save_new, version


def text(value):
    return "" if value is None else str(value).strip()


def headers(sheet, required):
    labels = [text(val) for val in next(sheet.iter_rows(max_row=1, values_only=True), ())]
    for label in required:
        if labels.count(label) != 1:
            raise ValueError(f"表头需要且只能有一个「{label}」列。")
    return labels


def roster(path, required):
    if not path:
        raise ValueError("请选择名单文件。")
    found = []
    with closing(load_workbook(path, read_only=True, data_only=True)) as book:
        sheet = book.active
        labels = headers(sheet, required)
        columns = [labels.index(field) for field in required]
        for number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
            if not any(text(cell) for cell in row):
                continue
            values = tuple(text(row[index]) for index in columns)
            if not all(values):
                raise ValueError(f"第 {number} 行缺少必填项。")
            found.append((number, values))
    if not found:
        raise ValueError("名单为空。")
    return found


def addresses(path):
    recipients = []
    seen = set()
    for number, (name, email) in roster(path, ["姓名", "邮箱"]):
        if not valid_address(email) or not name.isprintable():
            raise ValueError(f"第 {number} 行姓名或邮箱无效。")
        if email.casefold() in seen:
            raise ValueError(f"第 {number} 行邮箱重复。请检查名单。")
        seen.add(email.casefold())
        recipients.append((name, email))
    return recipients


def valid_address(email):
    if not email.isascii() or len(email) > 254 or email.count("@") != 1:
        return False
    local, domain = email.split("@")
    if not (0 < len(local) <= 64) or local.startswith(".") or local.endswith(".") or ".." in local:
        return False
    if not re.fullmatch(r"[a-zA-Z0-9.!#$%&'*+/=?^_{}|~-]+", local):
        return False
    labels = domain.split(".")
    return len(labels) > 1 and all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", part)
                                   for part in labels)


class Attendance:
    """Sign into an independent copy and stop on concurrent edits."""
    def __init__(self, path):
        self.original = Path(path).resolve(strict=True)
        self.output = None
        self.saved = version(self.original)

    def sign(self, value):
        name = text(value)
        if not name:
            raise ValueError("请输入姓名。")
        path = self.output or self.original
        if is_link(path) or version(path) != self.saved:
            raise ValueError("名单已被其他程序修改，请重新选择文件。")
        with closing(load_workbook(path)) as book:
            sheet = book.active
            labels = headers(sheet, ["姓名"])
            column = labels.index("姓名") + 1
            matches = [cell.row for (cell,) in sheet.iter_rows(min_row=2, min_col=column, max_col=column)
                       if text(cell.value) == name]
            if not matches:
                raise ValueError("名单中没有该姓名。")
            if len(matches) > 1:
                raise ValueError("存在同名记录，请先在名单中区分。")
            if labels.count("签到状态") > 1:
                raise ValueError("存在多个签到状态列。")
            if "签到状态" not in labels:
                sheet.cell(1, len(labels) + 1, "签到状态")
                labels.append("签到状态")
            cell = sheet.cell(matches[0], labels.index("签到状态") + 1)
            if cell.value == "已签到":
                return f"{name} 已经签到，无需重复操作。"
            if text(cell.value) not in {"", "未签到"}:
                raise ValueError("原有状态不为空，请先核对。")
            cell.value = "已签到"
            if self.output is None:
                target = path.with_name(path.stem + "-签到.xlsx")
                self.output, _ = save_new(target, book.save)
            else:
                with TemporaryDirectory(dir=path.parent, prefix=".toolbox-") as stage:
                    tmp = Path(stage) / "updated.xlsx"
                    book.save(tmp)
                    if is_link(path) or version(path) != self.saved:
                        raise ValueError("名单已被其他程序修改，请重新选择文件。")
                    os.replace(tmp, path)
            self.saved = version(self.output)
        return f"{name} 已签到。"
