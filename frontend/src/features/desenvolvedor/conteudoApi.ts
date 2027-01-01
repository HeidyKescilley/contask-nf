/**
 * Documentação da API pública do Contask NF: fonte única da página do desenvolvedor (/desenvolvedores e
 * Desenvolvedor > Documentação) e do arquivo entregue aos clientes.
 *
 * MANTENHA ATUALIZADA: toda mudança em backend/app/api/publica.py precisa aparecer aqui (campos, regras, exemplos)
 * e no HISTORICO. O teste backend/tests/test_api_publica.py::test_toda_rota_publica_esta_na_documentacao falha se
 * uma rota pública não estiver documentada (campo `rota`, no formato "MÉTODO /api/v1/caminho").
 */

export const VERSAO = "1.14";
export const ATUALIZADA_EM = "30/12/2026";
export const URL_BASE = "https://app.contasknf.com.br/api/v1";

export type Obrigatorio = "sim" | "não" | "condicional";

export interface CampoDoc {
  nome: string;
  tipo: string;
  obrigatorio?: Obrigatorio;
  descricao: string;
}

export interface Exemplo {
  titulo: string;
  linguagem: "json" | "bash" | "javascript" | "python" | "php" | "http" | "texto";
  codigo: string;
}

export interface EndpointDoc {
  id: string;
  /** "MÉTODO /api/v1/caminho" (o teste do backend procura exatamente isto) */
  rota: string;
  titulo: string;
  resumo: string;
  detalhes?: string[];
  campos?: { titulo: string; itens: CampoDoc[] }[];
  exemplos?: Exemplo[];
  respostas?: { status: string; quando: string }[];
}

export interface SecaoDoc {
  id: string;
  titulo: string;
  paragrafos?: string[];
  lista?: string[];
  tabela?: { colunas: string[]; linhas: string[][] };
  exemplos?: Exemplo[];
  campos?: { titulo: string; itens: CampoDoc[] }[];
}

// ---------------------------------------------------------------------------
// Introdução e conceitos
// ---------------------------------------------------------------------------

export const INTRODUCAO: SecaoDoc[] = [
  {
    id: "visao-geral",
    titulo: "Visão geral",
    paragrafos: [
      "A API do Contask NF permite que o seu sistema emita NFS-e (padrão nacional), consulte a situação das notas, baixe o PDF (DANFSe) e o XML, cancele e envie a nota por e-mail, sem abrir o Contask.",
      "A ideia é que o seu sistema mande o mínimo: os dados do tomador e o valor. O resto (empresa, serviço, códigos de tributação, descrição, texto fixo das informações complementares) vem do que foi configurado na plataforma, na área do desenvolvedor. Se precisar, cada chamada pode mudar qualquer um desses padrões.",
      "Para o escritório, a mesma chave lê tudo o que a plataforma capturou: as empresas (na contabilidade, todos os clientes), as NFS-e prestadas e tomadas, as NF-e de entrada, o resumo e o fechamento do mês, as buscas e a exportação em lote por período. Assim um sistema, uma planilha ou um agente de IA faz o trabalho do mês sem abrir a tela. A empresa pode ser indicada pelo CNPJ ou pelo número dela no escritório (o código do cliente, ex.: 1001).",
      "A nota é assinada com o certificado digital A1 da própria empresa (e-CNPJ), enviado na plataforma, ou, se a empresa deu procuração à contabilidade, com o certificado da contabilidade, o mesmo usado pelo emissor da plataforma. Ela é transmitida à Sefin Nacional (ou ao ISSNet, no caso das empresas do DF fora do Simples). O Contask cuida da numeração da DPS, dos leiautes e das regras de validação.",
    ],
    tabela: {
      colunas: ["Item", "Valor"],
      linhas: [
        ["URL base", URL_BASE],
        ["Formato", "JSON em UTF-8 (Content-Type: application/json)"],
        ["Autenticação", "Authorization: Bearer <sua chave>"],
        ["Datas", "aaaa-mm-dd (ex.: 2026-11-30). Data e hora: ISO 8601 em UTC (ex.: 2026-11-30T13:45:10Z)"],
        ["Valores", "Número com ponto decimal e até 2 casas (ex.: 1500.50)"],
        ["CNPJ e CPF", "Com ou sem pontuação: o Contask considera só os dígitos"],
      ],
    },
  },
  {
    id: "inicio-rapido",
    titulo: "Início rápido",
    lista: [
      "1. Na plataforma, abra Desenvolvedor > Certificado digital e envie o e-CNPJ A1 da empresa (arquivo .pfx ou .p12 e a senha). Se a empresa deu procuração à contabilidade e o certificado da contabilidade está cadastrado, este passo não é necessário.",
      "2. Em Desenvolvedor > Chaves de API, crie uma chave. Copie e guarde: ela aparece uma vez só.",
      "3. Em Desenvolvedor > Padrões da API, escolha o serviço padrão da empresa. Assim as chamadas não precisam informar códigos nem descrição.",
      "4. Teste a conexão com GET /conta e emita a primeira nota com POST /nfse, mandando só o tomador e o valor.",
      "5. Use uma chave de homologação enquanto integra: as notas vão para a produção restrita da Sefin e não têm valor fiscal.",
    ],
    exemplos: [
      {
        titulo: "Testar a conexão",
        linguagem: "bash",
        codigo: `curl ${URL_BASE}/conta \\
  -H "Authorization: Bearer cnf_test_SUA_CHAVE"`,
      },
      {
        titulo: "Emitir a primeira nota (com o serviço padrão configurado)",
        linguagem: "bash",
        codigo: `curl -X POST ${URL_BASE}/nfse \\
  -H "Authorization: Bearer cnf_test_SUA_CHAVE" \\
  -H "Content-Type: application/json" \\
  -d '{
    "referencia": "PEDIDO-1001",
    "valor": 1500.00,
    "tomador": { "documento": "11.444.777/0001-61", "email": "financeiro@cliente.com.br" }
  }'`,
      },
    ],
  },
  {
    id: "autenticacao",
    titulo: "Autenticação e chaves",
    paragrafos: [
      "Toda chamada leva a chave de API no cabeçalho Authorization, no formato Bearer. Também é aceito o cabeçalho X-API-Key. Nunca coloque a chave na URL.",
      "A chave é secreta: guarde no servidor (variável de ambiente ou cofre de segredos) e nunca no navegador ou em aplicativo. Chamadas feitas direto de um navegador, de outro site, são recusadas.",
      "Ao criar a chave você escolhe o ambiente e, se quiser, prende a chave a uma empresa. A chave aparece uma vez só, na criação; o Contask guarda apenas uma impressão dela (hash). Perdeu a chave? Revogue e crie outra. A chave revogada para de funcionar na hora.",
    ],
    tabela: {
      colunas: ["Tipo de chave", "Começa com", "Para que serve"],
      linhas: [
        ["Produção", "cnf_prod_", "Emite no ambiente escolhido para a empresa na plataforma (em geral, produção, com valor fiscal)."],
        ["Homologação", "cnf_test_", "Sempre na produção restrita da Sefin: notas sem valor fiscal, para testar a integração. Só enxerga as notas de homologação."],
        ["Presa a uma empresa", "(qualquer uma)", "Só emite e só enxerga as notas dessa empresa. As chamadas não precisam informar prestador_cnpj."],
      ],
    },
    exemplos: [
      {
        titulo: "Cabeçalhos de toda chamada",
        linguagem: "http",
        codigo: `Authorization: Bearer cnf_prod_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
Content-Type: application/json`,
      },
    ],
  },
  {
    id: "padroes",
    titulo: "Padrões configurados na plataforma",
    paragrafos: [
      "Tudo o que se repete em toda nota pode ficar configurado na plataforma (Desenvolvedor > Padrões da API). A regra é sempre a mesma: o que vier na requisição vale; o que não vier sai do padrão.",
      "Se a empresa presta um único serviço, marque \"Sempre usar este serviço nas chamadas da API\" e escolha o serviço: toda nota sai com a descrição e os códigos dele (código de tributação nacional, NBS, código municipal e IBS/CBS). A requisição pode mandar outro serviço (servico_id) ou outros códigos (servico) quando precisar.",
      "Se a empresa presta mais de um serviço (por exemplo, uma clínica com \"Exame e consulta\" e \"Procedimento cirúrgico\"), cadastre cada um no emissor com um nome curto. Seu sistema busca a lista em GET /servicos, mostra os nomes para a pessoa escolher e manda o id escolhido em servico_id. A descricao enviada vale só para aquela nota e substitui a do cadastro; os códigos do serviço (LC 116, NBS, código municipal, cIndOp e cClassTrib) continuam os do cadastro.",
    ],
    tabela: {
      colunas: ["Informação", "Se não vier na requisição"],
      linhas: [
        ["Empresa (prestador_cnpj)", "A empresa da chave, ou a única empresa emissora da conta. Com várias, é obrigatório."],
        ["Serviço (servico_id ou servico)", "O serviço padrão da empresa. Sem padrão, é obrigatório."],
        ["Descrição (descricao)", "A descrição do serviço usado. Se vier, vale só para a nota e não muda o cadastro nem os códigos."],
        ["Competência (competencia)", "A data de hoje (horário de Brasília)."],
        ["Dados do tomador", "Os do tomador já salvo com esse CPF/CNPJ; se for CNPJ novo, os da Receita Federal."],
        ["Local da prestação (municipio_prestacao)", "O município da empresa."],
        ["Informações complementares", "O texto fixo da empresa e, no Simples, o texto legal obrigatório entram sozinhos."],
        ["Envio por e-mail (enviar_email)", "A opção \"Enviar a nota ao tomador\" da empresa."],
      ],
    },
  },
  {
    id: "ambientes",
    titulo: "Ambientes: produção e homologação",
    lista: [
      "Produção: a nota tem valor fiscal. Com chave de produção, vale o ambiente escolhido para a empresa na plataforma (Emissor > Empresas emissoras > Ambiente de emissão).",
      "Homologação (produção restrita): a nota não tem valor fiscal. Use a chave de homologação (cnf_test_) para testar sem mexer na empresa.",
      "O campo ambiente de cada nota diz onde ela saiu: producao ou homologacao.",
      "Empresas do DF fora do Simples emitem pelo ISSNet, que não tem homologação: para elas só existe a chave de produção.",
      "A nota é assinada com o certificado A1 da própria empresa ou, por procuração, com o da contabilidade.",
      "Procuração só vale em produção: a homologação da Sefin não reconhece procurações (E0718). Para testar na homologação, envie o e-CNPJ da própria empresa.",
    ],
  },
  {
    id: "idempotencia",
    titulo: "Referência e chamadas repetidas (sem nota em dobro)",
    paragrafos: [
      "Mande sempre o campo referencia com um identificador do seu sistema (o número do pedido, da venda ou da fatura). Ele vale uma vez por empresa e é o que garante que uma chamada repetida nunca gere nota em dobro.",
    ],
    tabela: {
      colunas: ["Se já existe nota com a mesma referência e ela está…", "O que acontece"],
      linhas: [
        ["autorizada, cancelada ou enviando", "Nada é emitido. A resposta traz a nota existente (HTTP 200) e o cabeçalho Idempotent-Replayed: true. Os dados da nova chamada são ignorados."],
        ["rejeitada", "A nota é corrigida com os dados da nova chamada e reenviada com o mesmo número de DPS."],
        ["pendente", "O Contask confere na Sefin se a nota foi gerada. Se foi, conclui; se não foi, reenvia com o mesmo número. Nunca sai nota em dobro."],
      ],
    },
    lista: [
      "Sem referencia, cada chamada é uma nota nova. Se a conexão cair no meio, consulte GET /nfse antes de chamar de novo.",
      "Caracteres aceitos na referência: letras, números e . _ : / - (até 60).",
    ],
  },
  {
    id: "situacoes",
    titulo: "Situações da nota e respostas da emissão",
    tabela: {
      colunas: ["situacao", "HTTP no POST /nfse", "Significado e o que fazer"],
      linhas: [
        ["autorizada", "201", "Nota gerada. chave_acesso, numero_nfse, PDF e XML disponíveis."],
        ["pendente", "202", "A Sefin não respondeu (falha de rede ou instabilidade). Repita a mesma chamada, com a mesma referencia, em alguns minutos."],
        ["enviando", "202", "Transmissão em andamento. Consulte GET /nfse/{id} em seguida."],
        ["rejeitada", "422", "A Sefin recusou. O corpo traz detail (motivo) e nota (com erros). Corrija e repita com a mesma referencia: sai com o mesmo número."],
        ["cancelada", "-", "Cancelada pelo Contask ou fora dele (consultada nos eventos oficiais)."],
      ],
    },
  },
  {
    id: "erros",
    titulo: "Erros",
    paragrafos: [
      "Todo erro responde em JSON com o campo detail, uma mensagem em português pensada para ser mostrada ao usuário do seu sistema. A rejeição da Sefin traz também a nota, com os códigos oficiais em erros.",
    ],
    tabela: {
      colunas: ["HTTP", "Quando"],
      linhas: [
        ["400", "Requisição malformada (JSON inválido) ou endereço não permitido."],
        ["401", "Chave ausente, inválida ou revogada."],
        ["402", "Recurso fora do teste grátis (XML, e-mail, mais de uma emissão)."],
        ["403", "Conta suspensa ou com o teste vencido, chave presa a outra empresa, ou chamada vinda de um navegador."],
        ["404", "Nota, empresa ou serviço não encontrado (ou de outra conta)."],
        ["409", "A ação não cabe na situação atual (ex.: empresa sem o certificado A1 próprio, cancelar nota não autorizada, PDF antes da autorização)."],
        ["422", "Dados inválidos ou faltando (detail diz qual campo) ou nota rejeitada pela Sefin."],
        ["429", "Limite de chamadas por minuto. Espere os segundos do cabeçalho Retry-After."],
        ["502", "A Sefin ou o servidor de e-mail falhou. Confira a nota antes de tentar de novo."],
        ["503", "Serviço temporariamente indisponível (ex.: e-mail do sistema fora do ar)."],
      ],
    },
    exemplos: [
      {
        titulo: "Exemplo de erro",
        linguagem: "json",
        codigo: `{
  "detail": "Dados inválidos ou ausentes: tomador.documento."
}`,
      },
    ],
  },
];

