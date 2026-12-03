FROM node:22-slim AS frontend
WORKDIR /build
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m -u 1000 pricewise && mkdir data && chown pricewise:pricewise data
COPY backend/ backend/
COPY examples/ examples/
COPY run.py migrate_legacy.py ./
COPY --from=frontend /build/dist web/dist/
USER pricewise
ENV OPENBLAS_NUM_THREADS=1
EXPOSE 8001
CMD ["python", "run.py", "--host", "0.0.0.0"]
