"""Tela de várias provas de uma vez (etapa 8, parte 2), com PDFs inventados."""

import re
import time

from playwright.sync_api import expect

from testes import pdf_inventado as inventado
from testes.conftest import abrir_tela
from testes.test_lote import ler_tudo, montar, seis_arquivos


def gravar_arquivos(tmp_path, lista):
    pasta = tmp_path / "Banca Inventada"
    pasta.mkdir()
    caminhos = []
    for nome, conteudo in lista:
        (pasta / nome).write_bytes(conteudo)
        caminhos.append(str(pasta / nome))
    return caminhos


def test_escolher_completar_ler_e_conferir(chrome, no_ar, tmp_path, monkeypatch):
    escaneada = inventado.so_imagem(inventado.prova(quantas=8))
    caminhos = gravar_arquivos(tmp_path, [*seis_arquivos(), ("zzzz9999-prova_escaneada.pdf", escaneada)])
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("importar")
        tela.get_by_role("link", name="Várias provas").click()
        expect(tela.get_by_role("heading", name="Várias provas de uma vez", level=1)).to_be_visible()
        tela.locator("#lote-arquivos").set_input_files(caminhos)
        expect(tela.locator("[data-envio]")).to_contain_text("7 arquivos entraram no lote.", timeout=30000)
        provas = tela.locator("[data-provas-do-lote]")
        expect(provas.locator("h2").first).to_have_text("Provas do lote · 4")
        linha = provas.locator("tr", has_text="a1b2c3d4-prova_a01_tipo_001.pdf")
        expect(linha.get_by_label(re.compile("^Gabarito de"))).to_have_value(re.compile(r"\d+"))
        expect(linha.get_by_label(re.compile("^Órgão de"))).to_have_value("Tribunal Inventado de Vila Nova")
        # Arquivos escolhidos um a um não trazem a pasta: a banca entra de uma vez, nas linhas vazias.
        expect(linha.locator(".selo")).to_have_text("Faltam dados")
        tela.get_by_label("Campo para preencher").select_option("banca")
        tela.get_by_label("Valor para as provas com o campo vazio").fill("Banca Inventada")
        tela.get_by_role("button", name="Preencher as vazias").click()
        expect(tela.locator("#avisos")).to_contain_text("3 provas ganharam banca “Banca Inventada”.")
        expect(linha.locator(".selo")).to_have_text("Pronta para ler")
        # A escaneada não tem capa para ler: faltam dados. O usuário completa na própria linha. A resposta do
        # programa chega atrasada de propósito: o que ele digita no campo seguinte não pode se perder.
        from programa.regras import lote

        editar = lote.editar
        monkeypatch.setattr(lote, "editar", lambda *a, **k: (time.sleep(0.6), editar(*a, **k))[1])
        escaneada = provas.locator("tr", has_text="zzzz9999-prova_escaneada.pdf")
        expect(escaneada.locator(".selo")).to_have_text("Faltam dados")
        expect(escaneada).to_contain_text("só imagem, sem texto")
        escaneada.get_by_label(re.compile("^Órgão de")).fill("Tribunal Inventado")
        escaneada.get_by_label(re.compile("^Órgão de")).press("Tab")
        escaneada.get_by_label(re.compile("^Cargo de")).fill("Escaneado")
        escaneada.get_by_label(re.compile("^Cargo de")).press("Tab")
        escaneada.get_by_label(re.compile("^Ano de")).fill("2020")
        escaneada.get_by_label(re.compile("^Ano de")).press("Tab")
        expect(escaneada.locator(".selo")).to_have_text("Pronta para ler")
        expect(escaneada.get_by_label(re.compile("^Nome da prova de"))).to_have_value("TI 2020 – Escaneado")
        tela.get_by_role("button", name="Ler 4 provas prontas").click()
        expect(tela.locator("#avisos")).to_contain_text("Leitura terminada: 4 provas lidas.", timeout=60000)
        expect(escaneada.locator(".selo")).to_have_text("Sem texto")
        expect(linha.locator(".selo")).to_have_text(re.compile("Lida"))
        # Nada foi gravado: cada prova abre na conferência de sempre.
        linha.get_by_role("link", name=re.compile("^Conferir")).click()
        expect(tela.get_by_text("12 questões").first).to_be_visible()
    with no_ar.banco() as con:
        assert con.execute("SELECT count(*) FROM prova").fetchone()[0] == 0
        assert con.execute("SELECT count(*) FROM importacao").fetchone()[0] == 4


def test_tela_do_lote_cabe_no_celular(chrome, no_ar, tmp_path):
    with no_ar.banco() as con:
        from programa.regras import lote

        for nome, conteudo in seis_arquivos()[:2]:
            lote.acrescentar(con, no_ar.pasta, conteudo, nome, "Banca Inventada")
    with abrir_tela(chrome, no_ar, viewport={"width": 360, "height": 780}) as tela:
        tela.ir("importar/lote")
        expect(tela.locator("[data-provas-do-lote]")).to_be_visible()
        largura = tela.evaluate("document.documentElement.scrollWidth")
        assert largura <= 362


def test_gravar_da_lista_com_o_resumo(chrome, no_ar):
    # Decisão do usuário em 22/12/2026: a prova lida sem dúvidas grava direto da lista, depois do resumo.
    with no_ar.banco() as con:
        montar(con, no_ar.pasta, seis_arquivos()[:5])  # sem gab3.pdf: a prova3 fica sem gabarito
        ler_tudo(con, no_ar.pasta)

    def contar_provas():
        with no_ar.banco() as con:
            return con.execute("SELECT count(*) FROM prova").fetchone()[0]

    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("importar/lote")
        provas = tela.locator("[data-provas-do-lote]")
        sem_gabarito = provas.locator("tr", has_text="prova3.pdf")
        expect(sem_gabarito.locator(".selo")).to_have_text("Lida, sem gabarito")
        expect(sem_gabarito.get_by_role("button", name=re.compile("^Gravar"))).to_have_count(0)
        linha = provas.locator("tr", has_text="a1b2c3d4-prova_a01_tipo_001.pdf")
        expect(linha.locator(".selo")).to_have_text("Lida, sem dúvidas")
        gravar = linha.get_by_role("button", name=re.compile("^Gravar"))
        gravar.click()
        caixa = tela.get_by_role("dialog")
        expect(caixa.get_by_role("heading")).to_have_text("Gravar TIVN 2024 – Analista Inventado?")
        expect(caixa).to_contain_text("Tribunal Inventado de Vila Nova")
        expect(caixa.locator("dl.totais")).to_contain_text("Questões12")
        caixa.get_by_role("button", name="Cancelar").click()
        expect(caixa).to_be_hidden()
        assert contar_provas() == 0  # ver o resumo e cancelar não grava nada
        gravar.click()
        expect(caixa.get_by_label("Definitivo")).to_be_checked()
        caixa.get_by_role("button", name="Gravar 12 questões").click()
        expect(linha.locator(".selo")).to_have_text("Gravada")
        expect(tela.locator("#avisos")).to_contain_text("12 questões gravadas (12 novas e 0 reaproveitadas)")
        expect(linha.get_by_role("link", name="Ver a prova")).to_be_focused()
        assert contar_provas() == 1
