"""Base: dados, servidor, lixeira, aparência e teclado."""

import http.client
import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import urllib.request

import pytest

from programa.regras import arquivos, banco, preferencias, provas, questoes, referencias, respostas
from programa.regras.erros import ErroDeUso
from programa.regras.tempo import carimbo, ha_dias
from testes import fabrica

# Dados


def test_comeca_vazio(con):
    for tabela in ("prova", "questao", "no", "resposta", "importacao"):
        assert con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0] == 0
    assert banco.formato_do_banco(con) == banco.formato_atual()


def test_gravacao_e_tudo_ou_nada(con):
    with pytest.raises(RuntimeError), banco.gravacao(con):
        fabrica.prova(con, 3)
        raise RuntimeError("queda no meio")
    assert con.execute("SELECT count(*) FROM prova").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM questao").fetchone()[0] == 0


def test_codigo_nunca_e_reaproveitado(con):
    _, codigos = fabrica.prova(con, 3)
    prova = con.execute("SELECT id FROM prova").fetchone()[0]
    provas.excluir(con, prova)
    provas.apagar_de_vez(con, prova, "APAGAR", provas.perdas(con, prova))
    _, novos = fabrica.prova(con, 1)
    assert novos[0] > max(codigos)


def test_dados_de_versao_mais_nova_sao_recusados(con):
    con.execute(f"PRAGMA user_version = {banco.formato_atual() + 1}")
    with pytest.raises(ErroDeUso, match="versão mais nova"):
        banco.converter(con)


def test_dados_de_versao_antiga_sao_convertidos(con, monkeypatch):
    fabrica.prova(con, 2)
    proximo = banco.formato_atual() + 1
    monkeypatch.setitem(banco.CONVERSOES, proximo, "ALTER TABLE questao ADD COLUMN teste TEXT;")
    banco.converter(con)
    assert banco.formato_do_banco(con) == proximo
    assert con.execute("SELECT count(teste), count(*) FROM questao").fetchone()[1] == 2


def test_imagem_igual_ocupa_um_lugar_so(pasta, con):
    png = fabrica.imagem_png()
    assert arquivos.guardar_imagem(pasta, png) == arquivos.guardar_imagem(pasta, png)
    with pytest.raises(ErroDeUso, match="não é uma imagem"):
        arquivos.guardar_imagem(pasta, b"<svg onload=alert(1)>")


def test_sobras_sao_apagadas_e_arquivos_em_uso_ficam(pasta, con):
    usada = arquivos.guardar_imagem(pasta, fabrica.imagem_png())
    solta = arquivos.guardar_imagem(pasta, fabrica.imagem_png(cor=(200, 0, 0)))
    fabrica.prova(con, lista=[fabrica.questao(1, imagens=[{"arquivo": usada}])])
    assert arquivos.limpar_sobras(pasta, con) == 1
    assert arquivos.caminho(pasta, usada).exists()
    assert not arquivos.caminho(pasta, solta).exists()


# Respostas


def test_anulada_nao_aceita_resposta(con):
    _, (codigo,) = fabrica.prova(con, lista=[fabrica.questao(1, situacao="anulada")])
    with pytest.raises(ErroDeUso, match="anulada"):
        respostas.registrar(con, codigo, "A")


def test_sem_gabarito_nao_pode_ser_resolvida(con):
    _, (codigo,) = fabrica.prova(con, lista=[fabrica.questao(1, resposta=None)])
    with pytest.raises(ErroDeUso, match="sem gabarito"):
        respostas.registrar(con, codigo, "A")


def test_discursiva_nao_conta_como_acerto(con):
    _, (codigo,) = fabrica.prova(con, lista=[fabrica.questao(1, tipo="discursiva")])
    respostas.registrar(con, codigo, None)
    assert respostas.totais(con) == {"certa": 0, "errada": 0, "anulada": 0, "sem_gabarito": 0, "feita": 1}


# Lixeira


def test_lixeira_guarda_e_devolve(con):
    prova, codigos = fabrica.prova(con, 4)
    provas.excluir(con, prova)
    assert provas.listar(con)["total"] == 0
    assert con.execute("SELECT count(*) FROM questao WHERE oculta = 0").fetchone()[0] == 0
    provas.restaurar(con, prova)
    assert provas.listar(con)["provas"][0]["questoes"] == 4
    assert con.execute("SELECT count(*) FROM questao WHERE oculta = 0").fetchone()[0] == 4


