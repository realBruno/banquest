"""Servidores do programa.

O principal atende só este computador, em 127.0.0.1. Pedidos de outro aparelho ficam sem resposta, e
pedidos vindos de páginas da internet abertas no mesmo computador são recusados.

O da rede de casa (etapa 7) só existe com o acesso pelo celular ligado nas preferências. Ele atende numa
porta fixa, e só aparelhos autorizados veem alguma coisa: os outros recebem apenas a página do pedido de
acesso (regras-gerais.md, "Uso pelo celular").
"""

import fcntl
import ipaddress
import json
import mimetypes
import os
import re
import socket
import struct
import threading
import traceback
from contextlib import closing, contextmanager
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from programa import produto
from programa.regras import aparelhos, banco, preferencias, simulados
from programa.regras.erros import ErroDeUso
from programa.regras.tempo import carimbo
from programa.servidor.tarefas import Tarefas

TELAS = Path(__file__).resolve().parent.parent / "telas"
LIMITE_DO_PEDIDO = 200 * 1024 * 1024

_ROTAS = []

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/svg+xml", ".svg")

_SEGURANCA = (
    "default-src 'self'; img-src 'self' blob: data:; style-src 'self'; script-src 'self';"
    " object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
)


def rota(metodo, modelo):
    """Registra uma função para um endereço, como '/api/provas/{id}'."""
    expressao = re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", modelo) + "$")

    def registrar(funcao):
        _ROTAS.append((metodo, expressao, funcao))
        return funcao

    return registrar


def so_no_computador(funcao):
    """Endereço que o celular não usa: mexe em pastas do computador, na cópia de segurança ou nos aparelhos.
    PROVISORIO: ver DUVIDAS #50"""
    funcao.so_no_computador = True
    return funcao


# O que um aparelho sem acesso pode abrir: a página do pedido e o que ela usa.
_DO_PEDIDO = {"/acesso.js": "acesso.js", "/estilo.css": "estilo.css", "/icone.svg": "icone.svg"}
_UM_ANO = 365 * 24 * 3600


class Arquivo:
    """Resposta que é um arquivo do disco."""

    def __init__(self, caminho, nome=None, guardar=False):
        self.caminho = Path(caminho)
        self.nome = nome
        self.guardar = guardar


class Conteudo:
    """Resposta que é um arquivo montado na hora: para baixar, ou para mostrar na tela (`baixar=False`)."""

    def __init__(self, conteudo, nome, baixar=True):
        self.conteudo = conteudo
        self.nome = nome
        self.baixar = baixar


class Pedido:
    def __init__(self, programa, con, partes, consulta, corpo, cabecalhos, aparelho=None):
        self.programa = programa
        self.aparelho = aparelho  # o aparelho da rede de casa que fez o pedido; None no computador
        self.da_rede = aparelho is not None
        self.con = con
        self.pasta = programa.pasta
        self._partes = partes
        self._consulta = consulta
        self.corpo = corpo
        self.cabecalhos = cabecalhos

    def numero(self, nome):
        """Número que veio no endereço."""
        valor = self._partes[nome]
        if not valor.isdigit():
            raise ErroDeUso("O endereço não é válido.", codigo="endereco")
        return int(valor)

    def texto(self, nome):
        return unquote(self._partes[nome])

    def consulta(self, nome, padrao=""):
        return self._consulta.get(nome, [padrao])[0]

    def consulta_numero(self, nome, padrao=None):
        valor = self.consulta(nome, "")
        return int(valor) if re.fullmatch(r"-?\d+", valor) else padrao

    @property
    def json(self):
        try:
            dados = json.loads(self.corpo or b"{}")
        except ValueError:
            dados = None
        if not isinstance(dados, dict):
            raise ErroDeUso("O pedido chegou incompleto.", fazer="Tente de novo.", codigo="pedido")
        return dados

    def nome_do_arquivo(self):
        return Path(unquote(self.cabecalhos.get("X-Nome", "arquivo"))).name


