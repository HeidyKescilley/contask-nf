# Modelos baixados no build

Cópia local do modelo de transcrição dos áudios do assistente (faster-whisper "small"), para o build da imagem
não depender do Hugging Face, que às vezes recusa o download ("429 Too Many Requests").

- `deploy/atualizar.sh` copia `whisper/` da imagem em uso para cá antes de cada build, se ainda não estiver aqui.
- O Dockerfile copia esta pasta para `/app/modelos` e só baixa o modelo se ele não veio (com novas tentativas).
- O conteúdo não vai para o git (`.gitignore`); só este arquivo.
