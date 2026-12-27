"""Erros achados na revisão do código de 23/12/2026, um teste para cada. Só as regras, sem as telas."""

from datetime import date

import pytest

from programa.regras import cadernos, estatisticas, filtro, provas, resolucao, respostas, revisao, simulados
from programa.regras.erros import ErroDeUso
from testes import fabrica

INICIO = 1000.0


def apagar_prova(con, prova):
    provas.excluir(con, prova)
    perdas = provas.perdas(con, prova)
    provas.apagar_de_vez(con, prova, provas.PALAVRA_APAGAR, {c: perdas[c] for c in ("questoes", "respostas")})


# Simulados


def simulado(con, prova, quantas=5):
    s = simulados.criar(con, {"tipo": "prova", "prova": prova}, "Simulado inventado", 3600)
    return s, simulados.comecar(con, s, agora=INICIO)


def test_simulado_se_entrega_mesmo_com_a_alternativa_marcada_apagada_no_meio(con):
    prova, codigos = fabrica.prova(con, 5)
    _, t = simulado(con, prova)
    simulados.marcar(con, t, 0, "E", agora=INICIO + 1)
    simulados.marcar(con, t, 1, "C", agora=INICIO + 1)  # a certa da questão 2
    con.execute("DELETE FROM alternativa WHERE questao = ? AND letra = 'E'", (codigos[0],))
    r = simulados.entregar(con, t, agora=INICIO + 10)
    assert r["nota"] == 20  # 1 certa em 5; a da alternativa que sumiu ficou em branco
    assert [x[0] for x in con.execute("SELECT questao FROM resposta")] == [codigos[1]]
    assert simulados.listar(con)["simulados"][0]["tentativas"][0]["situacao"] == "entregue"


def test_simulado_continua_quando_uma_questao_e_apagada_de_vez(con):
    fica, codigos = fabrica.prova(con, 4)
    sai, (apagada,) = fabrica.prova(con, 1, lista=[fabrica.questao(9)], nome="Outra prova")
    (caderno,) = cadernos.criar(con, "Dois", [{"tipo": "codigos", "codigos": [codigos[0], apagada, codigos[1]]}], organizacao="prova")
    s = simulados.criar(con, {"tipo": "caderno", "caderno": caderno}, "Com buraco", 3600)
    t = simulados.comecar(con, s, agora=INICIO)
    apagar_prova(con, sai)
    e = simulados.estado(con, t, agora=INICIO + 1)
    assert e["total"] == 2 and [m["posicao"] for m in e["mapa"]] == [0, 1]
    assert [simulados.questao(con, t, n)["codigo"] for n in (0, 1)] == [m["codigo"] for m in e["mapa"]]
    simulados.sinal(con, t, 1, agora=INICIO + 2)
    r = simulados.entregar(con, t, agora=INICIO + 3)
    assert [q["posicao"] for q in r["questoes"]] == [0, 1]


def test_simulado_com_nome_que_nao_e_texto_explica_o_erro(con):
    prova, _ = fabrica.prova(con, 2)
    with pytest.raises(ErroDeUso):
        simulados.criar(con, {"tipo": "prova", "prova": prova}, 12, 3600)


# Cadernos


def test_corte_pega_as_primeiras_na_ordem_da_organizacao(con):
    """A prova de 2019 foi gravada depois da de 2025: com 3 questões por ano, entram as de 2019."""
    nova, da_nova = fabrica.prova(con, 3, ano=2025)
    velha, da_velha = fabrica.prova(con, 3, ano=2019, nome="Prova antiga")
    origem = [{"tipo": "codigos", "codigos": da_nova + da_velha}]
    (caderno,) = cadernos.criar(con, "Primeiras", origem, quantidade=3, organizacao="ano")
    assert cadernos.codigos_do_caderno(con, caderno) == da_velha
    serie = cadernos.criar(con, "Série", origem, quantidade=3, organizacao="ano", serie=True)
    assert [cadernos.codigos_do_caderno(con, c) for c in serie] == [da_velha, da_nova]


