FROM python:3.13-slim AS build
RUN pip install --no-cache-dir uv==0.11.*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN UV_COMPILE_BYTECODE=1 uv sync --frozen --no-dev --python /usr/local/bin/python3

FROM python:3.13-slim AS python
COPY download_python.py /
RUN python /download_python.py /python

FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH=/app/.venv/bin:$PATH
RUN useradd --uid 10003 --no-create-home runner
WORKDIR /app
COPY --from=build /app/.venv .venv
COPY --from=python /python /python
COPY sandbox.py server.py ./
USER runner
EXPOSE 8200
CMD ["python", "server.py"]
