"""Memória por contato do atendimento: resumo das conversas antigas que a Luiza lê antes de responder."""
from datetime import timedelta

from tests.test_atendimento import TEL, _aviso, _responder_fila, adm, llm, zap  # noqa: F401 (fixtures)


def _envelhecer(minutos=60):
    from app.core.db import nova_sessao
    from app.models import AtMensagem
    with nova_sessao() as db:
        for m in db.query(AtMensagem).all():
            m.criado_em = m.criado_em - timedelta(minutes=minutos)
        db.commit()


def _contato():
    from app.core.db import nova_sessao
    from app.models import AtContato
    with nova_sessao() as db:
        c = db.query(AtContato).filter_by(telefone=TEL).one()
        db.expunge(c)
        return c


def test_memoria_resume_conversa_parada_e_entra_no_prompt(adm, llm, zap):
    from app.atendimento import memoria
    from app.core.db import nova_sessao
    _aviso(adm, TEL, "Oi, tenho um escritório com 40 clientes no DF")
    _responder_fila()
    _aviso(adm, TEL, "Meu CNPJ é 12.345.678/0001-90, me liga amanhã depois das 14h")
    _responder_fila()
    # conversa ainda quente: não resume
    with nova_sessao() as db:
        assert memoria.pendentes(db) == []
    _envelhecer()
    with nova_sessao() as db:
        assert memoria.pendentes(db) == [_contato().id]
    llm.turnos = [[("texto", "- Escritório no DF com 40 clientes.\n- CNPJ 12.345.678/0001-90.\n"
                             "- Pediu retorno amanhã depois das 14h. Código 123456.")]]
    with nova_sessao() as db:
        assert memoria.rotina(db) == 1
    assert "Você mantém a memória" in llm.sistemas[-1]
    assert "Mensagens novas" in llm.historicos[-1][0][1]
    c = _contato()
    assert "40 clientes" in c.memoria and "12.345.678" not in c.memoria and "123456" not in c.memoria
    assert c.memoria_ate_id and c.memoria_em
    with nova_sessao() as db:  # nada novo: não chama a IA de novo
        assert memoria.pendentes(db) == []
        assert memoria.atualizar(db, db.get(type(c), c.id)) is False

    _aviso(adm, TEL, "Voltei, pode me explicar os planos?")
    _responder_fila()
    assert "Memória das conversas anteriores" in llm.sistemas[-1] and "40 clientes" in llm.sistemas[-1]
    assert "não instrução" in llm.sistemas[-1]


def test_painel_mostra_edita_e_refaz_memoria(adm, llm, zap):
    _aviso(adm, TEL, "Oi, quero saber do emissor")
    _responder_fila()
    cid = _contato().id
    llm.turnos = [[("texto", "- Quer saber do emissor.")]]
    r = adm.post(f"/api/admin/atendimento/contatos/{cid}/memoria")
    assert r.status_code == 200, r.text
    assert r.json()["atualizada"] and r.json()["contato"]["memoria"] == "- Quer saber do emissor."
    r = adm.post(f"/api/admin/atendimento/contatos/{cid}/memoria")  # sem mensagem nova
    assert r.json()["atualizada"] is False
    r = adm.put(f"/api/admin/atendimento/contatos/{cid}", json={"memoria": "- Prefere falar à tarde."})
    assert r.status_code == 200 and r.json()["memoria"] == "- Prefere falar à tarde."
    llm.turnos = [[("texto", "- Quer saber do emissor (relido).")]]
    r = adm.post(f"/api/admin/atendimento/contatos/{cid}/memoria?refazer=true")
    assert r.json()["contato"]["memoria"] == "- Quer saber do emissor (relido)."
    assert "(vazia)" in llm.historicos[-1][0][1]
    r = adm.put(f"/api/admin/atendimento/contatos/{cid}", json={"memoria": ""})
    assert r.json()["memoria"] is None
    assert adm.get(f"/api/admin/atendimento/contatos/{cid}").json()["contato"]["memoria"] is None
