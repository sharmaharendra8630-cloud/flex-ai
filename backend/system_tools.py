"""Windows system health and cautious temporary-file cleanup helpers."""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path
from typing import Any

import psutil

_GIB = 1024**3
_MIB = 1024**2
_JUNK_MIN_AGE_SECONDS = 24 * 60 * 60


def get_system_health() -> dict[str, Any]:
    """Collect a small snapshot of CPU, memory, disks, battery, and top processes."""
    memory = psutil.virtual_memory()
    result: dict[str, Any] = {
        "cpu_percent": round(psutil.cpu_percent(interval=0.5), 1),
        "memory": {
            "used_gb": round(memory.used / _GIB, 2),
            "total_gb": round(memory.total / _GIB, 2),
            "percent": round(memory.percent, 1),
        },
        "disks": {},
        "battery": None,
        "top_processes": [],
    }

    for drive in ("C:\\", "E:\\"):
        if not Path(drive).exists():
            continue
        usage = psutil.disk_usage(drive)
        result["disks"][drive] = {
            "used_gb": round(usage.used / _GIB, 2),
            "total_gb": round(usage.total / _GIB, 2),
            "percent": round(usage.percent, 1),
        }

    battery = psutil.sensors_battery()
    if battery is not None:
        result["battery"] = {
            "percent": round(battery.percent, 1),
            "plugged_in": battery.power_plugged,
        }

    processes = []
    for process in psutil.process_iter(["pid", "name", "memory_info", "memory_percent"]):
        try:
            info = process.info
            memory_info = info.get("memory_info")
            if memory_info is None:
                continue
            processes.append(
                {
                    "name": info.get("name") or "unknown",
                    "pid": info["pid"],
                    "memory_mb": round(memory_info.rss / _MIB, 1),
                    "memory_percent": round(info.get("memory_percent") or 0, 1),
                }
            )
        except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
    result["top_processes"] = sorted(
        processes,
        key=lambda process: process["memory_mb"],
        reverse=True,
    )[:3]
    return result


def _temporary_roots() -> list[Path]:
    candidates = [
        Path(tempfile.gettempdir()),
        Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Temp",
    ]
    roots = []
    seen = set()
    for candidate in candidates:
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        key = os.path.normcase(str(resolved))
        if resolved.is_dir() and key not in seen:
            seen.add(key)
            roots.append(resolved)
    return roots


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
        return True
    except (OSError, ValueError):
        return False


def scan_junk_files() -> dict[str, Any]:
    """List older temporary files as cleanup candidates; never delete anything."""
    cutoff = time.time() - _JUNK_MIN_AGE_SECONDS
    files: list[dict[str, int | str]] = []
    scan_errors: list[str] = []
    total_bytes = 0
    roots = _temporary_roots()

    def record_scan_error(error: OSError) -> None:
        scan_errors.append(str(error))

    for root in roots:
        for current_root, directory_names, file_names in os.walk(
            root,
            followlinks=False,
            onerror=record_scan_error,
        ):
            directory_names[:] = [
                name
                for name in directory_names
                if not (Path(current_root) / name).is_symlink()
            ]
            for name in file_names:
                path = Path(current_root) / name
                try:
                    if path.is_symlink() or not _is_within(path, root):
                        continue
                    stat = path.stat()
                    if stat.st_mtime > cutoff:
                        continue
                except OSError:
                    continue
                files.append({"path": str(path), "size": stat.st_size})
                total_bytes += stat.st_size

    return {
        "files": files,
        "file_count": len(files),
        "total_bytes": total_bytes,
        "roots": [str(root) for root in roots],
        "scan_errors": scan_errors,
    }


def clean_junk_files(scan_result: dict[str, Any]) -> dict[str, int]:
    """Delete only older regular files listed by a prior scan; skip inaccessible files."""
    roots = _temporary_roots()
    cutoff = time.time() - _JUNK_MIN_AGE_SECONDS
    files_removed = 0
    bytes_freed = 0
    skipped_files = 0

    for candidate in scan_result.get("files", []):
        path = Path(candidate["path"])
        root = next((root for root in roots if _is_within(path, root)), None)
        if root is None:
            skipped_files += 1
            continue
        try:
            if path.is_symlink() or not path.is_file() or not _is_within(path, root):
                skipped_files += 1
                continue
            stat = path.stat()
            if stat.st_mtime > cutoff:
                skipped_files += 1
                continue
            path.unlink()
        except OSError:
            skipped_files += 1
            continue
        files_removed += 1
        bytes_freed += stat.st_size

    return {
        "files_removed": files_removed,
        "bytes_freed": bytes_freed,
        "skipped_files": skipped_files,
    }
