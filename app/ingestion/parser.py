import re
from pathlib import Path

import pymupdf
from pydantic import BaseModel

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)


class ParsedSection(BaseModel):
    page_number: int | None = None
    title: str | None = None
    content: str


def _parse_pdf(
    content: bytes,
    default_title: str,
    title_override: str | None = None,
) -> list[ParsedSection]:
    sections: list[ParsedSection] = []
    with pymupdf.open(stream=content, filetype="pdf") as doc:
        meta_title = (doc.metadata or {}).get("title") or ""
        title = title_override or meta_title.strip() or default_title

        for page_index, page in enumerate(doc, start=1):
            text = page.get_text().strip()
            if text:
                sections.append(
                    ParsedSection(
                        page_number=page_index,
                        title=title,
                        content=text,
                    )
                )
    return sections


def _parse_markdown(
    content: bytes,
    default_title: str,
    title_override: str | None = None,
) -> list[ParsedSection]:
    text = content.decode("utf-8").strip()
    if not text:
        return []

    matches = list(_HEADING_RE.finditer(text))
    if not matches:
        return [
            ParsedSection(
                page_number=None,
                title=title_override or default_title,
                content=text,
            )
        ]

    sections: list[ParsedSection] = []

    # Conteúdo antes do primeiro título, se existir
    preamble = text[: matches[0].start()].strip()
    if preamble:
        sections.append(
            ParsedSection(
                page_number=None,
                title=title_override or default_title,
                content=preamble,
            )
        )

    for i, match in enumerate(matches):
        heading = match.group(2).strip()
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if body:
            sections.append(
                ParsedSection(
                    page_number=None,
                    title=title_override or heading,
                    content=body,
                )
            )

    return sections


def parse_document(
    content: bytes,
    filename: str,
    title_override: str | None = None,
) -> list[ParsedSection]:
    """Extrai seções de um PDF (por página) ou Markdown (por heading)."""
    path = Path(filename)
    ext = path.suffix.lower()
    default_title = path.stem

    if ext == ".pdf":
        return _parse_pdf(content, default_title, title_override)
    if ext == ".md":
        return _parse_markdown(content, default_title, title_override)

    raise ValueError(f"Extensão não suportada: {ext}")
