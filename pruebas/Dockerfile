# Runner de pruebas: liviano (solo pytest). Habla con el chatbot por HTTP.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY pruebas/requirements.txt pruebas/requirements.txt
RUN pip install -r pruebas/requirements.txt
COPY pruebas/ pruebas/
CMD ["pytest", "pruebas", "-v"]
