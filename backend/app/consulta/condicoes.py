"""Condições para usar cada classificação tributária (cClassTrib): o que a alíquota sozinha não conta.

A tabela da Receita traz só o caput do artigo. Quem lê "3,65%" na locação não vê que o contrato precisa ter sido
firmado até 16/01/2025. Aqui ficam o prazo, os requisitos e as consequências, escritos a partir do texto compilado da
LC 214/2025 (com a LC 227/2026) e do Decreto 12.955/2026, conferidos em 18/12/2026.

Nível:
- `restrita`: só alcança casos específicos (contrato antigo, obra aprovada, um tipo de entidade ou de comprador).
  A tela mostra por último, com alerta.
- `condicao`: comum, mas depende de requisito de quem vende, de quem compra ou do produto.
- `regra`: é o tratamento normal daquela operação; os pontos são só de atenção.

Classificação com benefício e sem texto aqui recebe o aviso genérico (`de`): nunca sai sem alerta.
"""
from __future__ import annotations

LEI = "LC 214/2025"

_ADM = "Quem compra é da administração pública direta, autarquia ou fundação pública."
_CEBAS = "Quem compra é da administração pública, ou entidade de saúde imune com Cebas que atende o SUS."


def _c(nivel: str, resumo: str, base: str, exige: tuple[str, ...] = (), atencao: tuple[str, ...] = ()) -> dict:
    return {"nivel": nivel, "resumo": resumo, "base": f"{LEI}, {base}", "exige": list(exige), "atencao": list(atencao)}


