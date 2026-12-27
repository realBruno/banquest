"""Resolução e cadernos pelas telas, no navegador. Questões inventadas."""

import json
import os
import re
import signal
import time
import urllib.request

import pytest
from playwright.sync_api import expect

from programa.regras import banco, cadernos, resolucao
from testes import fabrica
from testes.conftest import abrir_tela
from testes.test_base import _abrir_de_verdade

# Gabarito da questão n da fábrica: "ABCDE"[n % 5]. A questão 1 é B; a 2, C; a 3, D; a 4, E; a 5, A.
GABARITO = "ABCDE"


def certa(n):
    return GABARITO[n % 5]


def errada(n):
    return "A" if certa(n) != "A" else "B"


def preparar(no_ar, quantas=20, nome="Caderno de teste", **mudancas):
    with no_ar.banco() as con:
        prova, codigos = fabrica.prova(con, quantas, **mudancas)
        (caderno,) = cadernos.criar(con, nome, [{"tipo": "prova", "prova": prova}])
    return caderno, codigos


def respostas_gravadas(no_ar):
    with no_ar.banco() as con:
        return con.execute("SELECT count(*) FROM resposta").fetchone()[0]


def alternativa(tela, letra):
    return tela.get_by_role("radio", name=re.compile(f"^Alternativa {letra}:"))


def posicao(tela, n, total=20):
    milhar = lambda x: f"{x:,}".replace(",", ".")  # noqa: E731
    expect(tela.locator(".posicao")).to_have_text(f"Questão {milhar(n)} de {milhar(total)}")


# Responder


@pytest.mark.criterio("resolucao.md", 1)
def test_sem_escolha_responder_fica_desabilitado_e_enter_nao_grava(tela, no_ar):
    caderno, _ = preparar(no_ar)
    tela.ir(f"caderno/{caderno}")
    expect(tela.get_by_role("button", name="Responder")).to_be_disabled()
    tela.keyboard.press("Enter")
    tela.wait_for_timeout(300)
    assert respostas_gravadas(no_ar) == 0


@pytest.mark.criterio("resolucao.md", 2)
def test_acerto_destaca_e_soma_no_placar(tela, no_ar):
    caderno, _ = preparar(no_ar)
    tela.ir(f"caderno/{caderno}")
    alternativa(tela, certa(1)).check()
    tela.get_by_role("button", name="Responder").click()
    expect(tela.locator("[data-resultado=certa]")).to_contain_text("acertou")
    expect(tela.locator(f".alternativa-resolver[data-letra={certa(1)}]")).to_have_class(re.compile("marcada certa"))
    expect(tela.locator("[data-placar]")).to_have_text("1 resolvida · 1 acerto · 0 erros · 100% de acerto")


@pytest.mark.criterio("resolucao.md", 3)
def test_erro_destaca_as_duas_e_diz_a_correta(tela, no_ar):
    caderno, _ = preparar(no_ar)
    tela.ir(f"caderno/{caderno}")
    alternativa(tela, errada(1)).check()
    tela.keyboard.press("Enter")
    expect(tela.locator("[data-resultado=errada]")).to_have_text(re.compile(f"Você errou. A resposta certa é {certa(1)}."))
    expect(tela.locator(f".alternativa-resolver[data-letra={errada(1)}]")).to_have_class(re.compile("marcada errada"))
    expect(tela.locator(f".alternativa-resolver[data-letra={certa(1)}]")).to_have_class(re.compile("correta"))


@pytest.mark.criterio("resolucao.md", 4)
def test_letra_duas_vezes_risca(tela, no_ar):
    caderno, _ = preparar(no_ar)
    tela.ir(f"caderno/{caderno}")
    tela.locator(".posicao").wait_for()
    tela.keyboard.press("c")
    expect(alternativa(tela, "C")).to_be_checked()
    tela.keyboard.press("c")
    expect(tela.locator(".alternativa-resolver[data-letra=C]")).to_have_class(re.compile("riscada"))
    expect(alternativa(tela, "C")).not_to_be_checked()
    expect(tela.get_by_role("button", name="Responder")).to_be_disabled()


