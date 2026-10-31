# Built from the repo root:  docker compose -f server/docker-compose.yml build
FROM python:3.12-slim
ENV TZ=Australia/Sydney PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir tzdata -r requirements.txt
COPY *.py ./
COPY templates ./templates
COPY server/run_daily.py ./
USER 1000:1000
CMD ["python", "run_daily.py"]
