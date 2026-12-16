FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

COPY pyproject.toml ./
COPY shared ./shared
COPY ingestion_pipeline ./ingestion_pipeline
COPY qa_pipeline ./qa_pipeline
COPY evaluation_pipeline ./evaluation_pipeline

RUN uv pip install --system --no-cache -e .

ENV PYTHONPATH=/app

EXPOSE 8000

CMD ["uvicorn", "qa_pipeline.api:app", "--host", "0.0.0.0", "--port", "8000"]
