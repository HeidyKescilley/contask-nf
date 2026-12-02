"""Assistente de emissão por conversa: núcleo único para o chat do site, o MCP e, depois, o WhatsApp.

- configuracao.py: provedor, modelo, limites e quem tem acesso (definidos na administração).
- provedores.py: Anthropic (SDK oficial) e os compatíveis com a OpenAI (OpenAI, xAI, DeepSeek, OpenRouter).
- instrucao.py: a instrução do sistema (versionada no código).
- ferramentas.py: o que a LLM pode fazer, sempre dentro do escritório da sessão e com a trava de confirmação.
- conversa.py: o loop da conversa do chat.
"""
