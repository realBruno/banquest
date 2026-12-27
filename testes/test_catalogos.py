"""Catálogo de matérias e assuntos (paginas/catalogos.md, critérios 1 a 3), na página Matérias e assuntos.

Órgãos e bancas viram dimensões do filtro; a página da matéria com aulas e as páginas de órgão e
banca não entram (escopo)."""

import pytest

from programa.regras import arvore
from testes import fabrica

ARVORE = """Raciocínio Lógico
  Lógica proposicional
    Equivalências lógicas
  Sequências
Direito Inventado
  Atos de fantasia"""


def achar(con, nome):
    return con.execute("SELECT id FROM no WHERE nome = ?", (nome,)).fetchone()[0]


@pytest.mark.criterio("catalogos.md", 1)
def test_busca_sem_acento_acha_os_nomes_com_acento(tela, no_ar):
    with no_ar.banco() as con:
        arvore.colar(con, ARVORE)
    tela.ir("arvore")
    tela.get_by_label("Buscar matéria ou assunto").fill("logica")
    achados = tela.get_by_role("treeitem")
    nomes = " | ".join(achados.all_inner_texts())
    for nome in ("Raciocínio Lógico", "Lógica proposicional", "Equivalências lógicas"):
        assert nome in nomes
    assert "Sequências" not in nomes


@pytest.mark.criterio("catalogos.md", 2)
def test_assunto_de_terceiro_nivel_mostra_os_dois_de_cima(tela, no_ar):
    with no_ar.banco() as con:
        arvore.colar(con, ARVORE)
    tela.ir("arvore")
    tela.get_by_label("Buscar matéria ou assunto").fill("equivalencias")
    item = tela.get_by_role("treeitem", name="Equivalências lógicas")
    assert "Raciocínio Lógico › Lógica proposicional" in item.inner_text()


@pytest.mark.criterio("catalogos.md", 3)
def test_assunto_soma_os_filhos(tela, no_ar):
    with no_ar.banco() as con:
        arvore.colar(con, "Direito\n  Atos\n    Atos vinculados\n    Atos discricionários")
        fabrica.prova(con, 10, no=achar(con, "Atos vinculados"))
        fabrica.prova(con, 15, no=achar(con, "Atos discricionários"), nome="Outra")
    tela.ir("arvore")
    tela.get_by_role("treeitem", name="Direito").press("ArrowRight")
    tela.get_by_role("treeitem", name="Atos, 25").wait_for()
