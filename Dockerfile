FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SOCKETIO_ASYNC_MODE=threading

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 5001

CMD ["gunicorn", "--worker-class", "gthread", "--threads", "8", "-w", "1", "-b", "0.0.0.0:5001", "wsgi:app"]
