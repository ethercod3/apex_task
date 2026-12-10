FROM python:3.13-slim AS tooling

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_CREATE=false
RUN pip install --no-cache-dir poetry==1.8.3
WORKDIR /app

FROM tooling AS dependencies
COPY pyproject.toml poetry.lock ./
RUN poetry install --only main --no-root --no-ansi

FROM dependencies AS development
RUN poetry install --with dev --no-root --no-ansi
COPY . .
CMD ["poetry", "run", "pytest"]

FROM dependencies AS runtime
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
RUN useradd --create-home app
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
