"""Preparação comum dos testes. Tudo roda em pastas temporárias, nunca nos dados reais."""

import threading
from contextlib import closing, contextmanager

import pytest
from playwright.sync_api import sync_playwright

from programa.regras import banco
from programa.servidor.aplicacao import Programa, Servidor


@pytest.fixture(autouse=True)
def longe_dos_dados_reais(tmp_path, monkeypatch):
    monkeypatch.setenv("PLATAFORMA_ESTUDO_DADOS", str(tmp_path / "padrao"))


@pytest.fixture
def pasta(tmp_path):
    return banco.preparar(tmp_path / "dados")


@pytest.fixture
def con(pasta):
    conexao = banco.abrir(pasta)
    yield conexao
    conexao.close()


class NoAr:
    """Programa ligado, com uma pasta de dados só do teste."""

    def __init__(self, pasta):
        self.programa = Programa(pasta)
        self.pasta = self.programa.pasta
        self.servidor = Servidor(self.programa)
        self.endereco = self.servidor.endereco
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()

    def banco(self):
        """Dados abertos para o teste olhar ou preparar. Usar com `with`, que fecha no fim."""
        return closing(banco.abrir(self.pasta))

    def desligar(self):
        self.programa.desligar_rede()
        self.servidor.shutdown()
        self.servidor.server_close()


@pytest.fixture
def no_ar(tmp_path):
    ligado = NoAr(tmp_path / "dados")
    yield ligado
    ligado.desligar()


@pytest.fixture(scope="session")
def chrome():
    with sync_playwright() as p:
        navegador = p.chromium.launch(channel="chrome")
        yield navegador
        navegador.close()


@contextmanager
def abrir_tela(chrome, no_ar, **opcoes):
    """Página aberta no programa. O teste falha se a tela tiver erro de código."""
    contexto = chrome.new_context(
        **{"base_url": no_ar.endereco, "locale": "pt-BR", "viewport": {"width": 1320, "height": 860}, **opcoes}
    )
    pagina = contexto.new_page()
    pagina.set_default_timeout(8000)
    # Ligado desde a abertura: ligado só na hora do clique, com a máquina ocupada, às vezes chega tarde e a
    # janela de escolher arquivo se fecha sozinha.
    pagina.on("filechooser", lambda _: None)
    erros = []
    pagina.on("pageerror", lambda e: erros.append(str(e)))
    pagina.on(
        "console",
        lambda m: erros.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None,
    )

    def ir(caminho):
        pagina.goto(f"{no_ar.endereco}#/{caminho}")
        pagina.locator("main h1").first.wait_for()

    pagina.ir = ir
    yield pagina
    contexto.close()
    assert erros == []


@pytest.fixture
def tela(chrome, no_ar):
    with abrir_tela(chrome, no_ar) as pagina:
        yield pagina
