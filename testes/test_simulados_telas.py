"""Telas do simulado com tempo (etapa 6): preparação, execução, resultado e histórico. Questões inventadas."""

import re
import time

import pytest
from playwright.sync_api import expect

from programa.regras import cadernos, simulados
from testes import fabrica


def gabarito(con, codigo):
    return con.execute("SELECT resposta FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0]


def errada(con, codigo):
    return next(letra for letra in "ABCDE" if letra != gabarito(con, codigo))


def aberto(con, quantas=4, tempo=3600, lista=None, nome="Simulado inventado", **regras):
    """Prova inventada, simulado dela e a primeira tentativa, começada agora (pelo relógio de verdade)."""
    prova, codigos = fabrica.prova(con, quantas, lista=lista)
    s = simulados.criar(con, {"tipo": "prova", "prova": prova}, nome, tempo, **regras)
    return prova, s, simulados.comecar(con, s), codigos


def marcar(con, t, codigos, certas=0, erradas=0, desde=0):
    for i in range(desde, desde + certas):
        simulados.marcar(con, t, i, gabarito(con, codigos[i]))
    for i in range(desde + certas, desde + certas + erradas):
        simulados.marcar(con, t, i, errada(con, codigos[i]))


def alternativa(tela, letra):
    return tela.locator(f'.alternativa-resolver[data-letra="{letra}"] input')


def entregar(tela):
    tela.locator(".barra-do-simulado").get_by_role("button", name="Entregar").click()
    tela.locator("dialog").get_by_role("button", name="Entregar").click()
    expect(tela.get_by_role("heading", name=re.compile("^Resultado"))).to_be_visible()


def test_preparacao_da_prova_e_comecar(tela, no_ar):
    with no_ar.banco() as con:
        lista = [fabrica.questao(n) for n in range(1, 5)] + [fabrica.questao(5, tipo="discursiva")]
        prova, _ = fabrica.prova(con, lista=lista)
    tela.ir(f"provas/{prova}")
    tela.get_by_role("link", name="Fazer simulado").click()
    expect(tela.locator("[data-questoes]")).to_have_text("4 questões entram no simulado.")
    expect(tela.locator("[data-fora]")).to_contain_text("Ficam de fora: 1 discursiva.")
    expect(tela.get_by_label("Tempo, em minutos")).to_have_value("12")
    tela.get_by_label("Tempo, em minutos").fill("")
    expect(tela.get_by_role("button", name="Começar")).to_be_disabled()
    expect(tela.locator("[data-motivo]")).to_contain_text("O tempo vai de 1 a 600 minutos")
    tela.get_by_label("Tempo, em minutos").fill("10")
    tela.get_by_role("button", name="Começar").click()
    expect(tela.locator("[data-posicao]")).to_have_text("Questão 1 de 4")
    expect(tela.locator("[data-relogio]")).to_have_text(re.compile(r"^(10:00|09:5\d)$"))
    expect(tela.locator('#menu [data-conta="simulado_aberto"]')).to_have_text("1")


@pytest.mark.criterio("simulado-com-tempo.md", 2)
def test_marcar_nao_mostra_se_esta_certa(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, codigos = aberto(con)
        certa = gabarito(con, codigos[0])
    tela.ir(f"simulados/tentativa/{t}")
    alternativa(tela, certa).check()
    expect(tela.locator("[data-marca]")).to_have_text(f"Marcada: {certa}. Nada é corrigido até a entrega.")
    expect(tela.locator("[data-resultado], .correta, .resposta-da-questao")).to_have_count(0)
    expect(tela.locator('.numero-do-mapa[data-numero="1"]')).to_have_attribute("aria-label", "Questão 1: marcada, atual")
    with no_ar.banco() as con:
        expect(tela.locator("[data-marca]")).to_contain_text("Marcada")  # a marca já foi gravada
        assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 0
        assert con.execute("SELECT alternativa FROM tentativa_marca").fetchone()[0] == certa


@pytest.mark.criterio("simulado-com-tempo.md", 3)
def test_tempo_esgotado_entrega_sozinho_e_explica(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, codigos = aberto(con, tempo=60)
        marcar(con, t, codigos, certas=1)
        con.execute("UPDATE tentativa SET restante = 2, sinal_em = ? WHERE id = ?", (time.time(), t))
    tela.ir(f"simulados/tentativa/{t}")
    expect(tela.locator("[data-automatica]")).to_contain_text("O tempo acabou. O simulado foi entregue sozinho", timeout=12000)
    expect(tela.locator('[data-total="Certas"]')).to_have_text("1")
    expect(tela.locator('[data-total="Em branco"]')).to_have_text("3")


@pytest.mark.criterio("simulado-com-tempo.md", 4)
def test_interrompido_mostra_o_tempo_parado_e_o_resultado_registra(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, codigos = aberto(con, tempo=3600)
        con.execute("UPDATE tentativa SET restante = 3000 WHERE id = ?", (t,))  # 50 minutos
        simulados.interromper_todas(con)  # o programa fechou; reabriu uma hora depois
    tela.ir("simulados")
    expect(tela.locator("[data-em-andamento]")).to_contain_text("Interrompida: Simulado inventado. Restam 50:00.")
    tela.get_by_role("link", name="Retomar o simulado").click()
    parado = tela.locator("[data-parado]")
    expect(parado).to_contain_text("Simulado interrompido")
    expect(parado).to_contain_text("Restam 50:00.")
    expect(tela.locator("[data-posicao]")).to_be_hidden()
    parado.get_by_role("button", name="Retomar").click()
    expect(tela.locator("[data-posicao]")).to_have_text("Questão 1 de 4")
    expect(tela.locator("[data-relogio]")).to_have_text(re.compile(r"^(50:00|49:5\d)$"))
    entregar(tela)
    expect(tela.locator("[data-interrompida]")).to_contain_text("Houve interrupção")


@pytest.mark.criterio("simulado-com-tempo.md", 8)
def test_resultado_destaca_a_parte_abaixo_do_minimo(tela, no_ar):
    with no_ar.banco() as con:
        lista = [fabrica.questao(n, parte="Conhecimentos gerais") for n in range(1, 11)]
        lista += [fabrica.questao(n, parte="Conhecimentos específicos") for n in range(11, 21)]
        _, _, t, codigos = aberto(con, lista=lista, partes=[{"valor": 1, "minimo": 50}, {"valor": 1}])
        marcar(con, t, codigos, certas=4, erradas=6)
        marcar(con, t, codigos, certas=10, desde=10)
        simulados.entregar(con, t)
    tela.ir(f"simulados/resultado/{t}")
    expect(tela.locator('[data-total="Nota"]')).to_have_text("70%")
    gerais = tela.locator('tr[data-parte="Conhecimentos gerais"]')
    expect(gerais).to_contain_text("40%")
    expect(gerais).to_contain_text("Abaixo do mínimo")
    expect(tela.locator('tr[data-parte="Conhecimentos específicos"]')).not_to_contain_text("Abaixo do mínimo")


@pytest.mark.criterio("simulado-com-tempo.md", 9)
def test_confirmacao_da_entrega_mostra_em_branco_e_para_rever(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, codigos = aberto(con, quantas=10)
        marcar(con, t, codigos, certas=6)
        simulados.rever(con, t, 2, True)
        simulados.rever(con, t, 7, True)
    tela.ir(f"simulados/tentativa/{t}")
    expect(tela.locator(".numero-do-mapa .bandeira")).to_have_count(2)
    tela.locator(".barra-do-simulado").get_by_role("button", name="Entregar").click()
    expect(tela.locator("[data-confirmacao]")).to_have_text("Ficam 4 questões em branco e 2 para rever.")
    tela.get_by_role("button", name="Voltar ao simulado").click()
    expect(tela.locator("dialog")).to_have_count(0)
    expect(tela.locator("[data-posicao]")).to_be_visible()
    entregar(tela)
    expect(tela.locator('[data-total="Em branco"]')).to_have_text("4")


@pytest.mark.criterio("simulado-com-tempo.md", 10)
def test_refazer_comeca_em_branco_e_mostra_as_duas_notas(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, codigos = aberto(con)
        marcar(con, t, codigos, certas=2, erradas=2)
        simulados.entregar(con, t)
        certas = [gabarito(con, c) for c in codigos]
    tela.ir(f"simulados/resultado/{t}")
    expect(tela.locator("[data-tentativas]")).to_have_count(0)
    tela.get_by_role("button", name="Refazer").click()
    expect(tela.locator("[data-tentativa]")).to_contain_text("2ª tentativa")
    expect(tela.locator(".numero-do-mapa.marcada")).to_have_count(0)
    expect(tela.locator("[data-marca]")).to_have_text("Em branco.")
    for i, letra in enumerate(certas):
        alternativa(tela, letra).check()
        if i < len(certas) - 1:
            tela.get_by_role("button", name="Próxima").click()
            expect(tela.locator("[data-posicao]")).to_have_text(f"Questão {i + 2} de 4")
    entregar(tela)
    linhas = tela.locator("[data-tentativas] tbody tr")
    expect(linhas).to_have_count(2)
    expect(linhas.nth(0)).to_contain_text("50%")
    expect(linhas.nth(1)).to_contain_text("100%")
    expect(linhas.nth(1)).to_contain_text("(esta)")


@pytest.mark.criterio("simulado-com-tempo.md", 6)
def test_abandonar_descarta_tudo(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, codigos = aberto(con)
        marcar(con, t, codigos, certas=2)
    tela.ir(f"simulados/tentativa/{t}")
    tela.get_by_role("button", name="Abandonar").click()
    tela.locator("dialog").get_by_role("button", name="Abandonar").click()
    expect(tela.get_by_role("heading", name="Simulados", exact=True)).to_be_visible()
    expect(tela.locator("[data-nenhum]")).to_have_text("Nenhum simulado ainda.")
    expect(tela.locator("#avisos")).to_contain_text("Simulado abandonado. Nada ficou no histórico.")
    with no_ar.banco() as con:
        assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 0


def test_sair_da_tela_pergunta_e_interrompe(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, _ = aberto(con)
    tela.ir(f"simulados/tentativa/{t}")
    expect(tela.locator("[data-posicao]")).to_be_visible()
    tela.locator("#menu").get_by_role("link", name="Início").click()
    caixa = tela.locator("dialog")
    expect(caixa).to_contain_text("O tempo para agora e o simulado fica interrompido")
    caixa.get_by_role("button", name="Cancelar").click()
    expect(tela.locator("[data-posicao]")).to_be_visible()
    tela.locator("#menu").get_by_role("link", name="Início").click()
    tela.locator("dialog").get_by_role("button", name="Sair do simulado").click()
    expect(tela.locator("[data-tela=inicio]")).to_be_visible()
    with no_ar.banco() as con:
        assert tuple(con.execute("SELECT correndo, interrompida FROM tentativa").fetchone()) == (0, 1)


def test_pausa_esconde_a_questao_e_para_o_tempo(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, _ = aberto(con, pausa=True)
    tela.ir(f"simulados/tentativa/{t}")
    tela.locator(".barra-do-simulado").get_by_role("button", name="Pausar").click()
    expect(tela.locator("[data-parado]")).to_contain_text("Simulado pausado")
    expect(tela.locator("[data-posicao]")).to_be_hidden()
    parado = tela.locator("[data-relogio]").inner_text()
    tela.wait_for_timeout(1500)
    expect(tela.locator("[data-relogio]")).to_have_text(parado)
    tela.locator("[data-parado]").get_by_role("button", name="Retomar").click()
    expect(tela.locator("[data-posicao]")).to_be_visible()
    with no_ar.banco() as con:
        assert con.execute("SELECT interrompida FROM tentativa").fetchone()[0] == 0


def test_sem_pausa_nao_tem_botao(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, _ = aberto(con)
    tela.ir(f"simulados/tentativa/{t}")
    expect(tela.locator("[data-posicao]")).to_be_visible()
    expect(tela.get_by_role("button", name="Pausar")).to_have_count(0)


def test_aviso_dos_ultimos_10_minutos_e_tempo_escondido(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, _ = aberto(con, tempo=1200)
        con.execute("UPDATE tentativa SET restante = 598, sinal_em = ? WHERE id = ?", (time.time(), t))
    tela.ir(f"simulados/tentativa/{t}")
    expect(tela.locator("[data-aviso-de-tempo]")).to_have_text("Faltam 10 minutos.", timeout=9000)
    expect(tela.locator("[data-posicao]")).to_be_visible()  # o aviso não tira o foco nem esconde nada
    tela.get_by_role("button", name="Esconder o tempo").click()
    expect(tela.locator("[data-relogio]")).to_have_text("escondido")
    tela.reload()
    expect(tela.locator("[data-relogio]")).to_have_text("escondido")
    tela.get_by_role("button", name="Mostrar o tempo").click()
    expect(tela.locator("[data-relogio]")).to_have_text(re.compile(r"^09:\d\d$"))


def test_teclas_marcam_riscam_revisam_e_andam(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, _ = aberto(con)
    tela.ir(f"simulados/tentativa/{t}")
    expect(tela.locator("[data-posicao]")).to_be_focused()
    tela.keyboard.press("b")
    expect(alternativa(tela, "B")).to_be_checked()
    tela.keyboard.press("b")  # de novo na marcada: risca e limpa
    expect(tela.locator('.alternativa-resolver[data-letra="B"]')).to_have_class(re.compile("riscada"))
    expect(tela.locator("[data-marca]")).to_have_text("Em branco.")
    tela.keyboard.press("3")
    expect(alternativa(tela, "C")).to_be_checked()
    tela.keyboard.press("r")
    expect(tela.locator("[data-rever]")).to_have_attribute("aria-pressed", "true")
    tela.keyboard.press("ArrowRight")
    expect(tela.locator("[data-posicao]")).to_have_text("Questão 2 de 4")
    expect(tela.locator('.numero-do-mapa[data-numero="1"]')).to_have_attribute("aria-label", "Questão 1: marcada, para rever")
    tela.keyboard.press("m")
    expect(tela.locator('.numero-do-mapa[data-numero="2"]')).to_be_focused()
    tela.keyboard.press("ArrowLeft")  # nas teclas da página, a seta anda mesmo com o foco no mapa
    expect(tela.locator("[data-posicao]")).to_have_text("Questão 1 de 4")
    expect(tela.locator('.alternativa-resolver[data-letra="B"]')).to_have_class(re.compile("riscada"))  # o risco fica


def test_numero_do_mapa_leva_a_questao(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, _ = aberto(con, quantas=12)
    tela.ir(f"simulados/tentativa/{t}")
    tela.locator('.numero-do-mapa[data-numero="9"]').click()
    expect(tela.locator("[data-posicao]")).to_have_text("Questão 9 de 12")
    expect(tela.locator("[data-posicao]")).to_be_focused()
    tela.get_by_label("Ir para").fill("4")
    tela.get_by_role("button", name="Ir", exact=True).click()
    expect(tela.locator("[data-posicao]")).to_have_text("Questão 4 de 12")


def test_simulado_do_filtro_pede_a_quantidade(tela, no_ar):
    with no_ar.banco() as con:
        fabrica.prova(con, 8)
    tela.ir("filtro")
    tela.locator(".dimensoes").get_by_role("button", name="Ano").click()
    tela.locator(".valores-do-filtro").get_by_role("checkbox", name="2025", exact=True).check()
    expect(tela.locator(".total-do-filtro")).to_have_text("8 questões encontradas")
    tela.get_by_role("button", name="Fazer simulado").click()
    expect(tela.get_by_role("heading", name="Novo simulado")).to_be_visible()
    expect(tela.locator("[data-questoes]")).to_have_text("8 questões entram no simulado.")
    tela.get_by_label("Quantas questões").fill("3")
    expect(tela.locator("[data-questoes]")).to_have_text("3 questões entram no simulado.")
    tela.get_by_label("Quantas questões").fill("301")
    expect(tela.get_by_role("button", name="Começar")).to_be_disabled()
    tela.get_by_label("Quantas questões").fill("3")
    tela.get_by_role("button", name="Começar").click()
    expect(tela.locator("[data-posicao]")).to_have_text("Questão 1 de 3")


@pytest.mark.criterio("simulado-com-tempo.md", 11)
def test_simulado_do_caderno_nao_mexe_no_caderno(tela, no_ar):
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 3)
        caderno = cadernos.de_codigos(con, "Caderno inventado", codigos)
    tela.ir(f"caderno/{caderno}")
    tela.get_by_role("link", name="Fazer simulado").click()
    expect(tela.get_by_label("Nome do simulado")).to_have_value("Simulado de Caderno inventado")
    tela.get_by_role("button", name="Começar").click()
    expect(tela.locator("[data-posicao]")).to_have_text("Questão 1 de 3")
    alternativa(tela, "A").check()
    expect(tela.locator(".numero-do-mapa.marcada")).to_have_count(1)
    entregar(tela)
    with no_ar.banco() as con:
        assert cadernos.desempenho(con, [caderno])["resolvidas"] == 0
        assert con.execute("SELECT caderno FROM resposta").fetchone()[0] is None


def test_preparacao_avisa_simulado_em_andamento(tela, no_ar):
    with no_ar.banco() as con:
        prova, _, _, _ = aberto(con)
    tela.ir(f"simulados/novo?prova={prova}")
    expect(tela.locator("[data-em-andamento]")).to_contain_text("Já há um simulado em andamento.")
    expect(tela.get_by_role("button", name="Começar")).to_be_disabled()


def test_resultado_lista_as_questoes_e_cria_caderno_das_erradas(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, codigos = aberto(con)
        marcar(con, t, codigos, certas=2, erradas=1)
        simulados.entregar(con, t)
    tela.ir(f"simulados/resultado/{t}")
    linhas = tela.locator(".questoes-do-resultado tbody tr")
    expect(linhas).to_have_count(4)
    expect(linhas.nth(2)).to_have_attribute("data-situacao", "errada")
    expect(linhas.nth(3)).to_contain_text("Em branco")
    expect(tela.get_by_role("link", name="Abrir a questão 1")).to_have_attribute("href", f"#/resolver/{codigos[0]}")
    tela.get_by_role("button", name="Criar caderno com as erradas (1)").click()
    tela.locator("dialog").get_by_role("button", name="Criar e abrir").click()
    expect(tela.get_by_role("heading", name="Erradas de Simulado inventado")).to_be_visible()


def test_historico_vazio_e_com_tentativas(tela, no_ar):
    tela.ir("simulados")
    expect(tela.locator("[data-nenhum]")).to_have_text("Nenhum simulado ainda.")
    with no_ar.banco() as con:
        _, s, t, codigos = aberto(con)
        marcar(con, t, codigos, certas=3)
        simulados.entregar(con, t)
    tela.reload()
    linha = tela.locator(f'[data-simulado="{s}"]')
    expect(linha).to_contain_text("4 questões · 1 hora · nota normal")
    expect(linha.locator(f'tr[data-tentativa="{t}"]')).to_contain_text("75%")
    expect(linha.get_by_role("button", name="Refazer Simulado inventado")).to_be_visible()


def test_entregar_logo_depois_de_marcar_nao_perde_a_marca(tela, no_ar):
    with no_ar.banco() as con:
        _, _, t, codigos = aberto(con)
        certa = gabarito(con, codigos[0])
    tela.ir(f"simulados/tentativa/{t}")
    expect(tela.locator("[data-posicao]")).to_be_focused()
    tela.keyboard.press(certa.lower())
    tela.locator(".barra-do-simulado").get_by_role("button", name="Entregar").click()
    tela.locator("dialog").get_by_role("button", name="Entregar").click()
    expect(tela.locator('[data-total="Certas"]')).to_have_text("1")


def test_tecla_logo_depois_da_seta_vale_para_a_questao_da_tela(tela, no_ar):
    """A tecla apertada enquanto a próxima questão carrega vale para a que está na tela; mapa e dados concordam."""
    with no_ar.banco() as con:
        _, _, t, codigos = aberto(con)
    tela.ir(f"simulados/tentativa/{t}")
    expect(tela.locator("[data-posicao]")).to_be_focused()
    tela.keyboard.press("ArrowRight")
    tela.keyboard.press("b")
    expect(tela.locator("[data-posicao]")).to_have_text("Questão 2 de 4")
    marcada = tela.locator(".numero-do-mapa.marcada")
    expect(marcada).to_have_count(1)
    numero = int(marcada.get_attribute("data-numero"))
    tela.wait_for_timeout(300)
    with no_ar.banco() as con:
        linhas = con.execute("SELECT questao, alternativa FROM tentativa_marca WHERE alternativa IS NOT NULL").fetchall()
    assert [tuple(l) for l in linhas] == [(codigos[numero - 1], "B")]
