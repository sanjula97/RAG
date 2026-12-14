import httpx

from app.config import get_settings
from app.prompts import get_prompt, render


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

    user_content = render(
        get_prompt("answer_user"), sources=_format_sources(chunks), question=question
    )
    if feedback:
        user_content += "\n\n" + render(get_prompt("retry_feedback"), problem=feedback)

    payload = {
        "model": s.generation_model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": get_prompt("answer_system")},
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