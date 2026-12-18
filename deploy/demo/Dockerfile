# Demonstração online: a imagem do sistema mais as empresas fictícias de ferramentas/demos.
# Contexto montado por construir_demo (deploy/comum.sh); roda sem segredos, sem volume e sem internet.
FROM contask-nf
COPY backend/tests/__init__.py backend/tests/adn_simulado.py backend/tests/certs.py backend/tests/
COPY ferramentas/demos/instancia.py ferramentas/demos/
ENV DEMOS_PORTA=8765 DEMOS_DIR=/tmp/demo HOME=/tmp
HEALTHCHECK --interval=60s --timeout=5s --start-period=180s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/demo', timeout=4)"
CMD ["python", "ferramentas/demos/instancia.py"]
