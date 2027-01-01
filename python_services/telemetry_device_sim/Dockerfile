FROM python:3.11-slim
WORKDIR /simulator
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --upgrade setuptools
RUN pip install --no-cache-dir --default-timeout=100 -r requirements.txt
COPY src/ .
RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 \
    --create-home --shell /usr/sbin/nologin app

USER app
CMD ["python", "main.py"]
