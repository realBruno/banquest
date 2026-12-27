"""O leitor das provas baixadas (FCC e Vunesp) também encontra programa de computador nas questões."""

import pymupdf

from programa.regras import leitor

PROGRAMA = ["int total = 0;", "for (int k = 0; k < 9; k++) {", "    if (k % 2 == 0) {", "        total = total + k;", "    }", "}", "System.out.println(total);"]


def _prova():
    """Três questões; a segunda mostra um programa inventado."""
    d = pymupdf.open()
    p = d.new_page()
    y = 60
    for n in (1, 2, 3):
        p.insert_text((50, y), f"{n}. Considere o caderno azul de número {n}, inventado para este teste.", fontname="helv", fontsize=10)
        y += 14
        if n == 2:
            for linha in PROGRAMA:
                p.insert_text((70, y), linha, fontname="cour", fontsize=10)
                y += 13
        for letra in "ABCDE":
            p.insert_text((60, y), f"({letra}) a resposta {letra} da questão {n}.", fontname="helv", fontsize=10)
            y += 14
        y += 14
    return d.tobytes()


def test_prova_com_programa_e_lida_e_o_programa_fica_com_as_linhas():
    lido = leitor.ler(_prova())
    questoes = lido.questoes if hasattr(lido, "questoes") else lido["questoes"]
    assert len(questoes) == 3
    enunciado = questoes[1]["enunciado"].replace("\u00a0", " ")
    assert "int total = 0;\nfor (int k = 0; k < 9; k++) {\n" in enunciado
    assert "\n    if (k % 2 == 0) {\n        total = total + k;\n" in enunciado


def _com_programa_nas_alternativas():
    d = pymupdf.open()
    p = d.new_page()
    y = 60
    for n in (1, 2, 3):
        p.insert_text((50, y), f"{n}. Assinale o trecho que soma os cadernos azuis da caixa {n}.", fontname="helv", fontsize=10)
        y += 14
        for k, letra in enumerate("ABCDE"):
            p.insert_text((60, y), f"({letra})", fontname="helv", fontsize=10)
            p.insert_text((78, y), f"for (int k = {k}; k < {n}; k++) {{", fontname="cour", fontsize=10)
            p.insert_text((102, y + 12), f"total = total + {k};", fontname="cour", fontsize=10)
            p.insert_text((78, y + 24), "}", fontname="cour", fontsize=10)
            y += 38
        y += 14
    return d.tobytes()


def test_programa_que_comeca_na_marca_da_alternativa():
    """A linha sem o "(A)" também tem de dizer o seu recuo: sem isso, a prova inteira deixava de ser lida."""
    lido = leitor.ler(_com_programa_nas_alternativas())
    questoes = lido.questoes if hasattr(lido, "questoes") else lido["questoes"]
    assert [len(q["alternativas"]) for q in questoes] == [5, 5, 5]
    primeira = questoes[0]["alternativas"][0]
    primeira = (primeira if isinstance(primeira, str) else primeira["texto"]).replace("\u00a0", " ")
    assert [l.strip() for l in primeira.split("\n")] == ["for (int k = 0; k < 1; k++) {", "total = total + 0;", "}"]
