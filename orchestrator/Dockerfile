FROM python:3.11-slim

# Install system dependencies
RUN apt-get update && apt-get install -y \
    ffmpeg \
    libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Copy requirements first for better caching
COPY requirements.txt .

# Install CPU-only torch first. The default PyPI wheel for Linux pulls in several GB of
# CUDA packages; the requirement from sentence-transformers is already satisfied after this.
RUN pip install --no-cache-dir "torch==2.*" --index-url https://download.pytorch.org/whl/cpu

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code as the `orchestrator` package
COPY . ./orchestrator

# Create necessary directories
RUN mkdir -p /models /data /intents /app/logs

# Expose port
EXPOSE 8000

# Run the application
CMD ["uvicorn", "orchestrator.app:app", "--host", "0.0.0.0", "--port", "8000"]