def test_questao_em_outra_prova_nao_some_com_a_lixeira(con):
    primeira, codigos = fabrica.prova(con, 2)
    segunda, _ = fabrica.prova(con, 1, nome="Outra prova")
    fabrica.ligar(con, segunda, codigos[0], 9)
    provas.excluir(con, primeira)
    visiveis = {r[0] for r in con.execute("SELECT codigo FROM questao WHERE oculta = 0")}
    assert codigos[0] in visiveis and codigos[1] not in visiveis


def test_lugar_guardado_e_igual_ao_calculado(con):
    primeira, codigos = fabrica.prova(con, 6)
    segunda, _ = fabrica.prova(con, 3, nome="Outra prova")
    fabrica.ligar(con, segunda, codigos[2], 7)
    provas.excluir(con, primeira)
    ler = lambda: [tuple(r) for r in con.execute("SELECT codigo, prova_ref, ordem_ref, oculta FROM questao")]  # noqa: E731
    guardado = ler()
    referencias.refazer_tudo(con)
    assert ler() == guardado


@pytest.mark.criterio("dominio-produto.md", 1)
def test_apagar_prova_mantem_questao_que_esta_em_outra(con):
    primeira, codigos = fabrica.prova(con, 3)
    segunda, _ = fabrica.prova(con, 1, nome="Outra prova")
    fabrica.ligar(con, segunda, codigos[0], 2)
    respostas.registrar(con, codigos[0], "A")
    con.execute("INSERT INTO anotacao VALUES (?, 'rever', ?)", (codigos[0], carimbo()))
    provas.excluir(con, primeira)
    conta = provas.apagar_de_vez(con, primeira, "APAGAR", provas.perdas(con, primeira))
    assert (conta["questoes"], conta["respostas"], conta["mantidas"]) == (2, 0, 1)
    assert questoes.carregar(con, codigos[0])["respostas"] == 1
    assert con.execute("SELECT texto FROM anotacao").fetchone()[0] == "rever"
    assert con.execute("SELECT count(*) FROM questao WHERE codigo = ?", (codigos[1],)).fetchone()[0] == 0


def test_apagar_de_vez_exige_a_palavra_e_os_numeros_vistos(con):
    prova, codigos = fabrica.prova(con, 2)
    with pytest.raises(ErroDeUso, match="lixeira"):
        provas.apagar_de_vez(con, prova, "APAGAR", {})
    provas.excluir(con, prova)
    vistos = provas.perdas(con, prova)
    with pytest.raises(ErroDeUso, match="confirmação"):
        provas.apagar_de_vez(con, prova, "sim", vistos)
    respostas.registrar(con, codigos[0], "A")
    with pytest.raises(ErroDeUso, match="mudou"):
        provas.apagar_de_vez(con, prova, "apagar", vistos)


def test_vencida_sem_respostas_some_e_com_respostas_fica(con):
    vazia, _ = fabrica.prova(con, 1, nome="Sem respostas")
    usada, codigos = fabrica.prova(con, 1, nome="Com respostas")
    recente, _ = fabrica.prova(con, 1, nome="Recente")
    respostas.registrar(con, codigos[0], "A")
    for prova, dias in ((vazia, 31), (usada, 31), (recente, 29)):
        provas.excluir(con, prova)
        con.execute("UPDATE prova SET excluida_em = ? WHERE id = ?", (carimbo(ha_dias(dias)), prova))
    assert provas.esvaziar_vencidas(con) == ["Sem respostas"]
    assert {p["nome"]: p["vencida"] for p in provas.lixeira(con)} == {"Com respostas": True, "Recente": False}


@pytest.mark.criterio("dominio-produto.md", 2)
def test_confirmacao_informa_questoes_e_respostas(tela, no_ar):
    with no_ar.banco() as con:
        prova, codigos = fabrica.prova(con, 40)
        for i in range(100):
            respostas.registrar(con, codigos[i % 40], "A")
        provas.excluir(con, prova)
    tela.ir("lixeira")
    tela.get_by_role("button", name="Apagar de vez").click()
    caixa = tela.get_by_role("dialog")
    assert "40 questões e 100 respostas" in caixa.inner_text()
    caixa.get_by_role("button", name="Apagar de vez").click()
    assert caixa.is_visible(), "sem a palavra digitada, nada acontece"
    caixa.get_by_label("Para confirmar, digite APAGAR").fill("apagar")
    tela.keyboard.press("Enter")
    tela.get_by_text("A lixeira está vazia").wait_for()
    with no_ar.banco() as con:
        assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 0


