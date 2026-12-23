"""Inline suppression comments for Teloce security diagnostics.

A suppression is only honoured when it names the diagnostic code and includes a
non-empty explanation. This keeps suppressions auditable and prevents a bare
``teloce-ignore`` from silently hiding a real finding.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = ["Suppression", "find_suppression", "parse_suppressions"]

_HTML_RE = re.compile(
    r"<!--\s*teloce-(?:security-)?ignore\s+([A-Za-z0-9_,\s*]+?)(?::\s*([\s\S]*?))?\s*-->"
)
_LINE_RE = re.compile(
    r"//\s*teloce-(?:security-)?ignore\s+([A-Za-z0-9_,\s*]+?)(?::\s*(.*))?$",
    re.MULTILINE,
)
_BLOCK_RE = re.compile(
    r"/\*\s*teloce-(?:security-)?ignore\s+([A-Za-z0-9_,\s*]+?)(?::\s*([\s\S]*?))?\s*\*/"
)


@dataclass(frozen=True)
class Suppression:
    """One valid, explained suppression comment."""

    codes: tuple[str, ...]
    reason: str
    line: int
    column: int
    filename: str = ""
    raw: str = ""

    def covers(self, code: str) -> bool:
        return "*" in self.codes or code.upper() in self.codes

    def to_dict(self) -> dict[str, object]:
        return {
            "file": self.filename,
            "line": self.line,
            "column": self.column,
            "codes": list(self.codes),
            "reason": self.reason,
        }


def _parse_codes(text: str) -> tuple[str, ...]:
    codes: list[str] = []
    for item in re.split(r"[,\s]+", text.strip()):
        if not item:
            continue
        normalized = item.strip().upper()
        if normalized in {"ALL", "*"}:
            normalized = "*"
        if re.fullmatch(r"S\d{4}|\*", normalized):
            codes.append(normalized)
    return tuple(dict.fromkeys(codes))


def parse_suppressions(source: str, filename: str = "") -> list[Suppression]:
    """Return explained suppression comments found in *source*.

    Comments without an explanation (or without a valid S-code) are ignored so
    the finding is still reported.
    """

    found: list[Suppression] = []
    for pattern in (_HTML_RE, _LINE_RE, _BLOCK_RE):
        for match in pattern.finditer(source):
            reason = (match.group(2) or "").strip()
            if not reason:
                continue
            codes = _parse_codes(match.group(1))
            if not codes:
                continue
            start = match.start()
            line = source.count("\n", 0, start) + 1
            column = start - source.rfind("\n", 0, start)
            found.append(
                Suppression(
                    codes=codes,
                    reason=reason,
                    line=line,
                    column=column,
                    filename=filename,
                    raw=match.group(0),
                )
            )
    found.sort(key=lambda item: (item.line, item.column))
    return found


def find_suppression(
    suppressions: list[Suppression], code: str, line: int | None
) -> Suppression | None:
    """Return the suppression covering ``code`` at ``line`` (or the line before)."""

    if line is None:
        return None
    for suppression in suppressions:
        if not suppression.covers(code):
            continue
        if line in (suppression.line, suppression.line + 1):
            return suppression
    return None
