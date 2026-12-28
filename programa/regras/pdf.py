"""Leitura de PDF de prova: linhas na ordem de leitura, com marcas simples, e figuras.

É a parte de baixo do leitor de provas (importar.md, critérios 1 a 3): não sabe o que é questão.
Cada banca tem um leitor por cima (por exemplo, `programa/fontes/fgv.py`).

- Cabeçalho e rodapé que se repetem nas páginas saem do texto e ficam em `repetidas`.
- Duas colunas: lê a da esquerda, depois a da direita. O que ocupa a largura toda separa faixas.
- Marcas: **negrito**, *itálico*, __sublinhado__ (traço desenhado embaixo da palavra) e
  sobrescrito em caracteres próprios (m², 10⁻³).
- Figura: imagem, ou desenho com várias partes (tabela, gráfico, circuito). O texto que fica dentro
  da figura vai junto com ela, no recorte.
"""

import copy
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import pymupdf

from programa.regras import escondido, letras_perdidas, linhas_de_programa, sinais, titulos_colados  # noqa: F401 (escondido: muda como as páginas dizem o texto)

NEGRITO, ITALICO, SOBRESCRITO = 16, 2, 1
FAIXA = 0.085  # parte de cima e de baixo da página onde ficam cabeçalho e rodapé
_SOBRE = dict(zip("0123456789+-−=()niao", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ⁿⁱªº"))


@dataclass
class Linha:
    pagina: int
    x0: float
    y0: float
    x1: float
    y1: float
    texto: str  # com marcas
    simples: str  # sem marcas
    tamanho: float
    negrito: bool  # a linha toda em negrito
    coluna: int = -1  # 0, 1, ou -1 para a largura toda
    recuo: float = 0.0  # distância da margem da coluna
    vao: int = 0  # espaços no começo da linha, ou depois do número dela: o recuo de um programa de computador

    figura = False


@dataclass
class Figura:
    pagina: int
    x0: float
    y0: float
    x1: float
    y1: float
    coluna: int = -1

    figura = True

    @property
    def retangulo(self):
        return pymupdf.Rect(self.x0, self.y0, self.x1, self.y1)


@dataclass
class Leitura:
    itens: list = field(default_factory=list)  # Linha e Figura, na ordem de leitura
    repetidas: list = field(default_factory=list)  # (texto, "topo" ou "rodape") do cabeçalho e do rodapé
    paginas: int = 0
    com_texto: bool = True


def _branco(cor):
    return cor is not None and all(c > 0.92 for c in cor)


def _sobrescrito(texto):
    limpo = texto.strip()
    if limpo.strip("()") and all(c in _SOBRE for c in limpo):
        return "".join(_SOBRE[c] for c in limpo)
    return None


def _estilo(span, sublinhados):
    fonte = span["font"].lower()
    negrito = bool(span["flags"] & NEGRITO) or any(p in fonte for p in ("bold", "black", "heavy", "semibold"))
    italico = bool(span["flags"] & ITALICO) or "italic" in fonte or "oblique" in fonte
    x0, _, x1, y1 = span["bbox"]
    largura = max(1.0, x1 - x0)
    sublinhado = any(
        y1 - 3.5 <= s.y0 <= y1 + 2.5 and (min(x1, s.x1) - max(x0, s.x0)) / largura > 0.6 for s in sublinhados
    )
    return negrito, italico and not negrito, sublinhado


def _com_marcas(pedacos):
    """[(texto, (negrito, italico, sublinhado))] -> texto com marcas, juntando pedaços de mesmo estilo."""
    juntos = []
    for texto, estilo in pedacos:
        if juntos and juntos[-1][1] == estilo:
            juntos[-1][0] += texto
        else:
            juntos.append([texto, estilo])
    saida = []
    for texto, (negrito, italico, sublinhado) in juntos:
        miolo = texto.strip()
        if not miolo or not (negrito or italico or sublinhado):
            saida.append(texto)
            continue
        antes, depois = texto[: len(texto) - len(texto.lstrip())], texto[len(texto.rstrip()) :]
        if sublinhado:
            miolo = f"__{miolo}__"
        if italico:
            miolo = f"*{miolo}*"
        if negrito:
            miolo = f"**{miolo}**"
        saida.append(antes + miolo + depois)
    return "".join(saida)


def _marca(r):
    return tuple(round(v / 2) for v in (r.x0, r.y0, r.x1, r.y1))


def _enfeites(doc):
    """Desenhos que se repetem no mesmo lugar em boa parte das páginas: enfeite da diagramação, como
    o cabeçalho. Figura de questão não se repete. Só os maiores que um traço contam."""
    if doc.page_count < 4:
        return set()
    vezes = Counter()
    for pagina in doc:
        vezes.update({_marca(d["rect"]) for d in pagina.get_drawings() if d["rect"].width > 20 and d["rect"].height > 20})
    minimo = max(3, int(doc.page_count * 0.3))
    return {m for m, n in vezes.items() if n >= minimo}


def _imagens_repetidas(doc):
    """Imagens que aparecem em boa parte das páginas (logotipo do cabeçalho): não são figura de questão."""
    if doc.page_count < 4:
        return set()
    vezes = Counter()
    for pagina in doc:
        vezes.update({i["xref"] for i in pagina.get_image_info(xrefs=True) if i["xref"]})
    minimo = max(3, int(doc.page_count * 0.3))
    return {x for x, n in vezes.items() if n >= minimo}


def _sublinha(risco, palavras):
    """O risco vai do começo da primeira ao fim da última das palavras logo acima dele, como um sublinhado."""
    em_cima = [p for p in palavras if p[1] < risco.y0 - 3 and risco.y0 - 2 < p[3] < risco.y0 + 6 and risco.x0 - 1 < (p[0] + p[2]) / 2 < risco.x1 + 1]
    return bool(em_cima) and abs(min(p[0] for p in em_cima) - risco.x0) <= 3 and -2 <= max(p[2] for p in em_cima) - risco.x1 <= 6


def _titulos_de_questao(palavras):
    """O lugar das linhas que só dizem "QUESTÃO 19"."""
    linhas = {}
    for x0, y0, x1, y1, texto, bloco, linha, _ in palavras:
        linhas.setdefault((bloco, linha), []).append((x0, y0, x1, y1, texto))
    return [l[0] for l in linhas.values() if len(l) == 2 and l[0][4].upper() == "QUESTÃO" and l[1][4].isdigit()]


def _completa_a_frase(risco, palavras):
    """"o nível de contaminação em ________, enquanto": o risco encosta numa palavra da mesma linha, e não há letra em cima dele."""
    if risco.width > 260:
        return False
    na_linha = [p for p in palavras if p[4].strip() and p[3] - 6 <= risco.y0 <= p[3] - 0.5]  # o vão da lacuna também conta como "palavra"
    if any(min(p[2], risco.x1) - max(p[0], risco.x0) > 1.5 for p in na_linha):
        return False
    return any(-3 <= risco.x0 - p[2] <= 8 or -3 <= p[0] - risco.x1 <= 8 for p in na_linha)


def _da_ultima_alternativa(r, palavras):
    """O desenho no pé da página que está ao lado de um "(E)" é a alternativa, e não enfeite do rodapé."""
    return any(re.fullmatch(r"\([A-E]\)", w[4]) and -8 <= r.y0 - w[1] and r.y1 - w[1] <= 45 and 0 <= r.x0 - w[2] <= 60 and r.width <= 220 for w in palavras)


def _tracos_e_desenhos(pagina, altura, enfeites=frozenset()):
    """Separa traços horizontais finos (sublinhados ou linhas soltas) dos outros desenhos."""
    tracos, desenhos = [], []
    pedacos = list(_pedacos_dos_desenhos(pagina.get_drawings()))
    palavras = pagina.get_text("words") if pedacos else []
    titulos = _titulos_de_questao(palavras)
    for d, r in pedacos:
        if enfeites and _marca(r) in enfeites:
            continue
        if r.height <= 20 and any(t[0] - 12 <= r.x0 and r.x1 <= t[0] + pagina.rect.width / 2 and t[1] - 10 <= r.y0 and r.y1 <= t[3] + 8 for t in titulos):
            continue  # a caixinha do título "QUESTÃO 19" e o risco que vai dela ao fim da coluna: não é lacuna nem figura
        if r.y1 < altura * FAIXA or r.y0 > altura * (1 - FAIXA) and not _da_ultima_alternativa(r, palavras):  # na primeira ou na última linha da página
            if r.y1 < altura * 0.04 or r.y0 > altura * 0.96 or r.height > 9 or r.width > pagina.rect.width / 2:
                continue  # enfeite de cabeçalho e rodapé
            if r.width > 60:  # mais comprido que seta ou intervalo: só serve se for um sublinhado, ou a lacuna de uma frase
                if r.height > 2.6 or not (_sublinha(r, palavras) or _completa_a_frase(r, palavras)):
                    continue
        if d.get("fill") is not None and _branco(d.get("fill")) and d.get("color") is None:
            continue  # fundo branco atrás das letras das alternativas
        if d.get("fill") is None and d.get("color") is not None and _branco(d.get("color")):
            continue  # contorno branco: não aparece no papel (o do vão entre as colunas juntava a página numa figura)
        if r.width > pagina.rect.width * 0.9 and r.height > pagina.rect.height * 0.9:
            continue  # moldura ou fundo da página inteira (marcas de corte da gráfica)
        largura, alto = pagina.rect.width, pagina.rect.height
        if r.x0 < -3 or r.y0 < -3 or r.x1 > largura + 3 or r.y1 > alto + 3:
            continue  # enfeite que sai da página (sangria da gráfica): figura de questão fica dentro dela
        sem_fundo = d.get("fill") is None or _branco(d.get("fill"))
        if sem_fundo and r.width > largura * 0.75 and r.height > alto * 0.75:
            continue  # moldura em volta das colunas
        if r.width <= 3 and (r.height > alto * 0.4 or r.height > alto * 0.25 and abs((r.x0 + r.x1) / 2 - largura / 2) < 4):
            continue  # linha entre as colunas, ou a barra da moldura da página
        if 10 <= r.height <= 34 and r.width > largura * 0.8 and titulos_colados.e_titulo(" ".join(p[4] for p in palavras if r.contains(pymupdf.Point((p[0] + p[2]) / 2, (p[1] + p[3]) / 2)))):
            continue  # a faixa do título "CONHECIMENTOS ESPECÍFICOS": encostava na tabela de baixo
        if r.height <= 2.6 and r.width > 2:
            tracos.append(r)
        elif r.width > 1 or r.height > 1:
            tipos = {i[0] for i in d["items"]}
            fundo = tipos == {"re"} and d.get("color") is None and _claro(d.get("fill"))
            desenhos.append((r, tipos | ({"fundo"} if fundo else set())))
    return tracos, desenhos


def _riscos_soltos(itens):
    """Várias lacunas ("_____") desenhadas num caminho só: riscos deitados, cada um num lugar da linha. Os de uma
    tabela ou de um gráfico têm todos o mesmo começo e o mesmo fim."""
    if any(i[0] != "l" or abs(i[1].y - i[2].y) > 0.5 or abs(i[1].x - i[2].x) < 12 for i in itens):
        return False
    lugares = {(round(min(i[1].x, i[2].x)), round(max(i[1].x, i[2].x))) for i in itens}
    return len(lugares) == len(itens)


def _pedacos_dos_desenhos(desenhos):
    """[(desenho, retângulo)]. Um desenho feito só de réguas finas (a do alto e a de baixo da coluna num
    caminho só, ou a linha entre as colunas com um pontinho no canto da página) vira uma régua por vez:
    o retângulo dele, a coluna inteira, não é figura."""
    for d in desenhos:
        itens = d["items"]
        if len(itens) > 1 and all(i[0] == "re" and (i[1].height <= 2.6 or i[1].width <= 3) for i in itens):
            for i in itens:
                yield d, pymupdf.Rect(i[1])
        elif len(itens) > 1 and _riscos_soltos(itens):
            for i in itens:
                yield d, pymupdf.Rect(min(i[1].x, i[2].x), i[1].y, max(i[1].x, i[2].x), i[2].y)
        else:
            yield d, d["rect"]


def _claro(cor):
    """Cinza claro ou outra cor clara de preenchimento (fundo de destaque atrás do texto). Também a cor
    de marca-texto (amarelo, verde, rosa), que deixa a letra preta legível: há provas publicadas com a
    alternativa certa marcada assim. Vermelho e azul fortes, não."""
    if cor is None or len(cor) != 3:
        return cor is not None and all(c > 0.7 for c in cor)
    return all(c > 0.7 for c in cor) or 0.299 * cor[0] + 0.587 * cor[1] + 0.114 * cor[2] >= 0.4


def _fundo_de_paragrafo(g, partes, linhas):
    """Caixa de destaque: só retângulos de cor clara, com um parágrafo por cima (cada linha começa junto
    da margem da caixa e não tem vão no meio, como no comando da questão sombreado). Uma tabela com
    linhas coloridas tem células lado a lado, ou números no meio da caixa, e continua figura."""
    if not partes or not all("fundo" in k for k in partes):
        return False
    dentro = [l for l in linhas if g.contains(pymupdf.Point((l.x0 + l.x1) / 2, (l.y0 + l.y1) / 2))]
    if not dentro:
        return False
    fileiras = {}
    for l in dentro:
        fileiras.setdefault(round((l.y0 + l.y1) / 4), []).append(l)  # mesma altura, com folga de 2 pontos
    for pedacos in fileiras.values():
        pedacos.sort(key=lambda l: l.x0)
        # Pedaços que se encostam são a mesma linha (PDF impresso em faixas); com vão, outra célula. O vão
        # depois da letra da alternativa ("B)" e o texto recuado) não conta.
        if any(b.x0 - a.x1 > 6 and not (n == 0 and a.width < 16 and b.x0 - a.x1 < 16) for n, (a, b) in enumerate(zip(pedacos, pedacos[1:]))):
            return False
        if pedacos[0].x0 - g.x0 > 25:
            return False  # o parágrafo começa junto da margem da caixa; número no meio dela é célula de tabela
    return True


def _juntar(retangulos, folga):
    """Junta os retângulos que se tocam (com folga), até não sobrar par que se toque.

    Varre da esquerda para a direita: só compara com os que começam antes de o atual acabar. Uma
    capa com mil desenhos fica rápida."""
    grupos = [pymupdf.Rect(r) for r in retangulos]
    while True:
        grupos.sort(key=lambda r: r.x0)
        pai = list(range(len(grupos)))

        def raiz(i):
            while pai[i] != i:
                pai[i] = pai[pai[i]]
                i = pai[i]
            return i

        cantos = [(r.x0, r.y0, r.x1, r.y1) for r in grupos]  # números soltos: com milhares de desenhos, perguntar a cada retângulo demora minutos
        for i, a in enumerate(cantos):
            x0, y0, x1, y1 = a[0] - folga, a[1] - folga, a[2] + folga, a[3] + folga
            cheio, dele = x0 < x1 and y0 < y1, raiz(i)
            for j in range(i + 1, len(cantos)):
                bx0, by0, bx1, by1 = cantos[j]
                if bx0 > x1:
                    break
                if pai[j] == dele or by0 > y1 + 0.01 or by1 < y0 - 0.01 and by0 < y0 - 0.01:
                    continue
                if bx0 >= bx1 or by0 >= by1:
                    toca = pymupdf.Rect(x0, y0, x1, y1).contains(pymupdf.Point(bx0, by0))
                else:
                    toca = cheio and x0 < bx1 and by0 < y1 and y0 < by1 and bx0 < x1
                if toca:
                    pai[raiz(j)] = dele
        juntos = {}
        for i, r in enumerate(grupos):
            k = raiz(i)
            juntos[k] = juntos[k] | r if k in juntos else pymupdf.Rect(r)
        if len(juntos) == len(grupos):
            return [juntos[k] for k in sorted(juntos)]
        grupos = list(juntos.values())


def _grosso(r):
    """Uma linha reta tem retângulo de largura (ou altura) zero, que o pymupdf trata como vazio."""
    r = pymupdf.Rect(r)
    if r.width < 1:
        r.x0, r.x1 = r.x0 - 0.5, r.x1 + 0.5
    if r.height < 1:
        r.y0, r.y1 = r.y0 - 0.5, r.y1 + 0.5
    return r


def _juntar_fatias(caixas, linhas, folha):
    """A figura que o PDF guarda em centenas de tirinhas encostadas, de menos de um ponto de altura cada uma. Sozinha, a
    tirinha parece risco; aqui a pilha delas vira uma caixa só. A pilha do fundo da página, com texto por cima, não conta."""

    def empilhar(caixas, a0, a1, b0, b1):
        pilhas = defaultdict(list)
        for c in caixas:
            pilhas[round(c[a0], 1), round(c[a1], 1)].append(c)
        prontas = []
        for pilha in pilhas.values():
            pilha.sort(key=lambda c: c[b0])
            grupo = []
            for c in pilha + [None]:
                if grupo and (c is None or c[b0] - max(g[b1] for g in grupo[-3:]) > 1):
                    if len(grupo) >= 4:
                        junta = list(grupo[0])
                        junta[b1] = max(g[b1] for g in grupo)
                        prontas.append(tuple(junta))
                    else:
                        prontas += grupo
                    grupo = []
                if c is not None:
                    grupo.append(c)
        return prontas

    deitadas = empilhar([tuple(r) for r in caixas], 0, 2, 1, 3)
    grandes = [pymupdf.Rect(c) for c in empilhar(deitadas, 1, 3, 0, 2) if c[2] - c[0] > 12 and c[3] - c[1] > 12]

    def do_fundo(r):
        if r.width < 0.6 * folha.width or r.height < 0.6 * folha.height:
            return False
        return sum(l.width >= 150 and r.contains(pymupdf.Point((l.x0 + l.x1) / 2, (l.y0 + l.y1) / 2)) for l in linhas) >= 8

    return [r for r in grandes if not do_fundo(r)]


def _figuras(pagina, desenhos, tracos, altura, repetidas=frozenset(), de_fora=None):
    # Imagem que começa na faixa do cabeçalho é enfeite, a não ser que desça bem além dela sem
    # texto por cima: muitas provas cortam a figura em faixas, e a de cima pode começar no alto.
    # (Imagem de fundo atrás do texto da questão não conta: o texto dela se perderia.)
    imagens, linhas_da_pagina = [], None
    caixas = [pymupdf.Rect(i["bbox"]) for i in pagina.get_image_info(xrefs=True) if i["xref"] not in repetidas]
    fatias = [r for r in caixas if min(r.width, r.height) <= 12]
    if len(fatias) >= 4:
        linhas_da_pagina = [pymupdf.Rect(l["bbox"]) for b in pagina.get_text("dict")["blocks"] for l in b.get("lines", [])]
        fatias = _juntar_fatias(fatias, linhas_da_pagina, pagina.rect)
    for r in caixas + fatias:
        if r.width <= 12 or r.height <= 12 or r.y0 >= altura * (1 - FAIXA) and not _da_ultima_alternativa(r, pagina.get_text("words")):
            continue
        if r.y0 <= altura * FAIXA:
            if r.y1 <= altura * FAIXA + 8:
                continue
            if linhas_da_pagina is None:
                linhas_da_pagina = [pymupdf.Rect(l["bbox"]) for b in pagina.get_text("dict")["blocks"] for l in b.get("lines", [])]
            if any(r.contains(pymupdf.Point((l.x0 + l.x1) / 2, (l.y0 + l.y1) / 2)) for l in linhas_da_pagina):
                continue
        imagens.append(r)
    if imagens:
        if linhas_da_pagina is None:
            linhas_da_pagina = [pymupdf.Rect(l["bbox"]) for b in pagina.get_text("dict")["blocks"] for l in b.get("lines", [])]
        meio = pagina.rect.width / 2
        imagens, do_fundo = _sem_o_fundo_em_faixas(imagens, linhas_da_pagina, pagina.rect)
        imagens = [_onde_nao_ha_texto(_sem_a_outra_coluna(r & pagina.rect, linhas_da_pagina, meio), linhas_da_pagina, meio,
                                      not pagina.rect.contains(r)) for r in imagens]  # fmt: skip
        imagens = [r for r in imagens if r is not None] + (_desenhos_do_fundo(pagina, do_fundo, linhas_da_pagina) if do_fundo else [])
    # Desenho que vira figura: tem curva, ou três partes ou mais, juntas. Um retângulo sozinho é só fundo
    # ou moldura. Os traços finos (eixos, linhas de tabela) ligam as partes, mas não contam como parte:
    # um sublinhado dentro de uma moldura não faz dela uma figura.
    # Uma caixa baixa (menos de 16 pontos) com texto dentro é rótulo, como "Questão 1" numa moldura.
    # A linha da largura da página (régua do alto ou de baixo) não liga as partes de uma figura.
    pecas = [(_grosso(r), k, False) for r, k in desenhos] + [
        (_grosso(t), {"l"}, True) for t in tracos if t.width < pagina.rect.width * 0.7]
    palavras = None
    if any(r.height < 20 for r in imagens):
        # Faixa baixa (imagem de fundo) com texto por cima também é rótulo, como um "Questão 1" sobre uma faixa cinza.
        palavras = pagina.get_text("words")
        imagens = [r for r in imagens if r.height >= 20 or not any(
            r.contains(pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)) for w in palavras)]  # fmt: skip
    pecas = _sem_a_moldura_do_texto(pagina, pecas)
    grupos, linhas_do_texto, letras = [], None, []
    for g in _juntar_por_coluna(pagina, [p for p, _, _ in pecas], 3):
        partes = [k for r, k, traco in pecas if not traco and g.contains(r)]
        curvas = any("c" in k or "qu" in k for k in partes)
        if (len(partes) >= 3 or curvas) and g.width > 15 and g.height > 10:
            if all("fundo" in k for k in partes):
                if linhas_do_texto is None:
                    linhas_do_texto = [pymupdf.Rect(l["bbox"]) for b in pagina.get_text("dict")["blocks"] for l in b.get("lines", [])]
                if _fundo_de_paragrafo(g, partes, linhas_do_texto):
                    continue  # o texto por cima fica texto
            if g.height < 16 and not curvas:
                palavras = pagina.get_text("words") if palavras is None else palavras
                if any(g.contains(pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)) for w in palavras):
                    continue
            if g.height <= 45:  # a caixa em volta do título "LÍNGUA PORTUGUESA" também é rótulo
                palavras = pagina.get_text("words") if palavras is None else palavras
                if titulos_colados.e_titulo(" ".join(w[4] for w in palavras if g.contains(pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)))):
                    continue
            grupos.append(g)
        elif curvas and max(g.width, g.height) > 2:
            letras.append(g)
    if grupos:
        # Enfeite de fundo: linhas de texto passam por cima dele e saem dos lados. Numa figura de
        # verdade, o texto de dentro (rótulos, legendas) fica dentro dela.
        escritas = [(pymupdf.Rect(l["bbox"]), "".join(s["text"] for s in l["spans"]).strip()) for b in pagina.get_text("dict")["blocks"] for l in b.get("lines", [])]
        linhas = [r for r, _ in escritas]
        nomes = [(r, t.isdigit()) for r, t in escritas if t and not re.match(r"\W*[A-Ea-e]\s*\)|\d{1,3}\s*[.)]$", t)]
        grupos = [g for g in grupos if sum(1 for l in linhas if g.contains(pymupdf.Point((l.x0 + l.x1) / 2, (l.y0 + l.y1) / 2))
                                           and (l.x0 < g.x0 - 15 or l.x1 > g.x1 + 15)) < 3]  # fmt: skip
        letras += [g for g in grupos if min(g.width, g.height) < 16]
        grupos = [g if min(g.width, g.height) < 16 else _com_as_letras_desenhadas(g, letras, linhas) for g in grupos]
        grupos = [_com_os_nomes_da_beira(g, linhas, nomes) for g in grupos if not any(h is not g and h.contains(g) for h in grupos)]
    figuras = _juntar_por_coluna(pagina, imagens + grupos, 2)
    if de_fora is not None:
        de_fora += [g for g in letras if not any(f.contains(pymupdf.Point((g.x0 + g.x1) / 2, (g.y0 + g.y1) / 2)) for f in figuras)]
    return figuras


