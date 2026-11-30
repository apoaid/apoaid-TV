# ApoAid TV – Server als Docker-Container (Linux, Synology, Raspberry Pi 4/5 …)
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg poppler-utils tzdata && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY server /app/server
COPY client /app/client
COPY gemeinsam /app/gemeinsam
COPY VERSION /app/VERSION
ENV APOAIDTV_DATEN=/daten PYTHONUNBUFFERED=1
VOLUME /daten
WORKDIR /app/server
EXPOSE 80
CMD ["python", "-m", "tvserver"]
