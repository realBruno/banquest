"""Os sinais das fontes de símbolos que o PDF não diz quais são.

Muitas provas do Cebraspe foram escritas com fontes em que o "→" ocupa o lugar do "÷", o "∧" o do "v" e o "ℓ" o do "R". Ao virar
PDF, a fonte perdeu o nome ("TT5C6Bo00"), e a leitura traz a letra do lugar: "P÷Q", "PvQ", "(R.3)". O que resta para saber qual é o
sinal é o desenho dele.

Aqui, cada letra solta de uma fonte sem nome é desenhada e comparada com os desenhos conhecidos, guardados em
`sinais.json`: [{"letra": "÷", "sinal": "→", "largura": 0.835, "desenho": "..."}]. A letra que não se parece com nenhum fica como está.

Nas outras bancas, o sinal vem da fonte Symbol numa área do Unicode que não diz nada ("\uf06c" é o "λ"): aí basta a tabela da fonte.
Quando a fonte perdeu o nome, o desenho confirma que ela é a Symbol.
"""

import json
import re
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path

import pymupdf

LADO = 24  # o desenho tem 24 x 24 pontos, de 0 (branco) a 15 (preto)
PARECIDO = 0.48  # a diferença máxima entre dois desenhos do mesmo sinal
PARECIDO_DE_LETRA = 0.45  # e quando a letra do lugar é comum: "81" não é "λ1"
_SEM_NOME = re.compile(r"(?:[A-Z]{6}\+)?(?:TTE?[0-9A-F]+o[A-Z]?\d\d|WP[A-Z][A-Za-z]+)$")


# A tabela da fonte Symbol, do código 0x20 ao 0x7e e do 0xa0 ao 0xfe. "\0": pedaço de parêntese grande, que não se escreve.
_SYMBOL = dict(zip(range(0x20, 0x7F), " !∀#∃%&∋()∗+,−./0123456789:;<=>?≅ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ[∴]⊥_\0αβχδεφγηιϕκλμνοπθρστυϖωξψζ{|}∼"))
_SYMBOL.update(zip(range(0xA0, 0xFF), "€ϒ′≤⁄∞ƒ♣♦♥♠↔←↑→↓°±″≥×∝∂•÷≠≡≈…\0\0↵ℵℑℜ℘⊗⊕∅∩∪⊃⊇⊄⊂⊆∈∉∠∇®©™∏√⋅¬∧∨⇔⇐⇑⇒⇓◊〈®©™∑" + "\0" * 10 + "\0〉∫" + "\0" * 12))
_WINGDINGS = {0x45: "☜", 0x46: "☞", 0x47: "☝", 0x48: "☟", 0x4A: "☺", 0x4B: "😐", 0x4C: "☹", 0x6C: "•", 0x6E: "▪", 0x6F: "□", 0x71: "□", 0x75: "◆", 0x76: "•", 0x9F: "•",
              0xA1: "○", 0xA7: "▪", 0xA8: "□", 0xAB: "★", 0xD8: "➢", 0xDF: "←", 0xE0: "→", 0xE1: "↑", 0xE2: "↓", 0xE3: "↖", 0xE4: "↗", 0xE5: "↙", 0xE6: "↘",
              0xE7: "←", 0xE8: "➔", 0xE9: "↑", 0xEA: "↓", 0xEF: "⇦", 0xF0: "⇨", 0xF1: "⇧", 0xF2: "⇩", 0xF3: "⇔", 0xFB: "✗", 0xFC: "✓", 0xFD: "☒", 0xFE: "☑", 0xFF: "⊞",
              0x80: "⓪", 0x8B: "⓿", **{0x81 + n: chr(0x2460 + n) for n in range(10)}, **{0x8C + n: chr(0x2776 + n) for n in range(10)}}  # fmt: skip
_WINGDINGS2 = {0x4F: "✗", 0x50: "✓", 0x51: "☒", 0x52: "☑", 0x53: "☒", 0x54: "☒", 0x97: "•", 0x9E: "•", 0x9F: "·", 0xA3: "□",
               0x38: "\ufffd", 0xA1: "\ufffd", 0xB3: "\ufffd", 0xE6: "\ufffd", 0x69: "⓪", 0x74: "⓿",
               **{0x6A + n: chr(0x2460 + n) for n in range(10)}, **{0x75 + n: chr(0x2776 + n) for n in range(10)}}  # fmt: skip
_WINGDINGS3 = {0x21: "←", 0x22: "→", 0x23: "↑", 0x24: "↓", 0x25: "↖", 0x26: "↗", 0x27: "↙", 0x28: "↘", 0x29: "↔", 0x2A: "↕", 0x70: "▲", 0x71: "▼",
               0x72: "△", 0x73: "▽", 0x74: "◀", 0x75: "▶", 0x76: "◁", 0x77: "▷", 0x7C: "◀", 0x7D: "▶", 0x38: "↵", 0x44: "⇌", 0x9E: "→"}  # fmt: skip
