FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=5000

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 appuser

COPY app.py index.html ./

USER 10001
EXPOSE 5000

# 1 worker = sdilena pamet hry. gthread zvladne mnoho soucasnych SSE pripojeni.
CMD ["gunicorn", "--bind", "0.0.0.0:5000", \
     "--workers", "1", "--worker-class", "gthread", "--threads", "16", \
     "--timeout", "120", "--graceful-timeout", "20", \
     "--access-logfile", "-", "--error-logfile", "-", "app:app"]
