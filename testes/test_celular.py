"""Uso pelo celular na rede de casa (regras-gerais.md, etapa 7): acesso desligado de início, pedido com
código curto confirmado no computador, aparelho autorizado até ser removido, e nada de dados para quem
não tem acesso."""

import http.client
import json
import random
import socket
import threading
from http.cookies import SimpleCookie

import pytest

from programa.regras import aparelhos, banco, preferencias, resolucao, respostas, revisao
from programa.regras.erros import ErroDeUso
from programa.servidor import aplicacao
from programa.servidor.aplicacao import Programa, Servidor, _nome_da_rede

from testes.fabrica import prova


def porta_livre():
    """Uma porta livre em todos os endereços e fora da faixa que o computador usa para as conexões de saída: lá,
    um download em andamento pode ocupá-la entre o sorteio e o uso."""
    while True:
        porta = random.randint(20000, 32000)
        with socket.socket() as s:
            try:
                s.bind(("0.0.0.0", porta))
            except OSError:
                continue
            return porta


class Aparelho:
    """Um celular na rede de casa: fala com a porta da rede e guarda os cookies, como o navegador."""

    def __init__(self, porta, host="192.168.0.20", navegador="Mozilla/5.0 (Linux; Android 14) Chrome/130 Mobile"):
        self.porta = porta
        self.host = f"{host}:{porta}"
        self.navegador = navegador
        self.cookies = {}

    def pedir(self, metodo, caminho, corpo=None, **cabecalhos):
        conexao = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=5)
        conexao.putrequest(metodo, caminho, skip_host=True, skip_accept_encoding=True)
        enviar = {"Host": self.host, "User-Agent": self.navegador}
        if metodo != "GET":
            enviar["X-Programa"] = "1"
        if self.cookies:
            enviar["Cookie"] = "; ".join(f"{n}={v}" for n, v in self.cookies.items())
        dados = b""
        if corpo is not None:
            dados = json.dumps(corpo).encode()
            enviar["Content-Type"] = "application/json"
        enviar["Content-Length"] = str(len(dados))
        enviar.update({n.replace("_", "-"): v for n, v in cabecalhos.items()})
        for nome, valor in enviar.items():
            if valor is not None:
                conexao.putheader(nome, valor)
        conexao.endheaders(dados)
        resposta = conexao.getresponse()
        for linha in resposta.headers.get_all("Set-Cookie") or []:
            biscoito = SimpleCookie(linha)
            for nome, valor in biscoito.items():
                if valor["max-age"] == "0":
                    self.cookies.pop(nome, None)
                else:
                    self.cookies[nome] = valor.value
        resposta.conteudo = resposta.read()
        conexao.close()
        return resposta

    def json(self, metodo, caminho, corpo=None):
        r = self.pedir(metodo, caminho, corpo)
        return r.status, json.loads(r.conteudo or b"{}")


def no_computador(no_ar, metodo, caminho, corpo=None):
    conexao = http.client.HTTPConnection("127.0.0.1", no_ar.servidor.server_address[1], timeout=5)
    dados = json.dumps(corpo).encode() if corpo is not None else None
    cabecalhos = {"X-Programa": "1", "Content-Type": "application/json"} if metodo != "GET" else {}
    conexao.request(metodo, caminho, body=dados, headers=cabecalhos)
    r = conexao.getresponse()
    saida = r.status, json.loads(r.read() or b"{}")
    conexao.close()
    return saida


@pytest.fixture
def rede(no_ar):
    """Acesso pelo celular ligado, numa porta livre. Devolve a porta."""
    porta = porta_livre()
    situacao, r = no_computador(no_ar, "PUT", "/api/celular", {"ligado": True, "porta": porta})
    assert situacao == 200 and r["ligado"] and r["no_ar"]
    return porta


def autorizar(no_ar, aparelho):
    situacao, pedido = aparelho.json("POST", "/acesso/pedido")
    assert situacao == 200
    _, celular = no_computador(no_ar, "GET", "/api/celular")
    id_ = celular["pedidos"][-1]["id"]
    situacao, r = no_computador(no_ar, "POST", f"/api/celular/pedidos/{id_}/autorizar", {"codigo": pedido["codigo"]})
    assert situacao == 200, r
    assert aparelho.json("GET", "/acesso/situacao")[1] == {"situacao": "autorizado"}
    assert "aparelho" in aparelho.cookies


