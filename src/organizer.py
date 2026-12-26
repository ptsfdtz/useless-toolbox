"""Copy JPEG and RAW originals into dated folders without modifying the source."""
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from fileops import access_path, check_path, existing_copy, folder, is_link, same_content, save_new

JPEG = {".jpg", ".jpeg"}
RAW = {".raw", ".cr2", ".cr3", ".nef", ".arw", ".dng", ".raf", ".rw2", ".orf", ".pef", ".srw"}


def taken_date(path):
    import exifread
    try:
        with path.open("rb") as src:
            tags = exifread.process_file(src, details=False, stop_tag="DateTimeOriginal")
        stamp = str(tags.get("EXIF DateTimeOriginal", "")).strip()
        return datetime.strptime(stamp, "%Y:%m:%d %H:%M:%S").date().isoformat()
    except OSError:
        raise
    except Exception:
        # Missing, malformed or unsupported EXIF must not discard the original.
        return "未注明日期"


@dataclass
class Summary:
    copied: int = 0
    duplicates: int = 0
    skipped: int = 0
    errors: list = field(default_factory=list)

    def __str__(self):
        summary = (f"已复制 {self.copied}，已存在 {self.duplicates}，"
                   f"跳过 {self.skipped}，失败 {len(self.errors)}。原件保留。")
        return "\n".join([summary] + self.errors[:4])


def output_dir(root, *parts):
    if is_link(root) or root.resolve(strict=True) != root:
        raise ValueError("输出目录已被替换。")
    current = root
    for part in parts:
        current /= part
        current.mkdir(exist_ok=True)
        if is_link(current) or current.resolve().parent != current.parent or not current.is_dir():
            raise ValueError("输出路径包含链接或不是文件夹。")
    return current


def _root(value):
    # Compare both Windows roots in the same namespace.
    return access_path(folder(value), extended=True)


def _numbered_copies(directory):
    # Index existing numbered names once per date. A missing (2) does not
    # mean a previous copy named (3) has disappeared.
    copies = {}
    for entry in directory.iterdir():
        match = re.fullmatch(r"(.+) \(([1-9][0-9]{0,4})\)", entry.stem)
        if match and 2 <= int(match[2]) <= 10000:
            name = entry.with_name(match[1] + entry.suffix)
            copies.setdefault(name, []).append(entry)
    return copies


def organize(source, destination, progress=lambda _: None):
    src, dst = _root(source), _root(destination)
    if src == dst or src in dst.parents or dst in src.parents:
        raise ValueError("输入与输出目录不能相同或互相包含。")
    output_folder = dst.stat()
    report = Summary()
    files = []
    numbered = {}
    for base, dirs, names in os.walk(src, topdown=True, onerror=lambda exc: report.errors.append(str(exc))):
        clean = []
        for name in sorted(dirs + names):
            path = Path(base) / name
            try:
                if is_link(path):
                    report.skipped += 1
                elif path.is_dir():
                    clean.append(name)
                elif path.is_file() and path.suffix.lower() in JPEG | RAW:
                    files.append((path, path.stat()))
                else:
                    report.skipped += 1
            except OSError as exc:
                report.errors.append(str(exc))
        dirs[:] = clean

    for i, (path, original) in enumerate(files, 1):
        try:
            if is_link(path) or src not in path.resolve().parents:
                raise ValueError("源文件已被替换。")
            check_path(path, original)
            category = "JPEG" if path.suffix.lower() in JPEG else "raw"
            date = taken_date(path)
            check_path(dst, output_folder)
            dest = output_dir(dst, category, date) / path.name

            def copy(tmp):
                shutil.copy2(path, tmp)
                if not same_content(path, tmp):
                    raise OSError("复制期间原件发生变化或副本校验失败，请重试。")
                check_path(path, original)

            if os.path.lexists(dest) and dest.parent not in numbered:
                numbered[dest.parent] = _numbered_copies(dest.parent)
            candidates = numbered.get(dest.parent, {}).get(dest, ())
            if os.path.lexists(dest) and any(existing_copy(path, p) for p in (dest, *candidates)):
                check_path(path, original)
                created = False
            else:
                _, created = save_new(dest, copy, deduplicate=True)
            if created:
                report.copied += 1
            else:
                report.duplicates += 1
        except (OSError, ValueError) as exc:
            report.errors.append(f"{path.name} · {exc}")
        progress(i * 100 // len(files))
    if not files:
        progress(100)
    return report
