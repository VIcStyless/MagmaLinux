FROM python:3.13-alpine
WORKDIR /app
COPY app.py index.html meta.json catalog.json ./
COPY repo/ ./repo/
RUN adduser -D -H magma && mkdir -p /data && chown magma /data
USER magma
ENV PORT=8080 MAGMA_DATA=/data PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python3", "app.py"]
