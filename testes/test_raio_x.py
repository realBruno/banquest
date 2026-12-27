"""O raio-X da banca, pelas regras."""

import pytest

from programa.regras import arvore, cadernos, raio_x
from programa.regras.erros import ErroDeUso
from testes import fabrica
from testes.test_espacada import responder


def acervo(con):
    """Banca Um: 2 provas (2023 e 2024), com 6 de Direito (4 de Atos, 1 funda) e 2 de Lógica. Banca Dois: 1 prova."""
    direito = arvore.criar(con, "Direito")[0]
    atos = arvore.criar(con, "Atos", direito)[0]
    funda = arvore.criar(con, "Anulação", atos)[0]
    contratos = arvore.criar(con, "Contratos", direito)[0]
    logica = arvore.criar(con, "Lógica")[0]
    p1, a = fabrica.prova(con, 4, no=atos, banca="Um", ano=2023, cargo="Agente de Polícia", orgao="PC Inventada")
    p2, b = fabrica.prova(con, lista=[fabrica.questao(n) for n in range(11, 15)], no=logica, banca="Um", ano=2024, cargo="Escrivão", orgao="PC Inventada")
    fabrica.prova(con, lista=[fabrica.questao(n) for n in range(21, 24)], no=direito, banca="Dois", ano=2024, cargo="Agente", orgao="Outro")
    con.execute("UPDATE questao SET no = ? WHERE codigo = ?", (funda, a[3]))
    con.executemany("UPDATE questao SET no = ? WHERE codigo = ?", [(contratos, b[0]), (direito, b[1])])
    # A mesma questão nas duas provas: conta uma vez no total e uma em cada ano.
    fabrica.ligar(con, p2, a[0], 15)
    con.commit()
    return {"direito": direito, "atos": atos, "contratos": contratos, "logica": logica, "a": a, "b": b}


@pytest.mark.criterio("PLANO.md#etapa-9", 8)
def test_conta_por_materia_e_assunto_sem_repetir(con):
    x = acervo(con)
    r = raio_x.montar(con, {"banca": "Um"})
    assert (r["questoes"], r["provas"], r["orgaos"], r["de"], r["ate"], r["por_prova"]) == (8, 2, 1, 2023, 2024, 4.5)
    assert [(l["nome"], l["questoes"], l["parte"], l["provas"], l["por_prova"]) for l in r["linhas"]] == [
        ("Direito", 6, 75.0, 2, 3.5), ("Lógica", 2, 25.0, 1, 2.0)]
    direito = r["linhas"][0]
    assert [(a["nome"], a["questoes"], a["parte"], a["provas"]) for a in direito["assuntos"]] == [("Atos", 4, 66.7, 2), ("Contratos", 1, 16.7, 1)]
    assert r["com_assunto"] == 5
    assert r["anos"] == [{"ano": 2023, "questoes": 4}, {"ano": 2024, "questoes": 5}]
    assert direito["anos"] == [100.0, 60.0] and r["linhas"][1]["anos"] == [0, 40.0]
    assert x


@pytest.mark.criterio("PLANO.md#etapa-9", 9)
def test_recorte_por_cargo_orgao_e_ano(con):
    acervo(con)
    assert raio_x.montar(con, {"cargo": "policia agente"})["provas"] == 1  # sem acento e em qualquer ordem
    assert raio_x.montar(con, {"cargo": "agente"})["provas"] == 2
    assert raio_x.montar(con, {"orgao": "pc", "de": 2024})["provas"] == 1
    vazio = raio_x.montar(con, {"banca": "Três"})
    assert (vazio["questoes"], vazio["linhas"], vazio["de"]) == (0, [], None)
    for ruim in ({"de": 2025, "ate": 2020}, {"de": "2020"}, {"cargo": 3}):
        with pytest.raises(ErroDeUso):
            raio_x.montar(con, ruim)


def test_o_meu_acerto_e_as_ocultas_e_discursivas_ficam_de_fora(con):
    x = acervo(con)
    for q, acerto in zip(x["a"][:3], (True, True, False)):
        responder(con, q, acerto)
    con.execute("UPDATE questao SET oculta = 1 WHERE codigo = ?", (x["b"][3],))
    r = raio_x.montar(con, {"banca": "Um"})
    assert (r["linhas"][0]["acerto"], r["linhas"][0]["respostas"]) == (66.7, 3)
    assert r["linhas"][0]["assuntos"][0]["acerto"] == 66.7 and r["linhas"][1]["acerto"] is None
    assert r["linhas"][1]["questoes"] == 1


def test_sem_materia_aparece(con):
    fabrica.prova(con, 2, banca="Um")
    r = raio_x.montar(con, {"banca": "Um"})
    assert (r["linhas"][0]["nome"], r["sem_materia"], r["com_assunto"]) == ("Sem matéria", 2, 0)


@pytest.mark.criterio("PLANO.md#etapa-9", 10)
def test_caderno_com_questoes_sorteadas_do_recorte(con):
    x = acervo(con)
    recorte = {"banca": "Um"}
    responder(con, x["a"][0], False)
    assert raio_x.quantas(con, recorte, x["direito"], "todas") == {"total": 6}
    assert raio_x.quantas(con, recorte, x["direito"], "nao_resolvidas") == {"total": 5}
    assert raio_x.quantas(con, recorte, None, "erradas") == {"total": 1}
    feito = raio_x.caderno(con, recorte, x["atos"], "nao_resolvidas", 2, "Atos da Um")
    dentro = cadernos.codigos_do_caderno(con, feito["caderno"])
    assert len(dentro) == feito["questoes"] == 2 and set(dentro) <= set(x["a"][1:])
    for argumentos in ((x["atos"], "todas", 0), (999, "todas", 5), (x["atos"], "outras", 5), (x["logica"], "erradas", 5)):
        with pytest.raises(ErroDeUso):
            raio_x.caderno(con, recorte, *argumentos, "Nome")


def test_bancas_da_maior_para_a_menor(con):
    acervo(con)
    assert [(b["nome"], b["provas"], b["questoes"]) for b in raio_x.valores(con)["bancas"]] == [("Um", 2, 8), ("Dois", 1, 3)]
