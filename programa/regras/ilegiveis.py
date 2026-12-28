"""Questões com sinais que a fonte da prova não diz quais são ("�"): ganham a imagem da questão impressa.

O PDF da prova está guardado no computador. A questão é achada pelo número impresso, e o recorte vai dele até o número
da seguinte, passando para a outra coluna ou página quando ela continua lá. O começo legível do enunciado fica, para a
busca; as alternativas legíveis também.

Só muda a questão que está como veio da banca (você não a mudou). Comentários, respostas e classificação não mudam.
"""

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pymupdf

from programa.regras import arquivos, bancas, escondido, formulas, letras_perdidas  # noqa: F401 (escondido: muda como as páginas dizem o texto)
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso
from programa.regras.questoes import LETRAS
from programa.regras.texto import impressao

IMPRESSA = "A questão, como está na prova impressa:"
# Como cada banca imprime o número da questão, e se ele precisa estar em negrito.
_NUMERO = {
    "fgv": (re.compile(r"^(?:QUEST[ÃA]O\s+)?(\d{1,3})$"), True),
    "iades": (re.compile(r"^QUEST[ÃA]O\s+(\d{1,3})\b"), False),
    "ufpr": (re.compile(r"^\*?\s*(\d{1,3})\s*[-–]\s"), True),
    "cebraspe": (re.compile(r"^QUEST[ÃA]O\s+(\d{1,3})$", re.I), False),  # só as provas de múltipla escolha
}
# Nas outras bancas o jeito muda de uma prova para outra: vale o que acha mais questões na ordem certa.
_JEITOS = [
    (re.compile(r"^\W*QUEST[ÃA]O\s*(?:N\.?\s*[º°o]?\s*)?0*(\d{1,3})\b", re.I), False), (re.compile(r"^0*(\d{1,3})\s*[.)–-]+(?:\s|$)"), False),
    (re.compile(r"^0*(\d{1,3})\s*[.)–-]"), True), (re.compile(r"^0*(\d{1,3})\.?$"), False), (re.compile(r"^0*(\d{1,3})\s+(?=\S)"), True),
    (re.compile(r"^0*(\d{1,3})\t"), False), (re.compile(r"^0*(\d{1,3})\s+(?=\S)"), False),
]  # fmt: skip


# O que já não é da questão: o espaço de rascunho, a figura de outra, e o título ou o texto das seguintes.
_ACABOU = re.compile(r"^(?:Área livre|Espaço livre|Rascunho\.?|Figura ampliada\b.*)$", re.I)
# Depois das alternativas: "Texto 12" ou "Leia o texto para responder às próximas duas questões." já é das seguintes.
_OUTRO_TEXTO = re.compile(r"^texto\s+[\divx]{1,4}$|\b(?:pr[óo]xim|seguinte)\w*\s+(?:\w+\s+)?quest(?:ão|ões)\b|\bquest(?:ão|ões)\s+(?:a\s+seguir|seguinte)", re.I)
_DAS_SEGUINTES = re.compile(r"\bquest(?:ão|ões)\b[^.]*?\b(\d{1,3})\b", re.I)
_MARCA_DAGUA = re.compile(rb"/Artifact\s*<<[^>]*?/Watermark[^>]*?>>\s*BDC.*?\bEMC\b", re.S)
_ALTERNATIVA = re.compile(r"^[►▶➤]?\s*(?:\(\s*)?[a-eA-E]\s*(?:\)|\(\s*\))")  # "(A)", "a)" ou "A (   )"
_SETAS = "►▶➤"


def _linhas(pagina):
    """[(retângulo, texto, em negrito)] de cada linha impressa da página (a marca d'água, escrita de lado, não é)."""
    saida = []
    for bloco in pagina.get_text("dict")["blocks"]:
        for linha in bloco.get("lines", []):
            texto = "".join(s["text"] for s in linha["spans"]).strip()
            if texto and linha["dir"][0] > 0.99:
                negrito = "bold" in linha["spans"][0]["font"].lower() or bool(linha["spans"][0]["flags"] & 16)
                saida.append((pymupdf.Rect(linha["bbox"]), texto, negrito))
    return sorted(saida, key=lambda l: l[0].y0)


def _sem_marca_dagua(documento, pagina):
    """O "PROVA APLICADA" escrito de lado por cima do texto sai da página (só na memória)."""
    for xref, *_ in pagina.get_xobjects():  # em algumas provas ele é um desenho à parte
        if documento.xref_get_key(xref, "Subtype")[1] == "/Form" and "/Watermark" in documento.xref_get_key(xref, "PieceInfo")[1]:
            documento.update_stream(xref, b" ")
    for xref in pagina.get_contents():
        conteudo = documento.xref_stream(xref) or b""
        novo = _MARCA_DAGUA.sub(b"", conteudo)
        if novo != conteudo:
            documento.update_stream(xref, novo)


def _sem_a_resposta(pagina):
    """A prova publicada com o gabarito traz uma seta antes da alternativa certa. Ela sai da página (só na memória), e
    a letra, que a seta empurrou para a direita, volta para baixo das outras: o desalinho entregaria a resposta."""
    for bloco in pagina.get_text("rawdict")["blocks"]:
        for linha in bloco.get("lines", []):
            letras = [(s, c) for s in linha["spans"] for c in s["chars"]]
            for i, (_, c) in enumerate(letras):
                if c["c"] not in _SETAS:
                    continue
                seguintes = [par for par in letras[i + 1 : i + 4] if par[1]["c"].strip()][:2]
                item = re.fullmatch(r"[a-eA-E]\)", "".join(l["c"] for _, l in seguintes))
                fim = seguintes[1][1]["bbox"][2] if item else c["bbox"][2]
                pagina.draw_rect(pymupdf.Rect(c["bbox"][0] - 0.5, c["bbox"][1] - 0.5, fim + 0.3, c["bbox"][3] + 1), color=None, fill=(1, 1, 1))
                if item:
                    s = seguintes[0][0]
                    fonte = "hebo" if "bold" in s["font"].lower() else "helv"
                    pagina.insert_text((c["origin"][0], seguintes[0][1]["origin"][1]), item[0], fontsize=s["size"], fontname=fonte)


