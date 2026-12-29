"""Montagem e validação da DPS e do pedido de cancelamento.

Há dois leiautes da Sefin Nacional (veja leiaute_do_ambiente):
- NT 004 (XSD v1.01 de 09/02/2026), o da produção até a troca: cServ = cTribNac, cTribMun, xDescServ, cNBS;
  finNFSe dentro do IBSCBS;
- NT 009 (XSD da produção restrita de 24/11/2026, versao="1.02" desde 07/12/2026), o da produção restrita e o
  da produção depois da troca: finNFSe depois de tpEmit; indDest (e dest) no infDPS, logo depois de toma;
  cServ = cTribNac, cTribMun, cNBS, cIntContrib, xDescServ; comExt sem vServMoeda e com os modos renumerados.
E o leiaute do ISSNet do DF (schema_v101 da Nota Control), em montar_issnet: IM e cTribMun obrigatórios,
sem pAliq (o ISSNet calcula) e com o grupo IBSCBS.
Regras de negócio aplicadas aqui estão anotadas com o código de rejeição da Sefin.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

from lxml import etree

NS = "http://www.sped.fazenda.gov.br/nfse"
XSD = Path(__file__).with_name("xsd")
BRASILIA = timezone(timedelta(hours=-3))
VERSAO_APLICATIVO = "ContaskNF-1.0"

PRODUCAO, RESTRITA = 1, 2
NT004, NT009 = "nt004", "nt009"
LEIAUTES = (NT004, NT009)
_PASTA_XSD = {NT004: "producao", NT009: "restrita"}
ARQUIVO_LEIAUTE = "leiaute_producao.txt"
# Atributo versao da DPS: a produção restrita recusa "1.01" com E1235 desde 07/12/2026 (SefinNacional 1.8.0).
VERSAO_LEIAUTE = {NT004: "1.01", NT009: "1.02"}


def leiaute_do_ambiente(ambiente: int) -> str:
    """Produção restrita: sempre NT 009. Produção: o leiaute que a Sefin aceitou por último (gravado em
    dados/leiaute_producao.txt pela troca automática do motor) ou CONTASK_LEIAUTE_PRODUCAO (padrão nt004).
    O portal anuncia o leiaute da NT 004 em produção até 30/11/2026 e a NT 009 em seguida."""
    if ambiente != PRODUCAO:
        return NT009
    from app.core.config import config
    try:
        gravado = (config().dados_dir / ARQUIVO_LEIAUTE).read_text(encoding="ascii").strip()
    except OSError:
        gravado = ""
    if gravado in LEIAUTES:
        return gravado
    padrao = (config().leiaute_producao or "").strip().lower()
    return padrao if padrao in LEIAUTES else NT004


def gravar_leiaute_producao(leiaute: str) -> None:
    from app.core.config import config
    assert leiaute in LEIAUTES
    arq = config().dados_dir / ARQUIVO_LEIAUTE
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(leiaute, encoding="ascii")
    tmp.replace(arq)


class DpsInvalida(ValueError):
    """Mensagem pensada para ser mostrada ao usuário."""


def centavos(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _dec(v: Decimal) -> str:
    return f"{v:.2f}"


@dataclass
class Prestador:
    cnpj: str
    cod_municipio: str            # IBGE do município emissor (cLocEmi)
    op_simples: str               # 1 não optante | 2 MEI | 3 ME/EPP
    reg_ap_trib_sn: str | None
    reg_esp_trib: str
    inscricao_municipal: str | None = None


@dataclass
class TomadorDps:
    documento: str
    nome: str
    inscricao_municipal: str | None = None
    cep: str | None = None
    cod_municipio: str | None = None
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    telefone: str | None = None
    email: str | None = None
    # Tomador no exterior: país (ISO 2, nunca BR), NIF ou o motivo de não ter (cNaoNIF 1 ou 2) e endereço
    pais: str | None = None
    nif: str | None = None
    nao_nif: str | None = None
    cod_postal: str | None = None
    cidade: str | None = None
    estado_provincia: str | None = None

    @property
    def estrangeiro(self) -> bool:
        return bool(self.pais) and self.pais != "BR"

    @property
    def tem_endereco(self) -> bool:
        if self.estrangeiro:
            return all([self.cod_postal, self.cidade, self.estado_provincia, self.logradouro, self.numero, self.bairro])
        return all([self.cep, self.cod_municipio, self.logradouro, self.numero, self.bairro])


@dataclass
class ComercioExterior:
    """Grupo comExt da DPS: obrigatório quando o tomador é do exterior (E0330). Os códigos seguem o leiaute:
    modo (código guardado, o da NT 004) 1 transfronteiriço | 2 consumo no Brasil | 3 presença comercial no
    exterior | 4 movimento temporário de pessoas físicas; e só na NT 009: 5 consumo no exterior | 6 consumo
    concomitante no Brasil e no exterior. Veja MODOS_NT009. Moeda pela tabela do BACEN (220 = dólar dos EUA)."""
    valor_moeda: Decimal
    moeda: str = "220"
    modo: str = "1"
    vinculo: str = "0"
    mec_prestador: str = "01"
    mec_tomador: str = "01"
    mov_temp_bens: str = "1"
    mdic: str = "0"


@dataclass
class Retencoes:
    iss: bool = False
    pis: Decimal = Decimal("0")
    cofins: Decimal = Decimal("0")
    csll: Decimal = Decimal("0")
    irrf: Decimal = Decimal("0")
    cp: Decimal = Decimal("0")   # INSS
    # Apuração própria do PIS/COFINS (empresa fora do Simples): situação tributária e alíquotas.
    # Em branco, o grupo piscofins só vai com retenção e com o CST 00, como antes.
    cst_piscofins: str | None = None
    aliq_pis: Decimal | None = None
    aliq_cofins: Decimal | None = None

    @property
    def apuracao_propria(self) -> bool:
        return self.cst_piscofins not in (None, "", "00") or bool(self.aliq_pis) or bool(self.aliq_cofins)

    @property
    def tp_ret_pis_cofins(self) -> str:
        """Código tpRetPisCofins a partir de quais contribuições foram retidas."""
        chave = (self.pis > 0, self.cofins > 0, self.csll > 0)
        return {(False, False, False): "0", (True, True, True): "3", (True, True, False): "4",
                (True, False, False): "5", (False, True, False): "6", (False, True, True): "7",
                (False, False, True): "8", (True, False, True): "9"}[chave]

    @property
    def contribuicoes(self) -> Decimal:
        """vRetCSLL soma PIS, COFINS e CSLL retidos (observação do leiaute)."""
        return self.pis + self.cofins + self.csll

    @property
    def federais(self) -> Decimal:
        return self.contribuicoes + self.irrf + self.cp


MOTIVOS_SUBSTITUICAO = {
    "01": "Desenquadramento de NFS-e do Simples Nacional",
    "02": "Enquadramento de NFS-e no Simples Nacional",
    "03": "Inclusão retroativa de imunidade/isenção",
    "04": "Exclusão retroativa de imunidade/isenção",
    "05": "Rejeição da NFS-e pelo tomador ou intermediário",
    "99": "Outros",
}


@dataclass
class Substituicao:
    """Grupo subst da DPS: a Sefin autoriza a nova nota e cancela a original (evento 105102)."""
    chave: str
    motivo: str
    justificativa: str


@dataclass
class DadosDps:
    ambiente: int
    serie: str
    numero: int
    competencia: date
    prestador: Prestador
    tomador: TomadorDps | None
    ctribnac: str
    cnbs: str
    descricao: str
    valor: Decimal
    cod_municipio_prestacao: str
    ctribmun: str | None = None
    desconto_incondicionado: Decimal = Decimal("0")
    aliquota_iss: Decimal | None = None       # só quando a regra exige (ver precisa_aliquota)
    retencoes: Retencoes = field(default_factory=Retencoes)
    percentual_tributos_sn: Decimal | None = None
    info_complementar: str | None = None
    emitido_em: datetime | None = None
    cindop: str | None = None                 # IBS/CBS: indicador da operação (Anexo VII)
    cclasstrib: str | None = None             # IBS/CBS: classificação tributária (CST = 3 primeiros dígitos)
    subst: Substituicao | None = None         # NFS-e substituta
    comex: ComercioExterior | None = None     # tomador no exterior
    exportacao: bool = False                  # tribISSQN = 3: exportação de serviço (resultado no país do tomador)
    trib_issqn: str | None = None             # tribISSQN escolhido na nota (1 a 4); vazio: ver trib_issqn()
    tp_imunidade: str | None = None           # tpImunidade (0 a 5), só com tribISSQN = 2
    # Grupos que o código do serviço exige (ver especiais): dados já normalizados por especiais.normalizar
    obra: dict | None = None
    evento: dict | None = None
    imovel: dict | None = None
    operacao: dict | None = None              # tpOper, tpEnteGov e gRefNFSe (grupo IBSCBS)
    materiais: dict | None = None             # materiais da obra fora da base do ISS (itens 7.02 e 7.05)

    @property
    def valor_materiais(self) -> Decimal:
        return Decimal((self.materiais or {}).get("valor") or "0")

    @property
    def id_dps(self) -> str:
        return id_dps(self.prestador.cod_municipio, self.prestador.cnpj, self.serie, self.numero)


def id_dps(cod_municipio: str, cnpj: str, serie: str, numero: int) -> str:
    """DPS + IBGE(7) + tipo de inscrição (2 = CNPJ) + CNPJ(14) + série(5) + número(15)."""
    return f"DPS{cod_municipio}2{cnpj}{int(serie):05d}{int(numero):015d}"


TRIB_ISSQN = {"1": "Operação tributável", "2": "Imunidade", "3": "Exportação de serviço", "4": "Não incidência"}
TIPOS_IMUNIDADE = {
    "0": "Imunidade (tipo não informado)",
    "1": "Patrimônio, renda ou serviços, uns dos outros (CF, art. 150, VI, a)",
    "2": "Entidades religiosas e templos de qualquer culto (CF, art. 150, VI, b)",
    "3": "Partidos, sindicatos, educação e assistência social sem fins lucrativos (CF, art. 150, VI, c)",
    "4": "Livros, jornais, periódicos e o papel para impressão (CF, art. 150, VI, d)",
    "5": "Fonogramas e videofonogramas musicais brasileiros (CF, art. 150, VI, e)",
}


def trib_issqn_padrao(ctribnac: str | None, exportacao: bool = False) -> str:
    """Valor automático do tribISSQN: 99.xx.xx é sempre não incidência (E0532); exportação marcada no comércio
    exterior é 3; o resto, operação tributável. A pessoa pode trocar na nota (ex.: E0540, imunidade)."""
    if (ctribnac or "").startswith("99"):
        return "4"
    return "3" if exportacao else "1"


def trib_issqn(d: "DadosDps") -> str:
    return d.trib_issqn or trib_issqn_padrao(d.ctribnac, d.exportacao)


def precisa_aliquota(p: Prestador, iss_retido: bool) -> bool:
    """pAliq só vai na DPS em município conveniado quando o prestador é ME/EPP do Simples com ISS pelo
    Simples e o ISS é retido (E0625 x regra A530). Nos demais casos com convênio ativo a alíquota vem
    da parametrização do município (E0617, E0635) e informar é rejeição. MEI e regime especial nunca
    informam (E0600, E0604)."""
    return p.op_simples == "3" and p.reg_ap_trib_sn == "1" and p.reg_esp_trib == "0" and iss_retido


def exige_ibscbs(p: Prestador) -> bool:
    """Grupo IBS/CBS na DPS: obrigatório para quem não é do Simples (regime regular) desde 01/10/2026.
    Até 31/12/2026 a falta não rejeita a nota, mas é desconformidade sujeita a sanção (Ato Conjunto
    RFB/CGIBS nº 4/2026). MEI e ME/EPP do Simples ficam para 2027 (NT 009)."""
    return p.op_simples == "1"


# CST sem detalhamento da tributação (ind_gIBSCBS = 0): isenção, imunidade/não incidência e
# tributação em documento específico. Na NT 009 o cIndOp e o gIBSCBS não devem ir nesses casos.
CST_SEM_TRIBUTACAO = {"400", "410", "820"}


# cIndOp cujo local de incidência do IBS é o endereço do tomador/adquirente ou do destinatário (Anexo VII,
# coluna NFSeLocIncidIBS, v1.03.00 da NT 009). Como a DPS vai com indDest = 0, o destinatário é o tomador.
# Nesses casos a Sefin exige o tomador com CNPJ/CPF e endereço nacional (E0239, visto em 16/11/2026).
INCIDENCIA_NO_TOMADOR = {"010106", "100101", "100301", "100501",
                         "010103", "100102", "100201", "100302", "100401", "100502", "100601"}


def codigos_ibscbs_validos(d: DadosDps) -> bool:
    return (d.cindop or "").isdigit() and len(d.cindop) == 6 and (d.cclasstrib or "").isdigit() and len(d.cclasstrib) == 6


def validar(d: DadosDps) -> None:
    """Regras que dá para conferir antes de enviar, com mensagens em português."""
    if d.subst is not None:
        s = d.subst
        if not (s.chave.isdigit() and len(s.chave) == 50):
            raise DpsInvalida("A chave da NFS-e substituída deve ter 50 dígitos.")
        if s.motivo not in MOTIVOS_SUBSTITUICAO:
            raise DpsInvalida("Escolha o motivo da substituição.")
        if not 15 <= len(" ".join(s.justificativa.split())) <= 255:
            raise DpsInvalida("Explique o motivo da substituição com 15 a 255 caracteres.")
    if d.valor <= 0:
        raise DpsInvalida("Informe o valor do serviço.")
    if d.desconto_incondicionado < 0 or d.desconto_incondicionado >= d.valor:
        raise DpsInvalida("O desconto deve ser menor que o valor do serviço.")
    r = d.retencoes
    if min(r.pis, r.cofins, r.csll, r.irrf, r.cp) < 0:
        raise DpsInvalida("Os valores retidos não podem ser negativos.")
    if d.prestador.op_simples == "2" and r.federais > 0:
        raise DpsInvalida("MEI não informa retenção de tributos federais (E0676).")
    for nome, v in (("INSS", r.cp), ("IRRF", r.irrf)):
        if v >= d.valor:
            raise DpsInvalida(f"A retenção de {nome} deve ser menor que o valor do serviço.")
    if r.federais >= d.valor - d.desconto_incondicionado:
        raise DpsInvalida("As retenções somadas não podem chegar ao valor do serviço.")
    if precisa_aliquota(d.prestador, r.iss):
        if d.aliquota_iss is None or not Decimal("0") < d.aliquota_iss <= Decimal("5"):
            raise DpsInvalida("Com ISS retido, a ME/EPP do Simples informa a alíquota efetiva de ISS (até 5%).")
    if d.competencia > (d.emitido_em or datetime.now(BRASILIA)).date():
        raise DpsInvalida("A competência não pode ser posterior à data de emissão (E0015).")
    if not d.descricao.strip():
        raise DpsInvalida("Informe a descrição do serviço.")
    if r.iss and (d.tomador is None or not d.tomador.tem_endereco):
        raise DpsInvalida("Com ISS retido, informe o tomador com endereço completo (E0237).")
    estrangeiro = d.tomador is not None and d.tomador.estrangeiro
    if estrangeiro:
        t = d.tomador
        if not (t.nif or t.nao_nif in ("1", "2")):
            raise DpsInvalida("Tomador no exterior: informe o NIF (número de identificação fiscal do país dele) ou o motivo de não ter.")
        if not t.tem_endereco:
            raise DpsInvalida("Tomador no exterior: informe o endereço completo (país, código postal, cidade, estado ou "
                              "província, logradouro, número e bairro) (E0242).")
        if d.comex is None or d.comex.valor_moeda <= 0:
            raise DpsInvalida("Tomador no exterior: informe a moeda e o valor do serviço nessa moeda (comércio exterior, E0330).")
        if r.iss:
            raise DpsInvalida("Tomador no exterior não retém ISS: desmarque o ISS retido.")
    trib = trib_issqn(d)
    if trib not in TRIB_ISSQN:
        raise DpsInvalida("Tributação do ISSQN inválida: use 1 (tributável), 2 (imunidade), 3 (exportação) ou 4 "
                          "(não incidência).")
    if (d.exportacao or trib == "3") and not estrangeiro:
        raise DpsInvalida("Exportação de serviço só com tomador no exterior.")
    if d.ctribnac.startswith("99") and trib != "4":
        raise DpsInvalida(f"O serviço {formatar_codigo(d.ctribnac)} não tem incidência de ISSQN: a tributação do ISSQN "
                          "deve ser 4 - Não incidência (E0532).")
    if trib == "2":
        if d.tp_imunidade not in TIPOS_IMUNIDADE:
            raise DpsInvalida("Com imunidade, escolha o tipo de imunidade do ISSQN (E0592).")
    elif d.tp_imunidade:
        raise DpsInvalida("O tipo de imunidade só vale com a tributação do ISSQN 2 - Imunidade (E0592).")
    if trib != "1" and r.iss:
        raise DpsInvalida(f"Com {TRIB_ISSQN[trib].lower()}, não há ISS retido: desmarque o ISS retido (E0580).")
    if exige_ibscbs(d.prestador) and not codigos_ibscbs_validos(d):
        raise DpsInvalida("Empresa fora do Simples: informe o cIndOp e o cClassTrib (IBS/CBS) no cadastro do serviço. "
                          "O cadastro sugere os códigos pela NBS (Anexo VIII da NFS-e).")
    _validar_especiais(d)
    if (exige_ibscbs(d.prestador) and d.cindop in INCIDENCIA_NO_TOMADOR and d.cclasstrib[:3] not in CST_SEM_TRIBUTACAO
            and (d.tomador is None or not d.tomador.tem_endereco)):
        raise DpsInvalida("Com IBS/CBS no endereço do tomador (cIndOp " + d.cindop + "), informe o tomador com CNPJ ou "
                          "CPF e endereço completo (E0239).")


def _validar_especiais(d: DadosDps, ibscbs: bool | None = None) -> None:
    """Obra, evento e imóvel exigidos pelo código do serviço (E0370, E0390, E0932)."""
    from app.emissor import especiais as esp
    cod = formatar_codigo(d.ctribnac)
    if esp.pede_obra(d.ctribnac) and not d.obra:
        raise DpsInvalida(f"O serviço {cod} é de obra: informe a obra (CNO, CIB ou endereço) (E0370).")
    if esp.pede_evento(d.ctribnac) and not d.evento:
        raise DpsInvalida(f"O serviço {cod} é de evento: informe o nome, as datas e o endereço do evento (E0390).")
    vai_ibscbs = exige_ibscbs(d.prestador) if ibscbs is None else ibscbs
    if vai_ibscbs and esp.pede_imovel(d.ctribnac, d.cindop) and not d.imovel:
        raise DpsInvalida(f"O cIndOp {d.cindop} é de operação com imóvel: informe o imóvel (CIB ou endereço) (E0932).")
    if vai_ibscbs:
        op = d.operacao or {}
        tipo, ente = op.get("tipo"), op.get("ente_governamental")
        if ente and (d.tomador is None or len(d.tomador.documento or "") != 14):
            raise DpsInvalida("Compra de governo: informe o órgão público como tomador, com CNPJ.")
        if esp.pede_operacao(d.ctribnac, ente) and not tipo:
            motivo = "Compra de governo" if ente else f"O serviço {cod}"
            raise DpsInvalida(f"{motivo} exige o tipo da operação: diga se o serviço e o pagamento acontecem juntos ou em "
                              "momentos diferentes (E0903).")
        if tipo in esp.TIPOS_COM_REFERENCIA and not op.get("notas_referenciadas"):
            raise DpsInvalida("Informe a chave da NFS-e " + ("do serviço já prestado" if tipo == "2" else
                              "do pagamento já recebido") + ": este tipo de operação exige a nota de referência (E0905).")
    if d.materiais:
        if not esp.aceita_materiais(d.ctribnac):
            raise DpsInvalida(f"O serviço {cod} não tem dedução de materiais: ela só vale nos itens 7.02 e 7.05.")
        if d.prestador.op_simples == "2":
            raise DpsInvalida("O MEI não informa dedução de materiais na NFS-e.")
        if d.valor_materiais >= d.valor - d.desconto_incondicionado:
            raise DpsInvalida("O valor dos materiais deve ser menor que o valor do serviço menos o desconto.")
    for g, rotulo, cod_erro in ((d.obra, "da obra", "E0380"), (d.evento, "do evento", "E0398")):
        mun = ((g or {}).get("endereco") or {}).get("cod_municipio")
        if mun and mun != d.cod_municipio_prestacao:
            raise DpsInvalida(f"O endereço {rotulo} é de outro município ({mun}) que o local da prestação "
                              f"({d.cod_municipio_prestacao}): a Sefin exige o mesmo município ({cod_erro}).")


def formatar_codigo(c: str | None) -> str:
    c = c or ""
    return f"{c[:2]}.{c[2:4]}.{c[4:6]}" if len(c) == 6 else c


def _e(pai, tag, texto=None):
    el = etree.SubElement(pai, f"{{{NS}}}{tag}")
    if texto is not None:
        el.text = str(texto)
    return el


def _dh_emissao(d: DadosDps, margem: timedelta) -> datetime:
    """dhEmi um pouco no passado: o relógio da Sefin Nacional e o do ISSNet ficam alguns segundos atrás do
    nosso, e um dhEmi "no futuro" para eles volta E0008. Nunca antes do dia da competência (dCompet <= dhEmi)."""
    agora = (d.emitido_em or datetime.now(BRASILIA)).astimezone(BRASILIA).replace(microsecond=0)
    inicio_competencia = datetime.combine(d.competencia, datetime.min.time(), BRASILIA)
    return max(agora - margem, min(agora, inicio_competencia))


def montar(d: DadosDps, leiaute: str | None = None) -> etree._Element:
    validar(d)
    nt009 = (leiaute or leiaute_do_ambiente(d.ambiente)) == NT009
    emitido = _dh_emissao(d, timedelta(minutes=1))
    raiz = etree.Element(f"{{{NS}}}DPS", nsmap={None: NS}, versao=VERSAO_LEIAUTE[NT009 if nt009 else NT004])
    inf = etree.SubElement(raiz, f"{{{NS}}}infDPS", Id=d.id_dps)
    _e(inf, "tpAmb", d.ambiente)
    _e(inf, "dhEmi", emitido.isoformat())
    _e(inf, "verAplic", VERSAO_APLICATIVO)
    _e(inf, "serie", int(d.serie))
    _e(inf, "nDPS", int(d.numero))
    _e(inf, "dCompet", d.competencia.isoformat())
    _e(inf, "tpEmit", 1)
    if nt009:
        _e(inf, "finNFSe", 0)  # NFS-e regular
    _e(inf, "cLocEmi", d.prestador.cod_municipio)
    _subst(inf, d)

    p = _e(inf, "prest")
    _e(p, "CNPJ", d.prestador.cnpj)
    if d.prestador.inscricao_municipal:
        _e(p, "IM", d.prestador.inscricao_municipal)
    # xNome e endereço do prestador emitente não vão (E0121): vêm do cadastro nacional
    rt = _e(p, "regTrib")
    _e(rt, "opSimpNac", d.prestador.op_simples)
    if d.prestador.op_simples == "3":
        _e(rt, "regApTribSN", d.prestador.reg_ap_trib_sn or "1")
    _e(rt, "regEspTrib", reg_esp_trib(d))

    if d.tomador:
        _toma(inf, d.tomador, 300)
    if nt009:
        _e(inf, "indDest", 0)  # o destinatário é o próprio tomador

    s = _e(inf, "serv")
    _e(_e(s, "locPrest"), "cLocPrestacao", d.cod_municipio_prestacao)
    cs = _e(s, "cServ")
    _e(cs, "cTribNac", d.ctribnac)
    if d.ctribmun:
        _e(cs, "cTribMun", d.ctribmun)
    if nt009:
        _e(cs, "cNBS", d.cnbs)
        _e(cs, "xDescServ", d.descricao[:2000])
    else:
        _e(cs, "xDescServ", d.descricao[:2000])
        _e(cs, "cNBS", d.cnbs)
    _comex(s, d, nt009)
    _obra(s, d)
    _evento(s, d)
    if d.info_complementar:
        _e(_e(s, "infoCompl"), "xInfComp", d.info_complementar[:2000])

    v = _e(inf, "valores")
    _e(_e(v, "vServPrest"), "vServ", _dec(d.valor))
    if d.desconto_incondicionado > 0:
        _e(_e(v, "vDescCondIncond"), "vDescIncond", _dec(d.desconto_incondicionado))
    _materiais(v, d, nt009)
    tr = _e(v, "trib")
    tm = _e(tr, "tribMun")
    _trib_issqn(tm, d)
    _e(tm, "tpRetISSQN", 2 if d.retencoes.iss else 1)  # 2 = retido pelo tomador
    if precisa_aliquota(d.prestador, d.retencoes.iss) and trib_issqn(d) == "1":
        _e(tm, "pAliq", _dec(d.aliquota_iss))
    _trib_fed(tr, d)
    tt = _e(tr, "totTrib")
    if d.prestador.op_simples == "3":
        # ME/EPP informa o percentual aproximado do Simples, nunca indTotTrib (E0712)
        _e(tt, "pTotTribSN", _dec(d.percentual_tributos_sn if d.percentual_tributos_sn is not None else Decimal("0")))
    else:
        # Não optante: a Sefin recusa indTotTrib e pTotTribSN (E0713); vai o percentual aproximado, zerado
        pt = _e(tt, "pTotTrib")
        for tag in ("pTotTribFed", "pTotTribEst", "pTotTribMun"):
            _e(pt, tag, "0.00")
    if exige_ibscbs(d.prestador):
        _ibscbs(inf, d, nt009)
    return raiz


def _toma(inf, t: TomadorDps, max_nome: int) -> None:
    """Grupo toma: CNPJ/CPF e endereço nacional ou, no exterior, NIF (ou cNaoNIF) e endExt."""
    tm = _e(inf, "toma")
    if t.estrangeiro:
        if t.nif:
            _e(tm, "NIF", t.nif[:40])
        else:
            _e(tm, "cNaoNIF", t.nao_nif)
    else:
        _e(tm, "CNPJ" if len(t.documento) == 14 else "CPF", t.documento)
        if t.inscricao_municipal:
            _e(tm, "IM", t.inscricao_municipal)
    _e(tm, "xNome", t.nome[:max_nome])
    if t.tem_endereco:
        end = _e(tm, "end")
        if t.estrangeiro:
            ext = _e(end, "endExt")
            _e(ext, "cPais", t.pais)
            _e(ext, "cEndPost", t.cod_postal[:11])
            _e(ext, "xCidade", t.cidade[:60])
            _e(ext, "xEstProvReg", t.estado_provincia[:60])
        else:
            nac = _e(end, "endNac")
            _e(nac, "cMun", t.cod_municipio)
            _e(nac, "CEP", t.cep)
        _e(end, "xLgr", t.logradouro[:255])
        _e(end, "nro", t.numero[:60])
        if t.complemento:
            _e(end, "xCpl", t.complemento[:156])
        _e(end, "xBairro", t.bairro[:60])
    if t.telefone:
        _e(tm, "fone", t.telefone)
    if t.email:
        _e(tm, "email", t.email[:80])


# Modo de prestação guardado (códigos da NT 004) -> código da NT 009. A NT 009 não tem mais "presença comercial
# no exterior" e criou "consumo no exterior" e "consumo concomitante".
MODOS_NT009 = {"1": "1", "2": "2", "4": "3", "5": "4", "6": "5"}
MODOS_SO_NT009 = {"5", "6"}


def _comex(s, d: DadosDps, nt009: bool = False) -> None:
    """Grupo comExt (logo depois de cServ). NT 004 e ISSNet: com vServMoeda. NT 009: sem vServMoeda (o valor
    em moeda estrangeira só vai como vFatura, quando houver fatura) e com os modos renumerados."""
    c = d.comex
    if c is None or d.tomador is None or not d.tomador.estrangeiro:
        return
    if nt009:
        if c.modo not in MODOS_NT009:
            raise DpsInvalida("O modo de prestação \"presença comercial no exterior\" não existe mais no leiaute novo da "
                              "NFS-e: escolha outro modo no tomador do exterior.")
        modo = MODOS_NT009[c.modo]
    else:
        if c.modo in MODOS_SO_NT009:
            raise DpsInvalida("Este modo de prestação só existe no leiaute novo da NFS-e, que este ambiente ainda não "
                              "usa: escolha outro modo no tomador do exterior.")
        modo = c.modo
    g = _e(s, "comExt")
    _e(g, "mdPrestacao", modo)
    _e(g, "vincPrest", c.vinculo)
    _e(g, "tpMoeda", c.moeda)
    if not nt009:
        _e(g, "vServMoeda", _dec(c.valor_moeda))
    for tag, v in (("mecAFComexP", c.mec_prestador), ("mecAFComexT", c.mec_tomador), ("movTempBens", c.mov_temp_bens),
                   ("mdic", c.mdic)):
        _e(g, tag, v)


def _end_simples(pai, e: dict) -> None:
    """Endereço da obra, do evento ou do imóvel (TCEnderObraEvento, TCEnderecoSimples, TCEnderImovel): CEP,
    logradouro, número, complemento e bairro; o município é o do CEP."""
    end = _e(pai, "end")
    _e(end, "CEP", e["cep"])
    _e(end, "xLgr", e["logradouro"][:255])
    _e(end, "nro", e["numero"][:60])
    if e.get("complemento"):
        _e(end, "xCpl", e["complemento"][:156])
    _e(end, "xBairro", e["bairro"][:60])


def _end_issnet(pai, e: dict, cod_municipio: str) -> None:
    """ISSNet do DF: endereço completo (TCEndereco, com o município)."""
    end = _e(pai, "end")
    nac = _e(end, "endNac")
    _e(nac, "cMun", e.get("cod_municipio") or cod_municipio)
    _e(nac, "CEP", e["cep"])
    _e(end, "xLgr", e["logradouro"][:255])
    _e(end, "nro", e["numero"][:60])
    if e.get("complemento"):
        _e(end, "xCpl", e["complemento"][:156])
    _e(end, "xBairro", e["bairro"][:60])


def _obra(s, d: DadosDps, issnet: bool = False) -> None:
    """Grupo obra (depois de comExt). Sefin: CNO, CIB ou endereço (um só). ISSNet: sempre o endereço."""
    o = d.obra
    if not o:
        return
    g = _e(s, "obra")
    if o.get("inscricao_imobiliaria"):
        _e(g, "inscImobFisc", o["inscricao_imobiliaria"])
    if issnet:
        _end_issnet(g, o["endereco"], d.cod_municipio_prestacao)
    elif o.get("cno"):
        _e(g, "cObra", o["cno"])
    elif o.get("cib"):
        _e(g, "cCIB", o["cib"])
    else:
        _end_simples(g, o["endereco"])


def _fornecedor(pai, doc: dict) -> None:
    if doc.get("fornecedor_documento"):
        f = _e(pai, "fornec")
        _e(f, "CNPJ" if len(doc["fornecedor_documento"]) == 14 else "CPF", doc["fornecedor_documento"])
        _e(f, "xNome", doc["fornecedor_nome"][:300])


def _materiais(v, d: DadosDps, nt009: bool = False) -> None:
    """Materiais fora da base do ISS (tipo 2 - Materiais), logo depois de vDescCondIncond.
    NT 004 e ISSNet: vDedRed com vDR ou documentos/docDedRed. NT 009: vAjusteBC com vAjusteBCISSQN ou
    documentos/docAjusteBC. Com documentos, o valor deduzido é a soma do usado em cada um."""
    m = d.materiais
    if not m:
        return
    docs = m.get("documentos") or []
    if nt009:
        g = _e(v, "vAjusteBC")
        if not docs:
            _e(g, "vAjusteBCISSQN", _dec(d.valor_materiais))
            return
        lista = _e(g, "documentos")
        for doc in docs:
            x = _e(lista, "docAjusteBC")
            _e(x, "tpAjusteBC", 2)
            _e(x, "vTotDoc", doc["valor_total"])
            _e(x, "vAjusteAplic", doc["valor_usado"])
            _e(x, "dtEmiDoc", doc["data"])
            if doc["tipo"] in ("nfe", "nfse"):
                df = _e(x, "dFeNacional")
                _e(df, "tipoChaveDFe", 2 if doc["tipo"] == "nfe" else 1)
                _e(df, "chaveDFe", doc["chave"])
            else:
                o = _e(x, "docOutro")
                _e(o, "nDoc", doc["numero"][:255])
                _e(o, "xDoc", doc["descricao"][:255])
            _fornecedor(x, doc)
        return
    g = _e(v, "vDedRed")
    if not docs:
        _e(g, "vDR", _dec(d.valor_materiais))
        return
    lista = _e(g, "documentos")
    for doc in docs:
        x = _e(lista, "docDedRed")
        if doc["tipo"] == "nfe":
            _e(x, "chNFe", doc["chave"])
        elif doc["tipo"] == "nfse":
            _e(x, "chNFSe", doc["chave"])
        else:
            _e(x, "nDoc", f"{doc['numero']} - {doc['descricao']}"[:255])
        _e(x, "tpDedRed", 2)
        _e(x, "dtEmiDoc", doc["data"])
        _e(x, "vDedutivelRedutivel", doc["valor_total"])
        _e(x, "vDeducaoReducao", doc["valor_usado"])
        _fornecedor(x, doc)


def _evento(s, d: DadosDps, issnet: bool = False) -> None:
    """Grupo atvEvento (depois de obra). Sefin: identificação do município ou endereço. ISSNet: endereço."""
    v = d.evento
    if not v:
        return
    g = _e(s, "atvEvento")
    _e(g, "xNome", v["nome"][:255])
    _e(g, "dtIni", v["inicio"])
    _e(g, "dtFim", v["fim"])
    if issnet:
        _end_issnet(g, v["endereco"], d.cod_municipio_prestacao)
    elif v.get("identificacao") and not v.get("endereco"):
        _e(g, "idAtvEvt", v["identificacao"])
    else:
        _end_simples(g, v["endereco"])


def _imovel(ib, d: DadosDps, modo: str) -> None:
    """Grupo imovel do IBSCBS. NT 004: CIB ou endereço. NT 009: município e unidade imobiliária (CIB ou
    endereço). ISSNet: endereço completo."""
    from app.emissor import especiais as esp
    i = d.imovel
    if not i or esp.pede_obra(d.ctribnac):  # nos códigos de obra o grupo é proibido (E0931)
        return
    g = _e(ib, "imovel")
    end = i.get("endereco") or {}
    if modo == NT009:
        _e(g, "cMun", i.get("cod_municipio") or end.get("cod_municipio") or d.cod_municipio_prestacao)
        g = _e(g, "gUnidImob")
    if i.get("inscricao_imobiliaria"):
        _e(g, "inscImobFisc", i["inscricao_imobiliaria"])
    if modo == "issnet":
        _end_issnet(g, end, i.get("cod_municipio") or d.cod_municipio_prestacao)
    elif i.get("cib"):
        _e(g, "cCIB", i["cib"])
    else:
        _end_simples(g, end)


def _operacao(ib, d: DadosDps, nt009: bool = False) -> None:
    """tpOper, gRefNFSe e tpEnteGov, logo depois do cIndOp nos três leiautes."""
    from app.emissor import especiais as esp
    op = d.operacao or {}
    tipo, ente = op.get("tipo"), op.get("ente_governamental")
    if not tipo or not esp.leva_operacao(d.ctribnac, ente, nt009):
        return
    _e(ib, "tpOper", tipo)
    if tipo in esp.TIPOS_COM_REFERENCIA:
        g = _e(ib, "gRefNFSe")
        for chave in op["notas_referenciadas"]:
            _e(g, "refNFSe", chave)
    if ente:
        _e(ib, "tpEnteGov", ente)


def _trib_issqn(tm, d: DadosDps) -> None:
    """tribISSQN: 1 tributável, 2 imunidade (com tpImunidade), 3 exportação (com o país do resultado),
    4 não incidência."""
    trib = trib_issqn(d)
    _e(tm, "tribISSQN", trib)
    if trib == "3":
        _e(tm, "cPaisResult", d.tomador.pais)
    elif trib == "2":
        _e(tm, "tpImunidade", d.tp_imunidade)


def reg_esp_trib(d: DadosDps) -> str:
    """Fora da operação tributável o regime especial vai como 0 - Nenhum (E0172)."""
    return d.prestador.reg_esp_trib if trib_issqn(d) == "1" else "0"


def _subst(inf, d: DadosDps) -> None:
    """Logo depois de cLocEmi, nos dois leiautes da Sefin e no ISSNet do DF."""
    if d.subst is None:
        return
    s = _e(inf, "subst")
    _e(s, "chSubstda", d.subst.chave)
    _e(s, "cMotivo", d.subst.motivo)
    _e(s, "xMotivo", " ".join(d.subst.justificativa.split())[:255])


def _trib_fed(tr, d: DadosDps) -> None:
    """tribFed: retenções federais e, fora do Simples, a apuração própria do PIS/COFINS (CST, base e alíquotas).
    A base é o valor do serviço, como nas notas do emissor nacional e do ISSNet."""
    r = d.retencoes
    if r.federais <= 0 and not r.apuracao_propria:
        return
    tf = _e(tr, "tribFed")
    if r.contribuicoes > 0 or r.apuracao_propria:
        pc = _e(tf, "piscofins")
        _e(pc, "CST", r.cst_piscofins or "00")
        if r.aliq_pis is not None and r.aliq_cofins is not None and (r.aliq_pis or r.aliq_cofins):
            base = d.valor
            _e(pc, "vBCPisCofins", _dec(base))
            _e(pc, "pAliqPis", _dec(r.aliq_pis))
            _e(pc, "pAliqCofins", _dec(r.aliq_cofins))
            _e(pc, "vPis", _dec((base * r.aliq_pis / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)))
            _e(pc, "vCofins", _dec((base * r.aliq_cofins / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)))
        _e(pc, "tpRetPisCofins", r.tp_ret_pis_cofins)
    if r.cp > 0:
        _e(tf, "vRetCP", _dec(r.cp))
    if r.irrf > 0:
        _e(tf, "vRetIRRF", _dec(r.irrf))
    if r.contribuicoes > 0:
        _e(tf, "vRetCSLL", _dec(r.contribuicoes))


def _ibscbs(inf, d: DadosDps, nt009: bool) -> None:
    """Grupo IBSCBS (último do infDPS). Só a classificação vai na DPS: a base e os valores de IBS e CBS
    (alíquotas de teste de 2026: CBS 0,9% e IBS 0,1%) são calculados pela Sefin com a calculadora oficial.
    - NT 004: finNFSe aqui dentro; CST e cClassTrib dentro de trib/gIBSCBS; cIndOp obrigatório;
    - NT 009: finNFSe e indDest no infDPS; CST e cClassTrib direto em trib; cIndOp e gIBSCBS só
      quando o CST tem tributação a detalhar."""
    cst = d.cclasstrib[:3]
    ib = _e(inf, "IBSCBS")
    if not nt009:
        _e(ib, "finNFSe", 0)  # NFS-e regular
    if not nt009 or cst not in CST_SEM_TRIBUTACAO:
        _e(ib, "cIndOp", d.cindop)
    _operacao(ib, d, nt009)
    if not nt009:
        _e(ib, "indDest", 0)  # o destinatário é o próprio tomador (na NT 009 vai no infDPS)
    _imovel(ib, d, NT009 if nt009 else NT004)
    trib = _e(_e(ib, "valores"), "trib")
    if nt009:
        _e(trib, "CST", cst)
        _e(trib, "cClassTrib", d.cclasstrib)
    else:
        g = _e(trib, "gIBSCBS")
        _e(g, "CST", cst)
        _e(g, "cClassTrib", d.cclasstrib)


def validar_issnet(d: DadosDps) -> None:
    """Regras do ISSNet do DF além das comuns (manual Nota Control v1.01 e schema_v101)."""
    validar(d)
    if not (d.prestador.inscricao_municipal or "").strip():
        raise DpsInvalida("Informe a inscrição municipal da empresa nos dados do prestador: o ISSNet do DF exige.")
    if not (d.ctribmun or "").isdigit() or not 1 <= len(d.ctribmun) <= 10:
        raise DpsInvalida("Escolha o código de tributação municipal do DF (cTribMun) no cadastro do serviço: "
                          "o ISSNet exige.")
    if not codigos_ibscbs_validos(d):
        raise DpsInvalida("Informe o cIndOp e o cClassTrib (IBS/CBS) no cadastro do serviço: o ISSNet exige o grupo "
                          "IBSCBS desde 01/10/2026.")
    if d.comex is not None and d.comex.vinculo == "0" and d.tomador is not None and d.tomador.estrangeiro:
        raise DpsInvalida("No ISSNet do DF não existe a opção \"sem vínculo\" entre prestador e tomador: escolha o vínculo "
                          "ou \"Desconhecido\".")
    _validar_especiais(d, ibscbs=True)
    for g, rotulo in ((d.obra, "da obra"), (d.evento, "do evento"), (d.imovel, "do imóvel")):
        if g and not g.get("endereco"):
            raise DpsInvalida(f"No ISSNet do DF, informe o endereço {rotulo} (CEP, logradouro, número e bairro).")
    if d.tomador and not d.tomador.estrangeiro and len(d.tomador.documento) == 14 and not d.tomador.tem_endereco:
        raise DpsInvalida("No ISSNet do DF, tomador com CNPJ precisa do endereço completo (CEP, município, logradouro, "
                          "número e bairro) (E0235).")


def montar_issnet(d: DadosDps) -> etree._Element:
    """DPS no leiaute do ISSNet do DF. Mesmo namespace e Id da DPS nacional; a assinatura é outra
    (assinatura.ISSNET) e o envio vai dentro de GerarNfseEnvio."""
    validar_issnet(d)
    emitido = _dh_emissao(d, timedelta(minutes=2))
    raiz = etree.Element(f"{{{NS}}}DPS", nsmap={None: NS}, versao="1.01")
    inf = etree.SubElement(raiz, f"{{{NS}}}infDPS", Id=d.id_dps)
    _e(inf, "tpAmb", d.ambiente)
    _e(inf, "dhEmi", emitido.isoformat())
    _e(inf, "verAplic", VERSAO_APLICATIVO)
    _e(inf, "serie", int(d.serie))
    _e(inf, "nDPS", int(d.numero))
    _e(inf, "dCompet", d.competencia.isoformat())
    _e(inf, "tpEmit", 1)
    _e(inf, "cLocEmi", d.prestador.cod_municipio)
    _subst(inf, d)

    p = _e(inf, "prest")
    _e(p, "CNPJ", d.prestador.cnpj)
    _e(p, "IM", d.prestador.inscricao_municipal.strip())
    rt = _e(p, "regTrib")
    _e(rt, "opSimpNac", d.prestador.op_simples)
    if d.prestador.op_simples == "3":
        _e(rt, "regApTribSN", d.prestador.reg_ap_trib_sn or "1")
    _e(rt, "regEspTrib", reg_esp_trib(d))

    if d.tomador:
        _toma(inf, d.tomador, 150)

    s = _e(inf, "serv")
    _e(_e(s, "locPrest"), "cLocPrestacao", d.cod_municipio_prestacao)
    cs = _e(s, "cServ")
    _e(cs, "cTribNac", d.ctribnac)
    _e(cs, "cTribMun", int(d.ctribmun))
    _e(cs, "xDescServ", d.descricao[:2000])
    if d.cnbs:
        _e(cs, "cNBS", d.cnbs)
    _comex(s, d)
    _obra(s, d, issnet=True)
    _evento(s, d, issnet=True)
    if d.info_complementar:
        _e(_e(s, "infoCompl"), "xInfComp", d.info_complementar[:2000])

    v = _e(inf, "valores")
    _e(_e(v, "vServPrest"), "vServ", _dec(d.valor))
    if d.desconto_incondicionado > 0:
        _e(_e(v, "vDescCondIncond"), "vDescIncond", _dec(d.desconto_incondicionado))
    _materiais(v, d)
    tr = _e(v, "trib")
    tm = _e(tr, "tribMun")
    _trib_issqn(tm, d)
    _e(tm, "tpRetISSQN", 2 if d.retencoes.iss else 1)
    # pAliq não vai: "a alíquota do ISS é definida pela legislação municipal e se informada será erro" (manual 5.1)
    _trib_fed(tr, d)
    tt = _e(tr, "totTrib")
    if d.prestador.op_simples == "3":
        _e(tt, "pTotTribSN", _dec(d.percentual_tributos_sn if d.percentual_tributos_sn is not None else Decimal("0")))
    else:
        # Não optante: o ISSNet recusa indTotTrib (E0713); vai o percentual aproximado, zerado
        pt = _e(tt, "pTotTrib")
        for tag in ("pTotTribFed", "pTotTribEst", "pTotTribMun"):
            _e(pt, tag, "0.00")

    ib = _e(inf, "IBSCBS")
    _e(ib, "finNFSe", 0)            # NFS-e regular
    _e(ib, "cIndOp", d.cindop)
    _operacao(ib, d)
    _e(ib, "indDest", 0)            # o destinatário é o próprio tomador
    _imovel(ib, d, "issnet")
    g = _e(_e(_e(ib, "valores"), "trib"), "gIBSCBS")
    _e(g, "CST", d.cclasstrib[:3])  # o CST são os 3 primeiros dígitos do cClassTrib
    _e(g, "cClassTrib", d.cclasstrib)
    return raiz


@lru_cache
def _schema_issnet() -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(str(XSD / "issnet" / "schema_v101.xsd")))


def validar_xsd_issnet(envio) -> None:
    """Valida a mensagem inteira (GerarNfseEnvio, CancelarNfseEnvio...) no schema_v101 da Nota Control."""
    schema = _schema_issnet()
    if not schema.validate(envio):
        erros = "; ".join(f"{e.message}" for e in list(schema.error_log)[:3])
        raise DpsInvalida(f"O XML não passou na validação do esquema do ISSNet: {erros}")


@dataclass
class Cancelamento:
    ambiente: int
    cnpj_autor: str
    chave: str
    motivo: str        # 1 erro na emissão | 2 serviço não prestado | 9 outros
    justificativa: str
    emitido_em: datetime | None = None


def montar_cancelamento(c: Cancelamento) -> etree._Element:
    just = " ".join(c.justificativa.split())
    if c.motivo not in ("1", "2", "9"):
        raise DpsInvalida("Escolha o motivo do cancelamento.")
    if not 15 <= len(just) <= 255:
        raise DpsInvalida("A justificativa do cancelamento deve ter de 15 a 255 caracteres.")
    quando = (c.emitido_em or datetime.now(BRASILIA)).astimezone(BRASILIA).replace(microsecond=0) - timedelta(seconds=30)
    # O evento segue a versão do leiaute do ambiente: a produção restrita recusa "1.01" também aqui (E1235).
    raiz = etree.Element(f"{{{NS}}}pedRegEvento", nsmap={None: NS}, versao=VERSAO_LEIAUTE[leiaute_do_ambiente(c.ambiente)])
    inf = etree.SubElement(raiz, f"{{{NS}}}infPedReg", Id=f"PRE{c.chave}101101")
    for tag, val in (("tpAmb", c.ambiente), ("verAplic", VERSAO_APLICATIVO), ("dhEvento", quando.isoformat()),
                     ("CNPJAutor", c.cnpj_autor), ("chNFSe", c.chave)):
        _e(inf, tag, val)
    ev = _e(inf, "e101101")
    _e(ev, "xDesc", "Cancelamento de NFS-e")
    _e(ev, "cMotivo", c.motivo)
    _e(ev, "xMotivo", just)
    return raiz


@lru_cache
def _schema(leiaute: str, arquivo: str) -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(str(XSD / _PASTA_XSD[leiaute] / arquivo)))


def validar_xsd(raiz, ambiente: int, arquivo: str = "DPS_v1.01.xsd", leiaute: str | None = None) -> None:
    schema = _schema(leiaute or leiaute_do_ambiente(ambiente), arquivo)
    if not schema.validate(raiz):
        erros = "; ".join(f"{e.message}" for e in list(schema.error_log)[:3])
        raise DpsInvalida(f"O XML não passou na validação do esquema oficial: {erros}")


def serializar(raiz) -> bytes:
    """A declaração XML com UTF-8 é obrigatória (sem ela a Sefin devolve E1229)."""
    return etree.tostring(raiz, xml_declaration=True, encoding="UTF-8")
