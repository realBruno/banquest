"""Trocar nos dados o que o leitor melhorado leu de outro jeito. Provas inventadas (as de test_atualizar_textos)."""

import json

import pytest

from programa.regras import bancas, classificador, trocar_leitura
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso
from testes.test_atualizar_textos import _lida, _questao

VENTO = "Na praia da Vila Inventada venta mais de tarde do que de manhã."
RABIOLA = "A rabiola de papel de seda pesa menos do que a de plástico."


@pytest.fixture
def pastas(tmp_path):
    """Duas pastas de provas lidas: a de antes e a de agora."""

    def gravar(qual, lida):
        destino = tmp_path / qual / "fcc" / "lidas"
        (destino / "imagens").mkdir(parents=True, exist_ok=True)
        (destino / "pipas1.json").write_text(json.dumps(lida), encoding="utf8")
        return tmp_path / qual

    return gravar


def _com_texto(conteudo, **questoes):
    campos = {n: {"texto": "1"} for n in (4, 5)}
    for q, mudar in questoes.items():
        campos.setdefault(int(q[1:]), {}).update(mudar)
    return _lida(questoes=campos, textos={"1": {"conteudo": conteudo, "imagens": []}})


@pytest.fixture
def antes(con, pasta, pastas):
    """A leitura antiga pôs o texto errado nas questões 4 e 5 e cortou o enunciado da 7."""
    fontes = pastas("antes", _com_texto(VENTO, q7={"enunciado": "Sobre a pipa"}))
    bancas.trazer(con, pasta, fontes, "fcc", modelo=classificador.Classificador())
    return fontes


def test_texto_errado_e_enunciado_cortado_ganham_a_leitura_nova(con, pasta, pastas, antes):
    codigos = [_questao(con, n)["codigo"] for n in (4, 5, 7)]
    resumo, relatorio = trocar_leitura.trocar(con, pasta, antes, pastas("agora", _com_texto(RABIOLA)), "fcc")
    q4, q5, q7 = (_questao(con, n) for n in (4, 5, 7))
    assert [q["codigo"] for q in (q4, q5, q7)] == codigos and q7["alterada_em"] == q7["criada_em"]
    assert q4["conteudo"] == q5["conteudo"] == RABIOLA and q4["texto"] == q5["texto"]
    assert q7["enunciado"] == "Sobre a pipa número 7, é correto dizer que voa" and q7["conteudo"] is None
    alternativas = [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigos[2],))]
    assert q7["impressao"] == bancas.impressao("multipla", q7["enunciado"], alternativas)
    assert con.execute("SELECT count(*) FROM texto_associado WHERE conteudo = ?", (VENTO,)).fetchone()[0] == 0
    assert (resumo["provas"], resumo["enunciados"], resumo["textos"]) == (1, 1, 2)
    assert relatorio == [("Pipeiro/prova.pdf", ["questões 4 (texto), 5 (texto), 7 (enunciado)"])]
    # De novo: nada muda.
    resumo, relatorio = trocar_leitura.trocar(con, pasta, antes, pastas("agora", _com_texto(RABIOLA)), "fcc")
    assert not relatorio and set(resumo.values()) == {0}


def test_o_que_foi_corrigido_nos_dados_depois_fica(con, pasta, pastas, antes):
    q4, q7 = _questao(con, 4), _questao(con, 7)
    with gravacao(con):
        con.execute("UPDATE questao SET enunciado = 'Sobre a pipa sete, já corrigida' WHERE codigo = ?", (q7["codigo"],))
        con.execute("UPDATE questao SET alterada_em = '2027-01-01T10:00:00' WHERE codigo = ?", (q4["codigo"],))
    resumo, _ = trocar_leitura.trocar(con, pasta, antes, pastas("agora", _com_texto(RABIOLA)), "fcc")
    assert _questao(con, 7)["enunciado"] == "Sobre a pipa sete, já corrigida"
    assert _questao(con, 4)["conteudo"] == VENTO and _questao(con, 5)["conteudo"] == RABIOLA
    assert (resumo["textos"], resumo["mudadas_por_voce"], resumo["corrigidas_depois"]) == (1, 1, 1)


def test_sem_as_duas_leituras_nada_muda(con, pasta, antes, tmp_path):
    with pytest.raises(ErroDeUso):
        trocar_leitura.trocar(con, pasta, tmp_path / "nenhuma", antes, "fcc")


