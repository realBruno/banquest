"""Caderno, gabarito e página de concurso inventados com a diagramação da CETREDE. Tudo aqui é inventado.

O caderno, para o leitor aprender a lidar:

- no alto de cada página, "PREFEITURA MUNICIPAL DE NUVENS ALTAS – CE – ANALISTA DE NUVENS – 29/11/2026";
- capa com "C O N C U R S O   P Ú B L I C O", o edital, o cargo e instruções numeradas sem negrito;
- "CONHECIMENTOS GERAIS" e "CONHECIMENTOS ESPECÍFICOS" em negrito;
- "Leia o texto a seguir e responda às questões de 1 a 2." e o texto;
- "1. Enunciado" em negrito e alternativas "a)" a "e)"; uma lacuna "______" na primeira linha (questão 2).

`inicio=41`: caderno só da parte específica, com as mesmas seis questões numeradas de 41 a 46.

O gabarito oficial: o órgão, "GABARITOS OFICIAIS", "NÍVEL.: SUPERIOR"; "CONHECIMENTOS GERAIS" (às vezes
com os cargos do turno) e as linhas de números e de letras ("NULA": anulada); depois "CONHECIMENTOS
ESPECÍFICOS" e, para cada cargo, o nome e as linhas dele.

A página do concurso é um PDF com links "baixe aqui". `rar()` faz um pacote .rar de verdade (RAR 5, sem
compressão), para a coleta abrir com o unrar do sistema.

Usa a fonte DejaVu do sistema.
"""

import struct
import zlib

import pymupdf

from testes.prova_ufsc_em_pdf import Pagina, disponivel  # noqa: F401

MARGEM = 40
ORGAO = "PREFEITURA MUNICIPAL DE NUVENS ALTAS"


def respostas_certas():
    """A resposta de cada questão; None é anulada."""
    return {1: "B", 2: "D", 3: "A", 4: "C", 5: None, 6: "E"}


def _cabecalho(p, cargo, data, orgao=ORGAO):
    p.texto(MARGEM, f"{orgao} – CE – {cargo} – {data}", tamanho=8)
    p.y += 10


def _questao(p, numero, enunciado, alternativas):
    p.texto(MARGEM, f"{numero}. {enunciado}", negrito=True)
    for letra, alternativa in zip("abcde", alternativas):
        p.texto(MARGEM, f"{letra}) {alternativa}")
    p.y += 10


def caderno(caminho, cargo="ANALISTA DE NUVENS", data="29/11/2026", orgao=ORGAO, inicio=1):
    def n(k):
        return k + inicio - 1

    doc = pymupdf.open()
    capa = Pagina(doc)
    _cabecalho(capa, cargo, data, orgao)
    capa.texto(MARGEM, f"{orgao} – CE", negrito=True)
    capa.texto(MARGEM, "C O N C U R S O       P Ú B L I C O", negrito=True)
    capa.texto(MARGEM, "EDITAL Nº 001/2026 DE 05 DE OUTUBRO 2026", negrito=True)
    capa.texto(MARGEM, cargo, negrito=True)
    capa.texto(MARGEM, "NOME DO CANDIDATO: ______________________________")
    capa.y += 10
    capa.texto(MARGEM, "LEIA COM ATENÇÃO E SIGA RIGOROSAMENTE ESTAS INSTRUÇÕES:", negrito=True)
    capa.texto(MARGEM, f"1. Este caderno contém 06 (seis) questões inventadas, numeradas de {n(1)} a {n(6)}.")
    capa.texto(MARGEM, "2. Use caneta azul para marcar o cartão-resposta.")

    p = Pagina(doc)
    _cabecalho(p, cargo, data, orgao)
    p.texto(MARGEM, "CONHECIMENTOS GERAIS" if inicio == 1 else "CONHECIMENTOS ESPECÍFICOS", negrito=True)
    p.texto(MARGEM, f"Leia o texto a seguir e responda às questões de {n(1)} a {n(2)}.", negrito=True)
    p.texto(MARGEM, "A nuvem distraída", negrito=True)
    for linha in ("A nuvem distraída esqueceu de chover na cidade", "e choveu, sem querer, em cima do mar inventado."):
        p.texto(MARGEM, linha)
    p.y += 10
    _questao(p, n(1), "Segundo o texto, a nuvem", ["choveu na cidade.", "choveu no mar.", "não choveu.", "choveu duas vezes.", "fugiu."])
    _questao(p, n(2), "Em “A nuvem ______ esqueceu”, a palavra do texto que falta indica",
             ["atenção.", "pressa.", "alegria.", "descuido.", "calma."])  # fmt: skip
    if inicio == 1:
        p.texto(MARGEM, "CONHECIMENTOS ESPECÍFICOS", negrito=True)
    p.y += 4
    _questao(p, n(3), "Quantas horas uma nuvem leva para cruzar duas cidades, se leva 2 para uma?", ["4.", "2.", "3.", "1.", "5."])
    _questao(p, n(4), "Qual nuvem inventada traz granizo?", ["A cirro.", "A estrato.", "A cúmulo-nimbo.", "A névoa.", "Nenhuma."])

    p = Pagina(doc)
    _cabecalho(p, cargo, data, orgao)
    _questao(p, n(5), "No mar inventado, a chuva caiu", ["de pé.", "de lado.", "de cima.", "de baixo.", "de novo."])
    _questao(p, n(6), "Quem caiu de pé foi", ["a chuva.", "o vento.", "o mar.", "o sol.", "a nuvem."])
    doc.save(caminho)
    return caminho


