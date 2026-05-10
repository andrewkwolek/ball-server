FROM python:3.11-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
        libsdl2-2.0-0 \
        libsrtp2-1 \
        libopus0 \
        libvpx7 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server/ ./server/
COPY client/ ./client/

ENV SDL_VIDEODRIVER=dummy
ENV PYTHONUNBUFFERED=1

EXPOSE 4000/tcp
EXPOSE 4433/udp

CMD ["python", "-m", "server.server"]