@pytest.mark.criterio("resolucao.md", 14)
def test_discursiva_marcada_como_feita_e_desmarcada(tela, no_ar):
    with no_ar.banco() as con:
        prova, _ = fabrica.prova(con, lista=[fabrica.questao(1, tipo="discursiva")])
        (caderno,) = cadernos.criar(con, "Discursiva", [{"tipo": "prova", "prova": prova}])
    tela.ir(f"caderno/{caderno}")
    tela.get_by_role("button", name="Marcar como feita").click()
    tela.get_by_label("Nota (opcional)").fill("7")
    tela.get_by_role("dialog").get_by_role("button", name="Marcar como feita").click()
    expect(tela.locator("[data-resultado=feita]")).to_contain_text("Você marcou esta questão como feita, com nota 7.")
    expect(tela.get_by_role("button", name="Marcar como feita")).to_have_count(0)
    tela.get_by_role("button", name="Desmarcar").click()  # D4: pode ser desmarcada
    expect(tela.get_by_role("button", name="Marcar como feita")).to_be_visible()


# Navegar


@pytest.mark.criterio("resolucao.md", 8)
def test_anterior_da_primeira_e_a_ultima(tela, no_ar):
    caderno, _ = preparar(no_ar)
    tela.ir(f"caderno/{caderno}")
    posicao(tela, 1)
    tela.keyboard.press("ArrowLeft")
    posicao(tela, 20)


@pytest.mark.criterio("resolucao.md", 18)
def test_proxima_da_ultima_e_a_primeira(tela, no_ar):
    caderno, _ = preparar(no_ar)
    tela.ir(f"caderno/{caderno}/questoes?n=20")
    posicao(tela, 20)
    tela.get_by_role("button", name="Próxima", exact=True).first.click()
    posicao(tela, 1)


@pytest.mark.criterio("resolucao.md", 9)
def test_numero_que_nao_existe_avisa_e_fica(tela, no_ar):
    caderno, _ = preparar(no_ar)
    tela.ir(f"caderno/{caderno}")
    posicao(tela, 1)
    tela.get_by_label("Número da questão").fill("99")
    tela.get_by_label("Número da questão").press("Enter")
    expect(tela.locator(".aviso")).to_contain_text("Digite um número de 1 a 20.")
    posicao(tela, 1)
    tela.get_by_label("Número da questão").fill("7")
    tela.get_by_label("Número da questão").press("Enter")
    posicao(tela, 7)


@pytest.mark.criterio("resolucao.md", 10)
def test_proxima_nao_resolvida_e_desfazer(tela, no_ar):
    caderno, codigos = preparar(no_ar)
    with no_ar.banco() as con:
        for n, codigo in enumerate(codigos[:4], 1):
            resolucao.responder(con, codigo, certa(n), caderno=caderno)
    tela.ir(f"caderno/{caderno}/questoes?n=2")
    posicao(tela, 2)
    tela.keyboard.press("n")
    posicao(tela, 5)
    tela.keyboard.press("z")
    posicao(tela, 2)


def test_toques_rapidos_nao_pulam_questoes_demais(tela, no_ar):
    caderno, _ = preparar(no_ar)
    tela.ir(f"caderno/{caderno}")
    posicao(tela, 1)
    for _ in range(5):
        tela.keyboard.press("ArrowRight")
    tela.wait_for_timeout(500)
    numero = int(re.search(r"Questão (\d+)", tela.locator(".posicao").inner_text()).group(1))
    assert 2 <= numero <= 6


