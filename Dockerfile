# DataFlow production container
# Python 3.14 is used by the current project environment.
FROM python:3.14.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Run the application as a non-root user.
RUN groupadd --system --gid 10001 dataflow \
    && useradd --system --uid 10001 --gid dataflow --create-home --home-dir /home/dataflow dataflow \
    && mkdir -p /data/uploads /data/exports \
    && chown -R dataflow:dataflow /data /home/dataflow

COPY requirements.txt ./requirements.txt
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt

COPY --chown=dataflow:dataflow app ./app

USER 10001:10001

EXPOSE 8000

# The proxy has a fixed IP in docker-compose.yml. Keep this value in sync
# with DATAFLOW_TRUSTED_PROXY_IPS and the Docker network configuration.
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips=172.31.250.10", "--no-server-header"]
