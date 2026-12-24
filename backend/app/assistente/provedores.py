"""Provedores de LLM. Dois adaptadores atendem os cinco provedores:

- Anthropic (Claude): SDK oficial `anthropic`.
- OpenAI, xAI (Grok), DeepSeek e OpenRouter: SDK `openai`, com a URL base de cada um.

O loop de ferramentas roda no nosso servidor (as ferramentas mexem no banco e no certificado, que não saem daqui).
Cada adaptador guarda as mensagens do turno no formato do provedor (inclusive os blocos de raciocínio do Claude,
que precisam voltar no mesmo turno). Entre turnos, o histórico é só texto (usuario/assistente/resumo).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Callable, Protocol

PROVEDORES: dict[str, dict] = {
    "openai": {"nome": "OpenAI (ChatGPT)", "tipo": "openai", "base_url": None, "visao": True},
    "anthropic": {"nome": "Anthropic (Claude)", "tipo": "anthropic", "base_url": None, "visao": True},
    "xai": {"nome": "xAI (Grok)", "tipo": "openai", "base_url": "https://api.x.ai/v1"},
    "deepseek": {"nome": "DeepSeek", "tipo": "openai", "base_url": "https://api.deepseek.com",
                 "aviso": "A API oficial da DeepSeek processa os dados na China. Para dados reais de clientes, prefira o "
                          "modelo pelo OpenRouter com um provedor hospedado em outro país."},
    "openrouter": {"nome": "OpenRouter", "tipo": "openai", "base_url": "https://openrouter.ai/api/v1"},
}

TIMEOUT = 60
MAX_TOKENS = 4000


class ErroProvedor(Exception):
    """Mensagem segura (sem chave) para mostrar na administração."""


@dataclass
class Chamada:
    id: str
    nome: str
    args: dict


@dataclass
class Passo:
    texto: str
    chamadas: list[Chamada] = field(default_factory=list)
    tokens_entrada: int = 0  # todos os tokens de entrada, inclusive os lidos do cache
    tokens_saida: int = 0
    tokens_cache: int | None = None  # parte da entrada que veio do cache (None = o provedor não informou)


class Dialogo(Protocol):
    def passo(self) -> Passo: ...
    def resultados(self, itens: list[tuple[str, str]]) -> None: ...


def aceita_imagem(provedor: str | None) -> bool:
    return bool(PROVEDORES.get(provedor or "", {}).get("visao"))


def _b64(dados: bytes) -> str:
    import base64
    return base64.b64encode(dados).decode("ascii")


def _historico_alternado(historico: list[tuple[str, str]]) -> list[dict]:
    """[(papel, texto)] com papel user|assistant: junta mensagens seguidas do mesmo papel e começa pelo usuário."""
    msgs: list[dict] = []
    for papel, texto in historico:
        if not texto:
            continue
        if msgs and msgs[-1]["role"] == papel:
            msgs[-1]["content"] += "\n\n" + texto
        else:
            msgs.append({"role": papel, "content": texto})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return msgs


def _erro(ex: Exception) -> ErroProvedor:
    status = getattr(ex, "status_code", None)
    nome = type(ex).__name__
    if status == 401:
        return ErroProvedor("O provedor recusou a chave (401).")
    if status == 429:
        return ErroProvedor("O provedor limitou as chamadas (429). Tente de novo em instantes.")
    if status:
        return ErroProvedor(f"O provedor respondeu com erro {status} ({nome}).")
    return ErroProvedor(f"Falha ao falar com o provedor ({nome}).")


class DialogoAnthropic:
    def __init__(self, chave: str, modelo: str, esforco: str | None, sistema: str, ferramentas: list[dict],
                 historico: list[tuple[str, str]]):
        import anthropic
        self._cli = anthropic.Anthropic(api_key=chave, timeout=TIMEOUT, max_retries=2)
        self._modelo, self._esforco, self._sistema = modelo, esforco, sistema
        self._tools = [{"name": f["name"], "description": f["description"], "input_schema": f["schema"]}
                       for f in ferramentas]
        self._msgs = _historico_alternado(historico)

    def anexar_imagens(self, imagens: list[bytes]) -> None:
        """Imagens (JPEG) enviadas nesta mensagem: vão junto com o texto, antes dele."""
        if not imagens or not self._msgs or self._msgs[-1]["role"] != "user":
            return
        texto = self._msgs[-1]["content"]
        self._msgs[-1]["content"] = [
            *({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _b64(i)}} for i in imagens),
            {"type": "text", "text": texto}]

    def passo(self) -> Passo:
        kw = {"model": self._modelo, "max_tokens": MAX_TOKENS, "system": self._sistema, "messages": self._msgs}
        if self._tools:
            kw["tools"] = self._tools
        if self._esforco:
            kw["output_config"] = {"effort": self._esforco}
        try:
            r = self._cli.messages.create(**kw)
        except Exception as ex:  # noqa: BLE001
            raise _erro(ex) from None
        self._msgs.append({"role": "assistant", "content": r.content})
        texto = "".join(b.text for b in r.content if b.type == "text").strip()
        chamadas = [Chamada(b.id, b.name, dict(b.input or {})) for b in r.content if b.type == "tool_use"]
        u = r.usage
        lidos = getattr(u, "cache_read_input_tokens", None) or 0
        gravados = getattr(u, "cache_creation_input_tokens", None) or 0
        return Passo(texto, chamadas, (u.input_tokens or 0) + lidos + gravados, u.output_tokens or 0, lidos)

    def resultados(self, itens: list[tuple[str, str]]) -> None:
        self._msgs.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": i, "content": c} for i, c in itens]})


class DialogoOpenAI:
    def __init__(self, chave: str, modelo: str, esforco: str | None, sistema: str, ferramentas: list[dict],
                 historico: list[tuple[str, str]], base_url: str | None = None):
        import openai
        # A OpenAI usa max_completion_tokens; xAI, DeepSeek e OpenRouter, o clássico max_tokens
        self._campo_max = "max_completion_tokens" if base_url is None else "max_tokens"
        self._cli = openai.OpenAI(api_key=chave, base_url=base_url, timeout=TIMEOUT, max_retries=2)
        self._modelo, self._esforco = modelo, esforco
        self._tools = [{"type": "function", "function": {"name": f["name"], "description": f["description"],
                                                          "parameters": f["schema"]}} for f in ferramentas]
        self._msgs: list[dict] = [{"role": "system", "content": sistema}, *_historico_alternado(historico)]

    def anexar_imagens(self, imagens: list[bytes]) -> None:
        if not imagens or self._msgs[-1]["role"] != "user":
            return
        texto = self._msgs[-1]["content"]
        self._msgs[-1]["content"] = [{"type": "text", "text": texto}, *(
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{_b64(i)}"}} for i in imagens)]

    def passo(self) -> Passo:
        kw = {"model": self._modelo, "messages": self._msgs, self._campo_max: MAX_TOKENS}
        if self._tools:
            kw["tools"] = self._tools
        if self._esforco:
            kw["reasoning_effort"] = self._esforco
        try:
            r = self._cli.chat.completions.create(**kw)
        except Exception as ex:  # noqa: BLE001
            raise _erro(ex) from None
        m = r.choices[0].message
        chamadas = []
        for tc in m.tool_calls or []:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {"_invalido": True}
            chamadas.append(Chamada(tc.id, tc.function.name, args if isinstance(args, dict) else {}))
        msg: dict = {"role": "assistant", "content": m.content or ""}
        if m.tool_calls:
            msg["tool_calls"] = [{"id": tc.id, "type": "function",
                                  "function": {"name": tc.function.name, "arguments": tc.function.arguments or "{}"}}
                                 for tc in m.tool_calls]
        self._msgs.append(msg)
        u = r.usage
        return Passo((m.content or "").strip(), chamadas, (u.prompt_tokens if u else 0) or 0,
                     (u.completion_tokens if u else 0) or 0, tokens_em_cache(u))

    def resultados(self, itens: list[tuple[str, str]]) -> None:
        for i, c in itens:
            self._msgs.append({"role": "tool", "tool_call_id": i, "content": c})


def tokens_em_cache(u) -> int | None:
    """Tokens de entrada lidos do cache: a DeepSeek informa `prompt_cache_hit_tokens`; OpenAI, xAI e OpenRouter,
    `prompt_tokens_details.cached_tokens`."""
    if u is None:
        return None
    v = getattr(u, "prompt_cache_hit_tokens", None)
    if v is None and getattr(u, "model_extra", None):
        v = u.model_extra.get("prompt_cache_hit_tokens")
    if v is None:
        det = getattr(u, "prompt_tokens_details", None)
        v = getattr(det, "cached_tokens", None) if det is not None else None
    return int(v) if v is not None else None


def _criar(provedor: str, chave: str, modelo: str, esforco: str | None, sistema: str, ferramentas: list[dict],
           historico: list[tuple[str, str]]) -> Dialogo:
    meta = PROVEDORES.get(provedor)
    if meta is None:
        raise ErroProvedor("Provedor desconhecido.")
    if meta["tipo"] == "anthropic":
        return DialogoAnthropic(chave, modelo, esforco, sistema, ferramentas, historico)
    return DialogoOpenAI(chave, modelo, esforco, sistema, ferramentas, historico, meta["base_url"])


# Injetável nos testes (LLM roteirizada)
FabricaDialogo = Callable[[str, str, str, "str | None", str, list, list], Dialogo]
fabrica_dialogo: FabricaDialogo = _criar


def listar_modelos(provedor: str, chave: str) -> list[str]:
    """Modelos que a chave enxerga (serve também de teste de conexão: não gasta tokens)."""
    meta = PROVEDORES.get(provedor)
    if meta is None:
        raise ErroProvedor("Provedor desconhecido.")
    try:
        if meta["tipo"] == "anthropic":
            import anthropic
            cli = anthropic.Anthropic(api_key=chave, timeout=20, max_retries=1)
            ids = [m.id for m in cli.models.list(limit=100)]
        else:
            import openai
            cli = openai.OpenAI(api_key=chave, base_url=meta["base_url"], timeout=20, max_retries=1)
            ids = [m.id for m in cli.models.list()]
    except ErroProvedor:
        raise
    except Exception as ex:  # noqa: BLE001
        raise _erro(ex) from None
    return sorted(set(ids))


# Injetável nos testes
fabrica_modelos: Callable[[str, str], list[str]] = listar_modelos