def recusa_conexao(porta):
    try:
        socket.create_connection(("127.0.0.1", porta), timeout=2).close()
    except OSError:
        return True
    return False


# Desligado de início


def test_acesso_pelo_celular_comeca_desligado(no_ar, con):
    assert preferencias.ler(con, "celular.ligado") is False
    assert no_ar.programa.rede is None
    assert recusa_conexao(preferencias.ler(con, "celular.porta"))
    situacao, r = no_computador(no_ar, "GET", "/api/celular")
    assert situacao == 200
    assert r["ligado"] is False and r["no_ar"] is False and r["enderecos"] == [] and r["aparelhos"] == []


@pytest.mark.criterio("regras-gerais.md", 3)
def test_desligado_outro_aparelho_fica_sem_resposta_mesmo_depois_de_ligar_e_desligar(no_ar):
    porta = porta_livre()
    assert recusa_conexao(porta)
    assert no_computador(no_ar, "PUT", "/api/celular", {"ligado": True, "porta": porta})[0] == 200
    assert not recusa_conexao(porta)
    assert no_computador(no_ar, "PUT", "/api/celular", {"ligado": False})[0] == 200
    assert no_ar.programa.rede is None
    assert recusa_conexao(porta)


def test_ligar_e_desligar_guardam_a_preferencia_e_a_porta(no_ar):
    porta = porta_livre()
    no_computador(no_ar, "PUT", "/api/celular", {"ligado": True, "porta": porta})
    with no_ar.banco() as con:
        assert preferencias.ler(con, "celular.ligado") is True
        assert preferencias.ler(con, "celular.porta") == porta
    _, r = no_computador(no_ar, "GET", "/api/celular")
    assert all(e.endswith(f":{porta}/") for e in r["enderecos"])
    no_computador(no_ar, "PUT", "/api/celular", {"ligado": False})
    with no_ar.banco() as con:
        assert preferencias.ler(con, "celular.ligado") is False
        assert preferencias.ler(con, "celular.porta") == porta


def test_porta_invalida_ou_ocupada_e_explicada_e_nada_muda(no_ar):
    situacao, r = no_computador(no_ar, "PUT", "/api/celular", {"ligado": True, "porta": 80})
    assert situacao == 422 and r["erro"]["codigo"] == "porta"
    with socket.socket() as ocupada:
        ocupada.bind(("0.0.0.0", 0))
        ocupada.listen()
        situacao, r = no_computador(no_ar, "PUT", "/api/celular", {"ligado": True, "porta": ocupada.getsockname()[1]})
    assert situacao == 422 and r["erro"]["codigo"] == "porta_ocupada"
    assert "continua desligado" in r["erro"]["preservado"]
    with no_ar.banco() as con:
        assert preferencias.ler(con, "celular.ligado") is False
    assert no_ar.programa.rede is None


def test_preferencias_comuns_nao_ligam_o_celular(no_ar):
    no_computador(no_ar, "PUT", "/api/preferencias", {"celular.ligado": True})
    with no_ar.banco() as con:
        assert preferencias.ler(con, "celular.ligado") is False
    assert no_ar.programa.rede is None


def test_ao_abrir_o_programa_o_acesso_volta_como_estava(tmp_path):
    pasta = banco.preparar(tmp_path / "dados")
    porta = porta_livre()
    with banco.abrir(pasta) as con:
        preferencias.guardar(con, {"celular.ligado": True, "celular.porta": porta})
    programa = Programa(pasta)
    programa.abrir_rede_se_ligada()
    try:
        assert programa.rede is not None and programa.rede.server_address[1] == porta
        assert programa.avisos == []
    finally:
        programa.desligar_rede()
    # Porta ocupada por outro programa: abre sem o celular e avisa.
    with socket.socket() as ocupada:
        ocupada.bind(("0.0.0.0", porta))
        ocupada.listen()
        outro = Programa(pasta)
        outro.abrir_rede_se_ligada()
    assert outro.rede is None
    assert "Preferências, Celular" in outro.avisos[0]


