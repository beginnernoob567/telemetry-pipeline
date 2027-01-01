FROM python:3.11-slim

WORKDIR /dashboard

COPY requirements.txt .
RUN python -m pip install --no-cache-dir --upgrade setuptools
RUN pip install --no-cache-dir --default-timeout=100 -r requirements.txt

COPY src/ .

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 \
    --create-home --shell /usr/sbin/nologin app

USER app

EXPOSE 8501

CMD ["streamlit", "run", "main.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
