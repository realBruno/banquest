"""Letras que o PDF guarda como espaço.

Há cadernos com uma fonte cuja tabela de letras (ToUnicode) diz "espaço" para várias letras: na folha impressa está "Presidência",
e o texto sai "Presid ncia"; somem também vírgulas, algarismos e os números das fórmulas. O número do desenho de cada letra continua certo, e é o mesmo nas
outras cópias da fonte dentro do arquivo: dali, ou da tabela conhecida da fonte, a letra volta."""

import json
import re
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path

_SEM_VALOR = {1318, 2163, 4652}  # a seta de vetor e o risco que o Word desenha duas vezes
_GRUPO = re.compile(r"beginbf(char|range)(.*?)endbf\1", re.S)
_FICHA = re.compile(r"<([0-9A-Fa-f\s]*)>|(\[)|(\])")


def _letra(hexadecimal):
    limpo = re.sub(r"\s", "", hexadecimal)
    try:
        return bytes.fromhex(limpo if len(limpo) % 4 == 0 else limpo.zfill(-(-len(limpo) // 4) * 4)).decode("utf-16-be")
    except (ValueError, UnicodeDecodeError):
        return ""


def ler_tabela(texto):
    """{número do desenho: letra} de uma tabela ToUnicode."""
    tabela = {}
    for tipo, corpo in _GRUPO.findall(texto):
        fichas = [m[1] if m[1] is not None else m[2] or m[3] for m in _FICHA.finditer(corpo)]
        k = 0
        while k + (2 if tipo == "char" else 3) <= len(fichas):
            try:
                if tipo == "char":
                    tabela[int(fichas[k], 16)] = _letra(fichas[k + 1])
                    k += 2
                    continue
                de, ate = int(fichas[k], 16), int(fichas[k + 1], 16)
            except ValueError:
                return tabela
            if fichas[k + 2] == "[":
                fim = fichas.index("]", k + 2) if "]" in fichas[k + 2 :] else len(fichas)
                tabela |= {de + n: _letra(x) for n, x in enumerate(fichas[k + 3 : fim]) if de + n <= ate}
                k = fim + 1
            else:
                primeira = _letra(fichas[k + 2])
                if primeira and ate - de < 65536:
                    tabela |= {de + n: primeira[:-1] + chr(ord(primeira[-1]) + n) for n in range(ate - de + 1) if ord(primeira[-1]) + n < 0x110000}
                k += 3
    return tabela


def _escrever(tabela):
    linhas = [f"<{n:04X}> <{letra.encode('utf-16-be').hex().upper()}>" for n, letra in sorted(tabela.items()) if letra]
    grupos = [f"{len(linhas[k : k + 100])} beginbfchar\n" + "\n".join(linhas[k : k + 100]) + "\nendbfchar" for k in range(0, len(linhas), 100)]
    return "\n".join([
        "/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap", "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /Adobe-Identity-UCS def", "/CMapType 2 def", "1 begincodespacerange", "<0000> <FFFF>", "endcodespacerange",
        *grupos, "endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end",
    ])  # fmt: skip


@cache
def conhecidas():
    """{fonte: {número do desenho: letra}}, das fontes em que o defeito já apareceu."""
    caminho = Path(__file__).with_name("letras_das_fontes.json")
    return {f: {int(n): letra for n, letra in t.items()} for f, t in json.loads(caminho.read_text(encoding="utf-8")).items()} if caminho.exists() else {}


def tabelas(documento):
    """{número da tabela no arquivo: (fonte, {desenho: letra})} das fontes que têm a tabela de letras."""
    achadas = {}
    fontes = {f[0]: f for n in range(len(documento)) for f in documento.get_page_fonts(n, full=True)}
    for xref, _, tipo, nome, _, codigo, *_ in fontes.values():
        if tipo != "Type0" or not codigo.startswith("Identity"):
            continue
        especie, valor = documento.xref_get_key(xref, "ToUnicode")
        if especie == "xref":
            onde = int(valor.split()[0])
            if onde not in achadas:
                achadas[onde] = (nome.split("+")[-1], ler_tabela((documento.xref_stream(onde) or b"").decode("latin-1")))
    return achadas


def devolver(documento):
    """Conserta no documento aberto (não no arquivo) as tabelas que trocam letras por espaço. Devolve quantas letras voltaram."""
    lidas = tabelas(documento) if documento.is_pdf else {}
    com_defeito = {x: t for x, t in lidas.items() if sum(letra == " " for letra in t[1].values()) > 1}
    if not com_defeito:
        return 0
    vistas = defaultdict(lambda: defaultdict(Counter))
    for fonte, tabela in lidas.values():
        for n, letra in tabela.items():
            if letra.isprintable() and letra.strip():
                vistas[fonte][n][letra] += 1
    voltaram = 0
    for xref, (fonte, tabela) in com_defeito.items():
        sem_letra = {n for n, letra in tabela.items() if letra == " "}
        sem_letra -= {32, 160} if {32, 160} <= sem_letra or 3 not in sem_letra else {3}  # o espaço de verdade
        aqui = {n: next(iter(c)) for n, c in vistas[fonte].items() if len(c) == 1}
        if len(vistas[fonte]) - len(aqui) > 2:
            aqui = {}  # cada cópia da fonte numerou as letras do seu jeito
        sabida = conhecidas().get(fonte, {})
        iguais, outras = sum(sabida.get(n) == letra for n, letra in aqui.items()), sum(sabida.get(n, letra) != letra for n, letra in aqui.items())
        if outras > iguais / 10 or (iguais < 3 and sum(n in sabida for n in sem_letra) < 3):
            sabida = {}  # outra versão da fonte: os números podem ser outros
        novas = {n: letra for n in sem_letra if (letra := aqui.get(n) or sabida.get(n))}
        if sabida or novas:  # um sinal que não se sabe qual é fica marcado: a questão leva a imagem da prova impressa
            novas = {n: "\ufffd" for n in sem_letra if n not in _SEM_VALOR} | novas
        if novas:
            documento.update_stream(xref, _escrever(tabela | novas).encode("latin-1"))
            voltaram += len(novas)
    return voltaram
