"""Fila de classificação: critérios 1, 2 e 9 de classificar.md e as regras da fila."""

import re

import pytest

from programa.regras import arvore, classificacao, provas, questoes, referencias, respostas
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso, NaoEncontrado
from testes import fabrica
from testes.test_arvore import COLAGEM, achar, total


def codigos(fila):
    return [q["codigo"] for q in fila["questoes"]]


def no_de(con, codigo):
    return con.execute("SELECT no FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0]


@pytest.fixture
def cheia(con):
    """40 questões sem matéria e a árvore de exemplo."""
    arvore.colar(con, COLAGEM)
    return fabrica.prova(con, 40)


# Regras


@pytest.mark.criterio("classificar.md", 1)
def test_tres_classificadas_e_uma_pulada_deixam_37(con, cheia):
    assunto = achar(con, "Anulação")
    depois = None
    vistas = []
    for passo in range(4):
        q = classificacao.fila(con, depois=depois)["questoes"][0]
        vistas.append(q["codigo"])
        depois = q["lugar"]
        if passo != 1:  # a segunda é pulada
            classificacao.classificar(con, [q["codigo"]], assunto)
    assert len(set(vistas)) == 4
    assert classificacao.restam(con) == 37
    # A pulada continua na fila, e é a primeira quando se volta ao começo.
    assert codigos(classificacao.fila(con)) == [vistas[1]]


@pytest.mark.criterio("classificar.md", 9)
def test_cinco_saem_de_uma_vez(con, cheia):
    _, todas = cheia
    marcadas = todas[3:8]
    classificacao.classificar(con, marcadas, achar(con, "Contagem"))
    assert classificacao.restam(con) == 35
    assert not set(marcadas) & set(codigos(classificacao.fila(con, limite=100)))
    assert total(con, "Contagem") == 5
    assert total(con, "Matemática das Nuvens") == 5


def test_lote_com_uma_questao_que_nao_existe_nao_grava_nenhuma(con, cheia):
    _, todas = cheia
    with pytest.raises(NaoEncontrado):
        classificacao.classificar(con, [todas[0], 999999], achar(con, "Contagem"))
    assert classificacao.restam(con) == 40
    with pytest.raises(NaoEncontrado):
        classificacao.classificar(con, [todas[0]], 999999)
    with pytest.raises(ErroDeUso):
        classificacao.classificar(con, [], achar(con, "Contagem"))


def test_fila_segue_a_ordem_da_prova(con):
    """A ordem é a da prova, mesmo quando as questões entraram em outra ordem."""
    with gravacao(con):
        prova = provas.criar(con, fabrica.dados())
        for numero in (3, 1, 2):
            fabrica.ligar(con, prova, questoes.criar(con, fabrica.questao(numero), "prova"), numero)
        referencias.refazer_da_prova(con, prova)
    assert [q["numero"] for q in classificacao.fila(con, limite=10)["questoes"]] == [1, 2, 3]
    assert [q["numero"] for q in classificacao.fila(con, prova=prova, limite=10)["questoes"]] == [1, 2, 3]


def test_fila_limitada_a_prova_e_a_parte(con):
    a, _ = fabrica.prova(con, lista=[fabrica.questao(n, parte="Gerais" if n < 4 else "Específicos") for n in range(1, 11)])
    b, _ = fabrica.prova(con, 5, nome="Outra prova")
    partes = {p["nome"]: p["id"] for p in provas.partes(con, a)}
    assert classificacao.restam(con) == 15
    assert classificacao.restam(con, prova=a) == 10
    assert classificacao.restam(con, prova=b) == 5
    fila = classificacao.fila(con, prova=a, parte=partes["Gerais"], limite=100)
    assert [q["numero"] for q in fila["questoes"]] == [1, 2, 3]
    assert fila["restam"] == 3 and {q["parte"] for q in fila["questoes"]} == {"Gerais"}


def test_fila_em_pedacos_nao_repete_nem_perde(con):
    for n in range(3):
        fabrica.prova(con, 7, nome=f"Prova {n}")
    for prova in (None, 2):
        vistas, depois, mais = [], None, True
        while mais:
            r = classificacao.fila(con, prova=prova, limite=4, depois=depois)
            vistas += codigos(r)
            depois, mais = r["questoes"][-1]["lugar"], r["mais"]
        assert vistas == sorted(set(vistas)) and len(vistas) == (7 if prova else 21)


def test_so_com_materia_tem_recorte_proprio(con, cheia):
    _, todas = cheia
    classificacao.classificar(con, todas[:4], achar(con, "Direito Inventado"))
    classificacao.classificar(con, todas[4:6], achar(con, "Anulação"))
    assert classificacao.restam(con) == 34
    so = classificacao.fila(con, "so_materia", limite=100)
    assert codigos(so) == todas[:4] and so["restam"] == 4
    # Ao ganhar o assunto, sai do recorte.
    classificacao.classificar(con, todas[:1], achar(con, "Atos de fantasia"))
    assert classificacao.restam(con, "so_materia") == 3


def test_prova_na_lixeira_sai_da_fila(con):
    prova, _ = fabrica.prova(con, 5)
    fabrica.prova(con, 3, nome="Outra prova")
    provas.excluir(con, prova)
    assert classificacao.restam(con) == 3
    provas.restaurar(con, prova)
    assert classificacao.restam(con) == 8


def test_classificar_nao_mexe_nas_respostas(con, cheia):
    _, todas = cheia
    respostas.registrar(con, todas[0], "B", origem="caderno")
    antes = [tuple(r) for r in con.execute("SELECT * FROM resposta")]
    classificacao.classificar(con, todas[:2], achar(con, "Anulação"))
    assert [tuple(r) for r in con.execute("SELECT * FROM resposta")] == antes


def test_desfazer_devolve_cada_uma_ao_lugar_de_antes(con, cheia):
    _, todas = cheia
    a, b = achar(con, "Anulação"), achar(con, "Contagem")
    classificacao.classificar(con, todas[:1], a)
    anteriores = classificacao.classificar(con, todas[:3], b)
    # Uma delas foi mudada depois; essa mudança mais nova é mantida.
    classificacao.classificar(con, todas[2:3], a)
    assert classificacao.desfazer(con, anteriores, b) == 2
    assert [no_de(con, c) for c in todas[:3]] == [a, None, a]


def test_desfazer_quando_o_no_de_antes_foi_excluido(con, cheia):
    _, todas = cheia
    a, b = achar(con, "Anulação"), achar(con, "Contagem")
    classificacao.classificar(con, todas[:1], a)
    anteriores = classificacao.classificar(con, todas[:1], b)
    arvore.excluir(con, a)
    classificacao.desfazer(con, anteriores, b)
    assert no_de(con, todas[0]) is None


# Telas


@pytest.fixture
def na_fila(tela, no_ar):
    with no_ar.banco() as con:
        arvore.colar(con, COLAGEM)
        fabrica.prova(con, lista=[fabrica.questao(n, parte="Gerais" if n <= 10 else "Específicos") for n in range(1, 41)])
    tela.ir("classificar")
    tela.get_by_text("Restam 40 questões.").wait_for()
    return tela


def restam(tela, texto):
    tela.locator(".cabeca [role=status]").get_by_text(texto, exact=True).wait_for()


@pytest.mark.criterio("classificar.md", 1)
@pytest.mark.criterio("classificar.md", 2)
def test_fila_so_com_o_teclado(na_fila, no_ar):
    t = na_fila
    busca = t.get_by_role("combobox", name="Matéria ou assunto")
    assert busca.evaluate("e => e === document.activeElement")
    t.get_by_role("heading", name="Questão 1", exact=True).wait_for()
    t.keyboard.type("anulacao")  # sem acento
    t.keyboard.press("Enter")
    restam(t, "Restam 39 questões.")
    t.get_by_role("heading", name="Questão 2", exact=True).wait_for()
    t.keyboard.press("Alt+p")
    t.get_by_role("heading", name="Questão 3", exact=True).wait_for()
    t.keyboard.press("Alt+r")
    restam(t, "Restam 38 questões.")
    t.get_by_role("heading", name="Questão 4", exact=True).wait_for()
    t.keyboard.press("Alt+r")
    restam(t, "Restam 37 questões.")
    assert busca.evaluate("e => e === document.activeElement")
    with no_ar.banco() as con:
        assunto = achar(con, "Anulação")
        assert [no_de(con, c) for c in (1, 2, 3, 4)] == [assunto, None, assunto, assunto]


def test_desfazer_na_fila_traz_a_questao_de_volta(na_fila, no_ar):
    t = na_fila
    assert t.get_by_role("button", name="Desfazer").is_disabled()
    t.keyboard.type("contagem")
    t.keyboard.press("Enter")
    t.get_by_role("heading", name="Questão 2", exact=True).wait_for()
    t.keyboard.press("Alt+z")
    restam(t, "Restam 40 questões.")
    t.get_by_role("heading", name="Questão 1", exact=True).wait_for()
    with no_ar.banco() as con:
        assert no_de(con, 1) is None


def test_setas_escolhem_na_arvore(na_fila, no_ar):
    t = na_fila
    for tecla in ("ArrowDown", "ArrowRight", "ArrowDown", "Enter"):
        t.keyboard.press(tecla)
    restam(t, "Restam 39 questões.")
    with no_ar.banco() as con:
        assert no_de(con, 1) == achar(con, "Atos de fantasia")


@pytest.mark.criterio("classificar.md", 9)
def test_lote_pela_lista(na_fila, no_ar):
    t = na_fila
    t.get_by_role("button", name="Em lista").click()
    caixinhas = t.locator("tbody input")
    caixinhas.nth(39).wait_for()
    # Sem nada marcado, escolher um nó não faz nada.
    t.keyboard.type("medidas")
    t.keyboard.press("Enter")
    t.get_by_text("Marque ao menos uma questão da lista.").wait_for()
    caixinhas.nth(2).click()
    caixinhas.nth(6).click(modifiers=["Shift"])
    t.get_by_text("5 questões marcadas.").wait_for()
    # Digitar já busca na árvore, mesmo com o foco na caixinha.
    t.get_by_role("combobox", name="Matéria ou assunto").fill("")
    caixinhas.nth(6).focus()
    t.keyboard.type("medidas")
    t.keyboard.press("Enter")
    restam(t, "Restam 35 questões.")
    assert caixinhas.count() == 35
    with no_ar.banco() as con:
        assert total(con, "Medidas") == 5
        assert [no_de(con, c) for c in range(3, 8)] == [achar(con, "Medidas")] * 5
    t.get_by_role("button", name="Desfazer").click()
    restam(t, "Restam 40 questões.")


def test_lista_continua_com_mostrar_mais(tela, no_ar):
    with no_ar.banco() as con:
        arvore.criar(con, "Matéria única")
        fabrica.prova(con, 70)
    tela.ir("classificar?modo=lista")
    tela.locator("tbody input").nth(49).wait_for()
    assert tela.locator("tbody input").count() == 50
    tela.get_by_role("button", name="Mostrar mais").click()
    tela.locator("tbody tr").nth(69).wait_for()
    tela.get_by_label("Marcar todas as mostradas").check()
    tela.get_by_text("70 questões marcadas.").wait_for()
    tela.keyboard.type("unica")
    tela.keyboard.press("Enter")
    tela.get_by_role("heading", name="Tudo classificado").wait_for()
    restam(tela, "Nenhuma questão na fila.")


def test_criar_o_no_que_a_busca_nao_achou(na_fila, no_ar):
    t = na_fila
    t.keyboard.type("Nuvens médias")
    t.get_by_text("Nada com “Nuvens médias”.").wait_for()
    t.keyboard.press("Enter")
    caixa = t.get_by_role("dialog")
    caixa.get_by_label("Nome").wait_for()
    t.keyboard.type("contagem")
    t.keyboard.press("Enter")
    restam(t, "Restam 39 questões.")
    with no_ar.banco() as con:
        no = no_de(con, 1)
        assert arvore.caminho(con, no) == ["Matemática das Nuvens", "Contagem", "Nuvens médias"]


def test_arvore_vazia_cria_a_primeira_materia(tela, no_ar):
    with no_ar.banco() as con:
        fabrica.prova(con, 2)
    tela.ir("classificar")
    tela.get_by_text("A árvore está vazia.").wait_for()
    tela.keyboard.type("Botânica lunar")
    tela.keyboard.press("Enter")
    restam(tela, "Resta 1 questão.")
    tela.keyboard.press("Alt+r")
    tela.get_by_role("heading", name="Tudo classificado").wait_for()
    with no_ar.banco() as con:
        assert total(con, "Botânica lunar") == 2


def test_puladas_voltam_no_fim(tela, no_ar):
    with no_ar.banco() as con:
        fabrica.prova(con, 2)
    tela.ir("classificar")
    tela.keyboard.press("Alt+p")
    tela.get_by_role("heading", name="Questão 2", exact=True).wait_for()
    tela.keyboard.press("Alt+p")
    tela.get_by_role("heading", name="Você chegou ao fim da fila").wait_for()
    tela.keyboard.press("Enter")  # o foco já está em "Voltar ao começo"
    tela.get_by_role("heading", name="Questão 1", exact=True).wait_for()


def test_limitar_a_prova_e_parte_pela_tela(na_fila, no_ar):
    t = na_fila
    with no_ar.banco() as con:
        fabrica.prova(con, 3, nome="Prova do Observatório")
    t.get_by_role("button", name="Escolher uma").click()
    t.get_by_label("Buscar prova").fill("observatorio")
    t.get_by_role("button", name="Escolher Prova do Observatório").click()
    restam(t, "Restam 3 questões nesta prova.")
    t.get_by_role("button", name="Trocar").click()
    t.get_by_role("button", name="Escolher Prova objetiva de Analista").click()
    restam(t, "Restam 40 questões nesta prova.")
    t.get_by_label("Parte da prova").select_option("Específicos")
    restam(t, "Restam 30 questões nesta prova.")
    t.get_by_role("heading", name="Questão 11", exact=True).wait_for()
    # O endereço guarda o recorte, então voltar de outra página não perde o lugar.
    assert re.search(r"prova=1&parte=2", t.url)


def test_so_com_materia_abre_a_materia(na_fila, no_ar):
    t = na_fila
    with no_ar.banco() as con:
        classificacao.classificar(con, [5], achar(con, "Matemática das Nuvens"))
    t.get_by_label("Mostrar").select_option("so_materia")
    restam(t, "Resta 1 questão.")
    t.get_by_text("Matéria atual: Matemática das Nuvens").wait_for()
    t.get_by_role("treeitem", name=re.compile("^Contagem")).click()
    t.get_by_role("heading", name="Nenhuma questão só com matéria").wait_for()


def test_mudar_a_classificacao_na_pagina_da_questao(na_fila, no_ar):
    t = na_fila
    t.ir("questao/7")
    t.get_by_role("button", name="Classificar", exact=True).click()
    t.keyboard.type("revogacao")
    t.keyboard.press("Enter")
    t.locator("#classificacao", has_text="Direito Inventado › Atos de fantasia › Revogação").wait_for()
    t.get_by_role("button", name="Mudar matéria e assunto").click()
    t.get_by_role("treeitem", name=re.compile("Sem matéria")).click()
    t.locator("#classificacao", has_text="Sem matéria").wait_for()
    with no_ar.banco() as con:
        assert no_de(con, 7) is None


def test_no_celular_a_arvore_abre_em_tela_cheia(na_fila, no_ar):
    t = na_fila
    t.set_viewport_size({"width": 390, "height": 780})
    t.get_by_role("button", name="Escolher matéria e assunto").click()
    caixa = t.get_by_role("dialog")
    tamanho = caixa.bounding_box()
    assert tamanho["width"] == 390 and tamanho["height"] == 780
    t.keyboard.type("medidas")
    caixa.get_by_role("treeitem", name=re.compile("^Medidas")).click()
    restam(t, "Restam 39 questões.")
    assert t.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_tecla_presa_nao_classifica_varias(na_fila, no_ar):
    t = na_fila
    t.keyboard.type("medidas")
    t.keyboard.press("Enter")
    t.get_by_role("heading", name="Questão 2", exact=True).wait_for()
    t.keyboard.down("Alt")
    for _ in range(8):  # sem soltar, o navegador repete a tecla
        t.keyboard.down("r")
    t.keyboard.up("r")
    t.keyboard.up("Alt")
    t.get_by_role("heading", name="Questão 3", exact=True).wait_for()
    restam(t, "Restam 38 questões.")
