# Contask NF
- Visão geral, regras do ADN, status por evento e comandos: README.md.
- NSU é exclusivo: a próxima chamada usa o maior NSU recebido, nunca +1.
- Sempre enviar `cnpjConsulta` ao ADN, inclusive para a própria empresa (sem ele o ADN devolve 400).
- Status da nota vem só de eventos, recalculado por chave. Nunca use cStat nem busca por texto.
- DANFSe é gerado localmente a partir do XML (NT 008/2026); a API /danfse do ADN foi suspensa.
- Nunca grave senha ou chave privada em texto puro, log ou resposta de API.
- Nunca faça commit de dados/, backups/, *.pfx, .env ou XMLs de clientes.
- Em produção, somente chamadas de leitura ao ADN e à Sefin Nacional. Não emitir, cancelar ou manifestar notas em produção (exceções liberadas: emissor, abaixo, e a ciência automática das notas de entrada). Consultas de leitura à Distribuição DF-e da SEFAZ são permitidas.
- Emissor de NFS-e: emitir e cancelar só na produção restrita (`tpAmb=2`, sefin.producaorestrita.nfse.gov.br), até a liberação expressa da produção por quem é dono do projeto.
  - Liberação em 09/11/2026: piloto em produção (`CONTASK_EMISSOR_PRODUCAO=true`) só com a CONTELB e o certificado dela. Cada nota real é emitida com os dados confirmados pela pessoa antes do envio. Outras empresas continuam sem liberação.
  - Liberação em 09/11/2026: um teste de emissão por procuração em produção, com a CONTELB Serviços Contábeis como prestadora e o certificado da CONTELB Contabilidade, cancelado em seguida se for autorizado.
  - Liberação em 11/11/2026: produção ligada no servidor online (`EMISSOR_PRODUCAO=true` em `/opt/contask/contask.conf`). Cada escritório escolhe Produção empresa por empresa, no Ambiente de emissão. Claude não emite nem cancela nota real por conta própria: só com os dados confirmados pela pessoa.
  - Decisão em 12/11/2026: toda empresa emissora começa em produção (inclusive no teste grátis, cuja única emissão é nota real); a homologação é escolhida empresa por empresa.
- Notas de entrada (NF-e) — liberação em 06/12/2026: o módulo registra sozinho, em produção, a Ciência da Operação (evento 210210, não conclusiva) para baixar o XML completo pela Distribuição DF-e da SEFAZ, como fazem os sistemas do mercado. Só nas empresas com a captura ligada, e isso está nos Termos de Uso e no contrato (docs/juridico/). Eventos conclusivos (confirmação, desconhecimento, operação não realizada) só com a pessoa confirmando na tela; Claude nunca registra um por conta própria.
- SEFAZ (Distribuição DF-e): esperar 1 hora depois de cStat 137 e respeitar o ultNSU devolvido; consultar antes disso dá 656 e bloqueia o CNPJ por mais 1 hora. Outros sistemas de captura do cliente dividem esse mesmo limite. A SEFAZ só gera NSU para quem usou a distribuição nos últimos 60 dias, sem retroativo: notas anteriores só pela chave (até 20 por hora).
- Interface em pt-BR; datas dd/mm/aaaa; valores em R$.
- Toda tela deve funcionar nos dois temas e ter estados de carregamento, vazio e erro.
- Dois tipos de conta (`escritorio.tipo`): `contador` (várias empresas) e `empresa` (um CNPJ só, foco no emissor). Toda rota que cadastra empresa chama `exigir_conta_contador`.
- Vários escritórios no mesmo SQLite; o escritório vem da sessão. Toda rota /api nova exige login automaticamente (middleware em core/seguranca.py); rota pública precisa entrar em ROTAS_PUBLICAS de propósito.
- Administração separada do sistema: telas em /admin (layout próprio), login em /admin/entrar com sessão e cookie próprios (`contask_admin`, área "admin"). Toda rota /api/admin/* só aceita essa sessão (middleware); a sessão do cliente nunca abre a administração, e vice-versa. Usuário só da administração (Administração > Administradores) não tem escritório (`escritorio_id` vazio) e nunca entra no sistema.
- API pública (`/api/v1`, app/api/publica.py): voltada ao cliente final; emite e cancela com o certificado A1 da própria empresa ou, por procuração, com o da contabilidade, como o emissor (liberado em 08/12/2026; procuração só em produção, a homologação dá E0718). Autenticada por chave de API (Bearer), sem sessão; chaves, padrões, envio mensal e registro na área Desenvolvedor (/desenvolvedor). A documentação do cliente é `frontend/src/features/desenvolvedor/conteudoApi.ts` (página /desenvolvedores e o PDF): toda mudança na API atualiza campos, exemplos e o HISTORICO na mesma rodada. O teste confere se cada rota está documentada.
- A chave-mestra é CONTASK_CHAVE_MESTRA. Sem ela a API não sobe. Testes com dados reais: use uma instância isolada (CONTASK_DADOS_DIR próprio), nunca o banco real.

## Comandos
- Backend: `.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --port 8765`
- Testes: `.venv\Scripts\python -m pytest`
- Migração do banco: `cd backend && ..\.venv\Scripts\alembic upgrade head`
- Frontend (dev): `cd frontend && npm run dev` (proxy para o backend); build: `npm run build`
- Aplicação completa: `iniciar.bat`; backup: `backup.bat`
