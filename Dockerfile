FROM python:3.12-slim
LABEL org.opencontainers.image.title="RackLedger" \
      org.opencontainers.image.description="Auditable deployment history for servers" \
      org.opencontainers.image.source="https://github.com/ahmershahdev/rackledger" \
      org.opencontainers.image.url="https://rackledger.ahmershah.dev/" \
      org.opencontainers.image.documentation="https://github.com/ahmershahdev/rackledger/wiki" \
      org.opencontainers.image.licenses="Apache-2.0" \
      io.artifacthub.package.license="Apache-2.0" \
      io.artifacthub.package.category="monitoring-logging" \
      io.artifacthub.package.keywords="deployment,history,openstack,observability" \
      io.artifacthub.package.maintainers='[{"name":"Ahmer Shah","email":"support@ahmershah.dev"}]'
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
ENV RACKLEDGER_DATABASE_URL=sqlite:////tmp/rackledger.db
EXPOSE 8000
CMD ["rackledger-serve"]
