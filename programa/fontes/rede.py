"""Acesso educado aos sites das bancas: um pedido por vez por site, com pausa.

Se o site recusa (401, 403 ou 429), a coleta para: não se insiste nem se contorna o bloqueio.
"""

import http.client
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

AGENTE = "Mozilla/5.0 (compatible; personal-study-archiver/1.0)"
PAUSA = 1.5
LIMITE = 100_000_000


ESPERA_PARA_CONECTAR = 10  # segundos por endereço do site; depois, o próximo endereço
_mudos = set()  # endereços que não aceitaram a conexão: ficam para o fim da fila nas próximas vezes


class Recusado(Exception):
    """O site não quer este acesso. A coleta deve parar."""


def conectar(endereco, timeout=None, source_address=None, *, todos=socket.getaddrinfo, abrir_socket=socket.socket):
    """Como socket.create_connection, mas cada endereço do site (IPv6, IPv4) tem só alguns segundos para
    aceitar a conexão. Há site com IPv6 anunciado que não responde: sem isso, cada arquivo esperaria o
    prazo inteiro (90 s) antes de tentar o IPv4. Depois de conectar, vale o prazo normal."""
    host, porta = endereco
    prazo = timeout if isinstance(timeout, (int, float)) else None
    erro = None
    enderecos = todos(host, porta, 0, socket.SOCK_STREAM)
    for familia, tipo, protocolo, _, destino in sorted(enderecos, key=lambda e: e[4] in _mudos):
        conexao = abrir_socket(familia, tipo, protocolo)
        try:
            conexao.settimeout(min(ESPERA_PARA_CONECTAR, prazo) if prazo else ESPERA_PARA_CONECTAR)
            if source_address:
                conexao.bind(source_address)
            conexao.connect(destino)
            conexao.settimeout(prazo)
            _mudos.discard(destino)
            return conexao
        except OSError as falha:
            erro = falha
            conexao.close()
            _mudos.add(destino)
    raise erro or OSError(f"nenhum endereço para {host}")


class _ConexaoHTTP(http.client.HTTPConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = conectar


class _ConexaoHTTPS(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = conectar


class _HTTP(urllib.request.HTTPHandler):
    def http_open(self, pedido):
        return self.do_open(_ConexaoHTTP, pedido)


class _HTTPS(urllib.request.HTTPSHandler):
    def https_open(self, pedido):
        return self.do_open(_ConexaoHTTPS, pedido, context=self._context)


def _abrir(pedido, timeout):
    """urlopen com a conexão acima (o certificado do site é conferido, como no urlopen)."""
    return urllib.request.build_opener(_HTTP(), _HTTPS(context=ssl.create_default_context())).open(pedido, timeout=timeout)


_ultimo = {}
_trava = threading.Lock()


def baixar(endereco, pausa=PAUSA, tentativas=3, abrir=_abrir, dados=None):
    """Os bytes do endereço. Com `dados` (um dicionário), envia um formulário (POST), como o navegador faz
    ao trocar de aba ou de página numa lista feita em ASP.NET: as mesmas regras de pausa e de recusa."""
    endereco = urllib.parse.quote(endereco, safe=":/?&=%#+,;@()!$'*~")
    site = urllib.parse.urlsplit(endereco).netloc
    erro = None
    for vez in range(tentativas):
        with _trava:
            hora = max(time.monotonic(), _ultimo.get(site, 0) + pausa)
            _ultimo[site] = hora
        time.sleep(max(0, hora - time.monotonic()))
        try:
            if dados is None:
                pedido = urllib.request.Request(endereco, headers={"User-Agent": AGENTE})
            else:
                pedido = urllib.request.Request(endereco, data=urllib.parse.urlencode(dados).encode(),
                                                headers={"User-Agent": AGENTE, "Content-Type": "application/x-www-form-urlencoded"})  # fmt: skip
            with abrir(pedido, timeout=90) as resposta:
                corpo = resposta.read(LIMITE + 1)
            if len(corpo) > LIMITE:
                raise ValueError(f"arquivo grande demais: {endereco}")
            return corpo
        except urllib.error.HTTPError as falha:
            if falha.code in (401, 403, 429):
                raise Recusado(f"{falha.code} em {endereco}") from falha
            if falha.code == 404:
                raise
            erro = falha
        except (urllib.error.URLError, TimeoutError, ConnectionError) as falha:
            erro = falha
        time.sleep(5 * (vez + 1))
    raise erro
