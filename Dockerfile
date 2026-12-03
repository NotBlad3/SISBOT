# Imagen del chatbot (servidor + buscador). Se usa para las pruebas en Docker.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/cache/hf \
    PYTHONPATH=/app

WORKDIR /app

# torch solo para CPU (~200 MB en vez de ~2.5 GB con CUDA).
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

EXPOSE 8000
CMD ["python", "servidor.py"]
