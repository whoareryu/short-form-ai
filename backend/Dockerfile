FROM python:3.12-slim
WORKDIR /app
# 마이그레이션 직전 백업(scripts/start.sh)에 운영 Postgres 16과 맞는 pg_dump를 넣는다(PGDG 저장소)
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-common \
    && /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y \
    && apt-get install -y --no-install-recommends postgresql-client-16 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
# 접근 로그는 끈다(쿼리째 남아 OAuth code·state가 남는다). 요청 기록은 access_logs가 맡는다(scripts/start.sh와 같음)
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
