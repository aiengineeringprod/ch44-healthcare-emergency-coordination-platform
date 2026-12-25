FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv/mcp
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 mcpuser
COPY requirements.lock ./
RUN pip install -r requirements.lock
COPY . .
ENV PYTHONPATH=/srv/mcp FASTMCP_HOST=0.0.0.0
USER mcpuser
EXPOSE 9000
HEALTHCHECK --interval=10s --timeout=5s --retries=12 CMD curl -fsS http://127.0.0.1:9000/healthz || exit 1
CMD ["python", "server.py"]
