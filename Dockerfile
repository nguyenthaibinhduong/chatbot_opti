FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY . .
RUN chmod +x /app/docker-entrypoint.sh && mkdir -p data runs && chown -R 10001:10001 data runs
USER 10001
ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD []
