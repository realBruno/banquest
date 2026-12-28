"""O que atrapalhava no uso diário (pedidos de 28/12/2026): perder a posição, rolar para ler a questão seguinte,
listas sem fim, campos que perdem o foco e telas desalinhadas. Questões inventadas."""

import re

import pytest
from playwright.sync_api import expect

from programa.regras import arvore, cadernos, resolucao
from testes import fabrica
from testes.conftest import abrir_tela

LONGO = " ".join(["Um enunciado inventado, comprido o bastante para ocupar muitas linhas da tela."] * 12)


def posicao(tela, texto):
    expect(tela.locator(".posicao")).to_have_text(texto)


def alto_da_questao(tela):
    return tela.locator("article.resolucao").evaluate("(e) => Math.round(e.getBoundingClientRect().top)")


def acervo(no_ar, quantas=6):
    with no_ar.banco() as con:
        no, _ = arvore.criar(con, "Botânica inventada")
        fabrica.prova(con, lista=[fabrica.questao(n, enunciado=f"{n}. {LONGO}") for n in range(1, quantas + 1)], no=no)
    return no


def test_a_nota_do_assunto_nao_faz_perder_a_questao_do_filtro(tela, no_ar):
    no = acervo(no_ar)
    tela.ir(f"filtro?nos={no}")
    posicao(tela, "Questão 1 de 6")
    tela.get_by_role("button", name="Próxima", exact=True).click()
    posicao(tela, "Questão 2 de 6")
    codigo = tela.locator("article.resolucao").get_attribute("data-codigo")
    tela.locator("[data-assunto] a").click()
    expect(tela.get_by_role("heading", name="Botânica inventada")).to_be_visible()
    tela.go_back()
    posicao(tela, "Questão 2 de 6")
    assert tela.locator("article.resolucao").get_attribute("data-codigo") == codigo
    # Pelo menu também: o filtro volta com os mesmos critérios e na mesma questão.
    tela.ir("inicio")
    tela.ir("filtro")
    posicao(tela, "Questão 2 de 6")


def test_a_busca_guarda_a_questao_em_que_parou(tela, no_ar):
    acervo(no_ar)
    tela.ir("busca?texto=inventado")
    posicao(tela, "Questão 1 de 6")
    for n in (2, 3):
        tela.get_by_role("button", name="Próxima", exact=True).click()
        posicao(tela, f"Questão {n} de 6")
    tela.ir("inicio")
    tela.ir("busca?texto=inventado")
    posicao(tela, "Questão 3 de 6")


@pytest.mark.parametrize("onde", ["filtro", "caderno"])
def test_a_questao_seguinte_ja_aparece_no_alto(tela, no_ar, onde):
    no = acervo(no_ar)
    with no_ar.banco() as con:
        (caderno,) = cadernos.criar(con, "Caderno inventado", [{"tipo": "no", "no": no}]) if onde == "caderno" else (0,)
    tela.set_viewport_size({"width": 1280, "height": 620})
    tela.ir(f"filtro?nos={no}" if onde == "filtro" else f"caderno/{caderno}")
    posicao(tela, "Questão 1 de 6")
    proxima = tela.get_by_role("button", name="Próxima", exact=True)
    proxima.scroll_into_view_if_needed()
    proxima.click()
    posicao(tela, "Questão 2 de 6")
    tela.wait_for_timeout(400)
    antes = tela.evaluate("scrollY")
    assert 0 <= alto_da_questao(tela) < 200
    # Dali em diante a janela nem se mexe, e o botão fica no mesmo lugar.
    lugar = proxima.bounding_box()
    proxima.click()
    posicao(tela, "Questão 3 de 6")
    tela.wait_for_timeout(400)
    assert tela.evaluate("scrollY") == antes
    assert proxima.bounding_box() == lugar


def test_provas_em_paginas(tela, no_ar):
    with no_ar.banco() as con:
        for n in range(1, 121):
            fabrica.prova(con, 1, nome=f"Prova inventada {n:03}", cargo=f"Cargo {n:03}")
    tela.ir("provas")
    linhas = tela.locator("tbody tr")
    paginas = tela.get_by_role("navigation", name="Páginas")
    campo = tela.get_by_label("Ir para a página")
    expect(linhas).to_have_count(50)
    expect(paginas).to_contain_text("de 3")
    expect(tela.get_by_text("120 provas")).to_be_visible()
    expect(tela.get_by_role("button", name="Página anterior")).to_be_disabled()
    primeira = linhas.first.inner_text()
    tela.get_by_role("button", name="Próxima página").click()
    expect(campo).to_have_value("2")
    assert linhas.first.inner_text() != primeira
    segunda = linhas.first.inner_text()
    # Abrir uma prova e voltar deixa na mesma página.
    linhas.first.get_by_role("link").click()
    tela.locator("[data-tela=provas] h1", has_text="Prova inventada").wait_for()
    tela.go_back()
    expect(tela.get_by_role("heading", name="Provas", exact=True)).to_be_visible()
    expect(campo).to_have_value("2")
    assert linhas.first.inner_text() == segunda
    campo.fill("99")
    campo.press("Enter")
    expect(campo).to_have_value("3")
    expect(linhas).to_have_count(20)
    expect(tela.get_by_role("button", name="Próxima página")).to_be_disabled()
    # A busca recomeça da página 1 e, com uma página só, tira a numeração.
    tela.get_by_label("Buscar prova").fill("inventada 007")
    tela.get_by_label("Buscar prova").press("Enter")
    expect(linhas).to_have_count(1)
    expect(paginas).to_be_hidden()


