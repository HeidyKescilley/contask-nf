"""E-mails automáticos de aviso.

- Administradores: passou de 27 horas sem backup novo, ou a cópia dos backups para fora do servidor falhou.
- Administradores e equipe: mudança na documentação técnica da NFS-e (uma checagem por dia, jobs/leiaute_nfse.py).
- Clientes no teste: fim do teste chegando (3 dias antes) e teste vencido (1 e 7 dias depois), com a oferta de
  30% na primeira mensalidade (app/pagamento/oferta.py).
- Clientes: resumo das pendências do fechamento, só para quem pediu na tela: diário em dia útil ou às
  segundas-feiras. Sem nada a resolver, não sai e-mail.
Cada e-mail tem uma chave em `aviso_enviado` e por isso não se repete, nem quando o servidor reinicia.
"""
from __future__ import annotations

import html
import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import fechamento
from app.core import email
from app.core.config import config
from app.core.escritorios import bloqueado
from app.models import AvisoEnviado, Usuario, agora
from app.tools.backup import NOME

log = logging.getLogger("contask.alertas")

BRASILIA = timezone(timedelta(hours=-3))
INTERVALO_S = 1800
HORA_RESUMO = 8
LIMITE_BACKUP = timedelta(hours=27)
MAX_EMPRESAS = 15


def problema_do_backup(pasta: Path, momento: datetime | None = None) -> str | None:
    arquivos = [p for p in pasta.glob("contask_backup_*.zip") if NOME.match(p.name)] if pasta.is_dir() else []
    if not arquivos:
        return "Não há nenhum backup na pasta do servidor."
    ultimo = max(datetime.fromtimestamp(p.stat().st_mtime, timezone.utc) for p in arquivos)
    if (momento or agora()) - ultimo > LIMITE_BACKUP:
        return f"O último backup é de {ultimo.astimezone(BRASILIA):%d/%m/%Y às %H:%M}. O backup diário não rodou."
    if (pasta / "copia_externa.erro").exists():
        return "O backup foi feito, mas a cópia para fora do servidor falhou."
    return None


def _marcar(db: Session, chave: str) -> None:
    db.add(AvisoEnviado(chave=chave))
    db.commit()


def vigiar_backup(db: Session, momento: datetime | None = None) -> bool:
    """Avisa os administradores, no máximo uma vez por dia. Devolve se enviou."""
    pasta = config().backups_dir
    if pasta is None:
        return False
    momento = momento or agora()
    problema = problema_do_backup(pasta, momento)
    chave = f"backup:{momento.astimezone(BRASILIA):%Y-%m-%d}"
    if problema is None or db.get(AvisoEnviado, chave) is not None:
        return False
    log.error("Backup: %s", problema)
    destinos = list(db.scalars(select(Usuario.email).where(Usuario.admin_sistema.is_(True), Usuario.ativo.is_(True))))
    if not destinos or not email.configurado():
        return False
    email.enviar(destinos, "Contask NF: problema no backup do servidor",
                 f"{problema}\n\nNo servidor, veja /var/log/contask-backup.log e rode:\n"
                 "bash /opt/contask/codigo/deploy/backup.sh\n")
    _marcar(db, chave)
    return True