def test_excluir_pela_lista_e_desfazer(tela, no_ar):
    with no_ar.banco() as con:
        fabrica.prova(con, 3, nome="Prova A")
        fabrica.prova(con, 3, nome="Prova B")
    tela.ir("provas")
    tela.get_by_role("button", name="Excluir a prova Prova A").click()
    tela.get_by_text("foi para a lixeira, com 3 questões").wait_for()
    assert tela.get_by_role("link", name="Prova A").count() == 0
    tela.get_by_role("button", name="Desfazer").click()
    tela.get_by_role("link", name="Prova A").wait_for()


# Servidor


@pytest.mark.criterio("regras-gerais.md", 3)
def test_outro_aparelho_fica_sem_resposta(no_ar):
    porta = no_ar.servidor.server_address[1]
    assert no_ar.servidor.server_address[0] == "127.0.0.1"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # não envia nada; só descobre o endereço na rede de casa
            na_rede = s.getsockname()[0]
        except OSError:
            na_rede = None
    if not na_rede or na_rede.startswith("127."):
        pytest.skip("o computador está sem rede")
    with pytest.raises(OSError):
        socket.create_connection((na_rede, porta), timeout=2).close()


def _pedir(no_ar, metodo, caminho, **cabecalhos):
    conexao = http.client.HTTPConnection("127.0.0.1", no_ar.servidor.server_address[1], timeout=5)
    conexao.putrequest(metodo, caminho, skip_host="Host" in cabecalhos)
    for nome, valor in cabecalhos.items():
        conexao.putheader(nome.replace("_", "-"), valor)
    conexao.endheaders()
    return conexao.getresponse()


def test_pagina_da_internet_nao_mexe_nos_dados(no_ar):
    assert _pedir(no_ar, "GET", "/api/estado").status == 200
    assert _pedir(no_ar, "GET", "/api/estado", Host="site-qualquer.com").status == 403
    assert _pedir(no_ar, "POST", "/api/contato").status == 403
    assert _pedir(no_ar, "POST", "/api/contato", X_Programa="1", Origin="https://site-qualquer.com").status == 403
    assert _pedir(no_ar, "POST", "/api/contato", X_Programa="1").status == 200


def test_servidor_nao_entrega_arquivos_de_fora(no_ar):
    for caminho in ("/../produto.json", "/%2e%2e/produto.json", "/js/../../__main__.py", "/arquivos/..%2fdados.sqlite"):
        assert _pedir(no_ar, "GET", caminho).status in (404, 422)


def test_erro_inesperado_explica_e_fica_registrado(no_ar, monkeypatch):
    monkeypatch.setattr(provas, "listar", lambda *a: 1 / 0)
    resposta = _pedir(no_ar, "GET", "/api/provas")
    erro = json.loads(resposta.read())["erro"]
    assert resposta.status == 500 and erro["houve"] and erro["preservado"] and erro["fazer"]
    assert "ZeroDivisionError" in (no_ar.pasta / "registro.log").read_text()


def _abrir_de_verdade(pasta):
    processo = subprocess.Popen(
        [sys.executable, "-m", "programa", "--sem-janela", "--dados", str(pasta)], stdout=subprocess.PIPE, text=True
    )
    return processo, processo.stdout.readline().strip()


def test_fechar_a_forca_nao_perde_o_que_foi_gravado(tmp_path):
    processo, endereco = _abrir_de_verdade(tmp_path / "d")
    pedido = urllib.request.Request(
        endereco + "api/preferencias", data=b'{"tema": "escuro"}', method="PUT", headers={"X-Programa": "1"}
    )
    urllib.request.urlopen(pedido).close()
    os.kill(processo.pid, signal.SIGKILL)
    processo.wait()
    processo, endereco = _abrir_de_verdade(tmp_path / "d")
    try:
        assert json.load(urllib.request.urlopen(endereco + "api/estado"))["preferencias"]["tema"] == "escuro"
    finally:
        processo.terminate()


def test_abrir_duas_vezes_usa_o_mesmo_programa(tmp_path):
    processo, _ = _abrir_de_verdade(tmp_path / "d")
    try:
        segundo = subprocess.run(
            [sys.executable, "-m", "programa", "--sem-janela", "--dados", str(tmp_path / "d")], timeout=15
        )
        assert segundo.returncode == 0 and processo.poll() is None
    finally:
        processo.terminate()


# Telas


def test_tema_e_letra_ficam_guardados(tela, no_ar):
    tela.ir("preferencias")
    tela.get_by_role("radio", name="Escuro").check()
    tela.get_by_role("radio", name="Muito grande").check()
    tela.get_by_role("radio", name="Amplo").check()
    tela.locator("html[data-espacamento=amplo]").wait_for()
    tela.reload()
    tela.get_by_text(str(no_ar.pasta)).wait_for()
    raiz = tela.locator("html")
    assert [raiz.get_attribute(f"data-{a}") for a in ("tema", "letra", "espacamento")] == ["escuro", "150", "amplo"]
    with no_ar.banco() as con:
        assert preferencias.ler(con, "letra") == 150


