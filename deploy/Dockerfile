# The play site, built and started the way render.yaml does it.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# glibc otherwise keeps a pool of memory per thread, and the site has many: 60
# games at once took 300 MB without this and 190 MB with it, at the same speed
ENV MALLOC_ARENA_MAX=2
COPY requirements-web.txt ./
COPY rust/wheels/ ./rust/wheels/
RUN pip install -r requirements-web.txt
# the trained bots change less often than the code
COPY models/ ./models/
COPY samples/ ./samples/
COPY pyproject.toml README.md LICENSE ./
COPY tabletop_rl/ ./tabletop_rl/
RUN pip install --no-deps . && rm -rf tabletop_rl build \
  && useradd --system --uid 10001 site && mkdir logs && chown site logs
USER site
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/robots.txt', timeout=4)"]
CMD ["python", "-m", "tabletop_rl.ui", "--host", "0.0.0.0", "--port", "8000", "--runs", "models", "--logs", "logs", "--public", "--samples", "samples"]