# Aparelho sem acesso não vê nenhum dado


@pytest.mark.criterio("regras-gerais.md", 2)
def test_aparelho_sem_acesso_nao_ve_nenhum_dado(no_ar, rede, con):
    prova(con, 3, nome="Prova inventada que não pode aparecer")
    celular = Aparelho(rede)
    pagina = celular.pedir("GET", "/")
    assert pagina.status == 200
    texto = pagina.conteudo.decode()
    assert "Pedir acesso" in texto and "Prova inventada" not in texto and "{{" not in texto
    assert "principal.js" not in texto
    for metodo, caminho in [
        ("GET", "/api/estado"), ("GET", "/api/provas"), ("GET", "/api/questoes/1"), ("GET", "/api/cadernos"),
        ("POST", "/api/filtro/contar"), ("GET", "/arquivos/qualquer.webp"), ("GET", "/js/principal.js"),
        ("GET", "/index.html"), ("POST", "/api/contato"), ("GET", "/api/celular"),
    ]:
        r = celular.pedir(metodo, caminho, {} if metodo != "GET" else None)
        assert r.status == 401, caminho
        corpo = r.conteudo.decode()
        assert "Prova inventada" not in corpo and json.loads(corpo)["erro"]["codigo"] == "sem_acesso"
    # Uma ficha inventada também não passa.
    celular.cookies["aparelho"] = "ficha-inventada"
    assert celular.pedir("GET", "/api/estado").status == 401


def test_a_pagina_do_pedido_so_carrega_o_que_ela_usa(no_ar, rede):
    celular = Aparelho(rede)
    for caminho in ("/acesso.js", "/estilo.css", "/icone.svg"):
        assert celular.pedir("GET", caminho).status == 200, caminho
    assert celular.pedir("GET", "/js/base.js").status == 401


def test_pela_rede_o_endereco_precisa_ser_da_rede_de_casa(no_ar, rede):
    assert Aparelho(rede, host="192.168.1.50").pedir("GET", "/").status == 200
    assert Aparelho(rede, host="10.0.0.7").pedir("GET", "/").status == 200
    assert Aparelho(rede, host="computador.local").pedir("GET", "/").status == 200
    assert Aparelho(rede, host="site-qualquer.com").pedir("GET", "/").status == 403
    assert Aparelho(rede, host="8.8.8.8").pedir("GET", "/").status == 403
    celular = Aparelho(rede)
    assert celular.pedir("POST", "/acesso/pedido", Origin="https://site-qualquer.com").status == 403
    assert celular.pedir("POST", "/acesso/pedido", X_Programa=None).status == 403
    assert _nome_da_rede("192.168.0.1") and not _nome_da_rede("exemplo.com") and not _nome_da_rede("1.1.1.1")


# Pedido com código curto, confirmado no computador


def test_pedido_mostra_codigo_no_aparelho_e_o_computador_confirma(no_ar, rede):
    celular = Aparelho(rede)
    situacao, pedido = celular.json("POST", "/acesso/pedido")
    assert situacao == 200
    assert len(pedido["codigo"]) == 6 and pedido["codigo"].isdigit()
    assert pedido["nome"] == "Android · Chrome"
    assert celular.json("GET", "/acesso/situacao")[1] == {"situacao": "esperando", "codigo": pedido["codigo"]}
    # O computador vê o pedido, mas não o código: ele é lido na tela do aparelho.
    _, r = no_computador(no_ar, "GET", "/api/celular")
    assert [p["nome"] for p in r["pedidos"]] == ["Android · Chrome"]
    assert pedido["codigo"] not in json.dumps(r)
    assert no_computador(no_ar, "POST", "/api/contato", {})[1] == {"pedidos_de_acesso": 1}
    id_ = r["pedidos"][0]["id"]
    errado = "000000" if pedido["codigo"] != "000000" else "111111"
    situacao, r = no_computador(no_ar, "POST", f"/api/celular/pedidos/{id_}/autorizar", {"codigo": errado})
    assert situacao == 422 and r["erro"]["codigo"] == "codigo_errado" and r["erro"]["campos"] == ["codigo"]
    situacao, r = no_computador(no_ar, "POST", f"/api/celular/pedidos/{id_}/autorizar",
                                {"codigo": f"{pedido['codigo'][:3]} {pedido['codigo'][3:]}"})
    assert situacao == 200 and r["autorizado"] == "Android · Chrome"
    assert r["pedidos"] == [] and [a["nome"] for a in r["aparelhos"]] == ["Android · Chrome"]
    # O aparelho busca a ficha uma única vez e passa a ver os dados.
    assert celular.json("GET", "/acesso/situacao")[1] == {"situacao": "autorizado"}
    assert "aparelho" in celular.cookies and "pedido" not in celular.cookies
    situacao, estado = celular.json("GET", "/api/estado")
    assert situacao == 200 and estado["no_celular"] is True
    assert b'data-onde="rede"' in celular.pedir("GET", "/").conteudo
    assert Aparelho(rede).json("GET", "/acesso/situacao")[1] == {"situacao": "expirado"}