# Nalguns PDFs o sinal vem com outro código: "Aux Å Vetor[j]", "“Advanced” Æ “Disk Management”".
_OUTRO_CODIGO = {"wingdings": {"Æ": "→", "Å": "←", "\x02": "→", "{": "•", "!": "↑"}, "wingdings3": {"'": "⇌"}, "webdings": {"\uf03d": "->"}}


def _privado(letra):
    return "\uf020" <= letra <= "\uf0ff"


@cache
def _da_symbol(codigo):
    """O desenho deste código na fonte Symbol, ou None."""
    fonte, sinal = pymupdf.Font("symb"), _SYMBOL.get(codigo, "\0")
    if sinal in "\0 " or not fonte.has_glyph(ord(sinal)):
        return None
    pagina = pymupdf.open().new_page(width=100, height=100)
    escrita = pymupdf.TextWriter(pagina.rect)
    escrita.append((30, 60), sinal, font=fonte, fontsize=20)
    escrita.write_text(pagina)
    return suave(desenho(pagina, {"origin": (30, 60), "bbox": (30, 40, 30 + 20 * fonte.glyph_advance(ord(sinal)), 65)}, 20)[0])


@cache
def _conhecidos():
    """{letra: [(sinal, largura, desenho)]}"""
    saida = defaultdict(list)
    for s in json.loads(Path(__file__).with_name("sinais.json").read_text(encoding="utf-8")):
        saida[s["letra"]].append((s["sinal"], s["largura"], suave([int(c, 16) for c in s["desenho"]])))
    return dict(saida)


def desenho(pagina, letra, tamanho):
    """O desenho da letra (uma letra de "rawdict"), sempre na mesma escala e sem o fundo cinza, e a largura dela."""
    x, y = letra["origin"]
    largura = letra["bbox"][2] - letra["bbox"][0]
    escala = LADO / (1.1 * tamanho)
    area = pymupdf.Rect(x - 0.05 * tamanho, y - 0.95 * tamanho, x + largura + 0.02 * tamanho, y + 0.35 * tamanho)
    imagem = pagina.get_pixmap(matrix=pymupdf.Matrix(escala, LADO / (1.3 * tamanho)), clip=area, colorspace=pymupdf.csGRAY)
    pontos, fundo = [0] * (LADO * LADO), max(imagem.samples, default=255)
    for j in range(min(imagem.height, LADO)):
        for i in range(min(imagem.width, LADO)):
            pontos[j * LADO + i] = (fundo - imagem.samples[j * imagem.stride + i]) >> 4
    return pontos, round(largura / tamanho, 3)


def suave(pontos):
    """O desenho com o ponto mais forte valendo 15 (a letra pode ser colorida), e cada ponto na média dos vizinhos."""
    forte = max(pontos)
    if forte <= 0:
        return [0] * len(pontos)
    limpos = [p * 15 / forte for p in pontos]
    saida = [0.0] * len(pontos)
    for j in range(LADO):
        for i in range(LADO):
            perto = [limpos[y * LADO + x] for y in range(max(0, j - 1), min(LADO, j + 2)) for x in range(max(0, i - 1), min(LADO, i + 2))]
            saida[j * LADO + i] = sum(perto) / 9
    return saida