class Prova:
    """As linhas da prova impressa e o lugar de cada número de questão."""

    def __init__(self, documento, banca, esperados=()):
        """`esperados`: os números das questões da prova, para as bancas que não têm um jeito só de numerar."""
        self.documento = documento
        letras_perdidas.devolver(documento)
        self._desenhadas = {}
        self._prontas = set()  # páginas já sem a marca d'água e sem a seta da resposta
        self.linhas = [_linhas(p) for p in documento]
        self._todas = [[r for r, _, _ in linhas] for linhas in self.linhas]  # com o cabeçalho e o rodapé
        self.util = [(p.rect.height * 0.05, p.rect.height * 0.95) for p in documento]  # onde não há cabeçalho nem rodapé
        self._letra_solta = banca == "cebraspe"  # "A texto", sem parêntese
        jeitos = [_NUMERO[banca]] if banca in _NUMERO else _JEITOS
        self._tirar_o_que_se_repete(lambda texto, forte: any(padrao.match(texto) and (forte or not negrito) for padrao, negrito in jeitos))
        self._corte = {n: y for n in range(len(self.linhas)) if (y := self._onde_vira_uma_coluna(n)) is not None}
        self._so_o_numero = banca in _NUMERO and banca != "ufpr"  # o número tem uma linha só para ele, que não precisa aparecer
        melhor = (-1,)
        for k, (padrao, negrito) in enumerate(jeitos):
            divisa, duas_colunas, numeros = self._achar_numeros(padrao, negrito)
            nota = len(set(numeros) & set(esperados)) if esperados else len(numeros)
            melhor = max(melhor, (nota, -k, padrao, divisa, duas_colunas, numeros), key=lambda m: m[:2])
        _, _, self._padrao, self._divisa, self.duas_colunas, self.numeros = melhor
        if banca not in _NUMERO and esperados and len(set(self.numeros) & set(esperados)) < 0.7 * len(set(esperados)):
            self.numeros = {}  # sem achar quase todas, um número no meio do texto pode passar por questão

    def _achar_numeros(self, padrao, negrito):
        documento, candidatos = self.documento, []  # (número, página, retângulo)
        for n, linhas in enumerate(self.linhas):
            for r, texto, forte in linhas:
                m = padrao.match(texto)
                if m and (forte or not negrito):
                    candidatos.append((int(m[1]), n, r))
        # Os números das linhas do texto, impressos na margem, ficam colados um no outro; os das questões, não.
        lugares = {(n, self._metade(n, r.x0), numero): r.y0 for numero, n, r in candidatos}
        def de_linha(numero, n, r):
            return any(abs(lugares.get((n, self._metade(n, r.x0), numero + d), -999) - r.y0) < 22 for d in (-1, 1))

        candidatos = [c for c in candidatos if not de_linha(*c)]
        # Os números ficam na margem da coluna: o lugar que mais se repete em cada metade da página.
        margens = Counter((self._metade(n, r.x0), round(r.x0 / 8)) for _, n, r in candidatos)
        certos = [c for c in candidatos if sum(margens[self._metade(c[1], c[2].x0), round(c[2].x0 / 8) + d] for d in (-1, 0, 1)) >= 3]
        if self._letra_solta:
            certos = candidatos  # "QUESTÃO 20" sozinho na linha não se confunde com nada, esteja onde estiver
        # Onde começa a coluna da direita de cada página: às vezes um pouco antes do meio.
        divisa = {}
        for _, n, r in certos:
            if self._metade(n, r.x0):
                divisa[n] = min(divisa.get(n, documento[n].rect.width / 2 - 4), r.x0 - 8)
        self.duas_colunas = sum(self._metade(n, r.x0) for _, n, r in certos) >= 3
        return divisa, self.duas_colunas, self._em_ordem(sorted(certos, key=lambda c: self._lugar(c[1], c[2])))

    def _abre_alternativa(self, texto):
        return _ALTERNATIVA.match(texto) or self._letra_solta and re.match(r"[A-E](?:\s|$)", texto)

    def _metade(self, n, x):
        return int(x > self.documento[n].rect.width / 2 - 12)

    def _lugar(self, n, r):
        """(página, coluna, altura): a coluna é 0 ou 1, ou 2 na parte de baixo de uma folha que lá passa a ter uma coluna só."""
        embaixo = self.duas_colunas and r.y0 >= self._corte.get(n, 9999)
        return (n, 2 if embaixo else self._metade(n, r.x0) if self.duas_colunas else 0, r.y0)

    def _onde_vira_uma_coluna(self, n):
        """A altura em que a folha de duas colunas passa a ter uma só, até o pé (uma tirinha larga e as questões dela), ou None."""
        alto, pe = self.util[n]
        linhas = sorted(((r, t) for r, t, _ in self.linhas[n] if alto <= r.y0 < pe), key=lambda l: l[0].y0)
        meio = self.documento[n].rect.width / 2
        da_direita = [r for r, _ in linhas if r.x0 >= meio - 12]
        margens = Counter(round(r.x0 / 4) for r in da_direita)
        margem = min((m for m in margens if margens[m] + margens[m + 1] >= 3), default=None)
        if margem is None or margem * 4 > meio + 40:
            return None
        fim = max(r.y1 for r in da_direita if margem * 4 - 4 <= r.x0 <= margem * 4 + 45)
        largas = [r for r, _ in linhas if self._no_meio(n, r)]
        seguinte = self._logo_abaixo_das_duas(n, linhas, largas)
        if seguinte is not None:
            return seguinte
        if len(largas) < 3 or largas[0].y0 < fim - 3 or sum(r.y0 < fim for r in da_direita) < 5 or sum(r.x1 < meio + 10 and r.y0 < fim for r, _ in linhas) < 5:
            return None
        antes = [(r, t) for r, t in linhas if fim - 3 <= r.y0 <= largas[0].y0]
        avisos = [r for r, t in antes if _DAS_SEGUINTES.search(t)] or [r for r, t in antes if re.match(r"\W*\d{1,3}\s*[.)]", t)]
        return (avisos[-1] if avisos else largas[0]).y0 - 1

    def _logo_abaixo_das_duas(self, n, linhas, largas):
        """A direita acaba na questão 9, e a 10 está à esquerda, mais abaixo: numa folha só de duas colunas isso não acontece. A parte de
        uma coluna começa nela, ou no aviso que vem antes ("Para as questões de números 10 a 12, ...")."""
        meio = self.documento[n].rect.width / 2
        numeros = [(int(m[1]), r) for r, t, _ in self.linhas[n] if (m := re.match(r"\W*(\d{1,3})\s*[.)](?!\d)", t))]  # a 8 e a 9, no alto da folha
        da_direita = [r for r, _ in linhas if r.x0 >= meio - 12]
        for k, r in numeros:
            de_cima = next((o for a, o in numeros if a == k - 1 and meio - 12 <= o.x0 <= meio + 40 and o.y0 < r.y0 - 20), None)
            if r.x0 > 60 or de_cima is None or any(l.y0 < r.y1 - 2 and l.y1 > r.y0 + 2 for l in da_direita) or not any(l.y0 >= r.y0 - 3 for l in largas):
                continue
            avisos = [a for a, t in linhas if de_cima.y1 < a.y0 < r.y0 and a.x0 < meio - 12 and _DAS_SEGUINTES.search(t) and not any(l.y0 < a.y1 - 2 and l.y1 > a.y0 + 2 for l in da_direita)]
            return (avisos[0] if avisos else r).y0 - 1
        return None

    def _tirar_o_que_se_repete(self, e_numero):
        """O cabeçalho e o rodapé: o texto (sem os números) que aparece no alto ou no pé de várias páginas."""
        def beira(n, r):
            alto = self.documento[n].rect.height
            return r.y1 < alto * 0.12 or r.y0 > alto * 0.9

        def marca(r, texto):
            return re.sub(r"\d+", "", texto), round(r.y0 / 8)

        vezes = Counter()
        for n, linhas in enumerate(self.linhas):
            vezes.update({marca(r, t) for r, t, _ in linhas if beira(n, r) and not self._abre_alternativa(t) and not _DAS_SEGUINTES.search(t)})
        for n, linhas in enumerate(self.linhas):
            ficam, meio = [], self.documento[n].rect.height / 2
            for r, texto, forte in linhas:
                if e_numero(texto, forte) or not (beira(n, r) and sum(vezes[marca(r, texto)[0], marca(r, texto)[1] + d] for d in (-1, 0, 1)) >= 3):
                    ficam.append((r, texto, forte))
                elif r.y0 < meio:
                    self.util[n] = (max(self.util[n][0], r.y1 + 1), self.util[n][1])
                else:
                    self.util[n] = (self.util[n][0], min(self.util[n][1], r.y0 - 5))
            self.linhas[n] = ficam

    @staticmethod
    def _em_ordem(candidatos):
        """{número: (página, retângulo)}: a maior fila de números que crescem de um em um (ou quase) na ordem da leitura."""
        melhor = []  # para cada candidato: (tamanho da fila que acaba nele, de onde ela vem)
        for i, (numero, *_) in enumerate(candidatos):
            antes = [(melhor[j][0], j) for j in range(i) if 0 < numero - candidatos[j][0] <= 3]
            tamanho, j = max(antes, default=(0, None))
            melhor.append((tamanho + 1, j))
        saida = {}
        i = max(range(len(melhor)), key=lambda k: melhor[k][0], default=None)
        while i is not None:
            saida[candidatos[i][0]] = candidatos[i][1:]
            i = melhor[i][1]
        return saida

    def _atravessa(self, n, de, ate):
        """A questão ocupa a largura toda da página: alguma linha dela passa pelo meio."""
        linhas = [r for r, _, _ in self.linhas[n] if de - 1 <= r.y0 < ate]
        # (Uma figura no alto da questão empurra a primeira linha dela para baixo.)
        return any(self._no_meio(n, r) for r in linhas if r.y0 < max(de + 90, linhas[0].y0 + 45))

    def _topo(self, n, r):
        """O alto da questão: a fração na linha do número passa acima dele."""
        acima = [l.y0 for l, texto, _ in self.linhas[n]
                 if r.y0 - 14 < l.y0 < r.y0 and l.y1 > r.y0 + 1 and l.x0 > r.x0 and not self._abre_alternativa(texto)]  # fmt: skip
        return min(acima, default=r.y0)

    def _beiras(self, n, coluna):
        """O alto e o pé da folha, com a linha que passa um pouco deles sem ser do cabeçalho nem do rodapé."""
        alto, pe = self.util[n]
        meio = self._divisa.get(n, self.documento[n].rect.width / 2 - 4)
        da_coluna = sorted((r for r, _, _ in self.linhas[n] if coluna is None or (r.x0 >= meio - 2) == bool(coluna)), key=lambda r: r.y0)
        so_numero = {(round(r.x0), round(r.y0)) for r, texto, _ in self.linhas[n] if re.fullmatch(r"\W*\d{1,3}\W*", texto)}
        for r in da_coluna:  # a última linha da folha, logo abaixo da anterior, ou a fração dela, que continua para baixo
            perto = 2 if (round(r.x0), round(r.y0)) in so_numero else 1.3 * r.height  # o número da folha, um pouco mais longe, não é da questão
            if pe - 12 < r.y0 < pe + 24 and r.y1 > pe and any(o.y1 > r.y0 - perto and o.y0 < r.y0 for o in da_coluna if o.y0 < pe - 3):
                pe = r.y1 + 1
        for r in reversed(da_coluna):  # a primeira linha da folha, logo acima da segunda
            if r.y0 < alto and r.y1 > alto - 14 and any(0 <= o.y0 - r.y0 < 1.7 * r.height for o in da_coluna if o.y0 >= alto - 1):
                alto = r.y0 - 1
        # A figura da última alternativa, que começa na parte útil e desce até o lado do número da folha.
        do_rodape = min((r.y0 for r in self._todas[n] if r.y0 > pe - 8 and (coluna is None or (r.x0 >= meio - 2) == bool(coluna)) and not self._no_centro(n, r)), default=9999)
        for d in self._figuras(n):
            if d.y0 < pe - 3 and pe < d.y1 < pe + 24 and d.y1 < do_rodape + 2 and (coluna is None or (d.x0 >= meio - 2) == bool(coluna)):
                pe = d.y1 + 1
        return alto, pe

    def _no_centro(self, n, r):
        """O lugar do número da folha."""
        return abs((r.x0 + r.x1) / 2 - self.documento[n].rect.width / 2) < 20 and r.width < 30

    def _figuras(self, n):
        """As imagens e os desenhos da folha, sem os riscos, as molduras e a marca d'água."""
        if n not in self._desenhadas:
            folha = self.documento[n]
            todas = [d["rect"] for d in folha.get_drawings()] + [pymupdf.Rect(i["bbox"]) for i in folha.get_image_info()]
            self._desenhadas[n] = [d for d in todas if d.width >= 8 and 8 <= d.height < folha.rect.height * 0.6]
        return self._desenhadas[n]

    def _no_meio(self, n, r):
        meio = self.documento[n].rect.width / 2
        return r.x0 < meio - 30 and r.x1 > meio + 30

    def regioes(self, numero):
        """[(página, retângulo)] da questão, ou [] quando não dá para saber onde ela está."""
        if numero not in self.numeros or (numero + 1 not in self.numeros and numero != max(self.numeros)):
            return []
        n, r = self.numeros[numero]
        pagina, coluna, _ = self._lugar(n, r)
        de = self._topo(n, r)
        self._viu_alternativa = False
        ultima = 2 if self.duas_colunas and n in self._corte else 1
        fim = (n, ultima, self._beiras(n, 1 if self.duas_colunas and ultima == 1 else None)[1])
        if numero + 1 in self.numeros:
            fim = (*self._lugar(*self.numeros[numero + 1])[:2], self._topo(*self.numeros[numero + 1]))
        if self._so_o_numero:
            de = r.y1 + 1
        saida = []
        while (pagina, coluna) <= fim[:2] and len(saida) < 4:
            alto, pe = self._beiras(pagina, coluna if self.duas_colunas and coluna < 2 else None)
            corte = self._corte.get(pagina) if self.duas_colunas else None
            alto, pe = (max(alto, corte), pe) if coluna == 2 else (alto, min(pe, corte or pe))
            ate = fim[2] if (pagina, coluna) == fim[:2] else pe
            larga = not self.duas_colunas or coluna == 2 or corte is None and (coluna == 0 and (self._atravessa(pagina, de, ate) or pagina == n and self._no_meio(n, r)))
            if saida or pagina != n:  # no alto da outra coluna ou página, o cabeçalho não é da questão
                de = max(de, alto)
            area, acabou = self._conteudo(numero, pagina, None if larga else coluna, de, min(ate, pe))
            if area:
                saida.append((pagina, area))
            if acabou:
                return saida
            pagina, coluna, de = (pagina, coluna + 1, 0) if not larga and (coluna == 0 or corte is not None) else (pagina + 1, 0, 0)
        return saida if (pagina, coluna) > fim[:2] else []

    def _conteudo(self, numero, pagina, coluna, de, ate):
        """(o retângulo do que está impresso naquela faixa, se a questão acabou nela)."""
        folha = self.documento[pagina].rect
        divisa = self._divisa.get(pagina, folha.width / 2 - 4)
        x0, x1 = (0, folha.width) if coluna is None else ((divisa, folha.width) if coluna else (0, divisa + 8))

        if coluna == 0:  # com uma figura ao lado, o texto da questão às vezes passa um pouco da divisa das colunas
            passam = [r.x1 for r, _, _ in self.linhas[pagina] if de - 3 <= r.y0 < ate - 3 and r.x0 < folha.width / 2 - 30 and r.x1 > x1 + 2]
            x1 = max(passam) + 4 if len(passam) >= 2 else x1

        def dentro(r):
            return r.x0 >= x0 - 2 and r.x1 <= x1 + 2 and r.y0 >= de - 3 and r.y0 < ate - 3

        linhas = [l for l in self.linhas[pagina] if dentro(l[0])
                  and not (l[0].y0 > self.util[pagina][1] - 6 and self._no_centro(pagina, l[0]) and re.fullmatch(r"\d{1,3}", l[1]))]  # fmt: skip
        acabou = False
        for k, (r, texto, _) in enumerate(linhas):
            m = _DAS_SEGUINTES.search(texto)
            self._viu_alternativa = self._viu_alternativa or bool(self._abre_alternativa(texto))
            if _ACABOU.match(texto) or m and int(m[1]) == numero + 1 or self._viu_alternativa and _OUTRO_TEXTO.search(texto):
                while k and not _ACABOU.match(texto) and linhas[k][0].y0 - linhas[k - 1][0].y1 < 3 and (linhas[k - 1][2] or not linhas[k][2]):
                    k -= 1  # o título, ou o começo do aviso, está nas linhas de cima
                linhas, ate, acabou = linhas[:k], linhas[k][0].y0 - 3, True
                break
        while linhas and linhas[-1][2] and linhas[-1][1].isupper() and len(linhas[-1][1]) > 5 and not _ALTERNATIVA.match(linhas[-1][1]):
            linhas, ate = linhas[:-1], linhas[-1][0].y0 - 3  # o título da matéria seguinte
        if not linhas:
            return None, acabou
        area = pymupdf.Rect(linhas[0][0])
        for r, _, _ in linhas[1:]:
            area |= r
        texto = pymupdf.Rect(area)
        for d in [d["rect"] for d in self.documento[pagina].get_drawings()] + [pymupdf.Rect(i["bbox"]) for i in self.documento[pagina].get_image_info()]:
            na_beira = d.width < 8 and (d.x0 > texto.x1 + 3 or d.x1 < texto.x0 - 3)  # o risco entre as colunas, a moldura
            do_titulo = d.height <= 20 and d.y0 >= texto.y1 and d.y1 > ate - 14  # a caixinha do "QUESTÃO 28" que vem embaixo
            if dentro(d) and d.y1 <= ate + 1 and d.height < folha.height * 0.6 and not na_beira and not do_titulo:
                area |= d
        return (area + (-4, -3, 4, 3)) & pymupdf.Rect(x0, max(de - 1, 0), x1, max(texto.y1 + 1, ate - 1)), acabou

    def letras(self, areas):
        """As letras das alternativas que estão nos recortes."""
        achadas = set()
        for pagina, area in areas:
            for r, texto, _ in self.linhas[pagina]:
                if area.contains(pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)):
                    achadas.update(m.upper() for m in re.findall(r"(?:^|[\s(►▶➤])([a-eA-E])\s*(?:\)|\(\s*\))", texto))
                    if self._letra_solta:
                        achadas.update(re.findall(r"^([A-E])(?:\s|$)", texto))
        return "".join(sorted(achadas))

    def comeco(self, regiao):
        """A primeira linha do recorte."""
        pagina, area = regiao
        return next((t for r, t, _ in self.linhas[pagina] if area.contains(pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))), "")

    def tem_outra(self, numero, areas):
        """O recorte pegou o título de outra questão junto, ou o da seguinte, que a leitura perdeu e está na margem dos números."""
        margens = {round(r.x0) for _, r in self.numeros.values()}
        for pagina, area in areas:
            for r, texto, _ in self.linhas[pagina]:
                m = self._padrao.match(texto)
                # Um número solto num gráfico não é outra questão: só o que está na fila dos números das questões.
                if m and int(m[1]) != numero and (self._letra_solta or self.numeros.get(int(m[1])) == (pagina, r)) and area.contains(pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)):
                    return True
                if m and int(m[1]) == numero + 1 and numero + 1 not in self.numeros and any(abs(r.x0 - x) <= 3 for x in margens) and area.contains(pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)):
                    return True
        return False

    def tem_desenho(self, pagina, area):
        """Há uma figura, ou os traços de uma tabela, dentro do recorte?"""
        folha, area = self.documento[pagina], pymupdf.Rect(area)
        imagens = [pymupdf.Rect(i["bbox"]) for i in folha.get_image_info()]
        if any((r & area).get_area() > 400 and r.get_area() < 0.6 * folha.rect.get_area() for r in imagens if r.intersects(area)):
            return True
        tracos = {tuple(round(v) for v in d["rect"]) for d in folha.get_drawings() if max(d["rect"].width, d["rect"].height) > 8 and d["rect"].height < 0.5 * folha.rect.height}
        dentro = [r for r in map(pymupdf.Rect, tracos) if area.x0 - 2 <= r.x0 and r.x1 <= area.x1 + 2 and area.y0 - 2 <= r.y0 and r.y1 <= area.y1 + 2]
        return len(dentro) >= 4

    def imagem(self, pagina, area):
        """O PNG do recorte, sem a marca d'água e sem a marca da resposta certa."""
        folha = self.documento[pagina]
        if pagina not in self._prontas:
            _sem_marca_dagua(self.documento, folha)
            _sem_a_resposta(folha)
            self._prontas.add(pagina)
        return folha.get_pixmap(clip=area, dpi=150).tobytes("png")