// ---------------------------------------------------------------------------
// Objeto nota (resposta)
// ---------------------------------------------------------------------------

export const EXEMPLO_NOTA = `{
  "id": 1842,
  "referencia": "PEDIDO-1001",
  "situacao": "autorizada",
  "ambiente": "producao",
  "prestador": { "cnpj": "12345678000190", "razao_social": "SUA EMPRESA LTDA" },
  "numero_nfse": "315",
  "chave_acesso": "53001082212345678000190000000000031525112345678901",
  "dps": { "serie": "1", "numero": 412 },
  "competencia": "2026-11-30",
  "data_emissao": "2026-11-30T13:45:10Z",
  "criado_em": "2026-11-30T13:45:08Z",
  "valores": {
    "servico": 1500.0, "desconto": 0.0, "iss": 30.0, "aliquota_iss": 2.0, "iss_retido": false, "liquido": 1500.0,
    "retencoes": { "pis": 0.0, "cofins": 0.0, "csll": 0.0, "irrf": 0.0, "inss": 0.0 }
  },
  "tomador": { "documento": "11444777000161", "nome": "CLIENTE EXEMPLO LTDA", "email": "financeiro@cliente.com.br" },
  "servico": { "id": 7, "nome": "Honorários contábeis", "descricao": "Honorários contábeis referentes a novembro de 2026",
               "ctribnac": "171901", "cnbs": "113022100", "ctribmun": null, "cindop": null, "cclasstrib": null },
  "obra": null, "evento": null, "imovel": null, "operacao": null, "materiais": null, "tributacao_iss": "1", "tipo_imunidade": null,
  "mensagem": null,
  "erros": [],
  "cancelamento": null,
  "substitui": null,
  "substituida_por": null,
  "email": { "situacao": "enviado", "para": "financeiro@cliente.com.br", "erro": null, "em": "2026-11-30T13:45:12Z" },
  "links": {
    "nota": "/api/v1/nfse/1842",
    "pdf": "/api/v1/nfse/1842/pdf",
    "xml": "/api/v1/nfse/1842/xml"
  }
}`;

export const CAMPOS_NOTA: CampoDoc[] = [
  { nome: "id", tipo: "inteiro", descricao: "Identificador da nota no Contask. Use nas outras rotas (/nfse/{id})." },
  { nome: "referencia", tipo: "texto | null", descricao: "A referência enviada pelo seu sistema." },
  { nome: "situacao", tipo: "texto", descricao: "enviando, autorizada, rejeitada, pendente ou cancelada." },
  { nome: "ambiente", tipo: "texto", descricao: "producao (com valor fiscal) ou homologacao (sem valor fiscal)." },
  { nome: "prestador", tipo: "objeto", descricao: "cnpj e razao_social da empresa que emitiu." },
  { nome: "numero_nfse", tipo: "texto | null", descricao: "Número da NFS-e dado pela Sefin (depois da autorização)." },
  { nome: "chave_acesso", tipo: "texto | null", descricao: "Chave de acesso de 50 dígitos (depois da autorização)." },
  { nome: "dps", tipo: "objeto", descricao: "serie e numero da DPS (declaração enviada à Sefin)." },
  { nome: "competencia", tipo: "data", descricao: "Competência da nota." },
  { nome: "data_emissao", tipo: "data e hora | null", descricao: "Momento da autorização, em UTC." },
  { nome: "valores", tipo: "objeto", descricao: "servico, desconto, iss, aliquota_iss, iss_retido, liquido e retencoes (pis, cofins, csll, irrf, inss)." },
  { nome: "tomador", tipo: "objeto | null", descricao: "documento, nome e email do tomador usados na nota." },
  { nome: "servico", tipo: "objeto", descricao: "id e nome do serviço cadastrado usado (null com códigos avulsos), descricao que saiu na nota, ctribnac, cnbs, ctribmun, cindop e cclasstrib." },
  { nome: "mensagem", tipo: "texto | null", descricao: "Observação do Contask ou da Sefin (ex.: motivo da pendência)." },
  { nome: "erros", tipo: "lista", descricao: "Erros da Sefin na rejeição: codigo (ex.: E0160), descricao e complemento." },
  { nome: "cancelamento", tipo: "objeto | null", descricao: "em (data e hora) e justificativa, quando cancelada (inclusive quando foi substituída)." },
  { nome: "substitui", tipo: "objeto | null", descricao: "Na nota substituta: chave_acesso, motivo e justificativa da substituição, e nota_id da original (null quando a original foi emitida fora do Contask)." },
  { nome: "substituida_por", tipo: "objeto | null", descricao: "Na nota original, depois que a substituta é autorizada: nota_id, numero_nfse e chave_acesso da substituta. A original fica com situacao cancelada." },
  { nome: "email", tipo: "objeto | null", descricao: "Último envio da nota por e-mail: situacao (enviado, erro ou pendente), para, erro e em." },
  { nome: "links", tipo: "objeto", descricao: "Caminhos da nota, do PDF e do XML (pdf e xml são null até a autorização)." },
];

// ---------------------------------------------------------------------------
// Rotas
// ---------------------------------------------------------------------------

const TOMADOR: CampoDoc[] = [
  { nome: "tomador.documento", tipo: "texto", obrigatorio: "condicional", descricao: "CPF ou CNPJ. Obrigatório para tomador no Brasil. Se o tomador já foi usado antes, basta o documento: nome, endereço e e-mail vêm do cadastro. CNPJ novo sem nome: os dados vêm da Receita Federal." },
  { nome: "tomador.nome", tipo: "texto", obrigatorio: "condicional", descricao: "Nome ou razão social. Obrigatório para CPF ainda não cadastrado e para tomador no exterior." },
  { nome: "tomador.email", tipo: "texto", descricao: "E-mail do tomador (usado no envio automático da nota)." },
  { nome: "tomador.telefone", tipo: "texto", descricao: "DDD e número." },
  { nome: "tomador.inscricao_municipal", tipo: "texto", descricao: "Inscrição municipal do tomador, se houver." },
  { nome: "tomador.endereco", tipo: "objeto", descricao: "Endereço completo ou nenhum: cep, codigo_municipio (IBGE, 7 dígitos), logradouro, numero, complemento e bairro. Se vier, substitui o endereço salvo." },
  { nome: "tomador.pais", tipo: "texto", descricao: "Tomador no exterior: código ISO de 2 letras (ex.: US). Vazio = Brasil." },
  { nome: "tomador.nif", tipo: "texto", descricao: "Tomador no exterior: número de identificação fiscal no país dele." },
  { nome: "tomador.motivo_sem_nif", tipo: "texto", descricao: "Tomador no exterior sem NIF: 1 (dispensado) ou 2 (não exigido)." },
  { nome: "tomador.endereco (exterior)", tipo: "objeto", descricao: "codigo_postal, cidade, estado_provincia, logradouro, numero, bairro e complemento (todos obrigatórios, menos complemento)." },
];

