from pydantic import BaseModel


class Chunk(BaseModel):
    chunk_id: str
    source: str        # PDF file name
    page_start: int    # first page this chunk's own text comes from
    page_end: int      # last page
    chunk_index: int
    text: str
    token_count: int