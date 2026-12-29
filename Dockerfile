FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY support_platform ./support_platform
RUN pip install --no-cache-dir .
COPY alembic.ini ./
COPY migrations ./migrations
COPY data ./data
CMD ["uvicorn", "support_platform.api:app", "--host", "0.0.0.0", "--port", "8000"]
