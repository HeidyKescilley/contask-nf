# Contask NF: identidade visual

Interface de trabalho (modo "Operate"): quem entra quer conferir, buscar e emitir notas. A
interface some na tarefa; a identidade aparece no trilho lateral, nos números e nos detalhes.

## Mundo: livro-caixa claro

- **Trilho lateral em tinta escura** (`--trilho`), nos dois temas. Na conta de empresa ele
  ganha um tom roxo profundo, assim como o destaque.
- **Fundo levemente frio** (`--fundo`) com superfícies brancas (`--superficie`). No tema
  escuro as superfícies sobem em degraus (`--fundo` < `--superficie` < `--superficie-2`).
- **Números tabulares**: valores, CNPJ, datas e contagens usam a Geist com algarismos de
  largura fixa (`font-num`). Monoespaçada (`font-mono`) só em código, chaves de API e
  caminhos.

## Tokens (src/index.css)

| Papel | Token |
|---|---|
| Fundo, superfícies, bordas | `fundo`, `superficie`, `superficie-2`, `borda`, `borda-forte` |
| Texto | `texto`, `texto-2` (secundário, contraste ≥ 4,5:1) |
| Ação e seleção | `destaque`, `destaque-forte` (hover), `destaque-suave`, `destaque-texto` |
| Situação da nota | `autorizada`, `cancelada`, `rejeitada` (+ `-suave`) |
| Trilho | `trilho`, `trilho-2`, `trilho-texto`, `trilho-texto-forte`, `trilho-destaque` |
| Sombra | `shadow-1` (cartões), `shadow-2` (menus), `shadow-3` (janelas e gavetas) |

Cor de destaque por tipo de conta: contador = azul, empresa = roxo (`html[data-conta]`).
Situação nunca só pela cor: sempre ícone + texto (`components/selos.tsx`).

## Tipografia

Uma família (Geist). Título da página 22/24 px semibold, tracking -0,02em; corpo 14 px;
rótulos 13 px; metadados 12 px. Campos com 16 px no celular (evita o zoom do iPhone).

## Componentes

- `Button`: primário, secundário, fantasma, perigo. Primário e secundário sobem 1 px ao passar
  o mouse e afundam ao clicar (`.botao-passo`, só com mouse). No toque, mínimo de 40 px.
- Campos (`components/ui/campos.tsx`): borda + anel de 3 px no foco; mínimo de 44 px no toque;
  setas de select iguais em todos os navegadores (`.select-seta`).
- `AbasNav` / `AbasBotoes` / `Segmentado` (`components/ui/abas.tsx`): faixas que rolam de lado
  no celular, sem barra e sem quebrar linha.
- Caixas de texto usam `estiloTexto` (mesma borda e foco dos campos). Nada de classe própria.
- `DialogContent`: centralizada no computador; folha que sobe de baixo no celular.
- Confirmação: `confirmar({ titulo, mensagem, acao, perigo })` (`components/confirmar.tsx`).
  Nunca `window.confirm`. Com `perigo`, o botão é vermelho e o foco começa em "Voltar".
- Estados: `Esqueleto`, `EstadoVazio`, `EstadoErro` (`components/estados.tsx`). Toda tela tem
  carregando, vazio e erro.

## Celular

- Abaixo de 768 px: barra de atalhos embaixo (`layout/BarraInferior.tsx`) com as quatro telas
  mais usadas + Menu (gaveta com o resto, Ajuda e Tema).
- Tabelas largas viram cartões (notas, notas emitidas, empresas).
- 768 a 1023 px: o trilho fica só com os ícones.
- Avisos (toasts) no alto da tela no celular; no computador, embaixo à direita.

## Movimento

150 a 250 ms, curva `--ease` (ease-out). Só para estado: hover, abrir menu, janela, gaveta.
Nada anima com a rolagem. `prefers-reduced-motion` zera tudo.

## Não usar

Texto em degradê, vidro decorativo, faixa colorida em um lado de caixas, sombra dura sem
desfoque, rótulo acima do título, emoji no lugar de ícone, monoespaçada para números.
