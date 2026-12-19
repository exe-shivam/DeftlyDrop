"""File metadata validation, safe filename sanitization, and CSV formula neutralization."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

DANGEROUS_EXTENSIONS = frozenset(
    {
        ".exe", ".bat", ".cmd", ".com", ".scr", ".pif", ".msi",
        ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".ps1",
        ".hta", ".cpl", ".msc", ".jar", ".lnk",
    }
)


@dataclass(frozen=True)
class FileValidationResult:
    valid: bool
    sanitized_name: str
    reason: str = ""


def sanitize_filename(raw_name: str, max_length: int = 180) -> str:
    """Strip path traversal, drive prefixes, control characters, and reserved edge dots."""
    if not isinstance(raw_name, str):
        return ""
    cleaned = _CONTROL_CHARS_RE.sub("", raw_name).strip()
    cleaned = cleaned.replace("\\", "/")
    cleaned = _WINDOWS_DRIVE_RE.sub("", cleaned)
    # Take only the final path segment.
    segment = cleaned.rsplit("/", 1)[-1].strip()
    segment = segment.strip(".")
    if segment in ("", ".", ".."):
        return ""
    return segment[:max_length]


def validate_file_metadata(
    name: str,
    size_bytes: int,
    *,
    max_file_bytes: int,
    block_executables: bool = False,
) -> FileValidationResult:
    """Validate file metadata against workspace safety and size policies."""
    sanitized = sanitize_filename(name)
    if not sanitized:
        return FileValidationResult(False, "", "Filename is empty or invalid after sanitization.")
    if size_bytes < 0:
        return FileValidationResult(False, sanitized, "File size cannot be negative.")
    if size_bytes > max_file_bytes:
        return FileValidationResult(False, sanitized, f"File exceeds max_file_bytes ({max_file_bytes}).")
    if block_executables:
        ext = os.path.splitext(sanitized)[1].lower()
        if ext in DANGEROUS_EXTENSIONS:
            return FileValidationResult(False, sanitized, f"File extension '{ext}' is blocked by workspace policy.")
    return FileValidationResult(True, sanitized, "")


def neutralize_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula injection in CSV exports."""
    text = "" if value is None else str(value)
    if text.startswith(_CSV_FORMULA_PREFIXES):
        return f"'{text}"
    return text