def test_a_ficha_fica_so_no_aparelho(no_ar, rede):
    celular = Aparelho(rede)
    autorizar(no_ar, celular)
    with no_ar.banco() as con:
        guardada = con.execute("SELECT ficha FROM aparelho").fetchone()[0]
    assert guardada != celular.cookies["aparelho"]
    assert guardada == aparelhos.resumo(celular.cookies["aparelho"])
    assert len(celular.cookies["aparelho"]) >= 40


def test_o_cookie_do_aparelho_e_protegido(no_ar, rede):
    celular = Aparelho(rede)
    celular.json("POST", "/acesso/pedido")
    _, r = no_computador(no_ar, "GET", "/api/celular")
    codigo = celular.json("GET", "/acesso/situacao")[1]["codigo"]
    no_computador(no_ar, "POST", f"/api/celular/pedidos/{r['pedidos'][0]['id']}/autorizar", {"codigo": codigo})
    resposta = celular.pedir("GET", "/acesso/situacao")
    biscoito = next(c for c in resposta.headers.get_all("Set-Cookie") if c.startswith("aparelho="))
    assert "HttpOnly" in biscoito and "SameSite=Strict" in biscoito and "Path=/" in biscoito


def test_codigo_errado_vezes_demais_recusa_o_pedido(no_ar, rede):
    celular = Aparelho(rede)
    _, pedido = celular.json("POST", "/acesso/pedido")
    id_ = no_computador(no_ar, "GET", "/api/celular")[1]["pedidos"][0]["id"]
    errado = "000000" if pedido["codigo"] != "000000" else "111111"
    for _ in range(aparelhos.TENTATIVAS - 1):
        assert no_computador(no_ar, "POST", f"/api/celular/pedidos/{id_}/autorizar", {"codigo": errado})[1]["erro"]["codigo"] == "codigo_errado"
    situacao, r = no_computador(no_ar, "POST", f"/api/celular/pedidos/{id_}/autorizar", {"codigo": errado})
    assert r["erro"]["codigo"] == "codigo_recusado"
    assert celular.json("GET", "/acesso/situacao")[1]["situacao"] == "recusado"
    # Recusado, nem o código certo autoriza mais.
    situacao, r = no_computador(no_ar, "POST", f"/api/celular/pedidos/{id_}/autorizar", {"codigo": pedido["codigo"]})
    assert r["erro"]["codigo"] == "pedido_vencido"
    assert celular.pedir("GET", "/api/estado").status == 401


def test_o_computador_pode_recusar_o_pedido(no_ar, rede):
    celular = Aparelho(rede)
    celular.json("POST", "/acesso/pedido")
    id_ = no_computador(no_ar, "GET", "/api/celular")[1]["pedidos"][0]["id"]
    assert no_computador(no_ar, "POST", f"/api/celular/pedidos/{id_}/recusar", {})[1]["pedidos"] == []
    assert celular.json("GET", "/acesso/situacao")[1]["situacao"] == "recusado"
    assert celular.pedir("GET", "/api/estado").status == 401


