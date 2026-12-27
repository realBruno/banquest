"""Telas da prova que parece já existir (pedido do usuário em 22/12/2026). Só provas inventadas."""

from playwright.sync_api import expect

from testes.conftest import abrir_tela
from testes.test_lote import ler_tudo, montar
from testes.test_parecidas import gravar_a_primeira, linha, par


def preparar(no_ar, quantas):
    with no_ar.banco() as con:
        gravar_a_primeira(con, no_ar.pasta)
        montar(con, no_ar.pasta, par("e5f6a7b8", quantas, "Técnico Inventado"))
        ler_tudo(con, no_ar.pasta)
        return linha(con, "e5f6a7b8")["importacao"]


def test_lote_mostra_e_completa_a_que_existe(chrome, no_ar):
    preparar(no_ar, 12)
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("importar/lote")
        repetida = tela.locator("[data-provas-do-lote] tr", has_text="e5f6a7b8-prova_a01_tipo_001.pdf")
        expect(repetida.locator(".selo")).to_have_text("Parece já existir")
        expect(repetida).to_contain_text("TIVN 2024 – Analista Inventado já tem 12 das 12 questões desta.")
        expect(repetida.get_by_role("button", name="Gravar")).to_have_count(0)
        repetida.get_by_role("button", name="Completar TIVN 2024 – Analista Inventado com e5f6a7b8-prova_a01_tipo_001.pdf").click()
        expect(repetida.locator(".selo")).to_have_text("Já estava inteira")
        expect(tela.locator("#avisos")).to_contain_text("já tinha todas as questões")
        expect(repetida.get_by_role("link", name="Ver a prova")).to_be_visible()


def test_revisao_avisa_e_completa(chrome, no_ar):
    imp = preparar(no_ar, 18)
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir(f"importar/{imp}/resumo")
        faixa = tela.locator("[data-parecida]")
        expect(faixa).to_contain_text("Esta prova parece já existir: TIVN 2024 – Analista Inventado já tem 12 das 18 questões desta.")
        faixa.get_by_role("button", name="Completar a que existe").click()
        expect(tela.locator("[data-parecida]")).to_have_count(0)
        expect(tela.get_by_text("As questões entram na prova que já existe.")).to_be_visible()
        expect(tela.get_by_role("button", name="Gravar 6 questões")).to_be_visible()