@pytest.mark.criterio("resolucao.md", 11)
def test_anotada_aparece_preenchida_em_outro_caderno(tela, no_ar):
    caderno, codigos = preparar(no_ar, 3)
    with no_ar.banco() as con:
        (outro,) = cadernos.criar(con, "Outro", [{"tipo": "codigos", "codigos": codigos}])
    tela.ir(f"caderno/{caderno}")
    tela.get_by_role("button", name=re.compile("^Anotação")).click()
    tela.get_by_label("Texto da anotação").fill("Lembrar da bandeira azul.")
    tela.get_by_role("button", name="Salvar").click()
    expect(tela.locator(".aviso")).to_contain_text("Anotação salva.")
    tela.ir(f"caderno/{outro}")
    expect(tela.get_by_role("button", name="Anotação, preenchida")).to_be_visible()


# Tempo e posição


@pytest.mark.criterio("resolucao.md", 12)
def test_reabre_na_questao_vista_com_o_tempo(tela, no_ar):
    caderno, codigos = preparar(no_ar)
    with no_ar.banco() as con:
        resolucao.guardar_lugar(con, caderno, None, 75)
    tela.ir(f"caderno/{caderno}")
    posicao(tela, 1)
    tela.keyboard.press("ArrowRight")
    posicao(tela, 2)
    tela.ir("cadernos")
    expect(tela.locator("main h1")).to_have_text("Cadernos")
    tela.ir(f"caderno/{caderno}")
    posicao(tela, 2)
    minutos, segundos = map(int, tela.locator("[data-cronometro]").inner_text().split(":"))
    assert 75 <= minutos * 60 + segundos < 120


@pytest.mark.criterio("resolucao.md", 13)
def test_pausado_o_cronometro_nao_anda(tela, no_ar):
    caderno, _ = preparar(no_ar)
    tela.clock.install()
    tela.ir(f"caderno/{caderno}")
    cronometro = tela.locator("[data-cronometro]")
    tela.clock.run_for(3000)
    expect(cronometro).not_to_have_text("00:00")
    tela.keyboard.press("p")
    expect(tela.locator("[data-pausar]")).to_have_attribute("aria-pressed", "true")
    parado = cronometro.inner_text()
    tela.clock.run_for(10000)
    expect(cronometro).to_have_text(parado)
    tela.keyboard.press("p")
    tela.clock.run_for(2000)
    expect(cronometro).not_to_have_text(parado)


# Marcar sem enviar


@pytest.mark.criterio("resolucao.md", 16)
def test_marcada_continua_depois_de_recarregar(tela, no_ar):
    caderno, _ = preparar(no_ar)
    tela.ir(f"caderno/{caderno}")
    alternativa(tela, "D").check()
    expect(tela.locator("[data-pendentes]")).to_contain_text("1 questão marcada e não enviada.")
    tela.wait_for_timeout(300)
    tela.reload()
    expect(alternativa(tela, "D")).to_be_checked()
    expect(tela.locator("[data-placar]")).to_have_text("0 resolvidas · 0 acertos · 0 erros")
    assert respostas_gravadas(no_ar) == 0


@pytest.mark.criterio("resolucao.md", 17)
def test_enter_tres_vezes_grava_uma_resposta(tela, no_ar):
    caderno, _ = preparar(no_ar)
    tela.ir(f"caderno/{caderno}")
    alternativa(tela, "A").check()
    for _ in range(3):
        tela.keyboard.press("Enter")
    tela.locator("[data-resultado]").wait_for()
    tela.keyboard.press("Enter")
    tela.keyboard.press("b")  # outra alternativa não tem efeito
    tela.wait_for_timeout(300)
    assert respostas_gravadas(no_ar) == 1


