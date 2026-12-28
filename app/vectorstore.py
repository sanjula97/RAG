import uuid
from functools import lru_cache

from qdrant_client import QdrantClient, models

from app.config import get_settings
from app.schemas import Chunk


@lru_cache
def get_client() -> QdrantClient:
    s = get_settings()
    if s.qdrant_url:
        return QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None)
    return QdrantClient(path=s.qdrant_path)

def all_payloads() -> list[dict]:
    """Every stored chunk (text, source, pages...), read back from the database."""
    client = get_client()
    name = get_settings().qdrant_collection
    if not client.collection_exists(name):
        return []
    payloads, offset = [], None
    while True:
        points, offset = client.scroll(
            collection_name=name,
            limit=256,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        payloads.extend(p.payload for p in points)
        if offset is None:
            break
    return payloads


def reset_collection(dimension: int) -> None:
    """Delete and recreate the collection so each ingest starts clean."""
    name = get_settings().qdrant_collection
    client = get_client()
    if client.collection_exists(name):
        client.delete_collection(name)
    client.create_collection(
        collection_name=name,
        vectors_config=models.VectorParams(size=dimension, distance=models.Distance.COSINE),
    )


def upsert_chunks(chunks: list[Chunk], vectors: list[list[float]]) -> None:
    points = [
        models.PointStruct(
            # Qdrant needs a UUID or integer id, so derive a stable UUID from chunk_id
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, chunk.chunk_id)),
            vector=vector,
            payload=chunk.model_dump(),  # text, source, pages... stored with the vector
        )
        for chunk, vector in zip(chunks, vectors)
    ]
    get_client().upsert(collection_name=get_settings().qdrant_collection, points=points)


def count() -> int:
    return get_client().count(collection_name=get_settings().qdrant_collection).count


def search(query_vector: list[float], top_k: int):
    result = get_client().query_points(
        collection_name=get_settings().qdrant_collection,
        query=query_vector,
        limit=top_k,
        with_payload=True,
    )
    return result.points