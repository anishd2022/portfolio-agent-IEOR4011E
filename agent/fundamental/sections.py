"""Markdown filing text.

document.md is the visible text of one primary document. The header is the
citation. The body is the text. The tools open this file. They do not open
the HTML.
"""

from __future__ import annotations

from pathlib import Path

from agent.fundamental.schema import FILING_COLUMNS

def section_path(directory: Path | str, cik: str, accession: str, item: str) -> Path:
    return Path(directory) / "sections" / cik / accession / f"{item}.md"


def write_section(directory: Path | str, filing, item: str, body: str) -> Path:
    path = section_path(directory, _cell(filing["cik"]), _cell(filing["accession"]), item)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = [f"{column}: {_cell(filing[column])}" for column in FILING_COLUMNS]
    header.append(f"item: {item}")
    path.write_text("\n".join(header) + "\n\n" + body.strip() + "\n", encoding="utf-8")
    return path


def read_section(path: Path | str) -> tuple[dict[str, str], str]:
    header, _, body = Path(path).read_text(encoding="utf-8").partition("\n\n")
    fields: dict[str, str] = {}
    for line in header.splitlines():
        if ": " not in line:
            continue
        key, value = line.split(": ", 1)
        fields[key] = value
    return fields, body.strip()


def _cell(value) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text in {"<NA>", "nan", "None"}:
        return ""
    return text
