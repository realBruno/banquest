"""O raio-X da banca na tela."""

import re

import pytest
from playwright.sync_api import expect

from programa.regras import cadernos
from testes.conftest import abrir_tela
from testes.test_raio_x import acervo


@pytest.mark.criterio("PLANO.md#etapa-9", 10)
def test_do_recorte_ao_caderno(tela, no_ar):
    with no_ar.banco() as con:
        x = acervo(con)
    tela.ir("raio-x")
    expect(tela.get_by_label("Banca")).to_have_value("Um")  # a que tem mais questões
    expect(tela.locator("[data-numero=Questões]")).to_have_text("8")
    direito = tela.locator(f'[data-no="{x["direito"]}"]')
    expect(direito.locator(".parte-do-raio-x").first).to_have_text("75%")
    expect(direito).to_contain_text("6 questões · em 2 de 2 provas · 3,5 por prova")
    direito.get_by_role("button", name="Direito", exact=True).click()
    expect(tela.locator(f'[data-no="{x["atos"]}"] .parte-do-raio-x')).to_have_text("66,7%")
    # Ano a ano, em tabela com os números.
    tela.get_by_label("Mostrar").select_option("anos")
    expect(tela.locator(".por-ano tbody tr").first).to_have_text(re.compile(r"Direito\s*100%\s*60%"))
    tela.get_by_label("Mostrar").select_option("materias")
    # Outro recorte: cargo por palavras, sem acento.
    tela.get_by_label("Cargo").fill("policia")
    tela.get_by_role("button", name="Ver", exact=True).click()
    expect(tela.locator("[data-numero=Provas]")).to_have_text("1")
    expect(tela.locator("[data-raio-x]")).to_contain_text("São só 1 prova")
    tela.get_by_label("Cargo").fill("nada disso")
    tela.get_by_label("Cargo").press("Enter")
    expect(tela.locator("[data-vazio]")).to_be_visible()
    tela.get_by_label("Cargo").fill("")
    tela.get_by_label("Cargo").press("Enter")
    # Caderno de uma matéria.
    tela.get_by_role("button", name="Criar caderno de Direito").click()
    caixa = tela.get_by_role("dialog")
    expect(caixa.locator("[data-resumo]")).to_have_text("O caderno vai ter 6 questões, sorteadas entre 6.")
    caixa.get_by_label("Quantas").fill("4")
    expect(caixa.locator("[data-resumo]")).to_have_text("O caderno vai ter 4 questões, sorteadas entre 6.")
    caixa.get_by_role("button", name="Criar e abrir").click()
    tela.wait_for_url(re.compile(r"#/caderno/\d+"))
    numero = int(tela.url.rsplit("/", 1)[1])
    with no_ar.banco() as con:
        assert len(cadernos.codigos_do_caderno(con, numero)) == 4


def test_sem_provas_explica(tela):
    tela.ir("raio-x")
    expect(tela.locator("main")).to_contain_text("Ainda não há provas")


def test_no_celular_cabe_na_largura(chrome, no_ar):
    with no_ar.banco() as con:
        acervo(con)
    with abrir_tela(chrome, no_ar, viewport={"width": 390, "height": 844}) as tela:
        tela.ir("raio-x")
        tela.locator(".linha-do-raio-x").first.wait_for()
        for modo in ("materias", "anos"):
            tela.get_by_label("Mostrar").select_option(modo)
            assert not tela.evaluate("document.documentElement.scrollWidth > innerWidth")
