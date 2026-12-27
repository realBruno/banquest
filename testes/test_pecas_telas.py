"""Telas das peças de prova (etapa 8, parte 1): sugestões, juntar, separar e juntar à mão. Concurso inventado."""

import re

from playwright.sync_api import expect

from testes.conftest import abrir_tela
from testes.test_pecas import bloco, montar


def com_medico(con):
    """Um cargo com dois blocos que servem igualmente (critério 3)."""
    c = montar(con)
    c["dos_45"] = bloco(con, "Conhecimentos Gerais para os Cargos 45 a 53", 1, 4, "Conhecimentos gerais", orgao="Prefeitura de Garoa", ano=2024)
    c["dos_1"] = bloco(con, "Conhecimentos Gerais para os Cargos 1 a 44", 1, 4, "Conhecimentos gerais", orgao="Prefeitura de Garoa", ano=2024)
    c["medico"] = bloco(con, "Médico – Especialidade: Chuva Ácida", 5, 8, "Conhecimentos específicos", orgao="Prefeitura de Garoa", ano=2024)
    return c


def contagem(tela, texto):
    expect(tela.locator("[data-sem-duvida] h2")).to_have_text(texto)


def test_juntar_uma_desfazer_e_juntar_todas(chrome, no_ar):
    with no_ar.banco() as con:
        c = com_medico(con)
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("provas")
        tela.get_by_role("link", name="Juntar peças").click()
        expect(tela.get_by_role("heading", name="Juntar peças de provas", level=1)).to_be_visible()
        contagem(tela, "Sem dúvida · 4")
        linha = tela.locator(f'[data-sugestao="{c["agente"]}"]')
        expect(linha).to_contain_text("Bloco I")
        expect(linha).to_contain_text("itens 1 a 6")
        expect(linha).to_contain_text("itens 7 a 9")
        expect(linha).to_contain_text("12 questões")
        linha.get_by_role("button", name=re.compile("Juntar as peças de Agente de Nuvens")).click()
        aviso = tela.locator("#avisos")
        expect(aviso).to_contain_text("“Agente de Nuvens” ficou com 12 questões.")
        contagem(tela, "Sem dúvida · 3")
        aviso.get_by_role("button", name="Desfazer").click()
        expect(aviso).to_contain_text("voltaram a ficar em peças")
        contagem(tela, "Sem dúvida · 4")
        # A busca limita o "juntar todas".
        tela.get_by_label("Buscar").fill("perito")
        contagem(tela, "Sem dúvida · 1")
        tela.get_by_role("button", name="Juntar todas as 1").click()
        dialogo = tela.get_by_role("dialog")
        expect(dialogo).to_contain_text("só as da busca")
        dialogo.get_by_role("button", name="Juntar").click()
        expect(aviso).to_contain_text("1 prova ficou completa.")
        contagem(tela, "Sem dúvida · 0")
        tela.get_by_label("Buscar").fill("")
        contagem(tela, "Sem dúvida · 3")
        tela.get_by_role("button", name="Juntar todas as 3").click()
        tela.get_by_role("dialog").get_by_role("button", name="Juntar").click()
        expect(aviso).to_contain_text("3 provas ficaram completas.")
        contagem(tela, "Sem dúvida · 0")
        # Com dúvida: o usuário escolhe o bloco (critério 3).
        duvida = tela.locator("[data-com-duvida]")
        expect(duvida.locator("h2")).to_have_text("Com dúvida · 1")
        item = duvida.locator(f'[data-sugestao="{c["medico"]}"]')
        item.get_by_role("radio", name=re.compile("Cargos 1 a 44")).check()
        item.get_by_role("button", name=re.compile("Juntar a escolhida")).click()
        expect(aviso).to_contain_text("“Médico – Especialidade: Chuva Ácida” ficou com 8 questões.")
        expect(tela.get_by_role("heading", name="Nenhuma prova em peças")).to_be_visible()
    with no_ar.banco() as con:
        assert [r[0] for r in con.execute("SELECT DISTINCT peca FROM parte WHERE prova = ? AND peca IS NOT NULL", (c["medico"],))] == [c["dos_1"]]


def test_pagina_da_prova_mostra_as_pecas_e_separa(chrome, no_ar):
    with no_ar.banco() as con:
        c = montar(con)
        from programa.regras import pecas
        pecas.juntar(con, [{"prova": c["agente"], "pecas": [c["bloco1"], c["bloco2"]]},
                           {"prova": c["escrivao"], "pecas": [c["bloco1"], c["bloco2"]]}])
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir(f"provas/{c['agente']}")
        expect(tela.get_by_role("heading", name="Questões · 12")).to_be_visible()
        juntas = tela.locator("[data-pecas-juntas]")
        expect(juntas.locator("li")).to_have_count(2)
        expect(juntas).to_contain_text("itens 7 a 9 · 3 questões")
        # A grade mostra as partes na ordem dos números.
        expect(tela.locator(".titulo-da-parte")).to_have_text([
            "Conhecimentos básicos · 6 questões", "Conhecimentos básicos · itens 7 a 9 · 3 questões", "Conhecimentos específicos · 3 questões"])
        juntas.get_by_role("button", name=re.compile("Separar .*Bloco II")).click()
        expect(tela.get_by_role("heading", name="Questões · 9")).to_be_visible()
        tela.locator("#avisos").get_by_role("button", name="Desfazer").click()
        expect(tela.get_by_role("heading", name="Questões · 12")).to_be_visible()
        # A peça diz de que provas ela é peça.
        tela.ir(f"provas/{c['bloco1']}")
        expect(tela.locator("[data-peca-de]")).to_contain_text("Agente de Nuvens")
        expect(tela.locator("[data-peca-de]")).to_contain_text("Escrivão de Nuvens")


def test_juntar_com_outra_prova_a_mao(chrome, no_ar):
    with no_ar.banco() as con:
        c = montar(con)
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir(f"provas/{c['perito']}")
        tela.get_by_role("button", name="Juntar com outra prova").click()
        dialogo = tela.get_by_role("dialog")
        delegado = dialogo.locator(f'[data-candidata="{c["delegado"]}"]')
        expect(delegado).to_be_disabled()
        expect(dialogo).to_contain_text("os números 6 a 9 já existem nesta prova")
        dialogo.get_by_role("checkbox", name=re.compile("para os Cargos de 1 a 14")).check()
        dialogo.get_by_role("button", name="Juntar").click()
        expect(tela.locator("#avisos")).to_contain_text("A prova ficou com 9 questões.")
        expect(tela.get_by_role("heading", name="Questões · 9")).to_be_visible()
        expect(tela.locator("[data-pecas-juntas]")).to_contain_text("para os Cargos de 1 a 14")


def test_no_celular_a_lista_de_pecas_nao_rola_para_o_lado(chrome, no_ar):
    with no_ar.banco() as con:
        com_medico(con)
    with abrir_tela(chrome, no_ar, viewport={"width": 360, "height": 740}) as tela:
        tela.ir("provas/pecas")
        expect(tela.locator("[data-sem-duvida] h2")).to_have_text("Sem dúvida · 4")
        assert tela.evaluate("document.scrollingElement.scrollWidth <= window.innerWidth")
        expect(tela.locator("[data-sem-duvida] td").first).to_have_attribute("data-rotulo", "Concurso")
