"""Imagens e arquivos originais, guardados pelo conteúdo.

O nome de cada arquivo é a impressão digital do conteúdo. Um arquivo nunca muda
depois de gravado, e o mesmo arquivo enviado duas vezes ocupa um lugar só.
"""

import hashlib
import json
import os
import re
from pathlib import Path

from programa.regras.erros import ErroDeUso

NOME_VALIDO = re.compile(r"^[0-9a-f]{64}\.[a-z0-9]{1,5}$")
LIMITE_IMAGEM = 20 * 1024 * 1024

_IMAGENS = (
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
)


def extensao_de_imagem(conteudo):
    for inicio, extensao in _IMAGENS:
        if conteudo.startswith(inicio):
            return extensao
    if conteudo[:4] == b"RIFF" and conteudo[8:12] == b"WEBP":
        return "webp"
    return None


def caminho(pasta, nome):
    if not NOME_VALIDO.match(nome or ""):
        raise ErroDeUso("O nome do arquivo não é válido.", codigo="arquivo")
    return Path(pasta) / "arquivos" / nome[:2] / nome


def guardar(pasta, conteudo, extensao):
    """Grava o arquivo e só então devolve o nome. Uma queda no meio não deixa sobra."""
    extensao = re.sub(r"[^a-z0-9]", "", extensao.lower())[:5] or "bin"
    nome = f"{hashlib.sha256(conteudo).hexdigest()}.{extensao}"
    destino = caminho(pasta, nome)
    if destino.exists() and destino.stat().st_size == len(conteudo):
        return nome
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(f".parcial{os.getpid()}")
    try:
        with open(parcial, "wb") as saida:
            saida.write(conteudo)
            saida.flush()
            os.fsync(saida.fileno())
        os.replace(parcial, destino)
    finally:
        parcial.unlink(missing_ok=True)
    return nome


def guardar_imagem(pasta, conteudo):
    extensao = extensao_de_imagem(conteudo)
    if not extensao:
        raise ErroDeUso(
            "Este arquivo não é uma imagem que o programa abre.",
            preservado="A questão continua como estava.",
            fazer="Escolha um arquivo PNG, JPG, GIF ou WEBP.",
            codigo="imagem",
        )
    if len(conteudo) > LIMITE_IMAGEM:
        raise ErroDeUso(
            "A imagem passa de 20 MB.",
            preservado="A questão continua como estava.",
            fazer="Diminua a imagem e escolha de novo.",
            codigo="imagem",
        )
    return guardar(pasta, conteudo, extensao)


def escolhidos_na_importacao(con):
    """Os PDFs escolhidos nos rascunhos de importação. Uma cópia de antes do formato 4 não os tem."""
    if "arquivos" not in {r[1] for r in con.execute("PRAGMA table_info(importacao)")}:
        return set()
    return {a["arquivo"] for (escolhidos,) in con.execute("SELECT arquivos FROM importacao") for a in json.loads(escolhidos)}


def em_uso(con):
    """Nomes de todos os arquivos que algum dado ainda usa."""
    nomes = {r[0] for r in con.execute("SELECT DISTINCT arquivo FROM imagem")}
    nomes |= {r[0] for r in con.execute("SELECT DISTINCT arquivo FROM prova_arquivo")}
    for (original,) in con.execute("SELECT original FROM importacao WHERE original IS NOT NULL"):
        nomes.add(json.loads(original)["arquivo"])
    nomes |= escolhidos_na_importacao(con)
    # Os PDFs do lote de importação ainda não lidos (lote.py).
    lote = con.execute("SELECT valor FROM preferencia WHERE chave = 'lote.importacao'").fetchone()
    if lote:
        nomes |= {a["arquivo"] for a in json.loads(lote[0]).get("arquivos", []) if a.get("arquivo")}
    for (imagens,) in con.execute("SELECT imagens FROM importacao_texto"):
        nomes |= {i["arquivo"] for i in json.loads(imagens)}
    for dados, in con.execute("SELECT dados FROM importacao_questao"):
        q = json.loads(dados)
        nomes |= {i["arquivo"] for i in q.get("imagens", [])}
        for a in q.get("alternativas", []):
            nomes |= {i["arquivo"] for i in a.get("imagens", [])}
    for (desfazer,) in con.execute("SELECT desfazer FROM importacao WHERE desfazer IS NOT NULL"):
        nomes |= set(re.findall(r"[0-9a-f]{64}\.[a-z0-9]{1,5}", desfazer))
    return nomes


def limpar_sobras(pasta, con):
    """Apaga arquivos que nenhum dado usa. Só roda ao abrir o programa."""
    apagados = 0
    # Com dados danificados guardados à parte, as imagens deles ainda podem ser precisas.
    if not any((Path(pasta) / "antes-de-restaurar").glob("dados-com-defeito-*")):
        usados = em_uso(con)
        # scandir não pergunta nada ao disco sobre cada arquivo: num HD, com milhares de imagens, isso poupa muitos segundos.
        raiz = Path(pasta) / "arquivos"
        for grupo in os.scandir(raiz) if raiz.is_dir() else ():
            for arquivo in os.scandir(grupo.path) if grupo.is_dir() else ():
                if arquivo.name not in usados and arquivo.is_file():
                    Path(arquivo.path).unlink(missing_ok=True)
                    apagados += 1
    for sobra in (Path(pasta) / "temporario").iterdir():
        if sobra.is_file():
            sobra.unlink(missing_ok=True)
    return apagados
