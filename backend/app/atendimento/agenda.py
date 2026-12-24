"""Agenda do atendimento: retomadas (follow-ups), retornos combinados, marcos do teste e comunicados agendados.

Aparece em Administração > Atendimento > Agenda e num link .ics que a equipe assina no Google Agenda, no Outlook ou
no calendário do celular (o link tem um segredo próprio, guardado cifrado; trocar o link desliga o antigo). O
calendário lê o link de tempos em tempos: o Google Agenda costuma atualizar em algumas horas.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.atendimento import cadencia, contatos
from app.core import escritorios as regras
from app.models import AtComunicado, AtContato, AtFollowup, agora

ROTULO_ORIGEM = {"combinado": "Retorno combinado", "cadencia": "Cadência do playbook", "luiza": "Retomada da Luiza",
                 "ia": "Sugestão do gestor", "equipe": "Retomada da equipe", "regra": "Retomada"}


def _utc(dt):
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def eventos(db: Session, de: date, ate: date) -> list[dict]:
    inicio = datetime.combine(de, time.min, regras.BRASILIA)
    fim = datetime.combine(ate + timedelta(days=1), time.min, regras.BRASILIA)
    saida = []
    for f in db.scalars(select(AtFollowup).where(AtFollowup.situacao.in_(("sugerido", "agendado", "na_fila", "enviado")),
                                                 AtFollowup.quando >= inicio, AtFollowup.quando < fim)):
        c = db.get(AtContato, f.contato_id)
        momento = _utc(f.enviado_em if f.situacao == "enviado" and f.enviado_em else f.quando)
        saida.append({"id": f"f{f.id}", "tipo": "combinado" if f.origem == "combinado" else "followup",
                      "inicio": momento, "dia_inteiro": False, "contato_id": f.contato_id,
                      "titulo": f"{ROTULO_ORIGEM.get(f.origem, 'Retomada')}: {contatos.nome(c) if c else '?'}",
                      "detalhe": f"{f.motivo or ''}\n\n{f.texto}".strip(), "situacao": f.situacao,
                      "telefone": c.telefone if c else None})
    for m in cadencia.proximos_marcos(db, ate):
        if m["dia"] >= de:
            saida.append({"id": f"m{m['contato_id']}-{m['titulo']}", "tipo": "marco", "inicio": m["dia"],
                          "dia_inteiro": True, "contato_id": m["contato_id"], "titulo": f"{m['titulo']}: {m['nome']}",
                          "detalhe": m["detalhe"], "situacao": "previsto", "telefone": None})
    for com in db.scalars(select(AtComunicado).where(AtComunicado.situacao == "agendado",
                                                     AtComunicado.agendado_para >= inicio, AtComunicado.agendado_para < fim)):
        saida.append({"id": f"c{com.id}", "tipo": "comunicado", "inicio": _utc(com.agendado_para), "dia_inteiro": False,
                      "contato_id": None, "titulo": f"Comunicado: {com.titulo}", "detalhe": com.texto[:500],
                      "situacao": com.situacao, "telefone": None})
    for c in db.scalars(select(AtContato).where(AtContato.precisa_humano.is_(True))):
        saida.append({"id": f"h{c.id}", "tipo": "humano", "inicio": agora().astimezone(regras.BRASILIA).date(),
                      "dia_inteiro": True, "contato_id": c.id, "titulo": f"Esperando humano: {contatos.nome(c)}",
                      "detalhe": c.motivo_humano or "", "situacao": "aberto", "telefone": c.telefone})

    def chave(e):
        v = e["inicio"]
        return datetime.combine(v, time.min, regras.BRASILIA) if isinstance(v, date) and not isinstance(v, datetime) else v
    return sorted(saida, key=chave)


def _esc(t: str) -> str:
    return (t or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _linhas(texto: str) -> list[str]:
    """Quebra as linhas em 75 octetos (RFC 5545)."""
    saida, b = [], texto.encode("utf-8")
    while len(b) > 75:
        corte = 75 if not saida else 74
        while corte > 0 and (b[corte] & 0xC0) == 0x80:
            corte -= 1
        saida.append(b[:corte].decode("utf-8"))
        b = b[corte:]
    saida.append(b.decode("utf-8"))
    return [saida[0]] + [" " + s for s in saida[1:]]


def ics(db: Session, painel_url: str = "") -> str:
    hoje = agora().astimezone(regras.BRASILIA).date()
    linhas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Contask NF//Atendimento//PT-BR", "CALSCALE:GREGORIAN",
              "METHOD:PUBLISH", "X-WR-CALNAME:Contask NF · Atendimento", "X-WR-TIMEZONE:America/Sao_Paulo",
              "REFRESH-INTERVAL;VALUE=DURATION:PT1H"]
    carimbo = agora().strftime("%Y%m%dT%H%M%SZ")
    for e in eventos(db, hoje - timedelta(days=30), hoje + timedelta(days=60)):
        linhas += ["BEGIN:VEVENT", f"UID:{e['id']}@atendimento.contasknf.com.br", f"DTSTAMP:{carimbo}"]
        v = e["inicio"]
        if e["dia_inteiro"]:
            linhas += [f"DTSTART;VALUE=DATE:{v:%Y%m%d}", f"DTEND;VALUE=DATE:{v + timedelta(days=1):%Y%m%d}"]
        else:
            u = v.astimezone(timezone.utc)
            linhas += [f"DTSTART:{u:%Y%m%dT%H%M%SZ}", f"DTEND:{u + timedelta(minutes=15):%Y%m%dT%H%M%SZ}"]
        detalhe = e["detalhe"] + (f"\n\nWhatsApp: +{e['telefone']}" if e.get("telefone") else "")
        if painel_url and e.get("contato_id"):
            detalhe += f"\n{painel_url}?contato={e['contato_id']}"
        linhas += _linhas(f"SUMMARY:{_esc(e['titulo'])}") + _linhas(f"DESCRIPTION:{_esc(detalhe)}")
        if e["situacao"] == "enviado":
            linhas.append("STATUS:CONFIRMED")
        linhas.append("END:VEVENT")
    linhas.append("END:VCALENDAR")
    return "\r\n".join(linhas) + "\r\n"
