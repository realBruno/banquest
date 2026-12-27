"""Coleta nos sites oficiais (PLANO-MAIS-QUESTOES.md), com páginas inventadas e sem rede."""

import json
import urllib.error

import pytest

from programa.fontes import fgv, rede

PAGINA = """<html><h1>Concurso Público para a Prefeitura de Vila Inventada</h1>
<div><time datetime="2025-03-10T12:00:00Z">10/03/2025</time>
 <p><a href="/sites/default/files/concursos/edital-vila.pdf">Edital</a></p></div>
<div><time datetime="2025-05-04T12:00:00Z">04/05/2025</time>
 <p><strong>Prova Objetiva</strong></p>
 <p><strong>Analista de Nuvens</strong></p>
 <p><a href="https://conhecimento.fgv.br/sites/default/files/concursos/cns001-analista-de-nuvens-cns001-tipo-1.pdf">Tipo 1</a></p>
 <p><a href="https://conhecimento.fgv.br/sites/default/files/concursos/cns001-analista-de-nuvens-cns001-tipo-2.pdf">Tipo 2</a></p>
 <p><a href="https://conhecimento.fgv.br/sites/default/files/concursos/cnm001-tecnico-de-mares-cnm001-tipo-1.pdf"><strong>Técnico de Marés</strong></a></p>
 <p><a href="https://conhecimento.fgv.br/sites/default/files/concursos/cnm001-tecnico-de-mares-cnm001-tipo-2.pdf">Tipo 2</a></p>
 <p><a href="https://conhecimento.fgv.br/sites/default/files/concursos/vila-gabaritos-para-publicacao.pdf"><strong>Gabarito Oficial Preliminar da Prova Objetiva</strong></a></p></div>
<div><time datetime="2025-05-05T12:00:00Z">05/05/2025</time>
 <p><strong>Prova Discursiva</strong></p>
 <p><a href="https://conhecimento.fgv.br/sites/default/files/concursos/discursiva-analista-tipo-1.pdf">Tipo 1</a></p>
 <p><a href="https://concursos-recursos.conhecimento.fgv.br">Interposição de recursos contra o Gabarito Oficial Preliminar</a></p></div>
<div><time datetime="2025-06-20T12:00:00Z">20/06/2025</time>
 <p><a href="https://conhecimento.fgv.br/sites/default/files/concursos/vila-gabarito-definitivo.pdf">Gabarito Oficial Definitivo da Prova Objetiva</a></p>
 <p><a href="https://conhecimento.fgv.br/sites/default/files/concursos/vila-resultado-gabarito.pdf">Resultado dos recursos contra o gabarito</a></p></div>
</html>"""

LISTA = '<a href="/concursos/vila25">Vila</a> <a href="/concursos/porto24">Porto</a> <a href="/concursos">Todos</a>'


def test_le_provas_tipo_1_e_gabaritos_da_prova_objetiva():
    dados = fgv.ler_pagina(PAGINA)
    assert dados["titulo"] == "Concurso Público para a Prefeitura de Vila Inventada"
    assert [(p["cargo"], p["data"]) for p in dados["provas"]] == [
        ("Analista de Nuvens", "2025-05-04"), ("Técnico de Marés", "2025-05-04")]  # fmt: skip
    assert [(g["tipo"], g["data"]) for g in dados["gabaritos"]] == [("preliminar", "2025-05-04"), ("definitivo", "2025-06-20")]


def test_cargo_pelo_nome_do_arquivo_quando_a_pagina_nao_diz():
    pagina = '<p><a href="/x/CMS_2017_Analista_de_Nuvens_(ANA-NS)_Tipo_1.pdf">Tipo 1</a></p>'
    assert fgv.ler_pagina(pagina)["provas"][0]["cargo"] == "Cms 2017 analista de nuvens (ana ns"


def test_lista_de_concursos():
    assert fgv.ler_lista(LISTA) == ["/concursos/vila25", "/concursos/porto24"]


@pytest.fixture
def site(monkeypatch):
    pedidos = []
    pdf = b"%PDF-1.4 inventado"

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if endereco == fgv.LISTA.format(0):
            return LISTA.encode()
        if endereco.startswith(fgv.LISTA.format("")):
            return b"<html>fim da lista</html>"
        if endereco.endswith("/concursos/vila25"):
            return PAGINA.encode()
        if endereco.endswith("/concursos/porto24"):
            return "<h1>Porto</h1><p>Provas ainda não divulgadas.</p>".encode()
        if "tecnico-de-mares" in endereco:
            raise urllib.error.HTTPError(endereco, 404, "sumiu", {}, None)
        return pdf

    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


def test_coleta_baixa_so_o_necessario_e_retoma(tmp_path, site):
    totais = fgv.coletar(tmp_path, avisar=lambda m: None)
    assert totais == {"concursos": 2, "com_provas": 1, "provas": 1, "gabaritos": 2, "falhas": 1, "nao_concurso": 0}
    ficha = json.loads((tmp_path / "fgv" / "concursos" / "vila25.json").read_text())
    assert ficha["banca"] == "FGV" and ficha["url"].endswith("/concursos/vila25")
    analista = ficha["provas"][0]
    assert analista["baixado"] and (tmp_path / "fgv" / analista["arquivo"]).read_bytes().startswith(b"%PDF")
    assert not ficha["provas"][1]["baixado"]  # o 404 fica anotado, e a coleta segue
    baixados = [p for p in site if p.endswith(".pdf")]
    assert all("tipo-2" not in p and "discursiva" not in p and "edital" not in p for p in baixados)
    site.clear()
    fgv.coletar(tmp_path, avisar=lambda m: None)
    assert [p for p in site if "analista-de-nuvens" in p] == []  # já estava baixado


