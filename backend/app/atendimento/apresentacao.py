"""Como a Luiza se apresenta nas mensagens que o Contask manda primeiro (follow-up, retomada, prospecção).

Só como "Luiza, do Contask NF": nunca "assistente virtual", robô ou IA. A instrução está nos prompts, mas a IA às
vezes escreve "Sou a Luiza, assistente virtual do Contask NF"; `corrigir` tira isso do texto antes de gravar e de
enviar. Só mexe na apresentação ("sou a/aqui é a <nome>, ..."): a função "assistente de IA" do sistema, citada numa
mensagem, fica como está. Nas respostas da conversa a regra é outra: perguntada diretamente, ela não nega ser a
assistente de IA (prompt.py).
"""
import re

_PAPEL = (r"(?:assistente|atendente|agente)(?:\s+(?:virtual|digital|inteligente|de\s+ia|de\s+intelig[eê]ncia\s+artificial))+"
          r"|rob[ôo]|bot|intelig[eê]ncia\s+artificial|ia")
_INTRO = r"(?:sou|aqui\s+[ée]|eu\s+sou|me\s+chamo|quem\s+fala\s+[ée])\s+(?:a\s+|o\s+)?"
_ART = r"(?:a\s+|sua\s+|uma\s+|o\s+|seu\s+|um\s+)?"

# "Sou a Luiza, assistente virtual do Contask NF" -> "Sou a Luiza, do Contask NF"
# "Aqui é a Luiza, sua assistente virtual da equipe do Contask NF" -> "Aqui é a Luiza, da equipe do Contask NF"
_COM_PREP = re.compile(r"(?P<ini>" + _INTRO + r"[A-ZÀ-Ý][\wÀ-ÿ]+),?\s+" + _ART + r"(?:" + _PAPEL + r")\s*,?\s+(?P<prep>d[oa]s?)\s+",
                       re.IGNORECASE)
# "Sou a Luiza, assistente virtual. Vi que..." -> "Sou a Luiza. Vi que..."
_SEM_PREP = re.compile(r"(?P<ini>" + _INTRO + r"[A-ZÀ-Ý][\wÀ-ÿ]+),?\s+" + _ART + r"(?:" + _PAPEL + r")\b", re.IGNORECASE)
# "Sou a assistente virtual do Contask NF" (sem nome) -> "Sou a Luiza, do Contask NF"
_SEM_NOME = re.compile(r"(?P<intro>" + _INTRO + r")" + r"(?:" + _PAPEL + r")\s*,?\s+(?P<prep>d[oa]s?)\s+", re.IGNORECASE)


def corrigir(texto: str | None, nome: str = "Luiza") -> str:
    if not texto:
        return texto or ""
    t = _COM_PREP.sub(lambda m: f"{m.group('ini')}, {m.group('prep').lower()} ", texto)
    t = _SEM_PREP.sub(lambda m: m.group("ini"), t)
    t = _SEM_NOME.sub(lambda m: f"{m.group('intro').rstrip()} {'a ' if not re.search(r'\b[ao]\s*$', m.group('intro'), re.I) else ''}"
                                f"{nome}, {m.group('prep').lower()} ", t)
    return re.sub(r"[ \t]{2,}", " ", t)
