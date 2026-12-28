FROM node:22-slim AS front
WORKDIR /build/front
COPY front/package.json front/package-lock.json ./
RUN npm ci
COPY front/ ./
RUN npm run build

FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml setup.py ./
COPY src/ ./src/
COPY --from=front /build/src/aigm/web/front/ ./src/aigm/web/front/
COPY prompts/ ./prompts/
COPY games/ ./games/
COPY deploy/aigm.toml ./deploy/aigm.toml
COPY --chmod=0755 deploy/docker-entrypoint.sh /usr/local/bin/aigm-entrypoint
RUN pip install --no-cache-dir ".[openai,anthropic,web]" ./games/d20 ./games/d20_dr \
    && groupadd --gid 10001 aigm \
    && useradd --uid 10001 --gid aigm --no-create-home aigm \
    && install -d -o aigm -g aigm /data

ENV AIGM_DATA_DIR=/data \
    PORT=8000 \
    PYTHONUNBUFFERED=1
EXPOSE 8000
ENTRYPOINT ["aigm-entrypoint"]
CMD ["aigm-web"]
