FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir \
        "imageio-ffmpeg>=0.5.1" \
        "openai>=1.30.0" \
        "httpx>=0.27" \
        "openpyxl>=3.1.2"

COPY . .

EXPOSE 8787

CMD ["python", "docker/entrypoint.py"]
