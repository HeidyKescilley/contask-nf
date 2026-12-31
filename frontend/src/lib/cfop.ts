/**
 * CFOP das operações de mercadoria mais comuns no Simples Nacional e no MEI, com a descrição oficial resumida
 * (Convênio s/nº de 1970, Ajuste SINIEF 07/01). O primeiro dígito diz o sentido e o destino:
 * 1 entrada no estado, 2 entrada de outro estado, 5 saída no estado, 6 saída para outro estado.
 */
export interface Cfop { codigo: string; descricao: string }

const BASE: Array<[string, string]> = [
  ["101", "Compra para industrialização ou produção rural"],
  ["102", "Compra para comercialização"],
  ["551", "Compra de bem para o ativo imobilizado"],
  ["556", "Compra de material para uso ou consumo"],
  ["201", "Devolução de venda de produção do estabelecimento"],
  ["202", "Devolução de venda de mercadoria adquirida ou recebida de terceiros"],
  ["411", "Devolução de venda de mercadoria com substituição tributária"],
  ["904", "Retorno de remessa para venda fora do estabelecimento"],
  ["910", "Entrada de bonificação, doação ou brinde"],
  ["913", "Retorno de mercadoria ou bem remetido para demonstração"],
  ["914", "Retorno de mercadoria ou bem remetido para exposição ou feira"],
  ["916", "Retorno de mercadoria ou bem remetido para conserto ou reparo"],
  ["918", "Devolução de mercadoria remetida em consignação"],
  ["949", "Outra entrada de mercadoria não especificada"],
];

const SAIDAS: Array<[string, string]> = [
  ["101", "Venda de produção do estabelecimento"],
  ["102", "Venda de mercadoria adquirida ou recebida de terceiros"],
  ["103", "Venda de produção do estabelecimento, fora do estabelecimento"],
  ["104", "Venda de mercadoria de terceiros, fora do estabelecimento"],
  ["115", "Venda de mercadoria recebida em consignação"],
  ["116", "Venda de produção para entrega futura"],
  ["117", "Venda de mercadoria de terceiros para entrega futura"],
  ["118", "Venda de produção entregue por conta e ordem do adquirente (venda à ordem)"],
  ["119", "Venda de mercadoria de terceiros entregue por conta e ordem do adquirente (venda à ordem)"],
  ["120", "Venda de mercadoria de terceiros entregue pelo vendedor remetente (venda à ordem)"],
  ["201", "Devolução de compra para industrialização ou produção rural"],
  ["202", "Devolução de compra para comercialização"],
  ["411", "Devolução de compra para comercialização com substituição tributária"],
  ["553", "Devolução de compra de bem para o ativo imobilizado"],
  ["556", "Devolução de compra de material de uso ou consumo"],
  ["901", "Remessa para industrialização por encomenda"],
  ["902", "Retorno de mercadoria usada na industrialização por encomenda"],
  ["903", "Retorno de mercadoria recebida para industrialização e não aplicada"],
  ["905", "Remessa para depósito fechado ou armazém geral"],
  ["906", "Retorno de mercadoria depositada em depósito fechado ou armazém geral"],
  ["908", "Remessa de bem em comodato"],
  ["909", "Retorno de bem recebido em comodato"],
  ["910", "Remessa em bonificação, doação ou brinde"],
  ["911", "Remessa de amostra grátis"],
  ["912", "Remessa de mercadoria ou bem para demonstração"],
  ["913", "Retorno de mercadoria ou bem recebido para demonstração"],
  ["914", "Remessa de mercadoria ou bem para exposição ou feira"],
  ["915", "Remessa de mercadoria ou bem para conserto ou reparo"],
  ["916", "Retorno de mercadoria ou bem recebido para conserto ou reparo"],
  ["917", "Remessa de mercadoria em consignação"],
  ["918", "Devolução de mercadoria recebida em consignação"],
  ["920", "Remessa de vasilhame ou sacaria"],
  ["921", "Devolução de vasilhame ou sacaria"],
  ["922", "Simples faturamento de venda para entrega futura"],
  ["923", "Remessa por conta e ordem de terceiros, em venda à ordem"],
  ["927", "Baixa de estoque por perda, roubo ou deterioração"],
  ["949", "Outra saída de mercadoria não especificada"],
];

/** Venda com ST já retida: 5405 no estado, 6404 para outro estado (o 6405 não existe). */
const SO_NO_ESTADO: Array<[string, string]> = [["5405", "Venda de mercadoria com substituição tributária já retida (contribuinte substituído)"]];
const SO_FORA: Array<[string, string]> = [["6404", "Venda de mercadoria com substituição tributária já retida"]];
const SO_ESTADO = new Set(["5927", "6927"]);

