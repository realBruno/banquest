"""Aparelhos autorizados a usar o programa pela rede de casa (regras-gerais.md, "Uso pelo celular").

O acesso pela rede começa desligado. Ligado, um aparelho novo pede acesso: a tela dele mostra um código
curto, e o usuário digita esse código no computador para autorizar. O aparelho recebe então uma ficha
longa e secreta, guardada nele (num cookie). Aqui fica só o resumo (sha256) da ficha: quem lê os dados
não consegue se passar pelo aparelho. Remover o aparelho da lista apaga o resumo, e a ficha deixa de
valer na hora.

Os pedidos vivem só na memória do programa: duram 10 minutos e somem ao fechar.
"""

import hashlib
import re
import secrets
import threading
import time

from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso
from programa.regras.tempo import carimbo

# PROVISORIO: ver DUVIDAS #48 (código de 6 números, 10 minutos, 5 tentativas, nome tirado do navegador)
DURACAO_DO_PEDIDO = 10 * 60
MAXIMO_DE_PEDIDOS = 5
TENTATIVAS = 5
DIGITOS = 6


def resumo(ficha):
    return hashlib.sha256(ficha.encode("utf-8")).hexdigest()


def nome_do_aparelho(navegador):
    """Nome legível a partir do User-Agent: sistema e navegador. Só para o usuário reconhecer o aparelho."""
    ua = navegador or ""
    sistema = next((nome for marca, nome in (
        ("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows"),
        ("Macintosh", "Mac"), ("CrOS", "Chromebook"), ("Linux", "Linux"),
    ) if marca in ua), "Aparelho")
    leitor = next((nome for marca, nome in (
        ("SamsungBrowser", "Samsung Internet"), ("Firefox", "Firefox"), ("FxiOS", "Firefox"), ("EdgA", "Edge"),
        ("Edg", "Edge"), ("CriOS", "Chrome"), ("Chrome", "Chrome"), ("Safari", "Safari"),
    ) if marca in ua), "navegador")
    return f"{sistema} · {leitor}"


# Aparelhos autorizados (nos dados)


def autorizar(con, nome):
    """Grava o aparelho e devolve a ficha que fica com ele. A ficha não é guardada aqui."""
    ficha = secrets.token_urlsafe(32)
    with gravacao(con):
        con.execute("INSERT INTO aparelho (nome, ficha, autorizado_em) VALUES (?, ?, ?)", (nome[:80], resumo(ficha), carimbo()))
    return ficha


def conferir(con, ficha):
    """O aparelho dono da ficha, ou None. Anota quando foi visto (no máximo uma vez por minuto)."""
    if not ficha or not isinstance(ficha, str) or len(ficha) > 200:
        return None
    a = con.execute("SELECT * FROM aparelho WHERE ficha = ?", (resumo(ficha),)).fetchone()
    if not a:
        return None
    agora = carimbo()
    if (a["visto_em"] or "")[:16] != agora[:16]:
        with gravacao(con):
            con.execute("UPDATE aparelho SET visto_em = ? WHERE id = ?", (agora, a["id"]))
    return a


def listar(con):
    return [{"id": r["id"], "nome": r["nome"], "autorizado_em": r["autorizado_em"], "visto_em": r["visto_em"]}
            for r in con.execute("SELECT * FROM aparelho ORDER BY autorizado_em DESC, id DESC")]


def remover(con, aparelho):
    with gravacao(con):
        apagados = con.execute("DELETE FROM aparelho WHERE id = ?", (aparelho,)).rowcount
    if not apagados:
        raise ErroDeUso("Este aparelho já não está na lista.", codigo="nao_encontrado")


# Pedidos de acesso (na memória)


class Pedidos:
    """Pedidos à espera do código digitado no computador."""

    def __init__(self, relogio=time.monotonic):
        self._relogio = relogio
        self._trava = threading.Lock()
        self._lista = {}  # segredo -> pedido
        self._proximo = 0

    def _limpar(self):
        agora = self._relogio()
        for segredo, p in list(self._lista.items()):
            if agora - p["criado"] > DURACAO_DO_PEDIDO:
                del self._lista[segredo]

    def novo(self, nome):
        """Pedido novo. Devolve o segredo (fica no aparelho que pediu) e o código que a tela dele mostra."""
        with self._trava:
            self._limpar()
            esperando = [p for p in self._lista.values() if p["situacao"] == "esperando"]
            if len(esperando) >= MAXIMO_DE_PEDIDOS:
                raise ErroDeUso("Há pedidos demais esperando.", fazer="Espere alguns minutos e tente de novo.", codigo="pedidos_demais")
            usados = {p["codigo"] for p in esperando}
            codigo = next(c for c in iter(lambda: f"{secrets.randbelow(10 ** DIGITOS):0{DIGITOS}d}", None) if c not in usados)
            self._proximo += 1
            segredo = secrets.token_urlsafe(24)
            self._lista[segredo] = {"id": self._proximo, "nome": nome[:80], "codigo": codigo, "criado": self._relogio(),
                                    "situacao": "esperando", "tentativas": 0, "ficha": None}
            return segredo, codigo

    def situacao(self, segredo):
        """Para o aparelho que pediu. Autorizado, devolve a ficha uma única vez, e o pedido sai."""
        with self._trava:
            self._limpar()
            p = self._lista.get(segredo or "")
            if not p:
                return {"situacao": "expirado"}
            if p["situacao"] == "autorizado":
                del self._lista[segredo]
                return {"situacao": "autorizado", "ficha": p["ficha"]}
            if p["situacao"] == "recusado":
                del self._lista[segredo]
            return {"situacao": p["situacao"], "codigo": p["codigo"]}

    def esperando(self):
        """Para o computador: os pedidos à espera, sem o código (ele é lido na tela do aparelho)."""
        with self._trava:
            self._limpar()
            agora = self._relogio()
            return [{"id": p["id"], "nome": p["nome"], "ha": round(agora - p["criado"])}
                    for p in sorted(self._lista.values(), key=lambda p: p["id"]) if p["situacao"] == "esperando"]

    def _achar(self, pedido):
        for segredo, p in self._lista.items():
            if p["id"] == pedido and p["situacao"] == "esperando":
                return segredo, p
        raise ErroDeUso("Este pedido não está mais esperando.", fazer="Peça acesso de novo no aparelho.", codigo="pedido_vencido")

    def confirmar(self, con, pedido, codigo):
        """O usuário digitou no computador o código que o aparelho mostra. Certo, autoriza."""
        digitado = re.sub(r"\D", "", str(codigo or ""))
        with self._trava:
            self._limpar()
            _, p = self._achar(pedido)
            if not secrets.compare_digest(digitado, p["codigo"]):
                p["tentativas"] += 1
                if p["tentativas"] >= TENTATIVAS:
                    p["situacao"] = "recusado"
                    raise ErroDeUso("O código errou vezes demais, e o pedido foi recusado.",
                                    fazer="Peça acesso de novo no aparelho.", codigo="codigo_recusado")
                raise ErroDeUso("O código não confere.", fazer="Digite os números que aparecem na tela do aparelho.",
                                codigo="codigo_errado", campos=["codigo"])
            p["ficha"] = autorizar(con, p["nome"])
            p["situacao"] = "autorizado"
            p["criado"] = self._relogio()  # o aparelho tem mais 10 minutos para buscar a ficha
            return {"nome": p["nome"]}

    def recusar(self, pedido):
        with self._trava:
            _, p = self._achar(pedido)
            p["situacao"] = "recusado"