def _embaralhado(texto):
    """"Con nsidere a bacia a hidrográfica d delimitada pela a linha": o PDF repete a letra em que corta a palavra."""
    repetidas = len(re.findall(r"([^\W\d_])\s+\1", texto, re.I))
    return repetidas >= 8 and repetidas > 0.2 * len(texto.split()) or re.search(r"([^\W\d_])\1{3,}", texto) is not None


# "§êí¶£Üü#Ü ¶ûÜ °†•%üéîÜ": a fonte da prova dá a cada letra o código de outra. "Coppola...¶" e "NÃÃÃO" estão impressos assim.
TROCADAS = r"(?:[^\W\d_][^\w\s]*[£¤¥†‡]|[¶£¤¥†‡][^\w\s]*[^\W\d_]|[^\W\d_\x00-\x7f]¶|(?!(.)\1\1)[À-ÿ]{3})"

# O que não é letra em fonte nenhuma: pedaços de chaves e parênteses grandes, códigos que só a fonte da prova sabe desenhar
# e a barra da fração longe do número de cima ("³ 4 ⁄").
_SEM_LETRA = re.compile(bancas._ILEGIVEL.pattern + r"|[\x00-\x08\x0b-\x1f\x7f-\x9f\ue000-\uf8ff\ufffc]|" + TROCADAS + r"|(?:^|(?<=\s))\u2044")