def diferenca(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / max(60, (sum(a) + sum(b)) / 2)


def qual(letra, pontos, largura):
    """O sinal conhecido que tem este desenho, ou None."""
    candidatos = [c for c in _conhecidos().get(letra, ()) if abs(c[1] - largura) <= 0.06]
    if not candidatos:
        return None
    meu = suave(pontos)
    menor, sinal = min((diferenca(meu, d), s) for s, _, d in candidatos)
    return sinal if menor < (PARECIDO_DE_LETRA if letra.isalnum() or letra in "$-" else PARECIDO) else None


class Sinais:
    """As trocas de um documento. Cada letra de cada fonte é olhada uma vez só, na primeira vez em que aparece sozinha."""

    def __init__(self):
        self.trocas = {}  # {(fonte, letra): o sinal, ou None}
        self._de_palavras = None  # as fontes sem nome que escrevem palavras no documento

    def acertar(self, pagina, blocos, letra_por_letra):
        """Troca, nos blocos da página ("dict" ou "rawdict"), as letras que são sinais. `letra_por_letra()` devolve os blocos "rawdict"."""
        self._da_area_privada(pagina, blocos, letra_por_letra)
        suspeitos = [s for b in blocos for l in b.get("lines", []) for s in l["spans"] if _SEM_NOME.match(s["font"])]
        novos = {(s["font"], c) for s in suspeitos for c in self._sozinhas(s) if c in _conhecidos()} - self.trocas.keys()
        if any(c.isalnum() for _, c in novos):
            palavras = self._fontes_de_palavras(pagina)
            novos = {(fonte, c) for fonte, c in novos if not (c.isalnum() and fonte in palavras)}
        if novos:
            crus = blocos if "chars" in suspeitos[0] else letra_por_letra()
            for s in [s for b in crus for l in b.get("lines", []) if abs(l["dir"][0] - 1) < 0.01 for s in l["spans"]]:
                for c in s["chars"] if len(self._texto(s).strip()) <= 3 else ():
                    chave = (s["font"], c["c"])
                    if chave in novos and s["size"] >= 4:
                        novos.discard(chave)
                        self.trocas[chave] = qual(c["c"], *desenho(pagina, c, s["size"]))
        self._trocar(suspeitos)

    def _fontes_de_palavras(self, pagina):
        """As fontes sem nome que escrevem palavras ("firewall"). Nelas a letra é ela mesma: o "r" itálico, sozinho, parecia a
        seta de um vetor e sumia do documento inteiro ("proxy" virava "poxy")."""
        if self._de_palavras is None:
            vezes = Counter(s["font"] for folha in pagina.parent for b in folha.get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]
                            if _SEM_NOME.match(s["font"]) and re.search(r"(?=[^\W\d_]*[aeiou])[a-z]{4,}", s["text"]))  # fmt: skip
            self._de_palavras = {fonte for fonte, n in vezes.items() if n >= 3}
        return self._de_palavras

    def _da_area_privada(self, pagina, blocos, letra_por_letra):
        """Os códigos da fonte Symbol ("\uf06c") viram os sinais dela."""
        todos = [s for b in blocos for l in b.get("lines", []) for s in l["spans"]]
        for s in todos:
            if "dings" in s["font"].lower():
                nome = re.search(r"webdings|wingdings\s?[23]?", s["font"].lower())
                outros = _OUTRO_CODIGO.get(nome[0].replace(" ", ""), {}) if nome else {}
                for c in filter(outros.__contains__, self._texto(s)):
                    self.trocas[s["font"], c] = outros[c]
                if outros and not any(map(_privado, self._texto(s))):
                    self._trocar([s])
        spans = [s for s in todos if any(map(_privado, self._texto(s)))]
        duvidas = set()
        for s in spans:
            nome = re.sub(r"[\s_-]", "", s["font"]).lower()
            for c in filter(_privado, self._texto(s)):
                chave, codigo = (s["font"], c), ord(c) - 0xF000
                if chave in self.trocas:
                    continue
                if "symbol" in nome and "segoe" not in nome:
                    self.trocas[chave] = _SYMBOL.get(codigo, "\0").replace("\0", "")
                elif "wingdings" in nome:
                    tabela = _WINGDINGS2 if "wingdings2" in nome else _WINGDINGS3 if "wingdings3" in nome else _WINGDINGS
                    self.trocas[chave] = tabela.get(codigo, "")
                elif "mtextra" in nome:
                    self.trocas[chave] = None  # o leitor cuida destes (reticências e pedaços de chave)
                else:
                    duvidas.add(chave)
        if duvidas:
            for s in [s for b in (blocos if "chars" in spans[0] else letra_por_letra()) for l in b.get("lines", []) for s in l["spans"]]:
                for c in s["chars"]:
                    chave = (s["font"], c["c"])
                    if chave in duvidas:
                        duvidas.discard(chave)
                        igual = _da_symbol(ord(c["c"]) - 0xF000)
                        certo = igual is not None and diferenca(igual, suave(desenho(pagina, c, s["size"])[0])) < PARECIDO
                        self.trocas[chave] = _SYMBOL[ord(c["c"]) - 0xF000] if certo else None
        self._trocar(spans)

    def _trocar(self, spans):
        for s in spans:
            if "chars" in s:
                for c in s["chars"]:
                    c["c"] = self._certo(s["font"], c["c"])
            else:
                s["text"] = "".join(self._certo(s["font"], c) for c in s["text"])

    def _certo(self, fonte, letra):
        sinal = self.trocas.get((fonte, letra))
        return letra if sinal is None else sinal  # "": a seta em cima da letra, que não se escreve

    @staticmethod
    def _texto(span):
        return span["text"] if "text" in span else "".join(c["c"] for c in span["chars"])

    def _sozinhas(self, span):
        texto = self._texto(span).strip()
        return texto if len(texto) <= 3 else ""