def test_tema_do_sistema(tela):
    tela.ir("inicio")
    cor = "getComputedStyle(document.body).backgroundColor"
    claro = tela.evaluate(cor)
    tela.emulate_media(color_scheme="dark")
    assert tela.evaluate(cor) != claro


def test_menu_e_atalho_para_o_conteudo_pelo_teclado(tela):
    tela.ir("inicio")
    tela.keyboard.press("Tab")
    assert tela.evaluate("document.activeElement.id") == "pular"
    tela.keyboard.press("Enter")
    assert tela.evaluate("document.activeElement.id") == "conteudo"
    tela.get_by_role("link", name="Lixeira").focus()
    tela.keyboard.press("Enter")
    tela.get_by_role("heading", name="Lixeira", exact=True).wait_for()
    assert tela.evaluate("document.activeElement.tagName") == "H1"
    assert tela.title().startswith("Lixeira")


def test_esc_fecha_a_caixa_e_devolve_o_foco(tela, no_ar):
    with no_ar.banco() as con:
        prova, _ = fabrica.prova(con, 1)
        provas.excluir(con, prova)
    tela.ir("lixeira")
    tela.get_by_role("button", name="Apagar de vez").focus()
    tela.keyboard.press("Enter")
    tela.get_by_role("dialog").wait_for()
    tela.keyboard.press("Escape")
    tela.get_by_role("dialog").wait_for(state="detached")
    assert "Apagar de vez" in tela.evaluate("document.activeElement.getAttribute('aria-label')")


def test_programa_encerrado_avisa_o_que_fazer(tela):
    tela.ir("provas")
    tela.route("**/api/**", lambda rota: rota.abort())
    tela.get_by_label("Buscar prova").fill("nuvens")
    tela.get_by_label("Buscar prova").press("Enter")
    caixa = tela.get_by_role("dialog")
    caixa.wait_for()
    assert "Abra o programa de novo pelo ícone" in caixa.inner_text()


def test_texto_com_marcas(tela):
    tela.ir("inicio")
    html = tela.evaluate(
        """async () => { const m = await import('/js/base.js'); const d = document.createElement('div');
        d.append(...m.formatar('A **casa** é *azul* e __nova__.\\nComplete: ______ e ____. 2 * 3 * 4 <b>x</b>\\n- um\\n- dois'));
        return d.innerHTML; }"""
    )
    assert html == (
        "<p>A <strong>casa</strong> é <em>azul</em> e <u>nova</u>.</p>"
        "<p>Complete: ______ e ____. 2 * 3 * 4 &lt;b&gt;x&lt;/b&gt;</p><ul><li>um</li><li>dois</li></ul>"
    )


@pytest.mark.parametrize("largura", [360, 800])
def test_sem_rolagem_horizontal(tela, no_ar, largura):
    with no_ar.banco() as con:
        fabrica.prova(con, 3, nome="Prova com um nome bastante comprido para caber em uma tela pequena")
        prova, _ = fabrica.prova(con, 3, nome="Na lixeira")
        provas.excluir(con, prova)
    tela.set_viewport_size({"width": largura, "height": 740})
    for caminho in ("inicio", "provas", "lixeira", "preferencias"):
        tela.ir(caminho)
        assert tela.evaluate("document.documentElement.scrollWidth <= innerWidth"), caminho


def test_menu_recolhido_na_tela_pequena(tela):
    tela.set_viewport_size({"width": 800, "height": 740})
    tela.ir("inicio")
    tela.get_by_role("button", name="Menu").click()
    tela.get_by_role("link", name="Provas").click()
    tela.get_by_role("heading", name="Provas").wait_for()
    assert tela.get_by_role("button", name="Menu").get_attribute("aria-expanded") == "false"


def test_sqlite_tem_o_que_o_programa_usa():
    assert sqlite3.sqlite_version_info >= (3, 35)


