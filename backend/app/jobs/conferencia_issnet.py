"""Conferência das NFS-e do ISSNet do DF numa exportação: o que veio só pelo ISSNet e o que pode estar faltando.

Só lê o banco. O que a busca do ISSNet (app.jobs.issnet) já anotou entra aqui:
- nota com origem "issnet": o ISSNet entregou e o Portal Nacional (ADN) nunca entregou. Em 27/12/2026, numa amostra
  de 30 dessas notas, a Sefin Nacional respondeu 404 para todas: elas também não estão na API nacional;
- número pulado na sequência das emitidas no ISSNet (chave 53001081...): o Contask não tem nota com esse número.
  Se a busca já pediu o número ao ISSNet e ele não devolveu (`numeros_faltando`), o ISSNet também não tem;
- o que impede a conferência: sem autorização, sem a inscrição no CF/DF e a consulta das recebidas que o ISSNet não
  responde (E232).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Empresa, IssnetSync, Nota

from . import issnet

CHAVE_DF = "5300108"
MAX_PULADOS = 200  # mais que isso não é numeração em sequência
BRASILIA = timezone(timedelta(hours=-3))


@dataclass
class ConferenciaIssnet:
    aplica: bool
    so_issnet: list[Nota] = field(default_factory=list)
    pulados_sem_nota: list[int] = field(default_factory=list)   # o ISSNet também não devolveu
    pulados_a_conferir: list[int] = field(default_factory=list)  # ainda não pedidos ao ISSNet
    avisos: list[str] = field(default_factory=list)
    situacao: str = ""

    @property
    def tem_risco(self) -> bool:
        """Há nota que pode estar faltando no Contask."""
        return bool(self.pulados_a_conferir or self.avisos)

    def linhas(self) -> list[str]:
        """Texto para os relatórios."""
        saida = [f"Busca no ISSNet: {self.situacao}"] if self.situacao else []
        if self.so_issnet:
            saida.append(f"{len(self.so_issnet)} nota(s) só vieram pelo ISSNet: não estão no Portal Nacional nem na "
                         "API nacional (estão no ZIP como as demais)")
        if self.pulados_a_conferir:
            saida.append("Números pulados nas notas emitidas, ainda não conferidos no ISSNet: "
                         + _numeros(self.pulados_a_conferir))
        if self.pulados_sem_nota:
            saida.append("Números pulados que o ISSNet também não tem (numeração pulada, não é nota faltando): "
                         + _numeros(self.pulados_sem_nota))
        return saida + self.avisos


def _numeros(nums: list[int]) -> str:
    texto = ", ".join(map(str, nums[:40]))
    return texto + (f" e mais {len(nums) - 40}" if len(nums) > 40 else "")


def _faltando(s: IssnetSync | None) -> set[int]:
    return {int(x) for x in (s.numeros_faltando or "").replace(" ", "").split(",") if x.isdigit()} if s else set()


def conferir(db: Session, e: Empresa, notas: list[Nota], *, prestados: bool = True,
             tomados: bool = True) -> ConferenciaIssnet:
    """`notas`: as da exportação. `prestados`/`tomados`: o que a exportação pediu."""
    do_df = issnet.eh_do_df(e, db) or any((n.chave or "").startswith(CHAVE_DF) for n in notas)
    s = db.get(IssnetSync, e.id)
    c = ConferenciaIssnet(aplica=do_df or bool(s and s.recebidas_falha_desde))
    if not c.aplica:
        return c
    c.so_issnet = [n for n in notas if n.origem == issnet.ORIGEM]
    if s is None or s.situacao == "nunca":
        c.situacao = "ainda não rodou"
    elif s.ultima_busca_em:
        c.situacao = f"última busca completa em {issnet._utc(s.ultima_busca_em).astimezone(BRASILIA):%d/%m/%Y %H:%M}"
    else:
        c.situacao = {"sem_autorizacao": "sem autorização", "erro": "com erro", "buscando": "buscando agora"}.get(
            s.situacao, s.situacao)

    if prestados and do_df:
        nums = sorted({int(n.numero) for n in notas if n.papel == "prestada" and (n.numero or "").isdigit()
                       and (n.chave or "").startswith(issnet.CHAVE_ISSNET)})
        if len(nums) > 1 and nums[-1] - nums[0] - len(nums) < MAX_PULADOS:
            faixa = [str(x) for x in range(nums[0], nums[-1] + 1) if x not in set(nums)]
            # Pode estar no Contask fora do filtro (outra data, outro status)
            tem = {int(x) for x in db.scalars(select(Nota.numero).where(
                Nota.empresa_id == e.id, Nota.papel == "prestada", Nota.numero.in_(faixa))) if x and x.isdigit()}
            pulados = [int(x) for x in faixa if int(x) not in tem]
            sem = _faltando(s)
            c.pulados_sem_nota = [x for x in pulados if x in sem]
            c.pulados_a_conferir = [x for x in pulados if x not in sem]

    if s is None or s.situacao == "nunca":
        c.avisos.append("A busca no ISSNet ainda não rodou para esta empresa: notas que não chegaram ao Portal "
                        "Nacional podem estar faltando.")
    elif s.situacao == "sem_autorizacao":
        c.avisos.append("Sem autorização para consultar o ISSNet: notas que não chegaram ao Portal Nacional podem "
                        "estar faltando.")
    if prestados and do_df and s is not None and s.falta_inscricao and not issnet.eh_simples(e):
        c.avisos.append("Falta a inscrição no CF/DF: as notas emitidas no ISSNet não foram conferidas.")
    if tomados and s is not None and s.recebidas_falha_desde:
        c.avisos.append(f"O ISSNet não responde a consulta das notas recebidas desde "
                        f"{s.recebidas_falha_desde:%d/%m/%Y} (erro E232 do ISSNet): as recebidas que não chegaram ao "
                        "Portal Nacional não puderam ser conferidas. Confira no portal do ISSNet.")
    elif s is not None and s.situacao == "erro" and s.ultimo_erro:
        c.avisos.append(f"A última busca no ISSNet falhou: {s.ultimo_erro}")
    return c
