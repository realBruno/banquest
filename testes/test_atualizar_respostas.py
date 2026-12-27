"""As respostas dos dados, conferidas com o gabarito das provas lidas. Provas inventadas."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from programa.regras import anterior, atualizar_respostas, bancas, classificador, respostas
from programa.regras.erros import ErroDeUso
from programa.regras.banco import gravacao
from testes import projeto_anterior
from testes.test_atualizar_textos import _lida, _questao


@pytest.fixture
def gravar(con, pasta, tmp_path):
    """A prova trazida com o gabarito velho; devolve a função que grava a leitura nova."""
    destino = tmp_path / "fontes" / "fcc" / "lidas"
    (destino / "imagens").mkdir(parents=True)

    def gravar(lida, nome="pipas1"):
        (destino / f"{nome}.json").write_text(json.dumps(lida), encoding="utf8")
        return tmp_path / "fontes"

    bancas.trazer(con, pasta, gravar(_lida()), "fcc", modelo=classificador.Classificador())
    return gravar


def test_gabarito_novo_muda_e_anula(con, pasta, gravar):
    velhas = {n: _questao(con, n)["resposta"] for n in range(1, 11)}
    outra = "ABCDE"[("ABCDE".index(velhas[2]) + 1) % 5]
    codigo = _questao(con, 2)["codigo"]
    resposta = respostas.registrar(con, codigo, outra, origem="previa")
    assert con.execute("SELECT resultado FROM resposta WHERE id = ?", (resposta,)).fetchone()[0] == "errada"
    fontes = gravar(_lida(respostas={"2": outra, "7": None}))
    resumo, relatorio = atualizar_respostas.atualizar(con, pasta, fontes, "fcc")
    assert (resumo["conferidas"], resumo["questoes"], resumo["anuladas"], resumo["provas"]) == (10, 2, 1, 1)
    assert _questao(con, 2)["resposta"] == outra and _questao(con, 2)["alterada_em"] == _questao(con, 2)["criada_em"]
    assert (_questao(con, 7)["resposta"], _questao(con, 7)["situacao"]) == (None, "anulada")
    assert con.execute("SELECT resultado FROM resposta WHERE id = ?", (resposta,)).fetchone()[0] == "certa"
    assert f"questão 2: {velhas[2]} → {outra}" in relatorio[0][1]
    assert all(_questao(con, n)["resposta"] == velhas[n] for n in range(1, 11) if n not in (2, 7))
    assert atualizar_respostas.atualizar(con, pasta, fontes, "fcc")[0]["questoes"] == 0


def test_nao_mexe_na_que_voce_mudou(con, pasta, gravar):
    velha = _questao(con, 3)["resposta"]
    with gravacao(con):
        con.execute("UPDATE questao SET alterada_em = '2027-01-01T10:00:00' WHERE codigo = ?", (_questao(con, 3)["codigo"],))
    resumo, _ = atualizar_respostas.atualizar(con, pasta, gravar(_lida(respostas={"3": None})), "fcc")
    assert (resumo["questoes"], resumo["mudadas_por_voce"]) == (0, 1) and _questao(con, 3)["resposta"] == velha


def test_vale_o_gabarito_da_prova_de_onde_a_questao_veio(con, pasta, gravar):
    velha = _questao(con, 3)["resposta"]
    irma = _lida(respostas={"3": None}) | {"externa": "fcc:pipas2", "cargo_pagina": "Bandeireiro", "arquivo": "Bandeireiro/prova.pdf"}
    fontes = gravar(irma, "pipas2")
    bancas.trazer(con, pasta, fontes, "fcc", modelo=classificador.Classificador())
    assert con.execute("SELECT count(*) FROM questao_prova WHERE numero = 3").fetchone()[0] == 2
    codigo = con.execute("SELECT codigo FROM questao WHERE externa = 'fcc:pipas1#3'").fetchone()[0]
    resumo, _ = atualizar_respostas.atualizar(con, pasta, fontes, "fcc")
    assert resumo["questoes"] == 0
    assert con.execute("SELECT resposta FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0] == velha


def test_comando_em_todas(con, pasta, gravar):
    fontes = gravar(_lida(respostas={"5": None}))
    con.close()
    saida = subprocess.run([sys.executable, "-m", "programa.atualizar_provas", "todas", "--respostas", "--dados", str(pasta), "--fontes", str(fontes)],
                           cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True, timeout=120)  # fmt: skip
    assert saida.returncode == 0, saida.stderr
    assert "fcc: 10 questões conferidas; 1 mudou de resposta (1 anulada), em 1 prova." in saida.stdout


def test_acerto_feito_a_mao_vale_mais_que_a_leitura(con, pasta, gravar):
    """O gabarito trocado, a questão com o texto errado e o número que não é questão ficam no acertos.json da banca."""
    certas = "EDCBA*ABCD"
    fontes = gravar(_lida())
    acertos = {"fcc:pipas1": {"motivo": "o arquivo era de outro cargo", "respostas": certas}}
    (fontes / "fcc" / "acertos.json").write_text(json.dumps(acertos), encoding="utf8")
    atualizar_respostas.atualizar(con, pasta, fontes, "fcc")
    assert [_questao(con, n)["resposta"] for n in range(1, 11)] == [None if r == "*" else r for r in certas]
    assert _questao(con, 6)["situacao"] == "anulada"

    acertos["fcc:pipas1"] = {"trocar": {"2": None}, "questoes": {"3": {"enunciado": "Quantas voltas a pipa dá?"}}, "tirar": [9, 10]}
    (fontes / "fcc" / "acertos.json").write_text(json.dumps(acertos), encoding="utf8")
    lida = bancas.abrir(fontes / "fcc" / "lidas" / "pipas1.json")
    assert lida["gabarito"]["respostas"] == {str(n): "ABCDE"[n % 5] for n in range(1, 9)} | {"2": None}
    assert lida["questoes"][2]["enunciado"] == "Quantas voltas a pipa dá?" and lida["questoes"][2]["numero"] == 3
    assert [q["numero"] for q in lida["questoes"]] == list(range(1, 9))

    acertos["fcc:pipas1"] = {"fora": "é a cópia de outra prova"}
    (fontes / "fcc" / "acertos.json").write_text(json.dumps(acertos), encoding="utf8")
    assert bancas.conferir(bancas.abrir(fontes / "fcc" / "lidas" / "pipas1.json")) == ([], ["é a cópia de outra prova"])


def test_acerto_traz_a_questao_que_a_leitura_nao_achou(tmp_path):
    destino = tmp_path / "fcc" / "lidas"
    destino.mkdir(parents=True)
    lida = _lida()
    lida["questoes"] = [q for q in lida["questoes"] if q["numero"] != 4]
    (destino / "pipas1.json").write_text(json.dumps(lida), encoding="utf8")
    nova = {"enunciado": "Quantas pipas estão na figura?", "alternativas": ["1", "2", "3", "4", "5"]}
    (tmp_path / "fcc" / "acertos.json").write_text(json.dumps({"fcc:pipas1": {"questoes": {"4": nova, "12": {"texto": None}}}}), encoding="utf8")
    aceitas, problemas = bancas.conferir(bancas.abrir(destino / "pipas1.json"))
    assert [q["numero"] for q in aceitas] == list(range(1, 11)) and aceitas[3]["enunciado"] == nova["enunciado"] and not problemas


def test_acerto_da_o_gabarito_que_faltava(tmp_path):
    destino = tmp_path / "fcc" / "lidas"
    destino.mkdir(parents=True)
    (destino / "pipas1.json").write_text(json.dumps(_lida(gabarito=None)), encoding="utf8")
    assert bancas.conferir(bancas.abrir(destino / "pipas1.json"))[0] == []
    acertos = {"fcc:pipas1": {"respostas": "ABCDEABCD-", "tipo": "preliminar"}}
    (tmp_path / "fcc" / "acertos.json").write_text(json.dumps(acertos), encoding="utf8")
    lida = bancas.abrir(destino / "pipas1.json")
    aceitas, problemas = bancas.conferir(lida)
    assert [q["resposta"] for q in aceitas] == list("ABCDEABCD") and lida["gabarito"]["tipo"] == "preliminar"
    assert problemas == ["questão 10: o gabarito não tem resposta para ela"]


def test_prova_repetida_sai_dos_dados_menos_se_voce_ja_respondeu(con, pasta, gravar):
    fontes = gravar(_lida())
    (fontes / "fcc" / "acertos.json").write_text(json.dumps({"fcc:pipas1": {"fora": "é a cópia de outra prova"}}), encoding="utf8")
    codigo = _questao(con, 1)["codigo"]
    respostas.registrar(con, codigo, "A", origem="previa")
    resumo, relatorio = atualizar_respostas.atualizar(con, pasta, fontes, "fcc")
    assert resumo["provas_tiradas"] == 0 and "tem algo seu" in relatorio[0][1][0]
    assert con.execute("SELECT count(*) FROM prova").fetchone()[0] == 1
    with gravacao(con):
        con.execute("DELETE FROM resposta")
        con.execute("DELETE FROM cartao")
    assert atualizar_respostas.atualizar(con, pasta, fontes, "fcc")[0]["provas_tiradas"] == 1
    assert [con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("prova", "questao")] == [0, 0]


@pytest.fixture
def antiga(con, pasta, tmp_path):
    """A prova do projeto anterior com mais questões, e a função que grava os acertos dela."""
    anterior.trazer(con, pasta, projeto_anterior.criar(tmp_path / "plataforma-questoes"))
    prova = dict(con.execute("SELECT p.* FROM prova p JOIN questao_prova qp ON qp.prova = p.id GROUP BY p.id ORDER BY count(*) DESC, p.id").fetchone())
    destino = tmp_path / "fontes" / "anterior"
    destino.mkdir(parents=True)

    def acertar(**acerto):
        (destino / "acertos.json").write_text(json.dumps({prova["externa"]: acerto, "anterior:999": {"respostas": {"1": "C"}}}), encoding="utf8")
        return atualizar_respostas.acertar_anterior(con, tmp_path / "fontes")

    return prova, acertar


def _da_prova(con, prova):
    return {r["numero"]: r for r in con.execute(
        "SELECT q.*, qp.numero FROM questao q JOIN questao_prova qp ON qp.questao = q.codigo WHERE qp.prova = ? ORDER BY qp.numero", (prova["id"],))}  # fmt: skip


def test_acerto_da_prova_do_projeto_anterior(con, antiga):
    prova, acertar = antiga
    antes = _da_prova(con, prova)
    a, b = [n for n, q in antes.items() if q["resposta"]][:2]
    outra = {"C": "E", "E": "C"}.get(antes[a]["resposta"]) if antes[a]["tipo"] == "certo_errado" else ("B" if antes[a]["resposta"] == "A" else "A")
    with gravacao(con):
        con.execute("UPDATE prova SET gabarito = 'preliminar' WHERE id = ?", (prova["id"],))
    resumo, relatorio = acertar(motivo="gabarito de outro caderno", respostas={str(a): outra, str(b): None}, gabarito="definitivo", cargo="Soprador de Bolhas")
    depois = _da_prova(con, prova)
    assert (resumo["questoes"], resumo["anuladas"], resumo["cargos"]) == (2, 1, 1)
    assert (depois[a]["resposta"], depois[a]["situacao"]) == (outra, "valida")
    assert (depois[b]["resposta"], depois[b]["situacao"]) == (None, "anulada")
    assert all(depois[n]["resposta"] == antes[n]["resposta"] for n in antes if n not in (a, b))
    nova = con.execute("SELECT * FROM prova WHERE id = ?", (prova["id"],)).fetchone()
    assert (nova["cargo"], nova["gabarito"]) == ("Soprador de Bolhas", "definitivo")
    assert "Soprador de Bolhas" in nova["nome"] and "soprador de bolhas" in nova["busca"]
    resumo, relatorio = acertar(respostas={str(a): outra, str(b): None}, gabarito="definitivo", cargo="Soprador de Bolhas")
    assert (resumo["questoes"], resumo["cargos"], relatorio) == (0, 0, [])


def test_acerto_que_nao_cabe_na_questao_nao_grava_nada(con, antiga):
    prova, acertar = antiga
    antes = {n: r["resposta"] for n, r in _da_prova(con, prova).items()}
    with pytest.raises(ErroDeUso):
        acertar(respostas={str(list(antes)[0]): "Z"})
    assert {n: r["resposta"] for n, r in _da_prova(con, prova).items()} == antes


def test_prova_antiga_repetida_sai(con, antiga):
    prova, acertar = antiga
    quantas = con.execute("SELECT count(*) FROM prova").fetchone()[0]
    assert acertar(fora="é a cópia de outra prova")[0]["provas_tiradas"] == 1
    assert con.execute("SELECT count(*) FROM prova").fetchone()[0] == quantas - 1
