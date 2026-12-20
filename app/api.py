import secrets
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from app.answering import answer_question
from app.config import get_settings
from app.logging_setup import log_event, question_for_log
from app.prompts import active_version
from app.ratelimit import rate_limit
from app.retriever import retrieve
from app.vectorstore import count


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Warm up: loads the embedding model, the reranker and the keyword index,
    # so the first real request isn't slow.
    retrieve("warm up", top_k=1)
    log_event("startup", prompt_version=active_version(), chunks_indexed=count())
    yield


app = FastAPI(title="NCD cited Q&A", version="0.2.0", lifespan=lifespan)


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    expected = get_settings().api_key
    if not expected:
        return  # auth switched off (local development)
    if not x_api_key or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


class QueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class SourceOut(BaseModel):
    index: int
    source: str
    page_start: int
    page_end: int
    score: float
    cited: bool
    snippet: str


class CitationCheckOut(BaseModel):
    passed: bool
    problems: list[str]
    uncited_paragraphs: list[str]


class QueryResponse(BaseModel):
    request_id: str
    answer: str
    status: str  # verified, verified_after_retry or failed
    attempts: int
    prompt_version: str
    citation_check: CitationCheckOut
    sources: list[SourceOut]
    latency_ms: int


def _label(chunk: dict) -> str:
    return f"{chunk['source']} p.{chunk['page_start']}-{chunk['page_end']}"


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "prompt_version": active_version(), "chunks_indexed": count()}


@app.post(
    "/query",
    response_model=QueryResponse,
    dependencies=[Depends(require_api_key), Depends(rate_limit)],
)
def query(req: QueryRequest) -> QueryResponse:
    request_id = uuid.uuid4().hex[:12]
    started = time.perf_counter()
    try:
        chunks = retrieve(req.question)
        retrieved_at = time.perf_counter()
        result = answer_question(req.question, chunks)
    except RuntimeError as error:  # model provider problems, such as rate limits
        log_event(
            "query_error",
            request_id=request_id,
            question=question_for_log(req.question),
            error=str(error),
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        raise HTTPException(status_code=503, detail=str(error))
    finished = time.perf_counter()

    withheld = result.status == "failed"
    sources = [
        SourceOut(
            index=i,
            source=c["source"],
            page_start=c["page_start"],
            page_end=c["page_end"],
            score=round(float(c["score"]), 4),
            cited=(i in result.report.cited) and not withheld,
            snippet=c["text"][:300],
        )
        for i, c in enumerate(chunks, start=1)
    ]
    latency_ms = int((finished - started) * 1000)

    log_event(
        "query",
        request_id=request_id,
        question=question_for_log(req.question),
        status=result.status,
        attempts=result.attempts,
        prompt_version=active_version(),
        retrieved=[_label(c) for c in chunks],
        cited_pages=[_label(c) for i, c in enumerate(chunks, start=1) if sources[i - 1].cited],
        problems=result.report.hard_problems,
        retrieval_ms=int((retrieved_at - started) * 1000),
        answer_ms=int((finished - retrieved_at) * 1000),
        latency_ms=latency_ms,
    )

    return QueryResponse(
        request_id=request_id,
        answer=result.text,
        status=result.status,
        attempts=result.attempts,
        prompt_version=active_version(),
        citation_check=CitationCheckOut(
            passed=not withheld,
            problems=result.report.hard_problems,
            uncited_paragraphs=result.report.uncited_blocks,
        ),
        sources=sources,
        latency_ms=latency_ms,
    )