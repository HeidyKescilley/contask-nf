"""Configuração da aplicação. Valores podem ser sobrescritos por variáveis CONTASK_* ou .env na raiz."""
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parents[3]


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CONTASK_", env_file=RAIZ / ".env", extra="ignore")

    host: str = "127.0.0.1"
    porta: int = 8765
    dados_dir: Path = RAIZ / "dados"
    # Pasta dos backups (só no servidor): vigiada por app.jobs.alertas. Vazio: sem vigia
    backups_dir: Path | None = None
    frontend_dist: Path = RAIZ / "frontend" / "dist"
    # Origens extras aceitas (ex.: servidor do Vite em desenvolvimento)
    origens_extras: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Chave-mestra Fernet em base64. Sem ela a API não sobe.
    chave_mestra: SecretStr | None = None
    # Domínio único, separado por vírgula. Vazio = só localhost.
    hosts: str = ""
    sessao_dias: int = 14
    # Cadastro de escritório: aberto (instalação local) | convite (servidor na internet) | fechado
    cadastro: str = "aberto"
    cookie_secure: bool = False  # CONTASK_COOKIE_SECURE: cookie Secure só no HTTPS
    # Limite mensal de XMLs novos baixados (0 = sem limite). A carga inicial do histórico não conta.
    limite_xmls_mes: int = 0
    # Teste grátis: a contabilidade e mais 1 empresa, com a busca completa das notas. O XML avulso
    # fica fechado (o PDF abre para ver), com uma exportação de até `teste_max_dias_exportacao` dias.
    teste: bool = False
    teste_max_empresas: int = 1
    teste_max_exportacoes: int = 1
    teste_max_dias_exportacao: int = 30
    teste_max_emissoes: int = 1  # NFS-e que o teste grátis pode emitir
    # Servidor online: o teste do escritório (situação "teste") libera tudo até teste_ate, sem os limites acima
    teste_completo: bool = False
    # Dias de teste de quem se cadastra pela tela (0 = a conta nasce ativa, como na instalação local)
    cadastro_teste_dias: int = 0
    # Dias do teste grátis criado pelo formulário do site (tudo liberado; depois, o acesso trava)
    lead_teste_dias: int = 14
    # Emissor de NFS-e: falso = produção restrita (homologação, sem valor fiscal). Ligar só com
    # liberação expressa de quem é dono do projeto (CONTASK_EMISSOR_PRODUCAO=true).
    emissor_producao: bool = False
    # Emissor de NF-e/NFC-e: falso = homologação da SEFAZ (sem valor fiscal). Ligar só com
    # liberação expressa de quem é dono do projeto (CONTASK_NFE_PRODUCAO=true).
    nfe_producao: bool = False
    # Leiaute da DPS em produção (nt004 | nt009). Se a Sefin recusar o XML por esquema, o motor tenta o
    # outro leiaute e grava o que foi aceito em dados/leiaute_producao.txt, que vale mais que esta opção.
    leiaute_producao: str = "nt004"
    # Site de vendas (origem do formulário de teste grátis) e endereço do sistema nos e-mails
    site_url: str = ""
    app_url: str = ""
    # E-mail do sistema (SMTP com SSL). Sem smtp_host, os e-mails ficam pendentes no painel.
    smtp_host: str = ""
    smtp_porta: int = 465
    smtp_usuario: str = ""
    smtp_senha: SecretStr | None = None
    email_remetente: str = ""
    email_nome: str = "Contask NF"
    # Gerador oficial do DANFSe da Receita (contêiner interno). Vazio: só o gerador próprio.
    danfse_url: str = ""
    # WhatsApp pela Evolution API (app/core/whatsapp.py), para os avisos das notas recorrentes. Sem os três, o
    # canal WhatsApp aparece como "em breve" e nada é enviado. A chave fica em segredos/evolution.env no servidor.
    evolution_url: str = ""
    evolution_chave: SecretStr | None = None
    evolution_instancia: str = ""
    # Para onde a Evolution manda as mensagens recebidas (atendimento da Luiza). No servidor, pela rede interna:
    # http://contask-app:8765/api/publico/whatsapp. Vazio: usa CONTASK_APP_URL.
    evolution_webhook_url: str = ""
    # Mensalidade pelo Asaas (app/pagamento). Sem a chave, a tela de assinatura mostra o contato do suporte.
    asaas_chave: SecretStr | None = None
    asaas_ambiente: str = "sandbox"  # sandbox (testes, sem dinheiro de verdade) | producao
    # Token que o Asaas manda no cabeçalho asaas-access-token do webhook (32 a 255 caracteres)
    asaas_webhook_token: SecretStr | None = None
    # Dias depois do vencimento até o acesso travar, quando a mensalidade pelo Asaas não foi paga
    pagamento_tolerancia_dias: int = 5
    # Reforma tributária, Check-up de fornecedor: chave gratuita da API do Portal da Transparência (CEIS e CNEP).
    # Vazio: o fator "sanções" aparece como não consultado.
    transparencia_chave: SecretStr | None = None
    # Certidão (CND) automática pela FiscalAPI (app/reforma/cnd.py). Sem a chave, o check-up fica sem nota e o
    # teste grátis do produto só da reforma não abre.
    fiscalapi_chave: SecretStr | None = None
    # Produto só da reforma: endereço próprio (reforma.contasknf.com.br); vazio = o mesmo do sistema
    reforma_url: str = ""
    reforma_teste_dias: int = 14

    # Motor de busca
    adn_url: str = "https://adn.nfse.gov.br"
    fila_ativa: bool = True
    # Notas de entrada (NF-e) pela SEFAZ: 1 produção, 2 homologação. Só roda nas empresas com captura_nfe.
    entradas_ambiente: int = 1
    entradas_intervalo_min: int = 10
    # Busca das NFS-e direto no ISSNet do DF (só leitura), depois da busca no ADN
    issnet_busca: bool = True
    issnet_pausa: float = 0.4
    max_buscas: int = 2
    pausa_paginas: float = 1.5
    intervalo_busca_h: float = 6.0
    buscar_ao_abrir: bool = True
    # CONTASK_STATUS_NFSE: verifica a cada minuto se ADN, Sefin Nacional e portal estão no ar (bolinha do topo)
    status_nfse: bool = True

    @property
    def db_url(self) -> str:
        return f"sqlite:///{(self.dados_dir / 'contask.db').as_posix()}"

    @property
    def lista_hosts(self) -> list[str]:
        return [h.strip().lower() for h in self.hosts.split(",") if h.strip()]

    @property
    def hosts_permitidos(self) -> set[str]:
        hosts = {f"127.0.0.1:{self.porta}", f"localhost:{self.porta}", "127.0.0.1", "localhost"}
        hosts.update(self.lista_hosts)
        return hosts

    @property
    def origens_permitidas(self) -> set[str]:
        base = {f"http://127.0.0.1:{self.porta}", f"http://localhost:{self.porta}"}
        for h in self.lista_hosts:
            base.add(f"https://{h}")
        return base | set(self.origens_extras)

    @property
    def origem_site(self) -> str | None:
        """Origem do site de vendas: só pode chamar as rotas públicas do formulário (ROTAS_SITE)."""
        return self.site_url.rstrip("/").lower() or None


@lru_cache
def config() -> Config:
    return Config()
