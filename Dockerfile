# Almanac: records the distributor's live ticks from Redis into QuestDB.
#
# Normally started by docker-compose.yaml in the farmer repo, on the "farm" Docker
# network, so config.yaml there uses questdb host "questdb" and redis host "redis".
#
# Build:
#   docker build -t almanac .
#
# Run standalone (config.yaml is mounted at runtime, never baked in):
#   docker run -d --name almanac --network host \
#     -v "$PWD/config.yaml:/app/config.yaml:ro" \
#     almanac --config config.yaml --level info
#
# docker stop sends SIGTERM, which subscribe.py handles like Ctrl+C: it flushes
# buffered rows to QuestDB before exiting.

# Build stage: dependencies into a virtualenv
FROM python:3.12-slim AS build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Dependencies only; the code is copied into the runtime stage and imported from
# /app (PYTHONPATH), so a code change doesn't reinstall them
WORKDIR /build
COPY pyproject.toml ./
RUN pip install --no-cache-dir --upgrade pip setuptools \
    && python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']))" > requirements.txt \
    && pip install --no-cache-dir -r requirements.txt

# Runtime stage
FROM python:3.12-slim

COPY --from=build /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN useradd --create-home --uid 1000 almanac
WORKDIR /app
COPY --chown=almanac:almanac . .
USER almanac

ENTRYPOINT ["python", "entrypoints/subscribe.py"]
CMD ["--config", "config.yaml", "--level", "info"]