def _sem_leitura(texto):
    """Onde está o primeiro sinal que não se lê, ou a primeira fração que perdeu o traço, ou None."""
    sinal, fracao = _SEM_LETRA.search(texto), formulas.fracao_sublinhada(texto)
    return min((n for n in (sinal and sinal.start(), fracao) if n is not None), default=None)


def _legivel(enunciado):
    """O começo do enunciado, até a primeira linha com um sinal que não se lê."""
    linhas = []
    enunciado = re.sub(r"[ \t]*\[figura \d+\][ \t]*", "", enunciado)
    ruim = _sem_leitura(enunciado)
    for linha in enunciado.split("\n"):
        if ruim is not None and ruim <= len(linha):
            comeco = re.split(r"(?<=[.;:?!])\s", linha[:ruim])[:-1]
            linhas += [" ".join(comeco)] if comeco else []
            break
        linhas.append(linha)
        ruim = None if ruim is None else ruim - len(linha) - 1
    junto = "\n".join(l for l in linhas if l.strip()).strip()
    if _embaralhado(junto):
        return ""
    return junto if junto.count("**") % 2 == 0 else junto + "**"


# "a figura a seguir", "a tabela abaixo". O "quadro clínico apresentado" é do paciente, e não um desenho.
CITA_FIGURA = re.compile(
    r"\b(?:figuras?|tabelas?|gr[áa]ficos?|imagem|imagens|diagramas?|esquemas?|fluxogramas?|organogramas?|charges?|cartuns?|tirinhas?|tiras?|quadrinhos?|planilhas?|mapas?"
    r"|plantas?|ilustra[çc][õo]es|ilustra[çc][ãa]o|circuitos?|fotografias?|fotos?|tel[ae]s?|croquis?|desenhos?|quadros?(?! (?:cl[íi]nic|de |semelhant|cl[áa]ssic|patol|sintom|h?ip[óo]|sugest|(?:hipot[ée]tico |jur[íi]dico |f[áa]tico |descrito )?(?:acima )?apresentad)))"
    r"(?! (?:lhe|foi|declarad|conter|cont[ée]m|chamad|denominad|criad|com as? seguintes?|definid|que (?:possu|tem|cont)))"
    r"(?: (?!de )\w+){0,2} (?:abaixo|a seguir|seguintes?|ao lado|acima|apresentad[ao]s?|mostrad[ao]s?|ilustrad[ao]s?|anterior(?:es)?)\b(?! cl[íi]nic)", re.I)  # fmt: skip