@pytest.mark.criterio("resolucao.md", 19)
def test_tres_pendentes_avisam_e_levam_a_proxima(tela, no_ar):
    caderno, _ = preparar(no_ar)
    tela.ir(f"caderno/{caderno}")
    for n in (1, 2, 3):
        posicao(tela, n)
        tela.keyboard.press("a")
        expect(alternativa(tela, "A")).to_be_checked()
        tela.keyboard.press("ArrowRight")
    posicao(tela, 4)
    tela.get_by_label("Número da questão").fill("9")
    tela.get_by_label("Número da questão").press("Enter")
    posicao(tela, 9)
    expect(tela.locator("[data-pendentes]")).to_contain_text("3 questões marcadas e não enviadas.")
    tela.get_by_role("button", name="Ir à próxima pendente").click()
    posicao(tela, 1)
    tela.get_by_role("button", name="Enviar todas").click()
    expect(tela.locator("[data-placar]")).to_contain_text("3 resolvidas")
    expect(tela.locator("[data-pendentes]")).to_have_count(0)


# Painéis


def test_comentario_pede_licenca_antes_de_revelar(tela, no_ar):
    caderno, codigos = preparar(no_ar, 3)
    with no_ar.banco() as con:
        resolucao.guardar_comentario(con, codigos[0], "A bandeira é azul por causa do céu.")
    tela.ir(f"caderno/{caderno}")
    posicao(tela, 1, 3)
    tela.keyboard.press("s")
    expect(tela.locator("#painel-da-questao")).to_contain_text("mostra a resposta certa")
    tela.get_by_role("button", name="Mostrar a resposta e o comentário").click()
    expect(tela.locator("#painel-da-questao")).to_contain_text(f"Resposta certa: {certa(1)}")
    expect(tela.locator("#painel-da-questao")).to_contain_text("azul por causa do céu")
    tela.keyboard.press("s")  # a mesma tecla fecha
    expect(tela.locator("#painel-da-questao")).to_be_hidden()


def test_favoritar_pelo_painel_e_direto_com_desfazer(tela, no_ar):
    caderno, codigos = preparar(no_ar, 3)
    tela.ir(f"caderno/{caderno}")
    posicao(tela, 1, 3)
    tela.keyboard.press("w")
    tela.get_by_label("Ou crie um grupo").fill("Bandeiras")
    tela.get_by_role("button", name="Criar e guardar").click()
    expect(tela.locator(".aviso").last).to_contain_text("Grupo “Bandeiras” criado")
    expect(tela.get_by_role("button", name="Favorita, guardada")).to_be_visible()
    tela.keyboard.press("ArrowRight")
    posicao(tela, 2, 3)
    tela.keyboard.press("Shift+W")
    expect(tela.locator(".aviso").last).to_contain_text("Guardada em “Bandeiras”.")  # D31: o último grupo
    tela.locator(".aviso").last.get_by_role("button", name="Desfazer").click()
    expect(tela.get_by_role("button", name="Favorita", exact=True)).to_be_visible()
    with no_ar.banco() as con:
        assert [r[0] for r in con.execute("SELECT questao FROM favorita")] == [codigos[0]]


def test_questao_sozinha_entra_como_fora_de_cadernos(tela, no_ar):
    _, codigos = preparar(no_ar, 2)
    tela.ir(f"resolver/{codigos[1]}")
    expect(tela.get_by_role("button", name="Próxima")).to_have_count(0)
    alternativa(tela, certa(2)).check()
    tela.keyboard.press("Enter")
    expect(tela.locator("[data-resultado=certa]")).to_be_visible()
    with no_ar.banco() as con:
        assert con.execute("SELECT origem FROM resposta").fetchone()[0] == "previa"


def test_marcador_de_ocultar_fica_guardado(tela, no_ar):
    caderno, _ = preparar(no_ar, 3)
    tela.ir(f"caderno/{caderno}")
    tela.get_by_role("button", name="Ocultar assunto").click()
    expect(tela.locator("[data-ocultavel=assunto]")).to_contain_text("Assunto oculto")
    tela.wait_for_timeout(300)
    tela.reload()
    expect(tela.locator("[data-ocultavel=assunto]")).to_contain_text("Assunto oculto")


# Abas do caderno


