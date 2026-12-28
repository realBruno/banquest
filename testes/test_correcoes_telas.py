"""Erros das telas achados na revisão do código de 23/12/2026, um teste para cada."""

import re

from playwright.sync_api import expect

from programa.regras import arvore, cadernos, favoritas, provas, simulados
from testes import fabrica
from testes.test_correcoes import apagar_prova
from testes.test_importar import item, rascunho
from testes.test_resolver_telas import alternativa, certa, errada, posicao, preparar, respostas_gravadas


def segurar(tela, padrao, metodo="POST"):
    """Segura os pedidos deste endereço até o teste mandar seguir."""
    presos = []
    tela.route(padrao, lambda rota: presos.append(rota) if rota.request.method == metodo else rota.continue_())
    return presos


def esperar_preso(tela, presos, quantos=1):
    for _ in range(100):
        if len(presos) >= quantos:
            return
        tela.wait_for_timeout(30)
    raise AssertionError("o pedido não saiu")


# Resolver


def test_resultado_que_chega_depois_de_trocar_de_questao_vai_para_a_questao_certa(tela, no_ar):
    caderno, codigos = preparar(no_ar, 3)
    tela.ir(f"caderno/{caderno}")
    posicao(tela, 1, 3)
    presos = segurar(tela, re.compile(r"/responder$"))
    alternativa(tela, certa(1)).check()
    tela.keyboard.press("Enter")
    esperar_preso(tela, presos)
    tela.keyboard.press("ArrowRight")
    posicao(tela, 2, 3)
    presos[0].continue_()
    expect(tela.locator("[data-placar]")).to_have_attribute("title", re.compile("^1 resolvida "))
    # A questão 2 continua em branco, pronta para responder.
    expect(tela.locator("[data-resultado]")).to_have_count(0)
    expect(alternativa(tela, "A")).to_be_enabled()
    tela.unroute(re.compile(r"/responder$"))
    tela.keyboard.press("ArrowLeft")
    posicao(tela, 1, 3)
    expect(tela.locator("[data-resultado='certa']")).to_be_visible()


def test_da_para_responder_a_segunda_enquanto_a_primeira_ainda_vai(tela, no_ar):
    caderno, _ = preparar(no_ar, 3)
    tela.ir(f"caderno/{caderno}")
    presos = segurar(tela, re.compile(r"/responder$"))
    alternativa(tela, certa(1)).check()
    tela.keyboard.press("Enter")
    esperar_preso(tela, presos)
    tela.keyboard.press("ArrowRight")
    posicao(tela, 2, 3)
    alternativa(tela, errada(2)).check()
    tela.keyboard.press("Enter")
    esperar_preso(tela, presos, 2)
    for rota in presos:
        rota.continue_()
    expect(tela.locator("[data-placar]")).to_have_attribute("title", re.compile("^2 resolvidas "))
    expect(tela.locator("[data-resultado='errada']")).to_be_visible()
    assert respostas_gravadas(no_ar) == 2


def test_questao_que_nao_existe_mostra_o_motivo_em_vez_de_travar(tela, no_ar):
    tela.ir("resolver/999")
    tela.get_by_role("button", name="Entendi").click()
    expect(tela.locator("[data-nao-abriu]")).to_be_visible()
    expect(tela.get_by_role("button", name="Tentar de novo")).to_be_visible()


def test_caderno_que_ficou_sem_questoes_abre_e_explica(tela, no_ar):
    with no_ar.banco() as con:
        prova, _ = fabrica.prova(con, 2)
        (caderno,) = cadernos.criar(con, "Vai ficar vazio", [{"tipo": "prova", "prova": prova}])
        provas.excluir(con, prova)
        perdas = provas.perdas(con, prova)
        provas.apagar_de_vez(con, prova, provas.PALAVRA_APAGAR, {c: perdas[c] for c in ("questoes", "respostas")})
    tela.ir(f"caderno/{caderno}")
    expect(tela.locator("[data-caderno-vazio]")).to_contain_text("sem questões")
    tela.wait_for_timeout(1000)  # nenhum erro de código enquanto ela fica aberta
    for aba in ("indice", "estatisticas", "gabarito", "configuracoes", "impressao"):
        tela.ir(f"caderno/{caderno}/{aba}")