def test_formato_4_refaz_o_rascunho_sem_perder_nada(tmp_path, monkeypatch):
    """A tabela da importação é refeita para aceitar o caminho do PDF: as questões do rascunho ficam."""
    for passo in [p for p in banco.CONVERSOES if p >= 4]:
        monkeypatch.delitem(banco.CONVERSOES, passo)
    con = banco.conectar(tmp_path / "dados.sqlite")
    banco.converter(con)
    assert banco.formato_do_banco(con) == 3
    imp = con.execute(
        "INSERT INTO importacao (caminho, dados, criada_em, alterada_em) VALUES ('digitacao', '{}', 'x', 'x')"
    ).lastrowid
    con.execute("INSERT INTO importacao_questao (importacao, ordem, dados) VALUES (?, 1, '{}')", (imp,))
    con.execute("INSERT INTO importacao_texto (importacao, conteudo) VALUES (?, 'texto')", (imp,))
    monkeypatch.undo()
    banco.converter(con)
    assert banco.formato_do_banco(con) == banco.formato_atual() >= 4
    assert con.execute("SELECT count(*) FROM importacao_questao WHERE importacao = ?", (imp,)).fetchone()[0] == 1
    assert con.execute("SELECT count(*) FROM importacao_texto WHERE importacao = ?", (imp,)).fetchone()[0] == 1
    assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    con.execute("INSERT INTO importacao (caminho, dados, criada_em, alterada_em) VALUES ('pdf', '{}', 'x', 'x')")
    con.execute("DELETE FROM importacao WHERE id = ?", (imp,))  # as questões do rascunho vão junto
    assert con.execute("SELECT count(*) FROM importacao_questao").fetchone()[0] == 0


def test_formato_5_indexa_as_questoes_que_ja_existiam(tmp_path, monkeypatch):
    """O índice da busca nasce com as questões de antes e acompanha as mudanças depois."""
    from programa.regras import filtro
    from testes import fabrica

    for passo in [p for p in banco.CONVERSOES if p >= 5]:
        monkeypatch.delitem(banco.CONVERSOES, passo)
    con = banco.conectar(tmp_path / "dados.sqlite")
    banco.converter(con)
    assert banco.formato_do_banco(con) == 4
    _, codigos = fabrica.prova(con, lista=[fabrica.questao(1), fabrica.questao(2, enunciado="Quantos faróis há no porto?")])
    monkeypatch.undo()
    banco.converter(con)
    assert banco.formato_do_banco(con) == banco.formato_atual() >= 5
    assert filtro.codigos(con, {"termos": ["farol"]}) == [codigos[1]]
    assert sorted(filtro.codigos(con, {"termos": ["amarelo"]})) == codigos  # nas alternativas
    con.execute("DELETE FROM questao WHERE codigo = ?", (codigos[1],))
    assert filtro.codigos(con, {"termos": ["farol"]}) == []


def test_formato_6_liga_cada_resposta_ao_caderno_em_que_foi_dada(tmp_path, monkeypatch):
    """As respostas de antes ganham o caderno pela ligação do item; as de fora de cadernos ficam sem."""
    from testes import fabrica

    for passo in [p for p in banco.CONVERSOES if p >= 6]:
        monkeypatch.delitem(banco.CONVERSOES, passo)
    con = banco.conectar(tmp_path / "dados.sqlite")
    banco.converter(con)
    assert banco.formato_do_banco(con) == 5
    _, codigos = fabrica.prova(con, 2)
    caderno = con.execute(
        "INSERT INTO caderno (nome, pasta, criado_em) VALUES ('Antigo', 1, '2026-12-01T10:00:00')").lastrowid
    no_caderno = con.execute(
        "INSERT INTO resposta (questao, alternativa, resultado, data, origem) VALUES (?, 'A', 'certa', '2026-12-01T10:00:00', 'caderno')",
        (codigos[0],)).lastrowid
    con.execute("INSERT INTO caderno_item (caderno, questao, ordem, resposta) VALUES (?, ?, 1, ?)", (caderno, codigos[0], no_caderno))
    zerada = con.execute(  # zerada: a ligação já tinha sido desfeita, e não há como saber o caderno
        "INSERT INTO resposta (questao, alternativa, resultado, data, origem) VALUES (?, 'B', 'errada', '2026-12-01T10:01:00', 'caderno')",
        (codigos[1],)).lastrowid
    fora = con.execute(
        "INSERT INTO resposta (questao, alternativa, resultado, data, origem) VALUES (?, 'B', 'errada', '2026-12-01T10:02:00', 'previa')",
        (codigos[1],)).lastrowid
    monkeypatch.undo()
    banco.converter(con)
    assert banco.formato_do_banco(con) == banco.formato_atual() >= 6
    caderno_de = dict(con.execute("SELECT id, caderno FROM resposta").fetchall())
    assert caderno_de == {no_caderno: caderno, zerada: None, fora: None}
    con.execute("DELETE FROM caderno WHERE id = ?", (caderno,))  # apagar de vez o caderno não apaga a resposta
    assert con.execute("SELECT caderno FROM resposta WHERE id = ?", (no_caderno,)).fetchone()[0] is None