@pytest.mark.criterio("cadernos.md", 7)
def test_gabarito_sem_marcas_nao_envia(tela, no_ar):
    caderno, _ = preparar(no_ar, 5)
    tela.ir(f"caderno/{caderno}/gabarito")
    expect(tela.locator("[data-enviar]")).to_be_disabled()


@pytest.mark.criterio("cadernos.md", 8)
def test_gabarito_envia_duas_marcadas(tela, no_ar):
    caderno, _ = preparar(no_ar, 5)
    tela.ir(f"caderno/{caderno}/gabarito")
    tela.get_by_role("button", name=f"Marcar {certa(1)} na questão 1").click()
    tela.get_by_role("button", name=f"Marcar {errada(3)} na questão 3").click()
    expect(tela.locator("[data-enviar]")).to_have_text("Enviar 2 respostas marcadas")
    tela.locator("[data-enviar]").click()
    linhas = tela.locator(".gabarito-do-caderno tbody tr")
    expect(linhas.nth(0)).to_contain_text("Acerto")
    expect(linhas.nth(2)).to_contain_text("Erro")
    expect(linhas.nth(0)).to_contain_text("hoje")
    for i in (1, 3, 4):
        expect(linhas.nth(i)).to_contain_text("Não resolvida")
    with no_ar.banco() as con:
        assert {r[0] for r in con.execute("SELECT tempo FROM resposta")} == {None}


@pytest.mark.criterio("cadernos.md", 10)
def test_estatisticas_base_todas_e_resolvidas_na_tela(tela, no_ar):
    caderno, codigos = preparar(no_ar, 20)
    with no_ar.banco() as con:
        for n, codigo in enumerate(codigos[:3], 1):
            resolucao.responder(con, codigo, certa(n), caderno=caderno)
        resolucao.responder(con, codigos[3], errada(4), caderno=caderno)
    tela.ir(f"caderno/{caderno}/estatisticas")
    expect(tela.locator("[data-percentual]")).to_have_text("15%")
    tela.get_by_label("Só as resolvidas").check()
    expect(tela.locator("[data-percentual]")).to_have_text("75%")


@pytest.mark.criterio("cadernos.md", 13)
def test_subconjunto_vazio_desabilita_criar_e_zerar(tela, no_ar):
    caderno, _ = preparar(no_ar, 5)
    tela.ir(f"caderno/{caderno}/estatisticas")
    erros = tela.locator("tr[data-recorte=erradas]")
    expect(erros.get_by_role("button", name="Criar caderno: erros")).to_be_disabled()
    expect(erros.get_by_role("button", name="Zerar: erros")).to_be_disabled()
    expect(tela.locator("tr[data-recorte=todas]").get_by_role("button").first).to_be_enabled()


@pytest.mark.criterio("cadernos.md", 14)
def test_cancelar_o_zerar_nao_muda_nada(tela, no_ar):
    caderno, codigos = preparar(no_ar, 5)
    with no_ar.banco() as con:
        resolucao.responder(con, codigos[0], errada(1), caderno=caderno)
    tela.ir(f"caderno/{caderno}/estatisticas")
    tela.get_by_role("button", name="Zerar: erros").click()
    tela.get_by_role("dialog").get_by_role("button", name="Cancelar").click()
    expect(tela.locator("tr[data-recorte=erradas] td").first).to_have_text("1")
    with no_ar.banco() as con:
        assert resolucao.placar(con, caderno)["erradas"] == 1


def test_zerar_os_erros_pela_tela_volta_para_as_questoes(tela, no_ar):
    caderno, codigos = preparar(no_ar, 5)
    with no_ar.banco() as con:
        for n, codigo in enumerate(codigos[:3], 1):
            resolucao.responder(con, codigo, certa(n), caderno=caderno)
        resolucao.responder(con, codigos[3], errada(4), caderno=caderno)
    tela.ir(f"caderno/{caderno}/estatisticas")
    tela.get_by_role("button", name="Zerar: erros").click()
    tela.get_by_role("dialog").get_by_role("button", name="Zerar").click()
    expect(tela.locator("[data-placar]")).to_have_text("3 resolvidas · 3 acertos · 0 erros · 100% de acerto")


