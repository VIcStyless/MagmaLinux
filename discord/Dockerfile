FROM python:3.13-alpine
WORKDIR /app
RUN apk add --no-cache font-dejavu
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && adduser -D -H magma && mkdir -p /data && chown magma /data
COPY *.py sim_commands.json ./
USER magma
ENV PYTHONUNBUFFERED=1 MAGMA_DATA=/data
CMD ["python3", "bot.py"]
