from pathlib import Path
from datetime import datetime
import os
import threading

from database.database import add_source, upsert_document, relocate_document
from core.extractors import extract_text, sha256_bytes, archive_members
from config.settings import SUPPORTED_FILES, ARCHIVE_SUFFIXES


def is_archive(path):
    return path.name.lower().endswith(ARCHIVE_SUFFIXES)


def index_one(path, source_id, archive_path=None, member=None, data=None):
    p = Path(path)
    try:
        if data is None:
            stat_before = p.stat()
            if stat_before.st_size > 250 * 1024 * 1024:
                return False
            data = p.read_bytes()
        if len(data) > 250 * 1024 * 1024:
            return False
        text = extract_text(member or p.name, data)
        try:
            modified = datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")
        except OSError:
            modified = ""
        name = Path(member).name if member else p.name
        upsert_document({
            "source_id": source_id, "path": str(p), "display_name": name,
            "extension": Path(name).suffix.lower(), "size": len(data),
            "modified": modified, "sha256": sha256_bytes(data),
            "archive_path": archive_path, "archive_member": member,
            "extracted_text": text, "indexed_at": datetime.now().isoformat(timespec="seconds"),
            "status": "indexed"
        })
        return True
    except Exception:
        return False


def scan_folder(folder, progress=None, include_archives=True, cancel_event=None, error_callback=None):
    folder = Path(folder)
    source_id = add_source(folder)
    all_files = []
    for base, dirs, names in os.walk(folder):
        if cancel_event and cancel_event.is_set():
            break
        dirs[:] = [d for d in dirs if d not in (
            ".git", "__pycache__", "$RECYCLE.BIN", "System Volume Information"
        )]
        for name in names:
            all_files.append(Path(base) / name)

    total = len(all_files)
    processed = 0
    for i, path in enumerate(all_files, 1):
        if cancel_event and cancel_event.is_set():
            break
        try:
            if is_archive(path) and include_archives:
                for member_name, data in archive_members(path):
                    if cancel_event and cancel_event.is_set():
                        break
                    if Path(member_name).suffix.lower() in SUPPORTED_FILES:
                        index_one(path, source_id, str(path), member_name, data)
            elif path.suffix.lower() in SUPPORTED_FILES:
                index_one(path, source_id)
        except Exception as exc:
            if error_callback:
                error_callback(str(path), str(exc))
        processed += 1
        if progress:
            progress(processed, total, str(path))
    return processed


def _unique_destination(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    n = 2
    while True:
        candidate = path.with_name(f"{stem} ({n}){suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def collect_search_results(rows, destination):
    """Move loose files; extract archive entries. Returns moved paths and per-file errors."""
    import shutil
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    moved, errors = [], []
    for row in rows:
        try:
            archive_path = row["archive_path"]
            member = row["archive_member"]
            if archive_path and member:
                payload = None
                for member_name, data in archive_members(archive_path):
                    if member_name == member:
                        payload = data
                        break
                if payload is None:
                    raise FileNotFoundError(f"Не знайдено елемент архіву: {member}")
                rel = Path(member)
                if rel.is_absolute() or ".." in rel.parts:
                    raise ValueError("Небезпечний шлях усередині архіву")
                target = _unique_destination(destination / Path(archive_path).stem / rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
            else:
                source = Path(row["path"])
                if not source.is_file():
                    raise FileNotFoundError(str(source))
                target = _unique_destination(destination / source.name)
                shutil.move(str(source), str(target))
            stat = target.stat()
            from datetime import datetime
            relocate_document(row["id"], target, target.name, stat.st_size,
                              datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"))
            moved.append(str(target))
        except Exception as exc:
            errors.append(f'{row["display_name"]}: {exc}')
    return moved, errors
