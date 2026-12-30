FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY chisa ./chisa
RUN pip install --no-cache-dir .
ENV CHISA_REGISTRY_DIR=/data/registry
ENV CHISA_REGISTRY_PORT=8765
VOLUME ["/data/registry"]
EXPOSE 8765
CMD ["sh", "-c", "chisa pkg serve --registry $CHISA_REGISTRY_DIR --host 0.0.0.0 --port $CHISA_REGISTRY_PORT"]