def test_criar_caderno_dos_erros_pela_tela(tela, no_ar):
    caderno, codigos = preparar(no_ar, 6)
    with no_ar.banco() as con:
        resolucao.responder(con, codigos[1], errada(2), caderno=caderno)
        resolucao.responder(con, codigos[2], errada(3), caderno=caderno)
    tela.ir(f"caderno/{caderno}/estatisticas")
    tela.get_by_role("button", name="Criar caderno: erros").click()
    expect(tela.get_by_label("Nome do caderno")).to_have_value("Erros de Caderno de teste")
    tela.get_by_role("button", name="Criar e abrir").click()
    expect(tela.locator("main h1")).to_have_text("Erros de Caderno de teste")
    posicao(tela, 1, 2)
    expect(tela.locator("[data-placar]")).to_have_text("0 resolvidas · 0 acertos · 0 erros")


@pytest.mark.criterio("cadernos.md", 3)
def test_importar_respostas_informa_na_tela(tela, no_ar):
    caderno, codigos = preparar(no_ar, 4)
    with no_ar.banco() as con:
        resolucao.responder(con, codigos[0], errada(1), caderno=caderno)
        novo = resolucao.de_recorte(con, caderno, "erradas", "Erros")
        resolucao.responder(con, codigos[0], certa(1), caderno=novo)
    tela.ir(f"caderno/{caderno}/configuracoes")
    tela.get_by_role("button", name="Importar respostas").click()
    tela.get_by_role("dialog").get_by_role("button", name="Importar").click()
    expect(tela.locator("[data-mensagem]")).to_have_text("1 resposta importada.")
    tela.ir(f"caderno/{caderno}")
    expect(tela.locator("[data-resultado=certa]")).to_be_visible()


@pytest.mark.criterio("cadernos.md", 12)
def test_atalho_confirma_e_aparece_no_inicio(tela, no_ar):
    caderno, _ = preparar(no_ar, 3, nome="Caderno do atalho")
    tela.ir(f"caderno/{caderno}/configuracoes")
    tela.get_by_role("button", name="Criar atalho no início").click()
    expect(tela.locator(".aviso")).to_contain_text("Atalho criado.")
    tela.ir("inicio")
    tela.get_by_role("button", name="Atalhos").click()  # painel.md: a lista troca no lugar
    expect(tela.locator("[data-atalhos]")).to_contain_text("Caderno do atalho")


def test_verificar_mostra_a_oferta_e_cancelar_nao_muda(tela, no_ar):
    with no_ar.banco() as con:
        from programa.regras import arvore
        materia, _ = arvore.criar(con, "Nuvens")
        fabrica.prova(con, 50, no=materia)
        (caderno,) = cadernos.criar(con, "Vinte", [{"tipo": "no", "no": materia}], quantidade=20)
    tela.ir(f"caderno/{caderno}/configuracoes")
    tela.get_by_role("button", name="Verificar questões novas").click()
    expect(tela.get_by_text("30 questões para entrar")).to_be_visible()
    tela.get_by_role("button", name="Cancelar").click()
    expect(tela.locator("[data-mensagem]")).to_have_text("Nada mudou no caderno.")
    with no_ar.banco() as con:
        assert resolucao.placar(con, caderno)["total"] == 20


def test_indice_reorganiza_e_leva_a_questao(tela, no_ar):
    caderno, _ = preparar(no_ar, 6)
    tela.ir(f"caderno/{caderno}/indice")
    tela.locator("details.topico summary").first.click()
    tela.get_by_role("link", name="Questão 4, não resolvida").click()
    posicao(tela, 4, 6)


