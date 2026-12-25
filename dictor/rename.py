"""Rename a single finished take within its original directory."""
from pathlib import Path
import re
import sys

from PySide6.QtCore import QFile

from .trash import identity


RESERVED = re.compile(r'CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]', re.I)


def destination(source: Path, name: str) -> Path:
    if name.lower().endswith(source.suffix.lower()):
        name = name[:-len(source.suffix)]
    if not name.strip() or name.endswith((' ', '.')):
        raise ValueError('Введите имя без точки и пробела в конце.')
    if re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        raise ValueError('В имени нельзя использовать символы < > : " / \\ | ? *')
    if RESERVED.fullmatch(name.partition('.')[0].rstrip()):
        raise ValueError('Это имя зарезервировано Windows.')
    if name.lower().endswith(('.wav', '.mp3')):
        raise ValueError('Введите имя без расширения. Формат записи сохранится.')
    filename = name + source.suffix
    if len(filename.encode('utf-16-le')) > 510:
        raise ValueError('Имя слишком длинное.')
    target = source.with_name(filename)
    # Windows permits case-only renames. Never replace another directory entry.
    if any(p.name != source.name and p.name.casefold() == filename.casefold()
           for p in source.parent.iterdir()):
        raise FileExistsError(filename)
    return target


def rename_take(source, target, folder, original):
    if (source.parent != target.parent or target.suffix != source.suffix
            or identity(source, folder) != original):
        raise OSError('Recording changed while editing')
    if sys.platform == 'win32':
        # Path.rename on Windows fails if the destination appeared during editing.
        source.rename(target)
    elif not QFile.rename(str(source), str(target)):
        raise OSError('Rename failed')