def _com_as_letras_desenhadas(figura, letras, linhas):
    """As medidas e os nomes ("8 m", "A") que o PDF traz como desenho, e não como letra, em volta da figura: soltos, cada um é pequeno
    demais para ser figura, e o recorte os deixava de fora. Param onde começa o texto de verdade."""
    def cobertas(area):
        return sum((l & area).get_area() > 0.2 * l.get_area() for l in linhas)

    maior, ja = pymupdf.Rect(figura), cobertas(figura)
    faltam, mudou = [g for g in letras if not maior.contains(g)], True
    while mudou:
        mudou = False
        for g in faltam:
            if max(g.x0 - maior.x1, maior.x0 - g.x1) <= 8 and max(g.y0 - maior.y1, maior.y0 - g.y1) <= 10 and cobertas(maior | g) == ja:
                maior |= g
                mudou = True
        faltam = [g for g in faltam if not maior.contains(g)]
    return maior


def _com_os_nomes_da_beira(figura, linhas, nomes=()):
    """O nome curto que começa fora do desenho e acaba dentro dele ("110 VAC" ao lado do circuito, "e (m)" na ponta do eixo) aparece
    inteiro na figura. `nomes`: (lugar, só algarismos) das linhas que não são a letra de uma alternativa nem o número de uma questão;
    o algarismo sozinho só vale embaixo ou em cima do desenho (o "0" da origem dos eixos)."""
    def dentro(l, r):
        return r.contains(pymupdf.Point((l.x0 + l.x1) / 2, (l.y0 + l.y1) / 2))

    maior = pymupdf.Rect(figura)
    for l in linhas:
        if dentro(l, figura) and l.width <= min(60, figura.width / 2) and l.height < 16:
            maior.x0, maior.x1 = min(maior.x0, l.x0), max(maior.x1, l.x1)
    nomes = [l for l, algarismos in nomes if not algarismos or figura.x0 + 3 < (l.x0 + l.x1) / 2 < figura.x1 - 3]
    for l in nomes:  # a ponta do eixo: o meio do nome fica fora do desenho, e um pedaço dele, dentro
        if not dentro(l, figura) and l.width <= 40 and l.height < 16 and min(l.x1, figura.x1) - max(l.x0, figura.x0) >= 3 and min(l.y1, figura.y1) - max(l.y0, figura.y0) >= 2:
            maior |= l
    return figura if any(dentro(l, maior) and not dentro(l, figura) and l not in nomes for l in linhas) else maior


def _juntar_por_coluna(pagina, pecas, folga):
    """Junta as figuras que se tocam. Mas a tirinha da coluna da esquerda, que passa uns pontos do meio, encostava na caixa do
    texto da direita: as duas viravam uma figura só, da largura da página, e o texto sumia dentro dela."""
    meio, juntas, linhas = pagina.rect.width / 2, _juntar(pecas, folga), None
    for g in juntas:
        if not (g.x0 < meio - 60 and g.x1 > meio + 60):
            continue
        dela = [p for p in map(pymupdf.Rect, pecas) if g.contains(p)]
        if any(min(meio - p.x0, p.x1 - meio) > 15 for p in dela):
            continue  # uma das partes ocupa mesmo as duas colunas
        if linhas is None:
            linhas = [pymupdf.Rect(l["bbox"]) for b in pagina.get_text("dict")["blocks"] for l in b.get("lines", [])]
        largas = [l for l in linhas if l.width >= 100]
        duas_colunas = (sum(l.x1 <= meio + 3 for l in largas) >= 5 and sum(l.x0 >= meio - 2 for l in largas) >= 5
                        and sum(l.x0 < meio - 10 and l.x1 > meio + 10 for l in largas) <= 0.1 * len(largas))  # fmt: skip
        com_texto = sum(l.width >= 150 and g.contains(pymupdf.Point((l.x0 + l.x1) / 2, (l.y0 + l.y1) / 2)) for l in linhas) >= 5
        if not duas_colunas and not com_texto:
            continue
        lados = [[p for p in dela if (p.x0 + p.x1) / 2 < meio], [p for p in dela if (p.x0 + p.x1) / 2 >= meio]]
        juntas = [r for r in juntas if r is not g] + [r for lado in lados for r in _juntar(lado, folga)]
    return juntas


def _sem_a_moldura_do_texto(pagina, pecas):
    """A moldura em volta de uma coluna inteira, ou das duas, encosta nas tabelas e figuras de dentro, e tudo parecia uma
    figura só: as questões de dentro sumiam. Se o conjunto é grande e tem muitas linhas largas de texto, a moldura sai da
    conta (os riscos da borda, e a caixa que tem o texto dentro); as tabelas e figuras de dentro continuam."""
    grandes = [g for g in _juntar_por_coluna(pagina, [p for p, _, _ in pecas], 3) if g.width > 200 and g.height > 100]
    if not grandes:
        return pecas
    linhas = [pymupdf.Rect(l["bbox"]) for b in pagina.get_text("dict")["blocks"] for l in b.get("lines", [])]
    largas = [l for l in linhas if l.width >= 150]

    def dentro(r):
        return sum(r.contains(pymupdf.Point((l.x0 + l.x1) / 2, (l.y0 + l.y1) / 2)) for l in largas)

    for g in grandes:
        if dentro(g) < 8:
            continue

        def e_moldura(r):
            if not g.contains(r):
                return False
            if r.width <= 3 and r.height >= 0.4 * g.height:
                return min(abs(r.x0 - g.x0), abs(r.x1 - g.x1)) <= 3 or r.height >= 0.9 * g.height
            if r.height <= 3 and r.width >= 0.4 * g.width:
                return min(abs(r.y0 - g.y0), abs(r.y1 - g.y1)) <= 3
            return r.height > 100 and dentro(r) >= 8

        pecas = [p for p in pecas if not e_moldura(p[0])]
    return pecas