export const CFOPS: Cfop[] = [
  ...BASE.flatMap(([c, d]) => [{ codigo: `1${c}`, descricao: d }, { codigo: `2${c}`, descricao: `${d} (de outro estado)` }]),
  ...SAIDAS.flatMap(([c, d]) => [{ codigo: `5${c}`, descricao: d }, { codigo: `6${c}`, descricao: `${d} (para outro estado)` }]),
  ...SO_NO_ESTADO.map(([c, d]) => ({ codigo: c, descricao: d })),
  ...SO_FORA.map(([c, d]) => ({ codigo: c, descricao: `${d} (para outro estado)` })),
].filter((c) => !SO_ESTADO.has(c.codigo) || c.codigo.startsWith("5") || c.codigo.startsWith("1"))
  .sort((a, b) => a.codigo.localeCompare(b.codigo));

const MAPA = new Map(CFOPS.map((c) => [c.codigo, c.descricao]));

export function descricaoCfop(codigo: string) {
  return MAPA.get((codigo ?? "").replace(/\D/g, "")) ?? null;
}

/** Troca o CFOP entre a versão do estado e a de outro estado (5102 <-> 6102, 1202 <-> 2202, 5405 <-> 6404). */
export function cfopPara(codigo: string, outroEstado: boolean) {
  const c = (codigo ?? "").replace(/\D/g, "");
  if (c.length !== 4) return codigo;
  if (outroEstado && c === "5405") return "6404";
  if (!outroEstado && c === "6404") return "5405";
  const p = c[0];
  const novo = outroEstado ? ({ "1": "2", "5": "6" } as Record<string, string>)[p] : ({ "2": "1", "6": "5" } as Record<string, string>)[p];
  const troca = novo ? novo + c.slice(1) : c;
  return MAPA.has(troca) ? troca : c;
}

export interface Operacao {
  id: string;
  grupo: "Venda" | "Compra" | "Remessa" | "Retorno" | "Devolução" | "Outras";
  rotulo: string;
  natureza: string;
  cfop: string; // versão no estado
  tipo: 0 | 1; // 0 entrada, 1 saída
  finalidade: 1 | 4; // 4 devolução
  referencia: "nao" | "opcional" | "obrigatoria"; // chave da nota de origem
  csosn?: string;
}

