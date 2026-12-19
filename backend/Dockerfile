FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 系统依赖：psycopg(binary) 自带 libpq；mitmproxy 需要基础编译工具兜底
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates build-essential libffi-dev \
    && rm -rf /var/lib/apt/lists/*

COPY deploy/requirements.txt /requirements.txt
RUN pip install --no-cache-dir -r /requirements.txt

COPY backend/ /app/
COPY mitm_addon/ /mitm_addon/
COPY .env.example /.env.example

RUN mkdir -p /app/data /app/logs

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/health || exit 1

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