def _sem_a_outra_coluna(r, linhas, meio):
    """A caixa de uma imagem recortada no PDF pode ser maior que a parte que aparece e invadir a outra
    coluna. Se duas ou mais linhas da outra coluna passam pela caixa e saem do outro lado dela, a caixa
    termina antes delas (senão, um "(A)" curto da outra coluna, todo dentro da caixa, some com a figura)."""
    if r.x0 < meio < r.x1:
        direita = [l for l in linhas if l.x0 >= meio - 6 and l.x0 < r.x1 and l.x1 > r.x1 + 15 and l.y1 > r.y0 and l.y0 < r.y1]
        esquerda = [l for l in linhas if l.x1 <= meio + 6 and l.x1 > r.x0 and l.x0 < r.x0 - 15 and l.y1 > r.y0 and l.y0 < r.y1]
        if len(direita) >= 2 and r.x0 < meio - 30:
            r = pymupdf.Rect(r.x0, r.y0, min(l.x0 for l in direita) - 2, r.y1)
        elif len(esquerda) >= 2 and r.x1 > meio + 30:
            r = pymupdf.Rect(max(l.x1 for l in esquerda) + 2, r.y0, r.x1, r.y1)
    return r


def _sem_o_fundo_em_faixas(imagens, linhas, folha):
    """O fundo da página cortado em faixas (vinte ou trinta imagens da mesma largura, uma embaixo da outra): cada faixa
    parecia uma figura e levava o texto que está por cima dela. Devolve (as outras imagens, a área do fundo ou None)."""
    pilhas = defaultdict(list)
    for r in imagens:
        if r.width > 0.6 * folha.width:
            pilhas[round(r.x0), round(r.x1)].append(r)
    fora, fundo = set(), None
    for faixas in pilhas.values():
        faixas.sort(key=lambda r: r.y0)
        juntas = all(b.y0 - a.y1 < 2 for a, b in zip(faixas, faixas[1:]))
        tudo = pymupdf.Rect(faixas[0].x0, faixas[0].y0, faixas[0].x1, max(r.y1 for r in faixas))
        largas = sum(l.width >= 150 and tudo.contains(pymupdf.Point((l.x0 + l.x1) / 2, (l.y0 + l.y1) / 2)) for l in linhas)
        if len(faixas) >= 4 and juntas and tudo.height > 0.6 * folha.height and largas >= 8:
            fora.update(id(r) for r in faixas)
            fundo = tudo
    return [r for r in imagens if id(r) not in fora], fundo


def _desenhos_do_fundo(pagina, fundo, linhas):
    """Os gráficos que fazem parte do fundo: em cada coluna, os vãos altos entre as linhas de texto onde há algo impresso."""
    meio, achados = pagina.rect.width / 2, []
    # Os números de um eixo ("0,00210  0,00212  0,00214") são do gráfico, mesmo ocupando a coluna toda.
    numeros = [pymupdf.Rect(l["bbox"]) for b in pagina.get_text("dict")["blocks"] for l in b.get("lines", []) if not re.search(r"[^\W\d_]{3}", "".join(s["text"] for s in l["spans"]))]
    linhas = [l for l in linhas if l not in numeros]
    for lado in (lambda l: l.x1 <= meio + 6, lambda l: l.x0 >= meio - 6):
        largas = [l for l in linhas if lado(l) and l.width >= 150]
        if len(largas) < 5:
            continue
        x0, x1 = min(l.x0 for l in largas), max(l.x1 for l in largas)
        do_texto = sorted((l for l in linhas if lado(l) and (l.width >= 150 or l.x0 < x0 + 25)), key=lambda l: l.y0)
        for a, b in zip(do_texto, do_texto[1:]):
            if b.y0 - a.y1 < 60:
                continue
            vao = pymupdf.Rect(x0, a.y1 + 1, x1, b.y0 - 1) & fundo
            quadro = pagina.get_pixmap(clip=vao, colorspace=pymupdf.csGRAY, dpi=50)
            escuros = sum(v < 170 for v in quadro.samples)
            if escuros > 0.003 * len(quadro.samples):
                achados.append(vao)
    return achados


def _onde_nao_ha_texto(r, linhas, meio, passa_da_pagina=False):
    """Imagem cuja caixa passa da borda da página, ou cobre linhas das duas colunas, com três ou mais
    linhas largas de texto por cima: a caixa é maior que o que aparece (a imagem é recortada no PDF).
    A figura fica na maior faixa sem texto dentro da caixa, na coluna onde essa faixa está (nas duas,
    se a faixa vale para as duas). Sem faixa de 20 pontos, sai. Um cartaz dentro da coluna, com frases
    por cima, fica inteiro: as frases são parte dele."""
    if r.is_empty:
        return None
    largas = [l for l in linhas if l.width >= 150 and r.contains(pymupdf.Point((l.x0 + l.x1) / 2, (l.y0 + l.y1) / 2))]
    duas_colunas = any(l.x1 <= meio + 6 for l in largas) and any(l.x0 >= meio - 6 for l in largas)
    if len(largas) < 3 or not (passa_da_pagina or duas_colunas):
        return r

    def maior_vao(lado):
        ys = sorted((max(l.y0, r.y0), min(l.y1, r.y1)) for l in lado if l.y1 > r.y0 and l.y0 < r.y1)
        vao, topo = (0, r.y0, r.y0), r.y0
        for y0, y1 in ys + [(r.y1, r.y1)]:
            if y0 - topo > vao[0]:
                vao = (y0 - topo, topo, y0)
            topo = max(topo, y1)
        return vao

    perto = [l for l in linhas if l.x1 > r.x0 and l.x0 < r.x1]
    esquerda = maior_vao([l for l in perto if l.x0 < meio]) if r.x0 < meio else (0, 0, 0)
    direita = maior_vao([l for l in perto if l.x1 > meio]) if r.x1 > meio else (0, 0, 0)
    if max(esquerda[0], direita[0]) < 20:
        return None
    if min(esquerda[0], direita[0]) >= 20 and abs(esquerda[1] - direita[1]) < 6 and abs(esquerda[2] - direita[2]) < 6:
        return pymupdf.Rect(r.x0, max(esquerda[1], direita[1]), r.x1, min(esquerda[2], direita[2]))
    if esquerda[0] >= direita[0]:
        return pymupdf.Rect(r.x0, esquerda[1], min(r.x1, meio - 2), esquerda[2])
    return pymupdf.Rect(max(r.x0, meio + 2), direita[1], r.x1, direita[2])


def _coluna(x0, x1, meio):
    if x1 <= meio + 6:
        return 0
    if x0 >= meio - 6:
        return 1
    return -1


def _riscos_de_lacuna(tracos, base):
    """Os riscos que podem ser a lacuna de uma linha que acaba em `base`: ficam na altura da escrita. O da borda de
    uma tabela passa por baixo dela."""
    return [t for t in tracos if 12 <= t.width <= 260 and base - 6 <= t.y0 <= base - 0.5]


def _lacuna(antes, depois, sinal="_____"):
    """O "_____" com os espaços que faltam entre ele e as letras vizinhas ("" quando não há)."""
    return (" " if antes and antes not in ' (“"' else "") + sinal + (" " if depois and depois not in ' ,.;:?!)”"' else "")


def _sinal_do_risco(risco, desenhos):
    """O risco com uma ponta desenhada não é lacuna: é uma seta, ou o intervalo da estatística ("8 |— 12")."""
    pontas = {}
    for r, _ in desenhos:
        if abs((r.y0 + r.y1) / 2 - (risco.y0 + risco.y1) / 2) > 1.5 or not 2 <= r.height <= 9 or r.width > 8:
            continue
        for lado, x in (("esquerda", risco.x0), ("direita", risco.x1)):
            if r.x0 - 1.5 <= x <= r.x1 + 1.5:
                pontas[lado] = "|" if r.width <= 1.5 else "seta"
    if not pontas:
        return "_____"
    if "seta" in pontas.values():
        return "↔" if len(pontas) == 2 else ("→" if "direita" in pontas else "←")
    return ("|" if "esquerda" in pontas else "") + "—" + ("|" if "direita" in pontas else "")


def _letras_da_pagina(blocos, desenhos):
    """O lugar de cada letra, e o das que vieram desenhadas (os números de uma fração às vezes são desenhos)."""
    letras = [c["bbox"] for b in blocos for l in b.get("lines", []) for s in l["spans"] for c in s.get("chars", []) if c["c"].strip() and c["c"] != "\x07"]
    return letras + [tuple(r) for r, _ in desenhos if 3 <= r.height <= 14 and r.width <= 14]


def _tem_letra_por_cima(risco, letras):
    """É sublinhado, ou o traço de uma fração (que tem também o número de baixo encostado nele). A linha de baixo de uma lacuna às vezes
    encosta no risco: ela passa dos lados dele, e o número de baixo da fração fica no meio."""
    encostadas = [l for l in letras if min(l[2], risco.x1) - max(l[0], risco.x0) > 1.5 and l[1] < risco.y0 + 1.2 and l[3] > risco.y0 - 3]
    if any((y0 + y1) / 2 < risco.y0 for _, y0, _, y1 in encostadas):
        return True
    if not encostadas:
        return False
    fileira = [l for l in letras if any(abs(l[1] - e[1]) < 1 for e in encostadas) and l[2] > risco.x0 - 40 and l[0] < risco.x1 + 40]
    esquerda, direita = min(l[0] for l in fileira), max(l[2] for l in fileira)
    return risco.x0 - 2 <= esquerda and direita <= risco.x1 + 2 and abs(esquerda + direita - risco.x0 - risco.x1) < 10


def _um_ao_lado_do_outro(riscos):
    """Duas lacunas seguidas ("Ainda _____ _____ queixas"), da esquerda para a direita, sem o risco repetido por cima."""
    saida = []
    for t in sorted(riscos, key=lambda t: (t.x0, -t.x1)):
        if not saida or t.x0 >= saida[-1].x1 + 2:
            saida.append(t)
    return saida


def _lacunas_da_linha(spans, tracos, letras_da_pagina, desenhos=()):
    """A lacuna do enunciado às vezes é um risco desenhado por cima de espaços: vira "_____". O risco que passa
    para baixo das palavras é sublinhado, e não lacuna."""
    if not spans or "chars" not in spans[0]:
        return
    letras = [(s, c) for s in spans for c in s["chars"]]
    base = max((s["bbox"][3] for s in spans if s["text"].strip()), default=0)
    perto, i, tirar = _riscos_de_lacuna(tracos, base), 0, set()
    while perto and i < len(letras):
        fim = i
        while fim < len(letras) and letras[fim][1]["c"].isspace():
            fim += 1
        if fim == i:
            i += 1
            continue
        x0, x1 = letras[i][1]["bbox"][0], letras[fim - 1][1]["bbox"][2]
        riscos = _um_ao_lado_do_outro([t for t in perto if x0 - 3 <= t.x0 and t.x1 <= x1 + 3 and not _tem_letra_por_cima(t, letras_da_pagina)])
        if riscos:
            antes = letras[i - 1][1]["c"] if i else ""
            sinais = " ".join(_sinal_do_risco(t, desenhos) for t in riscos)
            letras[i][1]["c"] = _lacuna(antes, letras[fim][1]["c"] if fim < len(letras) else "", sinais)
            tirar.update(id(c) for _, c in letras[i + 1 : fim])
        i = fim
    if any(len(c["c"]) > 1 for _, c in letras):
        for s in spans:
            s["chars"] = [c for c in s["chars"] if id(c) not in tirar]
            s["text"] = "".join(c["c"] for c in s["chars"])


def _lacunas_entre_pedacos(linhas, tracos, letras, numero, figuras, desenhos=()):
    """O PDF às vezes parte a linha na lacuna, e entre os dois pedaços só fica o risco: ele vira uma linha "_____",
    que depois se junta aos vizinhos. Só vale o risco que encosta num pedaço e não tem letra por cima."""
    saida, faltam = [], []
    for t in tracos:
        vizinhas = [l for l in linhas if t in _riscos_de_lacuna([t], l.y1) and l.y1 - l.y0 < 25]
        antes = next((l for l in vizinhas if -3 <= t.x0 - l.x1 <= 6), None)
        depois = next((l for l in vizinhas if -3 <= l.x0 - t.x1 <= 6), None)
        if any(f.contains(pymupdf.Point((t.x0 + t.x1) / 2, t.y0)) for f in figuras) or _tem_letra_por_cima(t, letras):
            continue
        if not (antes or depois):
            faltam.append(t)
            continue
        texto = _lacuna(antes.simples[-1:] if antes else "", depois.simples[:1] if depois else "", _sinal_do_risco(t, desenhos))
        igual = antes or depois
        saida.append(Linha(numero, max(t.x0, antes.x1) if antes else t.x0, igual.y0, min(t.x1, depois.x0) if depois else t.x1, igual.y1, texto, texto, igual.tamanho, False))
    for t in faltam:  # "Ainda _____ _____ queixas": o primeiro risco não encosta em palavra nenhuma, só no outro risco
        outra = next((l for l in saida if t in _riscos_de_lacuna([t], l.y1) and l.simples.strip() == "_____" and (2 <= l.x0 - t.x1 <= 15 or 2 <= t.x0 - l.x1 <= 15)), None)
        if outra and not any(t.x0 < l.x1 - 3 and t.x1 > l.x0 + 3 and abs(l.y0 - outra.y0) < 3 for l in [*linhas, *saida]):
            texto = "_____ " if t.x0 < outra.x0 else " _____"
            saida.append(Linha(numero, t.x0, outra.y0, t.x1, outra.y1, texto, texto, outra.tamanho, False))
    return saida


