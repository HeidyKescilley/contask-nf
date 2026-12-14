# Contask NF: identidade visual V2

Vale para o sistema, a administração, a documentação da API, o site, os relatórios em PDF e os e-mails.
Índigo em quase tudo, âmbar só em detalhes, DM Sans em tudo. No sistema, a interface some na tarefa.

## Cores

Paleta fixa (guia de identidade, dezembro de 2026):

| Índigo | | Âmbar | |
|---|---|---|---|
| `brand-900` | #1E1B4B | `accent-700` | #B45309 (âmbar como texto) |
| `brand-700` | #4338CA | `accent-500` | #F59E0B |
| `brand-600` | #4F46E5 | `accent-400` | #FBBF24 |
| `brand-400` | #818CF8 (só formas) | `accent-100` | #FEF3C7 |
| `brand-200` | #C7D2FE (só formas) | | |
| `brand-50` | #EEF2FF | | |

As telas usam só os nomes por função, em `src/index.css` (cada um muda no tema escuro):

| Papel | Token |
|---|---|
| Fundo, superfícies, bordas | `fundo`, `superficie`, `superficie-2`, `borda`, `borda-forte` |
| Texto | `texto`, `texto-2` (secundário) |
| Link, ícone ativo, seleção suave | `destaque`, `destaque-forte`, `destaque-suave` |
| Fundo de botão, filtro ativo e marcador | `primaria`, `primaria-forte` (hover), `primaria-texto` |
| Oferta (no máximo uma por tela) | `oferta`, `oferta-texto` |
| Situação da nota | `autorizada`, `cancelada`, `rejeitada` (+ `-suave`) |
| Trilho lateral | `trilho`, `trilho-texto`, `trilho-texto-forte`, `trilho-ativo` |
| Fundo atrás de janelas | `cortina` |
| Sombra | `shadow-1` (cartões), `shadow-2` (menus), `shadow-3` (janelas) |

- `bg-destaque` com texto em cima está errado no tema escuro: use `bg-primaria`.
- Nunca âmbar 400/500 ou lavanda (`brand-400`, `brand-200`) como texto em fundo claro.
- Texto sobre âmbar é sempre `brand-900`.
- Cor por tipo de conta (`html[data-conta]`, `useCorDaConta`): contador, BPO e administração em índigo; empresa em
  azul-petróleo (`brand-900` #0C3340, `brand-700` #0E6F87, `brand-600` #0F7D97, `brand-50` #E6F5F8). Só a cor muda: o logo, o âmbar e
  as cores de situação são os mesmos. No site, `data-conta` na página ou no bloco. Nunca escreva o índigo direto na tela.
- Situação nunca só pela cor: ícone + texto (`components/selos.tsx`).

## Letra

DM Sans, 400 a 700, servida por nós (`src/fontes`). Título de página 28/36 bold -0,02em (24/32 no celular);
título de janela e seção 20/28 bold; cartão 15 px bold; corpo 14 px; botões, campos e menu 14 px medium;
metadados 12 px. Valores, CNPJ e datas com `font-num`. Monoespaçada só em código, chaves de API e caminhos.

## Forma

Cantos: 6 px selos, 10 px botões e campos (`rounded-lg`, `rounded-xl`), 16 px cartões (`rounded-2xl`),
24 px janelas e blocos grandes (`rounded-3xl`). Espaços em múltiplos de 4 px.

## Logo

Arquivos oficiais em `public/brand`, pelo componente `Marca` (`layout/BarraLateral.tsx`). Nunca redesenhar,
recolorir ou escrever o nome no lugar do logo. Versão `-dark` sobre índigo e no tema escuro. Largura mínima de
120 px; abaixo disso, só o símbolo. Em texto corrido: "Contask NF". As folhas empilhadas são o recurso gráfico
da marca, uma vez por tela.

## Componentes

- `Button`: primário, secundário (borda de 1,5 px), fantasma, perigo. 44 px de altura; `pequeno` (36 px) em tabelas
  e barras, 44 px no toque. O texto começa com verbo.
- Campos (`components/ui/campos.tsx`): 44 px, rótulo sempre visível, anel no foco.
- `AbasNav` / `AbasBotoes` / `Segmentado` (`components/ui/abas.tsx`): rolam de lado no celular, sem quebrar linha.
- `DialogContent`: centralizada no computador; folha que sobe de baixo no celular.
- Confirmação: `confirmar({ titulo, mensagem, acao, perigo })`. Nunca `window.confirm`.
- Estados: `Esqueleto`, `EstadoVazio`, `EstadoErro` (`components/estados.tsx`). Toda tela tem carregando, vazio e erro.

## Celular

- Abaixo de 768 px: barra de atalhos embaixo com as quatro telas mais usadas + Menu.
- Tabelas largas viram cartões. De 768 a 1023 px, o trilho fica só com os ícones.
- Campos com 16 px de letra no celular (evita o zoom do iPhone).

## Movimento

150 a 250 ms, curva `--ease`. Só para estado. Nada anima com a rolagem. `prefers-reduced-motion` zera tudo.

## Não usar

Degradê (nem em texto), vidro decorativo, faixa colorida em um lado de caixas, emoji no lugar de ícone,
outra família de letra.
