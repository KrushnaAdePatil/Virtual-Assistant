"""Local file lookup and opening service."""

from __future__ import annotations

import fnmatch
import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any


SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "AppData",
    "$RECYCLE.BIN",
    "System Volume Information",
}


class FileSearchService:
    """Searches user directories for matching files quickly and safely."""

    def __init__(self, search_roots: list[str] | None = None) -> None:
        self.search_roots = search_roots or [str(Path.home())]

    def update_roots(self, search_roots: list[str]) -> None:
        self.search_roots = search_roots

    def search(
        self,
        query: str,
        roots: list[str] | None = None,
        extension: str | None = None,
        limit: int = 15,
        max_depth: int = 6,
    ) -> list[dict[str, Any]]:
        """Find files matching query (substring or glob) across search roots."""
        scan_roots = roots or self.search_roots
        clean_query = query.strip()
        is_glob = any(ch in clean_query for ch in ("*", "?"))
        ext_filter = None
        if extension:
            ext_filter = extension.lower() if extension.startswith(".") else f".{extension.lower()}"

        matches: list[dict[str, Any]] = []
        seen_paths: set[str] = set()

        for root_str in scan_roots:
            root_path = Path(root_str).expanduser()
            if not root_path.exists():
                continue

            base_depth = len(root_path.parts)
            for dirpath, dirnames, filenames in os.walk(root_path):
                current_depth = len(Path(dirpath).parts) - base_depth
                # Prune noisy or overly deep directories
                if current_depth >= max_depth:
                    dirnames[:] = []
                else:
                    dirnames[:] = [
                        d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")
                    ]

                for fname in filenames:
                    lower_name = fname.lower()
                    if ext_filter and not lower_name.endswith(ext_filter):
                        continue

                    if clean_query:
                        if is_glob:
                            if not fnmatch.fnmatch(lower_name, clean_query.lower()):
                                continue
                        elif clean_query.lower() not in lower_name:
                            continue

                    full_path = os.path.join(dirpath, fname)
                    norm_path = os.path.normcase(os.path.abspath(full_path))
                    if norm_path in seen_paths:
                        continue
                    seen_paths.add(norm_path)

                    try:
                        stat = os.stat(full_path)
                    except OSError:
                        continue

                    matches.append(
                        {
                            "name": fname,
                            "path": full_path,
                            "size_bytes": stat.st_size,
                            "size_human": self._format_size(stat.st_size),
                            "modified": datetime.fromtimestamp(stat.st_mtime).strftime(
                                "%Y-%m-%d %H:%M"
                            ),
                            "mtime": stat.st_mtime,
                        }
                    )

        # Prioritize exact starts-with matches, then most recently modified
        q_lower = clean_query.lower()
        matches.sort(
            key=lambda m: (
                0 if q_lower and m["name"].lower().startswith(q_lower) else 1,
                -m["mtime"],
            )
        )
        return matches[:limit]

    @staticmethod
    def _format_size(num_bytes: int) -> str:
        size = float(num_bytes)
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024.0 or unit == "GB":
                return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{num_bytes} B"

    @staticmethod
    def open_file(path: str) -> None:
        """Open a file with its default desktop application."""
        target = Path(path)
        if not target.exists():
            raise FileNotFoundError(f"File not found: {path}")
        if os.name == "nt":
            os.startfile(str(target))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(target)])

    @staticmethod
    def reveal_in_explorer(path: str) -> None:
        """Open Windows Explorer with the file selected."""
        target = Path(path)
        if not target.exists():
            raise FileNotFoundError(f"File not found: {path}")
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", str(target)])