def test_cargo_e_orgao_do_raio_x_em_lista(tela, no_ar):
    with no_ar.banco() as con:
        for n, (cargo, orgao) in enumerate([("Analista", "Prefeitura Inventada"), ("Analista de Rede", "Prefeitura Inventada"), ("Técnico", "Tribunal Inventado")]):
            fabrica.prova(con, lista=[fabrica.questao(n + 1)], nome=f"P{n}", cargo=cargo, orgao=orgao, banca="Um")
    tela.ir("raio-x")
    numero = tela.locator("[data-numero=Provas]")
    expect(numero).to_have_text("3")
    cargo = tela.get_by_label("Cargo")
    cargo.click()
    opcoes = tela.get_by_role("listbox", name="Opções").get_by_role("option")
    expect(opcoes).to_have_count(3)
    cargo.press_sequentially("anali")
    expect(opcoes).to_have_count(2)
    # Escolher vale o nome inteiro; digitar vale o trecho.
    opcoes.filter(has_text="Analista").first.click()
    expect(cargo).to_have_value("Analista")
    expect(numero).to_have_text("1")
    cargo.fill("analista")
    cargo.press("Enter")
    expect(numero).to_have_text("2")
    # A lista de órgãos acompanha o cargo escolhido.
    orgao = tela.get_by_label("Órgão")
    orgao.press("ArrowDown")
    expect(opcoes).to_have_count(1)
    orgao.press("ArrowDown")
    orgao.press("Enter")
    expect(orgao).to_have_value("Prefeitura Inventada")
    expect(numero).to_have_text("2")


def test_as_buscas_deixam_digitar_sem_perder_o_foco(tela, no_ar):
    no = acervo(no_ar)
    with no_ar.banco() as con:
        cadernos.criar(con, "Caderno inventado", [{"tipo": "no", "no": no}])
    for caminho, rotulo in (("arvore", "Buscar matéria ou assunto"), ("classificar", "Matéria ou assunto"), ("cadernos", "Procurar caderno pelo nome"),
                            ("provas", "Buscar prova"), ("busca", "Trecho do enunciado ou código"), ("filtro", "Pesquisar em matéria e assunto"),
                            ("raio-x", "Órgão")):
        tela.ir(caminho)
        campo = tela.locator("main").get_by_label(rotulo, exact=True).first
        campo.click()
        tela.keyboard.type("inventada", delay=130)
        tela.wait_for_timeout(350)
        assert campo.input_value() == "inventada", caminho
        assert campo.evaluate("(e) => e === document.activeElement"), caminho


@pytest.mark.parametrize("largura", [1366, 1920, 2560])
def test_todas_as_telas_no_meio_e_com_a_mesma_largura(chrome, no_ar, largura):
    no = acervo(no_ar)
    with no_ar.banco() as con:
        (caderno,) = cadernos.criar(con, "Caderno inventado", [{"tipo": "no", "no": no}])
        codigo = con.execute("SELECT min(codigo) FROM questao").fetchone()[0]
        prova = con.execute("SELECT min(id) FROM prova").fetchone()[0]
        resolucao.responder(con, codigo, "A", caderno=caderno)
    telas = ["inicio", "cadernos", f"caderno/{caderno}", f"caderno/{caderno}/configuracoes", "filtro", f"filtro?nos={no}", "busca", "revisao", "simulados",
             "estatisticas", "raio-x", "importar", "importar/lote", "provas", f"provas/{prova}", "arvore", f"arvore/{no}", "classificar", "reportadas",
             "lixeira", "preferencias", f"questao/{codigo}", f"resolver/{codigo}"]
    medidas = {}
    with abrir_tela(chrome, no_ar, viewport={"width": largura, "height": 900}) as tela:
        for caminho in telas:
            tela.ir(caminho)
            tela.locator(f"[data-tela='{re.split('[/?]', caminho)[0]}'] h1, [data-tela] article").first.wait_for()
            tela.wait_for_timeout(250)
            esquerda, direita, larga, fora = tela.evaluate("""() => {
              const t = document.querySelector('main > [data-tela]').getBoundingClientRect();
              const m = document.querySelector('main').getBoundingClientRect();
              // Os blocos que ocupam a página toda começam e terminam nas bordas dela.
              const fora = [...document.querySelectorAll('main > [data-tela] > section.folha')].filter((e) => e.offsetWidth)
                .map((e) => e.getBoundingClientRect()).filter((r) => Math.abs(r.left - t.left) > 1 || Math.abs(r.right - t.right) > 1).length;
              return [t.left - m.left, m.right - t.right, t.width, fora];
            }""")
            assert abs(esquerda - direita) <= 1, caminho
            assert fora == 0, caminho
            medidas[caminho] = round(larga)
            assert not tela.evaluate("document.documentElement.scrollWidth > innerWidth"), caminho
    assert len(set(medidas.values())) == 1, medidas