def _e_regua(risco, letras):
    """O risco comprido que passa do começo ou do fim das palavras em cima dele separa uma questão da outra (ou fecha
    a coluna): não é sublinhado. As provas do Cebraspe têm um embaixo da última linha de cada questão."""
    if risco.width <= 60:
        return False
    em_cima = [(x0, x1) for x0, _, x1, y1 in letras if y1 - 3.5 <= risco.y0 <= y1 + 2.5 and risco.x0 - 1 <= (x0 + x1) / 2 <= risco.x1 + 1]
    return bool(em_cima) and (min(x for x, _ in em_cima) - risco.x0 > 9 or risco.x1 - max(x for _, x in em_cima) > 9)


def _pedacos_do_span(span, tracos):
    """[(texto, estilo)] de um pedaço de texto do PDF. O sublinhado pode pegar só parte dele (uma
    palavra no meio da linha): aí se olha letra por letra."""
    negrito, italico, _ = _estilo(span, [])
    x0, _, x1, y1 = span["bbox"]
    baixo = [t for t in tracos if y1 - 3.5 <= t.y0 <= y1 + 2.5 and min(x1, t.x1) > max(x0, t.x0)]
    if not baixo or "chars" not in span:
        return [(span["text"], _estilo(span, tracos))]
    pedacos = []
    for letra in span["chars"]:
        if len(letra["c"]) > 1:  # uma lacuna, ou um sinal posto por nós
            pedacos.append((letra["c"], (False, False, False)))
            continue
        meio = (letra["bbox"][0] + letra["bbox"][2]) / 2
        sublinhado = any(t.x0 - 1 <= meio <= t.x1 + 1 for t in baixo)
        pedacos.append((_limpar(letra["c"]), (negrito, italico, sublinhado)))
    return pedacos


# Letras de fontes de símbolos (marcadores, caixinhas) vêm na área de uso privado do Unicode e
# aparecem como quadrados vazios. Saem do texto. Os espaços especiais (o "não quebrável" e outros)
# viram espaço comum: com eles a tela não consegue quebrar a linha onde precisa.
_PRIVADOS = re.compile("[\ue000-\uf8ff]")
_ESPACOS = re.compile("[\u00a0\u2000-\u200a\u202f\u205f\u3000]")


_CONTROLES = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffd]")


def _limpar(texto):
    return _ESPACOS.sub(" ", _PRIVADOS.sub("", texto))


def _sem_a_marca_de_recuo(spans):
    """A marca de recuo do diagramador ("• \\x07Os sinos"), que ninguém vê. Numa linha com outros sinais assim, ela é uma letra trocada."""
    if set(_CONTROLES.findall("".join(s["text"] for s in spans))) != {"\x07"}:
        return spans
    for s in spans:
        s["text"] = s["text"].replace("\x07", "")
        if "chars" in s:
            s["chars"] = [c for c in s["chars"] if c["c"] != "\x07"]
    return [s for s in spans if s["text"]]


def _cor_branca(cor):
    return all(((cor >> deslocar) & 255) > 235 for deslocar in (16, 8, 0))


def _invisivel(pagina, spans, escuros=()):
    """Spans em branco que ninguém vê na prova: o lugar deles, desenhado, fica claro (branco, ou o cinza
    de uma marca-d'água), ou fica em cima de outro texto, como a etiqueta com o nome de quem fez a
    questão, deixada em algumas provas. Branco sobre um fundo escuro ou uma imagem aparece e fica."""
    saida = set()
    for s in spans:
        if not _cor_branca(s.get("color", 0)) or not s["text"].strip():
            continue
        caixa = pymupdf.Rect(s["bbox"])
        if any((caixa & e).get_area() > caixa.get_area() * 0.3 for e in escuros if e.intersects(caixa)):
            saida.add(id(s))
            continue
        alto = caixa.height
        caixa = pymupdf.Rect(caixa.x0 + 1, caixa.y0 + alto * 0.3, caixa.x1 - 1, caixa.y1 - alto * 0.3) & pagina.rect
        if caixa.is_empty:
            continue  # só o miolo da linha: a caixa inteira encosta nas linhas de cima e de baixo
        desenho = pagina.get_pixmap(clip=caixa, dpi=72, colorspace=pymupdf.csGRAY)
        if not desenho.samples or min(desenho.samples) > 150:  # branco ou cinza claro (marca-d'água)
            saida.add(id(s))
    return saida


def _fim_visivel(linha, caixa):
    """Onde termina a última letra da linha (a linha letra por letra): a caixa inclui os espaços do fim."""
    fins = [c["bbox"][2] for s in linha["spans"] for c in s.get("chars", []) if c["c"].strip()]
    return max(fins) if fins else caixa.x1


# A lacuna numerada: a FCC imprime "I" (ou "A", ou "56", nos textos em inglês) em cima de seis pontos, um pouco acima e um
# pouco abaixo da linha. O PDF traz os dois como pedaços à parte, e eles saíam em linhas próprias, embaralhando a
# frase. Vira "___I___".
_ROMANO = re.compile(r"\s*(I{1,3}|IV|VI{0,3}|IX|X)\s*")
_NUMERO_DE_LACUNA = re.compile(r"\s*(I{1,3}|IV|VI{0,3}|IX|X|[1-9]\d?|[A-H])\s*")
_PONTOS = re.compile(r"\.{4,}|…{2,}")
# A fonte de sinais do editor de equações. As reticências vêm como "K" ou "L" (e outros, conforme o arquivo); as
# partes das chaves deitadas, como números; o ponto em cima da letra, como "&". Estes dois saem.
_RETICENCIAS = "KL?>\x15\uf04b\uf04c"
_SINAIS = {**dict.fromkeys("lQ\uf06c\uf051", "ℓ"), **dict.fromkeys("M\uf04d", "⋮"), "#": "∠",
           **dict.fromkeys("1234&/.-\uf031\uf032\uf033\uf034\uf026", "")}  # fmt: skip


def _de_sinais(span):
    return "mtextra" in re.sub(r"[\s-]", "", span["font"]).lower()


def _texto_do_span(span):
    return span["text"] if "text" in span else "".join(c["c"] for c in span["chars"])


def _pode_ter_lacuna_numerada(blocos):
    spans = [s for b in blocos for l in b.get("lines", []) for s in l["spans"]]
    if any(_de_sinais(s) for s in spans):
        return True
    return any(_NUMERO_DE_LACUNA.fullmatch(_texto_do_span(s)) for s in spans) and any(_PONTOS.search(_texto_do_span(s)) for s in spans)


def _pontilhados(blocos):
    """Os seis pontos, como letras seguidas: [x0, x1, base, letras]. Podem vir em dois pedaços."""
    partes = []
    for b in blocos:
        for linha in b.get("lines", []):
            for s in linha["spans"]:
                if _de_sinais(s):
                    partes += [[c] for c in s["chars"] if c["c"] in _RETICENCIAS]
                else:
                    partes += [s["chars"][m.start() : m.end()] for m in _PONTOS.finditer(_texto_do_span(s))]
    juntos = []
    for letras in sorted(partes, key=lambda p: p[0]["bbox"][0]):
        x0, x1, base = letras[0]["bbox"][0], letras[-1]["bbox"][2], letras[0]["origin"][1]
        igual = next((j for j in juntos if abs(j[2] - base) < 1.5 and -10 < x0 - j[1] < 4), None)
        if igual:
            igual[1] = max(igual[1], x1)
            igual[3] += letras
        else:
            juntos.append([x0, x1, base, list(letras)])
    return juntos


def _partir_linha(linha, tirar):
    """A linha sem as letras `tirar`, partida onde elas estavam."""
    pedacos = [[]]
    for s in linha["spans"]:
        atual = []
        for c in s["chars"]:
            if id(c) not in tirar:
                atual.append(c)
                continue
            pedacos[-1].append((s, atual))
            pedacos.append([])
            atual = []
        pedacos[-1].append((s, atual))
    saida = []
    for pedaco in pedacos:
        letras = [c for _, cs in pedaco for c in cs]
        cheias = [i for i, c in enumerate(letras) if c["c"].strip()]
        if not cheias:
            continue
        ficam = {id(c) for c in letras[cheias[0] : cheias[-1] + 1]}
        spans = []
        for s, cs in pedaco:
            cs = [c for c in cs if id(c) in ficam]
            if cs:
                spans.append({**s, "chars": cs, "bbox": _em_volta(c["bbox"] for c in cs)})
        saida.append({**linha, "spans": spans, "bbox": _em_volta(s["bbox"] for s in spans if any(c["c"].strip() for c in s["chars"]))})
    return saida


def _em_volta(caixas):
    x0, y0, x1, y1 = zip(*caixas)
    return min(x0), min(y0), max(x1), max(y1)


def _base(linha):
    return next(c["origin"][1] for s in linha["spans"] for c in s["chars"] if c["c"].strip())


def _lacunas_numeradas(blocos):
    """Põe a lacuna numerada na linha dela, como um pedaço "___I___", e troca os sinais da fonte de equações."""
    pontilhados = _pontilhados(blocos)
    tirar, lacunas, do_pontilhado = set(), [], {}
    for b in blocos:
        for linha in b.get("lines", []):
            for s in linha["spans"]:
                numero = _NUMERO_DE_LACUNA.fullmatch(_texto_do_span(s))
                if not numero or _de_sinais(s):
                    continue
                cheias = [c for c in s["chars"] if c["c"].strip()]
                x0, x1, base = cheias[0]["bbox"][0], cheias[-1]["bbox"][2], cheias[0]["origin"][1]
                folga = 5 if _ROMANO.fullmatch(numero[0]) else 0  # um número logo antes dos pontos pode ser o de uma nota
                embaixo = [p for p in pontilhados if p[0] - folga <= (x0 + x1) / 2 <= p[1] + folga and 1 <= p[2] - base <= 10.5]
                if embaixo:
                    p = min(embaixo, key=lambda p: p[2])
                    do_pontilhado.setdefault(id(p), (p, []))[1].append((x0, x1, base, numero[1], b, s, cheias))
    for p, numeros in do_pontilhado.values():
        numeros.sort(key=lambda n: n[0])  # o "II" às vezes vem como dois "I"; no negrito imitado, o mesmo "I" vem duas vezes
        tirar.update(id(c) for a, n in zip(numeros, numeros[1:]) if n[0] - a[0] < 2 for c in n[6])
        numeros = [n for i, n in enumerate(numeros) if not i or n[0] - numeros[i - 1][0] >= 2]
        numero, (_, _, base, _, b, s, _) = "".join(n[3] for n in numeros), numeros[0]
        if _NUMERO_DE_LACUNA.fullmatch(numero) and all(abs(n[2] - base) < 1.5 for n in numeros):
            tirar.update(id(c) for n in numeros for c in n[6] + p[3])
            # O número entre parênteses, em cima dos pontos: "(I)".
            tirar.update(id(c) for bl in blocos for l in bl.get("lines", []) for t in l["spans"] for c in t["chars"]
                         if c["c"] in "()" and abs(c["origin"][1] - base) < 0.6
                         and min(abs(c["bbox"][2] - numeros[0][0]), abs(c["bbox"][0] - numeros[-1][1])) < 2.5)  # fmt: skip
            lacunas.append((b, s, numero, min(numeros[0][0], p[0]), max(numeros[-1][1], p[1]), base, p[2], f"___{numero}___"))
    dono = {id(c): (b, s) for b in blocos for l in b.get("lines", []) for s in l["spans"] if _de_sinais(s) for c in s["chars"]}
    for x0, x1, base, letras in pontilhados:  # as reticências sem número em cima
        if id(letras[0]) in dono and not any(id(c) in tirar for c in letras):
            tirar.update(id(c) for c in letras)
            lacunas.append((*dono[id(letras[0])], "", x0, x1, base, base, "..." * len(letras)))
    for b in blocos:
        for linha in b.get("lines", []):
            for s in linha["spans"]:
                if _de_sinais(s):
                    for c in s["chars"]:
                        if id(c) not in tirar:
                            c["c"] = _SINAIS.get(c["c"], c["c"])
                    s["chars"] = [c for c in s["chars"] if c["c"]]
    if not lacunas:
        return
    for b in blocos:
        if "lines" in b:
            b["lines"] = [parte for l in b["lines"] for parte in (_partir_linha(l, tirar) if any(id(c) in tirar for s in l["spans"] for c in s["chars"]) else [l])]
    vizinhas = [l for b in blocos for l in b.get("lines", []) if any(c["c"].strip() for s in l["spans"] for c in s["chars"])]
    for b, s, _, x0, x1, alto, baixo, texto in lacunas:
        # As vizinhas na linha da frase: a base delas fica entre a do número e a dos pontos.
        ao_lado = [l for l in vizinhas if any(alto - 2 <= c["origin"][1] <= baixo + 1 for t in l["spans"] for c in t["chars"][:1])]
        antes = min((l for l in ao_lado if -8 <= x0 - l["bbox"][2] < 14), key=lambda l: abs(x0 - l["bbox"][2]), default=None)
        depois = min((l for l in ao_lado if -8 <= l["bbox"][0] - x1 < 14), key=lambda l: abs(l["bbox"][0] - x1), default=None)
        y0, y1 = s["bbox"][1], s["bbox"][3]
        if antes and depois and (abs(antes["bbox"][1] - depois["bbox"][1]) < 2.5 or abs(_base(antes) - _base(depois)) < 1.5):
            depois["bbox"] = (depois["bbox"][0], antes["bbox"][1], depois["bbox"][2], antes["bbox"][3])
        if antes or depois:
            y0, y1 = (antes or depois)["bbox"][1], (antes or depois)["bbox"][3]
        if antes:
            x0 = antes["bbox"][2] + (0 if _texto_do_span(antes["spans"][-1])[-1:] in "(“\"'" else 1)
        if depois:
            x1 = depois["bbox"][0] - (0 if _texto_do_span(depois["spans"][0])[:1] in ",.;:?!)”\"'" else 1)
        caixa = (x0, y0, max(x1, x0 + 1), y1)
        letra = {"c": texto, "bbox": caixa, "origin": (x0, baixo)}
        b["lines"].append({"spans": [{**s, "font": "", "flags": 0, "chars": [letra], "bbox": caixa}], "bbox": caixa, "dir": (1, 0)})


# A Calibri sem a tabela de letras: o PDF diz o número do desenho (3 é o espaço, 0x372 é o hífen) no lugar da letra.
_SEM_A_TABELA = str.maketrans({"\x03": " ", "\ufffd": " ", "\u0372": "-"})
_VOGAL_ARABE = re.compile("[\u064b-\u0652]")