def montar_resumo(d: dict, nome: str, base: str) -> tuple[str, str, str] | None:
    """(assunto, texto, html) ou None quando não há nada a resolver."""
    def vence(i: dict) -> bool:
        return any(p["codigo"] == "certificado_vence" for p in i["pendencias"])

    def motivo(i: dict) -> str:
        partes = [p["texto"] for p in i["pendencias"] if p["nivel"] == "impede" or p["codigo"] == "certificado_vence"]
        if i["situacao"] == "mudou":
            partes.insert(0, f"Mudou depois de concluída: {', '.join(i['fechamento']['mudancas'])}.")
        return " ".join(partes)

    c = d["contagem"]
    alvo = [i for i in d["empresas"] if i["situacao"] in ("mudou", "pendente") or vence(i)]
    if not alvo:
        return None
    alvo.sort(key=lambda i: i["situacao"] != "mudou")
    mes = f"{d['mes'][5:]}/{d['mes'][:4]}"
    linhas = [(i["nome"], motivo(i)) for i in alvo[:MAX_EMPRESAS]]
    resto = len(alvo) - len(linhas)
    frase = (f"de {c['total']} empresas, {c['concluida']} concluídas, {c['pendente']} com pendência e "
             f"{c['mudou']} que mudaram depois de concluídas.")
    link = f"{base}/fechamento?mes={d['mes']}" if base else ""
    texto = "\n".join([f"Olá, {nome}.", "", f"Fechamento de {mes}: {frase}", ""] + [f"- {n}: {m}" for n, m in linhas]
                      + ([f"- e mais {resto}."] if resto else []) + ([""] + [f"Ver tudo: {link}"] if link else [])
                      + ["", "Você pediu este resumo na tela Fechamento. Para parar, mude a opção lá."])
    esc = html.escape
    celula = "padding:8px 12px 8px 0;border-bottom:1px solid #e4e4f0;vertical-align:top"
    itens = "".join(f'<tr><td style="{celula};font-weight:600">{esc(n)}</td><td style="{celula};color:#5b5b76">{esc(m)}</td></tr>'
                    for n, m in linhas)
    botao = (f'<p><a href="{esc(link)}" style="display:inline-block;background:#4338ca;color:#fff;padding:10px 18px;'
             f'border-radius:10px;text-decoration:none">Abrir o fechamento</a></p>') if link else ""
    corpo = (f'<div style="font-family:DM Sans,Arial,sans-serif;font-size:14px;line-height:1.5;color:#1e1b4b;max-width:640px">'
             f'<p>Olá, {esc(nome)}.</p><p><strong>Fechamento de {mes}:</strong> {esc(frase)}</p>'
             f'<table style="border-collapse:collapse;width:100%;font-size:13px">{itens}</table>'
             + (f"<p>E mais {resto}.</p>" if resto else "") + botao
             + '<p style="color:#5b5b76;font-size:12px">Você pediu este resumo na tela Fechamento. Para parar, mude a '
               'opção lá.</p></div>')
    quantas = "1 empresa" if len(alvo) == 1 else f"{len(alvo)} empresas"
    return f"Contask NF: fechamento de {mes}, {quantas} para resolver", texto, corpo


def enviar_resumos(db: Session, momento: datetime | None = None) -> int:
    local = (momento or agora()).astimezone(BRASILIA)
    if local.hour < HORA_RESUMO or local.weekday() > 4 or not email.configurado():
        return 0
    mes = fechamento.mes_anterior(local.date())
    prontos: dict[int, dict] = {}
    enviados = 0
    usuarios = list(db.scalars(select(Usuario).where(
        Usuario.resumo_email.is_not(None), Usuario.ativo.is_(True), Usuario.escritorio_id.is_not(None))))
    for u in usuarios:
        chave = f"resumo:{u.id}:{local:%Y-%m-%d}"
        if (u.resumo_email == "semanal" and local.weekday() != 0) or db.get(AvisoEnviado, chave) is not None \
                or bloqueado(db, u.escritorio_id):
            continue
        if u.escritorio_id not in prontos:
            prontos[u.escritorio_id] = fechamento.montar(db, u.escritorio_id, mes)
        msg = montar_resumo(prontos[u.escritorio_id], u.nome, (config().app_url or "").rstrip("/"))
        if msg is not None:
            try:
                email.enviar(u.email, *msg)
            except email.ErroEmail as e:
                log.warning("Resumo do usuário %s não enviado: %s", u.id, e)
                continue  # tenta de novo na próxima rodada do dia
            enviados += 1
        _marcar(db, chave)
    return enviados


class Agendador:
    """Thread que confere os avisos a cada 30 minutos."""

    def __init__(self, fabrica_sessao: Callable[[], Session], intervalo_s: int = INTERVALO_S):
        self._sf, self._intervalo = fabrica_sessao, intervalo_s
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None

    def iniciar(self) -> None:
        self._thread = threading.Thread(target=self._laco, name="alertas", daemon=True)
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def rodada(self) -> None:
        for tarefa in (vigiar_backup, enviar_resumos, lembrar_cobrancas, avisar_fim_do_teste, convidar_pesquisa_teste,
                       vigiar_fornecedores, vigiar_leiaute_nfse, _limpar):
            try:
                with self._sf() as db:
                    tarefa(db)
            except Exception:  # noqa: BLE001 - um aviso com problema não impede os outros
                log.exception("Falha em %s", tarefa.__name__)

    def _laco(self) -> None:
        if self._parar.wait(120):
            return
        while not self._parar.is_set():
            self.rodada()
            self._parar.wait(self._intervalo)


