"""Importação de XMLs de NFS-e enviados pelo usuário (notas que não estão no ADN).

Aceita XML solto, ZIP e RAR (um nível de compactado dentro de compactado). Lê:
- padrão nacional: NFSe (infNFSe) e eventos (cancelamento etc.), com a chave de 50 dígitos;
- padrão municipal ABRASF 1.0 e 2.0x (ISSNet, GINFES, Betha, WebISS e outros): CompNfse/Nfse/InfNfse,
  inclusive arquivos com várias notas (ConsultarNfseResposta). A chave é montada como
  MUN + código IBGE do município + CNPJ/CPF do prestador + número da nota, para reconhecer duplicadas.

Cada nota vai para as empresas do escritório cujo CNPJ é o prestador (prestada) ou o tomador (tomada).
Nota que já existe na empresa (mesma chave) é ignorada.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from lxml import etree

from app.fiscal.parser import NS, XmlInvalido, parse_evento, parse_nfse

MAX_UPLOAD = 100 * 1024 * 1024          # arquivo enviado
MAX_TOTAL = 600 * 1024 * 1024           # soma descompactada
MAX_XML = 15 * 1024 * 1024              # cada XML
MAX_ARQUIVOS = 50_000
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_blank_text=False)
_ZERO = Decimal("0.00")


class ErroArquivo(ValueError):
    """Mensagem pensada para ser mostrada ao usuário."""


# ---------------------------------------------------------------------------------------------------------------
# Descompactação
# ---------------------------------------------------------------------------------------------------------------

def _tipo(nome: str, dados: bytes) -> str:
    if dados[:4] == b"PK\x03\x04" or nome.lower().endswith(".zip"):
        return "zip"
    if dados[:4] == b"Rar!" or nome.lower().endswith(".rar"):
        return "rar"
    return "xml"


class _Contador:
    def __init__(self):
        self.total = 0
        self.arquivos = 0

    def somar(self, tamanho: int) -> None:
        self.total += tamanho
        self.arquivos += 1
        if self.total > MAX_TOTAL:
            raise ErroArquivo("O conteúdo descompactado passa de 600 MB. Divida em arquivos menores.")
        if self.arquivos > MAX_ARQUIVOS:
            raise ErroArquivo(f"Mais de {MAX_ARQUIVOS:,} arquivos de uma vez. Divida em partes menores.".replace(",", "."))


def _ferramenta_rar() -> str:
    """bsdtar (libarchive): no servidor vem do pacote libarchive-tools; no Windows é o tar.exe do sistema."""
    candidatos = [shutil.which("bsdtar"), os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tar.exe")]
    for c in candidatos:
        if c and os.path.exists(c):
            return c
    raise ErroArquivo("Este servidor não consegue abrir RAR agora. Envie em ZIP ou os XMLs soltos.")


def extrair(nome: str, dados: bytes, nivel: int = 0, cont: _Contador | None = None):
    """Gera (nome, bytes) de cada XML. Ignora o que não for XML (PDF, TXT...)."""
    cont = cont or _Contador()
    tipo = _tipo(nome, dados)
    if tipo == "xml":
        if nome.lower().endswith(".xml") or dados.lstrip()[:1] == b"<":
            cont.somar(len(dados))
            yield nome, dados
        return
    if nivel >= 2:
        return  # compactado dentro de compactado dentro de compactado: ignora
    if tipo == "zip":
        try:
            z = zipfile.ZipFile(io.BytesIO(dados))
        except zipfile.BadZipFile:
            raise ErroArquivo(f"{nome}: ZIP corrompido ou incompleto.") from None
        with z:
            for info in z.infolist():
                if info.is_dir():
                    continue
                low = info.filename.lower()
                if not low.endswith((".xml", ".zip", ".rar")):
                    continue
                if info.file_size > (MAX_XML if low.endswith(".xml") else MAX_UPLOAD):
                    raise ErroArquivo(f"{info.filename}: arquivo grande demais dentro do ZIP.")
                if info.flag_bits & 0x1:
                    raise ErroArquivo(f"{nome}: ZIP com senha não é aceito.")
                yield from extrair(info.filename, z.read(info), nivel + 1, cont)
        return
    import rarfile  # só lê o cabeçalho (nomes, tamanhos, senha); quem descompacta é o bsdtar

    tar = _ferramenta_rar()
    with tempfile.TemporaryDirectory(prefix="contask_rar_") as tmp:
        caminho = Path(tmp) / "arquivo.rar"
        caminho.write_bytes(dados)
        try:
            r = rarfile.RarFile(str(caminho))
        except rarfile.Error:
            raise ErroArquivo(f"{nome}: RAR corrompido ou incompleto.") from None
        with r:
            if r.needs_password():
                raise ErroArquivo(f"{nome}: RAR com senha não é aceito.")
            total = 0
            for info in r.infolist():
                low = info.filename.lower()
                if info.is_dir() or not low.endswith((".xml", ".zip", ".rar")):
                    continue
                if info.file_size > (MAX_XML if low.endswith(".xml") else MAX_UPLOAD):
                    raise ErroArquivo(f"{info.filename}: arquivo grande demais dentro do RAR.")
                total += info.file_size
            if total > MAX_TOTAL:
                raise ErroArquivo("O conteúdo descompactado passa de 600 MB. Divida em arquivos menores.")
        destino = Path(tmp) / "conteudo"
        destino.mkdir()
        # bsdtar recusa caminhos absolutos e com ".." por padrão; só extrai XML, ZIP e RAR
        try:
            proc = subprocess.run([tar, "-xf", str(caminho), "-C", str(destino), "--include", "*.xml", "--include", "*.XML",
                                   "--include", "*.zip", "--include", "*.ZIP", "--include", "*.rar", "--include", "*.RAR"],
                                  capture_output=True, timeout=180)
        except subprocess.TimeoutExpired:
            raise ErroArquivo(f"{nome}: o RAR demorou demais para abrir.") from None
        if proc.returncode != 0 and not any(destino.rglob("*")):
            raise ErroArquivo(f"{nome}: não foi possível abrir o RAR.")
        for arq in sorted(destino.rglob("*")):
            if arq.is_file() and not arq.is_symlink():
                yield from extrair(arq.relative_to(destino).as_posix(), arq.read_bytes(), nivel + 1, cont)


# ---------------------------------------------------------------------------------------------------------------
# Leitura dos XMLs
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class NotaLida:
    chave: str
    layout: str  # nacional | abrasf
    xml: bytes
    numero: str | None = None
    serie: str | None = None
    n_dps: str | None = None
    emitente_doc: str | None = None
    emitente_nome: str | None = None
    emitente_uf: str | None = None
    prestador_doc: str | None = None
    tomador_doc: str | None = None
    tomador_nome: str | None = None
    valor_servico: Decimal | None = None
    valor_liquido: Decimal | None = None
    valor_iss: Decimal | None = None
    data_emissao: datetime | None = None
    competencia: date | None = None
    municipio: str | None = None
    c_stat: str | None = None
    cancelada: bool = False
    retencoes: dict = field(default_factory=dict)

    @property
    def mes(self) -> str:
        ref = self.competencia or (self.data_emissao.date() if self.data_emissao else None)
        return ref.strftime("%Y-%m") if ref else "sem-data"


@dataclass
class EventoLido:
    chave: str
    codigo: str | None
    descricao: str | None
    data_evento: datetime | None
    xml: bytes


def _ln(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _x(el, caminho: str):
    """Primeiro elemento pelo caminho de nomes locais (ignora namespace), ex.: 'Servico/Valores/ValorServicos'."""
    if el is None:
        return None
    partes = "/".join(f"*[local-name()='{p}']" for p in caminho.split("/"))
    r = el.xpath(f"./{partes}") or el.xpath(f".//{partes}")  # filho direto primeiro, depois qualquer nível
    return r[0] if r else None


def _tx(el, caminho: str) -> str | None:
    x = _x(el, caminho)
    return x.text.strip() if x is not None and x.text and x.text.strip() else None


def _dec(v: str | None) -> Decimal | None:
    if not v:
        return None
    try:
        return Decimal(v.replace(",", ".")) if v.count(",") == 1 and "." not in v else Decimal(v)
    except InvalidOperation:
        return None


def _dt(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v)
    except ValueError:
        try:
            return datetime.fromisoformat(v[:19])
        except ValueError:
            return None


def _d(v: str | None) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(v[:10])
    except ValueError:
        return None


def _so_digitos(v: str | None) -> str | None:
    d = re.sub(r"\D", "", v or "")
    return d or None


def _doc(el) -> str | None:
    if el is None:
        return None
    return _so_digitos(_tx(el, "Cnpj") or _tx(el, "Cpf"))


def _municipio_uf(cmun: str | None) -> tuple[str | None, str | None]:
    """(nome do município, UF) pela tabela do IBGE."""
    from app.fiscal.danfse import municipio_uf

    try:
        r = municipio_uf(cmun) if cmun else None
    except Exception:  # noqa: BLE001
        return None, None
    if not r or " / " not in r:
        return None, None
    nome, uf = r.rsplit(" / ", 1)
    return nome, uf


def _abrasf(inf, comp, xml_nota: bytes) -> NotaLida | None:
    """InfNfse do ABRASF 1.0 (PrestadorServico/TomadorServico) ou 2.0x (DeclaracaoPrestacaoServico)."""
    numero = _so_digitos(_tx(inf, "Numero"))
    decl = _x(inf, "InfDeclaracaoPrestacaoServico")
    serv = _x(decl if decl is not None else inf, "Servico")
    val = _x(serv, "Valores")
    pres_id = _x(inf, "PrestadorServico") if decl is None else _x(decl, "Prestador")
    pres_doc = _doc(_x(pres_id, "IdentificacaoPrestador") if decl is None else pres_id) or _doc(pres_id)
    raiz_decl = decl if decl is not None else inf
    toma = _x(raiz_decl, "TomadorServico")
    if toma is None:
        toma = _x(raiz_decl, "Tomador")
    toma_doc = _doc(_x(toma, "IdentificacaoTomador")) if toma is not None else None
    if not numero or not pres_doc:
        return None
    cmun = _so_digitos(_tx(inf, "OrgaoGerador/CodigoMunicipio") or _tx(serv, "CodigoMunicipio") or "") or "0000000"
    vserv = _dec(_tx(val, "ValorServicos"))
    iss = _dec(_tx(val, "ValorIss")) or _dec(_tx(inf, "ValoresNfse/ValorIss"))
    iss_retido = _tx(serv, "IssRetido") or _tx(decl, "IssRetido") if decl is not None else _tx(serv, "IssRetido")
    v_iss_ret = _dec(_tx(val, "ValorIssRetido"))
    ret_iss = v_iss_ret if v_iss_ret else (iss or _ZERO) if iss_retido == "1" else _ZERO
    nome_prest = _tx(inf, "PrestadorServico/RazaoSocial") or _tx(inf, "DadosPrestador/RazaoSocial") \
        or _tx(pres_id, "RazaoSocial") or _tx(inf, "RazaoSocial")
    uf_prest = _tx(inf, "PrestadorServico/Endereco/Uf") or _tx(inf, "DadosPrestador/Endereco/Uf") or _municipio_uf(cmun)[1]
    competencia = _d(_tx(decl, "Competencia") if decl is not None else _tx(inf, "Competencia"))
    emissao = _dt(_tx(inf, "DataEmissao"))
    return NotaLida(
        chave=f"MUN{cmun[:7]}{pres_doc}{numero[-15:]}"[:50], layout="abrasf", xml=xml_nota,
        numero=numero, serie=_tx(inf, "IdentificacaoRps/Serie") or _tx(decl, "Rps/IdentificacaoRps/Serie") if decl is not None
        else _tx(inf, "IdentificacaoRps/Serie"),
        n_dps=_tx(inf, "IdentificacaoRps/Numero") if decl is None else _tx(decl, "Rps/IdentificacaoRps/Numero"),
        emitente_doc=pres_doc, emitente_nome=nome_prest, emitente_uf=uf_prest,
        prestador_doc=pres_doc, tomador_doc=toma_doc, tomador_nome=_tx(toma, "RazaoSocial"),
        valor_servico=vserv, valor_liquido=_dec(_tx(inf, "ValoresNfse/ValorLiquidoNfse")) or _dec(_tx(val, "ValorLiquidoNfse")),
        valor_iss=iss, data_emissao=emissao, competencia=competencia or (emissao.date() if emissao else None),
        municipio=_municipio_uf(_so_digitos(_tx(serv, "CodigoMunicipio")) or cmun)[0],
        cancelada=_x(comp, "NfseCancelamento") is not None if comp is not None else False,
        retencoes={"ret_pis": _dec(_tx(val, "ValorPis")) or _ZERO, "ret_cofins": _dec(_tx(val, "ValorCofins")) or _ZERO,
                   "ret_csll": _dec(_tx(val, "ValorCsll")) or _ZERO, "ret_irrf": _dec(_tx(val, "ValorIr")) or _ZERO,
                   "ret_cp": _dec(_tx(val, "ValorInss")) or _ZERO, "ret_iss": ret_iss},
    )


def ler_xml(dados: bytes) -> list[NotaLida | EventoLido]:
    """Notas e eventos de um XML. Lista vazia se não for NFS-e."""
    try:
        raiz = etree.fromstring(dados, _PARSER)
    except etree.XMLSyntaxError:
        raise XmlInvalido("XML malformado.") from None
    achados: list[NotaLida | EventoLido] = []
    # padrão nacional: NFSe pode vir sozinha ou dentro de outro elemento
    for el in raiz.iter(f"{{{NS}}}NFSe", f"{{{NS}}}evento"):
        b = etree.tostring(el, xml_declaration=True, encoding="utf-8")
        if _ln(el) == "NFSe":
            d = parse_nfse(b)
            achados.append(NotaLida(
                chave=d.chave, layout="nacional", xml=b, numero=d.numero, serie=d.serie, n_dps=d.n_dps,
                emitente_doc=d.emitente_doc, emitente_nome=d.emitente_nome, emitente_uf=d.emitente_uf,
                prestador_doc=d.prestador_doc, tomador_doc=d.tomador_doc, tomador_nome=d.tomador_nome,
                valor_servico=d.valor_servico, valor_liquido=d.valor_liquido, valor_iss=d.valor_iss,
                data_emissao=d.data_emissao, competencia=d.competencia, municipio=d.municipio, c_stat=d.c_stat,
                retencoes=d.retencoes or {}))
        else:
            ev = parse_evento(b)
            achados.append(EventoLido(chave=ev.chave, codigo=ev.codigo, descricao=ev.descricao, data_evento=ev.data_evento, xml=b))
    if achados:
        return achados
    # ABRASF: cada InfNfse (dentro de CompNfse ou Nfse)
    for inf in raiz.xpath("//*[local-name()='InfNfse']"):
        comp = next((a for a in inf.iterancestors() if _ln(a) == "CompNfse"), None)
        base = comp if comp is not None else inf.getparent()
        nota = _abrasf(inf, comp, etree.tostring(base, xml_declaration=True, encoding="utf-8"))
        if nota is not None:
            achados.append(nota)
    return achados


# ---------------------------------------------------------------------------------------------------------------
# Gravação
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class Resumo:
    arquivos_xml: int = 0
    notas_novas: int = 0
    duplicadas: int = 0
    eventos_novos: int = 0
    sem_empresa: int = 0
    invalidos: int = 0
    nao_nfse: int = 0  # nem NFS-e nem NF-e
    nfe_novas: int = 0  # NF-e de entrada (destinadas a empresas do escritório)
    nfe_completadas: int = 0  # resumo capturado que o XML completou
    nfe_saidas: int = 0  # NF-e emitidas pelas empresas do escritório (NF-e de saída)
    empresas: dict = field(default_factory=dict)  # empresa_id -> {"nome", "prestadas", "tomadas", "entradas"}
    avisos: list = field(default_factory=list)

    def aviso(self, texto: str) -> None:
        if len(self.avisos) < 20:
            self.avisos.append(texto)


def importar(db, escritorio_id: int, arquivos: list[tuple[str, bytes]], somente_empresa_id: int | None = None) -> Resumo:
    """Grava as notas novas nas empresas do escritório. Não faz commit."""
    from sqlalchemy import select

    from app.core.config import config
    from app.jobs.sincronizador import recalcular_status
    from app.models import Empresa, EventoNota, Nota
    from app.fiscal.status import DESCRICOES

    consulta = select(Empresa).where(Empresa.escritorio_id == escritorio_id)
    if somente_empresa_id:
        consulta = consulta.where(Empresa.id == somente_empresa_id)
    por_cnpj: dict[str, list[Empresa]] = {}
    for e in db.scalars(consulta):
        por_cnpj.setdefault(e.cnpj, []).append(e)
    base = config().dados_dir
    r = Resumo()
    chaves_nacionais: dict[int, set[str]] = {}
    eventos: list[EventoLido] = []
    outros: list[tuple[str, bytes]] = []  # não são NFS-e: podem ser NF-e de entrada

    for nome, dados in ((n, b) for nome_arq, conteudo in arquivos for n, b in extrair(nome_arq, conteudo)):
        r.arquivos_xml += 1
        try:
            itens = ler_xml(dados)
        except XmlInvalido as e:
            r.invalidos += 1
            r.aviso(f"{Path(nome).name}: {e}")
            continue
        if not itens:
            outros.append((nome, dados))
            continue
        for it in itens:
            if isinstance(it, EventoLido):
                eventos.append(it)
                continue
            alvos = [(e, "prestada") for e in por_cnpj.get(it.prestador_doc or it.emitente_doc or "", [])] + \
                    [(e, "tomada") for e in por_cnpj.get(it.tomador_doc or "", []) if it.tomador_doc != (it.prestador_doc or it.emitente_doc)]
            if not alvos:
                r.sem_empresa += 1
                continue
            for emp, papel in alvos:
                if db.scalar(select(Nota.id).where(Nota.empresa_id == emp.id, Nota.chave == it.chave)):
                    r.duplicadas += 1
                    continue
                pasta = base / "empresas" / emp.cnpj / "importados" / it.mes
                pasta.mkdir(parents=True, exist_ok=True)
                arq = pasta / f"{re.sub(r'[^0-9A-Za-z]', '_', it.chave)}.xml"
                arq.write_bytes(it.xml)
                n = Nota(empresa_id=emp.id, chave=it.chave, papel=papel, origem=f"importada_{it.layout}",
                         numero=it.numero, serie=it.serie, n_dps=it.n_dps, emitente_doc=it.emitente_doc,
                         emitente_nome=it.emitente_nome, emitente_uf=it.emitente_uf, prestador_doc=it.prestador_doc,
                         tomador_doc=it.tomador_doc, tomador_nome=it.tomador_nome, valor_servico=it.valor_servico,
                         valor_liquido=it.valor_liquido, valor_iss=it.valor_iss, data_emissao=it.data_emissao,
                         competencia=it.competencia, municipio=it.municipio, c_stat=it.c_stat,
                         status="cancelada" if it.cancelada else "autorizada",
                         status_detalhe="Cancelada (XML importado)" if it.cancelada else None,
                         xml_path=arq.relative_to(base).as_posix(), **it.retencoes)
                db.add(n)
                db.flush()
                r.notas_novas += 1
                info = r.empresas.setdefault(emp.id, {"nome": emp.apelido or emp.razao_social, "prestadas": 0, "tomadas": 0, "entradas": 0})
                info["prestadas" if papel == "prestada" else "tomadas"] += 1
                if it.layout == "nacional":
                    chaves_nacionais.setdefault(emp.id, set()).add(it.chave)

    # eventos nacionais: valem para as notas que a empresa já tem (do ADN ou importadas agora)
    for ev in eventos:
        alvo = db.scalars(select(Nota).where(Nota.chave == ev.chave, Nota.empresa_id.in_([e.id for es in por_cnpj.values() for e in es]))).all()
        if not alvo:
            r.sem_empresa += 1
            continue
        for n in alvo:
            ja = db.scalar(select(EventoNota.id).where(EventoNota.empresa_id == n.empresa_id, EventoNota.chave == ev.chave,
                                                       EventoNota.codigo == ev.codigo))
            if ja:
                r.duplicadas += 1
                continue
            emp = db.get(Empresa, n.empresa_id)
            pasta = base / "empresas" / emp.cnpj / "importados" / "eventos"
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / f"{ev.chave}_{ev.codigo or 'evento'}.xml").write_bytes(ev.xml)
            db.add(EventoNota(empresa_id=n.empresa_id, chave=ev.chave, codigo=ev.codigo,
                              descricao=ev.descricao or DESCRICOES.get(ev.codigo or ""), data_evento=ev.data_evento))
            r.eventos_novos += 1
            chaves_nacionais.setdefault(n.empresa_id, set()).add(ev.chave)
    db.flush()
    for emp_id, chaves in chaves_nacionais.items():
        recalcular_status(db, emp_id, chaves)

    # O que não é NFS-e pode ser NF-e de entrada: o mesmo envio serve para os dois
    if outros:
        from app.jobs.entradas import importar_nfe
        rn = importar_nfe(db, por_cnpj, outros)
        r.nao_nfse += rn.nao_nfe
        r.nfe_novas, r.nfe_completadas = rn.notas_novas, rn.completadas
        r.duplicadas += rn.duplicadas
        r.eventos_novos += rn.eventos_novos
        r.sem_empresa += rn.sem_empresa
        r.invalidos += rn.sem_autorizacao
        for aviso in rn.avisos:
            r.aviso(aviso)
        empresas = {e.id: e for es in por_cnpj.values() for e in es}
        for emp_id, qtd in rn.por_empresa.items():
            emp = empresas[emp_id]
            info = r.empresas.setdefault(emp_id, {"nome": emp.apelido or emp.razao_social, "prestadas": 0, "tomadas": 0, "entradas": 0})
            info["entradas"] += qtd
        r.nfe_saidas = rn.saidas_novas
        for emp_id, qtd in rn.por_empresa_saidas.items():
            emp = empresas[emp_id]
            info = r.empresas.setdefault(emp_id, {"nome": emp.apelido or emp.razao_social, "prestadas": 0, "tomadas": 0, "entradas": 0})
            info["saidas"] = info.get("saidas", 0) + qtd
    return r