@pytest.fixture
def duas_provas(con, pasta, tmp_path):
    """Duas provas do mesmo concurso com as mesmas questões; na leitura antiga, a segunda (pipas2) tem a 9 no lugar da 3."""

    def gravar(qual, da_segunda):
        destino = tmp_path / qual / "fcc" / "lidas"
        (destino / "imagens").mkdir(parents=True, exist_ok=True)
        for nome, lida in (("pipas1", _lida()), ("pipas2", _lida(questoes=da_segunda, cargo_pagina="Bandeireiro") | {"externa": "fcc:pipas2"})):
            (destino / f"{nome}.json").write_text(json.dumps(lida), encoding="utf8")
        return tmp_path / qual

    return gravar


def _da_segunda(con, numero):
    return con.execute(
        "SELECT q.* FROM questao q JOIN questao_prova qp ON qp.questao = q.codigo JOIN prova p ON p.id = qp.prova WHERE p.externa = 'fcc:pipas2' AND qp.numero = ?", (numero,)
    ).fetchone()


def test_prova_com_o_numero_trocado_se_separa_da_outra(con, pasta, duas_provas):
    outra = {"enunciado": "A cor do carretel inventado, segundo o manual do pipeiro, deve ser", "alternativas": ["azul", "verde", "roxa", "branca", "cinza"]}
    antes = duas_provas("antes", {})
    bancas.trazer(con, pasta, antes, "fcc", modelo=classificador.Classificador())
    q3 = _questao(con, 3)
    assert _da_segunda(con, 3)["codigo"] == q3["codigo"]  # as duas provas dividem a questão
    resumo, relatorio = trocar_leitura.trocar(con, pasta, antes, duas_provas("agora", {3: outra}), "fcc")
    nova = _da_segunda(con, 3)
    assert nova["codigo"] != q3["codigo"] and nova["enunciado"] == outra["enunciado"] and nova["resposta"] == q3["resposta"] and nova["no"] is None
    assert [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (nova["codigo"],))] == outra["alternativas"]
    assert _questao(con, 3)["enunciado"] == q3["enunciado"] and nova["oculta"] == 0 and nova["prova_ref"] > 0
    assert (resumo["separadas"], resumo["enunciados"]) == (1, 0) and "3 (separada)" in relatorio[0][1][0]
    # De novo: nada muda.
    assert not trocar_leitura.trocar(con, pasta, antes, duas_provas("agora", {3: outra}), "fcc")[1]


def test_a_que_vira_outra_questao_volta_para_a_fila(con, pasta, pastas, antes):

    with gravacao(con):
        no = con.execute("INSERT INTO no (pai, nome, chave, ordem) VALUES (NULL, ?, ?, 1)", ("Pipas", "pipas")).lastrowid
        con.execute("UPDATE questao SET no = ? WHERE codigo = ?", (no, _questao(con, 2)["codigo"]))
    outra = {"enunciado": "O carretel inventado, segundo o manual do bandeireiro da vila, deve", "alternativas": ["girar", "parar", "voar", "cair", "sumir"]}
    lida = _com_texto(VENTO, q7={"enunciado": "Sobre a pipa"}, q2=outra)
    resumo, _ = trocar_leitura.trocar(con, pasta, antes, pastas("agora", lida), "fcc")
    q2 = _questao(con, 2)
    assert q2["enunciado"] == outra["enunciado"] and q2["no"] is None and resumo["outra_questao"] == 1


def test_completar_traz_so_as_questoes_que_faltavam(con, pasta, tmp_path):
    destino = tmp_path / "fontes" / "fcc" / "lidas"
    (destino / "imagens").mkdir(parents=True)
    inteira = _lida()
    (destino / "pipas1.json").write_text(json.dumps(inteira | {"questoes": [q for q in inteira["questoes"] if q["numero"] != 4]}), encoding="utf8")
    bancas.trazer(con, pasta, tmp_path / "fontes", "fcc", modelo=classificador.Classificador())
    (destino / "pipas1.json").write_text(json.dumps(inteira), encoding="utf8")
    antes = {r[0]: r[1] for r in con.execute("SELECT numero, questao FROM questao_prova")}
    assert 4 not in antes and bancas.trazer(con, pasta, tmp_path / "fontes", "fcc", modelo=classificador.Classificador())[0]["questoes"] == 0
    resumo, relatorio = bancas.trazer(con, pasta, tmp_path / "fontes", "fcc", modelo=classificador.Classificador(), completar=True)
    assert (resumo["provas"], resumo["questoes"], resumo["completadas"]) == (0, 1, 1) and "faltavam as questões 4" in relatorio[0][1][0]
    agora = {r[0]: r[1] for r in con.execute("SELECT numero, questao FROM questao_prova ORDER BY ordem")}
    assert list(agora) == list(range(1, 11)) and antes.items() <= agora.items() and _questao(con, 4)["enunciado"].startswith("Sobre a pipa número 4")
    assert bancas.trazer(con, pasta, tmp_path / "fontes", "fcc", modelo=classificador.Classificador(), completar=True)[0]["completadas"] == 0


