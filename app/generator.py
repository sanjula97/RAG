import httpx

from app.config import get_settings

SYSTEM_PROMPT = """You answer questions using ONLY the numbered sources provided.
Rules:
1. Cite every factual statement with its source number in plain square brackets, exactly like [1] or [2][3]. Put only the number inside the brackets: no page numbers and no other bracket symbols.
2. If the sources do not contain the answer, say you could not find it in the provided documents. Never use outside knowledge.
3. Give the answer first, concisely, then the supporting detail.
4. If sources disagree, say so.
5. You are a reference tool, not a clinician. Do not give a diagnosis or personal medical advice; suggest consulting a health professional for individual situations.
"""


def _format_sources(chunks: list[dict]) -> str:
    parts = []
    for i, c in enumerate(chunks, start=1):
        if c["page_start"] == c["page_end"]:
            pages = f"p.{c['page_start']}"
        else:
            pages = f"pp.{c['page_start']}-{c['page_end']}"
        parts.append(f"[{i}] ({c['source']}, {pages})\n{c['text']}")
    return "\n\n---\n\n".join(parts)


def generate_answer(question: str, chunks: list[dict], feedback: str | None = None) -> str:
    s = get_settings()
    if not s.groq_api_key:
        raise RuntimeError("GROQ_API_KEY is missing. Add it to your .env file.")
    
    user_content = f"Sources:\n\n{_format_sources(chunks)}\n\nQuestion: {question}"
    if feedback:
        user_content += (
            f"\n\nYour previous answer was rejected because it {feedback}. "
            "Write it again so that every claim and every number comes from the sources "
            "and is cited with plain brackets like [1]. If the sources don't contain "
            "the answer, say you could not find it in the provided documents."
        )

    payload = {
        "model": s.generation_model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
    }
    response = httpx.post(
        f"{s.groq_base_url}/chat/completions",
        headers={"Authorization": f"Bearer {s.groq_api_key}"},
        json=payload,
        timeout=120,
    )
    if response.status_code == 429:
        raise RuntimeError("Groq rate limit reached. Wait a minute and try again.")
    if response.status_code >= 400:
        raise RuntimeError(f"Groq error {response.status_code}: {response.text[:300]}")
    return response.json()["choices"][0]["message"]["content"]