"""Modelo de dados (seção 4 do plano). O banco é a fonte da verdade do status."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, Numeric, String, Text,
    UniqueConstraint, text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def agora() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Convite(Base):
    """Código de uso único para cadastrar um escritório (CONTASK_CADASTRO=convite). Só o hash fica gravado."""
    __tablename__ = "convite"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo_hash: Mapped[str] = mapped_column(String(64), unique=True)
    descricao: Mapped[str] = mapped_column(String(200))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    usado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revogado: Mapped[bool] = mapped_column(Boolean, default=False)
    escritorio_id: Mapped[int | None] = mapped_column(ForeignKey("escritorio.id", ondelete="SET NULL"))


class Escritorio(Base):
    """Cliente que paga. Um usuário vê todas as empresas deste escritório."""
    __tablename__ = "escritorio"
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(200))
    # contador: contabilidade com várias empresas clientes | empresa: a própria empresa, um CNPJ só (foco no emissor)
    tipo: Mapped[str] = mapped_column(String(10), default="contador", server_default="contador")
    # teste (teste grátis, até teste_ate) | ativo | suspenso (ninguém entra; buscas e recorrências param)
    situacao: Mapped[str] = mapped_column(String(10), default="ativo", server_default="ativo")
    teste_ate: Mapped[date | None] = mapped_column(Date)
    # O que a conta contratou: completo (todo o Contask NF) | reforma (só as ferramentas da reforma tributária)
    produto: Mapped[str] = mapped_column(String(10), default="completo", server_default="completo")
    # Limite de XMLs novos por mês; vazio = o padrão do sistema (CONTASK_LIMITE_XMLS_MES), 0 = sem limite
    limite_xmls_mes: Mapped[int | None] = mapped_column(Integer)
    # Plano contratado (core/planos.py: número de CNPJs e IA); vazio = conta antiga, sem plano escolhido
    plano: Mapped[str | None] = mapped_column(String(30))
    # Mensalidade: controle manual (a cobrança é feita fora do sistema)
    mensalidade: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    dia_vencimento: Mapped[int | None] = mapped_column(Integer)
    proximo_vencimento: Mapped[date | None] = mapped_column(Date)
    # Conta de demonstração (dados fictícios): sem buscas no ADN, na SEFAZ e no ISSNet, emissão pela Sefin
    # simulada, sem e-mail a tomadores, sem certidão paga e sem cobrança (core/demonstracao.py)
    demonstracao: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    # Uso livre (criadores e sócios do Contask): gratuito e sem limites. Sem teste, sem mensalidade e sem cobrança;
    # CNPJs, XMLs e certidões sem limite e o assistente de IA e o MCP liberados. A suspensão continua valendo.
    uso_livre: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    observacoes: Mapped[str | None] = mapped_column(Text)
    criado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=agora)


class EscritorioEvento(Base):
    """Histórico administrativo: situação, plano e pagamentos."""
    __tablename__ = "escritorio_evento"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    momento: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    tipo: Mapped[str] = mapped_column(String(20))  # criado | situacao | plano | pagamento
    descricao: Mapped[str] = mapped_column(Text)
    valor: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))


class Assinatura(Base):
    """Mensalidade cobrada pelo Asaas (app/pagamento): uma por escritório. O pagamento confirmado é que
    libera o acesso (escritorio.situacao, plano e proximo_vencimento); esta tabela guarda o elo com o Asaas."""
    __tablename__ = "assinatura"
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), primary_key=True)
    plano: Mapped[str] = mapped_column(String(30))
    valor: Mapped[Decimal] = mapped_column(Numeric(10, 2))  # preço cheio do plano
    # Valor que está na assinatura do Asaas (difere do preço com desconto por cliente; vazio = `valor`)
    valor_asaas: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    # mensal | anual (anual: 10 mensalidades por 12 meses, cobrada uma vez por ano; desconto não vale)
    ciclo: Mapped[str] = mapped_column(String(6), default="mensal", server_default="mensal")
    forma: Mapped[str] = mapped_column(String(12))  # PIX | BOLETO | CREDIT_CARD
    cpf_cnpj: Mapped[str] = mapped_column(String(14))
    # Dados de cobrança mudados pelo suporte (vazio: nome do escritório e e-mail do primeiro usuário)
    nome_cobranca: Mapped[str | None] = mapped_column(String(200))
    email_cobranca: Mapped[str | None] = mapped_column(String(200))
    cliente_asaas: Mapped[str] = mapped_column(String(40))
    assinatura_asaas: Mapped[str | None] = mapped_column(String(40), index=True)
    # aguardando (primeira cobrança em aberto) | ativa | atrasada | cancelada
    situacao: Mapped[str] = mapped_column(String(12), default="aguardando")
    # Cobrança em aberto: link da fatura do Asaas e vencimento
    cobranca_id: Mapped[str | None] = mapped_column(String(40))
    link_pagamento: Mapped[str | None] = mapped_column(String(300))
    vencimento: Mapped[date | None] = mapped_column(Date)
    ultimo_pagamento_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class DescontoAssinatura(Base):
    """Desconto na mensalidade dado pela administração a um cliente: percentual ou valor fixo, por um número de
    mensalidades. Vale a partir de `primeiro_vencimento` (a próxima mensalidade em aberto ou a vencer quando o
    desconto foi dado, ou a primeira da assinatura) e cobre `meses` vencimentos seguidos; depois volta o preço cheio.
    O valor de cada mensalidade é acertado no Asaas por app/pagamento/desconto.py."""
    __tablename__ = "desconto_assinatura"
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), primary_key=True)
    tipo: Mapped[str] = mapped_column(String(10))  # percentual | valor
    valor: Mapped[Decimal] = mapped_column(Numeric(10, 2))  # % (ex.: 20.00) ou R$ por mês
    meses: Mapped[int] = mapped_column(Integer)
    primeiro_vencimento: Mapped[date | None] = mapped_column(Date)  # vazio: começa na primeira mensalidade
    motivo: Mapped[str | None] = mapped_column(String(200))
    criado_por: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Cobranca(Base):
    """Cobrança do Asaas (boleto, Pix ou cartão): mensalidade da assinatura ou avulsa, gerada pelo suporte.
    Atualizada pelo webhook; é o que a tela Administração > Cobranças mostra."""
    __tablename__ = "cobranca"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # id da cobrança no Asaas
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    cliente_asaas: Mapped[str | None] = mapped_column(String(40))
    tipo: Mapped[str] = mapped_column(String(12), default="mensalidade")  # mensalidade | avulsa
    descricao: Mapped[str | None] = mapped_column(String(300))
    valor: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    vencimento: Mapped[date] = mapped_column(Date, index=True)
    forma: Mapped[str | None] = mapped_column(String(12))
    # Situação do Asaas: PENDING | OVERDUE | RECEIVED | CONFIRMED | RECEIVED_IN_CASH | REFUNDED | DELETED ...
    situacao: Mapped[str] = mapped_column(String(30), default="PENDING")
    link: Mapped[str | None] = mapped_column(String(300))  # fatura (boleto, Pix e cartão)
    boleto: Mapped[str | None] = mapped_column(String(300))  # PDF do boleto
    pago_em: Mapped[date | None] = mapped_column(Date)
    email_enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class PagamentoRegistro(Base):
    """O que já foi tratado: eventos do webhook (o Asaas entrega pelo menos uma vez) e cobranças pagas."""
    __tablename__ = "pagamento_registro"
    chave: Mapped[str] = mapped_column(String(80), primary_key=True)  # evento:<id> | pago:<id da cobrança>
    momento: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Lead(Base):
    """Pedido feito por um formulário do site: teste grátis (conta criada na hora) ou oferta de campanha."""
    __tablename__ = "lead"
    id: Mapped[int] = mapped_column(primary_key=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    nome: Mapped[str] = mapped_column(String(200))  # escritório ou empresa
    # contabilidade | bpo | financeiro | nenhum
    segmento: Mapped[str] = mapped_column(String(20))
    email: Mapped[str] = mapped_column(String(200), index=True)
    telefone: Mapped[str] = mapped_column(String(20))
    origem: Mapped[str | None] = mapped_column(String(300))  # página e campanha (utm)
    ip: Mapped[str | None] = mapped_column(String(64))
    # conta_criada | email_existente | oferta | plano_personalizado | lista_espera (reforma, antes de abrir) | calculadora
    resultado: Mapped[str] = mapped_column(String(20))
    escritorio_id: Mapped[int | None] = mapped_column(ForeignKey("escritorio.id", ondelete="SET NULL"))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    # pendente | enviado | erro | sem_envio (e-mail do sistema não configurado)
    email_status: Mapped[str] = mapped_column(String(12), default="pendente")
    email_enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_erro: Mapped[str | None] = mapped_column(String(300))
    # novo | em_contato | cliente | perdido (acompanhamento comercial)
    etapa: Mapped[str] = mapped_column(String(12), default="novo", server_default="novo")
    observacoes: Mapped[str | None] = mapped_column(Text)
    # Campanha do formulário: None (teste grátis) | black_friday (oferta paga, sem conta criada na hora) | reforma
    campanha: Mapped[str | None] = mapped_column(String(30))
    contato: Mapped[str | None] = mapped_column(String(200))  # nome da pessoa, quando o formulário pede
    # ate_100 | 100_500 | 500_1000 | acima_1000
    notas_mes: Mapped[str | None] = mapped_column(String(20))
    aceita_whatsapp: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    # Identificador do clique do anúncio (gclid, gbraid, wbraid ou fbclid), guardado pelo site junto da origem
    clique: Mapped[str | None] = mapped_column(String(300))
    # Segunda etapa do formulário (depois da conta criada): {"perfil": ..., "respostas": {...}} (api/leads.QUALIFICACAO)
    qualificacao: Mapped[dict | None] = mapped_column(JSON)
    qualificacao_chave: Mapped[str | None] = mapped_column(String(64))  # SHA-256 da chave devolvida ao formulário
    # Calculadora de preços do site (campanha "precificacao"): {"entrada", "resultado", "whatsapp"}; o resultado só vai
    # por e-mail e WhatsApp, nunca para a tela
    calculo: Mapped[dict | None] = mapped_column(JSON)


class Visita(Base):
    """Visualização de página do site de vendas, sem cookie e sem dado pessoal.

    `visitante` é um resumo (HMAC) de IP + navegador + dia: conta pessoas por dia sem guardar o IP e sem
    permitir seguir alguém de um dia para o outro.
    """
    __tablename__ = "visita"
    id: Mapped[int] = mapped_column(primary_key=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    dia: Mapped[date] = mapped_column(Date, index=True)
    pagina: Mapped[str] = mapped_column(String(120))
    canal: Mapped[str] = mapped_column(String(60))  # utm_source, site de onde veio ou "direto"
    meio: Mapped[str | None] = mapped_column(String(60))  # utm_medium
    campanha: Mapped[str | None] = mapped_column(String(100))  # utm_campaign
    conteudo: Mapped[str | None] = mapped_column(String(60), index=True)  # utm_content (código do link rastreado)
    referencia: Mapped[str | None] = mapped_column(String(120))  # domínio de onde veio
    dispositivo: Mapped[str] = mapped_column(String(12))  # celular | computador
    visitante: Mapped[str] = mapped_column(String(16))


class LinkRastreado(Base):
    """Link curto de divulgação (contasknf.com.br/l/<codigo>): redireciona com utm_source, utm_medium,
    utm_campaign e utm_content=<codigo>, e conta os cliques. Administração > Links rastreados."""
    __tablename__ = "link_rastreado"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(40), unique=True)
    nome: Mapped[str] = mapped_column(String(120))  # onde o link foi usado, ex.: "Bio do Instagram"
    destino: Mapped[str] = mapped_column(String(300))  # caminho do site ("/teste-gratis/") ou URL do sistema
    origem: Mapped[str] = mapped_column(String(40))  # utm_source
    meio: Mapped[str] = mapped_column(String(40))  # utm_medium
    campanha: Mapped[str] = mapped_column(String(60))  # utm_campaign
    observacao: Mapped[str | None] = mapped_column(String(300))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))


class LinkClique(Base):
    """Um clique num link rastreado. Sem IP nem cookie: visitante é o mesmo HMAC diário das visitas."""
    __tablename__ = "link_clique"
    id: Mapped[int] = mapped_column(primary_key=True)
    link_id: Mapped[int] = mapped_column(ForeignKey("link_rastreado.id", ondelete="CASCADE"), index=True)
    dia: Mapped[date] = mapped_column(Date, index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    dispositivo: Mapped[str] = mapped_column(String(12))
    referencia: Mapped[str | None] = mapped_column(String(120))
    visitante: Mapped[str] = mapped_column(String(16))


class SiteEvento(Base):
    """Clique importante no site de vendas (planos, teste grátis, WhatsApp). Mesmas regras da Visita:
    sem cookie, sem IP e sem dado pessoal."""
    __tablename__ = "site_evento"
    id: Mapped[int] = mapped_column(primary_key=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    dia: Mapped[date] = mapped_column(Date, index=True)
    nome: Mapped[str] = mapped_column(String(30))  # ver_planos | clique_plano | clique_cta | contato_whatsapp | ver_funcao
    detalhe: Mapped[str | None] = mapped_column(String(60))  # plano, aba ou texto do botão
    pagina: Mapped[str] = mapped_column(String(120))
    visitante: Mapped[str] = mapped_column(String(16))


class Certificado(Base):
    __tablename__ = "certificado"
    __table_args__ = (
        UniqueConstraint("escritorio_id", "thumbprint", name="uq_certificado_escritorio_thumbprint"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    titular_doc: Mapped[str] = mapped_column(String(14), index=True)
    titular_nome: Mapped[str] = mapped_column(String(200))
    tipo: Mapped[str] = mapped_column(String(8))  # e-CNPJ | e-CPF
    validade: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    thumbprint: Mapped[str] = mapped_column(String(64))
    pfx_cifrado_path: Mapped[str] = mapped_column(String(500))
    senha_cifrada: Mapped[str] = mapped_column(Text)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Empresa(Base):
    __tablename__ = "empresa"
    __table_args__ = (
        UniqueConstraint("escritorio_id", "cnpj", name="uq_empresa_escritorio_cnpj"),
        # Uma contabilidade por escritório
        Index("ux_empresa_contabilidade", "escritorio_id", unique=True,
              sqlite_where=text("is_contabilidade = 1")),
        # Número da empresa no escritório (o código do cliente no sistema contábil): único quando preenchido
        Index("ux_empresa_numero", "escritorio_id", "numero", unique=True, sqlite_where=text("numero IS NOT NULL")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    cnpj: Mapped[str] = mapped_column(String(14))
    razao_social: Mapped[str] = mapped_column(String(200))
    nome_fantasia: Mapped[str | None] = mapped_column(String(200))
    apelido: Mapped[str | None] = mapped_column(String(100))
    # Número do cliente no escritório (ex.: 1001). Nas exportações a pasta é "1001-Nome"; a API e o MCP aceitam
    # o número no lugar do CNPJ.
    numero: Mapped[str | None] = mapped_column(String(20))
    uf: Mapped[str | None] = mapped_column(String(2))
    municipio: Mapped[str | None] = mapped_column(String(100))
    situacao_cadastral: Mapped[str | None] = mapped_column(String(50))
    dados_brasilapi: Mapped[dict | None] = mapped_column(JSON)
    is_contabilidade: Mapped[bool] = mapped_column(Boolean, default=False)
    modo_certificado: Mapped[str] = mapped_column(String(15), default="contabilidade")  # proprio|contabilidade
    certificado_id: Mapped[int | None] = mapped_column(ForeignKey("certificado.id", ondelete="SET NULL"))
    # Só na contabilidade: segundo certificado de procurador (em geral o e-CPF do contador)
    certificado_extra_id: Mapped[int | None] = mapped_column(ForeignKey("certificado.id", ondelete="SET NULL"))
    # Empresa por procuração: o certificado da contabilidade que tem a procuração dela (descoberto na busca)
    certificado_procurador_id: Mapped[int | None] = mapped_column(ForeignKey("certificado.id", ondelete="SET NULL"))
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)
    # Emite NFS-e pelo emissor do Contask (exige certificado próprio: procuração não assina DPS, E0718)
    emite_nfse: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    # Captura de NF-e de entrada pela SEFAZ, com Ciência da Operação automática (Termos de Uso, seção 5)
    captura_nfe: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class EmissorEmpresa(Base):
    """Dados de prestador para o emissor (grupo prest/regTrib da DPS e numeração)."""
    __tablename__ = "emissor_empresa"
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True)
    inscricao_municipal: Mapped[str | None] = mapped_column(String(15))
    # opSimpNac: 1 não optante | 2 MEI | 3 ME/EPP
    op_simples: Mapped[str] = mapped_column(String(1), default="1")
    # regApTribSN (só ME/EPP): 1 tudo pelo SN | 2 federais pelo SN, ISS fora | 3 tudo fora do SN
    reg_ap_trib_sn: Mapped[str | None] = mapped_column(String(1))
    # regEspTrib: 0 nenhum | 1 ato cooperado | 2 estimativa | 3 microempresa municipal | 4 notário | 5 autônomo | 6 sociedade de profissionais
    reg_esp_trib: Mapped[str] = mapped_column(String(1), default="0")
    serie: Mapped[str] = mapped_column(String(5), default="1")  # 00001–49999: aplicativo próprio
    proximo_numero: Mapped[int] = mapped_column(Integer, default=1)
    cod_municipio: Mapped[str | None] = mapped_column(String(7))  # IBGE do município emissor (cLocEmi)
    # Percentual aproximado de tributos (Lei 12.741). Para ME/EPP vai em pTotTribSN.
    percentual_tributos: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    # Só emite em produção com CONTASK_EMISSOR_PRODUCAO=true E esta liberação; senão, produção restrita.
    # Padrão: produção (decisão de 12/11/2026); a homologação é escolhida empresa por empresa.
    producao_liberada: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    # simples | presumido | real (o Simples acrescenta o texto legal nas informações complementares)
    regime_tributario: Mapped[str | None] = mapped_column(String(10))
    # Texto fixo das informações complementares (dados bancários, observações): entra em toda nota da empresa
    texto_fixo: Mapped[str | None] = mapped_column(Text)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class NotaEmitida(Base):
    """NFS-e emitida pelo Contask (DPS enviada à Sefin Nacional) e o que aconteceu com ela."""
    __tablename__ = "nota_emitida"
    __table_args__ = (
        UniqueConstraint("ambiente", "id_dps", name="uq_nota_emitida_ambiente_id_dps"),
        # Idempotência da API pública: uma referência do sistema do cliente vale por uma nota da empresa
        UniqueConstraint("empresa_id", "referencia", name="uq_nota_emitida_empresa_referencia"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    servico_id: Mapped[int | None] = mapped_column(ForeignKey("servico_emissor.id", ondelete="SET NULL"))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    ambiente: Mapped[int] = mapped_column(Integer)  # 1 produção | 2 produção restrita
    serie: Mapped[str] = mapped_column(String(5))
    numero: Mapped[int] = mapped_column(Integer)
    id_dps: Mapped[str] = mapped_column(String(45))
    # enviando | autorizada | rejeitada | pendente (resultado desconhecido) | cancelada
    situacao: Mapped[str] = mapped_column(String(12), index=True)
    # nacional (Sefin Nacional) | issnet_df (ISSNet do DF) | sao_paulo (Prefeitura de SP), empresas fora do Simples
    canal: Mapped[str] = mapped_column(String(10), default="nacional", server_default="nacional")
    competencia: Mapped[date] = mapped_column(Date)
    tomador: Mapped[dict | None] = mapped_column(JSON)  # cópia dos dados do tomador usados na nota
    # Tomador no exterior: grupo comExt (moeda, valor na moeda, modo...) e se é exportação de serviço
    comercio_exterior: Mapped[dict | None] = mapped_column(JSON)
    # Grupos que o código do serviço exige na DPS: {"obra": {...}, "evento": {...}, "imovel": {...}} (ver emissor.especiais)
    especiais: Mapped[dict | None] = mapped_column(JSON)
    descricao: Mapped[str] = mapped_column(Text)
    ctribnac: Mapped[str] = mapped_column(String(6))
    cnbs: Mapped[str] = mapped_column(String(9))
    ctribmun: Mapped[str | None] = mapped_column(String(10))  # no ISSNet DF: código municipal de até 10 dígitos
    cindop: Mapped[str | None] = mapped_column(String(6))     # IBS/CBS (obrigatório no ISSNet DF)
    cclasstrib: Mapped[str | None] = mapped_column(String(6))
    # Apuração própria do PIS/COFINS (fora do Simples): {"cst": "01", "aliq_pis": 0.65, "aliq_cofins": 3.0}
    piscofins: Mapped[dict | None] = mapped_column(JSON)
    cod_municipio_prestacao: Mapped[str] = mapped_column(String(7))
    valor_servico: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    desconto: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0"))
    iss_retido: Mapped[bool] = mapped_column(Boolean, default=False)
    aliquota_iss: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    ret_pis: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0"))
    ret_cofins: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0"))
    ret_csll: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0"))
    ret_irrf: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0"))
    ret_cp: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0"))
    info_complementar: Mapped[str | None] = mapped_column(Text)
    # Resultado (lido da NFS-e autorizada)
    chave: Mapped[str | None] = mapped_column(String(50), index=True)
    numero_nfse: Mapped[str | None] = mapped_column(String(20))
    valor_iss: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_liquido: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    erros: Mapped[list | None] = mapped_column(JSON)  # [{codigo, descricao, complemento}]
    mensagem: Mapped[str | None] = mapped_column(Text)
    xml_dps_path: Mapped[str | None] = mapped_column(String(500))
    xml_nfse_path: Mapped[str | None] = mapped_column(String(500))
    xml_cancelamento_path: Mapped[str | None] = mapped_column(String(500))
    motivo_cancelamento: Mapped[str | None] = mapped_column(Text)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    autorizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recorrente_id: Mapped[int | None] = mapped_column(ForeignKey("nota_recorrente.id", ondelete="SET NULL"))
    # Substituição: esta nota substitui a NFS-e subst_chave (grupo subst da DPS). Autorizada a substituta, a
    # original do Contask fica cancelada com substituida_por_id apontando para cá.
    subst_chave: Mapped[str | None] = mapped_column(String(50), index=True)
    subst_motivo: Mapped[str | None] = mapped_column(String(2))
    subst_justificativa: Mapped[str | None] = mapped_column(Text)
    substituida_por_id: Mapped[int | None] = mapped_column(ForeignKey("nota_emitida.id", ondelete="SET NULL"))
    # Envio automático por e-mail (nota recorrente), aguardando a autorização: {para, mensagem, tentativas}
    email_pendente: Mapped[dict | None] = mapped_column(JSON)
    # Emitida pela API pública: a chave usada e a referência do sistema do cliente
    chave_api_id: Mapped[int | None] = mapped_column(ForeignKey("chave_api.id", ondelete="SET NULL"))
    referencia: Mapped[str | None] = mapped_column(String(60))


class RpsDisponivel(Base):
    """Numeração de DPS (RPS) liberada pelo ISSNet do DF para a empresa e o que aconteceu com cada número.

    No ISSNet a numeração é do fisco (manual v1.01, 5.2): a empresa só usa os números que o ISSNet lista em
    ConsultarDpsDisponivel. situacao: disponivel | reservado (nota criada, ainda sem resultado) | usado
    (virou nota no Contask) | usado_fora (sumiu da lista sem nota do Contask: usado no portal do ISSNet).
    """
    __tablename__ = "rps_disponivel"
    __table_args__ = (UniqueConstraint("empresa_id", "ambiente", "serie", "numero", name="uq_rps_empresa_numero"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    ambiente: Mapped[int] = mapped_column(Integer)
    serie: Mapped[str] = mapped_column(String(5))
    numero: Mapped[int] = mapped_column(Integer)
    situacao: Mapped[str] = mapped_column(String(12), default="disponivel", index=True)
    nota_id: Mapped[int | None] = mapped_column(ForeignKey("nota_emitida.id", ondelete="SET NULL"))
    visto_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)  # última vez na lista do ISSNet
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class SincronizacaoRps(Base):
    """Última leitura de ConsultarDpsDisponivel por empresa e ambiente (para o painel e os alertas)."""
    __tablename__ = "sincronizacao_rps"
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True)
    ambiente: Mapped[int] = mapped_column(Integer, primary_key=True)
    sincronizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disponiveis: Mapped[int] = mapped_column(Integer, default=0)
    erro: Mapped[str | None] = mapped_column(Text)


class NotaRascunho(Base):
    """Nota preenchida e guardada para emitir depois (os campos do formulário de emissão, em JSON)."""
    __tablename__ = "nota_rascunho"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    dados: Mapped[dict] = mapped_column(JSON)
    # Última validação antes da transmissão: {pronta, erros, alertas, em}; apagada quando o rascunho muda
    validacao: Mapped[dict | None] = mapped_column(JSON)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class NotaRecorrente(Base):
    """Nota emitida automaticamente todo mês no dia escolhido, com variáveis de data na descrição."""
    __tablename__ = "nota_recorrente"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    nome: Mapped[str] = mapped_column(String(120))
    dados: Mapped[dict] = mapped_column(JSON)          # campos da emissão, sem a competência
    dia: Mapped[int] = mapped_column(Integer)           # 1 a 31 (meses mais curtos: último dia)
    competencia: Mapped[str] = mapped_column(String(8), default="atual")  # atual | anterior (em relação à emissão)
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)
    proxima_em: Mapped[date | None] = mapped_column(Date, index=True)
    ultima_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ultima_nota_id: Mapped[int | None] = mapped_column(ForeignKey("nota_emitida.id", ondelete="SET NULL", use_alter=True))
    ultimo_erro: Mapped[str | None] = mapped_column(Text)
    # Envia a nota por e-mail assim que for autorizada. email_para vazio = e-mail do tomador da nota
    email_enviar: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    email_para: Mapped[str | None] = mapped_column(Text)
    # Envia o DANFSe pelo WhatsApp do Contask assim que for autorizada. whatsapp_para vazio = telefone do tomador
    whatsapp_enviar: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    whatsapp_para: Mapped[str | None] = mapped_column(String(30))
    email_mensagem: Mapped[str | None] = mapped_column(Text)
    email_assunto: Mapped[str | None] = mapped_column(Text)  # vazio = assunto padrão; aceita as variáveis de data
    # Aviso a quem cuida da recorrência quando a nota sai: {"email": "a@b", "whatsapp": "5561...", "anexo": true}
    aviso: Mapped[dict | None] = mapped_column(JSON)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class NotaEnvio(Base):
    """Envio de uma NFS-e por e-mail (DANFSe + XML), pela caixa do sistema. Guarda só destinatários e resultado."""
    __tablename__ = "nota_envio"
    __table_args__ = (Index("ix_nota_envio_escritorio_criado", "escritorio_id", "criado_em"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"))
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    chave: Mapped[str] = mapped_column(String(50), index=True)
    nota_id: Mapped[int | None] = mapped_column(ForeignKey("nota.id", ondelete="SET NULL"))
    nota_emitida_id: Mapped[int | None] = mapped_column(ForeignKey("nota_emitida.id", ondelete="SET NULL"))
    recorrente_id: Mapped[int | None] = mapped_column(ForeignKey("nota_recorrente.id", ondelete="SET NULL"))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    para: Mapped[str] = mapped_column(Text)  # destinatários separados por vírgula
    situacao: Mapped[str] = mapped_column(String(10))  # enviado | erro
    erro: Mapped[str | None] = mapped_column(Text)
    automatico: Mapped[bool] = mapped_column(Boolean, default=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class ServicoEmissor(Base):
    """Serviço cadastrado de uma empresa: descrição e códigos. Valor e tributos vêm na emissão."""
    __tablename__ = "servico_emissor"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    # Nome curto para escolher o serviço numa lista (ex.: "Exame e consulta"); não vai na nota
    nome: Mapped[str | None] = mapped_column(String(80))
    descricao: Mapped[str] = mapped_column(Text)              # xDescServ (até 2000)
    ctribnac: Mapped[str] = mapped_column(String(6))           # código de tributação nacional (LC 116)
    cnbs: Mapped[str] = mapped_column(String(9))               # NBS 2.0
    ctribmun: Mapped[str | None] = mapped_column(String(10))   # código municipal (Sefin: 3 dígitos; ISSNet DF: até 10)
    cindop: Mapped[str | None] = mapped_column(String(6))      # IBS/CBS: indicador da operação
    cclasstrib: Mapped[str | None] = mapped_column(String(6))  # IBS/CBS: classificação tributária
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class Tomador(Base):
    """Tomador salvo do escritório, reaproveitado nas próximas notas."""
    __tablename__ = "tomador"
    __table_args__ = (UniqueConstraint("escritorio_id", "documento", name="uq_tomador_escritorio_documento"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    # CNPJ (14) ou CPF (11); no exterior, chave própria: EX + país + NIF (ou nome)
    documento: Mapped[str] = mapped_column(String(40))
    nome: Mapped[str] = mapped_column(String(300))
    inscricao_municipal: Mapped[str | None] = mapped_column(String(15))
    cep: Mapped[str | None] = mapped_column(String(8))
    cod_municipio: Mapped[str | None] = mapped_column(String(7))  # IBGE
    municipio: Mapped[str | None] = mapped_column(String(100))
    uf: Mapped[str | None] = mapped_column(String(2))
    logradouro: Mapped[str | None] = mapped_column(String(255))
    numero: Mapped[str | None] = mapped_column(String(60))
    complemento: Mapped[str | None] = mapped_column(String(156))
    bairro: Mapped[str | None] = mapped_column(String(60))
    telefone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(80))
    # Tomador no exterior
    pais: Mapped[str | None] = mapped_column(String(2))  # ISO 2 (nunca BR); vazio = Brasil
    nif: Mapped[str | None] = mapped_column(String(40))
    nao_nif: Mapped[str | None] = mapped_column(String(1))  # sem NIF: 1 dispensado | 2 não exigido
    cod_postal: Mapped[str | None] = mapped_column(String(11))
    cidade: Mapped[str | None] = mapped_column(String(60))
    estado_provincia: Mapped[str | None] = mapped_column(String(60))
    # NF-e: situação no ICMS (1 contribuinte com IE, 2 isento, 9 não contribuinte) e a inscrição estadual
    indicador_ie: Mapped[str | None] = mapped_column(String(1))
    inscricao_estadual: Mapped[str | None] = mapped_column(String(20))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class ProdutoNfe(Base):
    """Produto da empresa para a NF-e e a NFC-e, reaproveitado nas próximas notas."""
    __tablename__ = "produto_nfe"
    __table_args__ = (UniqueConstraint("empresa_id", "codigo", name="uq_produto_nfe_empresa_codigo"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    codigo: Mapped[str] = mapped_column(String(60))
    descricao: Mapped[str] = mapped_column(String(120))
    ncm: Mapped[str] = mapped_column(String(8))
    cest: Mapped[str | None] = mapped_column(String(7))
    gtin: Mapped[str | None] = mapped_column(String(14))
    unidade: Mapped[str] = mapped_column(String(6), default="UN")
    valor_unitario: Mapped[Decimal | None] = mapped_column(Numeric(15, 4))
    csosn: Mapped[str] = mapped_column(String(3), default="102")
    cfop: Mapped[str | None] = mapped_column(String(4))  # sugestão; a operação da nota decide
    origem: Mapped[str] = mapped_column(String(1), default="0")
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("1"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class SyncEstado(Base):
    __tablename__ = "sync_estado"
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True)
    ultimo_nsu: Mapped[int] = mapped_column(Integer, default=0)
    # nunca_buscada|buscando|em_dia|sem_procuracao|erro_certificado|erro|limite_mes|limite_teste
    situacao: Mapped[str] = mapped_column(String(20), default="nunca_buscada")
    tipo_consulta: Mapped[str | None] = mapped_column(String(30))
    ultima_busca_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ultimo_erro: Mapped[str | None] = mapped_column(Text)


class DocumentoDfe(Base):
    """Registro de tudo que chegou do ADN."""
    __tablename__ = "documento_dfe"
    __table_args__ = (UniqueConstraint("empresa_id", "nsu", name="uq_documento_empresa_nsu"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"))
    nsu: Mapped[int] = mapped_column(Integer)
    chave: Mapped[str | None] = mapped_column(String(50), index=True)
    tipo_documento: Mapped[str] = mapped_column(String(20))
    tipo_evento: Mapped[str | None] = mapped_column(String(60))
    gerado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    xml_path: Mapped[str | None] = mapped_column(String(500))
    sha256: Mapped[str | None] = mapped_column(String(64))
    processado: Mapped[bool] = mapped_column(Boolean, default=False)
    erro_processamento: Mapped[str | None] = mapped_column(Text)


class Nota(Base):
    __tablename__ = "nota"
    __table_args__ = (
        UniqueConstraint("empresa_id", "chave", name="uq_nota_empresa_chave"),
        Index("ix_nota_empresa_papel_emissao", "empresa_id", "papel", "data_emissao"),
        Index("ix_nota_empresa_competencia_status", "empresa_id", "competencia", "status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"))
    chave: Mapped[str] = mapped_column(String(50))
    papel: Mapped[str] = mapped_column(String(15))  # prestada|tomada|intermediada|outra
    numero: Mapped[str | None] = mapped_column(String(20), index=True)
    serie: Mapped[str | None] = mapped_column(String(10))
    n_dps: Mapped[str | None] = mapped_column(String(20))
    emitente_doc: Mapped[str | None] = mapped_column(String(14))
    emitente_nome: Mapped[str | None] = mapped_column(String(200))
    emitente_uf: Mapped[str | None] = mapped_column(String(2))
    prestador_doc: Mapped[str | None] = mapped_column(String(14))
    tomador_doc: Mapped[str | None] = mapped_column(String(14))
    tomador_nome: Mapped[str | None] = mapped_column(String(200))
    valor_servico: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), index=True)
    valor_liquido: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_iss: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    # Retenções lidas do XML (0 = não retido; nulo = nota anterior ainda não relida)
    ret_pis: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    ret_cofins: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    ret_csll: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    ret_irrf: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    ret_cp: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    ret_iss: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    data_emissao: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    competencia: Mapped[date | None] = mapped_column(Date)
    municipio: Mapped[str | None] = mapped_column(String(100))
    c_stat: Mapped[str | None] = mapped_column(String(5))
    status: Mapped[str] = mapped_column(String(15), default="autorizada")  # autorizada|cancelada|rejeitada
    status_detalhe: Mapped[str | None] = mapped_column(String(100))
    em_analise_fiscal: Mapped[bool] = mapped_column(Boolean, default=False)
    bloqueada: Mapped[bool] = mapped_column(Boolean, default=False)
    xml_path: Mapped[str | None] = mapped_column(String(500))
    pdf_path: Mapped[str | None] = mapped_column(String(500))
    nsu: Mapped[int | None] = mapped_column(Integer)
    # None: veio do ADN; importada_nacional / importada_abrasf: XML enviado pelo usuário;
    # emitida: pelo Contask; issnet: buscada direto no ISSNet do DF
    origem: Mapped[str | None] = mapped_column(String(20))


class IssnetSync(Base):
    """Busca das NFS-e direto no ISSNet do DF (app.jobs.issnet): completa o que o ADN não traz."""
    __tablename__ = "issnet_sync"
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True)
    pendente: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    prioridade: Mapped[int] = mapped_column(Integer, default=0)  # 1: pedida pela pessoa
    # nunca|buscando|em_dia|sem_autorizacao|erro
    situacao: Mapped[str] = mapped_column(String(20), default="nunca")
    # CF/DF da empresa, só para consultar os prestados. Não vai para a DPS da Sefin (lá a IM do DF dá E0120).
    inscricao: Mapped[str | None] = mapped_column(String(15))
    falta_inscricao: Mapped[bool] = mapped_column(Boolean, default=False)
    ultimo_numero: Mapped[int | None] = mapped_column(Integer)  # maior NFS-e prestada já lida
    ultima_busca_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    conferida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # releitura diária
    completa_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # releitura semanal dos tomados
    proxima_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # agenda própria; vazio: já
    tentativas: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # erros seguidos
    numeros_faltando: Mapped[str | None] = mapped_column(Text)  # pulados na sequência e sem resposta do ISSNet
    # A consulta das notas recebidas não responde (E232 do ISSNet) desde esta data; vazio: respondeu na última busca
    recebidas_falha_desde: Mapped[date | None] = mapped_column(Date)
    notas_novas: Mapped[int] = mapped_column(Integer, default=0)  # total trazido só por aqui
    ultimo_erro: Mapped[str | None] = mapped_column(Text)


class EventoNota(Base):
    """Sem FK obrigatória para a nota: o evento pode chegar antes dela."""
    __tablename__ = "evento_nota"
    __table_args__ = (Index("ix_evento_empresa_chave", "empresa_id", "chave"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"))
    chave: Mapped[str] = mapped_column(String(50))
    codigo: Mapped[str | None] = mapped_column(String(6))
    descricao: Mapped[str | None] = mapped_column(String(200))
    data_evento: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    nsu: Mapped[int | None] = mapped_column(Integer)
    documento_id: Mapped[int | None] = mapped_column(ForeignKey("documento_dfe.id", ondelete="SET NULL"))
    # XML do evento que não veio pelo ADN (ISSNet, cancelamento pelo Contask, consulta à Sefin), relativo a dados/
    xml_path: Mapped[str | None] = mapped_column(String(500))


class BuscaJob(Base):
    __tablename__ = "busca_job"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[str] = mapped_column(String(15))  # inicial|incremental|refazer
    status: Mapped[str] = mapped_column(String(15), default="fila", index=True)  # fila|rodando|pausado|concluido|erro|cancelado
    iniciado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finalizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paginas: Mapped[int] = mapped_column(Integer, default=0)
    docs_recebidos: Mapped[int] = mapped_column(Integer, default=0)
    notas_ok: Mapped[int] = mapped_column(Integer, default=0)
    eventos_ok: Mapped[int] = mapped_column(Integer, default=0)
    docs_com_erro: Mapped[int] = mapped_column(Integer, default=0)
    eventos_sem_nota: Mapped[int] = mapped_column(Integer, default=0)
    ultimo_nsu: Mapped[int | None] = mapped_column(Integer)
    mensagem: Mapped[str | None] = mapped_column(Text)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class BuscaLog(Base):
    __tablename__ = "busca_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("busca_job.id", ondelete="CASCADE"), index=True)
    momento: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    nivel: Mapped[str] = mapped_column(String(10))
    mensagem: Mapped[str] = mapped_column(Text)


class Exportacao(Base):
    __tablename__ = "exportacao"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    filtros: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(15), default="fila")
    total_notas: Mapped[int | None] = mapped_column(Integer)
    zip_path: Mapped[str | None] = mapped_column(String(500))
    erro: Mapped[str | None] = mapped_column(Text)
    # Contagem gravada ao gerar: {"nfse": n, "nfe": n, "destinacoes": {"Revenda": n, ...}}
    resumo: Mapped[dict | None] = mapped_column(JSON)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Usuario(Base):
    """Pessoa do escritório. Nesta etapa não há papéis: vê todas as empresas do escritório.
    Sem escritório (escritorio_id vazio): usuário só da administração, que nunca entra no sistema."""
    __tablename__ = "usuario"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int | None] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True,
                                                      nullable=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    nome: Mapped[str] = mapped_column(String(200))
    senha_hash: Mapped[str] = mapped_column(String(300))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    trocar_senha: Mapped[bool] = mapped_column(Boolean, default=False)
    # Administrador do sistema (suporte do Contask): entra na administração (/admin).
    # Concedido no servidor (python -m app.tools.usuarios admin EMAIL) ou ao criar, na própria
    # administração, um usuário só da administração.
    admin_sistema: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    ultimo_acesso_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Resumo das pendências por e-mail (app.jobs.alertas): diario | semanal | vazio (não recebe; padrão)
    resumo_email: Mapped[str | None] = mapped_column(String(8))


class Fechamento(Base):
    """Mês conferido e concluído de uma empresa. `foto` guarda os totais da hora, para avisar o que mudou depois."""
    __tablename__ = "fechamento"
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True)
    mes: Mapped[str] = mapped_column(String(7), primary_key=True)  # aaaa-mm
    foto: Mapped[dict] = mapped_column(JSON)
    observacao: Mapped[str | None] = mapped_column(Text)
    concluido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))


class AvisoEnviado(Base):
    """E-mails automáticos já enviados (um por chave), para não repetir."""
    __tablename__ = "aviso_enviado"
    chave: Mapped[str] = mapped_column(String(80), primary_key=True)
    enviado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class SessaoUsuario(Base):
    """Sessão de login. Guarda só o SHA-256 do token do cookie."""
    __tablename__ = "sessao_usuario"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id", ondelete="CASCADE"), index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # cliente = o sistema (cookie contask_sessao); admin = a administração, separada (cookie contask_admin)
    area: Mapped[str] = mapped_column(String(10), default="cliente", server_default="cliente")


# ---------------------------------------------------------------------------
# Monitoramento do uso (painel do administrador). Nada sai do servidor, e os textos das telas são
# mascarados no navegador antes de qualquer envio (frontend/src/lib/monitoramento.ts).
# ---------------------------------------------------------------------------

class UsoEvento(Base):
    """Evento de uso: pagina | tempo | clique | rolagem | erro | acao | login."""
    __tablename__ = "uso_evento"
    __table_args__ = (Index("ix_uso_evento_tipo_momento", "tipo", "momento"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id", ondelete="CASCADE"), index=True)
    sessao: Mapped[str] = mapped_column(String(40), index=True)  # aba do navegador (id gerado lá)
    momento: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    tipo: Mapped[str] = mapped_column(String(12))
    nome: Mapped[str] = mapped_column(String(120))  # rota normalizada (/empresas/:id) ou nome da ação
    dados: Mapped[dict | None] = mapped_column(JSON)


class Gravacao(Base):
    """Gravação da sessão (rrweb, com todo texto e campo mascarado). Apagada depois de 30 dias."""
    __tablename__ = "gravacao"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id", ondelete="CASCADE"), index=True)
    sessao: Mapped[str] = mapped_column(String(40), unique=True)
    iniciado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    pagina_inicial: Mapped[str | None] = mapped_column(String(120))
    paginas: Mapped[list | None] = mapped_column(JSON)  # rotas visitadas, na ordem
    tamanho: Mapped[int] = mapped_column(Integer, default=0)  # bytes gravados (comprimidos)
    arquivo: Mapped[str] = mapped_column(String(300))  # relativo a dados/


class PesquisaResposta(Base):
    """Pesquisa no app: decepção (Sean Ellis), horas economizadas e NPS. adiada = respondo depois."""
    __tablename__ = "pesquisa_resposta"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id", ondelete="CASCADE"), index=True)
    momento: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    adiada: Mapped[bool] = mapped_column(Boolean, default=False)
    decepcao: Mapped[str | None] = mapped_column(String(10))  # muito | pouco | nada
    horas: Mapped[int | None] = mapped_column(Integer)  # horas economizadas por mês
    nps: Mapped[int | None] = mapped_column(Integer)  # 0 a 10
    comentario: Mapped[str | None] = mapped_column(Text)


class PedidoSuporte(Base):
    __tablename__ = "pedido_suporte"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    momento: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    assunto: Mapped[str] = mapped_column(String(20))
    mensagem: Mapped[str] = mapped_column(Text)
    pagina: Mapped[str | None] = mapped_column(String(120))
    situacao: Mapped[str] = mapped_column(String(10), default="aberto")  # aberto | resolvido
    resolvido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------------------
# API pública (área do desenvolvedor): chaves, padrões por empresa, envio mensal dos XMLs
# ---------------------------------------------------------------------------

class ChaveApi(Base):
    """Chave de API do escritório. Só o SHA-256 fica gravado; a chave aparece uma vez, ao ser criada."""
    __tablename__ = "chave_api"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    nome: Mapped[str] = mapped_column(String(80))
    prefixo: Mapped[str] = mapped_column(String(20))  # início da chave, para reconhecer na lista
    hash: Mapped[str] = mapped_column(String(64), unique=True)
    # producao: segue o ambiente da empresa | homologacao: sempre a produção restrita (sem valor fiscal)
    ambiente: Mapped[str] = mapped_column(String(12), default="producao", server_default="producao")
    # Chave presa a uma empresa: as chamadas não precisam informar o CNPJ do prestador
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"))
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    ultimo_uso_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revogada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApiRequisicao(Base):
    """Registro das chamadas à API pública (sem corpo nem dados do tomador), guardado por 30 dias."""
    __tablename__ = "api_requisicao"
    __table_args__ = (Index("ix_api_requisicao_escritorio_criado", "escritorio_id", "criado_em"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"))
    chave_id: Mapped[int | None] = mapped_column(ForeignKey("chave_api.id", ondelete="SET NULL"))
    metodo: Mapped[str] = mapped_column(String(8))
    caminho: Mapped[str] = mapped_column(String(200))
    status: Mapped[int] = mapped_column(Integer)
    duracao_ms: Mapped[int] = mapped_column(Integer)
    nota_id: Mapped[int | None] = mapped_column(ForeignKey("nota_emitida.id", ondelete="SET NULL"))
    erro: Mapped[str | None] = mapped_column(Text)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class ApiEmpresa(Base):
    """Padrões da empresa para a API: o que não vier na requisição sai daqui."""
    __tablename__ = "api_empresa"
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True)
    # Serviço usado quando a requisição não informa o serviço (descrição e códigos)
    servico_id: Mapped[int | None] = mapped_column(ForeignKey("servico_emissor.id", ondelete="SET NULL"))
    # Envia a nota ao e-mail do tomador assim que for autorizada (a requisição pode mudar, nota a nota)
    enviar_email: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class EnvioMensal(Base):
    """Envio automático, no dia 1º, dos XMLs das NFS-e do mês anterior (em geral, para o contador)."""
    __tablename__ = "envio_mensal"
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    para: Mapped[str] = mapped_column(Text)  # destinatários separados por vírgula
    # aaaa-mm do último mês enviado (ou já coberto ao ligar o envio: não manda meses antigos sozinho)
    ultimo_mes: Mapped[str | None] = mapped_column(String(7))
    tentativas: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # falhas no mês tentativa_mes
    tentativa_mes: Mapped[str | None] = mapped_column(String(7))
    ultimo_erro: Mapped[str | None] = mapped_column(Text)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class EnvioMensalLog(Base):
    """Histórico do envio mensal: mês, destino, quantas notas e o resultado."""
    __tablename__ = "envio_mensal_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    mes: Mapped[str] = mapped_column(String(7))
    para: Mapped[str] = mapped_column(Text)
    notas: Mapped[int] = mapped_column(Integer, default=0)
    situacao: Mapped[str] = mapped_column(String(10))  # enviado | erro
    erro: Mapped[str | None] = mapped_column(Text)
    automatico: Mapped[bool] = mapped_column(Boolean, default=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


# ---------------------------------------------------------------------------
# Monitor de erros de emissão (administração). Sem dados do tomador: a mensagem é gravada com CPF/CNPJ mascarados.
# ---------------------------------------------------------------------------

class FalhaEmissao(Base):
    """Uma rejeição (ou resultado pendente) da Sefin Nacional ou do ISSNet, por código de erro."""
    __tablename__ = "falha_emissao"
    __table_args__ = (Index("ix_falha_emissao_codigo_criado", "codigo", "criado_em"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"))
    nota_id: Mapped[int | None] = mapped_column(ForeignKey("nota_emitida.id", ondelete="SET NULL"), index=True)
    codigo: Mapped[str] = mapped_column(String(20))
    mensagem: Mapped[str | None] = mapped_column(Text)
    canal: Mapped[str] = mapped_column(String(10))       # nacional | issnet_df | sao_paulo
    ambiente: Mapped[int] = mapped_column(Integer)
    origem: Mapped[str] = mapped_column(String(12))      # tela | api | recorrente | assistente | mcp
    resolvida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # a mesma nota saiu depois
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class AcompanhamentoErro(Base):
    """Situação e anotação da administração sobre um código de erro."""
    __tablename__ = "acompanhamento_erro"
    codigo: Mapped[str] = mapped_column(String(20), primary_key=True)
    situacao: Mapped[str] = mapped_column(String(10), default="novo")  # novo | analise | resolvido
    anotacao: Mapped[str | None] = mapped_column(Text)
    alertado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


# ---------------------------------------------------------------------------
# Assistente de emissão (chat, MCP). A LLM é configurada pela administração; as chaves ficam cifradas.
# ---------------------------------------------------------------------------

class IaProvedor(Base):
    """Chave de um provedor de LLM (openai | anthropic | xai | deepseek | openrouter), cifrada com a chave-mestra."""
    __tablename__ = "ia_provedor"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    chave_cifrada: Mapped[str | None] = mapped_column(Text)
    final_chave: Mapped[str | None] = mapped_column(String(8))
    teste_ok: Mapped[bool | None] = mapped_column(Boolean)
    teste_msg: Mapped[str | None] = mapped_column(Text)
    testado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class IaConfig(Base):
    """Configuração única do assistente (id = 1)."""
    __tablename__ = "ia_config"
    id: Mapped[int] = mapped_column(primary_key=True)
    ligado: Mapped[bool] = mapped_column(Boolean, default=False)
    provedor: Mapped[str | None] = mapped_column(String(20))
    modelo: Mapped[str | None] = mapped_column(String(120))
    esforco: Mapped[str | None] = mapped_column(String(10))
    provedor_reserva: Mapped[str | None] = mapped_column(String(20))
    modelo_reserva: Mapped[str | None] = mapped_column(String(120))
    liberar_todos: Mapped[bool] = mapped_column(Boolean, default=False)
    liberar_teste: Mapped[bool] = mapped_column(Boolean, default=False)
    escritorios: Mapped[list | None] = mapped_column(JSON)  # escritórios liberados quando não é para todos
    limites: Mapped[dict | None] = mapped_column(JSON)
    precos: Mapped[dict | None] = mapped_column(JSON)       # {modelo: [entrada, saída]} em US$ por milhão de tokens
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class IaUsuario(Base):
    """Preferência do usuário: assistente ligado ou não para si."""
    __tablename__ = "ia_usuario"
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id", ondelete="CASCADE"), primary_key=True)
    ligado: Mapped[bool] = mapped_column(Boolean, default=True)


class IaConversa(Base):
    __tablename__ = "ia_conversa"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id", ondelete="CASCADE"), index=True)
    canal: Mapped[str] = mapped_column(String(10), default="chat")
    titulo: Mapped[str | None] = mapped_column(String(120))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class IaMensagem(Base):
    """usuario | assistente | resumo (escrito pelo servidor) | aviso (erro ou bloqueio)."""
    __tablename__ = "ia_mensagem"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversa_id: Mapped[int] = mapped_column(ForeignKey("ia_conversa.id", ondelete="CASCADE"), index=True)
    papel: Mapped[str] = mapped_column(String(12))
    texto: Mapped[str] = mapped_column(Text)
    dados: Mapped[dict | None] = mapped_column(JSON)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class TokenMcp(Base):
    """Token pessoal do MCP. Só o SHA-256 fica gravado; o token aparece uma vez."""
    __tablename__ = "token_mcp"
    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id", ondelete="CASCADE"), index=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"))
    nome: Mapped[str] = mapped_column(String(80))
    prefixo: Mapped[str] = mapped_column(String(20))
    hash: Mapped[str] = mapped_column(String(64), unique=True)
    emitir: Mapped[bool] = mapped_column(Boolean, default=False)  # emitir e cancelar (desligado por padrão)
    configurar: Mapped[bool] = mapped_column(Boolean, default=False)  # cadastrar e configurar empresas emissoras
    limite_dia: Mapped[int] = mapped_column(Integer, default=10)
    valor_maximo: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("5000"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    ultimo_uso_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revogado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IaRascunho(Base):
    """Nota (ou cancelamento) preparada pelo assistente, à espera da confirmação. Vale 10 minutos e uma vez."""
    __tablename__ = "ia_rascunho"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id", ondelete="CASCADE"))
    conversa_id: Mapped[int | None] = mapped_column(ForeignKey("ia_conversa.id", ondelete="CASCADE"), index=True)
    token_id: Mapped[int | None] = mapped_column(ForeignKey("token_mcp.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[str] = mapped_column(String(12))  # emissao | cancelamento | configuracao
    dados: Mapped[dict] = mapped_column(JSON)
    hash: Mapped[str] = mapped_column(String(64))
    resumo_id: Mapped[int | None] = mapped_column(Integer)  # IaMensagem com o resumo mostrado ao usuário
    valor: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    usado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    nota_id: Mapped[int | None] = mapped_column(ForeignKey("nota_emitida.id", ondelete="SET NULL"))


class IaUso(Base):
    """Uma mensagem respondida pelo assistente: tokens gastos e ferramentas usadas."""
    __tablename__ = "ia_uso"
    __table_args__ = (Index("ix_ia_uso_escritorio_criado", "escritorio_id", "criado_em"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"), index=True)
    canal: Mapped[str] = mapped_column(String(10))
    provedor: Mapped[str | None] = mapped_column(String(20))
    modelo: Mapped[str | None] = mapped_column(String(120))
    tokens_entrada: Mapped[int] = mapped_column(Integer, default=0)
    tokens_saida: Mapped[int] = mapped_column(Integer, default=0)
    tokens_cache: Mapped[int | None] = mapped_column(Integer)  # entrada lida do cache (vazio = não informado)
    ferramentas: Mapped[int] = mapped_column(Integer, default=0)
    erro: Mapped[str | None] = mapped_column(String(300))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class IaAuditoria(Base):
    """Tudo o que o assistente (chat ou MCP) fez: ferramenta, entrada resumida e resultado."""
    __tablename__ = "ia_auditoria"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    canal: Mapped[str] = mapped_column(String(10))
    conversa_id: Mapped[int | None] = mapped_column(ForeignKey("ia_conversa.id", ondelete="SET NULL"))
    token_id: Mapped[int | None] = mapped_column(ForeignKey("token_mcp.id", ondelete="SET NULL"))
    ferramenta: Mapped[str] = mapped_column(String(40))
    entrada: Mapped[dict | None] = mapped_column(JSON)
    resultado: Mapped[str] = mapped_column(String(300))
    nota_id: Mapped[int | None] = mapped_column(ForeignKey("nota_emitida.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


# ---------------------------------------------------------------------------
# Notas de entrada (NF-e) pela Distribuição DF-e da SEFAZ (docs/entradas/PLANO.md)
# ---------------------------------------------------------------------------

class NfeSync(Base):
    """Posição na fila da SEFAZ por empresa (CNPJ de 14 dígitos; cada filial tem a sua)."""
    __tablename__ = "nfe_sync"
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True)
    ultimo_nsu: Mapped[int] = mapped_column(Integer, default=0)
    # nunca|buscando|em_dia|bloqueada|sem_certificado|erro
    situacao: Mapped[str] = mapped_column(String(20), default="nunca")
    # A SEFAZ pede 1 hora depois de cStat 137 ou 656: nenhuma consulta do CNPJ antes disso
    proxima_consulta_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ultima_consulta_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ultimo_erro: Mapped[str | None] = mapped_column(Text)


class NfeEntrada(Base):
    __tablename__ = "nfe_entrada"
    __table_args__ = (
        UniqueConstraint("empresa_id", "chave", name="uq_nfe_entrada_empresa_chave"),
        Index("ix_nfe_entrada_empresa_emissao", "empresa_id", "data_emissao"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"))
    chave: Mapped[str] = mapped_column(String(44))
    completa: Mapped[bool] = mapped_column(Boolean, default=False)  # False: só o resumo (resNFe)
    emitente_doc: Mapped[str | None] = mapped_column(String(14), index=True)
    emitente_nome: Mapped[str | None] = mapped_column(String(200))
    emitente_ie: Mapped[str | None] = mapped_column(String(20))
    emitente_uf: Mapped[str | None] = mapped_column(String(2))
    destinatario_doc: Mapped[str | None] = mapped_column(String(14))
    numero: Mapped[str | None] = mapped_column(String(9))
    serie: Mapped[str | None] = mapped_column(String(3))
    modelo: Mapped[str | None] = mapped_column(String(2))
    natureza: Mapped[str | None] = mapped_column(String(60))
    tipo_operacao: Mapped[str | None] = mapped_column(String(1))
    data_emissao: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valor_total: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_produtos: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_icms: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_icms_st: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_ipi: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_frete: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_desconto: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_ibs: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_cbs: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    protocolo: Mapped[str | None] = mapped_column(String(20))
    autorizada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    situacao_resumo: Mapped[str | None] = mapped_column(String(1))
    situacao: Mapped[str] = mapped_column(String(12), default="autorizada")  # autorizada|cancelada|denegada
    manifestacao: Mapped[str | None] = mapped_column(String(6))  # último evento do destinatário (210xxx)
    ciencia_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ciencia_protocolo: Mapped[str | None] = mapped_column(String(20))
    ciencia_erro: Mapped[str | None] = mapped_column(Text)
    ciencia_tentativas: Mapped[int] = mapped_column(Integer, default=0)
    resumo_path: Mapped[str | None] = mapped_column(String(500))
    xml_path: Mapped[str | None] = mapped_column(String(500))
    nsu: Mapped[int | None] = mapped_column(Integer)
    # None: capturada da SEFAZ; importada: XML enviado pela pessoa (Exportações > Importar ou Enviar XML)
    origem: Mapped[str | None] = mapped_column(String(12))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class NfeSaida(Base):
    """NF-e emitida pela empresa fora do Contask (XML importado): lista de saídas, exportação e base para duplicar."""
    __tablename__ = "nfe_saida"
    __table_args__ = (
        UniqueConstraint("empresa_id", "chave", name="uq_nfe_saida_empresa_chave"),
        Index("ix_nfe_saida_empresa_emissao", "empresa_id", "data_emissao"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"))
    chave: Mapped[str] = mapped_column(String(44))
    destinatario_doc: Mapped[str | None] = mapped_column(String(14), index=True)
    destinatario_nome: Mapped[str | None] = mapped_column(String(200))
    destinatario_uf: Mapped[str | None] = mapped_column(String(2))
    numero: Mapped[str | None] = mapped_column(String(9))
    serie: Mapped[str | None] = mapped_column(String(3))
    modelo: Mapped[str | None] = mapped_column(String(2))
    natureza: Mapped[str | None] = mapped_column(String(60))
    tipo_operacao: Mapped[str | None] = mapped_column(String(1))  # tpNF: 0 entrada, 1 saída
    finalidade: Mapped[str | None] = mapped_column(String(1))
    data_emissao: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valor_total: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_produtos: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_icms: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_icms_st: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_ipi: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_frete: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_desconto: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    protocolo: Mapped[str | None] = mapped_column(String(20))
    autorizada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    situacao: Mapped[str] = mapped_column(String(12), default="autorizada")  # autorizada|cancelada
    xml_path: Mapped[str | None] = mapped_column(String(500))
    xml_cancelamento_path: Mapped[str | None] = mapped_column(String(500))
    origem: Mapped[str | None] = mapped_column(String(12), default="importada")
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class NfeEvento(Base):
    """Sem FK para a nota: o evento pode chegar antes dela."""
    __tablename__ = "nfe_evento"
    __table_args__ = (
        UniqueConstraint("empresa_id", "chave", "codigo", "sequencia", name="uq_nfe_evento"),
        Index("ix_nfe_evento_empresa_chave", "empresa_id", "chave"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"))
    chave: Mapped[str] = mapped_column(String(44))
    codigo: Mapped[str] = mapped_column(String(6))
    descricao: Mapped[str | None] = mapped_column(String(100))
    sequencia: Mapped[int] = mapped_column(Integer, default=1)
    data_evento: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    autor_doc: Mapped[str | None] = mapped_column(String(14))
    protocolo: Mapped[str | None] = mapped_column(String(20))
    # contask: ciência registrada pelo próprio sistema; sefaz: chegou pela distribuição
    origem: Mapped[str] = mapped_column(String(10), default="sefaz")
    nsu: Mapped[int | None] = mapped_column(Integer)
    xml_path: Mapped[str | None] = mapped_column(String(500))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


# ---------------------------------------------------------------------------
# Termos de Uso e contrato: versões publicadas pela administração e o aceite de cada usuário.
# ---------------------------------------------------------------------------

class ReformaSimulacao(Base):
    """Simulador 2027 (Reforma tributária): o movimento de um ano refeito com CBS/IBS. Ver app/reforma/simulador.py."""
    __tablename__ = "reforma_simulacao"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresa.id", ondelete="SET NULL"))
    cnpj: Mapped[str] = mapped_column(String(14))
    nome: Mapped[str] = mapped_column(String(200))
    ano: Mapped[int] = mapped_column(Integer)
    regime: Mapped[str] = mapped_column(String(12))  # simples|presumido|real
    atividade: Mapped[str | None] = mapped_column(String(200))  # CNAE principal (código e descrição)
    premissas: Mapped[dict | None] = mapped_column(JSON)
    resultado: Mapped[dict | None] = mapped_column(JSON)
    situacao: Mapped[str] = mapped_column(String(12), default="montando")  # montando|revisao|pronta
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class ReformaItem(Base):
    """Um item de nota (produto ou serviço) usado na simulação."""
    __tablename__ = "reforma_item"
    __table_args__ = (Index("ix_reforma_item_sim_grupo", "simulacao_id", "grupo"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    simulacao_id: Mapped[int] = mapped_column(ForeignKey("reforma_simulacao.id", ondelete="CASCADE"), index=True)
    origem: Mapped[str] = mapped_column(String(10))  # sistema|arquivo
    documento: Mapped[str] = mapped_column(String(6))  # nfe|nfce|nfse
    papel: Mapped[str] = mapped_column(String(10))  # venda|compra
    chave: Mapped[str] = mapped_column(String(50))
    data: Mapped[date] = mapped_column(Date)
    contraparte_doc: Mapped[str | None] = mapped_column(String(14))
    contraparte_nome: Mapped[str | None] = mapped_column(String(200))
    contraparte_simples: Mapped[bool | None] = mapped_column(Boolean)
    codigo: Mapped[str | None] = mapped_column(String(12))  # NCM, ou item da LC 116 / NBS
    descricao: Mapped[str] = mapped_column(String(200))
    cfop: Mapped[str | None] = mapped_column(String(4))
    cst_pis: Mapped[str | None] = mapped_column(String(2))
    cclasstrib: Mapped[str | None] = mapped_column(String(6))  # da nota, quando já vem
    valor: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    grupo: Mapped[str] = mapped_column(String(64))  # itens iguais são revisados juntos
    classe: Mapped[str] = mapped_column(String(14))  # ver simulador.CLASSES
    classe_origem: Mapped[str] = mapped_column(String(8))  # regra|ia|pessoa
    reducao: Mapped[float | None] = mapped_column(Float)  # % de redução da CBS que vale para o item
    reducao_origem: Mapped[str | None] = mapped_column(String(8))  # nota|ncm|pessoa


class FornecedorCheckup(Base):
    """Check-up de fornecedor (Reforma tributária): nota de 0 a 100 por CNPJ. Ver app/reforma/fornecedor.py."""
    __tablename__ = "fornecedor_checkup"
    __table_args__ = (UniqueConstraint("escritorio_id", "cnpj", name="uq_fornecedor_checkup"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    cnpj: Mapped[str] = mapped_column(String(14))
    nome: Mapped[str | None] = mapped_column(String(200))
    nota: Mapped[int | None] = mapped_column(Integer)
    faixa: Mapped[str | None] = mapped_column(String(1))
    parcial: Mapped[bool] = mapped_column(Boolean, default=False)
    fatores: Mapped[list | None] = mapped_column(JSON)
    dados: Mapped[dict | None] = mapped_column(JSON)
    cnd: Mapped[dict | None] = mapped_column(JSON)  # {"resultado", "data", "validade", "protocolo", "consulta_id"}
    historico: Mapped[list | None] = mapped_column(JSON)  # [{"data", "nota"}]
    vigiar: Mapped[bool] = mapped_column(Boolean, default=False)
    empresas: Mapped[list | None] = mapped_column(JSON)  # CNPJs das empresas para quem o check-up foi pedido
    consultado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class FornecedorNota(Base):
    """Nota de compra enviada em XML na tela do check-up: só o que identifica o fornecedor e o valor (o XML não é guardado)."""
    __tablename__ = "fornecedor_nota"
    __table_args__ = (UniqueConstraint("escritorio_id", "chave", name="uq_fornecedor_nota"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    chave: Mapped[str] = mapped_column(String(50))
    cnpj: Mapped[str] = mapped_column(String(14))
    nome: Mapped[str | None] = mapped_column(String(200))
    comprador: Mapped[str] = mapped_column(String(14))
    comprador_nome: Mapped[str | None] = mapped_column(String(200))
    data: Mapped[date] = mapped_column(Date)
    valor: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class CheckupFila(Base):
    """Lote de check-ups de fornecedor em andamento (ou o último terminado). Ver app/reforma/lote.py."""
    __tablename__ = "checkup_fila"
    __table_args__ = (UniqueConstraint("escritorio_id", "cnpj", name="uq_checkup_fila"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    cnpj: Mapped[str] = mapped_column(String(14))
    nome: Mapped[str | None] = mapped_column(String(200))
    empresa: Mapped[str | None] = mapped_column(String(14))  # CNPJ da empresa selecionada na tela
    situacao: Mapped[str] = mapped_column(String(10), index=True)  # fila | fazendo | ok | falhou
    erro: Mapped[str | None] = mapped_column(String(300))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class CndConsulta(Base):
    """Consulta de certidão (CND) feita na FiscalAPI: é por aqui que o limite do plano é contado. Ver app/reforma/cnd.py."""
    __tablename__ = "cnd_consulta"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    cnpj: Mapped[str] = mapped_column(String(14), index=True)
    origem: Mapped[str] = mapped_column(String(12))  # pessoa | lote | vigilancia
    situacao: Mapped[str] = mapped_column(String(12))  # consultando | ok (conta no limite) | falhou (não conta)
    teste: Mapped[bool] = mapped_column(Boolean, default=False)
    resultado: Mapped[str | None] = mapped_column(String(30))
    emissao: Mapped[date | None] = mapped_column(Date)
    validade: Mapped[date | None] = mapped_column(Date)
    protocolo: Mapped[str | None] = mapped_column(String(40))
    tem_pdf: Mapped[bool] = mapped_column(Boolean, default=False)
    erro: Mapped[str | None] = mapped_column(String(300))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    concluido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TermoVersao(Base):
    """Versão dos Termos de Uso e do contrato. Rascunho enquanto publicado_em é vazio; publicada, não muda mais.
    A vigente é a última publicada: quem não aceitou ela só volta a usar o sistema depois de aceitar."""
    __tablename__ = "termo_versao"
    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[int] = mapped_column(Integer, unique=True)
    titulo: Mapped[str] = mapped_column(String(200))
    resumo: Mapped[str | None] = mapped_column(Text)  # o que mudou, mostrado na tela de aceite
    termos: Mapped[str] = mapped_column(Text)  # Markdown
    contrato: Mapped[str] = mapped_column(Text)  # Markdown
    hash: Mapped[str | None] = mapped_column(String(64))  # SHA-256 dos textos publicados
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    publicado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    publicado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))


class AceiteTermo(Base):
    """Aceite de uma versão por um usuário: prova de quem, quando, de onde e de qual texto (hash)."""
    __tablename__ = "aceite_termo"
    __table_args__ = (UniqueConstraint("versao_id", "usuario_id", name="uq_aceite_versao_usuario"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    versao_id: Mapped[int] = mapped_column(ForeignKey("termo_versao.id", ondelete="RESTRICT"), index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"), index=True)
    escritorio_id: Mapped[int | None] = mapped_column(ForeignKey("escritorio.id", ondelete="SET NULL"), index=True)
    nome: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(200))
    hash: Mapped[str] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(String(64))
    navegador: Mapped[str | None] = mapped_column(String(300))
    origem: Mapped[str] = mapped_column(String(10), default="sistema")  # cadastro | sistema
    aceito_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


# ---------------------------------------------------------------------------
# Atendimento pelo WhatsApp: a Luiza (agente de atendimento e vendas), o gestor (follow-ups e leads),
# comunicados e listas de contatos. IA e chaves próprias, separadas do assistente de notas.
# ---------------------------------------------------------------------------

class AtProvedor(Base):
    """Chave de um provedor de LLM só do atendimento, cifrada com a chave-mestra (separada de ia_provedor)."""
    __tablename__ = "at_provedor"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    chave_cifrada: Mapped[str | None] = mapped_column(Text)
    final_chave: Mapped[str | None] = mapped_column(String(8))
    teste_ok: Mapped[bool | None] = mapped_column(Boolean)
    teste_msg: Mapped[str | None] = mapped_column(Text)
    testado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class AtVinculo(Base):
    """Código de uso único para conectar o WhatsApp a um usuário (Configurações > WhatsApp). Só o hash; vale 10 minutos."""
    __tablename__ = "at_vinculo"
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id", ondelete="CASCADE"), primary_key=True)
    hash: Mapped[str] = mapped_column(String(64))
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class AtConfig(Base):
    """Configuração única do atendimento (id = 1)."""
    __tablename__ = "at_config"
    id: Mapped[int] = mapped_column(primary_key=True)
    ligado: Mapped[bool] = mapped_column(Boolean, default=False)  # a Luiza responde as conversas
    provedor: Mapped[str | None] = mapped_column(String(20))
    modelo: Mapped[str | None] = mapped_column(String(120))
    esforco: Mapped[str | None] = mapped_column(String(10))
    provedor_reserva: Mapped[str | None] = mapped_column(String(20))
    modelo_reserva: Mapped[str | None] = mapped_column(String(120))
    nome_agente: Mapped[str] = mapped_column(String(40), default="Luiza")
    playbook: Mapped[str | None] = mapped_column(Text)  # roteiro da equipe (comercial, suporte, follow-up)
    # Perguntas e respostas da equipe, somadas à base de conhecimento (docs/agente/BASE_CONHECIMENTO.md) no prompt
    base_extra: Mapped[str | None] = mapped_column(Text)
    link_agenda: Mapped[str | None] = mapped_column(String(300))  # conversa com consultor
    # Quem recebe no WhatsApp o pedido para assumir a conversa: ["5561999990000", ...]
    equipe_whatsapp: Mapped[list | None] = mapped_column(JSON)
    pausa_humano_min: Mapped[int] = mapped_column(Integer, default=120)
    followup_dias: Mapped[int] = mapped_column(Integer, default=1)  # cadência D+1, D+3, D+7 (1, 2x, 4x)
    followup_max: Mapped[int] = mapped_column(Integer, default=3)
    followup_automatico: Mapped[bool] = mapped_column(Boolean, default=False)
    prospeccao_ligada: Mapped[bool] = mapped_column(Boolean, default=False)
    prospeccao_dia: Mapped[int] = mapped_column(Integer, default=20)
    hora_inicio: Mapped[int] = mapped_column(Integer, default=9)   # horário de Brasília dos envios ativos
    hora_fim: Mapped[int] = mapped_column(Integer, default=18)
    so_dias_uteis: Mapped[bool] = mapped_column(Boolean, default=True)
    cobranca_whatsapp: Mapped[bool] = mapped_column(Boolean, default=False)  # avisos de cobrança também no WhatsApp
    respostas_hora: Mapped[int] = mapped_column(Integer, default=30)  # respostas da Luiza por contato por hora
    tokens_mes: Mapped[int] = mapped_column(Integer, default=20_000_000)
    precos: Mapped[dict | None] = mapped_column(JSON)
    webhook_token_cifrado: Mapped[str | None] = mapped_column(Text)
    agenda_token_cifrado: Mapped[str | None] = mapped_column(Text)  # link .ics da agenda (Google Agenda, Outlook)
    escritorio_grande: Mapped[int] = mapped_column(Integer, default=50)  # clientes: a partir disso vai para humano
    ultimo_gestor_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class AtContato(Base):
    """Pessoa que fala com o Contask pelo WhatsApp. Cliente quando a conta vinculada é pagante; senão, lead."""
    __tablename__ = "at_contato"
    id: Mapped[int] = mapped_column(primary_key=True)
    telefone: Mapped[str] = mapped_column(String(20), unique=True)  # com DDI, só dígitos
    nome: Mapped[str | None] = mapped_column(String(200))
    nome_whatsapp: Mapped[str | None] = mapped_column(String(200))
    empresa: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(200))
    segmento: Mapped[str | None] = mapped_column(String(20))
    escritorio_id: Mapped[int | None] = mapped_column(ForeignKey("escritorio.id", ondelete="SET NULL"), index=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("lead.id", ondelete="SET NULL"))
    # usuário que confirmou o número pelo código do e-mail: só ele emite notas pelo WhatsApp
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    ia_conversa_id: Mapped[int | None] = mapped_column(ForeignKey("ia_conversa.id", ondelete="SET NULL"))
    vinculado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # quando o usuário conectou este número
    # qualificação do playbook comercial
    perfil: Mapped[str | None] = mapped_column(String(12))  # pf | mei | pj | escritorio
    porte: Mapped[str | None] = mapped_column(String(120))  # regime ou número de clientes do escritório
    rotina: Mapped[str | None] = mapped_column(String(300))  # como emite hoje
    volume_mes: Mapped[int | None] = mapped_column(Integer)  # notas por mês
    dor: Mapped[str | None] = mapped_column(String(300))
    municipio: Mapped[str | None] = mapped_column(String(120))
    como_conheceu: Mapped[str | None] = mapped_column(String(120))
    motivo_perda: Mapped[str | None] = mapped_column(String(200))
    # novo | conversando | qualificado | convidado | teste | ativado | cliente | frio | perdido (contatos.ETAPAS)
    etapa: Mapped[str] = mapped_column(String(15), default="novo")
    origem: Mapped[str] = mapped_column(String(20), default="whatsapp")  # whatsapp | site | lista | manual
    interesse: Mapped[str | None] = mapped_column(String(300))
    resumo: Mapped[str | None] = mapped_column(Text)
    observacoes: Mapped[str | None] = mapped_column(Text)
    # Memória das conversas (atendimento/memoria.py): resumo feito pela IA, atualizado quando a conversa esfria
    memoria: Mapped[str | None] = mapped_column(Text)
    memoria_ate_id: Mapped[int | None] = mapped_column(Integer)  # última AtMensagem que já entrou no resumo
    memoria_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    optout: Mapped[bool] = mapped_column(Boolean, default=False)  # pediu para não receber mensagens ativas
    # A Luiza fica quieta até aqui (humano assumiu ou foi chamado); cada mensagem humana empurra o prazo
    pausada_ate: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    precisa_humano: Mapped[bool] = mapped_column(Boolean, default=False)
    motivo_humano: Mapped[str | None] = mapped_column(String(300))
    responder_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)  # fila de resposta
    ultima_entrada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ultima_saida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    followups_seguidos: Mapped[int] = mapped_column(Integer, default=0)  # sem resposta desde o último contato
    pendente: Mapped[dict | None] = mapped_column(JSON)  # confirmação de troca de plano, código de verificação
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class AtMensagem(Base):
    """Histórico próprio das conversas (a Evolution não é a fonte da verdade)."""
    __tablename__ = "at_mensagem"
    __table_args__ = (Index("ix_at_mensagem_contato_criado", "contato_id", "criado_em"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    contato_id: Mapped[int] = mapped_column(ForeignKey("at_contato.id", ondelete="CASCADE"))
    direcao: Mapped[str] = mapped_column(String(8))  # entrada | saida
    autor: Mapped[str] = mapped_column(String(10))  # contato | luiza | humano | sistema
    texto: Mapped[str] = mapped_column(Text)
    tipo: Mapped[str] = mapped_column(String(10), default="texto")  # texto | audio | imagem | documento
    origem: Mapped[str] = mapped_column(String(30), default="conversa")  # conversa | comunicado | followup | prospeccao | cobranca | historico
    wa_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    erro: Mapped[str | None] = mapped_column(String(300))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class AtFollowup(Base):
    """Retomada de conversa: sugerida pela IA (espera aprovação), criada pela equipe ou pela regra de dias."""
    __tablename__ = "at_followup"
    id: Mapped[int] = mapped_column(primary_key=True)
    contato_id: Mapped[int] = mapped_column(ForeignKey("at_contato.id", ondelete="CASCADE"), index=True)
    quando: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    motivo: Mapped[str | None] = mapped_column(String(300))
    texto: Mapped[str] = mapped_column(Text)
    situacao: Mapped[str] = mapped_column(String(12), default="sugerido")  # sugerido | agendado | enviado | descartado
    origem: Mapped[str] = mapped_column(String(10), default="ia")  # ia | equipe | luiza | regra
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AtLista(Base):
    """Lista de contatos para prospecção diária (a IA escreve a primeira mensagem de cada um)."""
    __tablename__ = "at_lista"
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    objetivo: Mapped[str | None] = mapped_column(Text)  # o que oferecer e para quem (orienta a IA)
    mensagem_base: Mapped[str | None] = mapped_column(Text)  # texto com {nome} e {empresa}
    personalizar: Mapped[bool] = mapped_column(Boolean, default=True)  # a IA adapta a mensagem a cada contato
    ativa: Mapped[bool] = mapped_column(Boolean, default=False)
    criado_por: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class AtListaItem(Base):
    __tablename__ = "at_lista_item"
    __table_args__ = (UniqueConstraint("lista_id", "contato_id", name="uq_at_lista_contato"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    lista_id: Mapped[int] = mapped_column(ForeignKey("at_lista.id", ondelete="CASCADE"), index=True)
    contato_id: Mapped[int] = mapped_column(ForeignKey("at_contato.id", ondelete="CASCADE"))
    situacao: Mapped[str] = mapped_column(String(12), default="pendente")  # pendente | na_fila | enviado | ignorado | erro
    enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AtComunicado(Base):
    """Mensagem para muitos contatos (clientes, leads, uma lista), enviada aos poucos pela fila."""
    __tablename__ = "at_comunicado"
    id: Mapped[int] = mapped_column(primary_key=True)
    titulo: Mapped[str] = mapped_column(String(120))
    texto: Mapped[str] = mapped_column(Text)
    publico: Mapped[str] = mapped_column(String(10))  # clientes | teste | contas (clientes e teste) | leads | todos | lista
    # Vídeo, imagem ou PDF que sai antes do texto (encadeamento); o arquivo fica em dados/comunicados/<id> até o fim do envio
    midia_nome: Mapped[str | None] = mapped_column(String(160))
    midia_tipo: Mapped[str | None] = mapped_column(String(80))
    lista_id: Mapped[int | None] = mapped_column(ForeignKey("at_lista.id", ondelete="SET NULL"))
    agendado_para: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    situacao: Mapped[str] = mapped_column(String(12), default="rascunho")  # rascunho | agendado | enviando | enviado | cancelado
    total: Mapped[int] = mapped_column(Integer, default=0)
    criado_por: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class AtEnvio(Base):
    """Fila de mensagens ativas (comunicado, follow-up, prospecção, cobrança): sai uma por vez, com intervalo."""
    __tablename__ = "at_envio"
    id: Mapped[int] = mapped_column(primary_key=True)
    contato_id: Mapped[int] = mapped_column(ForeignKey("at_contato.id", ondelete="CASCADE"), index=True)
    texto: Mapped[str] = mapped_column(Text)
    origem: Mapped[str] = mapped_column(String(12))  # comunicado | followup | prospeccao | cobranca
    ref_id: Mapped[int | None] = mapped_column(Integer)
    situacao: Mapped[str] = mapped_column(String(10), default="pendente", index=True)  # pendente | enviado | erro | cancelado
    erro: Mapped[str | None] = mapped_column(String(300))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AtRelatorio(Base):
    """Análise do gestor (IA interna): situação dos leads, o que fazer na semana e follow-ups sugeridos."""
    __tablename__ = "at_relatorio"
    id: Mapped[int] = mapped_column(primary_key=True)
    texto: Mapped[str] = mapped_column(Text)
    sugeridos: Mapped[int] = mapped_column(Integer, default=0)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class AtUso(Base):
    """Uma chamada à IA do atendimento: tokens e ferramentas (luiza, notas = emissão pelo WhatsApp, gestor, escrita)."""
    __tablename__ = "at_uso"
    id: Mapped[int] = mapped_column(primary_key=True)
    agente: Mapped[str] = mapped_column(String(10))  # luiza | notas | gestor | escrita
    contato_id: Mapped[int | None] = mapped_column(ForeignKey("at_contato.id", ondelete="SET NULL"))
    provedor: Mapped[str | None] = mapped_column(String(20))
    modelo: Mapped[str | None] = mapped_column(String(120))
    tokens_entrada: Mapped[int] = mapped_column(Integer, default=0)
    tokens_saida: Mapped[int] = mapped_column(Integer, default=0)
    tokens_cache: Mapped[int | None] = mapped_column(Integer)
    ferramentas: Mapped[int] = mapped_column(Integer, default=0)
    erro: Mapped[str | None] = mapped_column(String(300))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)


class AtAcao(Base):
    """Auditoria do que a Luiza fez com ferramentas (troca de plano, conta de teste, chamar humano...)."""
    __tablename__ = "at_acao"
    id: Mapped[int] = mapped_column(primary_key=True)
    contato_id: Mapped[int | None] = mapped_column(ForeignKey("at_contato.id", ondelete="SET NULL"), index=True)
    ferramenta: Mapped[str] = mapped_column(String(40))
    entrada: Mapped[dict | None] = mapped_column(JSON)
    resultado: Mapped[str] = mapped_column(String(300))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class VigiaLeiaute(Base):
    """Checagem diária da documentação técnica da NFS-e em gov.br/nfse (jobs/leiaute_nfse.py).
    `assinatura` guarda a foto do que foi lido (data de alteração das páginas, arquivos e hash dos XSD), para
    comparar com a próxima. Só leitura de páginas públicas."""
    __tablename__ = "vigia_leiaute"
    id: Mapped[int] = mapped_column(primary_key=True)
    verificado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    situacao: Mapped[str] = mapped_column(String(12))  # primeira | igual | mudou | erro
    resumo: Mapped[str] = mapped_column(String(600))
    mudancas: Mapped[list | None] = mapped_column(JSON)  # [{fonte, tipo, titulo, url, importante}]
    assinatura: Mapped[dict | None] = mapped_column(JSON)
    avisados: Mapped[int] = mapped_column(Integer, default=0)


class PesquisaTeste(Base):
    """Pesquisa do teste grátis (app/pesquisa_teste.py): aparece no 7º dia do teste; quem responde ganha 20% nas 3
    primeiras mensalidades (um desconto por conta). `adiada` = a pessoa pediu para responder depois."""
    __tablename__ = "pesquisa_teste"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id", ondelete="CASCADE"), index=True)
    momento: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    adiada: Mapped[bool] = mapped_column(Boolean, default=False)
    nps: Mapped[int | None] = mapped_column(Integer)  # 0 a 10
    facilidade: Mapped[int | None] = mapped_column(Integer)  # 1 (muito difícil) a 5 (muito fácil)
    gostou: Mapped[list | None] = mapped_column(JSON)  # funções que mais ajudaram (ids de pesquisa_teste.FUNCOES)
    dificuldade: Mapped[str | None] = mapped_column(Text)  # onde travou ou achou difícil
    melhorias: Mapped[str | None] = mapped_column(Text)
    nova_funcao: Mapped[str | None] = mapped_column(Text)
    pretende: Mapped[str | None] = mapped_column(String(10))  # sim | talvez | nao
    motivo: Mapped[str | None] = mapped_column(String(20))  # por que talvez/não (pesquisa_teste.MOTIVOS)
    desconto: Mapped[str | None] = mapped_column(String(12))  # dado | ja_tinha | anual (o que aconteceu com os 20%)


class CustoLancamento(Base):
    """Custo lançado pela equipe em Administração > Resultados (o que o sistema não mede sozinho).

    Recorrente vale todo mês de `inicio` até `fim` (vazio = sem fim); avulso vale só no mês de `inicio`.
    Categorias: aquisicao (anúncios, comissões, ferramentas de venda: entra no CAC) | operacao (servidor,
    ferramentas, APIs: custo de servir, rateado pelas contas) | equipe (pessoas, pró-labore) | ia_assistente e
    ia_atendimento (gasto real da IA visto no painel do provedor, em R$: substitui a estimativa pelos tokens no mês).
    """
    __tablename__ = "custo_lancamento"
    id: Mapped[int] = mapped_column(primary_key=True)
    categoria: Mapped[str] = mapped_column(String(12))
    descricao: Mapped[str] = mapped_column(String(200))
    valor: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    inicio: Mapped[date] = mapped_column(Date)  # primeiro dia do mês
    fim: Mapped[date | None] = mapped_column(Date)  # primeiro dia do último mês (recorrente)
    recorrente: Mapped[bool] = mapped_column(Boolean, default=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class MetaMensal(Base):
    """Meta do mês de um indicador (app/resultados.py: INDICADORES_META)."""
    __tablename__ = "meta_mensal"
    __table_args__ = (UniqueConstraint("mes", "indicador", name="uq_meta_mensal_mes_indicador"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    mes: Mapped[date] = mapped_column(Date, index=True)  # primeiro dia do mês
    indicador: Mapped[str] = mapped_column(String(20))
    valor: Mapped[Decimal] = mapped_column(Numeric(12, 2))


class ResultadoConfig(Base):
    """Preços usados para estimar os custos que o sistema mede sozinho (id = 1). A IA usa a tabela oficial de
    app/custos_ia.py (em US$), convertida pelo `dolar`."""
    __tablename__ = "resultado_config"
    id: Mapped[int] = mapped_column(primary_key=True)
    dolar: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal("5.50"))  # R$ por US$ (custo da IA)
    cnd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))         # R$ por certidão na FiscalAPI
    taxa_cobranca: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))  # R$ por pagamento recebido no Asaas
    churn_estimado: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("5"))  # % ao mês, sem histórico
    # Nome da chave no painel da DeepSeek -> uso (assistente | atendimento), para a planilha importada
    chaves_ia: Mapped[dict | None] = mapped_column(JSON)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class IaSaldo(Base):
    """Saldo da conta do provedor de IA, lido pela API (hoje só a DeepSeek: GET /user/balance), a cada 6 horas.

    O gasto real entre duas leituras é a queda do saldo; quando o saldo sobe houve recarga e aquele intervalo fica
    com a estimativa pelos tokens. `chave` é uma impressão curta (hash) da chave, nunca a chave.
    """
    __tablename__ = "ia_saldo"
    __table_args__ = (Index("ix_ia_saldo_chave_lido", "chave", "lido_em"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    provedor: Mapped[str] = mapped_column(String(20))
    chave: Mapped[str] = mapped_column(String(16))
    usos: Mapped[str] = mapped_column(String(40))  # assistente | atendimento | assistente,atendimento
    moeda: Mapped[str] = mapped_column(String(3))
    total: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    bonus: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("0"))
    recarga: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("0"))
    disponivel: Mapped[bool] = mapped_column(Boolean, default=True)
    lido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class IaGastoDia(Base):
    """Gasto real da IA por dia e por chave, da planilha de uso exportada do painel do provedor (DeepSeek).

    Guarda só o nome da chave, o modelo, os tokens e o custo do dia; nunca a chave (nem o pedaço mascarado) nem o
    usuário da conta. Importar de novo o mesmo período substitui os dias.
    """
    __tablename__ = "ia_gasto_dia"
    __table_args__ = (UniqueConstraint("dia", "chave_nome", "modelo", name="uq_ia_gasto_dia"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    dia: Mapped[date] = mapped_column(Date, index=True)  # dia em Brasília, como no painel
    provedor: Mapped[str] = mapped_column(String(20), default="deepseek")
    chave_nome: Mapped[str] = mapped_column(String(80))
    modelo: Mapped[str] = mapped_column(String(80))
    cache: Mapped[int] = mapped_column(Integer, default=0)
    entrada: Mapped[int] = mapped_column(Integer, default=0)  # entrada fora do cache
    saida: Mapped[int] = mapped_column(Integer, default=0)
    requisicoes: Mapped[int] = mapped_column(Integer, default=0)
    custo_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))


class IaImportacao(Base):
    """Período coberto por uma planilha importada: dias sem linha nesse período tiveram gasto zero."""
    __tablename__ = "ia_importacao"
    id: Mapped[int] = mapped_column(primary_key=True)
    provedor: Mapped[str] = mapped_column(String(20), default="deepseek")
    inicio: Mapped[date] = mapped_column(Date)
    fim: Mapped[date] = mapped_column(Date)  # último dia coberto
    custo_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


# ---------------------------------------------------------------------------
# Precificação para a reforma (app/reforma/precificacao.py, docs/reforma/PRECIFICACAO.md)
# ---------------------------------------------------------------------------

class PrecoConfig(Base):
    """O que o escritório define para a empresa: regime, atividade e os padrões da precificação."""
    __tablename__ = "preco_config"
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True)
    regime: Mapped[str | None] = mapped_column(String(10))  # presumido|real|simples
    atividade: Mapped[str | None] = mapped_column(String(12))  # comercio|industria|servico
    aproveita_icms: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("1"))
    aliquota_padrao: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))  # ICMS ou ISS da venda, em %
    cclasstrib_padrao: Mapped[str | None] = mapped_column(String(6))
    reducao_fornecedor: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))  # %
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class PrecoItem(Base):
    """Item de NF-e de venda enviada para a precificação. Só os números do cálculo; o arquivo não é guardado."""
    __tablename__ = "preco_item"
    __table_args__ = (UniqueConstraint("empresa_id", "chave", "n_item", name="uq_preco_item"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    chave: Mapped[str] = mapped_column(String(44))
    numero: Mapped[str | None] = mapped_column(String(9))
    n_item: Mapped[int] = mapped_column(Integer)
    data: Mapped[date] = mapped_column(Date)
    parceiro: Mapped[str | None] = mapped_column(String(200))
    codigo: Mapped[str | None] = mapped_column(String(60))
    ean: Mapped[str | None] = mapped_column(String(14))
    descricao: Mapped[str] = mapped_column(String(200))
    ncm: Mapped[str | None] = mapped_column(String(8))
    unidade: Mapped[str | None] = mapped_column(String(6))
    preco: Mapped[Decimal] = mapped_column(Numeric(18, 6))  # vProd / qCom
    aliquota: Mapped[Decimal] = mapped_column(Numeric(9, 6))  # vICMS / vProd, em fração
    sem_pis_cofins: Mapped[bool] = mapped_column(Boolean, default=False)
    cclasstrib: Mapped[str | None] = mapped_column(String(6))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class PrecoVinculo(Base):
    """De-para da empresa: qual compra é a deste produto vendido e quantas unidades vêm na embalagem."""
    __tablename__ = "preco_vinculo"
    __table_args__ = (UniqueConstraint("empresa_id", "produto_venda", name="uq_preco_vinculo"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    produto_venda: Mapped[str] = mapped_column(String(300))
    produto_compra: Mapped[str] = mapped_column(String(300))
    fator: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=1)  # unidades de venda numa unidade de compra


class PrecoCalculo(Base):
    """Cálculo salvo como foi feito: entrada, notas de origem, versão dos parâmetros e resultado. Não muda depois."""
    __tablename__ = "preco_calculo"
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    produto: Mapped[str] = mapped_column(String(200))
    entrada: Mapped[dict] = mapped_column(JSON)
    resultado: Mapped[dict] = mapped_column(JSON)
    versao: Mapped[str] = mapped_column(String(20))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


# ---------------------------------------------------------------------------
# ICMS na entrada: ST, DIFAL e antecipação (app/icms, docs/entradas/ICMS_ENTRADA.md)
# ---------------------------------------------------------------------------

class IcmsConfig(Base):
    __tablename__ = "icms_config"
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True)
    # Só contribuinte do ICMS calcula ST, DIFAL e antecipação na entrada. Vazio = ainda não confirmado.
    contribuinte: Mapped[bool | None] = mapped_column(Boolean)
    simples: Mapped[bool | None] = mapped_column(Boolean)  # vazio = pelo cadastro
    antecipacao: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    credenciada: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))  # ST por quinzena
    destinacao_padrao: Mapped[str | None] = mapped_column(String(20))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class IcmsManifesto(Base):
    """Manifesto interno da nota (não é a manifestação na SEFAZ): destinação e data de chegada (fato gerador)."""
    __tablename__ = "icms_manifesto"
    nfe_entrada_id: Mapped[int] = mapped_column(ForeignKey("nfe_entrada.id", ondelete="CASCADE"), primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    destinacao: Mapped[str] = mapped_column(String(20))
    data_chegada: Mapped[date] = mapped_column(Date, index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class IcmsAjuste(Base):
    """Tributação escolhida para um item da nota (aplicada no item ou replicada aos itens do mesmo NCM)."""
    __tablename__ = "icms_ajuste"
    __table_args__ = (UniqueConstraint("nfe_entrada_id", "n_item", name="uq_icms_ajuste"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    nfe_entrada_id: Mapped[int] = mapped_column(ForeignKey("nfe_entrada.id", ondelete="CASCADE"), index=True)
    n_item: Mapped[int] = mapped_column(Integer)
    destinacao: Mapped[str | None] = mapped_column(String(20))
    tratamento: Mapped[str] = mapped_column(String(12), default="auto")
    regra_id: Mapped[str | None] = mapped_column(String(40))
    aliquota_interna: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))  # %
    mva: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))  # %
    # Opção escolhida na análise do item (st:<regra>:<a|o|t>, difal, antecipacao, nenhum); vazio = ajuste avulso
    opcao: Mapped[str | None] = mapped_column(String(80))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class IcmsAnalise(Base):
    """Nota analisada: a pessoa escolheu a tributação de cada item e concluiu. Guarda o valor de cada item (é ele
    que vai para a guia) e trava o manifesto e os ajustes até a análise ser cancelada."""
    __tablename__ = "icms_analise"
    nfe_entrada_id: Mapped[int] = mapped_column(ForeignKey("nfe_entrada.id", ondelete="CASCADE"), primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    sem_incidencia: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    observacao: Mapped[str | None] = mapped_column(Text)
    # [{"n_item", "tipo": st|difal|antecipacao|nenhum, "valor", "fcp", "opcao"}]
    itens: Mapped[list] = mapped_column(JSON)
    total: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    analisado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class IcmsGuia(Base):
    """Guia (DAR) que a pessoa emitiu no portal da Receita do DF. O sistema só registra: o portal pede captcha."""
    __tablename__ = "icms_guia"
    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[str] = mapped_column(String(12))  # st|fcp|difal|fcp_difal|antecipacao
    mes: Mapped[str] = mapped_column(String(7))  # aaaa-mm da chegada
    valor: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    itens: Mapped[list] = mapped_column(JSON)  # "nfe_entrada_id-n_item"
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class EmissorNfe(Base):
    """Cadastro da empresa para emitir NF-e e NFC-e (IE, endereço, séries)."""
    __tablename__ = "emissor_nfe"
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), primary_key=True)
    inscricao_estadual: Mapped[str | None] = mapped_column(String(20))
    crt: Mapped[str | None] = mapped_column(String(1))  # 1 Simples | 4 MEI
    logradouro: Mapped[str | None] = mapped_column(String(60))
    numero: Mapped[str | None] = mapped_column(String(60))
    complemento: Mapped[str | None] = mapped_column(String(60))
    bairro: Mapped[str | None] = mapped_column(String(60))
    cep: Mapped[str | None] = mapped_column(String(8))
    cod_municipio: Mapped[str | None] = mapped_column(String(7))
    municipio: Mapped[str | None] = mapped_column(String(60))
    uf: Mapped[str | None] = mapped_column(String(2))
    serie_nfe: Mapped[int] = mapped_column(Integer, default=1)
    serie_nfce: Mapped[int] = mapped_column(Integer, default=1)
    proximo_nfe: Mapped[int] = mapped_column(Integer, default=1)
    proximo_nfce: Mapped[int] = mapped_column(Integer, default=1)
    p_cred_sn: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    producao_liberada: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    logo_path: Mapped[str | None] = mapped_column(String(300))  # logo do DANFE (PNG em dados/)
    emite_nfe: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    emite_nfce: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)


class NotaMercadoria(Base):
    """NF-e (55) ou NFC-e (65) emitida pelo Contask."""
    __tablename__ = "nota_mercadoria"
    __table_args__ = (
        UniqueConstraint("empresa_id", "referencia", name="uq_nota_mercadoria_empresa_referencia"),
        UniqueConstraint("ambiente", "chave", name="uq_nota_mercadoria_ambiente_chave"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    escritorio_id: Mapped[int] = mapped_column(ForeignKey("escritorio.id", ondelete="CASCADE"), index=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresa.id", ondelete="CASCADE"), index=True)
    modelo: Mapped[int] = mapped_column(Integer)  # 55 NF-e | 65 NFC-e
    ambiente: Mapped[int] = mapped_column(Integer)
    serie: Mapped[int] = mapped_column(Integer)
    numero: Mapped[int] = mapped_column(Integer)
    cnf: Mapped[str] = mapped_column(String(8))
    chave: Mapped[str | None] = mapped_column(String(44), index=True)
    situacao: Mapped[str] = mapped_column(String(12), index=True)
    referencia: Mapped[str | None] = mapped_column(String(60))
    natureza: Mapped[str | None] = mapped_column(String(60))
    destinatario: Mapped[dict | None] = mapped_column(JSON)
    itens: Mapped[list] = mapped_column(JSON)
    pagamento: Mapped[dict | None] = mapped_column(JSON)
    # Resto do pedido (frete, informações, operação, finalidade, nota referenciada): reabre o rascunho e a rejeitada
    extras: Mapped[dict | None] = mapped_column(JSON)
    valor: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    protocolo: Mapped[str | None] = mapped_column(String(20))
    c_stat: Mapped[str | None] = mapped_column(String(4))
    mensagem: Mapped[str | None] = mapped_column(Text)
    qr_code: Mapped[str | None] = mapped_column(Text)
    xml_path: Mapped[str | None] = mapped_column(String(300))
    xml_cancelamento_path: Mapped[str | None] = mapped_column(String(300))
    chave_api_id: Mapped[int | None] = mapped_column(ForeignKey("chave_api.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    autorizada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