def test_o_nome_da_prova_acompanha_a_leitura_mas_o_que_voce_escreveu_fica(con, pasta, pastas, antes):
    era = dict(con.execute("SELECT * FROM prova").fetchone())
    agora = pastas("agora", _com_texto(VENTO, q7={"enunciado": "Sobre a pipa"}) | {"concurso": "Fábrica Municipal de Pipas - FMP", "cargo_pagina": "Pipeiro-Chefe"})
    resumo, _ = trocar_leitura.trocar(con, pasta, antes, agora, "fcc")
    depois = dict(con.execute("SELECT * FROM prova").fetchone())
    assert (depois["orgao"], depois["cargo"]) == ("Fábrica Municipal de Pipas", "Pipeiro-Chefe") and "Pipeiro-Chefe" in depois["nome"] and "pipeiro-chefe" in depois["busca"]
    assert resumo["nomes"] == 1 and depois["ano"] == era["ano"] and depois["externa"] == era["externa"]
    # Você deu outro nome: fica o seu.
    with gravacao(con):
        con.execute("UPDATE prova SET orgao = ?, cargo = ?, nome = 'A minha prova', ano = ?", (era["orgao"], era["cargo"], era["ano"]))
    assert trocar_leitura.trocar(con, pasta, antes, agora, "fcc")[0]["nomes"] == 0
    assert con.execute("SELECT nome FROM prova").fetchone()[0] == "A minha prova"


def test_as_mesmas_letras_com_outros_sinais_tambem_mudam(con, pasta, pastas):
    antes = pastas("antes", _com_texto("Se P ÷ Q, a pipa voa a !2 graus.", q7={"enunciado": "A linha da pipa tem 3 $ de comprimento, ou x # 5"}))
    bancas.trazer(con, pasta, antes, "fcc", modelo=classificador.Classificador())
    with gravacao(con):  # os traços de união e as marcas não são outra leitura
        con.execute("UPDATE questao SET enunciado = 'A **linha** da pipa  tem 3 $ de comprimento, ou x # 5' WHERE codigo = ?", (_questao(con, 7)["codigo"],))
    novo = _com_texto("Se P → Q, a pipa voa a −2 graus.", q7={"enunciado": "A linha da pipa tem 3 ≥ de comprimento, ou x ≤ 5"})
    resumo, _ = trocar_leitura.trocar(con, pasta, antes, pastas("agora", novo), "fcc")
    assert _questao(con, 4)["conteudo"] == "Se P → Q, a pipa voa a −2 graus." and _questao(con, 7)["enunciado"].endswith("ou x ≤ 5")
    assert (resumo["enunciados"], resumo["textos"], resumo["separadas"], resumo["outra_questao"]) == (1, 2, 0, 0)
    resumo, relatorio = trocar_leitura.trocar(con, pasta, antes, pastas("agora", novo), "fcc")
    assert not relatorio and set(resumo.values()) == {0}


def test_a_figura_que_nao_era_da_questao_sai(con, pasta, pastas):
    lida = _lida(questoes={7: {"enunciado": "A pipa sete voa\n[figura 1]", "imagens": ["a.png"]}})
    antes, agora = pastas("antes", lida), pastas("agora", _lida(questoes={7: {"enunciado": "A pipa sete voa"}}))
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 40
    (antes / "fcc" / "lidas" / "imagens" / "a.png").write_bytes(png)
    bancas.trazer(con, pasta, antes, "fcc", modelo=classificador.Classificador())
    codigo = _questao(con, 7)["codigo"]
    assert con.execute("SELECT count(*) FROM imagem WHERE questao = ?", (codigo,)).fetchone()[0] == 1
    resumo, _ = trocar_leitura.trocar(con, pasta, antes, agora, "fcc")
    assert resumo["enunciados"] == 1 and _questao(con, 7)["enunciado"] == "A pipa sete voa"
    assert con.execute("SELECT count(*) FROM imagem WHERE questao = ?", (codigo,)).fetchone()[0] == 0
