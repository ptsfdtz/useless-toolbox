"""File operations shared by the desktop tools. Never replace unrelated output."""
import errno
import os
import shutil
import stat
from pathlib import Path
from tempfile import mkdtemp


def is_link(path):
    attrs = getattr(path.lstat(), "st_file_attributes", 0)
    return path.is_symlink() or bool(attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def access_path(path, *, extended=False):
    """Use the Windows long-path form for long names and private staging folders."""
    if os.name != "nt" or str(path).startswith("\\\\?\\"):
        return path
    text = os.path.abspath(path)
    if not extended and len(text.encode("utf-16-le")) < 248 * 2:
        return path
    return Path("\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text)


def folder(value):
    if not value or not str(value).strip():
        raise ValueError("请先选择文件夹。")
    path = access_path(Path(value)).resolve(strict=True)
    if not path.is_dir():
        raise ValueError("需要选择文件夹。")
    return path


def check_path(path, original):
    """Do not continue in a different folder or consume a replacement input."""
    current = path.lstat()
    if not os.path.samestat(original, current) or (
            stat.S_ISREG(original.st_mode)
            and (original.st_size, original.st_mtime_ns) != (current.st_size, current.st_mtime_ns)):
        raise ValueError("处理期间文件或目录已变化，请重新选择。")


def version(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def same_content(a, b):
    if a.stat().st_size != b.stat().st_size:
        return False
    with a.open("rb") as left, b.open("rb") as right:
        while True:
            chunk = left.read(1024 * 1024)
            if chunk != right.read(1024 * 1024):
                return False
            if not chunk:
                return True


def existing_copy(source, candidate):
    return (os.path.lexists(candidate) and not is_link(candidate) and candidate.is_file()
            and same_content(source, candidate))


def _publish(staged, dest):
    """Both paths are on the same volume. On Windows rename refuses to replace."""
    if os.name == "nt":
        os.rename(staged, dest)
        return
    try:
        os.link(staged, dest)
    except FileExistsError:
        raise
    except OSError:
        # Some removable drives do not support hard links.
        with dest.open("xb") as out:
            try:
                with staged.open("rb") as src:
                    shutil.copyfileobj(src, out)
                out.flush()
            except BaseException:
                identity = os.fstat(out.fileno())
                if os.path.samestat(identity, dest.lstat()):
                    dest.unlink()
                raise


def _clean_stage(stage, original, tmp):
    # A moved or replaced directory may now belong to somebody else.
    try:
        check_path(stage, original)
    except (OSError, ValueError):
        return
    try:
        tmp.unlink(missing_ok=True)
    except PermissionError:
        # copy2 preserves a read-only camera file's attributes on Windows.
        if (os.name != "nt" or is_link(tmp) or not tmp.is_file()
                or tmp.stat().st_nlink != 1 or tmp.stat().st_mode & stat.S_IWRITE):
            raise
        tmp.chmod(stat.S_IWRITE)
        tmp.unlink()
    try:
        stage.rmdir()
    except OSError as exc:
        if exc.errno != errno.ENOTEMPTY:
            raise


def save_new(path, write, *, deduplicate=False):
    """Build the complete file in a private directory, then claim a unique name."""
    stage = Path(mkdtemp(dir=access_path(path.parent, extended=True), prefix=".toolbox-"))
    original = stage.stat()
    # Keep conventional short paths for consumers such as Word.
    tmp = access_path(path.parent / stage.name / ("ready" + path.suffix))
    try:
        write(tmp)
        check_path(stage, original)
        if not os.path.lexists(tmp) or is_link(tmp) or not tmp.is_file():
            raise ValueError("未生成输出文件。")

        for index in range(1, 10001):
            candidate = path if index == 1 else path.with_name(f"{path.stem} ({index}){path.suffix}")
            candidate = access_path(candidate)
            if not os.path.lexists(candidate):
                try:
                    _publish(tmp, candidate)
                except FileExistsError:
                    pass  # A concurrent writer claimed this name. Check its content too.
                else:
                    return candidate, True
            if deduplicate and existing_copy(tmp, candidate):
                return candidate, False
        raise FileExistsError("同名文件过多，请选择其他目录。")
    finally:
        _clean_stage(stage, original, tmp)
