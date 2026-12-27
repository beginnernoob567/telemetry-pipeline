FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .

RUN python -m pip install --no-cache-dir --upgrade setuptools \
    && python -m pip install --no-cache-dir --default-timeout=100 \
        -r requirements.txt

COPY alembic.ini .
COPY migrations/ ./migrations/

RUN groupadd --system migrator \
    && useradd --system --gid migrator migrator

USER migrator

CMD ["alembic", "upgrade", "head"]