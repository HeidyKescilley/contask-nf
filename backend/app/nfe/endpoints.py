"""Webservices 4.00 da NF-e e da NFC-e, por UF e ambiente (1 produção, 2 homologação).

NF-e: autorizador próprio em AM, BA, GO, MG, MS, MT, PE, PR, RS e SP; SVAN no MA; SVRS nas demais.
NFC-e: autorizador próprio em AM, GO, MG, MS, MT, PR, RS e SP; SVRS nas demais.
Fonte: portais da SVRS (Nfe/Servicos e Nfce/Servicos) e SEFAZ-SP, conferidos em 30/12/2026.
"""
from __future__ import annotations

from app.sefaz.distribuicao import UF_IBGE

NFE_PROPRIA = {"AM", "BA", "GO", "MG", "MS", "MT", "PE", "PR", "RS", "SP"}
NFCE_PROPRIA = {"AM", "GO", "MG", "MS", "MT", "PR", "RS", "SP"}
SVAN = {"MA"}

# Cada autorizador: ambiente -> serviço -> URL
_NFE = {
    "SP": {
        1: {"autorizacao": "https://nfe.fazenda.sp.gov.br/ws/nfeautorizacao4.asmx",
            "retorno": "https://nfe.fazenda.sp.gov.br/ws/nferetautorizacao4.asmx",
            "consulta": "https://nfe.fazenda.sp.gov.br/ws/nfeconsultaprotocolo4.asmx",
            "status": "https://nfe.fazenda.sp.gov.br/ws/nfestatusservico4.asmx",
            "evento": "https://nfe.fazenda.sp.gov.br/ws/nferecepcaoevento4.asmx"},
        2: {"autorizacao": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nfeautorizacao4.asmx",
            "retorno": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nferetautorizacao4.asmx",
            "consulta": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nfeconsultaprotocolo4.asmx",
            "status": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nfestatusservico4.asmx",
            "evento": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nferecepcaoevento4.asmx"},
    },
    "SVRS": {
        1: {"autorizacao": "https://nfe.svrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
            "retorno": "https://nfe.svrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
            "consulta": "https://nfe.svrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
            "status": "https://nfe.svrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
            "evento": "https://nfe.svrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx"},
        2: {"autorizacao": "https://nfe-homologacao.svrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
            "retorno": "https://nfe-homologacao.svrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
            "consulta": "https://nfe-homologacao.svrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
            "status": "https://nfe-homologacao.svrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
            "evento": "https://nfe-homologacao.svrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx"},
    },
    "SVAN": {
        1: {"autorizacao": "https://www.sefazvirtual.fazenda.gov.br/NFeAutorizacao4/NFeAutorizacao4.asmx",
            "retorno": "https://www.sefazvirtual.fazenda.gov.br/NFeRetAutorizacao4/NFeRetAutorizacao4.asmx",
            "consulta": "https://www.sefazvirtual.fazenda.gov.br/NFeConsultaProtocolo4/NFeConsultaProtocolo4.asmx",
            "status": "https://www.sefazvirtual.fazenda.gov.br/NFeStatusServico4/NFeStatusServico4.asmx",
            "evento": "https://www.sefazvirtual.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx"},
        2: {"autorizacao": "https://hom.sefazvirtual.fazenda.gov.br/NFeAutorizacao4/NFeAutorizacao4.asmx",
            "retorno": "https://hom.sefazvirtual.fazenda.gov.br/NFeRetAutorizacao4/NFeRetAutorizacao4.asmx",
            "consulta": "https://hom.sefazvirtual.fazenda.gov.br/NFeConsultaProtocolo4/NFeConsultaProtocolo4.asmx",
            "status": "https://hom.sefazvirtual.fazenda.gov.br/NFeStatusServico4/NFeStatusServico4.asmx",
            "evento": "https://hom.sefazvirtual.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx"},
    },
    "AM": {
        1: {"autorizacao": "https://nfe.sefaz.am.gov.br/services2/services/NfeAutorizacao4",
            "retorno": "https://nfe.sefaz.am.gov.br/services2/services/NfeRetAutorizacao4",
            "consulta": "https://nfe.sefaz.am.gov.br/services2/services/NfeConsulta4",
            "status": "https://nfe.sefaz.am.gov.br/services2/services/NfeStatusServico4",
            "evento": "https://nfe.sefaz.am.gov.br/services2/services/RecepcaoEvento4"},
        2: {"autorizacao": "https://homnfe.sefaz.am.gov.br/services2/services/NfeAutorizacao4",
            "retorno": "https://homnfe.sefaz.am.gov.br/services2/services/NfeRetAutorizacao4",
            "consulta": "https://homnfe.sefaz.am.gov.br/services2/services/NfeConsulta4",
            "status": "https://homnfe.sefaz.am.gov.br/services2/services/NfeStatusServico4",
            "evento": "https://homnfe.sefaz.am.gov.br/services2/services/RecepcaoEvento4"},
    },
    "BA": {
        1: {"autorizacao": "https://nfe.sefaz.ba.gov.br/webservices/NFeAutorizacao4/NFeAutorizacao4.asmx",
            "retorno": "https://nfe.sefaz.ba.gov.br/webservices/NFeRetAutorizacao4/NFeRetAutorizacao4.asmx",
            "consulta": "https://nfe.sefaz.ba.gov.br/webservices/NFeConsultaProtocolo4/NFeConsultaProtocolo4.asmx",
            "status": "https://nfe.sefaz.ba.gov.br/webservices/NFeStatusServico4/NFeStatusServico4.asmx",
            "evento": "https://nfe.sefaz.ba.gov.br/webservices/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx"},
        2: {"autorizacao": "https://hnfe.sefaz.ba.gov.br/webservices/NFeAutorizacao4/NFeAutorizacao4.asmx",
            "retorno": "https://hnfe.sefaz.ba.gov.br/webservices/NFeRetAutorizacao4/NFeRetAutorizacao4.asmx",
            "consulta": "https://hnfe.sefaz.ba.gov.br/webservices/NFeConsultaProtocolo4/NFeConsultaProtocolo4.asmx",
            "status": "https://hnfe.sefaz.ba.gov.br/webservices/NFeStatusServico4/NFeStatusServico4.asmx",
            "evento": "https://hnfe.sefaz.ba.gov.br/webservices/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx"},
    },
    "GO": {
        1: {"autorizacao": "https://nfe.sefaz.go.gov.br/nfe/services/NFeAutorizacao4",
            "retorno": "https://nfe.sefaz.go.gov.br/nfe/services/NFeRetAutorizacao4",
            "consulta": "https://nfe.sefaz.go.gov.br/nfe/services/NFeConsultaProtocolo4",
            "status": "https://nfe.sefaz.go.gov.br/nfe/services/NFeStatusServico4",
            "evento": "https://nfe.sefaz.go.gov.br/nfe/services/NFeRecepcaoEvento4"},
        2: {"autorizacao": "https://homolog.sefaz.go.gov.br/nfe/services/NFeAutorizacao4",
            "retorno": "https://homolog.sefaz.go.gov.br/nfe/services/NFeRetAutorizacao4",
            "consulta": "https://homolog.sefaz.go.gov.br/nfe/services/NFeConsultaProtocolo4",
            "status": "https://homolog.sefaz.go.gov.br/nfe/services/NFeStatusServico4",
            "evento": "https://homolog.sefaz.go.gov.br/nfe/services/NFeRecepcaoEvento4"},
    },
    "MG": {
        1: {"autorizacao": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeAutorizacao4",
            "retorno": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeRetAutorizacao4",
            "consulta": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeConsultaProtocolo4",
            "status": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeStatusServico4",
            "evento": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeRecepcaoEvento4"},
        2: {"autorizacao": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeAutorizacao4",
            "retorno": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeRetAutorizacao4",
            "consulta": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeConsultaProtocolo4",
            "status": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeStatusServico4",
            "evento": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeRecepcaoEvento4"},
    },
    "MS": {
        1: {"autorizacao": "https://nfe.sefaz.ms.gov.br/ws/NFeAutorizacao4",
            "retorno": "https://nfe.sefaz.ms.gov.br/ws/NFeRetAutorizacao4",
            "consulta": "https://nfe.sefaz.ms.gov.br/ws/NFeConsultaProtocolo4",
            "status": "https://nfe.sefaz.ms.gov.br/ws/NFeStatusServico4",
            "evento": "https://nfe.sefaz.ms.gov.br/ws/NFeRecepcaoEvento4"},
        2: {"autorizacao": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeAutorizacao4",
            "retorno": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeRetAutorizacao4",
            "consulta": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeConsultaProtocolo4",
            "status": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeStatusServico4",
            "evento": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeRecepcaoEvento4"},
    },
    "MT": {
        1: {"autorizacao": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/NfeAutorizacao4",
            "retorno": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/NfeRetAutorizacao4",
            "consulta": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/NfeConsulta4",
            "status": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/NfeStatusServico4",
            "evento": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/RecepcaoEvento4"},
        2: {"autorizacao": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/NfeAutorizacao4",
            "retorno": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/NfeRetAutorizacao4",
            "consulta": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/NfeConsulta4",
            "status": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/NfeStatusServico4",
            "evento": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/RecepcaoEvento4"},
    },
    "PE": {
        1: {"autorizacao": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeAutorizacao4",
            "retorno": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeRetAutorizacao4",
            "consulta": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeConsultaProtocolo4",
            "status": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeStatusServico4",
            "evento": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeRecepcaoEvento4"},
        2: {"autorizacao": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeAutorizacao4",
            "retorno": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeRetAutorizacao4",
            "consulta": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeConsultaProtocolo4",
            "status": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeStatusServico4",
            "evento": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeRecepcaoEvento4"},
    },
    "PR": {
        1: {"autorizacao": "https://nfe.sefa.pr.gov.br/nfe/NFeAutorizacao4",
            "retorno": "https://nfe.sefa.pr.gov.br/nfe/NFeRetAutorizacao4",
            "consulta": "https://nfe.sefa.pr.gov.br/nfe/NFeConsultaProtocolo4",
            "status": "https://nfe.sefa.pr.gov.br/nfe/NFeStatusServico4",
            "evento": "https://nfe.sefa.pr.gov.br/nfe/NFeRecepcaoEvento4"},
        2: {"autorizacao": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeAutorizacao4",
            "retorno": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeRetAutorizacao4",
            "consulta": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeConsultaProtocolo4",
            "status": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeStatusServico4",
            "evento": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeRecepcaoEvento4"},
    },
    "RS": {
        1: {"autorizacao": "https://nfe.sefazrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
            "retorno": "https://nfe.sefazrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
            "consulta": "https://nfe.sefazrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
            "status": "https://nfe.sefazrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
            "evento": "https://nfe.sefazrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx"},
        2: {"autorizacao": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
            "retorno": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
            "consulta": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
            "status": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
            "evento": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx"},
    },
}

_NFCE = {
    "SP": {
        1: {"autorizacao": "https://nfce.fazenda.sp.gov.br/ws/NFeAutorizacao4.asmx",
            "retorno": "https://nfce.fazenda.sp.gov.br/ws/NFeRetAutorizacao4.asmx",
            "consulta": "https://nfce.fazenda.sp.gov.br/ws/NFeConsultaProtocolo4.asmx",
            "status": "https://nfce.fazenda.sp.gov.br/ws/NFeStatusServico4.asmx",
            "evento": "https://nfce.fazenda.sp.gov.br/ws/NFeRecepcaoEvento4.asmx"},
        2: {"autorizacao": "https://homologacao.nfce.fazenda.sp.gov.br/ws/NFeAutorizacao4.asmx",
            "retorno": "https://homologacao.nfce.fazenda.sp.gov.br/ws/NFeRetAutorizacao4.asmx",
            "consulta": "https://homologacao.nfce.fazenda.sp.gov.br/ws/NFeConsultaProtocolo4.asmx",
            "status": "https://homologacao.nfce.fazenda.sp.gov.br/ws/NFeStatusServico4.asmx",
            "evento": "https://homologacao.nfce.fazenda.sp.gov.br/ws/NFeRecepcaoEvento4.asmx"},
    },
    "SVRS": {
        1: {"autorizacao": "https://nfce.svrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
            "retorno": "https://nfce.svrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
            "consulta": "https://nfce.svrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
            "status": "https://nfce.svrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
            "evento": "https://nfce.svrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx"},
        2: {"autorizacao": "https://nfce-homologacao.svrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
            "retorno": "https://nfce-homologacao.svrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
            "consulta": "https://nfce-homologacao.svrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
            "status": "https://nfce-homologacao.svrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
            "evento": "https://nfce-homologacao.svrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx"},
    },
    "AM": {
        1: {"autorizacao": "https://nfce.sefaz.am.gov.br/nfce-services/services/NfeAutorizacao4",
            "retorno": "https://nfce.sefaz.am.gov.br/nfce-services/services/NfeRetAutorizacao4",
            "consulta": "https://nfce.sefaz.am.gov.br/nfce-services/services/NfeConsulta4",
            "status": "https://nfce.sefaz.am.gov.br/nfce-services/services/NfeStatusServico4",
            "evento": "https://nfce.sefaz.am.gov.br/nfce-services/services/RecepcaoEvento4"},
        2: {"autorizacao": "https://homnfce.sefaz.am.gov.br/nfce-services/services/NfeAutorizacao4",
            "retorno": "https://homnfce.sefaz.am.gov.br/nfce-services/services/NfeRetAutorizacao4",
            "consulta": "https://homnfce.sefaz.am.gov.br/nfce-services/services/NfeConsulta4",
            "status": "https://homnfce.sefaz.am.gov.br/nfce-services/services/NfeStatusServico4",
            "evento": "https://homnfce.sefaz.am.gov.br/nfce-services/services/RecepcaoEvento4"},
    },
    "GO": {
        1: {"autorizacao": "https://nfe.sefaz.go.gov.br/nfe/services/NFeAutorizacao4",
            "retorno": "https://nfe.sefaz.go.gov.br/nfe/services/NFeRetAutorizacao4",
            "consulta": "https://nfe.sefaz.go.gov.br/nfe/services/NFeConsultaProtocolo4",
            "status": "https://nfe.sefaz.go.gov.br/nfe/services/NFeStatusServico4",
            "evento": "https://nfe.sefaz.go.gov.br/nfe/services/NFeRecepcaoEvento4"},
        2: {"autorizacao": "https://homolog.sefaz.go.gov.br/nfe/services/NFeAutorizacao4",
            "retorno": "https://homolog.sefaz.go.gov.br/nfe/services/NFeRetAutorizacao4",
            "consulta": "https://homolog.sefaz.go.gov.br/nfe/services/NFeConsultaProtocolo4",
            "status": "https://homolog.sefaz.go.gov.br/nfe/services/NFeStatusServico4",
            "evento": "https://homolog.sefaz.go.gov.br/nfe/services/NFeRecepcaoEvento4"},
    },
    "MG": {
        1: {"autorizacao": "https://nfce.fazenda.mg.gov.br/nfce/services/NFeAutorizacao4",
            "retorno": "https://nfce.fazenda.mg.gov.br/nfce/services/NFeRetAutorizacao4",
            "consulta": "https://nfce.fazenda.mg.gov.br/nfce/services/NFeConsultaProtocolo4",
            "status": "https://nfce.fazenda.mg.gov.br/nfce/services/NFeStatusServico4",
            "evento": "https://nfce.fazenda.mg.gov.br/nfce/services/NFeRecepcaoEvento4"},
        2: {"autorizacao": "https://hnfce.fazenda.mg.gov.br/nfce/services/NFeAutorizacao4",
            "retorno": "https://hnfce.fazenda.mg.gov.br/nfce/services/NFeRetAutorizacao4",
            "consulta": "https://hnfce.fazenda.mg.gov.br/nfce/services/NFeConsultaProtocolo4",
            "status": "https://hnfce.fazenda.mg.gov.br/nfce/services/NFeStatusServico4",
            "evento": "https://hnfce.fazenda.mg.gov.br/nfce/services/NFeRecepcaoEvento4"},
    },
    "MS": {
        1: {"autorizacao": "https://nfce.sefaz.ms.gov.br/ws/NFeAutorizacao4",
            "retorno": "https://nfce.sefaz.ms.gov.br/ws/NFeRetAutorizacao4",
            "consulta": "https://nfce.sefaz.ms.gov.br/ws/NFeConsultaProtocolo4",
            "status": "https://nfce.sefaz.ms.gov.br/ws/NFeStatusServico4",
            "evento": "https://nfce.sefaz.ms.gov.br/ws/NFeRecepcaoEvento4"},
        2: {"autorizacao": "https://hom.nfce.sefaz.ms.gov.br/ws/NFeAutorizacao4",
            "retorno": "https://hom.nfce.sefaz.ms.gov.br/ws/NFeRetAutorizacao4",
            "consulta": "https://hom.nfce.sefaz.ms.gov.br/ws/NFeConsultaProtocolo4",
            "status": "https://hom.nfce.sefaz.ms.gov.br/ws/NFeStatusServico4",
            "evento": "https://hom.nfce.sefaz.ms.gov.br/ws/NFeRecepcaoEvento4"},
    },
    "MT": {
        1: {"autorizacao": "https://nfce.sefaz.mt.gov.br/nfcews/services/NfeAutorizacao4",
            "retorno": "https://nfce.sefaz.mt.gov.br/nfcews/services/NfeRetAutorizacao4",
            "consulta": "https://nfce.sefaz.mt.gov.br/nfcews/services/NfeConsulta4",
            "status": "https://nfce.sefaz.mt.gov.br/nfcews/services/NfeStatusServico4",
            "evento": "https://nfce.sefaz.mt.gov.br/nfcews/services/RecepcaoEvento4"},
        2: {"autorizacao": "https://homologacao.sefaz.mt.gov.br/nfcews/services/NfeAutorizacao4",
            "retorno": "https://homologacao.sefaz.mt.gov.br/nfcews/services/NfeRetAutorizacao4",
            "consulta": "https://homologacao.sefaz.mt.gov.br/nfcews/services/NfeConsulta4",
            "status": "https://homologacao.sefaz.mt.gov.br/nfcews/services/NfeStatusServico4",
            "evento": "https://homologacao.sefaz.mt.gov.br/nfcews/services/RecepcaoEvento4"},
    },
    "PR": {
        1: {"autorizacao": "https://nfce.sefa.pr.gov.br/nfce/NFeAutorizacao4",
            "retorno": "https://nfce.sefa.pr.gov.br/nfce/NFeRetAutorizacao4",
            "consulta": "https://nfce.sefa.pr.gov.br/nfce/NFeConsultaProtocolo4",
            "status": "https://nfce.sefa.pr.gov.br/nfce/NFeStatusServico4",
            "evento": "https://nfce.sefa.pr.gov.br/nfce/NFeRecepcaoEvento4"},
        2: {"autorizacao": "https://homologacao.nfce.sefa.pr.gov.br/nfce/NFeAutorizacao4",
            "retorno": "https://homologacao.nfce.sefa.pr.gov.br/nfce/NFeRetAutorizacao4",
            "consulta": "https://homologacao.nfce.sefa.pr.gov.br/nfce/NFeConsultaProtocolo4",
            "status": "https://homologacao.nfce.sefa.pr.gov.br/nfce/NFeStatusServico4",
            "evento": "https://homologacao.nfce.sefa.pr.gov.br/nfce/NFeRecepcaoEvento4"},
    },
    "RS": {
        1: {"autorizacao": "https://nfce.sefazrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
            "retorno": "https://nfce.sefazrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
            "consulta": "https://nfce.sefazrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
            "status": "https://nfce.sefazrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
            "evento": "https://nfce.sefazrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx"},
        2: {"autorizacao": "https://nfce-homologacao.sefazrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
            "retorno": "https://nfce-homologacao.sefazrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
            "consulta": "https://nfce-homologacao.sefazrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
            "status": "https://nfce-homologacao.sefazrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
            "evento": "https://nfce-homologacao.sefazrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx"},
    },
}

NS_WSDL = {
    "autorizacao": "http://www.portalfiscal.inf.br/nfe/wsdl/NFeAutorizacao4",
    "retorno": "http://www.portalfiscal.inf.br/nfe/wsdl/NFeRetAutorizacao4",
    "consulta": "http://www.portalfiscal.inf.br/nfe/wsdl/NFeConsultaProtocolo4",
    "status": "http://www.portalfiscal.inf.br/nfe/wsdl/NFeStatusServico4",
    "evento": "http://www.portalfiscal.inf.br/nfe/wsdl/NFeRecepcaoEvento4",
}
ACAO = {
    "autorizacao": "nfeAutorizacaoLote",
    "retorno": "nfeRetAutorizacaoLote",
    "consulta": "nfeConsultaNF",
    "status": "nfeStatusServicoNF",
    "evento": "nfeRecepcaoEvento",
}


def autorizador_nfe(uf: str) -> str:
    uf = uf.upper()
    if uf in NFE_PROPRIA:
        return uf
    if uf in SVAN:
        return "SVAN"
    return "SVRS"


def autorizador_nfce(uf: str) -> str:
    uf = uf.upper()
    return uf if uf in NFCE_PROPRIA else "SVRS"


def url(modelo: int, uf: str, ambiente: int, servico: str) -> str:
    tabela = _NFCE if modelo == 65 else _NFE
    aut = autorizador_nfce(uf) if modelo == 65 else autorizador_nfe(uf)
    return tabela[aut][ambiente][servico]


def cuf(uf: str) -> int:
    return UF_IBGE[uf.upper()]