export const ENDPOINTS: EndpointDoc[] = [
  {
    id: "conta",
    rota: "GET /api/v1/conta",
    titulo: "Consultar a conta e a chave",
    resumo: "Mostra a conta, a chave usada e as empresas que ela pode emitir, com o certificado, os padrões configurados e o que falta para emitir (pronta e pendencias). Use para testar a conexão.",
    exemplos: [
      {
        titulo: "Resposta (200)",
        linguagem: "json",
        codigo: `{
  "conta": { "nome": "Sua Empresa", "tipo": "empresa" },
  "chave": { "nome": "Sistema de vendas", "prefixo": "cnf_prod_Ab3x", "ambiente": "producao", "empresa_cnpj": null },
  "empresas": [
    {
      "cnpj": "12345678000190",
      "razao_social": "SUA EMPRESA LTDA",
      "nome_fantasia": "Sua Empresa",
      "ambiente": "producao",
      "pronta": true,
      "pendencias": [],
      "certificado": { "titular": "SUA EMPRESA LTDA", "validade": "2027-08-15T23:59:59Z", "situacao": "ok", "procuracao": false },
      "padroes": {
        "servico": { "id": 7, "nome": "Honorários contábeis", "descricao": "Honorários contábeis", "ctribnac": "171901",
                     "cnbs": "113022100", "ctribmun": null, "cindop": null, "cclasstrib": null, "padrao": true },
        "enviar_email": true
      }
    }
  ]
}`,
      },
    ],
    respostas: [{ status: "200", quando: "Chave válida." }, { status: "401", quando: "Chave ausente, inválida ou revogada." }],
  },
  {
    id: "servicos",
    rota: "GET /api/v1/servicos",
    titulo: "Listar os serviços cadastrados",
    resumo: "Serviços ativos da empresa, para o seu sistema mostrar as opções e a pessoa escolher qual usar na nota. Cada serviço traz o nome (o curto, cadastrado no emissor, ou o começo da descrição), a descrição e os códigos. Na emissão, mande o id escolhido em servico_id.",
    detalhes: [
      "A empresa é a da chave, a única emissora da conta ou a informada em prestador_cnpj (com várias empresas emissoras, é obrigatório).",
      "O campo padrao indica o serviço padrão da API (usado quando a emissão não manda servico_id).",
      "Guarde o id no seu sistema: ele não muda quando o nome, a descrição ou os códigos são editados na plataforma. Um serviço desativado sai da lista e deixa de ser aceito na emissão (404).",
    ],
    campos: [
      {
        titulo: "Parâmetros (query)",
        itens: [
          { nome: "prestador_cnpj", tipo: "texto", obrigatorio: "condicional", descricao: "CNPJ da empresa. Só é obrigatório quando a conta tem mais de uma empresa emissora e a chave não está presa a uma empresa." },
        ],
      },
      {
        titulo: "Cada serviço da lista",
        itens: [
          { nome: "id", tipo: "inteiro", descricao: "Identificador do serviço. Use em servico_id na emissão." },
          { nome: "nome", tipo: "texto", descricao: "Nome para mostrar na lista (ex.: Exame e consulta). Sem nome cadastrado, o começo da descrição." },
          { nome: "descricao", tipo: "texto", descricao: "Descrição cadastrada: vai na nota quando a emissão não manda descricao." },
          { nome: "ctribnac, cnbs, ctribmun", tipo: "texto", descricao: "Código de tributação nacional (LC 116), NBS e código municipal." },
          { nome: "cindop, cclasstrib", tipo: "texto | null", descricao: "Indicador da operação e classificação tributária do IBS/CBS." },
          { nome: "padrao", tipo: "booleano", descricao: "true no serviço padrão da API." },
        ],
      },
    ],
    exemplos: [
      {
        titulo: "Requisição",
        linguagem: "http",
        codigo: `GET /api/v1/servicos?prestador_cnpj=12345678000190
Authorization: Bearer cnf_prod_...`,
      },
      {
        titulo: "Resposta (200): uma clínica com dois serviços",
        linguagem: "json",
        codigo: `[
  { "id": 12, "nome": "Exame e consulta", "descricao": "Consulta médica e exames complementares",
    "ctribnac": "040101", "cnbs": "123012200", "ctribmun": null, "cindop": "030101", "cclasstrib": "200029", "padrao": true },
  { "id": 13, "nome": "Procedimento cirúrgico", "descricao": "Procedimento cirúrgico ambulatorial",
    "ctribnac": "040301", "cnbs": "123011100", "ctribmun": null, "cindop": "030101", "cclasstrib": "200029", "padrao": false }
]`,
      },
    ],
    respostas: [{ status: "200", quando: "Lista (pode ser vazia)." }, { status: "403 / 404", quando: "Empresa de outra chave ou fora da conta." }, { status: "422", quando: "Conta com várias empresas emissoras e sem prestador_cnpj." }],
  },
  {
    id: "servicos-empresa",
    rota: "GET /api/v1/empresas/{cnpj}/servicos",
    titulo: "Listar os serviços de uma empresa pelo CNPJ",
    resumo: "A mesma lista de GET /servicos, com o CNPJ no caminho. Útil quando a conta tem várias empresas emissoras.",
    respostas: [{ status: "200", quando: "Lista (pode ser vazia)." }, { status: "403 / 404", quando: "Empresa de outra chave ou fora da conta." }],
  },
  {
    id: "emitir",
    rota: "POST /api/v1/nfse",
    titulo: "Emitir uma NFS-e",
    resumo: "Monta, assina e transmite a nota. A resposta já traz o resultado da Sefin (em geral, em poucos segundos).",
    detalhes: [
      "Mínimo necessário, com o serviço padrão configurado: valor e tomador (documento; e o nome quando for CPF novo).",
      "Mande referencia em toda chamada: é o que garante que uma repetição não gere nota em dobro (veja Referência e chamadas repetidas).",
      "Os valores de ISS são calculados pela Sefin. Empresa do Simples com ISS retido precisa informar aliquota_iss.",
      "Nota substituta: mande a nota corrigida inteira, com o campo substituicao apontando a nota errada. Quando a substituta é autorizada, a Sefin cancela a original sozinha (não chame o cancelamento) e as duas ficam ligadas em substitui e substituida_por. Veja o exemplo Nota substituta.",
    ],
    campos: [
      {
        titulo: "Corpo da requisição",
        itens: [
          { nome: "referencia", tipo: "texto (até 60)", obrigatorio: "não", descricao: "Identificador no seu sistema (pedido, venda, fatura). Recomendado em toda chamada." },
          { nome: "valor", tipo: "número", obrigatorio: "sim", descricao: "Valor do serviço, maior que zero, até 2 casas decimais." },
          { nome: "tomador", tipo: "objeto", obrigatorio: "condicional", descricao: "Quem contratou o serviço (campos abaixo). Recomendado: sem ele, a nota sai sem tomador identificado, o que nem todo município aceita." },
          { nome: "prestador_cnpj", tipo: "texto", obrigatorio: "condicional", descricao: "CNPJ da empresa que emite. Só é obrigatório quando a conta tem mais de uma empresa emissora e a chave não está presa a uma empresa." },
          { nome: "servico_id", tipo: "inteiro", obrigatorio: "não", descricao: "Serviço cadastrado escolhido (o id de GET /servicos). A nota sai com os códigos dele: LC 116, NBS, código municipal, cIndOp e cClassTrib. Sem ele, vale o serviço padrão. Serviço de outra empresa ou desativado: 404." },
          { nome: "servico", tipo: "objeto", obrigatorio: "não", descricao: "Códigos avulsos, no lugar de um serviço cadastrado: ctribnac (código de tributação nacional, 6 dígitos), cnbs (NBS, 9 dígitos), ctribmun (código municipal; em São Paulo fora do Simples, o código de serviço da Prefeitura, 5 dígitos), cindop e cclasstrib (IBS/CBS, opcionais). Com servico, informe também descricao." },
          { nome: "descricao", tipo: "texto (até 2.000)", obrigatorio: "não", descricao: "Discriminação do serviço nesta nota. Com servico_id (ou o padrão), substitui a descrição do cadastro só nesta nota e mantém todos os códigos do serviço; o cadastro não muda. Sem ela, vai a descrição cadastrada. Obrigatória com servico (códigos avulsos)." },
          { nome: "competencia", tipo: "data", obrigatorio: "não", descricao: "Competência (aaaa-mm-dd). Padrão: hoje." },
          { nome: "desconto", tipo: "número", obrigatorio: "não", descricao: "Desconto incondicionado. Padrão: 0." },
          { nome: "iss_retido", tipo: "booleano", obrigatorio: "não", descricao: "true quando o tomador retém o ISS. Padrão: false." },
          { nome: "aliquota_iss", tipo: "número (até 5)", obrigatorio: "condicional", descricao: "Alíquota do ISS em %. Obrigatória para empresa do Simples com ISS retido." },
          { nome: "retencoes", tipo: "objeto", obrigatorio: "não", descricao: "Valores retidos em reais: pis, cofins, csll, irrf e inss. Padrão: 0." },
          { nome: "municipio_prestacao", tipo: "texto", obrigatorio: "não", descricao: "Código IBGE (7 dígitos) do local da prestação. Padrão: o município da empresa." },
          { nome: "informacoes_complementares", tipo: "texto (até 2.000)", obrigatorio: "não", descricao: "Texto livre. O texto fixo da empresa e o texto legal do Simples entram sozinhos." },
          { nome: "comercio_exterior", tipo: "objeto", obrigatorio: "condicional", descricao: "Obrigatório com tomador no exterior: moeda (código do Banco Central, ex.: 220 = dólar), valor_moeda e, se precisar, modo, vinculo, mec_prestador, mec_tomador, mov_temp_bens, mdic e exportacao (true quando o resultado do serviço se verifica no exterior)." },
          { nome: "obra", tipo: "objeto", obrigatorio: "condicional", descricao: "Obrigatório nos serviços de construção civil (07.02.01, 07.02.02, 07.04.01, 07.05.01, 07.05.02, 07.06.01, 07.06.02, 07.07.01, 07.08.01, 07.17.01, 07.19.01, 14.14.03 e 14.14.04; E0370). Informe um: cno (Cadastro Nacional de Obras), cib (Cadastro Imobiliário Brasileiro, 8 caracteres) ou endereco. Opcional: inscricao_imobiliaria. No ISSNet do DF, sempre o endereco." },
          { nome: "evento", tipo: "objeto", obrigatorio: "condicional", descricao: "Obrigatório no item 12 (diversões, lazer, entretenimento) e no subitem 17.10 (feiras, exposições, congressos; E0390): nome, inicio e fim (aaaa-mm-dd) e endereco, ou identificacao (código dado pelo município)." },
          { nome: "imovel", tipo: "objeto", obrigatorio: "condicional", descricao: "Obrigatório quando o cIndOp do serviço é de operação com imóvel (020101, 020201, 020202, 020301 ou 020401) e a nota leva o IBS/CBS (empresa fora do Simples, ou ISSNet do DF), exceto nos códigos de obra (E0932): cib ou endereco; opcionais inscricao_imobiliaria e cod_municipio (padrão: o do endereço ou o local da prestação)." },
          { nome: "materiais", tipo: "objeto", obrigatorio: "não", descricao: "Só nos itens 7.02 e 7.05 (construção civil, LC 116, art. 7º, § 2º, I): materiais fornecidos pelo prestador, que saem da base do ISS. O valor da nota, o líquido e as retenções federais não mudam. Informe valor (total em R$) ou documentos (lista, até 100; o valor passa a ser a soma de valor_usado). Cada documento: tipo (nfe, nfse ou outro), chave (44 dígitos na NF-e, 50 na NFS-e) ou, no tipo outro, numero e descricao; data (AAAA-MM-DD); valor_total (opcional; vazio: igual ao usado); valor_usado; fornecedor_documento e fornecedor_nome (opcionais). Vai na DPS como dedução do tipo 2 - Materiais (vDedRed, ou vAjusteBC no leiaute novo). Nos outros códigos é ignorado. MEI não informa. Cada município decide se aceita e se exige os documentos." },
          { nome: "operacao", tipo: "objeto", obrigatorio: "condicional", descricao: "Tipo da operação do IBS/CBS. Obrigatório nos serviços 10.05, 15.09, 17.12 e 25.05 e em venda para órgão público, autarquia ou fundação pública (E0903), quando a nota leva o IBS/CBS (empresa fora do Simples, ou ISSNet do DF); nos demais casos é ignorado. tipo: 1 serviço prestado agora e pagamento depois, 2 pagamento recebido agora de serviço já prestado, 3 serviço prestado agora com pagamento já recebido, 4 pagamento recebido agora e serviço depois, 5 serviço e pagamento no mesmo momento. ente_governamental (só em compra de governo, com o tomador com CNPJ): 1 União, 2 Estado, 3 Distrito Federal, 4 Município. notas_referenciadas: lista de 1 a 99 chaves (50 dígitos) das NFS-e anteriores, obrigatória nos tipos 2 e 3 (E0905) e proibida nos demais (E0906)." },
          { nome: "tributacao_iss", tipo: "texto", obrigatorio: "não", descricao: "Tributação do ISSQN (tribISSQN): 1 operação tributável, 2 imunidade, 3 exportação de serviço (tomador no exterior), 4 não incidência. Padrão: 4 nos serviços 99.xx.xx (E0532), 3 com exportação marcada em comercio_exterior e 1 nos demais. Use 4 quando o município não cobra ISS do serviço (E0540). Com 2, 3 ou 4 não há ISS retido nem alíquota." },
          { nome: "tipo_imunidade", tipo: "texto", obrigatorio: "condicional", descricao: "Obrigatório só com tributacao_iss 2 (E0592): 0 não informado, 1 patrimônio, renda ou serviços dos entes públicos, 2 templos, 3 partidos, sindicatos, educação e assistência social sem fins lucrativos, 4 livros e jornais, 5 fonogramas musicais brasileiros." },
          { nome: "obra/evento/imovel.endereco", tipo: "objeto", obrigatorio: "condicional", descricao: "cep, logradouro, numero e bairro obrigatórios; complemento e cod_municipio (IBGE) opcionais. Na obra e no evento, o CEP tem de ser do município do local da prestação (E0380/E0398): sem municipio_prestacao, vale o cod_municipio do endereço." },
          { nome: "enviar_email", tipo: "booleano", obrigatorio: "não", descricao: "Envia o PDF e o XML por e-mail assim que a nota for autorizada. Padrão: a opção configurada na empresa." },
          { nome: "email_para", tipo: "texto ou lista", obrigatorio: "não", descricao: "Até 5 e-mails. Padrão: o e-mail do tomador. Informar email_para já liga o envio. Com enviar_email: true e sem destino, a nota não é emitida (422)." },
          { nome: "substituicao", tipo: "objeto", obrigatorio: "não", descricao: "A nota sai como substituta de outra (campos abaixo). Pela Sefin Nacional e pelo ISSNet do DF; na Prefeitura de São Paulo, cancele e emita outra." },
        ],
      },
      { titulo: "Campos do tomador", itens: TOMADOR },
      {
        titulo: "Campos da substituicao",
        itens: [
          { nome: "nota_id", tipo: "inteiro", obrigatorio: "condicional", descricao: "id da nota a substituir, como a API devolveu na emissão (vale também para nota emitida na plataforma). Informe nota_id ou chave_acesso." },
          { nome: "chave_acesso", tipo: "texto (50 dígitos)", obrigatorio: "condicional", descricao: "Chave de acesso da nota a substituir. Serve também para nota emitida fora do Contask, desde que ela já tenha chegado pelo Portal Nacional entre as prestadas da empresa." },
          { nome: "motivo", tipo: "texto", obrigatorio: "sim", descricao: "01 desenquadramento do Simples Nacional, 02 enquadramento no Simples Nacional, 03 inclusão retroativa de imunidade ou isenção, 04 exclusão retroativa de imunidade ou isenção, 05 rejeição pelo tomador ou intermediário, 99 outros (erro de preenchimento, tomador, valor, descrição). Aceita também número (99)." },
          { nome: "justificativa", tipo: "texto", obrigatorio: "sim", descricao: "De 15 a 255 caracteres. Vai na nota substituta e no cancelamento da original." },
        ],
      },
    ],
    exemplos: [
      {
        titulo: "Mínimo (serviço padrão configurado na plataforma)",
        linguagem: "json",
        codigo: `{
  "referencia": "PEDIDO-1001",
  "valor": 1500.00,
  "tomador": { "documento": "11444777000161" }
}`,
      },
      {
        titulo: "Escolhendo um dos serviços cadastrados, com a descrição desta nota",
        linguagem: "json",
        codigo: `{
  "referencia": "ATEND-55120",
  "servico_id": 13,
  "descricao": "Procedimento cirúrgico ambulatorial: exérese de lesão de pele, em 10/12/2026",
  "valor": 1800.00,
  "tomador": { "documento": "123.456.789-09", "nome": "Maria da Silva" }
}`,
      },
      {
        titulo: "Completo (tudo informado na requisição)",
        linguagem: "json",
        codigo: `{
  "referencia": "FATURA-2026-0042",
  "prestador_cnpj": "12.345.678/0001-90",
  "servico": { "ctribnac": "171901", "cnbs": "113022100" },
  "descricao": "Honorários contábeis referentes a novembro de 2026",
  "competencia": "2026-11-30",
  "valor": 2500.00,
  "desconto": 0,
  "iss_retido": false,
  "retencoes": { "irrf": 37.50 },
  "tomador": {
    "documento": "123.456.789-09",
    "nome": "Maria da Silva",
    "email": "maria@exemplo.com.br",
    "telefone": "61999998888",
    "endereco": {
      "cep": "70040010", "codigo_municipio": "5300108", "logradouro": "SBS Quadra 2",
      "numero": "10", "complemento": "Sala 301", "bairro": "Asa Sul"
    }
  },
  "informacoes_complementares": "Pagamento via PIX.",
  "enviar_email": true
}`,
      },
      {
        titulo: "Serviço de obra (campo exigido pelo código)",
        linguagem: "json",
        codigo: `{
  "referencia": "OBRA-0007",
  "servico": { "ctribnac": "070201", "cnbs": "101011100", "cindop": "020201", "cclasstrib": "200046" },
  "valor": 18000.00,
  "tomador": { "documento": "11444777000161" },
  "obra": {
    "cno": "512345678901",
    "inscricao_imobiliaria": "0012345"
  },
  "materiais": {
    "documentos": [
      { "tipo": "nfe", "chave": "53261212345678000199550010000012341000012345", "data": "2026-12-01",
        "valor_total": 7200.00, "valor_usado": 6500.00,
        "fornecedor_documento": "12345678000199", "fornecedor_nome": "Casa do Construtor Ltda" }
    ]
  }
}`,
      },
      {
        titulo: "Serviço de evento (item 12 ou 17.10)",
        linguagem: "json",
        codigo: `{
  "referencia": "FEIRA-2026",
  "servico": { "ctribnac": "171001", "cnbs": "118066100" },
  "valor": 9500.00,
  "tomador": { "documento": "11444777000161" },
  "evento": {
    "nome": "Feira do Livro de Brasília",
    "inicio": "2026-11-01", "fim": "2026-11-05",
    "endereco": { "cep": "70040010", "logradouro": "SBS Quadra 2", "numero": "10", "bairro": "Asa Sul" }
  }
}`,
      },
      {
        titulo: "Nota substituta (corrige a nota 1842)",
        linguagem: "json",
        codigo: `{
  "referencia": "PEDIDO-1001-CORRIGIDA",
  "valor": 1650.00,
  "tomador": { "documento": "11444777000161" },
  "descricao": "Consultoria tributária - novembro/2026 (valor corrigido)",
  "substituicao": {
    "nota_id": 1842,
    "motivo": "99",
    "justificativa": "Valor do servico informado errado na nota original"
  }
}`,
      },
      {
        titulo: "Resposta (201: autorizada)",
        linguagem: "json",
        codigo: EXEMPLO_NOTA,
      },
      {
        titulo: "Resposta (422: rejeitada pela Sefin)",
        linguagem: "json",
        codigo: `{
  "detail": "A nota foi rejeitada: E0160: Simples divergente.",
  "nota": {
    "id": 1843, "referencia": "PEDIDO-1002", "situacao": "rejeitada",
    "erros": [ { "codigo": "E0160", "descricao": "Simples divergente.", "complemento": null } ],
    "...": "demais campos do objeto nota"
  }
}`,
      },
    ],
    respostas: [
      { status: "201", quando: "Nota autorizada." },
      { status: "202", quando: "Pendente ou enviando: consulte depois ou repita com a mesma referencia." },
      { status: "200", quando: "Já existia nota com essa referencia (nada foi emitido). Cabeçalho Idempotent-Replayed: true." },
      { status: "422", quando: "Dados inválidos (nada foi transmitido) ou nota rejeitada pela Sefin (corpo com detail e nota)." },
      { status: "402", quando: "Teste grátis: a emissão do teste já foi usada." },
      { status: "409", quando: "Empresa sem certificado (nem próprio nem da contabilidade por procuração), ou sem condição de emitir naquele ambiente (ex.: ISSNet com chave de homologação)." },
      { status: "404 / 409", quando: "Substituição: nota a substituir não encontrada nesta empresa (404); não autorizada, de outro ambiente, já com substituta em andamento ou autorizada, ou empresa da Prefeitura de São Paulo (409)." },
      { status: "422", quando: "Empresa por procuração com chave de homologação: a produção restrita da Sefin recusa procuração (E0718). Nada é transmitido." },
    ],
  },
  {
    id: "listar",
    rota: "GET /api/v1/nfse",
    titulo: "Listar notas",
    resumo: "Notas da conta (ou da empresa da chave), das mais novas para as mais antigas, em páginas. A chave de homologação só lista as notas de homologação.",
    campos: [
      {
        titulo: "Parâmetros (query string)",
        itens: [
          { nome: "referencia", tipo: "texto", descricao: "Só a nota com essa referência." },
          { nome: "situacao", tipo: "texto", descricao: "autorizada, rejeitada, pendente, enviando ou cancelada." },
          { nome: "prestador_cnpj", tipo: "texto", descricao: "Só as notas dessa empresa." },
          { nome: "desde / ate", tipo: "data", descricao: "Período pela data de criação (aaaa-mm-dd, horário de Brasília)." },
          { nome: "pagina", tipo: "inteiro", descricao: "Página, começando em 1. Padrão: 1." },
          { nome: "por_pagina", tipo: "inteiro", descricao: "Itens por página, até 100. Padrão: 50." },
        ],
      },
    ],
    exemplos: [
      {
        titulo: "Requisição",
        linguagem: "bash",
        codigo: `curl "${URL_BASE}/nfse?referencia=PEDIDO-1001" \\
  -H "Authorization: Bearer cnf_prod_SUA_CHAVE"`,
      },
      {
        titulo: "Resposta (200)",
        linguagem: "json",
        codigo: `{
  "dados": [ { "id": 1842, "referencia": "PEDIDO-1001", "situacao": "autorizada", "...": "objeto nota" } ],
  "pagina": 1,
  "por_pagina": 50,
  "total": 1
}`,
      },
    ],
  },
  {
    id: "consultar",
    rota: "GET /api/v1/nfse/{id}",
    titulo: "Consultar uma nota",
    resumo: "Devolve o objeto nota com a situação atual. Use para acompanhar uma nota pendente e para saber se a nota foi cancelada.",
    respostas: [{ status: "200", quando: "Objeto nota." }, { status: "404", quando: "Nota não encontrada para esta chave." }],
  },
  {
    id: "pdf",
    rota: "GET /api/v1/nfse/{id}/pdf",
    titulo: "Baixar o PDF (DANFSe)",
    resumo: "PDF da nota no leiaute oficial do DANFSe (NT 008/2026), gerado a partir do XML autorizado. Nota cancelada sai com a marca d'água CANCELADA.",
    detalhes: ["Resposta: application/pdf, com Content-Disposition de anexo (DANFSe_<número>_<chave>.pdf)."],
    exemplos: [
      {
        titulo: "Salvar o PDF",
        linguagem: "bash",
        codigo: `curl -o nota.pdf ${URL_BASE}/nfse/1842/pdf \\
  -H "Authorization: Bearer cnf_prod_SUA_CHAVE"`,
      },
    ],
    respostas: [{ status: "200", quando: "PDF." }, { status: "409", quando: "A nota ainda não foi autorizada." }],
  },
  {
    id: "xml",
    rota: "GET /api/v1/nfse/{id}/xml",
    titulo: "Baixar o XML",
    resumo: "XML oficial da NFS-e autorizada (o arquivo que vale juridicamente e que vai para o contador).",
    campos: [
      {
        titulo: "Parâmetros (query string)",
        itens: [{ nome: "tipo", tipo: "texto", descricao: "nfse (padrão): a NFS-e autorizada. dps: a declaração enviada. cancelamento: o evento de cancelamento." }],
      },
    ],
    respostas: [
      { status: "200", quando: "application/xml." },
      { status: "402", quando: "Teste grátis: o XML só sai no plano pago." },
      { status: "404 / 409", quando: "Arquivo não existe (ex.: nota não autorizada ou sem cancelamento)." },
    ],
  },
  {
    id: "cancelar",
    rota: "POST /api/v1/nfse/{id}/cancelamento",
    titulo: "Cancelar uma nota",
    resumo: "Registra o evento de cancelamento na Sefin. A resposta é o objeto nota, já cancelada.",
    detalhes: [
      "Só nota autorizada. Os prazos e regras de cancelamento do município valem (a Sefin pode recusar).",
      "O cancelamento é assinado com o mesmo certificado da emissão: o A1 da própria empresa ou, por procuração, o da contabilidade (a Sefin aceita desde dezembro de 2026).",
      "Para corrigir uma nota (valor, tomador, descrição), prefira a nota substituta em POST /nfse com o campo substituicao: a original é cancelada sozinha e as duas ficam ligadas.",
    ],
    campos: [
      {
        titulo: "Corpo da requisição",
        itens: [
          { nome: "motivo", tipo: "texto", obrigatorio: "sim", descricao: "1 (erro na emissão), 2 (serviço não prestado) ou 9 (outros). Aceita texto (\"1\") ou número (1)." },
          { nome: "justificativa", tipo: "texto", obrigatorio: "sim", descricao: "De 15 a 255 caracteres." },
        ],
      },
    ],
    exemplos: [
      {
        titulo: "Requisição",
        linguagem: "json",
        codigo: `{
  "motivo": "1",
  "justificativa": "Valor informado errado na nota"
}`,
      },
    ],
    respostas: [
      { status: "200", quando: "Cancelada." },
      { status: "409", quando: "Nota não autorizada, já cancelada ou empresa sem certificado (próprio ou por procuração)." },
      { status: "422", quando: "Recusado pela Sefin (detail traz o motivo)." },
    ],
  },
  {
    id: "email",
    rota: "POST /api/v1/nfse/{id}/email",
    titulo: "Enviar a nota por e-mail",
    resumo: "Envia o PDF e o XML da nota pelo e-mail do Contask NF (notas@contasknf.com.br). Para enviar sozinho a cada emissão, use enviar_email no POST /nfse ou o padrão da empresa.",
    campos: [
      {
        titulo: "Corpo da requisição",
        itens: [
          { nome: "para", tipo: "texto ou lista", obrigatorio: "sim", descricao: "Até 5 e-mails (texto separado por vírgula ou lista)." },
          { nome: "mensagem", tipo: "texto (até 2.000)", obrigatorio: "não", descricao: "Vai no corpo do e-mail, junto com número, valor e chave de acesso." },
        ],
      },
    ],
    exemplos: [
      {
        titulo: "Resposta (200)",
        linguagem: "json",
        codigo: `{ "situacao": "enviado", "para": "financeiro@cliente.com.br", "em": "2026-11-30T14:02:11Z" }`,
      },
    ],
    respostas: [
      { status: "200", quando: "Enviado." },
      { status: "402", quando: "Teste grátis." },
      { status: "409", quando: "Nota não autorizada." },
      { status: "429", quando: "Limite de 200 envios por e-mail em 24 horas da conta." },
    ],
  },
  {
    id: "empresas",
    rota: "GET /api/v1/empresas",
    titulo: "Listar as empresas da conta",
    resumo: "Empresas da conta (na contabilidade, todos os clientes), com o número de cada uma no escritório, o CNPJ e a situação da busca de notas. Chave presa a uma empresa só vê essa empresa.",
    campos: [
      {
        titulo: "Parâmetros (query string)",
        itens: [
          { nome: "busca", tipo: "texto", descricao: "Parte do nome, o número ou o CNPJ." },
          { nome: "inativas", tipo: "booleano", descricao: "true inclui as inativas. Padrão: false." },
        ],
      },
    ],
    exemplos: [
      {
        titulo: "Resposta (200)",
        linguagem: "json",
        codigo: `{
  "dados": [
    { "id": 12, "numero": "1001", "cnpj": "11444777000161", "razao_social": "Contelb Serviços Ltda", "nome": "Contelb",
      "uf": "DF", "ativa": true, "contabilidade": false, "emite_nfse": true, "captura_nfe": true,
      "busca": { "situacao": "ok", "ultima_busca_em": "2026-12-26T09:10:00Z", "ultimo_erro": null } }
  ],
  "total": 1
}`,
      },
    ],
  },
  {
    id: "empresa-numero",
    rota: "PUT /api/v1/empresas/{empresa}/numero",
    titulo: "Gravar o número da empresa",
    resumo: "Grava (ou apaga, com numero null) o número da empresa no escritório: até 20 letras, números, ponto, hífen ou sublinhado, sem repetir na conta. É o número das pastas da exportação (1001-Contelb) e pode ser usado no lugar do CNPJ em todas as rotas.",
    exemplos: [
      {
        titulo: "Requisição",
        linguagem: "bash",
        codigo: `curl -X PUT ${URL_BASE}/empresas/11444777000161/numero \
  -H "Authorization: Bearer cnf_prod_SUA_CHAVE" -H "Content-Type: application/json" \
  -d '{"numero": "1001"}'`,
      },
    ],
    respostas: [
      { status: "200", quando: "Empresa com o número novo." },
      { status: "409", quando: "O número já é de outra empresa da conta." },
      { status: "422", quando: "Formato inválido." },
    ],
  },
  {
    id: "notas-capturadas",
    rota: "GET /api/v1/notas",
    titulo: "Notas capturadas (prestadas e tomadas)",
    resumo: "NFS-e que a plataforma capturou no Portal Nacional (e no ISSNet do DF) de uma empresa ou de todas, por período. Diferente de GET /nfse, que lista só as notas emitidas pelo Contask.",
    campos: [
      {
        titulo: "Parâmetros (query string)",
        itens: [
          { nome: "empresa", tipo: "texto", descricao: "CNPJ ou número da empresa. Vazio: todas as empresas da conta." },
          { nome: "tipo", tipo: "texto", descricao: "prestadas, tomadas ou todas. Padrão: todas." },
          { nome: "inicio / fim", tipo: "data", descricao: "Período (aaaa-mm-dd)." },
          { nome: "campo_data", tipo: "texto", descricao: "competencia (padrão) ou emissao." },
          { nome: "status", tipo: "texto", descricao: "autorizada, cancelada, rejeitada ou todas." },
          { nome: "busca", tipo: "texto", descricao: "Número, nome ou CPF/CNPJ do emitente ou do tomador." },
          { nome: "pagina / por_pagina", tipo: "inteiro", descricao: "Página (desde 1) e itens por página (até 200, padrão 50)." },
        ],
      },
    ],
    exemplos: [
      {
        titulo: "Tomadas de outubro da empresa 1001",
        linguagem: "bash",
        codigo: `curl "${URL_BASE}/notas?empresa=1001&tipo=tomadas&inicio=2026-10-01&fim=2026-10-31" \
  -H "Authorization: Bearer cnf_prod_SUA_CHAVE"`,
      },
      {
        titulo: "Resposta (200)",
        linguagem: "json",
        codigo: `{
  "dados": [
    { "id": 5521, "chave": "53001082211444777000161000000000000126100000000001", "papel": "tomada", "numero": "126",
      "emitente_nome": "Fornecedor Ltda", "valor_servico": "1200.00", "status": "autorizada",
      "competencia": "2026-10-01", "empresa": { "cnpj": "11444777000161", "numero": "1001", "nome": "Contelb" } }
  ],
  "total": 1, "pagina": 1, "por_pagina": 50, "paginas": 1, "valor_autorizado": "1200.00"
}`,
      },
    ],
  },
  {
    id: "nota-capturada",
    rota: "GET /api/v1/notas/{id}",
    titulo: "Consultar uma nota capturada",
    resumo: "Detalhe da nota capturada, com valores, retenções e os eventos (cancelamento, manifestação).",
  },
  {
    id: "nota-capturada-xml",
    rota: "GET /api/v1/notas/{id}/xml",
    titulo: "XML da nota capturada",
    resumo: "XML oficial da NFS-e capturada.",
    respostas: [{ status: "200", quando: "XML." }, { status: "402", quando: "Teste grátis." }, { status: "404", quando: "Nota ou arquivo não encontrado." }],
  },
  {
    id: "nota-capturada-pdf",
    rota: "GET /api/v1/notas/{id}/pdf",
    titulo: "PDF (DANFSe) da nota capturada",
    resumo: "DANFSe gerado a partir do XML (NT 008/2026). Nota cancelada sai com a marca d'água.",
  },
  {
    id: "nfe-entradas",
    rota: "GET /api/v1/nfe-entradas",
    titulo: "NF-e de entrada",
    resumo: "NF-e de compra capturadas na SEFAZ (Distribuição DF-e) das empresas com a captura ligada, por data de emissão.",
    campos: [
      {
        titulo: "Parâmetros (query string)",
        itens: [
          { nome: "empresa", tipo: "texto", descricao: "CNPJ ou número. Vazio: todas." },
          { nome: "inicio / fim", tipo: "data", descricao: "Período pela data de emissão." },
          { nome: "situacao", tipo: "texto", descricao: "autorizada, cancelada ou denegada." },
          { nome: "busca", tipo: "texto", descricao: "Número, chave, nome ou CNPJ do emitente." },
          { nome: "pagina / por_pagina", tipo: "inteiro", descricao: "Como em GET /notas." },
        ],
      },
    ],
  },
  {
    id: "nfe-entrada",
    rota: "GET /api/v1/nfe-entradas/{id}",
    titulo: "Consultar uma NF-e de entrada",
    resumo: "Detalhe da NF-e com itens e impostos.",
  },
  {
    id: "nfe-entrada-xml",
    rota: "GET /api/v1/nfe-entradas/{id}/xml",
    titulo: "XML da NF-e de entrada",
    resumo: "XML completo (procNFe). Se a SEFAZ só liberou o resumo, vem o resumo (arquivo _resumo.xml).",
    respostas: [{ status: "200", quando: "XML." }, { status: "402", quando: "Teste grátis." }],
  },
  {
    id: "resumo",
    rota: "GET /api/v1/resumo",
    titulo: "Resumo do mês por empresa",
    resumo: "Totais do mês (pela competência) de cada empresa: NFS-e prestadas e tomadas (quantidade, valor autorizado, ISS, ISS retido e retenções federais) e NF-e de entrada.",
    campos: [
      {
        titulo: "Parâmetros (query string)",
        itens: [
          { nome: "mes", tipo: "texto", descricao: "aaaa-mm. Padrão: o mês atual." },
          { nome: "empresa", tipo: "texto", descricao: "CNPJ ou número. Vazio: todas." },
        ],
      },
    ],
    exemplos: [
      {
        titulo: "Resposta (200)",
        linguagem: "json",
        codigo: `{
  "mes": "2026-11",
  "empresas": [
    { "cnpj": "11444777000161", "numero": "1001", "nome": "Contelb",
      "nfse_prestadas": { "notas": 32, "autorizadas": 31, "valor_autorizado": "48210.00", "iss": "964.20", "iss_retido": "0.00", "retencoes_federais": "0.00" },
      "nfse_tomadas": { "notas": 9, "autorizadas": 9, "valor_autorizado": "7300.00", "iss": "146.00", "iss_retido": "146.00", "retencoes_federais": "339.45" },
      "nfe_entrada": { "notas": 14, "valor_autorizado": "18990.40" } }
  ]
}`,
      },
    ],
  },
  {
    id: "buscas",
    rota: "GET /api/v1/buscas",
    titulo: "Situação das buscas",
    resumo: "Buscas de notas em andamento e as concluídas nas últimas 24 horas, com a mensagem de erro de cada uma.",
  },
  {
    id: "nova-busca",
    rota: "POST /api/v1/buscas",
    titulo: "Buscar as notas de uma empresa agora",
    resumo: "Põe na fila a busca da empresa no Portal Nacional (só leitura; vale também para o ISSNet do DF). tipo incremental traz o que chegou desde a última busca; refazer relê tudo.",
    exemplos: [
      {
        titulo: "Corpo da requisição",
        linguagem: "json",
        codigo: `{ "empresa": "1001", "tipo": "incremental" }`,
      },
    ],
    respostas: [{ status: "202", quando: "Busca na fila." }, { status: "409", quando: "Já há uma busca dessa empresa em andamento, ou a empresa está inativa." }],
  },
  {
    id: "fechamento",
    rota: "GET /api/v1/fechamento",
    titulo: "Fechamento do mês",
    resumo: "O painel do fechamento: cada empresa com o que entrou no mês, o que mudou depois de concluído e o que falta conferir. Exige uma chave da conta (sem empresa).",
    campos: [{ titulo: "Parâmetros (query string)", itens: [{ nome: "mes", tipo: "texto", descricao: "aaaa-mm. Padrão: o último mês que terminou." }] }],
  },
  {
    id: "exportar",
    rota: "POST /api/v1/exportacoes",
    titulo: "Exportar as notas por período (em lote)",
    resumo: "Gera um ZIP com os XMLs (e, se pedido, os PDFs e os eventos) e o relatório, de uma, várias ou todas as empresas. O ZIP é gerado em segundo plano: acompanhe pelo GET e baixe pelo /arquivo.",
    detalhes: [
      "Pastas do ZIP: prestados ou tomados, dentro deles o tipo de nota (NFS-e, NF-e) e uma pasta por empresa no padrão número-nome. Exemplo: prestados/NFS-e/1001-Contelb/<chave>.xml e tomados/NF-e/1001-Contelb/<chave>.xml. As NF-e de saída importadas (emitidas pela empresa fora do Contask) vão em prestados/NF-e/<empresa>/ e o cancelamento delas em eventos/NF-e/<empresa>/. Sem número, a pasta é só o nome.",
      "PDFs ficam em PDF/ dentro da pasta da empresa; eventos em eventos/NFS-e/<empresa>/. Várias empresas: os relatórios ficam em relatorios/ e o resumo_empresas na raiz.",
    ],
    campos: [
      {
        titulo: "Corpo da requisição",
        itens: [
          { nome: "inicio / fim", tipo: "data", obrigatorio: "sim", descricao: "Período (aaaa-mm-dd)." },
          { nome: "empresas", tipo: "lista de texto", descricao: "CNPJs ou números. Vazio: todas as empresas ativas da conta." },
          { nome: "tipo", tipo: "texto", descricao: "ambos (padrão), prestados ou tomados." },
          { nome: "campo_data", tipo: "texto", descricao: "competencia (padrão) ou emissao. NF-e vai sempre pela emissão." },
          { nome: "status", tipo: "texto", descricao: "autorizada (padrão), cancelada, rejeitada ou todas." },
          { nome: "relatorio", tipo: "texto", descricao: "xlsx (padrão) ou pdf." },
          { nome: "incluir_xml / incluir_pdf / incluir_eventos", tipo: "booleano", descricao: "XMLs (padrão: sim), DANFSe e XMLs dos eventos (padrão: não). PDF só no plano pago." },
          { nome: "incluir_nfe", tipo: "booleano", descricao: "NF-e de entrada em tomados/NF-e e NF-e de saída importadas em prestados/NF-e (conforme o tipo). Padrão: sim." },
          { nome: "documento", tipo: "texto", descricao: "ambos (padrão), nfse (só NFS-e) ou nfe (só NF-e, pela data de emissão: entradas com tipo tomados, saídas importadas com prestados, as duas com ambos)." },
          { nome: "por_destinacao", tipo: "booleano", descricao: "Com documento nfe: uma pasta por destinação do manifesto, em tomados/NF-e/<empresa>/<destinação>/ (Revenda, Uso e consumo, Ativo imobilizado...; sem manifesto, Sem destinacao). Padrão: não." },
        ],
      },
    ],
    exemplos: [
      {
        titulo: "Novembro de todos os clientes",
        linguagem: "bash",
        codigo: `curl -X POST ${URL_BASE}/exportacoes \
  -H "Authorization: Bearer cnf_prod_SUA_CHAVE" -H "Content-Type: application/json" \
  -d '{"inicio": "2026-11-01", "fim": "2026-11-30"}'`,
      },
      {
        titulo: "Resposta (202)",
        linguagem: "json",
        codigo: `{ "id": 318, "status": "fila", "escopo": "todas", "descricao": [["Empresas", "Todas as empresas ativas (uma pasta por empresa)"]],
  "total_notas": null, "erro": null, "arquivo": "Contask_NF_Todas_as_empresas_2026-11-01_a_2026-11-30.zip", "disponivel": false }`,
      },
    ],
    respostas: [
      { status: "202", quando: "Exportação criada." },
      { status: "402", quando: "No teste grátis o período é limitado e o PDF não entra." },
      { status: "422", quando: "Nenhuma nota com esses filtros, ou filtro inválido." },
    ],
  },
  {
    id: "exportacao",
    rota: "GET /api/v1/exportacoes/{id}",
    titulo: "Acompanhar a exportação",
    resumo: "status fila, gerando, concluido ou erro. Quando disponivel é true, baixe o ZIP.",
  },
  {
    id: "exportacao-arquivo",
    rota: "GET /api/v1/exportacoes/{id}/arquivo",
    titulo: "Baixar o ZIP da exportação",
    resumo: "O arquivo ZIP (application/zip).",
    respostas: [{ status: "200", quando: "ZIP." }, { status: "409", quando: "Ainda gerando, ou terminou com erro." }, { status: "410", quando: "O arquivo foi apagado: gere de novo." }],
  },
  {
    id: "importar",
    rota: "POST /api/v1/importacoes",
    titulo: "Importar XMLs de notas que não estão no sistema",
    resumo: "Envia XMLs soltos, em ZIP ou em RAR: NFS-e que não chegaram pelo Portal Nacional e NF-e anteriores à captura. É a mesma importação da tela Exportações. Cada nota vai para a empresa da conta que é prestadora, tomadora ou destinatária dela; a NF-e emitida pela própria empresa vai para as NF-e de saída. Nota que já existe é ignorada.",
    detalhes: [
      "A nota importada fica marcada como importada e sai nas exportações normalmente.",
      "Até 50 arquivos por envio e 100 MB por arquivo. Para mais, junte em um ZIP.",
      "Com a chave presa a uma empresa, só as notas dessa empresa entram.",
    ],
    campos: [
      { titulo: "Corpo (multipart/form-data)", itens: [{ nome: "arquivos", tipo: "arquivo", obrigatorio: "sim", descricao: "Um ou mais arquivos .xml, .zip ou .rar, todos no campo arquivos." }] },
      { titulo: "Parâmetros (query string)", itens: [{ nome: "empresa", tipo: "texto", descricao: "CNPJ ou número da empresa. Vazio: cada nota vai para a empresa da conta que aparece nela." }] },
    ],
    exemplos: [
      {
        titulo: "Enviar um ZIP",
        linguagem: "bash",
        codigo: `curl -X POST "${URL_BASE}/importacoes?empresa=1001" \
  -H "Authorization: Bearer cnf_prod_SUA_CHAVE" \
  -F "arquivos=@notas_novembro.zip"`,
      },
      {
        titulo: "Resposta (200)",
        linguagem: "json",
        codigo: `{ "arquivos_xml": 42, "notas_novas": 30, "duplicadas": 8, "eventos_novos": 2, "sem_empresa": 1, "invalidos": 0,
  "nao_nfse": 0, "nfe_novas": 3, "nfe_completadas": 0, "nfe_saidas": 2,
  "empresas": [{ "id": 12, "cnpj": "12345678000190", "numero": "1001", "nome": "Contelb", "prestadas": 20, "tomadas": 10, "entradas": 3, "saidas": 2 }],
  "avisos": [] }`,
      },
    ],
    respostas: [
      { status: "200", quando: "Importação feita (veja as contagens)." },
      { status: "404", quando: "Empresa não encontrada." },
      { status: "413", quando: "Arquivo acima de 100 MB." },
      { status: "422", quando: "Nenhum arquivo, tipo de arquivo inválido ou ZIP/RAR que não abre." },
    ],
  },
  {
    id: "openapi",
    rota: "GET /api/v1/openapi.json",
    titulo: "Especificação OpenAPI",
    resumo: "Descrição da API em OpenAPI 3, para importar no Postman, no Insomnia ou gerar um cliente. Não exige chave.",
  },
  {
    id: "nfe-cadastro",
    rota: "GET /api/v1/empresas/{id}/nfe",
    titulo: "Consultar o cadastro de NF-e da empresa",
    resumo: "Inscrição estadual, endereço do emitente, séries, próximos números e o que falta para emitir NF-e ou NFC-e. A empresa precisa ser MEI ou Simples Nacional e ter o certificado A1 próprio.",
  },
  {
    id: "nfe-cadastro-gravar",
    rota: "PUT /api/v1/empresas/{id}/nfe",
    titulo: "Gravar o cadastro de NF-e da empresa",
    resumo: "Informa a inscrição estadual, o endereço, as séries e a alíquota de crédito do CSOSN 101. A UF e o município podem vir do cadastro da empresa.",
    campos: [
      { titulo: "Campos", itens: [
        { nome: "inscricao_estadual", tipo: "texto", obrigatorio: "sim", descricao: "IE da empresa, só letras e números." },
        { nome: "logradouro, numero, bairro, cep, municipio, uf, codigo_municipio", tipo: "texto", obrigatorio: "condicional", descricao: "Endereço do emitente. O que faltar é pedido em pendencias." },
        { nome: "serie_nfe / serie_nfce", tipo: "número", obrigatorio: "não", descricao: "Série da NF-e e da NFC-e (padrão 1)." },
        { nome: "p_cred_sn", tipo: "número", obrigatorio: "condicional", descricao: "Alíquota de crédito do Simples, exigida no CSOSN 101." },
      ] },
    ],
  },
  {
    id: "nfe-validar",
    rota: "POST /api/v1/nfe/validar",
    titulo: "Validar uma NF-e sem enviar",
    resumo: "Monta, assina e confere o XML no schema oficial. Não gasta número e não fala com a SEFAZ.",
  },
  {
    id: "nfe-emitir",
    rota: "POST /api/v1/nfe",
    titulo: "Emitir NF-e (modelo 55)",
    resumo: "Emite NF-e de mercadoria para empresa MEI ou do Simples. Informe CFOP, NCM e CSOSN de cada item. Produção só com liberação; o padrão é homologação.",
    campos: [
      { titulo: "Campos", itens: [
        { nome: "referencia", tipo: "texto", obrigatorio: "não", descricao: "Identificador do seu sistema. A mesma referência não gera outra nota." },
        { nome: "emitente_cnpj", tipo: "texto", obrigatorio: "condicional", descricao: "CNPJ da empresa. Dispensável se a chave estiver presa a uma empresa." },
        { nome: "destinatario", tipo: "objeto", obrigatorio: "sim", descricao: "documento (CPF ou CNPJ, com os dígitos verificadores conferidos), nome, endereco e a situação no ICMS: indicador_ie 1 (contribuinte, exige inscricao_estadual; vale para produtor rural com CPF), 2 (isento) ou 9 (não contribuinte). Sem indicador_ie: 1 se vier a inscricao_estadual, 2 se ela for ISENTO, senão 9." },
        { nome: "natureza", tipo: "texto", obrigatorio: "não", descricao: "Natureza da operação (padrão VENDA)." },
        { nome: "itens", tipo: "lista", obrigatorio: "sim", descricao: "codigo, descricao, ncm, cfop, quantidade, valor_unitario, csosn (101, 102, 400 ou 500), desconto (opcional)." },
        { nome: "transporte", tipo: "objeto", obrigatorio: "não", descricao: "Frete da nota. modalidade: 0 por conta do emitente (CIF), 1 do destinatário (FOB), 2 de terceiros, 3 transporte próprio do remetente, 4 próprio do destinatário, 9 sem frete (padrão). valor_frete e valor_seguro entram no total da nota, divididos entre os itens. transportadora (documento, nome, inscricao_estadual, endereco, municipio, uf), veiculo (placa, uf; não vai em operação interestadual) e volumes (lista: quantidade, especie, marca, numeracao, peso_liquido, peso_bruto em kg). Na NFC-e é sempre sem frete." },
        { nome: "tipo_operacao", tipo: "número", obrigatorio: "não", descricao: "1 saída (padrão) ou 0 entrada (nota de entrada emitida pela própria empresa, com CFOP 1xxx ou 2xxx)." },
        { nome: "finalidade", tipo: "número", obrigatorio: "não", descricao: "1 normal (padrão) ou 4 devolução, que exige nfe_referenciada." },
        { nome: "nfe_referenciada", tipo: "texto", obrigatorio: "condicional", descricao: "Chave (44 dígitos) da nota de origem: obrigatória na devolução, opcional em retornos e remessas." },
        { nome: "pagamento", tipo: "objeto", obrigatorio: "não", descricao: "forma (tPag, padrão 01 dinheiro; 90 sem pagamento) e valor." },
        { nome: "informacoes", tipo: "texto", obrigatorio: "não", descricao: "Informações complementares impressas na nota." },
      ] },
    ],
    exemplos: [{
      titulo: "Emitir NF-e de um item",
      linguagem: "json",
      codigo: `{
  "referencia": "PEDIDO-2001",
  "destinatario": {
    "documento": "11444777000161",
    "nome": "Cliente Teste Ltda",
    "endereco": {
      "logradouro": "SBS Quadra 2", "numero": "10", "bairro": "Asa Sul",
      "cep": "70040902", "codigo_municipio": "5300108", "municipio": "Brasilia", "uf": "DF"
    }
  },
  "itens": [{
    "codigo": "SKU-1", "descricao": "Camiseta", "ncm": "61091000", "cfop": "5102",
    "quantidade": 1, "valor_unitario": 50.00, "csosn": "102"
  }]
}`,
    }, {
      titulo: "NF-e com frete por conta do destinatário",
      linguagem: "json",
      codigo: `{
  "referencia": "PEDIDO-2002",
  "destinatario": {
    "documento": "11444777000161", "nome": "Cliente Teste Ltda",
    "indicador_ie": "1", "inscricao_estadual": "0745123400191",
    "endereco": {
      "logradouro": "SBS Quadra 2", "numero": "10", "bairro": "Asa Sul",
      "cep": "70040902", "codigo_municipio": "5300108", "municipio": "Brasilia", "uf": "DF"
    }
  },
  "itens": [{
    "codigo": "SKU-1", "descricao": "Camiseta", "ncm": "61091000", "cfop": "5102",
    "quantidade": 10, "valor_unitario": 50.00, "csosn": "102"
  }],
  "transporte": {
    "modalidade": "1", "valor_frete": 35.00,
    "transportadora": { "documento": "11222333000181", "nome": "Transportes Exemplo Ltda", "uf": "DF" },
    "volumes": [{ "quantidade": 2, "especie": "CAIXA", "peso_bruto": 8.5 }]
  },
  "pagamento": { "forma": "15" }
}`,
    }],
  },
  {
    id: "nfe-lista",
    rota: "GET /api/v1/nfe",
    titulo: "Listar NF-e emitidas",
    resumo: "Lista as NF-e da conta, com filtro por referência, situação e CNPJ do emitente.",
  },
  {
    id: "nfe-obter",
    rota: "GET /api/v1/nfe/{id}",
    titulo: "Consultar uma NF-e",
    resumo: "Situação, chave, protocolo, itens e links do XML.",
  },
  {
    id: "nfe-xml",
    rota: "GET /api/v1/nfe/{id}/xml",
    titulo: "Baixar o XML da NF-e",
    resumo: "Arquivo procNFe da nota autorizada.",
  },
  {
    id: "nfe-cancelar",
    rota: "POST /api/v1/nfe/{id}/cancelamento",
    titulo: "Cancelar uma NF-e",
    resumo: "Envia o evento 110111. A justificativa precisa ter de 15 a 255 caracteres.",
  },
  {
    id: "nfe-consulta",
    rota: "POST /api/v1/nfe/{id}/consulta",
    titulo: "Consultar a NF-e na SEFAZ",
    resumo: "Pergunta a situação pela chave. Use quando a emissão ficou pendente.",
  },
  {
    id: "nfce-validar",
    rota: "POST /api/v1/nfce/validar",
    titulo: "Validar uma NFC-e sem enviar",
    resumo: "Igual à validação da NF-e, no modelo 65. Destinatário é opcional.",
  },
  {
    id: "nfce-emitir",
    rota: "POST /api/v1/nfce",
    titulo: "Emitir NFC-e (modelo 65)",
    resumo: "Venda ao consumidor. QR Code versão 3, sem CSC. MEI só com CSOSN 102.",
  },
  {
    id: "nfce-lista",
    rota: "GET /api/v1/nfce",
    titulo: "Listar NFC-e emitidas",
    resumo: "Lista as NFC-e da conta.",
  },
  {
    id: "nfce-obter",
    rota: "GET /api/v1/nfce/{id}",
    titulo: "Consultar uma NFC-e",
    resumo: "Situação, chave, QR Code e links do XML.",
  },
  {
    id: "nfce-xml",
    rota: "GET /api/v1/nfce/{id}/xml",
    titulo: "Baixar o XML da NFC-e",
    resumo: "Arquivo procNFe da nota autorizada.",
  },
  {
    id: "nfce-cancelar",
    rota: "POST /api/v1/nfce/{id}/cancelamento",
    titulo: "Cancelar uma NFC-e",
    resumo: "Evento 110111. A NFC-e tem prazo curto de cancelamento na SEFAZ.",
  },
  {
    id: "nfce-consulta",
    rota: "POST /api/v1/nfce/{id}/consulta",
    titulo: "Consultar a NFC-e na SEFAZ",
    resumo: "Pergunta a situação pela chave.",
  },
];