class Programa:
    """O que vive enquanto o programa está aberto."""

    def __init__(self, pasta, de_teste=False, no_conteiner=False, rede_do_docker=False):
        self.pasta, com_defeito = banco.preparar_ou_recomecar(pasta)
        # Um simulado que estava correndo quando o programa fechou fica interrompido: o tempo parou
        # no último sinal da tela (simulado-com-tempo.md, critério 4).
        with closing(banco.abrir(self.pasta)) as con:
            simulados.interromper_todas(con)
        self.de_teste = de_teste  # aberto com --dados: as telas avisam que não são os dados reais
        self.tarefas = Tarefas(self.registrar_erro)
        self.no_conteiner = no_conteiner  # no Docker, quem liga e desliga é ele
        self.rede_do_docker = rede_do_docker  # o contêiner tem a própria rede, e o Docker entrega a porta a este computador
        self.desligamento = threading.Event()  # acionado em Preferências, Desligar o programa
        self.arvore_desfazer = []
        self.avisos = []
        self.restauracao = None  # comparação pronta, à espera da confirmação
        self.exportacao = None  # última planilha gerada: (arquivo, nome)
        if com_defeito:
            self.avisos.append(
                "Os dados estavam danificados e não abriram. O arquivo foi guardado em"
                f" {com_defeito}, e o programa começou vazio. Para voltar ao que você tinha,"
                " restaure a última cópia em Preferências, Cópia de segurança."
            )
        self._fila = threading.Condition()
        self._pedidos = 0
        self._parado = False
        self.trava_arquivos = threading.RLock()
        self.pedidos_de_acesso = aparelhos.Pedidos()
        self.rede = None  # o servidor da rede de casa, quando o acesso pelo celular está ligado
        self._trava_da_rede = threading.Lock()

    def abrir_rede_se_ligada(self):
        """Ao abrir o programa: o acesso pelo celular volta como estava. Porta ocupada vira aviso."""
        with closing(banco.abrir(self.pasta)) as con:
            ligado = preferencias.ler(con, "celular.ligado")
            porta = preferencias.ler(con, "celular.porta")
        if not ligado:
            return
        try:
            self.ligar_rede(porta)
        except ErroDeUso as erro:
            self.avisos.append(f"{erro.houve} {erro.fazer} O acesso pelo celular está em Preferências, Celular.")

    # Rede de casa

    def ligar_rede(self, porta):
        """Abre a porta fixa para a rede de casa. Já aberta na mesma porta, não faz nada."""
        with self._trava_da_rede:
            if self.rede and self.rede.server_address[1] == porta:
                return
            self._fechar_rede()
            try:
                self.rede = Servidor(self, porta, da_rede=True)
            except OSError as erro:
                raise ErroDeUso(
                    f"Não foi possível abrir a porta {porta} para o celular.",
                    preservado="O acesso pelo celular continua desligado.",
                    fazer="Outro programa pode estar usando essa porta. Feche-o, ou reinicie o computador, e tente de novo.",
                    codigo="porta_ocupada",
                ) from erro
            threading.Thread(target=self.rede.serve_forever, daemon=True, name="rede-de-casa").start()

    def desligar_rede(self):
        with self._trava_da_rede:
            self._fechar_rede()

    def _fechar_rede(self):
        if self.rede:
            rede, self.rede = self.rede, None
            rede.shutdown()
            rede.server_close()

    def registrar_erro(self, detalhe):
        try:
            with open(self.pasta / "registro.log", "a", encoding="utf-8") as saida:
                saida.write(f"{carimbo()}\n{detalhe}\n")
        except OSError:
            pass

    @contextmanager
    def conexao(self):
        """Dados abertos para um pedido. Durante a restauração, ninguém entra."""
        with self._fila:
            if self._parado:
                raise ErroDeUso(
                    "O programa está restaurando uma cópia.",
                    fazer="Espere terminar.",
                    codigo="restaurando",
                )
            self._pedidos += 1
        try:
            con = banco.abrir(self.pasta)
            try:
                yield con
            finally:
                con.close()
        finally:
            with self._fila:
                self._pedidos -= 1
                self._fila.notify_all()

    @contextmanager
    def exclusivo(self):
        """Espera os pedidos em andamento e impede novos, para trocar os dados."""
        with self._fila:
            self._parado = True
            self._fila.wait_for(lambda: self._pedidos == 0, timeout=60)
            if self._pedidos:
                self._parado = False
                raise ErroDeUso(
                    "Outro trabalho está usando os dados.", fazer="Espere terminar e tente de novo."
                )
        try:
            yield
        finally:
            with self._fila:
                self._parado = False
                self._fila.notify_all()


