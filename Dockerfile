FROM node:22-slim AS frontend-builder

WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend ./
RUN npm run build

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY --from=frontend-builder /app/src/ebay_deal_finder/web/static ./src/ebay_deal_finder/web/static

RUN pip install --upgrade pip && pip install .

RUN mkdir -p /app/data

VOLUME ["/app/data"]

EXPOSE 8000

ENTRYPOINT ["ebay-deal-finder"]
CMD ["run"]
