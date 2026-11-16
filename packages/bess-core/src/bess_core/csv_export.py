"""Spreadsheet-safe string cells for Studio CSV exports."""

import unicodedata


def safe_cell(value: object) -> object:
    if isinstance(value, str):
        normalized = unicodedata.normalize("NFKC", value).lstrip(" \ufeff")
        if normalized.startswith(("\t", "\r", "\n")) or normalized.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
    return value
