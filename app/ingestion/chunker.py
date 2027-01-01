from typing import Any

from pydantic import BaseModel, Field

from app.ingestion.parser import ParsedSection


class DocumentChunk(BaseModel):
    doc_id: str
    page_number: int | None = None
    title: str | None = None
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 100) -> list[str]:
    if overlap >= chunk_size:
        raise ValueError("overlap deve ser menor que chunk_size")

    chunks: list[str] = []
    start = 0
    step = chunk_size - overlap

    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start += step

    return chunks


def build_chunks(
    sections: list[ParsedSection],
    doc_id: str,
    source_file: str,
    chunk_size: int = 500,
    overlap: int = 100,
) -> list[DocumentChunk]:
    """Quebra seções em chunks preservando doc_id, página e título."""
    result: list[DocumentChunk] = []
    global_index = 0

    for section in sections:
        pieces = chunk_text(section.content, chunk_size=chunk_size, overlap=overlap)
        for section_index, piece in enumerate(pieces):
            result.append(
                DocumentChunk(
                    doc_id=doc_id,
                    page_number=section.page_number,
                    title=section.title,
                    content=piece,
                    metadata={
                        "source_file": source_file,
                        "chunk_index": global_index,
                        "section_chunk_index": section_index,
                    },
                )
            )
            global_index += 1

    return result
