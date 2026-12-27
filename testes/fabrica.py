"""Questões inventadas para os testes. Nada aqui vem de prova real."""

import struct
import zlib

from programa.regras import provas, questoes, referencias
from programa.regras.banco import gravacao

CORES = ["azul", "verde", "amarelo", "vermelho", "branco"]

DADOS = {
    "orgao": "Prefeitura de Vila Inventada",
    "cargo": "Analista de Nuvens",
    "banca": "Banca Fictícia",
    "ano": 2025,
    "nome": "Prova objetiva de Analista",
}


def dados(**mudancas):
    return {**DADOS, **mudancas}


def questao(n, tipo="multipla", **mudancas):
    q = {
        "numero": n,
        "parte": "",
        "tipo": tipo,
        "enunciado": f"Na cidade inventada número {n}, qual é a cor da bandeira hasteada na praça?",
        "alternativas": [{"texto": f"A bandeira {n} é de cor {c}."} for c in CORES] if tipo == "multipla" else [],
        "resposta": {"multipla": CORES and "ABCDE"[n % 5], "certo_errado": "CE"[n % 2], "discursiva": None}[tipo],
    }
    q.update(mudancas)
    return questoes.normalizar(q)


def prova(con, quantas=5, lista=None, no=None, **mudancas):
    """Prova gravada direto nas regras. Devolve o número dela e os códigos das questões."""
    with gravacao(con):
        numero = provas.criar(con, dados(**mudancas), "definitivo")
        codigos = []
        for ordem, q in enumerate(lista or [questao(n) for n in range(1, quantas + 1)], 1):
            codigo = questoes.criar(con, q, "prova", no=no)
            ligar(con, numero, codigo, q["numero"], ordem, q["parte"])
            codigos.append(codigo)
        referencias.refazer_da_prova(con, numero)
    return numero, codigos


def ligar(con, prova, codigo, numero, ordem=None, parte=""):
    con.execute(
        "INSERT INTO questao_prova (prova, questao, parte, numero, ordem) VALUES (?, ?, ?, ?, ?)",
        (prova, codigo, questoes.parte_com_nome(con, prova, parte), numero, ordem or numero),
    )


def imagem_png(largura=2, altura=2, cor=(30, 60, 160)):
    """PNG pequeno, montado aqui mesmo."""

    def bloco(tipo, conteudo):
        corpo = tipo + conteudo
        return struct.pack(">I", len(conteudo)) + corpo + struct.pack(">I", zlib.crc32(corpo))

    linhas = b"".join(b"\x00" + bytes(cor) * largura for _ in range(altura))
    return (
        b"\x89PNG\r\n\x1a\n"
        + bloco(b"IHDR", struct.pack(">IIBBBBB", largura, altura, 8, 2, 0, 0, 0))
        + bloco(b"IDAT", zlib.compress(linhas))
        + bloco(b"IEND", b"")
    )
