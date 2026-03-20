FROM python:3.12-slim

# Install ffmpeg (required for discord.py voice playback)
RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy bot source and assets
COPY bot.py .
COPY sounds/ sounds/
COPY .env .env

CMD ["python", "bot.py"]
