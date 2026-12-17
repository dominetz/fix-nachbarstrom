# FIX PV Energie-App: schlankes Laufzeit-Image
#   docker build -t fixpv-energie .
#   docker run --rm -p 8000:8000 --env-file .env fixpv-energie
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

# Eigener Nutzer ohne Root-Rechte, ohne Home und ohne Login
RUN groupadd --gid 10001 energie \
 && useradd --uid 10001 --gid energie --no-create-home \
            --home-dir /nonexistent --shell /usr/sbin/nologin energie

WORKDIR /app

# Abhängigkeiten zuerst: dieser Schritt kommt bei Code-Änderungen aus dem Cache
COPY requirements.txt .
RUN pip install -r requirements.txt

# Code gehört root; der App-Nutzer darf ihn nur lesen
COPY energie/ energie/
COPY static/ static/

USER 10001:10001
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/gesundheit', timeout=3)"]

# Genau ein Prozess (kein --workers): Zwischenspeicher, Abrufbremse und Login-Bremse liegen im
# Arbeitsspeicher, mehrere Prozesse würden Huawei mehrfach abfragen und Fehlversuche getrennt zählen.
# Hinter einem Reverse-Proxy FORWARDED_ALLOW_IPS setzen (liest uvicorn selbst, siehe .env.beispiel).
CMD ["uvicorn", "energie.main:app", "--host", "0.0.0.0", "--port", "8000"]