def test_exame_que_nao_e_concurso_fica_de_fora_da_coleta(tmp_path, monkeypatch):
    """Exame de suficiência de conselho profissional e Exame de Ordem não são concurso."""
    pedidos = []
    exame = PAGINA.replace("Concurso Público para a Prefeitura de Vila Inventada",
                           "Conselho Federal de Nuvens (CFN) - Exame de Suficiência nº 1/2026")  # fmt: skip

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if endereco == fgv.LISTA.format(0):
            return '<a href="/concursos/cfn26">Exame</a>'.encode()
        if endereco.startswith(fgv.LISTA.format("")):
            return b"<html>fim da lista</html>"
        return exame.encode()

    monkeypatch.setattr(rede, "baixar", baixar)
    totais = fgv.coletar(tmp_path, avisar=lambda m: None)
    assert totais["nao_concurso"] == 1 and totais["concursos"] == 0
    assert not any(p.endswith(".pdf") for p in pedidos)
    assert not (tmp_path / "fgv" / "concursos" / "cfn26.json").exists()


@pytest.mark.parametrize(
    "titulo, concurso",
    [
        ("Conselho Federal de Contabilidade (CFC) - Exame de Suficiência nº 1/2024", False),
        ("XLI Exame de Ordem Unificado", False),
        ("Exame Nacional da Magistratura", True),
        ("Concurso Público para a Prefeitura de Vila Inventada", True),
        ("Processo Seletivo para o Programa de Estágio do Tribunal de Contas", True),
    ],
)
def test_o_que_e_concurso(titulo, concurso):
    from programa.regras import bancas

    assert bancas.e_concurso(titulo) is concurso


def test_site_que_recusa_para_a_coleta(tmp_path, monkeypatch):
    def recusa(endereco, **_):
        raise rede.Recusado(f"403 em {endereco}")

    monkeypatch.setattr(rede, "baixar", recusa)
    with pytest.raises(rede.Recusado):
        fgv.coletar(tmp_path, avisar=lambda m: None)


def test_rede_para_no_403_sem_insistir():
    vezes = []

    def abrir(pedido, timeout):
        vezes.append(pedido.full_url)
        raise urllib.error.HTTPError(pedido.full_url, 403, "proibido", {}, None)

    with pytest.raises(rede.Recusado):
        rede.baixar("https://exemplo.invalid/prova.pdf", pausa=0, abrir=abrir)
    assert len(vezes) == 1


def test_formulario_vai_como_post_com_as_mesmas_regras():
    pedidos = []

    class Resposta:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self, limite):
            return b"ok"

    def abrir(pedido, timeout):
        pedidos.append(pedido)
        return Resposta()

    assert rede.baixar("https://exemplo.invalid/lista.aspx", pausa=0, abrir=abrir, dados={"__EVENTTARGET": "aba4", "x": "á"}) == b"ok"
    assert pedidos[0].get_method() == "POST"
    assert pedidos[0].data == b"__EVENTTARGET=aba4&x=%C3%A1"
    assert pedidos[0].get_header("User-agent") == rede.AGENTE

    def recusa(pedido, timeout):
        raise urllib.error.HTTPError(pedido.full_url, 403, "proibido", {}, None)

    with pytest.raises(rede.Recusado):
        rede.baixar("https://exemplo.invalid/lista.aspx", pausa=0, abrir=recusa, dados={"a": "b"})


class _SocketInventado:
    """Um socket que não conecta no endereço "mudo" (fica esperando até o prazo) e conecta nos outros."""

    def __init__(self, tentativas):
        self.tentativas = tentativas

    def __call__(self, familia, tipo, protocolo):
        self.familia = familia
        return self

    def settimeout(self, prazo):
        self.prazo = prazo

    def connect(self, destino):
        self.tentativas.append((destino[0], self.prazo))
        if destino[0] == "2001:db8::1":
            raise TimeoutError("timed out")

    def close(self):
        pass


def test_endereco_ipv6_que_nao_responde_nao_segura_cada_download(monkeypatch):
    import socket

    monkeypatch.setattr(rede, "_mudos", set())
    enderecos = lambda host, porta, *_: [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2001:db8::1", porta, 0, 0)),
                                         (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.7", porta))]  # fmt: skip
    tentativas = []
    conexao = rede.conectar(("exemplo.invalid", 443), 90, todos=enderecos, abrir_socket=_SocketInventado(tentativas))
    # cada endereço tem só alguns segundos para aceitar; depois de conectar, vale o prazo de 90 s
    assert tentativas == [("2001:db8::1", rede.ESPERA_PARA_CONECTAR), ("192.0.2.7", rede.ESPERA_PARA_CONECTAR)]
    assert conexao.prazo == 90
    tentativas.clear()
    rede.conectar(("exemplo.invalid", 443), 90, todos=enderecos, abrir_socket=_SocketInventado(tentativas))
    assert [t[0] for t in tentativas] == ["192.0.2.7"]  # o que não respondeu vai para o fim da fila


def test_rede_confere_o_certificado_do_site():
    import ssl

    conexoes = []
    original = rede._HTTPS.do_open

    def espiar(self, classe, pedido, **kwargs):
        conexoes.append(kwargs["context"])
        raise urllib.error.URLError("sem rede no teste")

    rede._HTTPS.do_open = espiar
    try:
        with pytest.raises(urllib.error.URLError):
            rede.baixar("https://exemplo.invalid/prova.pdf", pausa=0, tentativas=1)
    finally:
        rede._HTTPS.do_open = original
    assert conexoes[0].verify_mode == ssl.CERT_REQUIRED and conexoes[0].check_hostname
