"""Uso pelo celular pelas telas, no navegador (etapa 7). O "celular" é um navegador de 360 pontos que fala
com a porta da rede de casa. Questões inventadas."""

import re
from contextlib import contextmanager

import pytest
from playwright.sync_api import expect

from programa.regras import aparelhos
from testes import fabrica
from testes.conftest import abrir_tela
from testes.test_celular import no_computador, porta_livre
from testes.test_resolver_telas import alternativa, certa

CELULAR = {"width": 360, "height": 740}
NAVEGADOR = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Mobile Safari/537.36"


@pytest.fixture
def rede(no_ar):
    porta = porta_livre()
    assert no_computador(no_ar, "PUT", "/api/celular", {"ligado": True, "porta": porta})[0] == 200
    return porta


@contextmanager
def celular(chrome, porta, ficha=None):
    """Navegador de celular na porta da rede. Com `ficha`, já autorizado."""
    contexto = chrome.new_context(base_url=f"http://127.0.0.1:{porta}", locale="pt-BR", viewport=CELULAR,
                                  user_agent=NAVEGADOR, is_mobile=True, has_touch=True)
    if ficha:
        contexto.add_cookies([{"name": "aparelho", "value": ficha, "url": f"http://127.0.0.1:{porta}"}])
    pagina = contexto.new_page()
    pagina.set_default_timeout(8000)
    erros = []
    pagina.on("pageerror", lambda e: erros.append(str(e)))
    pagina.on("console", lambda m: erros.append(m.text)
              if m.type == "error" and "Failed to load resource" not in m.text and "ERR_INTERNET_DISCONNECTED" not in m.text else None)

    def ir(caminho):
        pagina.goto(f"http://127.0.0.1:{porta}/#/{caminho}")
        pagina.locator("main h1").first.wait_for()

    pagina.ir = ir
    pagina.contexto = contexto
    yield pagina
    contexto.close()
    assert erros == []


def autorizado(no_ar):
    with no_ar.banco() as con:
        return aparelhos.autorizar(con, "Android · Chrome")


def respostas(no_ar):
    with no_ar.banco() as con:
        return con.execute("SELECT count(*) FROM resposta").fetchone()[0]


@pytest.mark.criterio("regras-gerais.md", 2)
def test_celular_pede_acesso_e_o_computador_autoriza_com_o_codigo(chrome, no_ar, rede):
    with no_ar.banco() as con:
        fabrica.prova(con, 2, nome="Prova inventada secreta")
    with celular(chrome, rede) as fone, abrir_tela(chrome, no_ar) as computador:
        fone.goto("/")
        expect(fone.get_by_role("heading", name="Este aparelho ainda não tem acesso")).to_be_visible()
        assert "Prova inventada" not in fone.content()
        fone.get_by_role("button", name="Pedir acesso").click()
        codigo = fone.locator("[data-codigo]")
        expect(codigo).to_have_text(re.compile(r"^\d{3} \d{3}$"))
        # O computador avisa do pedido e mostra onde autorizar.
        computador.ir("inicio")
        expect(computador.locator("#avisos")).to_contain_text("Um aparelho pediu acesso", timeout=12000)
        computador.ir("preferencias")
        secao = computador.locator("[data-celular]")
        expect(secao.locator("[data-pedido]")).to_contain_text("Android · Chrome")
        expect(secao.locator("[data-enderecos]")).to_contain_text(f":{rede}/")
        campo = secao.get_by_role("textbox", name="Código mostrado em Android · Chrome")
        campo.fill("000 000" if codigo.inner_text() != "000 000" else "111 111")
        campo.press("Enter")
        expect(secao.locator(".erro-do-campo")).to_contain_text("O código não confere.")
        expect(campo).to_have_attribute("aria-invalid", "true")
        campo.fill(codigo.inner_text())
        secao.get_by_role("button", name="Autorizar").click()
        expect(secao.locator("[data-aparelho]")).to_contain_text("Android · Chrome")
        expect(secao.locator("[data-sem-pedidos]")).to_be_visible()
        # O celular entra sozinho, já com os dados.
        expect(fone.locator("html")).to_have_attribute("data-onde", "rede", timeout=8000)
        fone.locator("main h1").first.wait_for()
        fone.ir("provas")
        expect(fone.locator("main")).to_contain_text("Prova inventada secreta")


