FROM python:3.13-alpine
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && adduser -D -H magma
COPY bot.py layout.py ./
USER magma
ENV PYTHONUNBUFFERED=1
CMD ["python3", "bot.py"]