def falta_a_figura(enunciado, tem_figura):
    """A questão fala de uma figura ("o gráfico abaixo") que ela não mostra: nem nela, nem no texto de apoio."""
    return not tem_figura and "[figura" not in enunciado and IMPRESSA not in enunciado and CITA_FIGURA.search(re.sub(r"[*_]", "", enunciado).replace("\n", " ")) is not None


def _sem_nada(alternativas):
    """Alguma alternativa ficou vazia ou só com o ponto final: era uma fórmula desenhada. Na pergunta sobre um sinal
    (“o operador que junta textos em PHP”), o ponto é a resposta, e as outras também são sinais."""
    if any(re.fullmatch(r"[^\w\s]+", a.strip()) and not re.fullmatch(r"[.*_\s]+", a) for a in alternativas):
        return False
    return any(not a.strip(" .\n") for a in alternativas)


def _iguais(alternativas):
    """Duas contas ou fórmulas iguais: perderam na leitura o que as diferencia. Com palavras ("I e III, apenas."), a prova
    imprimiu mesmo duas vezes a mesma alternativa, e o texto vale."""
    nuas = [re.sub(r"\s", "", a) for a in alternativas]
    return any(nuas.count(n) > 1 and not re.search(r"[^\W\d_]{3}", a) and re.search(r"\d|[^\w.,;:()–—-]", n) for n, a in zip(nuas, alternativas))


