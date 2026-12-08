# Use Python 3.11 slim image for a smaller footprint
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    python3-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements files
COPY pyproject.toml uv.lock ./

# Install Python dependencies using uv
RUN pip install --no-cache-dir uv \
    && uv pip install --system . \
    && rm -rf /root/.cache/pip

# Copy the rest of the application
COPY . .

# Set environment variables
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Runs as root: Home Assistant's /data/options.json is root-owned (Compose already ran privileged)
# Set the entrypoint
ENTRYPOINT ["python", "entry.py"]
