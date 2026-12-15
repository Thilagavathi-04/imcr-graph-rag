FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml ./
RUN uv pip install --system --no-cache -e .

COPY . .

ENV PYTHONPATH=/app

EXPOSE 8000

CMD ["uvicorn", "qa_pipeline.api:app", "--host", "0.0.0.0", "--port", "8000"]