def _espacos_sem_nome(pagina, blocos):
    """O espaço que sai como sinal ilegível em quase toda a página volta a ser espaço. O acento árabe solto no fim de uma linha some."""
    texto = "".join(_texto_do_span(s) for b in blocos for l in b.get("lines", []) for s in l["spans"])
    trocar = texto.count("\ufffd") + texto.count("\x03") >= 20
    if trocar:  # quando há outros sinais sem nome, são os de uma fórmula, e não espaços
        cru = pagina.get_text("text")
        trocar = cru.count("\x03") >= max(20, 10 * len(re.findall("[\x01\x02\x04-\x08\x0b\x0c\x0e-\x1f\ufffd]", cru)))
    soltos = _VOGAL_ARABE.search(texto) and not re.search("[\u0621-\u064a]", texto)
    if not trocar and not soltos:
        return
    for s in (s for b in blocos for l in b.get("lines", []) for s in l["spans"]):
        for onde, chave in [(c, "c") for c in s["chars"]] if "chars" in s else [(s, "text")]:
            novo = onde[chave].translate(_SEM_A_TABELA) if trocar else onde[chave]
            onde[chave] = _VOGAL_ARABE.sub("", novo) if soltos else novo


def _tampadas(blocos):
    """"Questão 01" e, impresso exatamente por cima, "Questão 03": quem lê só vê a de cima, que é a última."""
    lugares = {}
    for linha in (l for b in blocos for l in b.get("lines", [])):
        texto = "".join(map(_texto_do_span, linha["spans"])).strip()
        if not re.match(r"[^\W\d_]{4,} ?\d{1,3}$", texto):
            continue
        lugar = tuple(round(v) for v in linha["bbox"])
        if lugar in lugares:
            lugares[lugar]["spans"] = []
        lugares[lugar] = linha