// ---------------------------------------------------------------------------
// Recursos da plataforma, limites, exemplos e histórico
// ---------------------------------------------------------------------------

export const COMPLEMENTOS: SecaoDoc[] = [
  {
    id: "envio-mensal",
    titulo: "Envio mensal dos XMLs (para o contador)",
    paragrafos: [
      "Configurado na plataforma, em Desenvolvedor > Envio mensal dos XMLs, empresa por empresa: no dia 1º de cada mês, o Contask envia por e-mail um ZIP com os XMLs de todas as NFS-e do mês anterior. Exemplo: no dia 1º de dezembro saem as notas de novembro.",
      "O ZIP traz as pastas autorizadas e canceladas (com o evento de cancelamento) e o resumo.csv com número, data, tomador, valor, situação e chave de cada nota. Cancelamentos feitos no mês de notas de meses anteriores também vão, na pasta eventos.",
    ],
    lista: [
      "Entram as notas de produção com data de emissão no mês, emitidas pelo Contask (pela API ou pela tela) e também as emitidas fora dele que chegaram pelo ADN.",
      "Mês sem nota: o e-mail sai do mesmo jeito, avisando que não houve emissão.",
      "Até 5 destinatários. Arquivos grandes são divididos em partes.",
      "Ao ligar, o primeiro envio é o do mês corrente, no dia 1º seguinte. Meses passados podem ser enviados na hora, pelo botão Enviar agora.",
      "Se o e-mail falhar, o Contask tenta de novo ao longo do dia (até 5 vezes) e mostra o erro na plataforma.",
    ],
  },
  {
    id: "limites",
    titulo: "Limites",
    tabela: {
      colunas: ["Limite", "Valor"],
      linhas: [
        ["Chamadas por chave", "120 por minuto (acima disso: 429 com Retry-After)"],
        ["Chaves ativas por conta", "20"],
        ["Destinatários por e-mail", "5"],
        ["E-mails de notas por conta", "200 a cada 24 horas"],
        ["Registro das chamadas na plataforma", "30 dias"],
        ["Teste grátis", "1 emissão; XML e e-mail só no plano pago"],
      ],
    },
  },
  {
    id: "registro",
    titulo: "Registro das chamadas",
    paragrafos: [
      "Em Desenvolvedor > Registro de chamadas você vê as chamadas dos últimos 30 dias: data, chave, método, rota, resultado (HTTP), tempo e a mensagem de erro. O corpo das requisições e os dados do tomador não são guardados.",
    ],
  },
];

