# The 3D fight view (D-259): Godot stays in this stage, only the built files go on.
FROM python:3.12-slim AS view
COPY fight3d/ /fight3d/
RUN python /fight3d/build.py --out /built

FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml setup.py ./
COPY src/ ./src/
COPY --from=view /built/ ./src/aigm/web/fight3d/
COPY prompts/ ./prompts/
COPY deploy/aigm.toml ./deploy/aigm.toml
COPY --chmod=0755 deploy/docker-entrypoint.sh /usr/local/bin/aigm-entrypoint
RUN pip install --no-cache-dir ".[openai,anthropic,web]" \
    && groupadd --gid 10001 aigm \
    && useradd --uid 10001 --gid aigm --no-create-home aigm \
    && install -d -o aigm -g aigm /data

ENV AIGM_DATA_DIR=/data \
    PORT=8000 \
    PYTHONUNBUFFERED=1
EXPOSE 8000
ENTRYPOINT ["aigm-entrypoint"]
CMD ["aigm-web"]