def precisa_da_imagem(enunciado, alternativas, tem_figura=True):
    """O texto não basta para entender a questão, e ela ainda não mostra a prova impressa."""
    if falta_a_figura(enunciado, tem_figura):
        return True
    if bancas._ILEGIVEL.search(enunciado + "".join(alternativas)) or "\ufffc" in enunciado + "".join(alternativas):  # o lugar de um objeto
        return True
    if IMPRESSA in enunciado:
        return False
    if any(_sem_leitura(t) is not None for t in (enunciado, *alternativas)):
        return True
    if formulas.colunas_misturadas(enunciado) is not None or formulas.desmontada(enunciado, *alternativas) or formulas.fracoes_desfeitas(alternativas) or any(formulas.em_pedacos(a) for a in alternativas):
        return True
    if _sem_nada(alternativas):
        return True
    nuas = [re.sub(r"[*_\s]", "", a).lower() for a in alternativas]
    return len(set(nuas)) < len(nuas) and not any("[figura" in a for a in alternativas)


def com_a_imagem(enunciado, alternativas, quantas):
    """(enunciado, alternativas) da questão que passa a mostrar a página impressa."""
    marcas = "\n".join(f"[figura {k}]" for k in range(1, quantas + 1))
    letras = LETRAS[: len(alternativas)]
    limpas = not _sem_nada(alternativas) and not _iguais(alternativas) and not formulas.fracoes_desfeitas(alternativas) and all(a.strip() and _sem_leitura(a) is None and "[figura" not in a and not formulas.desmontada(a) and not formulas.em_pedacos(a) for a in alternativas)
    novas = list(alternativas) if limpas else [f"Alternativa {letra} da figura" for letra in letras]
    colunas = formulas.colunas_misturadas(enunciado)
    enunciado = enunciado[:colunas].strip() if colunas else enunciado
    comeco = formulas.ate_a_formula(_legivel(enunciado)) if formulas.desmontada(enunciado) else _legivel(enunciado)
    return "\n".join(p for p in (comeco, IMPRESSA, marcas) if p), novas