def vigiar_fornecedores(db: Session) -> int:
    """Reforma tributária: refaz o check-up dos fornecedores vigiados a cada 30 dias e avisa quem pediu quando a
    nota cai 10 pontos ou mais, ou a faixa piora."""
    from app.core.escritorios import url_do_sistema
    from app.models import Escritorio, Usuario
    from app.reforma import fornecedor
    n = 0
    for c, antes in fornecedor.revisar_vigiados(db):
        if antes is None or c.nota is None or c.nota > antes - 10 or not email.configurado():
            continue
        u = db.get(Usuario, c.criado_por_id) if c.criado_por_id else None
        if u is None or not u.ativo:
            continue
        base = url_do_sistema(db.get(Escritorio, c.escritorio_id))
        texto = (f"A nota do fornecedor {c.nome or c.cnpj} caiu de {antes} para {c.nota} (faixa {c.faixa}) no Check-up "
                 f"de fornecedor do Contask NF.\n\nVeja o que mudou: {base}/reforma/fornecedores\n")
        try:
            email.enviar(u.email, f"Fornecedor com nota menor: {c.nome or c.cnpj}", texto)
            n += 1
        except email.ErroEmail as e:
            log.warning("Aviso de fornecedor não enviado: %s", e)
    return n


def lembrar_cobrancas(db: Session) -> int:
    """Clientes: lembrete no dia do vencimento de cobrança do Asaas ainda não paga (app/pagamento)."""
    from app.pagamento import cobranca
    if not email.configurado():
        return 0
    n = 0
    for para, assunto, texto in cobranca.lembrar_vencimentos(db):
        try:
            from app.atendimento import gestor as atendimento
            atendimento.avisar_cobranca_por_emails(db, para, assunto, texto)
        except Exception:  # noqa: BLE001 - o WhatsApp é extra; o e-mail sai de qualquer jeito
            log.exception("Aviso de cobrança pelo WhatsApp não entrou na fila")
            db.rollback()
        try:
            email.enviar(para, assunto, texto)
            n += 1
        except email.ErroEmail as e:
            log.warning("Lembrete de vencimento não enviado: %s", e)
    return n


def avisar_fim_do_teste(db: Session, momento: datetime | None = None) -> int:
    """Clientes no teste: 3 dias antes do fim e 1 e 7 dias depois de vencer, com a oferta de 30% (pagamento/oferta.py)."""
    from app.pagamento import oferta
    local = (momento or agora()).astimezone(BRASILIA)
    if local.hour < oferta.HORA or not email.configurado():
        return 0
    n = 0
    for para, assunto, texto, corpo, chave in oferta.avisos_do_teste(db, local.date()):
        try:
            email.enviar(para, assunto, texto, corpo)
        except email.ErroEmail as e:
            log.warning("Aviso do fim do teste não enviado: %s", e)
            continue
        _marcar(db, chave)
        n += 1
    return n


def convidar_pesquisa_teste(db: Session, momento: datetime | None = None) -> int:
    """No 7º dia do teste: e-mail com o convite para a pesquisa (20% nas 3 primeiras mensalidades), uma vez por conta."""
    from app import pesquisa_teste
    from app.pagamento import oferta
    local = (momento or agora()).astimezone(BRASILIA)
    if local.hour < oferta.HORA or not email.configurado():
        return 0
    n = 0
    for para, assunto, texto, corpo, chave in pesquisa_teste.convites(db, local.date()):
        try:
            email.enviar(para, assunto, texto, corpo)
        except email.ErroEmail as e:
            log.warning("Convite da pesquisa do teste não enviado: %s", e)
            continue
        _marcar(db, chave)
        n += 1
    return n


def vigiar_leiaute_nfse(db: Session) -> None:
    """Uma vez por dia: mudanças na documentação técnica da NFS-e em gov.br/nfse (jobs/leiaute_nfse.py)."""
    from app.jobs import leiaute_nfse
    leiaute_nfse.vigiar(db)


def _limpar(db: Session) -> None:
    db.execute(delete(AvisoEnviado).where(AvisoEnviado.enviado_em < agora() - timedelta(days=60)))
    db.commit()