export const EXEMPLOS_CODIGO: Exemplo[] = [
  {
    titulo: "JavaScript (Node.js 18+)",
    linguagem: "javascript",
    codigo: `const resposta = await fetch("${URL_BASE}/nfse", {
  method: "POST",
  headers: {
    "Authorization": \`Bearer \${process.env.CONTASK_API_KEY}\`,
    "Content-Type": "application/json",
  },
  body: JSON.stringify({
    referencia: pedido.id,
    valor: pedido.total,
    tomador: { documento: cliente.cnpj, email: cliente.email },
  }),
});
const corpo = await resposta.json();
if (resposta.status === 201 || resposta.status === 200) {
  console.log("NFS-e", corpo.numero_nfse, corpo.links.pdf);
} else if (resposta.status === 202) {
  // pendente: repita a mesma chamada (mesma referencia) em alguns minutos
} else {
  console.error(corpo.detail);
}`,
  },
  {
    titulo: "Python (requests)",
    linguagem: "python",
    codigo: `import os
import requests

URL = "${URL_BASE}"
CABECALHOS = {"Authorization": f"Bearer {os.environ['CONTASK_API_KEY']}"}

r = requests.post(f"{URL}/nfse", headers=CABECALHOS, timeout=60, json={
    "referencia": "PEDIDO-1001",
    "valor": 1500.00,
    "tomador": {"documento": "11444777000161", "email": "financeiro@cliente.com.br"},
})
nota = r.json()
if r.status_code in (200, 201):
    pdf = requests.get(URL + nota["links"]["pdf"].removeprefix("/api/v1"), headers=CABECALHOS, timeout=60)
    open(f"NFSe_{nota['numero_nfse']}.pdf", "wb").write(pdf.content)
else:
    print(r.status_code, nota["detail"])`,
  },
  {
    titulo: "PHP (cURL)",
    linguagem: "php",
    codigo: `<?php
$ch = curl_init("${URL_BASE}/nfse");
curl_setopt_array($ch, [
    CURLOPT_POST => true,
    CURLOPT_RETURNTRANSFER => true,
    CURLOPT_TIMEOUT => 60,
    CURLOPT_HTTPHEADER => [
        "Authorization: Bearer " . getenv("CONTASK_API_KEY"),
        "Content-Type: application/json",
    ],
    CURLOPT_POSTFIELDS => json_encode([
        "referencia" => "PEDIDO-1001",
        "valor" => 1500.00,
        "tomador" => ["documento" => "11444777000161"],
    ]),
]);
$corpo = json_decode(curl_exec($ch), true);
$status = curl_getinfo($ch, CURLINFO_HTTP_CODE);
echo $status === 201 ? "NFS-e " . $corpo["numero_nfse"] : $corpo["detail"];`,
  },
];