class _Atendente(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Local"
    sys_version = ""

    @property
    def programa(self):
        return self.server.programa

    def log_message(self, *args):
        pass

    def do_GET(self):
        self._atender("GET")

    def do_POST(self):
        self._atender("POST")

    def do_PUT(self):
        self._atender("PUT")

    def do_DELETE(self):
        self._atender("DELETE")

    def _permitido(self, metodo):
        porta = self.server.server_address[1]
        if self.server.da_rede:
            # Pela rede, o endereço é o número do computador na rede de casa (ou nome.local). Um nome
            # qualquer seria sinal de outra página tentando usar o programa (DNS rebinding).
            host = self.headers.get("Host") or ""
            nome, _, porta_pedida = host.rpartition(":")
            if porta_pedida != str(porta) or not _nome_da_rede(nome):
                return False
            enderecos = {host}
        else:
            enderecos = {f"127.0.0.1:{porta}", f"localhost:{porta}"}
            if self.programa.rede_do_docker:  # a porta de fora pode ser outra: quem escolhe é o compose.portas.yaml
                enderecos = {e for e in (self.headers.get("Host") or "",) if re.fullmatch(r"(?:127\.0\.0\.1|localhost)(?::\d+)?", e)}
            if self.headers.get("Host") not in enderecos:
                return False
        origem = self.headers.get("Origin")
        if origem and origem not in {f"http://{e}" for e in enderecos}:
            return False
        return metodo == "GET" or self.headers.get("X-Programa") == "1"

    def _cookie(self, nome):
        try:
            biscoito = SimpleCookie(self.headers.get("Cookie") or "")
        except CookieError:
            return None
        return biscoito[nome].value if nome in biscoito else None

    def _aparelho(self):
        """O aparelho autorizado que fez o pedido pela rede, ou None."""
        ficha = self._cookie("aparelho")
        if not ficha:
            return None
        try:
            with self.programa.conexao() as con:
                a = aparelhos.conferir(con, ficha)
        except ErroDeUso:
            return None
        return dict(a) if a else None

    def _pedido_de_acesso(self, metodo, caminho):
        """O que um aparelho sem acesso pode fazer: ver a página do pedido, pedir e acompanhar."""
        if metodo == "GET" and caminho in ("", "/"):
            return self._pagina_do_pedido()
        if metodo == "GET" and caminho in _DO_PEDIDO:
            return self._responder(Arquivo(TELAS / _DO_PEDIDO[caminho]))
        if metodo == "POST" and caminho == "/acesso/pedido":
            nome = aparelhos.nome_do_aparelho(self.headers.get("User-Agent"))
            segredo, codigo = self.programa.pedidos_de_acesso.novo(nome)
            self._biscoitos.append(f"pedido={segredo}; Path=/acesso; Max-Age=900; HttpOnly; SameSite=Strict")
            return self._responder({"codigo": codigo, "nome": nome})
        if metodo == "GET" and caminho == "/acesso/situacao":
            r = self.programa.pedidos_de_acesso.situacao(self._cookie("pedido"))
            ficha = r.pop("ficha", None)
            if ficha:
                self._biscoitos.append(f"aparelho={ficha}; Path=/; Max-Age={10 * _UM_ANO}; HttpOnly; SameSite=Strict")
                self._biscoitos.append("pedido=; Path=/acesso; Max-Age=0; HttpOnly; SameSite=Strict")
            return self._responder(r)
        return self._erro(401, ErroDeUso(
            "Este aparelho não tem acesso ao programa.",
            preservado="Nenhum dado foi mostrado.",
            fazer="Abra o endereço do programa neste aparelho e peça acesso. A autorização é dada no computador.",
            codigo="sem_acesso",
        ))

    def _pagina_do_pedido(self):
        pagina = (TELAS / "acesso.html").read_text(encoding="utf-8").replace("{{NOME}}", produto.NOME)
        self._enviar(200, "text/html; charset=utf-8", pagina.encode("utf-8"))

    def _atender(self, metodo):
        corpo = b""
        tamanho = int(self.headers.get("Content-Length") or 0)
        if tamanho > LIMITE_DO_PEDIDO:
            self.close_connection = True
            return self._erro(
                413,
                ErroDeUso("O arquivo passa de 200 MB.", fazer="Escolha um arquivo menor.", codigo="tamanho"),
            )
        if tamanho:
            corpo = self.rfile.read(tamanho)
        self._biscoitos = []
        if not self._permitido(metodo):
            return self._erro(403, ErroDeUso("Pedido recusado.", codigo="recusado"))
        endereco = urlsplit(self.path)
        try:
            self._da_rede = None
            if self.server.da_rede:
                self._da_rede = self._aparelho()
                if not self._da_rede or endereco.path.startswith("/acesso/"):
                    return self._pedido_de_acesso(metodo, endereco.path)
            if endereco.path.startswith(("/api/", "/arquivos/")):
                return self._api(metodo, endereco, corpo)
            if metodo == "GET":
                return self._tela(endereco.path)
            self._erro(404, ErroDeUso("Endereço desconhecido.", codigo="endereco"))
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except ErroDeUso as erro:
            situacao = {"nao_encontrado": 404, "restaurando": 503}.get(erro.codigo, 422)
            self._erro(situacao, erro)
        except Exception:
            self.programa.registrar_erro(f"{metodo} {endereco.path}\n{traceback.format_exc()}")
            self._erro(
                500,
                ErroDeUso(
                    "O programa encontrou um erro inesperado.",
                    preservado="O que já estava gravado continua gravado.",
                    fazer="Tente de novo. Se repetir, o detalhe está em registro.log, na pasta dos dados.",
                    codigo="inesperado",
                ),
            )

    def _api(self, metodo, endereco, corpo):
        for metodo_da_rota, expressao, funcao in _ROTAS:
            encontrado = expressao.match(endereco.path) if metodo == metodo_da_rota else None
            if not encontrado:
                continue
            consulta = parse_qs(endereco.query)
            if self._da_rede and getattr(funcao, "so_no_computador", False):
                raise ErroDeUso("Isto só pode ser feito no computador.", fazer="Abra o programa no computador.",
                                codigo="so_no_computador")
            if getattr(funcao, "sem_dados", False):
                pedido = Pedido(self.programa, None, encontrado.groupdict(), consulta, corpo, self.headers, self._da_rede)
                return self._responder(funcao(pedido))
            with self.programa.conexao() as con:
                pedido = Pedido(self.programa, con, encontrado.groupdict(), consulta, corpo, self.headers, self._da_rede)
                resposta = funcao(pedido)
            return self._responder(resposta)
        self._erro(404, ErroDeUso("Endereço desconhecido.", codigo="endereco"))

    def _tela(self, caminho):
        if caminho in ("", "/"):
            return self._inicio()
        arquivo = (TELAS / unquote(caminho).lstrip("/")).resolve()
        if not arquivo.is_relative_to(TELAS) or not arquivo.is_file():
            return self._erro(404, ErroDeUso("Endereço desconhecido.", codigo="endereco"))
        self._responder(Arquivo(arquivo))

    def _inicio(self):
        """A página já sai com o tema e a letra escolhidos, para não piscar ao abrir."""
        pagina = (TELAS / "index.html").read_text(encoding="utf-8")
        try:
            with self.programa.conexao() as con:
                prefere = preferencias.ler(con)
        except ErroDeUso:
            prefere = preferencias.PADRAO
        for marca, valor in {
            "NOME": produto.NOME,
            "TITULO": f"{produto.NOME} (dados de teste)" if self.programa.de_teste else produto.NOME,
            "SEM_SELO": "" if self.programa.de_teste else " hidden",
            "DESCRICAO": produto.DESCRICAO,
            "TEMA": prefere["tema"],
            "ONDE": "rede" if self._da_rede else "computador",
            "LETRA": str(prefere["letra"]),
            "ESPACAMENTO": prefere["espacamento"],
        }.items():
            pagina = pagina.replace("{{" + marca + "}}", valor)
        self._enviar(200, "text/html; charset=utf-8", pagina.encode("utf-8"))

    def _responder(self, resposta):
        if isinstance(resposta, Arquivo):
            if not resposta.caminho.is_file():
                return self._erro(
                    404,
                    ErroDeUso(
                        "Este arquivo não está no computador.",
                        preservado="As questões continuam gravadas.",
                        fazer="Se a cópia foi feita sem os arquivos originais, ele não veio junto.",
                        codigo="arquivo_ausente",
                    ),
                )
            return self._enviar_arquivo(resposta)
        if isinstance(resposta, Conteudo):
            tipo = mimetypes.guess_type(resposta.nome)[0] or "application/octet-stream"
            self._cabecalhos(200, tipo, len(resposta.conteudo))
            if resposta.baixar:
                self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(resposta.nome)}")
            self.end_headers()
            self.wfile.write(resposta.conteudo)
            return
        conteudo = json.dumps(resposta if resposta is not None else {}, ensure_ascii=False).encode("utf-8")
        self._enviar(200, "application/json; charset=utf-8", conteudo)

    def _erro(self, situacao, erro):
        conteudo = json.dumps({"erro": erro.como_dict()}, ensure_ascii=False).encode("utf-8")
        self._enviar(situacao, "application/json; charset=utf-8", conteudo)

    def _cabecalhos(self, situacao, tipo, tamanho, guardar=False):
        self.send_response(situacao)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(tamanho))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", _SEGURANCA)
        self.send_header("Cache-Control", "private, max-age=31536000, immutable" if guardar else "no-store")
        for biscoito in getattr(self, "_biscoitos", []):
            self.send_header("Set-Cookie", biscoito)

    def _enviar(self, situacao, tipo, conteudo):
        self._cabecalhos(situacao, tipo, len(conteudo))
        self.end_headers()
        self.wfile.write(conteudo)

    def _enviar_arquivo(self, resposta):
        tipo = mimetypes.guess_type(resposta.nome or resposta.caminho.name)[0] or "application/octet-stream"
        if tipo.startswith("text/"):
            tipo += "; charset=utf-8"
        with open(resposta.caminho, "rb") as entrada:
            self._cabecalhos(200, tipo, resposta.caminho.stat().st_size, resposta.guardar)
            if resposta.nome:
                self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(resposta.nome)}")
            self.end_headers()
            while bloco := entrada.read(1 << 20):
                self.wfile.write(bloco)