def test_pedido_vence_em_10_minutos():
    agora = [1000.0]
    pedidos = aparelhos.Pedidos(relogio=lambda: agora[0])
    segredo, codigo = pedidos.novo("Android · Chrome")
    assert pedidos.situacao(segredo)["situacao"] == "esperando"
    agora[0] += aparelhos.DURACAO_DO_PEDIDO + 1
    assert pedidos.situacao(segredo) == {"situacao": "expirado"}
    assert pedidos.esperando() == []


def test_pedidos_demais_esperando_sao_recusados():
    pedidos = aparelhos.Pedidos()
    codigos = {pedidos.novo("Aparelho")[1] for _ in range(aparelhos.MAXIMO_DE_PEDIDOS)}
    assert len(codigos) == aparelhos.MAXIMO_DE_PEDIDOS  # dois pedidos nunca mostram o mesmo código
    with pytest.raises(ErroDeUso) as erro:
        pedidos.novo("Aparelho")
    assert erro.value.codigo == "pedidos_demais"


def test_nome_do_aparelho_vem_do_navegador():
    assert aparelhos.nome_do_aparelho("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Version/17.0 Mobile Safari/604.1") == "iPhone · Safari"
    assert aparelhos.nome_do_aparelho("Mozilla/5.0 (Linux; Android 13; SM-A) SamsungBrowser/23.0 Chrome/115") == "Android · Samsung Internet"
    assert aparelhos.nome_do_aparelho("Mozilla/5.0 (Android 14; Mobile; rv:128.0) Gecko/128.0 Firefox/128.0") == "Android · Firefox"
    assert aparelhos.nome_do_aparelho(None) == "Aparelho · navegador"


# Autorizado até ser removido da lista


def test_aparelho_fica_autorizado_ate_ser_removido(no_ar, rede):
    celular = Aparelho(rede)
    autorizar(no_ar, celular)
    # Desligar e ligar de novo, ou fechar e abrir o programa, não tira a autorização.
    no_computador(no_ar, "PUT", "/api/celular", {"ligado": False})
    no_computador(no_ar, "PUT", "/api/celular", {"ligado": True, "porta": rede})
    assert celular.pedir("GET", "/api/estado").status == 200
    _, r = no_computador(no_ar, "GET", "/api/celular")
    assert r["aparelhos"][0]["visto_em"]
    situacao, r = no_computador(no_ar, "DELETE", f"/api/celular/aparelhos/{r['aparelhos'][0]['id']}")
    assert situacao == 200 and r["aparelhos"] == []
    assert celular.pedir("GET", "/api/estado").status == 401
    assert b"Pedir acesso" in celular.pedir("GET", "/").conteudo
    situacao, r = no_computador(no_ar, "DELETE", "/api/celular/aparelhos/999")
    assert situacao == 404


def test_dois_aparelhos_sao_independentes(no_ar, rede):
    celular = Aparelho(rede)
    tablet = Aparelho(rede, host="192.168.0.21", navegador="Mozilla/5.0 (iPad; CPU OS 17_0) Version/17.0 Safari/604.1")
    autorizar(no_ar, celular)
    autorizar(no_ar, tablet)
    _, r = no_computador(no_ar, "GET", "/api/celular")
    assert sorted(a["nome"] for a in r["aparelhos"]) == ["Android · Chrome", "iPad · Safari"]
    do_celular = next(a for a in r["aparelhos"] if a["nome"].startswith("Android"))
    no_computador(no_ar, "DELETE", f"/api/celular/aparelhos/{do_celular['id']}")
    assert celular.pedir("GET", "/api/estado").status == 401
    assert tablet.pedir("GET", "/api/estado").status == 200


# O que fica só no computador


def test_pelo_celular_nao_se_mexe_em_pastas_copia_nem_aparelhos(no_ar, rede):
    celular = Aparelho(rede)
    autorizar(no_ar, celular)
    assert celular.pedir("GET", "/api/copia").status == 200  # a situação da cópia aparece no celular
    for metodo, caminho, corpo in [
        ("GET", "/api/celular", None), ("PUT", "/api/celular", {"ligado": False}),
        ("DELETE", "/api/celular/aparelhos/1", None), ("POST", "/api/celular/pedidos/1/autorizar", {"codigo": "1"}),
        ("GET", "/api/pastas", None), ("POST", "/api/pastas", {}), ("PUT", "/api/copia", {}), ("POST", "/api/copia", {}),
        ("GET", "/api/copia/lista", None), ("POST", "/api/copia/preparar", {}), ("POST", "/api/copia/restaurar", {}),
        ("POST", "/api/exportacao", {}), ("GET", "/api/exportacao", None),
    ]:
        situacao, r = celular.json(metodo, caminho, corpo)
        assert situacao == 422 and r["erro"]["codigo"] == "so_no_computador", caminho
    assert no_ar.programa.rede is not None
    assert no_computador(no_ar, "POST", "/api/contato", {})[1] == {"pedidos_de_acesso": 0}
    assert celular.json("POST", "/api/contato", {})[1] == {}


