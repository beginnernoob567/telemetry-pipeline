FROM python:3.11-slim
WORKDIR /simulator
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --upgrade setuptools
RUN pip install --no-cache-dir --default-timeout=100 -r requirements.txt
COPY src/ .
CMD ["python", "main.py"]
