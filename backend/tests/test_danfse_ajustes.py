"""Total de Ajustes (Deduções/Reduções) do DANFSe nos dois leiautes (NT 008 v1.03.01)."""
from lxml import etree

from app.fiscal.danfse import X, total_ajustes
from app.fiscal.parser import NS


def _x(corpo: str) -> X:
    return X(etree.fromstring(f'<r xmlns="{NS}">{corpo}</r>'))


def test_leiaute_102_soma_valor_informado_e_calculado():
    dps = _x("<valores><vAjusteBC><vAjusteBCISSQN>100.00</vAjusteBCISSQN></vAjusteBC></valores>")
    vals = _x("<vCalcAjusteBCISSQN>25.50</vCalcAjusteBCISSQN>")
    assert total_ajustes(dps, vals) == "125.50"


def test_leiaute_102_so_calculado_por_percentual():
    assert total_ajustes(_x(""), _x("<vCalcAjusteBCISSQN>30.00</vCalcAjusteBCISSQN>")) == "30.00"


def test_leiaute_101_continua_lendo_vdedred():
    dps = _x("<valores><vDedRed><vDR>40.00</vDR></vDedRed></valores>")
    assert total_ajustes(dps, _x("")) == "40.00"
    assert total_ajustes(_x(""), _x("<vCalcDR>12.00</vCalcDR>")) == "12.00"


def test_sem_ajuste():
    assert total_ajustes(_x(""), _x("")) is None
