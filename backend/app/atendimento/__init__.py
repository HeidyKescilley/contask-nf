"""Atendimento pelo WhatsApp (Administração > Atendimento).

- Luiza (luiza.py): agente que conversa com leads e clientes 24 horas, pela mesma conexão da Evolution. Vende de
  forma sutil para quem ainda não é cliente e resolve o suporte de quem é. Chama a equipe pelo WhatsApp quando
  não consegue seguir e fica quieta enquanto um humano conversa (até 2 horas sem mensagem humana).
- Gestor (gestor.py): IA interna que, pelo menos uma vez por semana, analisa os leads e as conversas, escreve um
  relatório e sugere follow-ups; também escreve as mensagens de prospecção das listas e dos follow-ups automáticos.
- Fila de envio (envio.py): comunicados, follow-ups, prospecção e cobranças saem um por vez, com intervalo e só no
  horário configurado. Quem responde SAIR não recebe mais mensagens ativas.

IA e chaves próprias (at_provedor / at_config), separadas do assistente de notas. O histórico das conversas é
nosso (at_mensagem); o da Evolution só complementa.
"""
