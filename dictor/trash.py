import stat
import sys
from pathlib import Path

from PySide6.QtCore import QFile

from .files import FORMATS


def identity(path: Path, folder: Path):
    info = path.lstat()
    if (path.parent != folder or path.suffix.lower()[1:] not in FORMATS
            or not stat.S_ISREG(info.st_mode) or path.is_symlink()
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise OSError('Invalid take')
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def recycle(path):
    if sys.platform == 'win32':
        # Require the IFileOperation backend. Never fall back to SHFileOperation.
        from send2trash.win.modern import send2trash
        send2trash(str(path))
    elif not QFile(str(path)).moveToTrash():
        raise OSError('Trash unavailable')