def _nome_da_rede(nome):
    """Nome aceito no endereço pela rede: um número IPv4 da rede local ou deste computador, ou nome.local."""
    if nome.endswith(".local"):
        return True
    try:
        ip = ipaddress.IPv4Address(nome)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local


def _das_placas(raiz=Path("/sys/class/net")):
    """O número de cada placa de rede de verdade. Os túneis de VPN e as redes do Docker ficam de fora: neles, o
    celular não chega."""
    achados = []
    for placa in sorted(raiz.iterdir()) if raiz.is_dir() else ():
        if not (placa / "device").exists():
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                pedido = struct.pack("256s", placa.name.encode()[:15])
                achados.append(socket.inet_ntoa(fcntl.ioctl(s.fileno(), 0x8915, pedido)[20:24]))  # SIOCGIFADDR
        except OSError:  # placa sem cabo ou sem rede
            continue
    return achados


def enderecos_na_rede():
    """Os números deste computador na rede de casa (IPv4, sem o 127.0.0.1). Nada vai para a internet: o
    "conectar" de um soquete UDP só escolhe a placa de rede, sem mandar pacote."""
    if "BANQUEST_NA_REDE" in os.environ:  # com a rede separada do Docker, o número que o programa vê é o do contêiner, que não serve ao celular
        return [ip for ip in re.split(r"[\s,]+", os.environ["BANQUEST_NA_REDE"]) if ip]
    achados = _das_placas()
    if achados:
        return achados
    for destino in ("10.255.255.255", "192.168.255.255", "172.31.255.255"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((destino, 1))
                achados.append(s.getsockname()[0])
        except OSError:
            continue
    try:
        achados += [i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    vistos = []
    for ip in achados:
        if ip not in vistos and not ip.startswith("127.") and ipaddress.IPv4Address(ip).is_private:
            vistos.append(ip)
    return vistos


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    ENDERECO = "127.0.0.1"
    ENDERECO_DA_REDE = "0.0.0.0"  # todas as placas: a rede de casa, por cabo ou sem fio

    def __init__(self, programa, porta=0, da_rede=False):
        from programa.servidor import rotas  # noqa: F401  (registra os endereços)

        self.programa = programa
        self.da_rede = da_rede
        # Com a rede separada, o 127.0.0.1 é só do contêiner. O compose.portas.yaml entrega a porta apenas a este computador.
        super().__init__((self.ENDERECO_DA_REDE if da_rede or programa.rede_do_docker else self.ENDERECO, porta), _Atendente)

    @property
    def endereco(self):
        return f"http://localhost:{self.server_address[1]}/"

    def handle_error(self, request, client_address):
        self.programa.registrar_erro(traceback.format_exc())