TEXTO_IMPRESSO = "O texto, como está na prova impressa:"
_SO_SINAIS = re.compile(r"^(?=(?:[^\ufffd]*\ufffd){2})[\ufffd\W_]*(?:[A-Za-zÀ-ÿ]{1,2}[\ufffd\W_]+)*[A-Za-zÀ-ÿ]{0,2}[\W_]*$")


def texto_como_impresso(documento, itens, conteudo, imagens, recortar):
    """(conteúdo, imagens) do texto de apoio. Com uma fórmula quebrada ou um sinal que o PDF não diz qual é, o texto mostra
    também o recorte da página. Um título que é só sinais trocados ("���B��") sai."""
    if "\ufffd" in conteudo:
        conteudo = "\n".join(l for l in conteudo.split("\n") if not _SO_SINAIS.match(l)).strip()
    if not recortar or not (bancas._ILEGIVEL.search(conteudo) or re.search(TROCADAS, conteudo) or formulas.quebrado(conteudo)):
        return conteudo, imagens
    recortes = [recortar(documento, area) for area in areas_impressas(documento, itens)]
    if not recortes:
        return conteudo, imagens
    comeco = formulas.ate_a_formula(_legivel(conteudo)) if formulas.quebrado(conteudo) else _legivel(conteudo)
    marcas = "\n".join(f"[figura {k}]" for k in range(1, len(recortes) + 1))
    return "\n".join(p for p in (comeco.strip(), TEXTO_IMPRESSO, marcas) if p), recortes


def areas_impressas(documento, itens):
    """Onde estão impressas estas linhas e figuras, uma área por coluna de cada página, com as fórmulas desenhadas no meio."""
    from programa.regras import pdf

    grupos = []  # (página, coluna, itens)
    for i in itens:
        if grupos and grupos[-1][:2] == (i.pagina, i.coluna):
            grupos[-1][2].append(i)
        else:
            grupos.append((i.pagina, i.coluna, [i]))
    areas = []
    for pagina, coluna, daqui in grupos:
        folha = documento[pagina]
        meio = folha.rect.width / 2
        x0, x1 = {0: (0, meio + 6), 1: (meio - 6, folha.rect.width)}.get(coluna, (0, folha.rect.width))
        x0, x1 = min([x0] + [i.x0 for i in daqui]), max([x1] + [i.x1 for i in daqui])
        area = pymupdf.Rect(min(i.x0 for i in daqui), min(i.y0 for i in daqui), max(i.x1 for i in daqui), max(i.y1 for i in daqui))
        de, ate = area.y0, area.y1
        impressos = [pymupdf.Rect(w[:4]) for w in folha.get_text("words")] + [d["rect"] for d in folha.get_drawings()] + [pymupdf.Rect(m["bbox"]) for m in folha.get_image_info()]
        for r in impressos:
            if r.x0 >= x0 and r.x1 <= x1 and de - 1 <= (r.y0 + r.y1) / 2 <= ate + 1 and r.height < 0.5 * folha.rect.height:
                area |= r
        if areas and areas[-1].pagina == pagina and areas[-1].coluna == coluna:
            areas[-1] = pdf.Figura(pagina, *(areas[-1].retangulo | area), coluna)
        else:
            areas.append(pdf.Figura(pagina, *area, coluna))
    return areas


def alternativas_da_figura(con, banca):
    """A questão que já mostra a prova impressa não precisa do que não se lê: as alternativas vazias ou iguais passam a ser as da
    figura, e o enunciado em texto vai só até o primeiro sinal sem letra."""
    mudancas = []
    for q in con.execute(
        """SELECT codigo, tipo, enunciado FROM questao WHERE externa LIKE ? AND tipo = 'multipla' AND alterada_em = criada_em
           AND instr(enunciado, ?) > 0""", (f"{banca}:%", IMPRESSA)):  # fmt: skip
        alternativas = [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (q["codigo"],))]
        texto, resto = q["enunciado"].split(IMPRESSA, 1)
        novo = "\n".join(p for p in (_legivel(texto), IMPRESSA + resto) if p) if _sem_leitura(texto) is not None else q["enunciado"]
        ruins = _sem_nada(alternativas) or _iguais(alternativas) or any(_sem_leitura(a) is not None for a in alternativas)
        if ruins and not any("[figura" in a for a in alternativas):
            alternativas = [f"Alternativa {letra} da figura" for letra in LETRAS[: len(alternativas)]]
        elif novo == q["enunciado"]:
            continue
        mudancas.append((q["codigo"], q["tipo"], novo, alternativas))
    with gravacao(con):
        for codigo, tipo, enunciado, alternativas in mudancas:
            imagens = [r[0] for r in con.execute("SELECT arquivo FROM imagem WHERE questao = ? ORDER BY ordem", (codigo,))]
            con.executemany("UPDATE alternativa SET texto = ? WHERE questao = ? AND letra = ?", [(a, codigo, letra) for letra, a in zip(LETRAS, alternativas)])
            con.execute("UPDATE questao SET enunciado = ?, impressao = ? WHERE codigo = ?", (enunciado, impressao(tipo, enunciado, alternativas + imagens), codigo))
    return len(mudancas)