def _altura_de_verdade(blocos):
    """A fonte de fórmulas (Cambria Math) diz ter a altura de quatro ou cinco linhas: a linha que tem um "√" ou um "⎯" parecia
    começar bem mais alto e ia parar antes das de cima. A altura passa a ser a das outras letras da linha ou, se a linha é toda
    dessa fonte, a das letras do mesmo tamanho na página, a partir do ponto em que ela está escrita. O mesmo com a fonte que
    diz ter as letras bem acima, ou bem abaixo, da linha em que as escreve."""
    def base(s):
        return s["origin"][1] if "origin" in s else s["chars"][0]["origin"][1]

    def gigante(s):
        y0, y1 = s["bbox"][1], s["bbox"][3]
        longe = ("origin" in s or "chars" in s) and not y0 - 0.6 * s["size"] <= base(s) <= y1 + 0.6 * s["size"]
        return longe or y1 - y0 > 2.5 * s["size"]

    linhas = [l for b in blocos for l in b.get("lines", []) if abs(l.get("dir", (1, 0))[1]) < 0.1]
    if not any(gigante(s) for l in linhas for s in l["spans"] if s.get("chars", True)):
        return
    normais = defaultdict(list)
    for s in (s for l in linhas for s in l["spans"] if s.get("chars", True) and _texto_do_span(s).strip() and not gigante(s)):
        normais[round(s["size"])].append((base(s) - s["bbox"][1], s["bbox"][3] - base(s)))
    for linha in linhas:
        spans = [s for s in linha["spans"] if s.get("chars", True)]
        if not any(gigante(s) for s in spans):
            continue
        for s in spans:
            if gigante(s):
                medidas = normais.get(round(s["size"])) or [(0.95 * s["size"], 0.25 * s["size"])]
                cima, baixo = (sorted(m[k] for m in medidas)[len(medidas) // 2] for k in (0, 1))
                s["bbox"] = (s["bbox"][0], base(s) - cima, s["bbox"][2], base(s) + baixo)
        certas = [s["bbox"] for s in spans if _texto_do_span(s).strip()] or [s["bbox"] for s in spans]
        linha["bbox"] = (linha["bbox"][0], min(b[1] for b in certas), linha["bbox"][2], max(b[3] for b in certas))


# Quatro letras soltas ou mais, uma atrás da outra; a última letra de uma palavra não conta ("globalização é o caráter").
_ESPACADAS = re.compile(r"(?<!\S)(?:< <\d* )?(?:[(\[“\"‘]?\S[.,;:!?)\]”\"’]{0,2} ){3,}[(\[“\"‘]?\S[.,;:!?)\]”\"’]{0,2}(?!\S)")
_SO_ESPACADAS = re.compile(r"\s*(?:\S {1,3})+\S?\s*")


def _juntar_letras_espacadas(blocos, crus):
    """"O m e t a b ó l i t o": a linha esticada letra por letra para encher a coluna. O espaço entre duas letras é bem mais fino
    que o espaço de verdade (até 20% do corpo). O pedaço que é uma palavra inteira espaçada (sete letras ou mais) vale até 30%,
    e o que está na mesma altura de um deles também ("d o", "< l i n k >"). `crus()` dá a página letra por letra; só é chamada se
    há uma linha assim."""
    def texto_de(linha):
        return "".join(_texto_do_span(s) for s in linha["spans"])

    if not any(_ESPACADAS.search(texto_de(l)) for b in blocos for l in b.get("lines", [])):
        return
    pagina, alturas = {b["number"]: b for b in crus()}, []

    def juntar(linha, crua, finos, quantos):
        letras = [(c, s["size"]) for s in crua["spans"] for c in s["chars"]]
        fora, corrido = set(), "".join(c["c"] for c, _ in letras)
        if quantos > 1:  # só o espaço entre as letras soltas; o das palavras de uma linha apertada também é fino
            soltos = {k for m in _ESPACADAS.finditer(corrido) for k in range(m.start(), m.end())}
        else:
            soltos = range(len(letras))
        for k, ((antes, _), (c, corpo), (depois, _)) in enumerate(zip(letras, letras[1:], letras[2:]), 1):
            if k in soltos and c["c"] == " " and antes["c"] != " " and depois["c"] != " " and 0 <= depois["origin"][0] - c["origin"][0] <= finos * corpo:
                fora.add(id(c))
        if len(fora) < quantos:
            return False
        for s, cru in zip(linha["spans"], crua["spans"]):
            ficam = [c for c in cru["chars"] if id(c) not in fora]
            s["text"] = "".join(c["c"] for c in ficam)
            if "chars" in s:
                s["chars"] = ficam
        return True

    pares = [(l, crua) for b in blocos for l, crua in zip(b.get("lines", []), pagina.get(b["number"], {}).get("lines", []))
             if len(l["spans"]) == len(crua["spans"]) and all("chars" in s for s in crua["spans"])]  # fmt: skip
    for linha, crua in pares:
        texto = texto_de(linha)
        if _ESPACADAS.search(texto):
            palavra = _SO_ESPACADAS.fullmatch(texto) and len(re.findall(r"[a-zà-ú]", texto)) >= 7 and "a b c" not in texto
            if juntar(linha, crua, 0.31 if palavra else 0.2, 3):
                alturas.append(linha["bbox"][1])
    for linha, crua in pares:
        if any(abs(linha["bbox"][1] - y) < 1 for y in alturas) and _SO_ESPACADAS.fullmatch(texto_de(linha)):
            juntar(linha, crua, 0.31, 1)


def _linhas_da_pagina(pagina, numero, tracos, figuras, desenhos=(), dos_sinais=None):
    linhas = []
    texto_da_pagina = pagina.get_textpage(flags=pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP)
    letra_por_letra = None  # a página letra por letra, só se alguma linha terminar com vários espaços
    modo = "rawdict" if tracos else "dict"  # letra por letra só quando há traços que podem ser sublinhados
    blocos = pagina.get_text(modo, textpage=texto_da_pagina)["blocks"]
    if _pode_ter_lacuna_numerada(blocos):
        if modo == "dict":
            modo = "rawdict"
            blocos = pagina.get_text(modo, textpage=texto_da_pagina)["blocks"]
        _lacunas_numeradas(blocos)
    _altura_de_verdade(blocos)
    altura = pagina.rect.height
    for linha in [l for b in blocos for l in b.get("lines", []) if l["bbox"][3] < altura * 0.06 or l["bbox"][1] > altura * 0.92]:
        if not re.sub(r"[\ue000-\uf8ff\u0400-\u04ff\s]", "", "".join(map(_texto_do_span, linha["spans"]))):
            linha["spans"] = []  # um sinal sozinho no pé da página ("∀") é a marca da versão do caderno
    _espacos_sem_nome(pagina, blocos)
    _tampadas(blocos)
    (dos_sinais or sinais.Sinais()).acertar(pagina, blocos, lambda: pagina.get_text("rawdict", textpage=texto_da_pagina)["blocks"])
    _juntar_letras_espacadas(blocos, lambda: pagina.get_text("rawdict", textpage=texto_da_pagina)["blocks"])
    letras_da_pagina = _letras_da_pagina(blocos, desenhos) if tracos else []
    sublinhados = [t for t in tracos if not _e_regua(t, letras_da_pagina)]
    # Onde há letra que se vê: o texto branco por cima ou por baixo dela não aparece.
    escuros = [pymupdf.Rect(s["bbox"]) for b in blocos for l in b.get("lines", []) for s in l["spans"]
               if s.get("text", "").strip() and not _cor_branca(s.get("color", 0))]
    for bloco in blocos:
        for numero_da_linha, linha in enumerate(bloco.get("lines", [])):
            for s in linha["spans"]:
                if "chars" in s:
                    s["text"] = "".join(c["c"] for c in s["chars"])
            spans = [s for s in linha["spans"] if s["text"]]
            invisiveis = _invisivel(pagina, spans, escuros)
            spans = [s for s in spans if id(s) not in invisiveis]
            if not spans or not "".join(s["text"] for s in spans).strip():
                continue
            if abs(linha.get("dir", (1, 0))[1]) > 0.1 and max(s["size"] for s in spans) >= 20:
                continue  # marca-d'água inclinada ("PROVA APLICADA"), que atravessaria as colunas
            junto = "".join(s["text"] for s in spans).strip()
            if junto.startswith("pcimarkpci"):
                continue  # marca escondida do site de onde a prova foi baixada: traz o endereço de rede de quem baixou
            if re.fullmatch(r"[Ee]spaço livre", junto):
                continue  # a etiqueta da área de rascunho, em algumas provas do Cebraspe
            if re.fullmatch(r"_{12,}", junto.replace(" ", "")) and linha["bbox"][2] - linha["bbox"][0] >= 0.3 * pagina.rect.width:
                continue  # traço "_____" entre as questões: passa um pouco do meio e parecia ocupar as duas colunas
            caixa = pymupdf.Rect(linha["bbox"])
            de_controle = [s for s in spans if not re.search(r"[^\x00-\x1f\s]", s["text"])]
            if any(re.search(r"[\x00-\x1f]", s["text"]) for s in de_controle):
                # O sinal que a fonte não sabe dizer qual é vem com altura errada e levava a linha para cima da anterior.
                certos = [s["bbox"] for s in spans if s not in de_controle]
                if certos:
                    caixa.y0, caixa.y1 = min(b[1] for b in certos), max(b[3] for b in certos)
            spans = _sem_a_marca_de_recuo(spans)
            if re.search(r"\s{2,}$", "".join(s["text"] for s in spans)):
                # Linha da coluna da esquerda com vários espaços no fim (texto justificado) passa do meio
                # da página e pareceria ocupar as duas colunas.
                if modo == "rawdict":
                    igual = linha
                else:
                    if letra_por_letra is None:
                        letra_por_letra = {b["number"]: b for b in pagina.get_text("rawdict", textpage=texto_da_pagina)["blocks"]}
                    linhas_do_bloco = letra_por_letra.get(bloco["number"], {}).get("lines", [])
                    igual = linhas_do_bloco[numero_da_linha] if numero_da_linha < len(linhas_do_bloco) else {"spans": []}
                caixa.x1 = max(caixa.x0 + 1, min(caixa.x1, _fim_visivel(igual, caixa)))
            # Texto de dentro da figura vai no recorte. A linha que a figura só pega na beirada e que
            # passa para fora dela (uma imagem fina embaixo da tirinha avança uns pontos sobre a linha
            # seguinte) continua texto.
            meio_da_linha = pymupdf.Point((caixa.x0 + caixa.x1) / 2, (caixa.y0 + caixa.y1) / 2)
            rotulo = len("".join(s["text"] for s in spans).strip()) < 2  # "B", "x": rótulo da figura
            if any(f.contains(meio_da_linha) and (rotulo or not _na_beirada(caixa, f)) for f in figuras):
                continue
            pedacos, junto_cru = [], "".join(s["text"] for s in spans)
            _lacunas_da_linha(spans, tracos, letras_da_pagina, desenhos)
            for k, s in enumerate(spans):
                s["text"] = _limpar(s["text"])
                sobre = _sobrescrito(s["text"]) if s["flags"] & SOBRESCRITO else None
                if sobre:  # o espaço que às vezes vem junto do expoente separa a palavra seguinte ("50/mm³ é")
                    separa = s["text"][-1:].isspace() and k + 1 < len(spans) and spans[k + 1]["text"][:1].isalpha()
                    pedacos.append((sobre + " " * separa, (False, False, False)))
                else:
                    pedacos += _pedacos_do_span(s, sublinhados)
            if not any(p.strip() for p, _ in pedacos):
                continue
            simples = re.sub(" {2,}", " ", "".join(p for p, _ in pedacos))
            texto = re.sub(" {2,}", " ", _com_marcas(pedacos))
            cheios = [s for s in spans if s["text"].strip()]
            negrito = all(_estilo(s, [])[0] for s in cheios)
            # O tamanho da letra que ocupa mais a linha: o "12." grande na frente do texto não conta.
            letras = {}
            for s in cheios:
                letras[round(s["size"], 1)] = letras.get(round(s["size"], 1), 0) + len(s["text"].strip())
            tamanho = max(letras, key=lambda t: (letras[t], t))
            do_comeco, do_numero = re.match(r"(\s*)(?:\d{1,3}[.:]?(\s+))?", junto_cru).groups()
            vao = len(do_comeco if do_numero is None else do_numero)
            linhas.append(Linha(numero, caixa.x0, caixa.y0, caixa.x1, caixa.y1, texto, simples, tamanho, negrito, vao=vao))
    linhas += _lacunas_entre_pedacos(linhas, tracos, letras_da_pagina, numero, figuras, desenhos)
    return _juntar_mesma_altura(linhas, _perto_do_centro(linhas, pagina.rect.width / 2))


def _juntar_mesma_altura(linhas, meio=None):
    """O PDF às vezes parte uma linha em pedaços; junta os que estão na mesma altura e bem perto.

    Não junta por cima do meio da página quando o pedaço da direita começa onde começam as linhas
    da coluna da direita (cinco ou mais linhas começam ali): o vão entre as colunas pode ser estreito,
    e a linha da esquerda pode até passar um pouco do meio.
    """
    inicios = Counter(round(l.x0) for l in linhas)
    # Fileiras: pedaços na mesma altura (com folga), da esquerda para a direita. Um número um ponto
    # acima da palavra "Questão" ainda é da mesma linha.
    linhas.sort(key=lambda l: (l.y0, l.x0))
    fileiras = []
    for l in linhas:
        if fileiras and abs(fileiras[-1][0].y0 - l.y0) < 2.5 and abs(fileiras[-1][0].y1 - l.y1) < 2.5:
            fileiras[-1].append(l)
        else:
            fileiras.append([l])

    def numero_na_margem(l):
        """O número da questão fica para fora da coluna da direita ("11. Com base na..."): poucas linhas começam
        nele, mas logo adiante começam cinco ou mais."""
        return (re.match(r"\s*\d{1,3}\s*[.)](?:\s|$)", l.simples) is not None
                and any(sum(inicios[round(l.x0) + d + e] for e in (-1, 0, 1)) >= 5 for d in range(6, 31)))  # fmt: skip

    # Página de duas colunas sem dúvida: linhas dos dois lados e quase nenhuma atravessando o meio. Ali, o pedaço que
    # começa logo depois do meio é da coluna da direita, mesmo que poucas linhas comecem no mesmo ponto ("QUESTÃO 07" e um texto recuado).
    duas_colunas = False
    if meio is not None:
        cheias = [l for l in linhas if l.x1 - l.x0 >= 40]
        duas_colunas = (sum(meio - 2 <= l.x0 <= meio + 25 for l in cheias) >= 3 and sum(l.x1 <= meio + 3 for l in cheias) >= 8
                        and sum(l.x0 < meio - 10 and l.x1 > meio + 10 for l in cheias) <= 0.1 * len(cheias))  # fmt: skip

    def comeco_de_coluna(a, l):
        return (meio is not None and a.x0 < meio - 2 and l.x0 >= meio - 2
                and (sum(inicios[round(l.x0) + d] for d in (-1, 0, 1)) >= 5 or numero_na_margem(l)
                     or duas_colunas and l.x0 <= meio + 25 and a.x1 <= meio + 3 and l.x0 - a.x1 >= 2))  # fmt: skip

    # Página impressa em faixas: as faixas também começam sempre no mesmo x, como uma coluna, mas os
    # pedaços dos dois lados da emenda se encostam ou se cobrem (a letra repetida). Entre duas colunas
    # de verdade sempre há um vão.
    costuras = vaos = 0
    for f in fileiras:
        f.sort(key=lambda l: l.x0)
        for a, l in zip(f, f[1:]):
            if comeco_de_coluna(a, l):
                if l.x0 - a.x1 <= 0.5:
                    costuras += 1
                else:
                    vaos += 1
    em_faixas = costuras >= 3 and costuras >= 0.3 * (costuras + vaos)
    margem_de_numeros = [l.x0 for l in linhas if re.fullmatch(r"\s*\d{1,3}\s*", l.simples)]  # números de linha
    juntas = []
    for l in (l for f in fileiras for l in f):
        a = juntas[-1] if juntas else None
        cruza = a is not None and comeco_de_coluna(a, l) and not (em_faixas and l.x0 - a.x1 < 6)
        # Número de linha do texto da coluna da direita, perto do meio, na altura de uma linha da
        # esquerda: não é o fim dela ("... a substituição 10"). Há outros números na mesma margem.
        cruza = cruza or (a is not None and meio is not None and a.x0 < meio - 8 <= l.x0 and l.x0 - a.x1 >= 3
                          and re.fullmatch(r"\s*\d{1,3}\s*", l.simples) is not None
                          and sum(abs(x - l.x0) <= 4 for x in margem_de_numeros) >= 3)  # fmt: skip
        if not a or cruza or abs(a.y0 - l.y0) >= 2.5 or abs(a.y1 - l.y1) >= 2.5:
            juntas.append(l)
            continue
        folga = l.x0 - a.x1
        repetida = _letra_repetida(a, l, folga)
        if repetida or -2 <= folga < 14:
            if repetida:
                l.texto, l.simples = _sem_a_primeira_letra(l.texto), l.simples.lstrip()[1:]
            # Pedaços que se encostam são da mesma palavra; com vão, a palavra seguinte.
            encostados = repetida or abs(folga) <= 0.5
            espaco = "" if encostados or a.simples.endswith(" ") or l.simples.startswith(" ") else " "
            if re.fullmatch(r"\s*\d{1,3}\s*", a.simples):  # o número da linha de um programa, e a linha
                a.vao = max(0, round(folga / max(3.0, 0.5 * l.tamanho))) + l.vao
            if encostados:
                a.texto, l.texto = _marcas_da_emenda(a.texto, l.texto)
            a.texto, a.simples = a.texto + espaco + l.texto, a.simples + espaco + l.simples
            a.x1, a.negrito, a.tamanho = l.x1, a.negrito and l.negrito, max(a.tamanho, l.tamanho)
        else:
            juntas.append(l)
    return juntas


def _letra_repetida(a, l, folga):
    """PDF "impresso" em faixas (Microsoft Print to PDF): cada faixa desenha a linha inteira, cortada
    na sua largura, e a letra que fica na emenda aparece nas duas. Os dois pedaços se sobrepõem pela
    largura dessa letra, e ela é a mesma dos dois lados ("brasil" + "leiro")."""
    fim, comeco = a.simples.rstrip(), l.simples.lstrip()
    if not fim or not comeco or fim[-1] != comeco[0] or a.simples != fim or l.simples != comeco:
        return False
    return 0.5 < -folga <= 1.2 * max(a.tamanho, l.tamanho)


def _marcas_da_emenda(antes, depois):
    """Dois pedaços da mesma palavra com o mesmo estilo: "**órg**" + "**ãos**" vira "**órgãos**", sem
    fechar e abrir o negrito (ou o itálico, ou o sublinhado) no meio da palavra."""
    fim = re.search(r"[*_]+$", antes)
    comeco = re.match(r"^[*_]+", depois)
    if fim and comeco and fim[0] == comeco[0][::-1]:
        return antes[: fim.start()], depois[comeco.end() :]
    return antes, depois


def _sem_a_primeira_letra(texto):
    """Tira a primeira letra visível, deixando as marcas de negrito, itálico e sublinhado."""
    marcas = re.match(r"^\s*(?:\*\*|\*|__)*", texto)[0]
    return marcas + texto[len(marcas) + 1 :]


# "Atenção: As questões de números 10 a 15 baseiam-se no" no alto de três páginas é o aviso de três textos.
_FAIXA_DE_QUESTOES = re.compile(r"quest[õo]es\b.{0,30}?\d+\s*(?:a|até|e|-|–)\s*\d+", re.I)


def _assinatura(texto):
    if _FAIXA_DE_QUESTOES.search(texto):  # só é cabeçalho se os números também se repetem
        return re.sub(r"\s+", " ", texto).strip().lower()
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", texto)).strip().lower()


def _perto_do_centro(linhas, centro):
    """Há cadernos com a separação das colunas um pouco fora do centro (a da esquerda acaba em 312, ou a da direita começa em
    288, numa folha de 595): as linhas dela pareciam ocupar a folha toda, e as duas colunas se misturavam. Vale o ponto, até
    46 para cada lado, que deixa de cortar três linhas ou mais, se dos dois lados há mesmo uma coluna."""
    def cortadas(x):
        return sum(1 for i in linhas if _coluna(i.x0, i.x1, x) == -1)

    no_centro = cortadas(centro)
    if no_centro < 3:
        return centro
    conta = {d: cortadas(centro + d) for d in range(-46, 47, 2)}
    menor = min(conta.values())
    if no_centro - menor < 3:
        return centro
    melhor = min((d for d in conta if conta[d] == menor), key=abs)
    def corta(i, x):
        return _coluna(i.x0, i.x1, x) == -1

    agora = sum(1 for i in linhas if corta(i, centro + melhor) and not corta(i, centro))
    if agora > 0.2 * (no_centro - menor + agora) or (abs(melhor) > 30 and menor > 0.3 * no_centro):
        return centro  # o ponto novo passa por dentro de uma coluna; ou, tão longe do meio, muita coisa atravessa ali
    # No meio do vão, e não na beira dele.
    fim, passo = melhor, 2 if melhor > 0 else -2
    while abs(fim + passo) <= 60 and cortadas(centro + fim + passo) == menor:
        fim += passo
    x = centro + (melhor + fim) / 2
    lados = [sum(1 for i in linhas if _coluna(i.x0, i.x1, x) == lado and i.x1 - i.x0 > 0.3 * centro) for lado in (0, 1)]
    return x if min(lados) >= 4 and sum(lados) > 4 * menor else centro


def _meio(itens, largura):
    """Onde as duas colunas se separam. Quase sempre é o meio da página. Só quando muitas linhas
    atravessam o meio (colunas de larguras diferentes), vale a faixa perto do centro que menos linhas
    atravessam. Se muitas linhas atravessam qualquer ponto (página de uma coluna), fica o meio."""
    linhas = [i for i in itens if not i.figura]
    centro = _perto_do_centro(linhas, largura / 2)
    if len(linhas) < 6 or sum(1 for i in linhas if _coluna(i.x0, i.x1, centro) == -1) <= 0.15 * len(linhas):
        return centro
    contagem = {x: sum(1 for i in linhas if i.x0 < x < i.x1) for x in range(int(largura * 0.35), int(largura * 0.65) + 1)}
    menor = min(contagem.values())
    if menor > 0.15 * len(linhas):
        return centro
    faixas, atual = [], []
    for x in sorted(contagem):
        if contagem[x] == menor:
            atual.append(x)
        elif atual:
            faixas.append(atual)
            atual = []
    if atual:
        faixas.append(atual)
    faixa = min(faixas, key=lambda f: abs((f[0] + f[-1]) / 2 - centro))
    return (faixa[0] + faixa[-1]) / 2


def _duas_colunas_lado_a_lado(itens, meio):
    """Página com texto na largura toda (um texto de apoio) e, embaixo, duas colunas: as linhas largas
    são mais que as da direita, mas as da direita são uma coluna de verdade. Quase todas têm uma linha
    da esquerda na mesma altura e são compridas como linha de coluna. Numa página de uma coluna, as
    poucas linhas que começam depois do meio são assinatura, fonte ou célula de tabela."""
    texto = [i for i in itens if not i.figura]
    direita = [i for i in texto if i.coluna == 1]
    esquerda = [i for i in texto if i.coluna == 0]
    if len(direita) < 8:
        return False
    lado_a_lado = sum(1 for d in direita if any(e.y0 < d.y1 and d.y0 < e.y1 for e in esquerda))
    largura = max(d.x1 for d in direita) - meio
    compridas = sum(1 for d in direita if d.x1 - d.x0 >= 0.6 * largura)
    return lado_a_lado >= 0.8 * len(direita) and compridas >= 0.5 * len(direita)


def _ordem(itens, meio):
    for i in itens:
        i.coluna = _coluna(i.x0, i.x1, meio)
        if i.figura and i.coluna == -1 and min(meio - i.x0, i.x1 - meio) <= 25:
            # Figura que passa um pouco do meio é da coluna onde está quase toda.
            i.coluna = 0 if meio - i.x0 > i.x1 - meio else 1
    # Uma linha da esquerda que passa um pouco do meio, mas acaba antes de onde começa a coluna da direita, não é larga.
    comecos = Counter(round(i.x0) for i in itens if not i.figura and i.coluna == 1)
    fim_da_direita = max((i.y1 for i in itens if not i.figura and i.coluna == 1), default=0)  # abaixo dela, a linha ocupa a folha
    margem = min((x for x in comecos if sum(comecos[x + e] for e in (-1, 0, 1)) >= 3), default=0)
    for i in itens:
        if i.coluna == -1 and not i.figura and i.x0 < meio - 60 and i.x1 <= margem - 4 and i.x1 <= meio + 25 and i.y0 < fim_da_direita:
            i.coluna = 0
    direita = sum(1 for i in itens if not i.figura and i.coluna == 1)
    largas = sum(1 for i in itens if not i.figura and i.coluna == -1)
    if direita == 0 or (largas > direita and not _duas_colunas_lado_a_lado(itens, meio)):
        # Página de uma coluna só: as linhas curtas não são uma coluna à parte.
        for i in itens:
            i.coluna = 0
        return _da_esquerda_para_a_direita(sorted(itens, key=lambda i: (i.y0, i.x0)))
    largos = sorted((i for i in itens if i.coluna == -1), key=lambda i: i.y0)
    for i in itens if largos else ():  # o número de uma questão que ocupa a largura toda é dela, e não da coluna da esquerda
        if i.coluna == 0 and not i.figura and i.negrito and re.fullmatch(r"(?:quest[ãa]o\s*)?\d{1,3}\W*", i.simples.strip(), re.I) \
                and any(abs(l.x0 - i.x0) < 12 and 0 <= l.y0 - i.y1 < 1.5 * (i.y1 - i.y0) for l in largos) \
                and not any(o.coluna == 1 and o.y1 > i.y0 and o.y0 < i.y1 for o in itens):  # fmt: skip
            i.coluna = -1
            largos.append(i)
    largos += _depois_das_duas_colunas(itens, largos)
    largos.sort(key=lambda i: i.y0)
    cortes = [-1.0] + [i.y0 for i in largos] + [1e9]
    saida = []
    for n in range(len(cortes) - 1):
        de, ate = cortes[n], cortes[n + 1]
        faixa = [i for i in itens if i.coluna != -1 and de <= (i.y0 + i.y1) / 2 < ate]
        for coluna in (0, 1):
            saida += _da_esquerda_para_a_direita(sorted((i for i in faixa if i.coluna == coluna), key=lambda i: (i.y0, i.x0)))
        if n < len(largos):
            saida.append(largos[n])
    resto = [i for i in itens if i not in saida]
    return saida + sorted(resto, key=lambda i: i.y0)


_NUMERO_NA_FRENTE = re.compile(r"\W*(?:quest[ãa]o\s*)?(\d{1,3})\s*[.):\t–-]", re.I)


def _depois_das_duas_colunas(itens, largos):
    """A coluna da direita acaba na questão 9 e, embaixo das duas, "10. Leia a tira." abre a parte da folha de uma coluna só: a linha é
    curta e parecia da coluna da esquerda, lida antes da direita. Ela e as que vêm até a primeira linha larga são dessa parte."""
    saida = []
    for i in (i for i in itens if largos and i.coluna == 0 and not i.figura):
        numero = _NUMERO_NA_FRENTE.match(i.simples)
        fim = min((l.y0 for l in largos if l.y0 >= i.y0), default=None)
        if not numero or fim is None:
            continue
        direita = sorted((o for o in itens if o.coluna == 1 and not o.figura and o.y0 < fim), key=lambda o: o.y0)
        numeros = [int(m[1]) for o in direita if (m := _NUMERO_NA_FRENTE.match(o.simples))]
        if numeros and numeros[-1] == int(numero[1]) - 1 and all(o.y1 <= i.y0 + 2 for o in direita):
            saida += [o for o in itens if o.coluna == 0 and i.y0 <= o.y0 < fim]
            break
    for i in saida:
        i.coluna = -1
    return saida


def _da_esquerda_para_a_direita(itens):
    """Uma fórmula ou um ícone no meio da linha a parte em pedaços de alturas um pouco diferentes, e o da direita às vezes
    vinha antes: "[fórmula], em que x > 0, julgue os / Considerando que". Na mesma altura, o da esquerda vem primeiro."""
    for k in range(1, len(itens)):
        n = k
        while n > 0 and _vem_antes(itens[n], itens[n - 1]):
            itens[n - 1], itens[n] = itens[n], itens[n - 1]
            n -= 1
    return itens


def _vem_antes(a, b):
    if a.figura or a.x1 > b.x0 + 3 or b.figura and b.y1 - b.y0 > 3 * (a.y1 - a.y0):
        return False
    return min(a.y1, b.y1) - max(a.y0, b.y0) >= 0.7 * min(a.y1 - a.y0, b.y1 - b.y0)


def ler(documento, andamento=None):
    """Lê o PDF todo. `documento` é um caminho ou um pymupdf.Document.

    `andamento(pagina, total)` é chamado antes de cada página; para cancelar, ele levanta uma exceção."""
    pymupdf.TOOLS.store_shrink(100)  # o que o pymupdf guardou da prova anterior: em centenas de provas, enchia a memória
    doc = documento if isinstance(documento, pymupdf.Document) else pymupdf.open(documento)
    letras_perdidas.devolver(doc)
    enfeites, repetidas = _enfeites(doc), _imagens_repetidas(doc)
    paginas, dos_sinais = [], sinais.Sinais()
    for numero, pagina in enumerate(doc):
        if andamento:
            andamento(numero + 1, len(doc))
        altura, largura = pagina.rect.height, pagina.rect.width
        tracos, desenhos = _tracos_e_desenhos(pagina, altura, enfeites)
        figuras = _figuras(pagina, desenhos, tracos, altura, repetidas)
        linhas = _linhas_da_pagina(pagina, numero, tracos, figuras, desenhos, dos_sinais)
        itens = linhas + [Figura(numero, f.x0, f.y0, f.x1, f.y1) for f in figuras]
        paginas.append((itens, altura, largura))

    # Cabeçalho e rodapé: o que se repete na mesma faixa em boa parte das páginas, e números de página.
    vezes = Counter()
    for itens, altura, _ in paginas:
        vezes.update({_assinatura(i.simples) for i in itens if not i.figura and _na_faixa(i, altura)
                      and len(re.findall(r"[^\W\d_]", i.simples)) >= 3
                      and not re.fullmatch(r"[\W_]*quest[ãa]o\s*\d+[\W_]*", i.simples, re.I)  # "▬ QUESTÃO 02 ▬▬▬" também
                      and not re.match(r"\s*\(?\s*quest[õo]es\s+(de\s+)?\d+\s*(a|até|e)\s*\d+", i.simples, re.I)
                      and not re.match(r"\s*(texto|figura|tabela|gr[áa]fico|quadro)\s+\d+.{0,40}\bquest", i.simples, re.I)
                      and not (i.negrito and re.match(r"\s*\d", i.simples))  # número de questão no alto da coluna
                      and not re.match(r"\s*\d{1,3}\s*[.)]\s*[^\W\d_]", i.simples)  # "01) Assinale a alternativa CORRETA." no alto de várias páginas
                      and not re.match(r"\s*(?:Considere|Assinale|Leia|Analise|Observe|Indique|Marque)\b", i.simples)  # o enunciado que começa no pé de duas páginas
                      and not re.match(r"\s*\(?\s*[a-eA-E]\s*\)\s*\S", i.simples)  # "b) Somente o item II está correto." no pé de três páginas
                      and not _e_a_proxima_alternativa(i, itens) and not _continua_a_de_cima(i, itens)})  # fmt: skip
    minimo = max(2, int(len(paginas) * 0.3))
    codigos = _codigos_no_pe(paginas)
    leitura = Leitura(paginas=len(paginas))
    for itens, altura, largura in paginas:
        corpo = []
        codigo = [i for i in itens if any(abs(i.y0 - y) < 1.5 for y in codigos.get(_codigo_no_pe(i), ()))]
        for i in itens:
            numero = not i.figura and _numero_de_pagina(i) and not (i.y1 < altura / 2 and _abre_linha(i, itens, vezes, minimo))
            if any(i is c for c in codigo) or numero and any(abs(i.y0 + i.y1 - c.y0 - c.y1) < 16 for c in codigo):
                leitura.repetidas.append((i.simples.strip(), "topo" if i.y1 < altura / 2 else "rodape"))
            elif not i.figura and _na_faixa(i, altura) and (vezes[_assinatura(i.simples)] >= minimo or numero):
                leitura.repetidas.append((i.simples.strip(), "topo" if i.y1 < altura / 2 else "rodape"))
            else:
                corpo.append(i)
        corpo = _ordem(corpo, _meio(corpo, largura))
        margens = {c: min((i.x0 for i in corpo if not i.figura and i.coluna == c), default=0) for c in (-1, 0, 1)}
        for i in corpo:
            if not i.figura:
                i.recuo = i.x0 - margens[i.coluna]
        leitura.itens += corpo
    leitura.com_texto = sum(len(i.simples) for i in leitura.itens if not i.figura) > 200 * max(1, len(paginas) // 4)
    return leitura


CODIGO_DA_PROVA = re.compile(r"(?:\d{1,3}\s+)?([A-Z]{3,6}\d{0,4}/)[^\s/]+(?:/[^\s/]+)*(?:\s+\d{1,3})?")


_HORA_DO_ARQUIVO = re.compile(r"\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}(?::\d{2})?")
_NOME_DO_ARQUIVO = re.compile(r"(\d{2,3}_[A-Z])\w+(?:[_-]\w+)+(?:\s+\d{1,3})?")


def _codigo_no_pe(linha):
    """O começo do código da prova ("PMSP/" em "PMSP/AsTécAdm/Port  4"), que muda com a matéria; None no que não é código. A hora em
    que o arquivo foi feito ("18/4/2008 10:25:21") e o nome dele ("017_ConsTecLeg_Jornalismo3 3") também são do pé."""
    texto = "" if linha.figura else linha.simples.strip()
    if _HORA_DO_ARQUIVO.fullmatch(texto):
        return "hora"
    m = CODIGO_DA_PROVA.fullmatch(texto) or _NOME_DO_ARQUIVO.fullmatch(texto)
    return m[1] if m else None


def _codigos_no_pe(paginas):
    """{"PMSP/": [747.0]}: o código que a prova imprime no pé (ou no alto), muitas vezes um pouco para dentro da faixa.
    Só conta o que está na mesma altura em quase metade das páginas."""
    alturas = defaultdict(list)
    for itens, altura, _ in paginas:
        for i in itens:
            if (codigo := _codigo_no_pe(i)) and (i.y1 < altura * 0.13 or i.y0 > altura * 0.82):
                alturas[codigo].append(i.y0)
    return {codigo: {y for y in ys if sum(abs(y - o) < 1.5 for o in ys) >= max(3, len(paginas) * 0.4)} for codigo, ys in alturas.items()}


def _e_a_proxima_alternativa(linha, itens):
    """"E Todos os itens estão certos." no pé de várias páginas não é rodapé: logo acima, na mesma margem, está a "D"."""
    letra = re.match(r"\s*\(?([B-E])\)?\s+\S", linha.simples)
    if not letra:
        return False
    antes = re.compile(r"\s*\(?" + chr(ord(letra[1]) - 1) + r"\)?\s+\S")
    return any(not o.figura and abs(o.x0 - linha.x0) < 2 and 0 < linha.y0 - o.y0 < 150 and antes.match(o.simples) for o in itens)


def _continua_a_de_cima(linha, itens):
    """"pulmonar." no pé de duas páginas não é rodapé: é o fim da frase da linha de cima, na mesma margem e encostada nela."""
    texto = linha.simples.strip()
    if not texto[:1].islower() or re.search(r"www|http|@|\.(?:com|org|gov|br)\b", texto):
        return False
    altura = max(1.0, linha.y1 - linha.y0)
    return any(not o.figura and o is not linha and abs(o.x0 - linha.x0) < 2 and -0.3 * altura < linha.y0 - o.y1 < 0.6 * altura
               and o.x1 - o.x0 > 150 and abs(o.tamanho - linha.tamanho) < 0.6 and re.search(r"[\w,-]\s*$", o.simples) for o in itens)  # fmt: skip


def _numero_de_pagina(linha):
    """Só número (ou "Página 3 de 20"), sem negrito: o número da questão costuma vir em negrito."""
    texto = linha.simples.strip().lower()
    return not linha.negrito and bool(re.fullmatch(r"(p[áa]gina|p[áa]g\.)?\s*\d+(\s*(de|/)\s*\d+)?", texto))


def _na_beirada(caixa, figura):
    """A linha passa da borda de cima ou de baixo da figura, com o meio dela a menos de 4 pontos da borda."""
    meio = (caixa.y0 + caixa.y1) / 2
    return (caixa.y1 > figura.y1 + 1 and figura.y1 - meio < 4) or (caixa.y0 < figura.y0 - 1 and meio - figura.y0 < 4)


def _abre_linha(numero, itens, vezes, minimo):
    """O número tem texto logo à direita, na mesma linha: é o número da questão no alto da coluna (sem
    negrito em algumas bancas), não o da página, que fica sozinho. O número da questão fica alinhado com
    outras linhas da coluna (as alternativas); o número de linha de um texto fica sozinho na margem."""
    texto_ao_lado = any(not j.figura and j is not numero and abs(j.y0 - numero.y0) < 3 and 0 <= j.x0 - numero.x1 < 40
                        and len(re.findall(r"[^\W\d_]", j.simples)) >= 3 and vezes[_assinatura(j.simples)] < minimo
                        for j in itens)  # fmt: skip
    alinhado = any(not j.figura and j is not numero and abs(j.x0 - numero.x0) < 2 and not re.fullmatch(r"\s*\d{1,3}\s*", j.simples)
                   for j in itens)  # fmt: skip
    return texto_ao_lado and alinhado


def _na_faixa(item, altura):
    return item.y1 < altura * FAIXA + 4 or item.y0 > altura * (1 - FAIXA) - 4


def recortar(documento, figura, resolucao=150):
    """PNG da área da figura, com uma pequena margem."""
    pagina = documento[figura.pagina]
    area = (figura.retangulo + (-2, -2, 2, 2)) & pagina.rect
    return pagina.get_pixmap(clip=area, dpi=resolucao).tobytes("png")


# Parágrafos


# Item de lista: "I.", "1.", "a)", traço ou bolinha, e o "( )" de marcar verdadeiro ou falso.
_ITEM = re.compile(r"^([IVX]+\s*[.)–-]|\d+\s*[.)]\s|[a-z]\)\s|[-•●▪◦]\s|\(\s*\)\s)")


_ITEM_COM_SINAL = re.compile(
    r"^(?:\(\s*(?:\.{2,}|_+)?\s*\)|(\(\s*(?:[IVX]{1,5}|[ivx]{1,5}|\d{1,2})\s*\))|[ivx]{1,4}\)|\d{1,2}\s*[-–](?=\s+(?:[^\W\d_]{2,}|[AEOÀÉ]\s))|\d{1,2}ª(?=\s+[A-ZÀ-Ü]))\s+(?=\S)")
_ITEM_SEM_SINAL = re.compile(r"^(?:([IVX]{1,5})|(\d{1,2}))\s+(?=[^\s\d.,;:)%=+×/°ºª–-])")
_ACABOU = re.compile(r"[.;:!?,…”\")\]]$|(?:^|\s)(?:e|ou|and|or|y)$")
_ROMANOS = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII")
# "Situação do", "um dos": a frase continua na linha de baixo, mesmo recuada.
_LIGACAO_NO_FIM = re.compile(
    r"(?:^|\s)(?:[aeo]|as|os|ao|aos|à|às|d[aeo]s?|n[ao]s?|em|um|uma|que|com|por|para|pel[ao]s?|ou|se|sua?s?|seus?|the|of|and|to|in|an|for|y|el|la|los|las|del|en|con)$|,$", re.I)


def _fileiras(linhas):
    """As linhas do PDF que são uma linha só na folha (o "II" num pedaço e o texto dele noutro): listas de posições."""
    fileiras = []
    for posicao, l in enumerate(linhas):
        if l.figura:
            continue
        de_antes = linhas[fileiras[-1][-1]] if fileiras else None
        if de_antes is not None and (l.pagina, l.coluna) == (de_antes.pagina, de_antes.coluna) and abs(l.y0 - de_antes.y0) < 2 and l.x0 >= de_antes.x1 - 1:
            fileiras[-1].append(posicao)
        else:
            fileiras.append([posicao])
    return fileiras


def _comecos_de_item(linhas):
    """As posições em que começa um item de lista que `_ITEM` não conhece: "( ) A NR 15...", "(...) Esta tecnologia...",
    "ii) Escreva...", "2- Responsáveis..." e o número sozinho ("I a laicidade...", "1 The new..."), se há outro em seguida."""
    comecos, soltos, filas, cima = set(), [], _fileiras(linhas), ""
    for fila in filas:
        inteira = " ".join(linhas[p].simples.strip() for p in fila)
        marca = _ITEM_COM_SINAL.match(inteira)
        # "assinale / (V) para a verdadeira": entre parênteses só é item depois de uma frase que acabou.
        if _ITEM.match(inteira) or marca and (not marca[1] or not cima or _ACABOU.search(cima)):
            comecos.add(fila[0])
        cima = linhas[fila[-1]].simples.rstrip()
        if achado := _ITEM_SEM_SINAL.match(inteira):
            if achado[2] or achado[1] in _ROMANOS:
                numero = int(achado[2]) if achado[2] else _ROMANOS.index(achado[1]) + 1
                soltos.append((bool(achado[1]), numero, fila[0]))
    ordem = {fila[0]: k for k, fila in enumerate(filas)}
    for romano in (True, False):
        serie = []
        for tipo, numero, posicao in soltos + [(romano, 0, -1)]:
            if tipo != romano:
                continue
            cima = linhas[filas[ordem[posicao] - 1][-1]].simples.rstrip() if posicao >= 0 and ordem[posicao] else ""
            # O item de antes acabou ("...pensamento;", "...e")? "aprovados em / 2 turnos" não é item.
            acabou = not cima or _ACABOU.search(cima) is not None
            if serie and numero == serie[-1][0] + 1 and acabou and abs(linhas[posicao].recuo - linhas[serie[-1][1]].recuo) <= 6:
                serie.append((numero, posicao))
                continue
            if len(serie) >= 2 and any(b - a > 1 or romano for (_, a), (_, b) in zip(serie, serie[1:])):
                comecos.update(p for _, p in serie)
            serie = [(numero, posicao)] if numero == 1 and acabou else []
    return comecos


def _versos(linhas, itens=()):
    """As posições em que começa um verso (ou outra linha que o autor quebrou de propósito): a primeira palavra dela
    ainda cabia na linha de cima. Só conta quando são quatro linhas ou mais assim, e o parágrafo comum fica de fora."""
    filas = _fileiras(linhas)
    dados = []
    for fila in filas:
        primeira, ultima = linhas[fila[0]], linhas[fila[-1]]
        inteira = " ".join(linhas[p].simples.strip() for p in fila)
        dados.append((primeira, ultima.x1, inteira, max(1.0, primeira.y1 - primeira.y0)))

    def cabia(k, direita):
        """A primeira palavra da fileira k caberia no fim da de cima?"""
        l, x1, inteira, _ = dados[k]
        letra = max(2.0, (x1 - l.x0) / max(1, len(inteira)))
        palavra = len(inteira.split(" ", 1)[0]) + 1
        return direita - dados[k - 1][1] > palavra * letra * 1.1 + 4

    comecos, trecho, margem = set(), [], [0.0]

    def e_verso(k):
        return re.match(r"\W*[A-ZÀ-Ü]", dados[k][2]) is not None

    def conferir(pedaco):
        if len(pedaco) < 4:
            return
        direita = max(dados[k][1] for k in pedaco)
        proporcao = sum(cabia(k, direita) for k in pedaco[1:]) / (len(pedaco) - 1)
        maiusculas = sum(map(e_verso, pedaco)) / len(pedaco)
        iguais = sum(abs(dados[a][1] - dados[b][1]) < 3 for a, b in zip(pedaco, pedaco[1:])) / (len(pedaco) - 1)
        if iguais <= 0.4 and (proporcao >= (0.5 if len(pedaco) >= 6 else 0.6) and maiusculas >= 0.7 or proporcao >= 0.7 and len(pedaco) >= 6):
            # As linhas cheias das pontas são do comando; numa lista, a linha cheia continua o item na de baixo.
            lista = sum(filas[k][0] in itens or "...." in dados[k][2] for k in pedaco) >= 2
            quebras = pedaco[1:]
            while quebras and not cabia(quebras[0], margem[0]):
                quebras.pop(0)
            while quebras and not cabia(quebras[-1], margem[0]):
                quebras.pop()
            for k in quebras:
                de_cima = dados[k - 1][2].rstrip()
                if not lista:
                    vale = cabia(k, margem[0]) or not _LIGACAO_NO_FIM.search(de_cima.rstrip(","))
                elif filas[k][0] in itens or _ACABOU.search(de_cima):
                    vale = cabia(k, margem[0])
                else:  # "...dos ramos do Ministério / Público, auxiliado": só se a de cima acabou bem antes da margem
                    vale = e_verso(k) and margem[0] - dados[k - 1][1] > 0.25 * (margem[0] - dados[k - 1][0].x0)
                if vale:
                    comecos.add(filas[k][0])

    def fechar():
        """No trecho corrido, os pedaços em que quase toda linha acaba antes da margem (o comando, em linhas cheias, fica de fora)."""
        if len(trecho) < 4:
            return
        margem[0] = direita = max(dados[k][1] for k in trecho)
        pedaco, cheias = [trecho[0]], 0
        for k in trecho[1:]:
            cheias = 0 if cabia(k, direita) else cheias + 1
            if cheias and (cheias > 2 or not e_verso(k)):
                conferir(pedaco[:len(pedaco) - cheias + 1] if cheias > 1 else pedaco)
                pedaco, cheias = [k], 0
                continue
            pedaco.append(k)
        conferir(pedaco)

    for k in range(len(dados)):
        if trecho:
            l, de_cima = dados[k][0], dados[k - 1][0]
            distancia = l.y0 - de_cima.y1
            junto = (l.pagina, l.coluna) == (de_cima.pagina, de_cima.coluna) and distancia < 2.5 * dados[k][3] and abs(l.tamanho - de_cima.tamanho) < 1.5
            if not junto or filas[k][0] != filas[k - 1][-1] + 1:
                fechar()
                trecho = []
        trecho.append(k)
    fechar()
    return comecos


def _continua_recuada(l, anterior, direita):
    """A linha recuada continua a frase da de cima (parágrafo com o recuo ao contrário: "I a laicidade como / do Estado")?"""
    fim, comeco = anterior.simples.rstrip(), l.simples.lstrip()
    if not fim or not comeco or fim[-1] in ".;:!?…" or (l.pagina, l.coluna) != (anterior.pagina, anterior.coluna) or l.negrito != anterior.negrito:
        return False
    if _LIGACAO_NO_FIM.search(fim) or re.match(r"[^\W\d_]", comeco) and comeco[0].islower():
        return True
    return anterior.x1 > direita - 12 and re.match(r"\W{0,2}[\w(]", comeco) is not None


def juntar_linhas(linhas, recuo_de_paragrafo=6):
    """Linhas -> texto, uma linha por parágrafo.

    Começa parágrafo novo: a linha recuada depois de uma sem recuo (primeira linha de parágrafo), um
    espaço maior entre as linhas, letra de outro tamanho, o fim de um título em negrito, ou um item
    de lista (I., 1., a), -). A linha recuada logo depois de um item é continuação dele.
    """
    partes, anterior, em_item = [], None, False
    recuo_anterior = 0.0  # o recuo do começo da linha de cima, mesmo quando ela veio em pedaços
    mesma_linha = False
    do_programa, era_do_programa = linhas_de_programa.recuos(linhas), False
    comecos, direita = _comecos_de_item(linhas), {}
    versos = _versos(linhas, comecos)
    for l in linhas:
        if not l.figura:
            direita[l.pagina, l.coluna] = max(l.x1, direita.get((l.pagina, l.coluna), 0))
    for posicao, l in enumerate(linhas):
        if l.figura:
            continue
        texto = l.texto.strip()
        if posicao in do_programa:  # cada linha do programa na sua linha, sem marcas de negrito e com o recuo dela
            texto = l.simples.strip()
        # A seta da versão com respostas ("▶(A) ...") também começa um item.
        item = posicao in comecos or bool(_ITEM.match(l.simples.strip())) or l.simples.strip()[:1] in "►▶➤→"
        pendurada = False
        if item and anterior is not None and anterior.simples.count("(") > anterior.simples.count(")"):
            item = False  # "(linha" no fim da linha anterior e "13) e ..." nesta: é continuação, não item
        if anterior is None:
            novo = True
        else:
            distancia = l.y0 - anterior.y1
            altura = max(1.0, anterior.y1 - anterior.y0)
            recuada = l.recuo - recuo_anterior > recuo_de_paragrafo and recuo_anterior <= recuo_de_paragrafo
            # Texto justificado às vezes chega partido em dois pedaços na mesma altura: é a mesma linha.
            mesma_linha = (l.pagina == anterior.pagina and l.coluna == anterior.coluna
                           and abs(l.y0 - anterior.y0) < 2 and l.x0 >= anterior.x1 - 1)
            if posicao in do_programa and era_do_programa and re.fullmatch(r"\d{1,3}", anterior.simples.strip()):
                # O número da linha do programa, em letra de outro tamanho, e a linha.
                mesma_linha = l.x0 >= anterior.x1 - 1 and min(l.y1, anterior.y1) - max(l.y0, anterior.y0) > 0.5 * (anterior.y1 - anterior.y0)
            fim, comeco = anterior.simples.rstrip(), l.simples.lstrip()[:1]
            pendurada = recuada and not em_item and not item and _continua_recuada(l, anterior, direita[l.pagina, l.coluna])
            # A frase com lacunas numeradas vem com as linhas bem afastadas; a palavra partida continua sempre.
            continua = comeco.islower() and (re.search(r"[^\W\d_]-$", fim) or (fim[-1:] not in ".;:!?" and "___" in partes[-1] + l.simples))
            # O mesmo no texto com as linhas bem afastadas: a de cima vai até a margem, não acaba a frase, e a de baixo a continua.
            cheia = anterior.x1 > direita[l.pagina, l.coluna] - 0.04 * max(150, direita[l.pagina, l.coluna] - anterior.x0) if l.coluna == anterior.coluna and l.pagina == anterior.pagina else False
            continua = continua or (cheia and comeco.islower() and re.search(r"[^\W\d_],?$|\d,?$", fim) is not None and distancia < altura * 1.8
                                    and abs(l.x0 - anterior.x0) < 30 and posicao not in versos)
            novo = not mesma_linha and (
                item
                or (recuada and not em_item and not pendurada)
                or (l.coluna == anterior.coluna and l.pagina == anterior.pagina and distancia > altura * 0.9 and not continua)
                or abs(l.tamanho - anterior.tamanho) >= 1.5
                or (anterior.negrito and not l.negrito)
                or (em_item and not recuada and (l.recuo + 6 < recuo_anterior
                                                 or (anterior.simples.rstrip()[-1:] in ".;!?" and l.simples[:1].isupper())))
                or (anterior.simples.rstrip().endswith(":") and l.simples[:1].isupper() and not recuada)
            )
        if anterior is not None and not mesma_linha and (posicao in do_programa or era_do_programa or posicao in versos):
            novo = True
        if novo and posicao in do_programa:
            texto = linhas_de_programa.com_recuo(texto, do_programa[posicao])
        era_do_programa = posicao in do_programa
        em_item = item or (em_item and not novo) or pendurada and not novo
        if anterior is None or not mesma_linha:
            recuo_anterior = l.recuo
        if novo:
            partes.append(texto)
        else:
            fim = partes[-1]
            if fim.endswith("-") and len(fim) > 1 and fim[-2].isalpha() and texto[:1].islower():
                partes[-1] = fim + texto
            elif _HIFEN_REPETIDO.search(fim) and re.match(r"-[^\W\d_]", texto):  # "contrapõe-" e "-se": o hífen da palavra, impresso nas duas linhas
                partes[-1] = fim + texto[1:]
            else:
                partes[-1] = fim + " " + texto
        anterior = l
    return "\n".join(_emendar_marcas(re.sub(r"[ \t]+", " ", p)) for p in partes)


_HIFEN_REPETIDO = re.compile(r"[^\W\d_]-$")
_ALTO = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_COM_NUMERO = re.compile(r"^(\W*)0*(\d{1,3})(?=\s+[^\s–=-]|\s*$)")


_DE_PROGRAMA = re.compile(r"[{};=]\s*$|^\W*\d*\s*(?:#|//|</?\w)|\w\s*(?:=|<-|←|:=|==|<=|>=|\+\+)\s*[\w\"']|\w\([^)]*\)\s*$|\b(?:while|enquanto|escreva|print\w*|return|begin|else|endif|select|from)\b.*\W$", re.I)


def sem_numeros_de_linha(itens, de_apoio=True):
    """O texto com as linhas numeradas na margem ("01 Quem não adora uma comprinha 02 para quebrar a rotina"): o número sai
    do meio da frase. De cinco em cinco fica um sinal pequeno, "⁽⁵⁾", porque há questão que cita a linha.

    Uma lista numerada não muda: nela cada linha começa uma frase. Num texto de apoio (`de_apoio`), seis linhas bastam."""
    numeros = [(k, int(m[2])) for k, i in enumerate(itens) if not i.figura and (m := _COM_NUMERO.match(i.simples))]
    if len(numeros) < 2:
        return itens
    linhas = [i for i in itens if not i.figura]
    alturas = {(i.pagina, i.coluna, round(i.y0 / 4)) for i in linhas}
    melhor = []  # a fila mais comprida em que o número cresce de um em um (ou de cinco em cinco)
    for passo in (1, 5):
        filas = {}
        for k, n in numeros:
            anterior = filas.get(n - passo) if passo == 1 or n % 5 == 0 else None
            fila = (anterior or []) + [k]
            if len(fila) > len(filas.get(n, [])):
                filas[n] = fila
        comprida = max(filas.values(), key=len)
        sozinhos = all(re.fullmatch(r"\W*\d{1,3}\W*", itens[k].simples) for k in comprida)
        restos = [itens[k].simples[_COM_NUMERO.match(itens[k].simples).end():].strip() or next((i.simples.strip() for i in itens[k + 1 : k + 2] if not i.figura), "")
                  for k in comprida]  # fmt: skip
        no_meio = sum(r[:1].islower() for r in restos) >= 0.4 * len(restos)
        quantas = 4 if passo == 5 else 2 if no_meio and len(comprida) >= 0.6 * len(alturas) else 6
        if len(comprida) >= quantas and (de_apoio or no_meio) and (passo == 1 or sozinhos) and len(comprida) > len(melhor):
            melhor, do_passo = comprida, passo
    codigo = sum(bool(_DE_PROGRAMA.search(i.simples.strip())) for i in linhas)
    if not melhor or codigo > len(linhas) / 4 or do_passo == 1 and len(melhor) < 0.4 * len(alturas):
        return itens  # poucas linhas numeradas: uma lista, uma tabela; ou um programa, em que o número é da linha mesmo
    saida, sinal = [], ""
    for k, item in enumerate(itens):
        if k in melhor:
            m = _COM_NUMERO.match(item.simples)
            if int(m[2]) % 5 == 0:
                sinal = f"⁽{str(int(m[2])).translate(_ALTO)}⁾ "
            resto = re.sub(r"^([*_]*)\s*0*\d{1,3}(?:([*_]+)\s*|\s+|$)", lambda r: "" if r[2] else r[1], item.texto.strip(), count=1)
            simples = item.simples[m.end():].strip()
            if not simples:
                continue
            item = _copia(item, sinal + resto, sinal + simples)
            sinal = ""
        elif sinal and not item.figura:
            item, sinal = _copia(item, sinal + item.texto.lstrip(), sinal + item.simples.lstrip()), ""
        saida.append(item)
    return saida


def _copia(item, texto, simples):
    nova = copy.copy(item)
    nova.texto, nova.simples = texto, simples
    return nova


def _emendar_marcas(texto):
    texto = re.sub(r"(?<=[^\s*])\*\* \*\*(?=[^\s*])", " ", texto)
    texto = re.sub(r"(?<=[^\s_])__ __(?=[^\s_])", " ", texto)
    return re.sub(r"(?<=[^\s*])\* \*(?=[^\s*])", " ", texto)
