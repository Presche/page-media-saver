FROM node:22-bookworm-slim AS javascript

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=javascript /usr/local/bin/node /usr/local/bin/node
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py providers.py public_network.py ./
COPY static/ static/
USER 65534:65534
EXPOSE 8765
ENTRYPOINT ["python", "-B", "app.py"]
CMD ["--lan"]
