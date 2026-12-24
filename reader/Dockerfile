FROM python:3.13-slim AS build
RUN pip install --no-cache-dir uv==0.11.*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN UV_COMPILE_BYTECODE=1 uv sync --frozen --no-dev --python /usr/local/bin/python3

FROM python:3.13-slim AS model
COPY download_model.py /
RUN python /download_model.py /model

FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH=/app/.venv/bin:$PATH
RUN useradd --uid 10002 --no-create-home reader
WORKDIR /app
COPY --from=build /app/.venv .venv
COPY --from=model /model /model
COPY embed.py extract.py server.py ./
USER reader
EXPOSE 8100
CMD ["python", "server.py"]