def test_serie_grande_demais_e_recusada_com_explicacao(con, monkeypatch):
    prova, _ = fabrica.prova(con, 6)
    monkeypatch.setattr(cadernos, "MAXIMO_DA_SERIE", 5)
    with pytest.raises(ErroDeUso) as erro:
        cadernos.criar(con, "Muitos", [{"tipo": "prova", "prova": prova}], quantidade=1, serie=True)
    assert "6 cadernos" in erro.value.houve
    assert con.execute("SELECT count(*) FROM caderno").fetchone()[0] == 0


def test_origem_por_codigos_nao_repete_e_guarda_a_ordem(con):
    _, codigos = fabrica.prova(con, 3)
    pedidos = [codigos[2], codigos[0], codigos[2], True, "x", codigos[1]]
    (limpo,) = cadernos._conferir_origem([{"tipo": "codigos", "codigos": pedidos}])
    assert limpo["codigos"] == [codigos[2], codigos[0], codigos[1]]


def test_enviar_so_algumas_das_pendentes(con):
    prova, codigos = fabrica.prova(con, 3)
    (caderno,) = cadernos.criar(con, "Pendentes", [{"tipo": "prova", "prova": prova}])
    for c in codigos:
        resolucao.marcar(con, caderno, c, "A")
    feitas = resolucao.enviar_pendentes(con, caderno, [codigos[1]])["respostas"]
    assert list(feitas) == [codigos[1]]


# Estatísticas


@pytest.mark.parametrize("de, ate", [("0202-12-01", "2025-12-23"), ("2025-12-01", "9999-12-31")])
def test_ano_digitado_errado_nao_gera_um_grafico_gigante(con, de, ate):
    _, (codigo, *_) = fabrica.prova(con, 2)
    for dia in ("2025-12-10", "2025-12-12"):
        respostas.registrar(con, codigo, "B", data=f"{dia}T12:00:00-03:00")
    r = estatisticas.evolucao(con, {"periodo": "intervalo", "de": de, "ate": ate}, hoje_=date(2025, 12, 23))
    assert [d["dia"] for d in r["dias"]] == ["2025-12-10", "2025-12-11", "2025-12-12"]


# Revisão


def test_sessao_de_revisao_pula_a_questao_apagada_de_vez(con):
    _, (a, b) = fabrica.prova(con, 2)
    sai, (apagada,) = fabrica.prova(con, 1, lista=[fabrica.questao(9)], nome="Outra prova")
    revisao.iniciar(con, [a, apagada, b])
    apagar_prova(con, sai)
    s = revisao.sessao(con)
    assert s["questoes"] == [a, b] and s["total"] == 2
    assert revisao.ir(con, 5)["posicao"] == 1
    assert revisao.responder(con, b, "A")["sessao"]["posicao"] == 1


def test_sessao_de_revisao_acaba_se_todas_as_questoes_sumiram(con):
    prova, codigos = fabrica.prova(con, 2)
    revisao.iniciar(con, codigos)
    apagar_prova(con, prova)
    assert revisao.sessao(con) is None


# Pedidos malformados viram um aviso claro, e não um erro interno


@pytest.mark.parametrize("criterios", [
    {"formato": ["objetivas"]}, {"formato": "objetivas", "tipos": [["multipla"]]}, {"formato": "objetivas", "excluir": [{}]},
])
def test_filtro_malformado_e_recusado(criterios):
    with pytest.raises(ErroDeUso):
        filtro.conferir(criterios)


def test_quantidade_com_linha_que_nao_existe_e_recusada(con):
    fabrica.prova(con, 2)
    with pytest.raises(ErroDeUso):
        filtro.gerar(con, {"formato": "objetivas", "bancas": ["Banca Fictícia"]}, "Caderno", quantidades_={"abc": 1})
