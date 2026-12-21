FROM python:3.12-slim
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /usr/local/bin/uv
COPY requirements.txt ./
RUN uv pip install --system --no-cache --no-build --require-hashes -r requirements.txt && uv pip install --system --no-cache --no-build pip==26.3.1
COPY pyproject.toml ./
COPY rackledger ./rackledger
COPY migrations ./migrations
COPY alembic.ini ./
RUN uv pip install --system --no-cache --no-deps --no-build-isolation . && useradd --create-home --uid 10001 rackledger
USER rackledger
ENV RACKLEDGER_HOST=0.0.0.0
EXPOSE 8000
CMD ["rackledger-serve"]
