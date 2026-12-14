FROM python:3.13-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core libopus0 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -M -u 1000 magma && mkdir -p /data && chown magma /data
COPY *.py sim_commands.json ./
COPY avatars/emojis ./avatars/emojis
COPY avatars/server-icon.png ./avatars/server-icon.png
USER magma
ENV PYTHONUNBUFFERED=1 MAGMA_DATA=/data
CMD ["python3", "bot.py"]