def test_impressao_conta_e_monta_o_material(tela, no_ar):
    caderno, _ = preparar(no_ar, 8)
    tela.ir(f"caderno/{caderno}/impressao")
    expect(tela.locator("[data-resumo-impressao]")).to_contain_text("Serão impressas 8 questões")
    tela.get_by_label("Quantidade máxima").fill("3")
    expect(tela.locator("[data-resumo-impressao]")).to_contain_text("Serão impressas 3 questões")
    tela.evaluate("window.print = () => { window.impresso = document.querySelectorAll('.questao-impressa').length; }")
    tela.get_by_role("button", name="Imprimir").click()
    assert tela.evaluate("window.impresso") == 3


# Pastas, lixeira e caminhos para criar


@pytest.mark.criterio("cadernos.md", 11)
def test_mover_para_subpasta_pela_tela(tela, no_ar):
    caderno, _ = preparar(no_ar, 3, nome="Caderno que muda")
    with no_ar.banco() as con:
        inicial = cadernos.pasta_inicial(con)
        cadernos.criar_pasta(con, "Revisão", inicial)
    tela.ir(f"cadernos/{inicial}")
    expect(tela.locator(".subpasta")).to_contain_text("0 cadernos")
    tela.get_by_label("Ações do caderno Caderno que muda").click()
    tela.get_by_role("button", name="Mover").first.click()
    tela.locator(".barra-de-selecao").get_by_role("button", name="Mover").click()
    tela.get_by_role("dialog").get_by_role("combobox").select_option(label="Meus cadernos › Revisão")
    tela.get_by_role("dialog").get_by_role("button", name="Mover").click()
    expect(tela.locator(".subpasta")).to_contain_text("1 caderno")
    expect(tela.locator(".itens-da-pasta > .caderno-na-lista")).to_have_count(0)


@pytest.mark.criterio("cadernos.md", 16)
def test_lixeira_mostra_a_data_e_restaurar_move(tela, no_ar):
    caderno, _ = preparar(no_ar, 3, nome="Caderno excluído")
    with no_ar.banco() as con:
        cadernos.excluir(con, [caderno])
        outra = cadernos.criar_pasta(con, "Outra")
    tela.ir("lixeira")
    linha = tela.locator(f"[data-caderno='{caderno}']")
    expect(linha).to_contain_text("Excluído hoje, às")
    linha.get_by_role("button", name="Restaurar").click()
    tela.get_by_role("dialog").get_by_role("combobox").select_option(label="Outra")
    tela.get_by_role("dialog").get_by_role("button", name="Restaurar").click()
    expect(tela.locator(f"[data-caderno='{caderno}']")).to_have_count(0)
    tela.ir(f"cadernos/{outra}")
    expect(tela.get_by_role("link", name="Caderno excluído")).to_be_visible()


def test_caderno_da_prova_e_criado_e_abre(tela, no_ar):
    with no_ar.banco() as con:
        prova, _ = fabrica.prova(con, 4)
    tela.ir(f"provas/{prova}")
    tela.get_by_role("button", name="Criar caderno").click()
    expect(tela.locator("[data-resumo]")).to_have_text("O caderno vai ter 4 questões.")
    tela.get_by_role("button", name="Criar e abrir").click()
    posicao(tela, 1, 4)


def test_inicio_mostra_os_recentes_e_o_terceiro_passo(tela, no_ar):
    with no_ar.banco() as con:
        prova, _ = fabrica.prova(con, 3)
    tela.ir("inicio")
    expect(tela.get_by_text("Criar o primeiro caderno")).to_be_visible()
    with no_ar.banco() as con:
        (caderno,) = cadernos.criar(con, "Caderno recente", [{"tipo": "prova", "prova": prova}])
    tela.ir(f"caderno/{caderno}")
    posicao(tela, 1, 3)
    tela.ir("inicio")
    expect(tela.locator("[data-recentes]")).to_contain_text("Caderno recente")
    # Os três passos são do painel vazio (decisão D33): com o primeiro caderno criado, eles saem.
    expect(tela.locator("[data-passos]")).to_have_count(0)