def _linhas_do_bloco(p, respostas):
    numeros = sorted(respostas)
    for k in range(0, len(numeros), 10):
        parte = numeros[k : k + 10]
        for j, n in enumerate(parte):
            p.texto(50 + 54 * j, f"{n:02d}", avancar=False)
        p.y += 13
        for j, n in enumerate(parte):
            p.texto(53 + 54 * j if respostas[n] else 44 + 54 * j, respostas[n] or "NULA", avancar=False)
        p.y += 13


def gabarito(caminho, turnos, titulo="GABARITOS OFICIAIS", orgao=ORGAO, nivel="SUPERIOR", titulos=True, cargo_no_titulo=None):
    """`turnos`: [(cargos dos gerais ou None, gerais {n: letra} ou None, [(cargo, {n: letra})])]. Cada turno
    numa página, com o cabeçalho; gerais None: sem bloco de gerais; cargos []: sem "ESPECÍFICOS". Na lista
    de cargos, (cargo, None) é só o nome, sem linhas, e um texto solto é uma linha de aviso da banca.
    `titulos` False: sem "CONHECIMENTOS ESPECÍFICOS" (só o nome do cargo e as linhas). `cargo_no_titulo`: o nome
    do cargo no lugar do nível, e um cargo de nome "" fica sem nome em cima das linhas."""
    doc = pymupdf.open()
    for rotulo_dos_gerais, gerais, cargos in turnos:
        p = Pagina(doc)
        p.texto(140, f"{orgao} – CE", negrito=True)
        p.texto(144, "CONCURSO PÚBLICO / EDITAL Nº 001/2026", negrito=True)
        for linha in titulo.split("\n"):
            p.texto(200, linha, negrito=True)
        p.texto(220, cargo_no_titulo or f"NÍVEL.: {nivel}", negrito=True)
        p.y += 10
        if gerais is not None:
            p.texto(200, "CONHECIMENTOS GERAIS" + (f" – {rotulo_dos_gerais}" if rotulo_dos_gerais else ""), negrito=True)
            _linhas_do_bloco(p, gerais)
            p.y += 10
        if cargos:
            if titulos:
                p.texto(200, "CONHECIMENTOS ESPECÍFICOS", negrito=True)
            for item in cargos:
                if isinstance(item, str):
                    p.texto(41, item)  # aviso, em linhas largas a partir da margem
                    continue
                cargo, respostas = item
                p.y += 8
                if cargo:
                    p.texto(220, cargo, negrito=True)
                if respostas:
                    _linhas_do_bloco(p, respostas)
    doc.save(caminho)
    return caminho


def pagina_do_concurso(titulo, frase, links):
    """Os bytes de uma página de concurso: o título, o texto com a frase e uma linha "➢ <texto> - baixe
    aqui" para cada link [(texto, endereço)]."""
    doc = pymupdf.open()
    p = Pagina(doc)
    p.texto(500, "1/1", tamanho=8)
    p.texto(MARGEM, titulo, negrito=True)
    p.texto(MARGEM, f"O Centro de Treinamento e Desenvolvimento - CETREDE vai organizar e {frase}")
    p.texto(MARGEM, "destinado ao provimento de cargos efetivos.")
    p.y += 10
    for texto, endereco in links:
        p.texto(MARGEM, f"{texto} - baixe aqui")
        p.p.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(MARGEM, p.y - 24, 400, p.y - 12), "uri": endereco})
    return doc.tobytes()


# Um .rar de verdade (RAR 5), com os arquivos guardados sem compressão


def _vint(numero):
    saida = bytearray()
    while True:
        parte, numero = numero & 0x7F, numero >> 7
        saida.append(parte | (0x80 if numero else 0))
        if not numero:
            return bytes(saida)


def _bloco(tipo, campos, dados=None):
    corpo = _vint(tipo) + _vint(0x0002 if dados is not None else 0) + (_vint(len(dados)) if dados is not None else b"") + campos
    tamanho = _vint(len(corpo))
    return struct.pack("<I", zlib.crc32(tamanho + corpo)) + tamanho + corpo + (dados or b"")


def rar(arquivos):
    """[(nome no pacote, bytes)] -> bytes de um .rar."""
    saida = b"Rar!\x1a\x07\x01\x00" + _bloco(1, _vint(0))
    for nome, corpo in arquivos:
        nome = nome.encode("utf8")
        # CRC presente; tamanho; atributos; CRC dos dados; guardado sem compressão; Windows; nome
        campos = _vint(0x0004) + _vint(len(corpo)) + _vint(0x20) + struct.pack("<I", zlib.crc32(corpo)) + _vint(0) + _vint(0)
        saida += _bloco(2, campos + _vint(len(nome)) + nome, corpo)
    return saida + _bloco(5, _vint(0))
