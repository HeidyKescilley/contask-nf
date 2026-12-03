"""XMLs fictícios do padrão ABRASF (1.0 e 2.04) para os testes de importação."""

ABRASF = "http://www.abrasf.org.br/nfse.xsd"


def abrasf_204(numero: int, *, prest: str, toma: str, valor: str = "1000.00", cancelada: bool = False,
               iss_retido: bool = True) -> bytes:
    canc = ("<NfseCancelamento><Confirmacao><Pedido><InfPedidoCancelamento><IdentificacaoNfse>"
            f"<Numero>{numero}</Numero></IdentificacaoNfse></InfPedidoCancelamento></Pedido>"
            "<DataHora>2024-05-20T10:00:00</DataHora></Confirmacao></NfseCancelamento>") if cancelada else ""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<ConsultarNfseServicoPrestadoResposta xmlns="{ABRASF}"><ListaNfse><CompNfse><Nfse versao="2.04"><InfNfse Id="N{numero}">
<Numero>{numero}</Numero><CodigoVerificacao>ABC123</CodigoVerificacao><DataEmissao>2024-05-10T09:30:00</DataEmissao>
<ValoresNfse><BaseCalculo>{valor}</BaseCalculo><Aliquota>5.00</Aliquota><ValorIss>50.00</ValorIss>
<ValorLiquidoNfse>888.50</ValorLiquidoNfse></ValoresNfse>
<PrestadorServico><RazaoSocial>PRESTADOR MUNICIPAL FICTICIO</RazaoSocial><Endereco><Uf>DF</Uf></Endereco></PrestadorServico>
<OrgaoGerador><CodigoMunicipio>5300108</CodigoMunicipio><Uf>DF</Uf></OrgaoGerador>
<DeclaracaoPrestacaoServico><InfDeclaracaoPrestacaoServico>
<Rps><IdentificacaoRps><Numero>{numero + 500}</Numero><Serie>A</Serie><Tipo>1</Tipo></IdentificacaoRps></Rps>
<Competencia>2024-05-01</Competencia>
<Servico><Valores><ValorServicos>{valor}</ValorServicos><ValorPis>6.50</ValorPis><ValorCofins>30.00</ValorCofins>
<ValorInss>0.00</ValorInss><ValorIr>15.00</ValorIr><ValorCsll>10.00</ValorCsll><ValorIss>50.00</ValorIss></Valores>
<IssRetido>{1 if iss_retido else 2}</IssRetido><ItemListaServico>17.19</ItemListaServico>
<Discriminacao>Servico ficticio</Discriminacao><CodigoMunicipio>5300108</CodigoMunicipio></Servico>
<Prestador><CpfCnpj><Cnpj>{prest}</Cnpj></CpfCnpj></Prestador>
<TomadorServico><IdentificacaoTomador><CpfCnpj><Cnpj>{toma}</Cnpj></CpfCnpj></IdentificacaoTomador>
<RazaoSocial>TOMADOR MUNICIPAL FICTICIO</RazaoSocial></TomadorServico>
</InfDeclaracaoPrestacaoServico></DeclaracaoPrestacaoServico></InfNfse></Nfse>{canc}</CompNfse></ListaNfse>
</ConsultarNfseServicoPrestadoResposta>""".encode()


def abrasf_10(numero: int, *, prest: str, toma: str, valor: str = "500.00") -> bytes:
    return f"""<?xml version="1.0" encoding="utf-8"?>
<CompNfse xmlns="http://www.ginfes.com.br/tipos_v03.xsd"><Nfse><InfNfse>
<Numero>{numero}</Numero><CodigoVerificacao>X1</CodigoVerificacao><DataEmissao>2023-03-02T11:00:00</DataEmissao>
<IdentificacaoRps><Numero>9</Numero><Serie>1</Serie><Tipo>1</Tipo></IdentificacaoRps>
<Servico><Valores><ValorServicos>{valor}</ValorServicos><ValorIr>7.50</ValorIr><IssRetido>2</IssRetido>
<ValorIss>10.00</ValorIss><ValorLiquidoNfse>492.50</ValorLiquidoNfse></Valores><ItemListaServico>0107</ItemListaServico>
<CodigoMunicipio>3550308</CodigoMunicipio></Servico>
<PrestadorServico><IdentificacaoPrestador><Cnpj>{prest}</Cnpj></IdentificacaoPrestador><RazaoSocial>PRESTADOR SP FICTICIO</RazaoSocial>
<Endereco><Uf>SP</Uf></Endereco></PrestadorServico>
<TomadorServico><IdentificacaoTomador><CpfCnpj><Cnpj>{toma}</Cnpj></CpfCnpj></IdentificacaoTomador>
<RazaoSocial>TOMADOR SP FICTICIO</RazaoSocial></TomadorServico>
<OrgaoGerador><CodigoMunicipio>3550308</CodigoMunicipio><Uf>SP</Uf></OrgaoGerador>
</InfNfse></Nfse></CompNfse>""".encode()