def test_so_o_computador_desliga_e_nao_no_meio_de_um_trabalho(no_ar, rede, monkeypatch):
    celular = Aparelho(rede)
    autorizar(no_ar, celular)
    assert celular.json("POST", "/api/desligar", {})[0] != 200
    assert celular.json("GET", "/api/estado")[1]["pode_desligar"] is False
    assert no_computador(no_ar, "GET", "/api/estado")[1]["pode_desligar"] is True
    monkeypatch.setattr(no_ar.programa.tarefas, "andando", lambda: [{"nome": "inventada"}])
    situacao, r = no_computador(no_ar, "POST", "/api/desligar", {})
    assert situacao == 422 and r["erro"]["codigo"] == "ocupado"
    assert not no_ar.programa.desligamento.is_set()
    monkeypatch.undo()
    assert no_computador(no_ar, "POST", "/api/desligar", {})[0] == 200
    assert no_ar.programa.desligamento.wait(5)


def test_na_rede_do_docker_a_porta_de_fora_pode_ser_outra(tmp_path):
    programa = Programa(tmp_path / "dados", no_conteiner=True, rede_do_docker=True)
    servidor = Servidor(programa)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    try:
        def pedir(host, metodo="GET", caminho="/api/estado"):
            conexao = http.client.HTTPConnection("127.0.0.1", servidor.server_address[1], timeout=5)
            conexao.request(metodo, caminho, headers={"Host": host, "X-Programa": "1"})
            r = conexao.getresponse()
            return r.status, json.loads(r.read())
        assert pedir("localhost:9000")[0] == 200
        assert pedir("site-qualquer.com:9000")[0] == 403
        assert servidor.server_address[0] == "0.0.0.0"
        assert Servidor(Programa(tmp_path / "outros", no_conteiner=True)).server_address[0] == "127.0.0.1", "na rede do computador, só ele entra"
        assert pedir("localhost:9000")[1]["pode_desligar"] is False
        assert pedir("localhost:9000", "POST", "/api/desligar")[1]["erro"]["codigo"] == "no_conteiner"
    finally:
        servidor.shutdown()
        servidor.server_close()


# A resposta reenviada pelo celular entra uma vez só (critério 8, nas regras)


def test_resposta_com_a_mesma_chave_entra_uma_vez(con):
    _, codigos = prova(con, 2)
    primeira = resolucao.responder(con, codigos[0], "A", 12, chave="chave-do-celular-0001")
    de_novo = resolucao.responder(con, codigos[0], "A", 12, chave="chave-do-celular-0001")
    assert "repetida" not in primeira and de_novo["repetida"] is True
    assert de_novo["resultado"] == primeira["resultado"] and de_novo["data"] == primeira["data"]
    assert con.execute("SELECT count(*) FROM resposta WHERE questao = ?", (codigos[0],)).fetchone()[0] == 1
    # Sem chave, ou com outra, conta como resposta nova (o usuário respondeu de novo).
    resolucao.responder(con, codigos[0], "B", 5)
    resolucao.responder(con, codigos[0], "B", 5, chave="chave-do-celular-0002")
    assert con.execute("SELECT count(*) FROM resposta WHERE questao = ?", (codigos[0],)).fetchone()[0] == 3


