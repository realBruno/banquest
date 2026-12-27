"""A revisão espaçada na tela: o bloco de hoje, o estudo com as notas, a lista, as opções e o celular."""

import re

import pytest
from playwright.sync_api import expect

from programa.regras import cartoes, resolucao
from testes import fabrica
from testes.conftest import abrir_tela

CELULAR = {"width": 390, "height": 844}


def certa(con, codigo):
    return con.execute("SELECT resposta FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0]


def errar(con, codigos):
    for q in codigos:
        resolucao.responder(con, q, next(x for x in "ABCDE" if x != certa(con, q)))


def envelhecer(con, codigos, dias, prazo=None):
    """Põe a memória dessas questões no passado, como se o tempo tivesse andado."""
    import json
    from datetime import timedelta

    from programa.regras import memoria

    for q in codigos:
        m = cartoes._ler_memoria(cartoes.ver(con, q)["memoria"])
        novo = memoria.Memoria(memoria.REVISAO, 0, float(dias), 5.0, m.ultima - timedelta(days=dias), m.vence - timedelta(days=prazo or 0), dias, 4, 1)
        cartoes._gravar_memoria(con, q, novo)
        con.execute("UPDATE cartao SET estreia = '2026-01-01' WHERE questao = ?", (q,))
    con.commit()
    assert json


@pytest.mark.criterio("PLANO.md#etapa-9", 3)
def test_estudar_com_as_notas(tela, no_ar):
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 4)
        errar(con, codigos[:3])
        envelhecer(con, codigos[:2], 10)
        gabarito = {q: certa(con, q) for q in codigos}
    tela.ir("revisao")
    bloco = tela.locator("[data-espacada]")
    expect(bloco.locator("[data-fila=novas] strong")).to_have_text("1")
    expect(bloco.locator("[data-fila=revisar] strong")).to_have_text("2")
    expect(tela.locator('#menu [data-conta="revisar_hoje"]')).to_have_text("3")
    bloco.locator("[data-estudar]").click()
    tela.wait_for_url("**#/revisao/estudar")
    vistas = []
    for vez in range(2):
        artigo = tela.locator("article")
        expect(artigo.locator("[data-responder]")).to_be_visible()
        codigo = int(re.search(r"Código (\d+)", artigo.inner_text()).group(1))
        vistas.append(codigo)
        expect(tela.locator("[data-notas]")).to_be_hidden()
        if vez == 0:  # acerta e diz que foi fácil, com o ponteiro
            tela.keyboard.press(gabarito[codigo])
            tela.keyboard.press("Enter")
            notas = tela.locator("[data-notas] [data-nota]")
            expect(notas).to_have_count(4)
            expect(tela.locator('[data-nota="3"]')).to_contain_text(re.compile(r"Bom.*\d+ (dias|min|mês|meses)"))
            tela.locator('[data-nota="4"]').click()
        else:  # erra: só dá para continuar
            tela.keyboard.press(next(x for x in "ABCDE" if x != gabarito[codigo]))
            tela.keyboard.press("Enter")
            expect(tela.locator("[data-notas]")).to_contain_text(re.compile(r"Volta em \d+ min"))
            expect(tela.locator("[data-notas] [data-nota]")).to_have_count(1)
            tela.keyboard.press("Enter")
        expect(artigo).not_to_contain_text(f"Código {codigo} ")
    with no_ar.banco() as con:
        assert [r[0] for r in con.execute("SELECT nota FROM cartao_resposta ORDER BY resposta DESC LIMIT 2")] == [1, 4]
        assert set(vistas) <= set(codigos)


def test_teclas_das_notas_e_o_fim_do_dia(tela, no_ar):
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 2)
        errar(con, codigos)
        envelhecer(con, codigos, 8)
        gabarito = {q: certa(con, q) for q in codigos}
    tela.ir("revisao/estudar")
    for tecla in ("2", "Enter"):
        artigo = tela.locator("article")
        expect(artigo.locator("[data-responder]")).to_be_visible()
        codigo = int(re.search(r"Código (\d+)", artigo.inner_text()).group(1))
        tela.keyboard.press(gabarito[codigo])
        tela.keyboard.press("Enter")
        expect(tela.locator("[data-notas] [data-nota]")).to_have_count(4)
        tela.keyboard.press(tecla)
        expect(tela.locator("[data-notas]")).to_be_hidden()
    fim = tela.locator("[data-terminou]")
    expect(fim).to_contain_text("Terminou por hoje")
    expect(fim).to_contain_text("Você reviu 2 questões hoje.")
    with no_ar.banco() as con:
        assert [r[0] for r in con.execute("SELECT nota FROM cartao_resposta ORDER BY resposta DESC LIMIT 2")] == [3, 2]
    fim.get_by_role("link", name="Voltar à revisão").click()
    expect(tela.locator("[data-frase-de-hoje]")).to_contain_text("Nada para rever agora.")


