"""A matéria das questões antigas, corrigida pelo título da prova (programa/regras/corrigir_materias.py)."""

import subprocess
import sys
from pathlib import Path

import pytest

from programa.regras import arvore, corrigir_materias
from programa.regras.banco import gravacao
from testes import fabrica


@pytest.fixture
def nos(con):
    with gravacao(con):
        return {n: arvore.garantir(con, None, n)[0] for n in
                ("Direito Processual Civil", "Direito Processual do Trabalho", "Medicina", "Língua Inglesa", "Língua Portuguesa")}  # fmt: skip


def _prova(con, no, secao, enunciados):
    lista = [fabrica.questao(n, enunciado=e) for n, e in enumerate(enunciados, 1)]
    prova, codigos = fabrica.prova(con, lista=lista)
    with gravacao(con):
        parte = con.execute("INSERT INTO parte (prova, nome, ordem) VALUES (?, ?, 1)", (prova, secao)).lastrowid
        con.execute("UPDATE questao_prova SET parte = ? WHERE prova = ?", (parte, prova))
        con.executemany("UPDATE questao SET no = ? WHERE codigo = ?", [(no, c) for c in codigos])
    return codigos


def _nos(con, codigos):
    return [con.execute("SELECT no FROM questao WHERE codigo = ?", (c,)).fetchone()[0] for c in codigos]


def test_a_materia_passa_a_ser_a_do_titulo(con, nos):
    civil, trabalho = nos["Direito Processual Civil"], nos["Direito Processual do Trabalho"]
    codigos = _prova(con, civil, "Noções de Direito Processual do Trabalho", [f"O juiz da nuvem {n} deve" for n in range(1, 7)])
    with gravacao(con):
        con.executemany("INSERT INTO palpite (questao, no, chance, conferido) VALUES (?, ?, 0.6, ?)", [(codigos[0], civil, 0), (codigos[1], civil, 1)])
        con.execute("UPDATE questao SET alterada_em = '2027-01-01T10:00:00' WHERE codigo = ?", (codigos[2],))
    resumo, relatorio = corrigir_materias.corrigir(con)
    assert _nos(con, codigos) == [trabalho, civil, civil, trabalho, trabalho, trabalho]  # a conferida e a mudada ficam
    assert resumo == {"titulo": 4, "palavras": 0, "lingua": 0}
    assert relatorio[0] == (codigos[0], "Direito Processual Civil", "Direito Processual do Trabalho", "título")
    assert [r[0] for r in con.execute("SELECT questao FROM palpite")] == [codigos[1]]
    assert corrigir_materias.corrigir(con)[0] == {"titulo": 0, "palavras": 0, "lingua": 0}


def test_o_titulo_que_sobrou_na_parte_seguinte_nao_muda_nada(con, nos):
    ingles = ["According to the text, the cloud is the friend of the wind in that town"] * 4
    codigos = _prova(con, nos["Medicina"], "Inglês", [f"{e} {n}" for n, e in enumerate(ingles)] + [f"O remédio inventado {n} cura" for n in range(20)])
    corrigir_materias.corrigir(con)
    assert _nos(con, codigos) == [nos["Língua Inglesa"]] * 4 + [nos["Medicina"]] * 20


def test_processo_civil_que_fala_da_justica_do_trabalho(con, nos):
    civil, trabalho = nos["Direito Processual Civil"], nos["Direito Processual do Trabalho"]
    enunciados = ["Na vila, cabe recurso de revista quando", "Na vila, cabe apelação quando"]
    soltas = _prova(con, civil, "CONHECIMENTOS ESPECÍFICOS", enunciados)
    do_titulo = _prova(con, civil, "Direito Processual Civil", [e + " chove" for e in enunciados])
    assert corrigir_materias.corrigir(con)[0] == {"titulo": 0, "palavras": 1, "lingua": 0}
    assert _nos(con, soltas) == [trabalho, civil] and _nos(con, do_titulo) == [civil, civil]


def test_comando(con, pasta, nos, tmp_path):
    _prova(con, nos["Direito Processual Civil"], "Direito Processual do Trabalho", ["O juiz da nuvem deve", "O réu da nuvem deve"])
    con.close()
    comando = [sys.executable, "-m", "programa.corrigir_materias", "--dados", str(pasta), "--fontes", str(tmp_path)]
    saida = subprocess.run(comando, capture_output=True, text=True, cwd=Path(__file__).parents[1])
    assert "2 questões passaram para a matéria do título" in saida.stdout, saida.stderr
    assert "2: Direito Processual Civil > Direito Processual do Trabalho" in next(tmp_path.glob("correcao-de-materias-*.txt")).read_text(encoding="utf8")


def test_a_pergunta_da_lingua_e_de_portugues_e_leva_as_do_mesmo_texto(con, nos):
    portugues, medicina = nos["Língua Portuguesa"], nos["Medicina"]
    codigos = _prova(con, medicina, "CONHECIMENTOS BÁSICOS", [
        "O emprego do acento grave em “à nuvem” é facultativo.", "A expressão “uma vez que” (R.27) introduz ideia de causa.",
        "Infere-se do texto que o remédio inventado cura a nuvem.", "O remédio inventado deve ser tomado em jejum."])  # fmt: skip
    solta = _prova(con, medicina, "CONHECIMENTOS ESPECÍFICOS", ["Infere-se do texto que a pomada inventada arde."])
    with gravacao(con):
        texto = con.execute("INSERT INTO texto_associado (conteudo) VALUES ('Um remédio inventado para a nuvem.')").lastrowid
        con.executemany("UPDATE questao SET texto = ? WHERE codigo = ?", [(texto, c) for c in codigos])
    resumo, relatorio = corrigir_materias.corrigir(con)
    assert _nos(con, codigos + solta) == [portugues, portugues, portugues, medicina, medicina]
    assert resumo["lingua"] == 3 and {r[3] for r in relatorio} == {"língua"}
    assert corrigir_materias.corrigir(con)[0]["lingua"] == 0
