# Contask NF: imagem do sistema (uma instância atende todos os escritórios).
# A chave-mestra (CONTASK_CHAVE_MESTRA) entra só na execução (--env-file), nunca na imagem.
# Build: docker build -t contask-nf .

# 1) Interface
FROM node:24-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 2) Servidor
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CONTASK_HOST=0.0.0.0 \
    CONTASK_PORTA=8765 \
    CONTASK_COOKIE_SECURE=true \
    CONTASK_CADASTRO=fechado \
    CONTASK_EMISSOR_PRODUCAO=false \
    CONTASK_DADOS_DIR=/app/dados \
    CONTASK_FRONTEND_DIST=/app/frontend/dist \
    TZ=America/Sao_Paulo

WORKDIR /app
# bsdtar (libarchive) abre os RAR enviados na importação de XML; Tesseract lê o texto das imagens e PDFs escaneados
# que o assistente recebe
RUN apt-get update && apt-get install -y --no-install-recommends libarchive-tools tesseract-ocr tesseract-ocr-por \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
# Modelo de transcrição dos áudios do assistente, baixado no build: no uso, nada sai do servidor
ENV CONTASK_WHISPER_DIR=/app/modelos/whisper CONTASK_WHISPER_MODELO=small HF_HUB_OFFLINE=1
# A cópia local (modelos/, preenchida pelo deploy/atualizar.sh a partir da imagem em uso) evita depender do Hugging Face,
# que às vezes recusa o download (429). Sem ela, baixa com novas tentativas.
COPY modelos/ /app/modelos/
RUN if ls /app/modelos/whisper/models--Systran--faster-whisper-small/snapshots/*/model.bin >/dev/null 2>&1; then \
      echo "Modelo de transcrição da cópia local"; \
    else \
      for espera in 0 60 180 300 600; do \
        sleep $espera; \
        HF_HUB_OFFLINE=0 python -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8', download_root='/app/modelos/whisper')" && break; \
        [ $espera -eq 600 ] && exit 1; \
      done; \
    fi
COPY backend/ backend/
# Rascunhos dos Termos de Uso e do contrato: ponto de partida da primeira versão (Administração > Termos)
COPY docs/juridico/ docs/juridico/
COPY docs/agente/ docs/agente/
COPY --from=frontend /src/frontend/dist frontend/dist

# Usuário sem privilégios; as pastas montadas devem pertencer ao UID 1000
RUN useradd --uid 1000 --create-home contask \
    && mkdir -p /app/dados /backups \
    && chown -R contask:contask /app/dados /backups /app/modelos
USER contask

EXPOSE 8765
HEALTHCHECK --interval=60s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/ping', timeout=4)"

# Só o Caddy (mesma rede Docker) acessa a porta; ele informa o IP real do cliente.
CMD ["python", "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8765", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]
