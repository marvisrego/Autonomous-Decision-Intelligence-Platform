FROM python:3.12-slim-bookworm
WORKDIR /app
COPY requirements/core.lock requirements/core.lock
RUN pip install --no-cache-dir --require-hashes -r requirements/core.lock
COPY pyproject.toml ./
COPY backend ./backend
RUN pip install --no-cache-dir --no-deps . && useradd --create-home aegis && mkdir /app/artifacts /app/.local && chown -R aegis:aegis /app
USER aegis
ENV APP_ENV=production EXECUTION_MODE=mock
EXPOSE 8000
CMD ["uvicorn", "aegis.api:app", "--host", "0.0.0.0", "--port", "8000"]