def test_computador_liga_e_desliga_o_acesso_pela_tela(chrome, no_ar):
    porta = porta_livre()
    with no_ar.banco() as con:
        from programa.regras import preferencias
        preferencias.guardar(con, {"celular.porta": porta})
    with abrir_tela(chrome, no_ar) as computador:
        computador.ir("preferencias")
        secao = computador.locator("[data-celular]")
        grupo = secao.get_by_role("group", name="Permitir o acesso pela rede de casa")
        expect(grupo.get_by_role("radio", name="Não")).to_be_checked()
        expect(secao).to_contain_text("Desligado: nenhum outro aparelho recebe resposta do programa.")
        grupo.get_by_role("radio", name="Sim").check()
        expect(secao.locator("[data-enderecos]")).to_be_visible()
        assert no_ar.programa.rede is not None and no_ar.programa.rede.server_address[1] == porta
        grupo.get_by_role("radio", name="Não").check()
        expect(secao).to_contain_text("Desligado")
        computador.wait_for_timeout(200)
        assert no_ar.programa.rede is None


def test_remover_o_aparelho_devolve_o_celular_ao_pedido(chrome, no_ar, rede):
    ficha = autorizado(no_ar)
    with celular(chrome, rede, ficha) as fone, abrir_tela(chrome, no_ar) as computador:
        fone.ir("inicio")
        computador.ir("preferencias")
        secao = computador.locator("[data-celular]")
        secao.get_by_role("button", name="Remover Android · Chrome").click()
        computador.get_by_role("dialog").get_by_role("button", name="Remover").click()
        expect(secao.locator("[data-sem-aparelhos]")).to_be_visible()
        fone.evaluate("location.hash = '#/cadernos'")
        expect(fone.get_by_role("heading", name="Este aparelho ainda não tem acesso")).to_be_visible()


def test_no_celular_as_preferencias_nao_mexem_nos_aparelhos(chrome, no_ar, rede):
    with celular(chrome, rede, autorizado(no_ar)) as fone:
        fone.ir("preferencias")
        secao = fone.locator("[data-celular]")
        expect(secao).to_contain_text("Você está usando o programa por um aparelho autorizado.")
        expect(secao.get_by_role("radio")).to_have_count(0)
        expect(fone.get_by_role("link", name="Ver a cópia de segurança")).to_be_visible()


@pytest.mark.criterio("regras-gerais.md", 8)
def test_resposta_sem_conexao_fica_no_celular_e_entra_uma_vez(chrome, no_ar, rede):
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 2)
    with celular(chrome, rede, autorizado(no_ar)) as fone:
        fone.ir(f"resolver/{codigos[0]}")
        alternativa(fone, certa(1)).check()
        fone.contexto.set_offline(True)
        fone.get_by_role("button", name="Responder").click()
        expect(fone.locator("[data-guardada]")).to_contain_text(f"Sua resposta ({certa(1)}) ficou guardada neste aparelho")
        expect(fone.locator("#avisos")).to_contain_text("Sem conexão com o computador.")
        assert respostas(no_ar) == 0
        assert fone.evaluate("JSON.parse(localStorage.getItem('respostas.guardadas')).length") == 1
        # Tocar de novo em Responder, ainda sem rede, não cria outra resposta guardada.
        fone.get_by_role("button", name="Responder").click()
        fone.wait_for_timeout(300)
        assert fone.evaluate("JSON.parse(localStorage.getItem('respostas.guardadas')).length") == 1
        fone.contexto.set_offline(False)
        expect(fone.locator("[data-resultado=certa]")).to_contain_text("acertou", timeout=12000)
        expect(fone.locator("[data-guardada]")).to_be_hidden()
        expect(fone.locator("#avisos")).to_contain_text("A conexão voltou. 1 resposta guardada foi enviada.")
        assert fone.evaluate("localStorage.getItem('respostas.guardadas')") is None
        fone.wait_for_timeout(600)
        assert respostas(no_ar) == 1