export const BOAS_PRATICAS: string[] = [
  "Mande referencia em toda emissão e, se a conexão cair, repita a mesma chamada: nunca sai nota em dobro.",
  "Use timeout de pelo menos 60 segundos no POST /nfse: a resposta espera o retorno da Sefin.",
  "Trate 202 (pendente) repetindo a chamada alguns minutos depois, ou consultando GET /nfse/{id}.",
  "Mostre ao usuário a mensagem do campo detail: ela já explica o problema em português.",
  "Guarde o id e a chave_acesso da nota no seu sistema. O PDF e o XML podem ser baixados de novo quando precisar.",
  "Integre com uma chave de homologação e só depois troque para a de produção.",
];

export const HISTORICO: { versao: string; data: string; mudancas: string[] }[] = [
  {
    versao: "1.14",
    data: "01/01/2027",
    mudancas: [
      "Importação (POST /importacoes): a NF-e emitida pela própria empresa vai para as NF-e de saída, não para as entradas. A resposta traz nfe_saidas e, por empresa, saidas.",
      "Exportação (POST /exportacoes): as NF-e de saída importadas saem em prestados/NF-e/<empresa>/ e o cancelamento em eventos/NF-e/<empresa>/. Com documento nfe, o tipo escolhe entradas (tomados), saídas (prestados) ou as duas (ambos, o padrão).",
    ],
  },
  {
    versao: "1.13",
    data: "31/12/2026",
    mudancas: [
      "NF-e e NFC-e: campo transporte (modalidade do frete, valor do frete e do seguro, transportadora, veículo e volumes); frete e seguro entram no total da nota.",
      "NF-e e NFC-e: tipo_operacao (entrada ou saída), finalidade (normal ou devolução) e nfe_referenciada (chave da nota de origem, obrigatória na devolução).",
      "NF-e e NFC-e: o CPF ou CNPJ do destinatário tem os dígitos verificadores conferidos, e a inscrição estadual vai na nota com o indicador_ie (1 contribuinte, 2 isento, 9 não contribuinte).",
    ],
  },
  {
    versao: "1.12",
    data: "30/12/2026",
    mudancas: [
      "Emissão de NF-e (modelo 55) e NFC-e (modelo 65) para MEI e Simples Nacional: cadastro da empresa, validação, emissão, lista, XML, consulta e cancelamento. Homologação por padrão; produção fechada até liberação.",
    ],
  },
  {
    versao: "1.11",
    data: "29/12/2026",
    mudancas: [
      "Campo materiais em POST /nfse (itens 7.02 e 7.05): o valor dos materiais fornecidos pelo prestador, ou as notas deles, sai da base do ISS. A nota devolvida traz materiais (null quando não há).",
    ],
  },
  {
    versao: "1.10",
    data: "28/12/2026",
    mudancas: [
      "POST /importacoes: envia XMLs (soltos, em ZIP ou RAR) de NFS-e e NF-e que não estão no sistema, como a importação da tela Exportações.",
    ],
  },
  {
    versao: "1.9",
    data: "27/12/2026",
    mudancas: [
      "POST /exportacoes: campos documento (nfse, nfe ou ambos) e por_destinacao, que separa as NF-e em uma pasta por destinação. GET /exportacoes/{id} traz documento, referencia e resumo com a contagem por destinação.",
    ],
  },
  {
    versao: "1.8",
    data: "26/12/2026",
    mudancas: [
      "Funções do escritório na API: GET /empresas (com o número de cada empresa), PUT /empresas/{empresa}/numero, notas capturadas (GET /notas, /notas/{id}, XML e PDF), NF-e de entrada (GET /nfe-entradas, detalhe e XML), GET /resumo, GET e POST /buscas, GET /fechamento e a exportação em lote (POST /exportacoes, GET /exportacoes/{id} e /arquivo).",
      "Na contabilidade, uma chave sem empresa alcança todos os clientes; a empresa pode ser indicada pelo CNPJ ou pelo número dela no escritório.",
      "Exportação com pastas prestados|tomados / NFS-e|NF-e / número-nome (ex.: prestados/NFS-e/1001-Contelb).",
    ],
  },
  {
    versao: "1.7",
    data: "25/12/2026",
    mudancas: [
      "Nota substituta: campo substituicao em POST /nfse (nota_id ou chave_acesso, motivo e justificativa). Autorizada a substituta, a Sefin cancela a original sozinha.",
      "A nota devolvida traz substitui e substituida_por (null quando não se aplica).",
      "O motivo do cancelamento e o da substituição aceitam número, além de texto (1 ou \"1\").",
    ],
  },
  {
    versao: "1.6",
    data: "24/12/2026",
    mudancas: [
      "Empresa da cidade de São Paulo fora do Simples emite e cancela pela Prefeitura de São Paulo, sempre em produção e só com o certificado A1 da própria empresa. O ctribmun é o código de serviço da Prefeitura (5 dígitos) e o grupo IBS/CBS (cindop e cclasstrib) é obrigatório.",
    ],
  },
  {
    versao: "1.5",
    data: "13/12/2026",
    mudancas: [
      "Campo operacao em POST /nfse: tipo da operação do IBS/CBS, obrigatório nos serviços 10.05, 15.09, 17.12 e 25.05 e em venda para o governo, com ente_governamental e notas_referenciadas.",
      "A nota devolvida traz operacao (null quando não se aplica).",
    ],
  },
  {
    versao: "1.4",
    data: "11/12/2026",
    mudancas: [
      "GET /servicos: lista os serviços cadastrados da empresa (a da chave, a única emissora ou a de prestador_cnpj) para o seu sistema mostrar as opções. GET /empresas/{cnpj}/servicos continua valendo.",
      "Os serviços têm nome (o curto cadastrado no emissor, ex.: Exame e consulta, ou o começo da descrição), nas listas, em GET /conta e na nota.",
      "Em POST /nfse, a descricao enviada com servico_id substitui a do cadastro só naquela nota e mantém todos os códigos do serviço (LC 116, NBS, código municipal, cIndOp e cClassTrib).",
      "A nota devolvida traz servico.nome, servico.cindop e servico.cclasstrib.",
    ],
  },
  {
    versao: "1.3",
    data: "09/12/2026",
    mudancas: [
      "Campos tributacao_iss e tipo_imunidade em POST /nfse: tributação do ISSQN (tributável, imunidade, exportação ou não incidência). Os serviços 99.xx.xx saem sozinhos como não incidência.",
      "A nota devolvida traz tributacao_iss e tipo_imunidade.",
    ],
  },
  {
    versao: "1.2",
    data: "09/12/2026",
    mudancas: [
      "Campos obra, evento e imovel em POST /nfse: obrigatórios quando o código do serviço pede (construção civil, item 12 e 17.10, operações com imóvel), como exige a NFS-e desde a reforma tributária.",
      "A nota devolvida traz obra, evento e imovel (null quando não se aplicam).",
    ],
  },
  {
    versao: "1.1",
    data: "08/12/2026",
    mudancas: [
      "Emissão e cancelamento também por procuração: sem o e-CNPJ da própria empresa, a API usa o certificado da contabilidade, como o emissor da plataforma.",
      "GET /conta: certificado.procuracao diz se a empresa assina pela procuração; com chave de homologação, a procuração aparece como pendência (E0718).",
    ],
  },
  {
    versao: "1.0",
    data: "30/11/2026",
    mudancas: [
      "Primeira versão: emissão com padrões da plataforma, referência sem nota em dobro, consulta, lista, PDF, XML, cancelamento e envio por e-mail.",
      "Chaves de produção e de homologação, presas ou não a uma empresa.",
      "Emissão e cancelamento sempre com o certificado A1 da própria empresa, enviado na plataforma.",
      "Envio mensal dos XMLs no dia 1º e registro das chamadas na plataforma.",
    ],
  },
];