export const OPERACOES: Operacao[] = [
  { id: "venda", grupo: "Venda", rotulo: "Venda de mercadoria", natureza: "VENDA DE MERCADORIA", cfop: "5102", tipo: 1, finalidade: 1, referencia: "nao" },
  { id: "venda_producao", grupo: "Venda", rotulo: "Venda de produção própria", natureza: "VENDA DE PRODUCAO DO ESTABELECIMENTO", cfop: "5101", tipo: 1, finalidade: 1, referencia: "nao" },
  { id: "venda_st", grupo: "Venda", rotulo: "Venda com ST já retida", natureza: "VENDA DE MERCADORIA COM ST", cfop: "5405", tipo: 1, finalidade: 1, referencia: "nao", csosn: "500" },
  { id: "venda_consignada", grupo: "Venda", rotulo: "Venda de mercadoria consignada", natureza: "VENDA DE MERCADORIA CONSIGNADA", cfop: "5115", tipo: 1, finalidade: 1, referencia: "opcional" },
  { id: "faturamento_futuro", grupo: "Venda", rotulo: "Venda para entrega futura (faturamento)", natureza: "SIMPLES FATURAMENTO ENTREGA FUTURA", cfop: "5922", tipo: 1, finalidade: 1, referencia: "nao" },
  { id: "entrega_futura", grupo: "Venda", rotulo: "Venda para entrega futura (remessa)", natureza: "REMESSA DE VENDA PARA ENTREGA FUTURA", cfop: "5117", tipo: 1, finalidade: 1, referencia: "opcional" },
  { id: "venda_ordem", grupo: "Venda", rotulo: "Venda à ordem", natureza: "VENDA A ORDEM", cfop: "5120", tipo: 1, finalidade: 1, referencia: "opcional" },
  { id: "compra", grupo: "Compra", rotulo: "Compra para revenda (nota de entrada)", natureza: "COMPRA PARA COMERCIALIZACAO", cfop: "1102", tipo: 0, finalidade: 1, referencia: "nao" },
  { id: "compra_consumo", grupo: "Compra", rotulo: "Compra de uso e consumo (nota de entrada)", natureza: "COMPRA PARA USO E CONSUMO", cfop: "1556", tipo: 0, finalidade: 1, referencia: "nao" },
  { id: "compra_ativo", grupo: "Compra", rotulo: "Compra de ativo imobilizado (nota de entrada)", natureza: "COMPRA PARA O ATIVO IMOBILIZADO", cfop: "1551", tipo: 0, finalidade: 1, referencia: "nao" },
  { id: "remessa_bonificacao", grupo: "Remessa", rotulo: "Bonificação, doação ou brinde", natureza: "REMESSA EM BONIFICACAO DOACAO OU BRINDE", cfop: "5910", tipo: 1, finalidade: 1, referencia: "nao" },
  { id: "remessa_amostra", grupo: "Remessa", rotulo: "Amostra grátis", natureza: "REMESSA DE AMOSTRA GRATIS", cfop: "5911", tipo: 1, finalidade: 1, referencia: "nao" },
  { id: "remessa_conserto", grupo: "Remessa", rotulo: "Remessa para conserto", natureza: "REMESSA PARA CONSERTO", cfop: "5915", tipo: 1, finalidade: 1, referencia: "nao" },
  { id: "remessa_demonstracao", grupo: "Remessa", rotulo: "Remessa para demonstração", natureza: "REMESSA PARA DEMONSTRACAO", cfop: "5912", tipo: 1, finalidade: 1, referencia: "nao" },
  { id: "remessa_feira", grupo: "Remessa", rotulo: "Remessa para exposição ou feira", natureza: "REMESSA PARA EXPOSICAO OU FEIRA", cfop: "5914", tipo: 1, finalidade: 1, referencia: "nao" },
  { id: "remessa_consignacao", grupo: "Remessa", rotulo: "Remessa em consignação", natureza: "REMESSA EM CONSIGNACAO", cfop: "5917", tipo: 1, finalidade: 1, referencia: "nao" },
  { id: "remessa_industrializacao", grupo: "Remessa", rotulo: "Remessa para industrialização", natureza: "REMESSA PARA INDUSTRIALIZACAO", cfop: "5901", tipo: 1, finalidade: 1, referencia: "nao" },
  { id: "remessa_comodato", grupo: "Remessa", rotulo: "Remessa em comodato", natureza: "REMESSA EM COMODATO", cfop: "5908", tipo: 1, finalidade: 1, referencia: "nao" },
  { id: "remessa_ordem", grupo: "Remessa", rotulo: "Remessa por conta e ordem (venda à ordem)", natureza: "REMESSA POR CONTA E ORDEM DE TERCEIROS", cfop: "5923", tipo: 1, finalidade: 1, referencia: "opcional" },
  { id: "retorno_conserto", grupo: "Retorno", rotulo: "Retorno de conserto", natureza: "RETORNO DE CONSERTO", cfop: "5916", tipo: 1, finalidade: 1, referencia: "opcional" },
  { id: "retorno_demonstracao", grupo: "Retorno", rotulo: "Retorno de demonstração", natureza: "RETORNO DE DEMONSTRACAO", cfop: "5913", tipo: 1, finalidade: 1, referencia: "opcional" },
  { id: "retorno_industrializacao", grupo: "Retorno", rotulo: "Retorno de industrialização", natureza: "RETORNO DE INDUSTRIALIZACAO", cfop: "5902", tipo: 1, finalidade: 1, referencia: "opcional" },
  { id: "retorno_comodato", grupo: "Retorno", rotulo: "Retorno de comodato", natureza: "RETORNO DE COMODATO", cfop: "5909", tipo: 1, finalidade: 1, referencia: "opcional" },
  { id: "retorno_consignacao", grupo: "Retorno", rotulo: "Devolução de consignação recebida", natureza: "DEVOLUCAO DE CONSIGNACAO", cfop: "5918", tipo: 1, finalidade: 1, referencia: "opcional" },
  { id: "devolucao_compra", grupo: "Devolução", rotulo: "Devolução de compra", natureza: "DEVOLUCAO DE COMPRA", cfop: "5202", tipo: 1, finalidade: 4, referencia: "obrigatoria" },
  { id: "devolucao_venda", grupo: "Devolução", rotulo: "Devolução de venda (nota de entrada)", natureza: "DEVOLUCAO DE VENDA", cfop: "1202", tipo: 0, finalidade: 4, referencia: "obrigatoria" },
  { id: "outra_saida", grupo: "Outras", rotulo: "Outra saída", natureza: "OUTRA SAIDA DE MERCADORIA", cfop: "5949", tipo: 1, finalidade: 1, referencia: "opcional" },
  { id: "outra_entrada", grupo: "Outras", rotulo: "Outra entrada (nota de entrada)", natureza: "OUTRA ENTRADA DE MERCADORIA", cfop: "1949", tipo: 0, finalidade: 1, referencia: "opcional" },
];

/** Na NFC-e só existe venda ao consumidor. */
export const OPERACOES_NFCE = OPERACOES.filter((o) => o.id === "venda" || o.id === "venda_producao" || o.id === "venda_st");

export const operacaoPorId = (id?: string | null) => OPERACOES.find((o) => o.id === id) ?? OPERACOES[0];