CONDICOES: dict[str, dict] = {
    # Imóveis
    "221001": _c(
        "restrita",
        "Só para contrato antigo: firmado até 16/01/2025, com prazo determinado. Contrato novo não pode usar os 3,65%.",
        "art. 487, §§ 1º, 3º, 4º, 5º e 7º; Decreto 12.955/2026, art. 463",
        ("O contrato tem prazo determinado e foi firmado até 16/01/2025, com a data comprovada por firma reconhecida ou "
         "assinatura eletrônica.",
         "Aluguel não residencial: o contrato foi registrado no Cartório de Registro de Imóveis ou em Títulos e Documentos até "
         "31/12/2025, ou foi disponibilizado para a Receita e o Comitê Gestor na forma do Decreto 12.955/2026 (a opção é feita "
         "na primeira nota emitida com essa tributação, com a guarda do contrato).",
         "Aluguel residencial: a data também pode ser comprovada pelo pagamento do aluguel até o último dia do mês seguinte ao "
         "primeiro mês do contrato."),
        ("Vale só pelo prazo original do contrato (no residencial, no máximo até 31/12/2028).",
         "A opção não pode ser desfeita. Quem opta não usa créditos ligados ao imóvel nem o redutor social do aluguel residencial.",
         "Se a Receita pedir o contrato e faltar um requisito, ela cobra a diferença de imposto.",
         "Fora dessas condições, a locação usa a redução de 70% (cClassTrib 200027).")),
    "200027": _c(
        "regra", "É a regra geral da locação, cessão onerosa e arrendamento de imóvel por quem é contribuinte.",
        "arts. 251, 260, 261, parágrafo único, e 278",
        atencao=("Pessoa física só é contribuinte se, no ano anterior, recebeu mais de R$ 240 mil de aluguéis (valor corrigido pelo "
                 "IPCA) de mais de 3 imóveis, ou se passar desse valor em mais de 20% no próprio ano.",
                 "No aluguel residencial, dá para descontar da base R$ 600,00 por mês e por imóvel (valor corrigido pelo IPCA).",
                 "Hospedagem, em hotel ou imóvel mobiliado, segue a regra da hotelaria.")),
    "200026": _c(
        "restrita", "Só para imóvel em zona de reabilitação urbana, com projeto aprovado.",
        "arts. 158, parágrafo único, 162, VI, e 163",
        ("O imóvel fica em zona histórica ou área crítica delimitada por lei municipal ou distrital.",
         "O projeto de reabilitação foi aprovado na forma do art. 163.",
         "A locação acontece em até 5 anos da expedição do habite-se.")),
    "200045": _c(
        "restrita", "Só para projeto de reabilitação urbana aprovado.", "arts. 158, 162 e 163",
        ("A obra ou o serviço faz parte de projeto aprovado na forma do art. 163.",
         "A área é zona histórica ou área crítica delimitada por lei municipal ou distrital.",
         "O serviço está na lista do art. 162 e é prestado até o prazo de conclusão do projeto.")),
    "200046": _c(
        "regra", "É a regra geral das operações com imóveis: venda, construção civil, administração e intermediação.",
        "arts. 252, 257 a 259 e 261",
        atencao=("Locação usa outra classificação, com redução de 70% (200027).",
                 "Na venda de imóvel podem existir descontos na base (redutor de ajuste e redutor social).")),
    "221002": _c(
        "restrita", "Só para incorporação com patrimônio de afetação e regime especial efetivado antes de 01/01/2029.", "art. 485, I",
        ("A incorporação está submetida ao patrimônio de afetação.",
         "O pedido do regime especial (Lei 10.931/2004) foi efetivado antes de 01/01/2029."),
        ("Quem opta não usa créditos da obra nem os redutores da base. Quem compra o imóvel também não toma crédito.",)),
    "221003": _c(
        "restrita", "Só para a incorporação dos §§ 6º e 8º do art. 4º da Lei 10.931/2004, com regime efetivado antes de 01/01/2029.",
        "art. 485, II",
        ("A incorporação está no regime dos §§ 6º e 8º do art. 4º da Lei 10.931/2004.",
         "O pedido do regime foi efetivado antes de 01/01/2029."),
        ("Quem opta não usa créditos da obra nem os redutores da base.",)),
    "221004": _c(
        "restrita", "Só para loteamento com pedido de registro efetivado antes de 01/01/2029.", "art. 486",
        ("O pedido de registro do parcelamento (Lei 6.766/1979) foi efetivado antes de 01/01/2029.",),
        ("Quem opta não usa créditos nem os redutores da base, e precisa de contabilidade separada por loteamento.",)),
    "410028": _c(
        "condicao", "Só para pessoa física que não é contribuinte nas operações com imóveis.", "art. 251, §§ 1º e 2º",
        ("No aluguel: até R$ 240 mil no ano anterior (valor corrigido pelo IPCA) ou até 3 imóveis alugados.",),
        ("Empresa que aluga imóvel não usa esta classificação.",)),
    # Serviços
    "200052": _c(
        "condicao", "A redução de 30% depende de como a empresa é formada, não só do serviço.", "art. 127, §§ 1º a 3º",
        ("A profissão é uma das 18 do art. 127 e é fiscalizada por conselho profissional.",
         "Todos os sócios têm habilitação ligada ao objeto da empresa e registro no conselho.",
         "A empresa não tem sócio pessoa jurídica e não é sócia de outra empresa.",
         "A empresa não exerce atividade diferente da habilitação dos sócios.",
         "O serviço é prestado pelos próprios sócios (podem ter auxiliares e colaboradores)."),
        ("Faltou um requisito, vale a tributação integral (000001).",
         "Serviços de saúde têm regra própria, com redução de 60% (200029).")),
    "200056": _c(
        "condicao", "Só para o autônomo (pessoa física) das profissões do art. 127.", "art. 127, § 1º, I",
        ("O serviço está ligado à habilitação do profissional, fiscalizada por conselho.",)),
    "200028": _c(
        "condicao", "Só para os serviços de educação listados no Anexo II.", "art. 129 e Anexo II",
        ("A NBS do serviço está no Anexo II.",),
        ("Só o valor do serviço listado tem redução. Material, uniforme, alimentação e outras vendas da escola seguem a regra de cada uma.",
         "Curso ou treinamento fora do Anexo II é tributado integral (000001).")),
    "200025": _c(
        "restrita", "Só para faculdade que participa do Prouni.", "art. 308",
        ("A instituição privada de ensino superior está vinculada ao Prouni.",
         "A receita é de graduação ou de curso sequencial de formação específica.",
         "A alíquota zero da CBS é proporcional à ocupação das bolsas.")),
    "200029": _c(
        "condicao", "Só para os serviços de saúde listados no Anexo III.", "art. 130 e Anexo III",
        ("A NBS do serviço está no Anexo III.",),
        ("Procedimento que não está no Anexo III é tributado integral (000001).",)),
    "200016": _c(
        "restrita", "Só para ICT sem fins lucrativos e fundação de apoio credenciada.", "art. 156",
        ("Quem presta é Instituição Científica, Tecnológica e de Inovação sem fins lucrativos, com pesquisa ou desenvolvimento no "
         "objeto social, ou fundação de apoio credenciada.",
         "A instituição cumpre os requisitos da imunidade (art. 9º, III).",
         "Quem contrata é a administração pública ou um contribuinte do regime regular.")),
    "200037": _c(
        "condicao", "Só para serviço ambiental de conservação ou recuperação da vegetação nativa.", "art. 137, § 3º",
        ("O serviço segue as definições e os requisitos da legislação ambiental.",)),
    "200039": _c(
        "condicao", "Só para bens e serviços do Anexo X ligados a produção nacional.", "art. 139, §§ 1º a 3º, e Anexo X",
        ("O código do bem ou serviço está no Anexo X.",
         "É para espetáculo, show, desfile, evento acadêmico, feira, exposição, audiovisual, jornalismo ou obra de arte.",
         "Espetáculos, shows, desfiles e audiovisual: produção no Brasil, com maioria de autores ou artistas brasileiros."),
        ("Festa particular e evento social não estão na lista do art. 139.", "Obra de arte: só de artista brasileiro.")),
    "200040": _c(
        "restrita", "Só quando o cliente é a administração pública.", "art. 140",
        (_ADM, "O serviço é de páginas e redes sociais do órgão, relações com a imprensa ou relações públicas."),
        ("O mesmo serviço para empresa privada é tributado integral (000001).",)),
    "200041": _c(
        "condicao", "Só para educação desportiva na NBS 1.2205.12.00.", "art. 141, I",
        ("O serviço é classificado na NBS 1.2205.12.00.",)),
    "200042": _c(
        "restrita", "Só para associação ou clube esportivo filiado.", "art. 141, II",
        ("Quem presta é associação ou clube filiado ao órgão estadual ou federal que coordena o esporte.",)),
    "200043": _c(
        "restrita", "Só quando o cliente é a administração pública, para itens do Anexo XI.", "art. 142, I, e Anexo XI",
        (_ADM, "O bem ou serviço está no Anexo XI (soberania, segurança nacional, da informação e cibernética).")),
    "200044": _c(
        "restrita", "Segurança da informação e cibernética, com exigência sobre os sócios.",
        "art. 142, II (redação da LC 227/2026), e Anexo XI",
        ("O serviço está no Anexo XI.", "A empresa tem sócio brasileiro com no mínimo 20% do capital social."),
        ("Serviço comum de informática não entra: é tributado integral (000001).",)),
    "200048": _c(
        "regra", "Regra da hotelaria, dos parques de diversão e dos parques temáticos.", "arts. 277 a 283",
        atencao=("Quem se hospeda ou compra o ingresso não toma crédito.",
                 "Alimentação e bebida seguem a regra de bares e restaurantes.",
                 "Hospedagem em imóvel residencial mobiliado também entra aqui.")),
    "200047": _c(
        "condicao", "Só para alimentação e bebida não alcoólica preparada no estabelecimento.", "arts. 273 a 276",
        ("Quem vende é bar, restaurante ou lanchonete.",),
        ("Não vale para bebida alcoólica, produto comprado pronto e revendido, nem refeição para empresas sob contrato.",
         "Quem compra a refeição não toma crédito.")),
    "200051": _c(
        "condicao", "Só para a intermediação feita por agência de turismo.", "art. 289",
        ("O imposto incide sobre o valor da operação menos o que a agência repassa aos fornecedores, com documento do repasse.",),
        ("Comissões e incentivos pagos por terceiros entram na base.",)),
    "200021": _c(
        "restrita", "Só para transporte público de passageiros por trem ou barco, urbano, semiurbano ou metropolitano.",
        "arts. 284 e 285",
        ("O serviço é aberto a toda a população, com itinerário e preço fixados pelo poder público, sob autorização, permissão ou "
         "concessão.",),
        ("Nem quem presta nem quem compra o serviço toma crédito.",)),
    "200049": _c(
        "restrita", "Só para transporte público intermunicipal ou interestadual de passageiros.", "arts. 284 a 286",
        ("Há autorização, permissão ou concessão pública, com cobrança individual.",)),
    "400001": _c(
        "restrita", "Só para transporte público de passageiros urbano, semiurbano ou metropolitano.", "art. 157",
        ("Há autorização, permissão ou concessão pública.",
         "O itinerário e o preço são fixados pelo poder público, com cobrança individual."),
        ("Fretamento e transporte particular não entram.",)),
    "010002": _c(
        "regra", "Serviço financeiro tem alíquota própria e base de cálculo própria.",
        "arts. 182 a 233 (art. 233 na redação da LC 227/2026)",
        atencao=("Em 2027 e 2028, CBS e IBS somam 10,85%. Se o ISS incide sobre o serviço, a soma cai 2 pontos.",
                 "A base tem deduções diferentes para cada tipo de operação.")),
    "011001": _c("regra", "Regime específico dos planos de assistência funerária.", "arts. 234 a 242",
                 atencao=("A base de cálculo é própria, não o valor cheio da mensalidade.",)),
    "011002": _c("regra", "Regime específico dos planos de assistência à saúde.", "arts. 234 a 239",
                 atencao=("Vale para a operadora do plano. Consulta e procedimento usam a classificação da saúde (200029).",
                          "A base de cálculo é própria, não o valor cheio da mensalidade.")),
    "011003": _c("condicao", "Só para quem intermedeia planos de saúde (corretagem).", "art. 240",
                 ("O serviço é a intermediação de plano de assistência à saúde.",),
                 ("Optante do Simples que não escolheu o regime regular segue pelo Simples.",)),
    "011005": _c("regra", "Regime específico dos planos de saúde de animais domésticos.", "art. 243",
                 atencao=("Quem contrata o plano não toma crédito.",)),
    # Produtos
    "200003": _c("condicao", "Só para os alimentos da Cesta Básica Nacional (Anexo I).", "art. 125 e Anexo I",
                 ("O produto tem a descrição do Anexo I, não só o mesmo NCM.",),
                 ("Fora da descrição, o produto pode estar no Anexo VII (redução de 60%) ou ser tributado integral.",)),
    "200034": _c("condicao", "Só para alimento do Anexo VII destinado ao consumo humano.", "art. 135 e Anexo VII",
                 ("O produto tem a descrição do Anexo VII, não só o mesmo NCM.", "É destinado ao consumo humano.")),
    "200014": _c("condicao", "Só para hortícolas, frutas e ovos do Anexo XV.", "art. 148 e Anexo XV",
                 ("O produto está no Anexo XV. Pode estar cortado, ralado, descascado, higienizado, embalado, resfriado ou congelado.",)),
    "200035": _c("condicao", "Só para higiene pessoal e limpeza do Anexo VIII.", "art. 136 e Anexo VIII",
                 ("O produto tem a descrição do Anexo VIII, não só o mesmo NCM.",)),
    "200036": _c("condicao", "Só para produto agropecuário, pesqueiro, florestal ou extrativista vegetal in natura.",
                 "arts. 137, § 1º, e 164",
                 ("O produto está como sai da natureza, sem industrialização.",
                  "Não está em embalagem de apresentação. Secagem, limpeza, resfriamento ou embalagem só de transporte são aceitos."),
                 ("Produtor rural com receita anual abaixo de R$ 3,6 milhões não é contribuinte e usa outra classificação.",)),
    "200038": _c("condicao", "Só para insumo agropecuário ou aquícola do Anexo IX.", "art. 138, § 1º, e Anexo IX",
                 ("O produto ou serviço está no Anexo IX e é usado como insumo agropecuário ou aquícola.",
                  "Quando exigido, o insumo tem registro no Ministério da Agricultura."),
                 ("O mesmo NCM pode ter outro uso: para consumo humano ou industrial, esta redução não vale.",)),
    "515001": _c("restrita", "Insumo agropecuário do Anexo IX com o imposto adiado (diferimento).", "art. 138, §§ 1º a 9º, e Anexo IX",
                 ("O insumo está no Anexo IX e, quando exigido, tem registro no Ministério da Agricultura.",
                  "Quem vende é do regime regular.",
                  "Quem compra é do regime regular, ou é produtor rural não contribuinte que usa o insumo em produção vendida a quem "
                  "tem direito a crédito presumido."),
                 ("A venda seguinte fora do diferimento, isenta, com alíquota zero ou sem nota encerra o adiamento.",)),
    "200030": _c("condicao", "Só para dispositivo médico do Anexo IV regularizado na Anvisa.", "art. 131, § 1º, e Anexo IV",
                 ("O dispositivo está no Anexo IV.", "Está regularizado na Anvisa.")),
    "200004": _c("condicao", "Só para dispositivo médico do Anexo XII que atende à norma da Anvisa.", "art. 144, I e § 1º",
                 ("O dispositivo está no Anexo XII.", "Atende aos requisitos da Anvisa.")),
    "200005": _c("restrita", "Alíquota zero só para comprador público ou entidade de saúde com Cebas.", "art. 144, II e § 1º",
                 ("O dispositivo está no Anexo IV e atende à norma da Anvisa.", _CEBAS),
                 ("Para os outros compradores, a redução é de 60% (200030).",)),
    "200031": _c("condicao", "Só para dispositivo de acessibilidade do Anexo V, próprio para pessoa com deficiência.", "art. 132, § 1º",
                 ("O dispositivo está no Anexo V e atende à norma do órgão competente.",)),
    "200007": _c("condicao", "Só para dispositivo de acessibilidade do Anexo XIII, próprio para pessoa com deficiência.",
                 "art. 145, I e § 1º", ("O dispositivo está no Anexo XIII e atende à norma do órgão competente.",)),
    "200008": _c("restrita", "Alíquota zero só para comprador público ou entidade de saúde com Cebas.", "art. 145, II e § 1º",
                 ("O dispositivo está no Anexo V e atende à norma do órgão competente.", _CEBAS),
                 ("Para os outros compradores, a redução é de 60% (200031).",)),
    "200033": _c("condicao", "Só para nutrição enteral, parenteral e fórmulas especiais do Anexo VI.", "art. 133, § 1º, e Anexo VI",
                 ("O produto é composição para nutrição enteral ou parenteral, composição especial ou fórmula para erro inato do "
                  "metabolismo, listada no Anexo VI.",),
                 ("Alimento comum com o mesmo NCM não entra.",)),
    "200011": _c("restrita", "Nutrição especial do Anexo VI, só para comprador público ou entidade com Cebas.", "art. 146, § 2º",
                 ("O produto está no Anexo VI.", _CEBAS)),
    "200032": _c("condicao", "Medicamento com registro na Anvisa ou feito em farmácia de manipulação.", "art. 133, § 2º",
                 ("O medicamento tem registro na Anvisa ou é de manipulação.",
                  "No industrializado ou importado, a empresa firmou o compromisso de ajustamento com a União e o Comitê Gestor ou "
                  "cumpre a regra da CMED."),
                 ("Alguns medicamentos têm alíquota zero (200009): confira a lista oficial.",)),
    "200009": _c("restrita", "Alíquota zero só para medicamento das linhas do art. 146, na lista oficial.",
                 "art. 146, caput e § 3º (redação da LC 227/2026)",
                 ("O medicamento tem registro na Anvisa para doença rara ou negligenciada, oncologia, diabetes, HIV/aids e outras IST, "
                  "doença cardiovascular ou para o Farmácia Popular.",
                  "Ele consta da lista publicada pelo Ministério da Fazenda e pelo Comitê Gestor, revista a cada 120 dias."),
                 ("Fora da lista, a redução é de 60% (200032).",)),
    "200053": _c("condicao", "Alíquota zero para soro e vacina com registro na Anvisa.", "art. 146, § 1º, III",
                 ("O produto é classificado como soro ou vacina na regulamentação sanitária e tem registro na Anvisa.",)),
    "200013": _c("condicao", "Alíquota zero para absorvente, calcinha absorvente, tampão e coletor menstrual.", "art. 147",
                 ("O produto é de cuidado menstrual e atende à norma da Anvisa.",),
                 ("Fralda tem outra regra, mesmo com o mesmo NCM.",)),
    "200015": _c("restrita", "Alíquota zero só para taxista, pessoa com deficiência ou com autismo.", "art. 149",
                 ("O carro é de fabricação nacional, com no mínimo 4 portas.",
                  "Quem compra é taxista titular de autorização, ou pessoa com deficiência ou autismo nas condições do art. 149.",
                  "Para a pessoa com deficiência ou autismo, há limite de preço do carro e de valor do benefício.")),
    "410008": _c("regra", "Livro, jornal, periódico e o papel para imprimi-los são imunes: não pagam CBS nem IBS.", "art. 9º, IV",
                 ("O produto é livro, jornal ou periódico, ou papel destinado à impressão deles.",),
                 ("Caderno, agenda, calendário e impresso publicitário são tributados.",)),
}
_INFORMATIVO = {
    "nivel": "restrita", "resumo": "Não é a tributação do serviço: é um documento só informativo.", "exige": [
        "Use só quando a lei manda registrar a operação e o imposto é apurado em outro documento ou declaração."], "atencao": [],
}
ORDEM = {"regra": 0, "condicao": 1, "restrita": 2}


