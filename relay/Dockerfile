# The push relay's image (relay/OPERATIONS.md §5). Written, not yet built or run.
FROM python:3.12-slim

RUN useradd --system --uid 10001 --no-create-home relay \
    && mkdir /data && chown relay /data
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY mindflock_relay ./mindflock_relay
RUN pip install --no-cache-dir uv \
    && uv export --frozen --no-dev --no-emit-project -o requirements.txt \
    && pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir --no-deps . \
    && pip uninstall -y uv

USER relay
ENV MFR_DB=/data/relay.db PYTHONUNBUFFERED=1
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/v1/health').status == 200 else 1)"
CMD ["python", "-m", "mindflock_relay", "serve"]