def _impressa(fontes, banca, arquivo, baixadas=None):
    """O PDF da prova. O das bancas baixadas à mão continua na pasta em que você o guardou, e a leitura diz qual é."""
    caminho, lida = Path(fontes) / banca / arquivo, Path(fontes) / banca / "lidas" / f"{arquivo}.json"
    if caminho.is_file() or not lida.is_file():
        return caminho
    prova = json.loads(lida.read_text(encoding="utf8"))
    return Path(baixadas or Path.home() / "Documents" / "provas-baixadas") / str(prova.get("banca") or banca) / str(prova.get("arquivo") or arquivo)


def trocar(con, pasta, fontes, banca, avisar=bancas._calado):
    """Troca pela imagem impressa as questões da banca que têm sinais ilegíveis, a fórmula desmontada, ou duas alternativas
    que ficaram iguais porque a diferença entre elas não é texto."""
    resumo = {"ilegiveis": 0, "trocadas": 0, "provas": 0, "mudadas_por_voce": 0, "nao_achadas": 0, "sem_desenho": 0}
    relatorio, por_prova = defaultdict(list), defaultdict(list)
    for q in con.execute(
        """SELECT q.codigo, q.externa, q.tipo, q.enunciado, q.alterada_em != q.criada_em AS mudada,
                  COALESCE((SELECT group_concat(texto, char(31)) FROM alternativa WHERE questao = q.codigo), '') AS juntas,
                  EXISTS (SELECT 1 FROM imagem i WHERE i.questao = q.codigo OR i.texto = q.texto) AS com_figura
           FROM questao q WHERE q.externa LIKE ? AND q.tipo = 'multipla'""", (f"{banca}:%",)):  # fmt: skip
        if precisa_da_imagem(q["enunciado"], q["juntas"].split(chr(31)), q["com_figura"]):
            por_prova[q["externa"].split(":", 1)[1].rsplit("#", 1)[0]].append(q)
    mudancas = []
    for k, (arquivo, questoes) in enumerate(sorted(por_prova.items()), 1):
        avisar(0.9 * k / len(por_prova), f"Recortando: {k} de {len(por_prova)} provas")
        resumo["ilegiveis"] += len(questoes)
        caminho = _impressa(fontes, banca, arquivo)
        numeros = [int(e.rsplit("#", 1)[1]) for (e,) in con.execute("SELECT externa FROM questao WHERE externa LIKE ?", (f"{banca}:{arquivo}#%",)) if e.rsplit("#", 1)[1].isdigit()]
        prova = Prova(pymupdf.open(caminho), banca, numeros) if caminho.is_file() else None
        for q in questoes:
            numero = q["externa"].rsplit("#", 1)[1]
            if q["mudada"]:
                resumo["mudadas_por_voce"] += 1
                relatorio[arquivo].append(f"questão {numero}: você mudou a questão; ficou como está")
                continue
            areas = prova.regioes(int(numero)) if prova and numero.isdigit() else []
            alternativas = [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (q["codigo"],))]
            if not areas or not set(prova.letras(areas)) >= set(LETRAS[: len(alternativas)]):  # um recorte sem todas as alternativas não serve
                resumo["nao_achadas"] += 1
                relatorio[arquivo].append(f"questão {numero}: não achei a questão na prova impressa; ficou como está")
                continue
            if not precisa_da_imagem(q["enunciado"], alternativas) and not any(prova.tem_desenho(n, area) for n, area in areas):
                resumo["sem_desenho"] += 1
                relatorio[arquivo].append(f"questão {numero}: ela cita uma figura que não está junto dela na prova; ficou como está")
                continue
            imagens = [arquivos.guardar(pasta, prova.imagem(n, area), "png") for n, area in areas]
            enunciado, novas = com_a_imagem(q["enunciado"], alternativas, len(imagens))
            mudancas.append((q["codigo"], q["tipo"], enunciado, novas, imagens))
            relatorio[arquivo].append(f"questão {numero}: agora com a imagem da prova impressa")
        resumo["provas"] += 1
    resumo["trocadas"] = len(mudancas)
    avisar(0.95, "Gravando")
    with gravacao(con):
        for codigo, tipo, enunciado, alternativas, imagens in mudancas:
            con.executemany("UPDATE alternativa SET texto = ? WHERE questao = ? AND letra = ?", [(a, codigo, letra) for letra, a in zip(LETRAS, alternativas)])
            con.execute("UPDATE questao SET enunciado = ?, impressao = ? WHERE codigo = ?",
                        (enunciado, impressao(tipo, enunciado, alternativas + imagens), codigo))  # fmt: skip
            con.execute("DELETE FROM imagem WHERE questao = ? AND lugar IN ('enunciado', 'alternativa')", (codigo,))
            con.executemany("INSERT INTO imagem (arquivo, descricao, lugar, questao, ordem) VALUES (?, ?, 'enunciado', ?, ?)",
                            [(nome, bancas.DESCRICAO_DA_IMAGEM, codigo, k) for k, nome in enumerate(imagens)])  # fmt: skip
    resumo["so_alternativas"] = alternativas_da_figura(con, banca)
    avisar(1, "Pronto")
    return resumo, sorted(relatorio.items())