def test_desempenho_da_pasta_com_numeros_escritos(tela, no_ar):
    caderno, codigos = preparar(no_ar, 4)
    with no_ar.banco() as con:
        resolucao.responder(con, codigos[0], certa(1), caderno=caderno)
        resolucao.responder(con, codigos[1], errada(2), caderno=caderno)
    tela.ir("cadernos")
    tela.get_by_role("button", name="Ver o desempenho de a pasta Meus cadernos").click()
    expect(tela.locator("[data-desempenho^=pasta]")).to_contain_text("1 acerto (50%) e 1 erro (50%) em 2 resolvidas")


# Regras gerais


@pytest.mark.criterio("regras-gerais.md", 5)
def test_tela_de_360_sem_rolagem_lateral(chrome, no_ar):
    caderno, _ = preparar(no_ar)
    with abrir_tela(chrome, no_ar, viewport={"width": 360, "height": 740}) as tela:
        tela.ir(f"caderno/{caderno}")
        tela.locator(".alternativa-resolver").last.wait_for()
        assert tela.evaluate("document.documentElement.scrollWidth") <= 360
        botao = tela.get_by_role("button", name="Responder")
        botao.scroll_into_view_if_needed()
        expect(botao).to_be_in_viewport()
        ultima = tela.locator(".alternativa-resolver").last.bounding_box()
        caixa = botao.bounding_box()
        assert caixa["y"] >= ultima["y"] + ultima["height"] - 1 and caixa["x"] + caixa["width"] <= 360


@pytest.mark.criterio("regras-gerais.md", 6)
def test_resposta_resiste_ao_programa_fechado_a_forca(tmp_path):
    pasta = banco.preparar(tmp_path / "d")
    con = banco.abrir(pasta)
    prova, codigos = fabrica.prova(con, 2)
    (caderno,) = cadernos.criar(con, "Forte", [{"tipo": "prova", "prova": prova}])
    con.close()
    processo, endereco = _abrir_de_verdade(pasta)
    pedido = urllib.request.Request(
        f"{endereco}api/cadernos/{caderno}/questoes/{codigos[0]}/responder",
        data=json.dumps({"alternativa": certa(1), "tempo": 12}).encode(), method="POST",
        headers={"X-Programa": "1", "Content-Type": "application/json"},
    )
    assert json.load(urllib.request.urlopen(pedido))["resultado"] == "certa"
    os.kill(processo.pid, signal.SIGKILL)
    processo.wait()
    processo, endereco = _abrir_de_verdade(pasta)
    try:
        aberto = json.load(urllib.request.urlopen(f"{endereco}api/cadernos/{caderno}"))
        assert aberto["placar"]["certas"] == 1
    finally:
        processo.terminate()


# Velocidade (D14)


def test_caderno_de_5000_abre_e_navega_sem_espera(tela, no_ar):
    with no_ar.banco() as con:
        lista = [fabrica.questao(n) for n in range(1, 5001)]
        prova, _ = fabrica.prova(con, lista=lista)
        (caderno,) = cadernos.criar(con, "Grande", [{"tipo": "prova", "prova": prova}])
    inicio = time.monotonic()
    tela.ir(f"caderno/{caderno}")
    posicao(tela, 1, 5000)
    abrir = time.monotonic() - inicio
    passos = []
    for n in range(2, 7):
        antes = time.monotonic()
        tela.keyboard.press("ArrowRight")
        posicao(tela, n, 5000)
        passos.append(time.monotonic() - antes)
    antes = time.monotonic()
    tela.ir(f"caderno/{caderno}/gabarito")
    tela.locator(".gabarito-do-caderno tbody tr").first.wait_for()
    gabarito = time.monotonic() - antes
    print(f"\n5.000 questões: abrir {abrir:.2f} s, próxima até {max(passos):.2f} s, gabarito {gabarito:.2f} s")
    assert abrir < 2.5 and max(passos) < 0.6 and gabarito < 2.5, (abrir, passos, gabarito)
