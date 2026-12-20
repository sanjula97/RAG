FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/models/huggingface \
    TIKTOKEN_CACHE_DIR=/models/tiktoken

WORKDIR /app

# PyTorch, CPU-only build (much smaller than the default one)
RUN pip install torch==2.2.2 --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install -r requirements.txt

# Run as a normal user, not root
RUN useradd --create-home app && mkdir -p /models && chown app:app /models /app
USER app

# Bake the models into the image, so the container starts without downloading anything
RUN python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; import tiktoken; SentenceTransformer('BAAI/bge-small-en-v1.5'); CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2'); tiktoken.get_encoding('cl100k_base')"

COPY --chown=app:app app app
COPY --chown=app:app scripts scripts
COPY --chown=app:app config config

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000"]