def test_acoes_na_lista_e_o_bloco_vazio(tela, no_ar):
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 3)
    tela.ir("revisao")
    expect(tela.locator("[data-frase-de-hoje]")).to_contain_text("Quando você errar uma questão")
    with no_ar.banco() as con:
        errar(con, codigos[:2])
    tela.ir("inicio")
    expect(tela.locator(".acesso-rapido")).to_contain_text("2 questões para hoje")
    tela.ir("revisao")
    linha = tela.locator(f'tr[data-codigo="{codigos[0]}"]')
    expect(linha.locator("[data-prazo]")).to_have_text("Nova na revisão")
    linha.get_by_role("checkbox").check()
    menu = tela.locator("[data-acoes-da-espacada]")
    menu.locator("summary").click()
    menu.get_by_role("button", name="Suspender").click()
    expect(linha.locator("[data-prazo]")).to_have_text("Suspensa")
    expect(tela.locator("[data-fila=novas] strong")).to_have_text("1")
    menu.locator("summary").click()
    menu.get_by_role("button", name="Tirar da revisão").click()
    tela.get_by_role("dialog").get_by_role("button", name="Tirar").click()
    expect(linha.locator("[data-prazo]")).to_have_count(0)
    expect(tela.locator("[data-erradas-de-fora]")).to_contain_text("1 questão que você errou ainda não está")
    tela.locator("[data-erradas-de-fora]").get_by_role("button").click()
    expect(tela.locator("[data-fila=novas] strong")).to_have_text("2")
    expect(tela.locator("[data-erradas-de-fora]")).to_have_count(0)


def test_por_na_revisao_pela_questao(tela, no_ar):
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 1)
    tela.ir(f"resolver/{codigos[0]}")
    for nome, dentro in (("Pôr na revisão espaçada", True), ("Tirar da revisão espaçada", False)):
        tela.locator(".paineis .mais-acoes summary").click()
        tela.get_by_role("button", name=nome).click()
        if not dentro:
            tela.get_by_role("dialog").get_by_role("button", name="Tirar").click()
        expect(tela.locator("#avisos")).to_contain_text("entrou" if dentro else "saiu")
        with no_ar.banco() as con:
            assert (cartoes.ver(con, codigos[0]) is not None) is dentro


def test_opcoes(tela, no_ar):
    tela.ir("revisao")
    tela.locator("[data-espacada]").get_by_role("button", name="Opções").click()
    caixa = tela.get_by_role("dialog", name="Opções da revisão espaçada")
    caixa.get_by_label("Novas por dia").fill("35")
    caixa.get_by_label("Retenção desejada (%)").fill("99")
    caixa.get_by_role("button", name="Salvar").click()
    erro = tela.locator("dialog[data-erro]")
    expect(erro).to_contain_text("entre 70 e 97")
    erro.get_by_role("button", name="Entendi").click()
    caixa.get_by_label("Retenção desejada (%)").fill("85")
    caixa.get_by_text("Avançadas").click()
    caixa.get_by_label("Passos ao aprender").fill("5m 1h")
    caixa.get_by_role("button", name="Salvar").click()
    expect(caixa).to_have_count(0)
    tela.locator("[data-espacada]").get_by_role("button", name="Opções").click()
    expect(caixa.get_by_label("Novas por dia")).to_have_value("35")
    caixa.get_by_text("Avançadas").click()
    expect(caixa.get_by_label("Passos ao aprender")).to_have_value("5m 1h")
    caixa.get_by_role("button", name="Voltar aos valores do Anki").click()
    expect(caixa.get_by_label("Passos ao aprender")).to_have_value("1m 10m")
    expect(caixa.get_by_label("Retenção desejada (%)")).to_have_value("90")


def test_no_celular_abre_direto_no_estudo_quando_ha_para_hoje(chrome, no_ar):
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 2)
        errar(con, codigos)
        envelhecer(con, codigos, 8)
        gabarito = {q: certa(con, q) for q in codigos}
    with abrir_tela(chrome, no_ar, viewport=CELULAR) as tela:
        tela.goto(f"{no_ar.endereco}#/revisao")
        expect(tela).to_have_url(re.compile(r"#/revisao/estudar$"))
        artigo = tela.locator("article")
        expect(artigo.locator("[data-responder]")).to_be_visible()
        codigo = int(re.search(r"Código (\d+)", artigo.inner_text()).group(1))
        artigo.locator(f'[data-letra="{gabarito[codigo]}"] label').click()
        artigo.locator("[data-responder]").click()
        # As quatro notas cabem na largura do celular e ficam à vista, sem rolar.
        for nota in range(1, 5):
            r = tela.locator(f'[data-nota="{nota}"]').bounding_box()
            assert r["x"] >= 0 and r["x"] + r["width"] <= 390 and r["y"] + r["height"] <= 844 and r["height"] >= 44
        tela.get_by_role("link", name="Voltar à revisão").click()
        expect(tela.locator("[data-espacada]")).to_be_visible()


@pytest.mark.criterio("PLANO.md#etapa-9", 7)
def test_exportar_para_o_anki_baixa_o_arquivo(tela, no_ar):
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 2)
        errar(con, codigos)
    tela.ir("revisao")
    tela.locator("[data-acoes-da-espacada] summary").click()
    tela.locator("[data-exportar-anki]").click()
    with tela.expect_download() as baixado:
        tela.get_by_role("dialog").get_by_role("button", name="Baixar").click()
    assert baixado.value.suggested_filename == "banquest.apkg"
    expect(tela.locator("#avisos")).to_contain_text("com 2 questões")