def de(codigo: str, c: dict) -> dict | None:
    """Condições da classificação. None só para a tributação integral, que vale sem requisito."""
    curto = (c["fundamentos"][0]["curto"] if c.get("fundamentos") else "") or ""
    base = f"{LEI}, {curto[0].lower()}{curto[1:]}" if curto.lower().startswith("art") else LEI
    t = CONDICOES.get(codigo) or (_INFORMATIVO if codigo.startswith("8200") else None)
    if t is None:
        if c["cst"] == "000" and not any((c.get("reducao") or {}).values()):
            return None
        t = {"nivel": "condicao", "resumo": "Só vale na situação descrita na lei: confirme antes de usar.", "atencao": [],
             "exige": [f"A operação se enquadra em {base}. Leia o artigo inteiro: prazos e requisitos podem estar nos parágrafos."]}
    return {"base": base, **t}


def ordem(classe: dict) -> tuple[int, str]:
    """Primeiro o que vale para a maioria; por último o que só alcança casos específicos."""
    cond = classe.get("condicoes")
    return (ORDEM[cond["nivel"]] if cond else 0, classe["codigo"])


# Benefícios que a tabela da Receita não liga a um NCM, porque dependem do produto e não só do código.
# (começo do NCM, classificação)
_IN_NATURA = ("0102 0103 0104 0105 0301 0302 0306 0307 0409 0601 0602 0603 0604 0701 0702 0703 0704 0705 0706 0707 0708 0709 "
              "0713 0714 0801 0802 0803 0804 0805 0806 0807 0808 0809 0810 0901 1001 1002 1003 1004 1005 1006 1007 1008 "
              "1201 1202 1204 1205 1206 1207 1209 1211 1212 4001 4401 4403 5201").split()
POR_REQUISITO = (
    *((p, c) for p in ("3003", "3004") for c in ("200032", "200009")),
    ("30021", "200053"), ("300241", "200053"),
    ("961900", "200013"),
    *((p, "410008") for p in ("4901", "4902", "4903", "4904")),
    ("8703", "200015"),
    *((p, "200036") for p in _IN_NATURA),
)


def por_requisito(ncm: str) -> list[str]:
    return [c for p, c in POR_REQUISITO if ncm.startswith(p)]
