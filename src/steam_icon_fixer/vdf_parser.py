"""Lightweight Valve KeyValues (VDF / ACF) text parser."""

from __future__ import annotations

from pathlib import Path
from typing import Any


class VDFParseError(ValueError):
    """Raised when a VDF/ACF text document cannot be parsed."""


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    i = 0
    n = len(text)

    while i < n:
        ch = text[i]

        # Skip whitespace and UTF-8 BOM
        if ch in " \t\r\n\ufeff":
            i += 1
            continue

        # Line comment //
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue

        # Braces
        if ch in "{}":
            tokens.append(ch)
            i += 1
            continue

        # Quoted string
        if ch == '"':
            i += 1
            buf: list[str] = []
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    if nxt == "n":
                        buf.append("\n")
                    elif nxt == "t":
                        buf.append("\t")
                    elif nxt in ('"', "\\"):
                        buf.append(nxt)
                    else:
                        buf.append(nxt)
                    i += 2
                elif c == '"':
                    i += 1
                    break
                else:
                    buf.append(c)
                    i += 1
            tokens.append("".join(buf))
            continue

        # Unquoted token
        start = i
        while i < n and text[i] not in ' \t\r\n"{}':
            i += 1
        tokens.append(text[start:i])

    return tokens


def parse_vdf(text: str) -> dict[str, Any]:
    """Parse a Valve KeyValues (.vdf / .acf) string into nested dicts."""
    tokens = _tokenize(text)
    pos = 0
    total = len(tokens)

    def parse_block(expect_closing_brace: bool) -> dict[str, Any]:
        nonlocal pos
        result: dict[str, Any] = {}
        while pos < total:
            token = tokens[pos]
            if token == "}":
                if expect_closing_brace:
                    pos += 1
                    return result
                raise VDFParseError(f"Unexpected closing brace at token {pos}")
            if token == "{":
                raise VDFParseError(f"Unexpected opening brace at token {pos}")

            key = token
            pos += 1
            if pos >= total:
                raise VDFParseError(f"Missing value for key {key!r}")

            nxt = tokens[pos]
            if nxt == "{":
                pos += 1
                value: Any = parse_block(expect_closing_brace=True)
            elif nxt == "}":
                raise VDFParseError(f"Missing value for key {key!r} before '}}'")
            else:
                value = nxt
                pos += 1

            # Merge duplicate dict keys if encountered
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key].update(value)
            else:
                result[key] = value

        if expect_closing_brace:
            raise VDFParseError("Unexpected end of input while expecting '}'")
        return result

    return parse_block(expect_closing_brace=False)


def parse_vdf_file(path: Path) -> dict[str, Any]:
    """Read and parse a VDF/ACF file with graceful encoding handling."""
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "gbk"):
        try:
            text = raw.decode(encoding)
            return parse_vdf(text)
        except UnicodeDecodeError:
            continue
    text = raw.decode("utf-8", errors="replace")
    return parse_vdf(text)


def get_ci(mapping: dict[str, Any], key: str, default: Any = None) -> Any:
    """Case-insensitive dictionary lookup helper for VDF structures."""
    if key in mapping:
        return mapping[key]
    lower = key.lower()
    for k, v in mapping.items():
        if isinstance(k, str) and k.lower() == lower:
            return v
    return default