def test_trocar_de_questao_com_a_anotacao_escrita_pergunta_antes(tela, no_ar):
    caderno, _ = preparar(no_ar, 3)
    tela.ir(f"caderno/{caderno}")
    posicao(tela, 1, 3)
    tela.keyboard.press("o")
    texto = tela.get_by_role("textbox", name="Texto da anotação")
    texto.fill("Lembrar da exceção.")
    tela.locator(".navegacao-da-questao").get_by_role("button", name="Próxima", exact=True).click()
    caixa = tela.get_by_role("dialog", name="Sair sem salvar o texto?")
    caixa.get_by_role("button", name="Cancelar").click()
    posicao(tela, 1, 3)
    expect(texto).to_have_value("Lembrar da exceção.")
    tela.get_by_role("button", name="Salvar", exact=True).click()
    expect(tela.locator("#avisos")).to_contain_text("Anotação salva.")
    tela.keyboard.press("ArrowRight")  # salva: troca sem perguntar
    posicao(tela, 2, 3)


def test_segurar_a_tecla_da_letra_nao_escolhe_e_risca_sem_parar(tela, no_ar):
    caderno, _ = preparar(no_ar, 3)
    tela.ir(f"caderno/{caderno}")
    posicao(tela, 1, 3)
    for repetida in (False, True, True):
        tela.evaluate("(r) => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'a', repeat: r, bubbles: true, cancelable: true }))", repetida)
    expect(alternativa(tela, "A")).to_be_checked()


def test_preenchimento_automatico_do_navegador_nao_quebra_a_tela(tela, no_ar):
    tela.ir("busca")
    tela.evaluate("document.querySelector('input').dispatchEvent(new Event('keydown', { bubbles: true }))")
    expect(tela.get_by_role("heading", name="Busca de questões")).to_be_visible()


# Não criar duas vezes


def test_dois_cliques_em_gerar_criam_um_caderno_so(tela, no_ar):
    preparar(no_ar, 3)
    tela.goto(f"{no_ar.endereco}#/filtro?formato=objetivas")
    tela.locator("[data-dimensao=bancas]").click()
    tela.get_by_role("checkbox", name="Banca Fictícia").check()
    gerar = tela.get_by_role("button", name="Gerar caderno")
    expect(gerar).to_be_enabled()
    presos = segurar(tela, re.compile(r"/api/filtro/gerar$"))
    gerar.click()
    esperar_preso(tela, presos)
    gerar.click()
    tela.wait_for_timeout(200)
    assert len(presos) == 1
    presos[0].continue_()
    tela.wait_for_url(re.compile(r"#/caderno/\d+"))


def test_enter_repetido_numa_caixa_cria_uma_pasta_so(tela, no_ar):
    tela.ir("cadernos")
    tela.get_by_role("button", name="Nova pasta").click()
    tela.get_by_role("textbox", name="Nome").fill("Tribunais inventados")
    presos = segurar(tela, re.compile(r"/api/cadernos/pastas$"))
    tela.keyboard.press("Enter")
    esperar_preso(tela, presos)
    tela.keyboard.press("Enter")
    tela.wait_for_timeout(200)
    assert len(presos) == 1
    presos[0].continue_()
    expect(tela.get_by_role("dialog")).to_have_count(0)
    expect(tela.get_by_role("link", name="Tribunais inventados")).to_be_visible()


# Respostas atrasadas do programa


def test_valores_atrasados_de_uma_dimensao_nao_cobrem_a_outra(tela, no_ar):
    preparar(no_ar, 3)
    presos = segurar(tela, re.compile(r"/api/filtro/valores\?dimensao=bancas"), "GET")
    tela.ir("filtro")
    tela.locator("[data-dimensao=bancas]").click()
    esperar_preso(tela, presos)
    tela.locator("[data-dimensao=anos]").click()
    expect(tela.get_by_role("checkbox", name="2025")).to_be_visible()
    presos[0].continue_()
    tela.wait_for_timeout(300)
    expect(tela.get_by_role("checkbox", name="2025")).to_be_visible()
    expect(tela.get_by_role("checkbox", name="Banca Fictícia")).to_have_count(0)


def test_grupo_excluido_nao_deixa_a_revisao_vazia(tela, no_ar):
    with no_ar.banco() as con:
        _, (a, b) = fabrica.prova(con, 2)
        g1 = favoritas.criar_grupo(con, "Primeiro")
        g2 = favoritas.criar_grupo(con, "Segundo")
        favoritas.favoritar(con, a, g1)
        favoritas.favoritar(con, b, g2)
    tela.ir("revisao")
    tela.get_by_role("checkbox", name=re.compile("^Favoritas")).check()
    tela.get_by_role("checkbox", name=re.compile("^Segundo")).uncheck()
    expect(tela.locator("[data-total]")).to_have_text("1 questão")
    with no_ar.banco() as con:
        favoritas.excluir_grupo(con, g1)
    tela.ir("inicio")
    tela.ir("revisao")
    expect(tela.locator("[data-total]")).not_to_have_text("0 questões")