def test_chave_invalida_ou_de_outra_questao_e_recusada(con):
    _, codigos = prova(con, 2)
    with pytest.raises(ErroDeUso):
        resolucao.responder(con, codigos[0], "A", chave="curta")
    with pytest.raises(ErroDeUso):
        resolucao.responder(con, codigos[0], "A", chave="com espaço e acento ç")
    resolucao.responder(con, codigos[0], "A", chave="chave-da-primeira-01")
    with pytest.raises(ErroDeUso):
        resolucao.responder(con, codigos[1], "A", chave="chave-da-primeira-01")
    assert respostas.conferir_chave(None) is None


def test_resposta_repetida_no_caderno_e_na_revisao(con):
    from programa.regras import cadernos

    _, codigos = prova(con, 3)
    (caderno,) = cadernos.criar(con, "Caderno inventado", [{"tipo": "codigos", "codigos": codigos}])
    resolucao.responder(con, codigos[0], "A", caderno=caderno, chave="caderno-chave-0001")
    assert resolucao.responder(con, codigos[0], "A", caderno=caderno, chave="caderno-chave-0001")["repetida"] is True
    revisao.iniciar(con, codigos[1:])
    primeira = revisao.responder(con, codigos[1], "A", 9, chave="revisao-chave-0001")
    de_novo = revisao.responder(con, codigos[1], "A", 9, chave="revisao-chave-0001")
    assert "repetida" not in primeira and de_novo["repetida"] is True
    assert de_novo["sessao"] == primeira["sessao"]
    assert con.execute("SELECT count(*) FROM resposta WHERE questao = ?", (codigos[1],)).fetchone()[0] == 1


def test_o_celular_reenvia_e_a_resposta_entra_uma_vez(no_ar, rede):
    with no_ar.banco() as con:
        _, codigos = prova(con, 1)
    celular = Aparelho(rede)
    autorizar(no_ar, celular)
    corpo = {"alternativa": "B", "tempo": 30, "chave": "celular-0123456789ab"}
    situacao, primeira = celular.json("POST", f"/api/resolver/{codigos[0]}", corpo)
    assert situacao == 200
    situacao, de_novo = celular.json("POST", f"/api/resolver/{codigos[0]}", corpo)
    assert situacao == 200 and de_novo["repetida"] is True
    with no_ar.banco() as con:
        assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 1


# Formato 8 e a cópia antes de converter


def test_dados_antigos_ganham_copia_antes_de_converter(tmp_path):
    pasta = banco.preparar(tmp_path / "dados")
    with banco.abrir(pasta) as con:
        prova(con, 2)
        con.execute("DROP TABLE reporte")
        con.execute("DROP TABLE cartao_resposta")
        con.execute("DROP TABLE cartao")
        con.execute("DROP TABLE palpite")
        con.execute("DROP INDEX parte_peca")
        con.execute("ALTER TABLE parte DROP COLUMN peca")
        con.execute("ALTER TABLE prova DROP COLUMN nome_antes_de_juntar")
        con.execute("DROP TABLE aparelho")
        con.execute("DROP INDEX resposta_chave")
        con.execute("ALTER TABLE resposta DROP COLUMN chave")
        con.execute("PRAGMA user_version = 7")
    banco.preparar(pasta)
    copias = sorted((pasta / "antes-de-restaurar").glob(f"antes-do-formato-{banco.formato_atual()}-*.sqlite"))
    assert len(copias) == 1
    with banco.conectar(copias[0]) as velho:
        assert banco.formato_do_banco(velho) == 7
        assert velho.execute("SELECT count(*) FROM questao").fetchone()[0] == 2
    with banco.abrir(pasta) as con:
        assert banco.formato_do_banco(con) == banco.formato_atual()
    # Dados já no formato atual não ganham outra cópia.
    banco.preparar(pasta)
    assert len(list((pasta / "antes-de-restaurar").glob("antes-do-formato-*.sqlite"))) == 1


def test_o_endereco_do_celular_nao_e_o_da_vpn_nem_o_do_docker(tmp_path):
    """Com a VPN ligada, o número mostrado era o do túnel, onde o celular não chega."""
    for nome in ("wg0-vpn", "br-docker", "lo"):
        (tmp_path / nome).mkdir()
    assert aplicacao._das_placas(tmp_path) == []
    (tmp_path / "lo" / "device").mkdir()  # a única placa que todo computador tem, para o teste
    assert aplicacao._das_placas(tmp_path) == ["127.0.0.1"]
