FROM python:3.14-slim as base

WORKDIR /app

# Зависимости
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Код
COPY app/ app/
COPY .env.example .env

# Данные и логи — volumes
VOLUME ["/app/data", "/app/logs", "/app/workspace"]

# Переменные окружения (переопределяются при запуске)
ENV PYTHONUNBUFFERED=1

CMD ["python", "-m", "app.main"]