def test_remover_uma_questao_do_caderno_fala_no_singular(tela, no_ar):
    with no_ar.banco() as con:
        uma, *_ = arvore.criar(con, "Uma")
        _, codigos = fabrica.prova(con, 3)
        con.execute("UPDATE questao SET no = ? WHERE codigo = ?", (uma, codigos[0]))
        con.commit()
        (caderno,) = cadernos.criar(con, "Três", [{"tipo": "codigos", "codigos": codigos}], organizacao="materia")
    tela.ir(f"caderno/{caderno}/indice")
    tela.get_by_role("button", name="Remover questões").click()
    tela.locator("input[data-topico]").first.check()
    tela.get_by_role("button", name="Finalizar").click()
    caixa = tela.get_by_role("dialog")
    expect(caixa).to_contain_text("1 questão sai deste caderno.")
    caixa.get_by_role("button", name="Remover").click()
    expect(tela.locator("#avisos")).to_contain_text("1 questão removida do caderno.")


def test_questao_em_duas_provas_e_sem_comentario_nao_mostra_um_zero_solto(tela, no_ar):
    with no_ar.banco() as con:
        prova, codigos = fabrica.prova(con, 2)
        outra, _ = fabrica.prova(con, 2, cargo="Outro cargo inventado")
        fabrica.ligar(con, outra, codigos[0], 3)
    tela.ir(f"provas/{prova}")
    expect(tela.locator(".marcas-da-questao")).to_have_text(["Também em outra prova"])


def test_tela_que_demora_avisa_que_esta_abrindo(tela, no_ar):
    tela.ir("lixeira")
    expect(tela.get_by_role("heading", level=1)).to_be_visible()
    presos = segurar(tela, re.compile(r"/api/cadernos$"), "GET")
    tela.evaluate("location.hash = '#/cadernos'")
    esperar_preso(tela, presos)
    expect(tela.locator("#conteudo")).to_have_attribute("aria-busy", "true")
    presos[0].continue_()
    expect(tela.get_by_role("heading", name="Cadernos", level=1)).to_be_visible()
    expect(tela.locator("#conteudo")).not_to_have_attribute("aria-busy", "true")


def test_simulado_que_ficou_sem_questoes_explica_e_deixa_abandonar(tela, no_ar):
    with no_ar.banco() as con:
        prova, _ = fabrica.prova(con, 2)
        s = simulados.criar(con, {"tipo": "prova", "prova": prova}, "Simulado vazio", 3600)
        t = simulados.comecar(con, s)
        apagar_prova(con, prova)
    tela.ir(f"simulados/tentativa/{t}")
    expect(tela.get_by_role("heading", name="Este simulado ficou sem questões")).to_be_visible()
    tela.get_by_role("button", name="Abandonar o simulado").click()
    tela.get_by_role("dialog").get_by_role("button", name="Abandonar", exact=True).click()
    expect(tela.get_by_text("Simulado abandonado.")).to_be_visible()
    with no_ar.banco() as con:
        assert simulados.em_andamento(con) is None


def test_conferencia_que_nao_salvou_avisa_e_manda_de_novo(tela, no_ar):
    with no_ar.banco() as con:
        imp = rascunho(con, 2)
    falhas = []

    def cair(rota):
        if rota.request.method == "PUT" and not falhas:
            falhas.append(rota.request.url)
            return rota.abort()
        return rota.continue_()

    tela.route(re.compile(r"/api/importacoes/\d+/questoes/"), cair)
    tela.ir(f"importar/{imp}")
    enunciado = tela.get_by_label("Enunciado", exact=True)
    enunciado.fill("Primeira versão do enunciado inventado.")
    expect(tela.get_by_role("dialog")).to_be_visible()  # a falha aparece, em vez de se perder em silêncio
    assert len(falhas) == 1
    tela.keyboard.press("Escape")
    tela.locator(".questoes-lidas [role=option]").nth(1).click()
    enunciado.fill("Enunciado inventado da segunda.")
    for _ in range(100):
        with no_ar.banco() as con:
            gravados = [item(con, imp, n)["enunciado"] for n in (1, 2)]
        if gravados[1] == "Enunciado inventado da segunda.":
            break
        tela.wait_for_timeout(50)
    assert gravados == ["Primeira versão do enunciado inventado.", "Enunciado inventado da segunda."]