@pytest.mark.criterio("regras-gerais.md", 8)
def test_confirmacao_perdida_no_caminho_nao_duplica(chrome, no_ar, rede):
    """A resposta chega ao computador, mas a confirmação se perde: o celular guarda e reenvia com a mesma
    chave, e o histórico fica com uma só."""
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 2)
    with celular(chrome, rede, autorizado(no_ar)) as fone:
        fone.ir(f"resolver/{codigos[0]}")
        alternativa(fone, certa(1)).check()

        def chega_e_se_perde(rota):
            rota.fetch()  # o computador recebe e grava
            rota.abort("internetdisconnected")  # a confirmação não volta

        fone.route(re.compile(r".*/api/resolver/\d+$"), chega_e_se_perde)
        fone.get_by_role("button", name="Responder").click()
        expect(fone.locator("[data-guardada]")).to_be_visible()
        assert respostas(no_ar) == 1
        fone.unroute(re.compile(r".*/api/resolver/\d+$"))
        fone.evaluate("window.dispatchEvent(new Event('online'))")
        expect(fone.locator("[data-resultado=certa]")).to_be_visible(timeout=12000)
        fone.wait_for_timeout(600)
        assert respostas(no_ar) == 1
        assert fone.evaluate("localStorage.getItem('respostas.guardadas')") is None


def test_resposta_guardada_vai_mesmo_se_a_tela_foi_fechada(chrome, no_ar, rede):
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 2)
    with celular(chrome, rede, autorizado(no_ar)) as fone:
        fone.ir(f"resolver/{codigos[1]}")
        alternativa(fone, certa(2)).check()
        fone.contexto.set_offline(True)
        fone.get_by_role("button", name="Responder").click()
        expect(fone.locator("[data-guardada]")).to_be_visible()
        fone.contexto.set_offline(False)
        # Abre de novo o programa (outra tela): a fila é enviada ao carregar.
        fone.goto(f"http://127.0.0.1:{rede}/#/inicio")
        fone.locator("main h1").first.wait_for()
        expect(fone.locator("#avisos")).to_contain_text("1 resposta guardada foi enviada", timeout=12000)
        assert respostas(no_ar) == 1


def test_com_nao_marcado_a_tela_nao_chama_o_contato(chrome, no_ar):
    porta = porta_livre()
    assert no_computador(no_ar, "PUT", "/api/celular", {"ligado": False, "porta": porta})[0] == 200
    with abrir_tela(chrome, no_ar) as pagina:
        chamadas = []
        pagina.on("request", lambda r: chamadas.append(r.url) if r.url.endswith("/api/contato") else None)
        pagina.ir("preferencias")
        pagina.wait_for_timeout(6000)
        assert chamadas == []
        escolha = pagina.locator('[data-preferencia="celular.ligado"]')
        with pagina.expect_request("**/api/contato"):
            escolha.get_by_label("Sim").check()
        with pagina.expect_response("**/api/estado"):
            escolha.get_by_label("Não").check()
        pagina.wait_for_timeout(300)
        antes = len(chamadas)
        pagina.wait_for_timeout(6000)
        assert len(chamadas) == antes


def test_desligar_pela_tela(chrome, no_ar):
    with abrir_tela(chrome, no_ar) as pagina:
        pagina.ir("preferencias")
        pagina.locator("[data-desligar]").get_by_role("button", name="Desligar o programa").click()
        pagina.get_by_role("dialog").get_by_role("button", name="Desligar").click()
        expect(pagina.get_by_role("heading", name="O programa foi desligado")).to_be_visible()
        assert no_ar.programa.desligamento.wait(5)
