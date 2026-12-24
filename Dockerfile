# Stage 1: Build React + TypeScript Frontend
FROM node:22-alpine AS web-builder
WORKDIR /build/web
COPY web/package.json web/package-lock.json* ./
RUN npm install --no-audit --no-fund
COPY web/ ./
RUN npm run build

# Stage 2: Production Python Runtime (Render & Hugging Face Spaces compatible)
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    JFU_PUBLIC_DEMO=1 \
    JFU_DEMO_LOGIN=1 \
    PORT=7860

RUN useradd -m -u 1000 appuser
WORKDIR /app

COPY requirements.txt pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.txt ./
COPY engine/ ./engine/
COPY cli/ ./cli/
COPY server/ ./server/
COPY examples/ ./examples/
COPY --from=web-builder /build/web/dist ./web/dist

RUN pip install --no-cache-dir -r requirements.txt && \
    pip install --no-cache-dir --no-deps -e . && \
    chown -R appuser:appuser /app

USER appuser
EXPOSE 7860

CMD ["sh", "-c", "jfu serve examples/demo-shop --host 0.0.0.0 --port ${PORT:-7860}"]
