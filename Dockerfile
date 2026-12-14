FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-eng libarchive-tools libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn py7zr \
    && (pip install --no-cache-dir unrar-cffi || true) \
    && (pip install --no-cache-dir img2table || true)
COPY engine engine
COPY rules rules
COPY schemas schemas
COPY templates templates
COPY webapp webapp
ENV PYTHONUNBUFFERED=1 TZ=Africa/Cairo
EXPOSE 8000
VOLUME ["/app/data"]
CMD ["gunicorn", "-w", "1", "--threads", "8", "-t", "900", "-b", "0.0.0.0:8000", "--chdir", "webapp", "app:app"]
