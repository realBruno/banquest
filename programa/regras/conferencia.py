"""A conferência de uma prova lida, antes de ela entrar no programa: cada questão é comparada com o PDF de onde saiu.

A prova lida passa por aqui, e cada questão sai verde (nada a dizer), amarela (entra, com a imagem da prova impressa) ou
vermelha (não entra, e a lista diz por quê). Um defeito da prova toda (gabarito que não bate, letras trocadas) deixa a prova
inteira na sala de espera.

A comparação é pelas letras: sem acento, sem maiúsculas, sem espaços e sem as letras que as ligaduras do PDF perdem (f, i, t, l).
Um trecho só conta como sobra ou falta quando passa de umas dez letras: a emenda entre duas linhas lidas em outra ordem não é defeito.

O que é conferido está em TIPOS. Defeito novo que uma leitura achar ganha um tipo aqui e um teste em testes/test_conferencia.py.
"""

import json
import re
import sqlite3
import statistics
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from functools import lru_cache
from multiprocessing import get_context
from pathlib import Path

import pymupdf

from programa.regras import bancas, chamadas, formulas, hifens, ilegiveis, leitor, marcas, pdf, recortes, textos_soltos, titulos_colados

VERDE, AMARELA, VERMELHA = "verde", "amarela", "vermelha"
TIPOS = {
    "sobra": "tem um trecho que não é dela",
    "corte": "falta um trecho que a prova traz",
    "ordem": "as frases estão fora de ordem",
    "seguinte": "o fim da última alternativa foi parar na questão seguinte",
    "sem texto": "a prova dá um texto para ela, e ele não está junto",
    "texto de outra": "está com um texto de apoio que não é dela",
    "sem figura": "fala de uma figura que ela não mostra",
    "formula": "a fórmula saiu embaralhada",
    "expoente": "o expoente perdeu o lugar",
    "fracao": "a fração perdeu o traço",
    "palavra": "tem palavra partida ou colada em outra",
    "ilegivel": "tem letra que não se lê",
    "sublinhado": "o sublinhado não existe na prova",
    "dados": "o quadro de dados ficou dentro das alternativas",
    "destaque": "a palavra em destaque não está destacada",
    "lacuna": "a lacuna para completar sumiu",
    "alternativas": "as alternativas não estão certas",
    "resposta": "a resposta aparece na questão",
    "capa": "traz as instruções da capa",
    "recorte": "o recorte da prova não mostra a questão inteira",
    "nao achada": "não achei a questão na página para conferir",
    "nao lida": "a leitura não a separou das outras",
    "repetido": "a prova tem duas questões com este número (opção de língua), e não dá para saber de qual é a resposta",
    "gabarito": "a resposta não bate com a mesma questão em outra prova",
}

_FIGURA = re.compile(r"\[figura \d+\]")
PERDIDA = 0.2  # com mais vermelhas que isto numa prova, nem as outras são de confiança
_JANELA = 12
_FOLGA = 9  # letras de fora que ainda podem ser só a emenda
_PERDIDAS = frozenset("fitl")  # as letras das ligaduras


# As letras


_INVISIVEL = re.compile(r"\u00ad\s?(?=[a-zà-ÿ])|[\u00ad\u200b\u200e\u200f\u2060\ufeff\x07]")


def sem_invisiveis(texto):
    """"n\u00adúmeros" (com o hífen que só aparece na quebra da linha), a separação de linha e outros sinais que não se veem saem do texto."""
    novo = _INVISIVEL.sub("", texto.replace("\u2028", " "))
    return re.sub(r"(?<=\S)  +(?=\S)", " ", novo) if novo != texto else texto


@lru_cache(maxsize=4000)
def letras(texto):
    """(as letras e os algarismos que se comparam, o lugar de cada um no texto)."""
    saida, lugares = [], []
    for i, sinal in enumerate(texto or ""):
        for c in unicodedata.normalize("NFKD", sinal.lower()):
            if c.isascii() and c.isalnum() and c not in _PERDIDAS:
                saida.append(c)
                lugares.append(i)
    return "".join(saida), lugares


def _sem_figuras(texto):
    return _FIGURA.sub(" ", texto or "").replace(ilegiveis.IMPRESSA, " ").replace(ilegiveis.TEXTO_IMPRESSO, " ")


class Impresso:
    """Um texto em que se procuram trechos de outro."""

    def __init__(self, *partes):
        self.partes = [letras(_sem_figuras(p))[0] for p in partes]
        self.janelas = {p[i : i + _JANELA] for p in self.partes for i in range(len(p) - _JANELA + 1)}

    def fora(self, texto, folga=_FOLGA):
        """[trecho do `texto`]: o que ele tem e aqui não está."""
        texto = _sem_figuras(texto)
        nuas, lugares = letras(texto)
        if len(nuas) < _JANELA:
            return [texto.strip()] if len(nuas) >= 4 and not any(nuas in p for p in self.partes) else []
        ausentes = [nuas[i : i + _JANELA] not in self.janelas for i in range(len(nuas) - _JANELA + 1)]
        saida, i = [], 0
        while i < len(ausentes):
            if not ausentes[i]:
                i += 1
                continue
            j = i
            while j + 1 < len(ausentes) and ausentes[j + 1]:
                j += 1
            de = 0 if i == 0 else i + _JANELA - 1
            ate = len(nuas) if j == len(ausentes) - 1 else j + 1
            if ate - de > folga:
                saida.append(texto[lugares[de] : lugares[ate - 1] + 1].strip())
            i = j + 1
        return saida


def emendas(texto, impresso):
    """Em quantos pontos o texto pula de um lugar da página para outro (a ordem da leitura não é a da prova)."""
    nuas = letras(_sem_figuras(texto))[0]
    pulos, lugar, i = 0, 0, 0
    while i < len(nuas):
        tamanho = min(_JANELA, len(nuas) - i)
        achado = impresso.find(nuas[i : i + tamanho], lugar)
        if achado < 0:
            achado = impresso.find(nuas[i : i + tamanho])
            if achado < 0:
                i += 1
                continue
            pulos += 1
        while i < len(nuas) and achado < len(impresso) and nuas[i] == impresso[achado]:
            i, achado = i + 1, achado + 1
        lugar = achado
    return pulos


# A prova impressa

_TITULO_DE_MATERIA = re.compile(r"^(?:conhecimentos? |l[íi]ngua |no[çc][õo]es |legisla[çc][ãa]o|matem[áa]tica|racioc[íi]nio|atualidades|inform[áa]tica|direito |pol[íi]tica |forma[çc][ãa]o |(?:ingl[êe]s|espanhol)(?:$| t[ée]cnico| b[áa]sico| instrumental))", re.I)
_COMANDO = re.compile(r"\b(?:quest(?:ões|ão|ions?)|preguntas)\s+(?:de\s+)?(?:n[úu]meros?\s+|n[º°.]+\s*)?(?:from\s+|numbers?\s+)?\W{0,2}(\d{1,3})\W{0,2}(?:,\s*\d{1,3}\W{0,2}){0,3}\s*(a|à|e|y|ao|al|até|to|and|-|–)\s*\W{0,2}(\d{1,3})\b", re.I)
_DE_UMA = re.compile(r"\bquest(?:ão|ion)\s+(?:de\s+)?(?:n[úu]mero|number|n[º°.]+)\s*\W{0,2}(\d{1,3})\b", re.I)
_PEDE = re.compile(r"respond|refer|base|leia|leer|consider|utiliz|relacionad|ilustra|respeito|para as|para a|answer|use|text|observe|analise|lea|seguinte|relativ|tratam|assinale", re.I)
_DA_CAPA = re.compile(r"folha (?:de|para) (?:respostas|reda[çc][ãa]o)|cart[ãa]o(?:-| de | )resposta|fiscal (?:de|da) sala|dura[çc][ãa]o da prova|caderno de quest[õo]es|sa[íi]da do candidato", re.I)
_LIXO = re.compile(r"^\W*(?:r ?a ?s ?c ?u ?n ?h ?o|n ?[ãa] ?o a ?s ?s ?i ?n ?e.*|confidencial.*|\d+|quest[ãa]o \d+|\S*(?:vunesp|VNSP)\S*|(?:exame|quest[õo]es) .{0,20}objetivas?.*)\W*$|\b[A-Z]{4}\d{4}\b", re.I)


_ACABOU = re.compile(r"^\W*(?:\d{3}\. )?(?:concurso p[úu]blico|processo seletivo|prova (?:discursiva|dissertativa|pr[áa]tic|escrita|de reda)|reda[çc][ãa]o(?: em l[íi]ngua \w+)?$|pe[çc]a |quest[õo]es discursivas|estudo de caso|tema de reda|voc[êe] recebeu este caderno|tabela peri[óo]dica|s[ée]rie dos lantan[íi]dios|(?:nome|assinatura) do candidato|(?:em )?rascunho|os rascunhos|leia os textos .{0,40}reda[çc][ãa]o)", re.I)
_RODAPE = re.compile(r"\b[A-Za-z]{4}\d{4}\s?[/|_]\s?\d{2,3}(?!\d)|pcimark|www\.pciconcursos|^\W*[A-Z]{3,6}/\d{2,3}-\S+\W*$|^\W*confidencial at[ée] o momento", re.I)


class _Folha:
    """Uma página que guarda o que já leu: a conferência pergunta as mesmas coisas dezenas de vezes."""

    def __init__(self, pagina):
        self._pagina, self._lido = pagina, {}

    def __getattr__(self, nome):
        return getattr(self._pagina, nome)

    def _uma_vez(self, nome, *como, **mais):
        chave = (nome, *como, *((k, tuple(v) if k == "clip" and v is not None else v) for k, v in sorted(mais.items())))
        if chave not in self._lido:
            self._lido[chave] = getattr(self._pagina, nome)(*como, **mais)
        return self._lido[chave]

    def get_text(self, *como, **mais):
        return self._uma_vez("get_text", *como, **mais)

    def get_drawings(self):
        return self._uma_vez("get_drawings")

    def get_image_info(self):
        return self._uma_vez("get_image_info")


class _Caderno:
    def __init__(self, documento):
        self._documento, self._folhas = documento, {}

    def __getattr__(self, nome):
        return getattr(self._documento, nome)

    def __len__(self):
        return len(self._documento)

    def __getitem__(self, n):
        n = n if n >= 0 else len(self) + n
        if n not in self._folhas:
            self._folhas[n] = _Folha(self._documento[n])
        return self._folhas[n]

    def __iter__(self):
        return (self[n] for n in range(len(self)))


_ITEM = re.compile(r"\W*(?:[IVX]{1,4}|[1-9]|[a-jA-J])\s*[.)–-]|\(\s*\)")


def _item_que_continua(linhas):
    """"II. Linfogranuloma   b. Chlamydia" e, embaixo, "venéreo   c. Hemophilus": o resto do item da esquerda fica no meio dos da direita."""
    pares = [(e, d) for e, a in linhas for d, b in linhas if abs(e.y0 - d.y0) < 3 and e.x1 < d.x0 + 2 and e.x0 < d.x0 - 50 and _ITEM.match(a) and _ITEM.match(b)]
    for e, d in pares:
        if any(o is not d and abs(o.x0 - d.x0) < 6 for _, o in pares) and any(
            t[0].islower() and not _ITEM.match(t) and -2 < f.y0 - e.y1 < 0.6 * e.height and e.x0 - 2 < f.x0 < e.x0 + 40 and f.x1 < d.x0 + 2 for f, t in linhas
        ):
            return True
    return False


_CELULA_DE_NUMERO = re.compile(r"\(?[-–]?\s?(?:(?:R\$|US\$|\$) ?)?[-–]?\d{1,4}(?:[. ]\d{3})*(?:,\d+)?\)?\s?%?")


class Folhas:
    """A prova impressa: onde está cada questão e o que há em cada linha."""

    def __init__(self, documento, banca, numeros):
        self.prova = ilegiveis.Prova(documento, banca, numeros)
        self.documento = self.prova.documento = _Caderno(documento)
        self.numeros = self.prova.numeros
        self.prova.linhas = [[(r, sem_invisiveis(t), negrito) for r, t, negrito in linhas] for linhas in self.prova.linhas]
        self._regioes, self._textos, self._espacos, self._repetidas, self._quebras, self._inteiras, self._com_hifen, self._repetidos, self._donas = {}, {}, {}, None, None, None, None, None, None
        self._no_meio = self._no_fim_da_linha = self._codigos = self._sem_vao = self._enfeites = None
        self._desenhos, self._soltos, self._de_cima = {}, {}, {}
        self._as_de_uma_coluna()

    def _as_de_uma_coluna(self):
        """Na folha inteira de uma coluna só, a fonte alinhada à direita ("(IBGE, Atlas geográfico)") não é da outra coluna: é da questão que
        está em volta dela."""
        prova = self.prova
        for n, linhas in enumerate(prova.linhas if prova.duas_colunas else ()):
            na_direita = [r for r, _, _ in linhas if prova._metade(n, r.x0)]
            if 0 < 3 * len(na_direita) < sum(prova._no_meio(n, r) for r, _, _ in linhas) and not any(p == n and prova._metade(n, r.x0) for p, r in self.numeros.values()):
                prova._corte[n] = 0

    def regioes(self, numero):
        if numero not in self._regioes:
            self._regioes[numero] = self.prova.regioes(numero)
        return self._regioes[numero]

    def texto(self, numero):
        """O que está impresso na questão, sem o número dela, sem o rodapé e sem o que já é das seguintes."""
        if numero not in self._textos:
            self._textos[numero] = self._impresso(numero)
        return self._textos[numero]

    def espacos(self, numero):
        """Os espaços da questão impressa, ou os da prova toda (None)."""
        if numero not in self._espacos:
            self._espacos[numero] = Espacos(self.texto(numero) if numero else "\n".join(p.get_text() for p in self.documento))
        return self._espacos[numero]

    def cortada_ao_meio(self, p, area):
        """Há linhas ou figuras que atravessam o lado esquerdo da área: a folha é de uma coluna só, e a área é a metade direita dela."""
        coisas = [*(l[0] for l in self.prova.linhas[p]), *(r for r in self.desenhos(p) if r.x0 > 5)]  # no canto está a marca do sítio
        return any(r.x0 < area.x0 - 15 and r.x1 > area.x0 + 15 and area.y0 < (r.y0 + r.y1) / 2 < area.y1 for r in coisas)

    def com_hifen_no_meio(self):
        """As palavras que a prova escreve com hífen no meio de uma linha ("wi-fi"): nelas ele não é da quebra."""
        if self._no_meio is None:
            self._no_meio = {m.lower() for p in self.documento for m in re.findall(r"(?<![^\W\d_])[^\W\d_]{2,}-[^\W\d_]{2,}(?![^\W\d_])", p.get_text())}
        return self._no_meio

    def inteiras(self):
        """As palavras que a prova escreve numa linha só: a que outra alternativa traz inteira ("desencantam") não tem hífen."""
        if self._inteiras is None:
            self._inteiras = {m.lower() for p in self.documento for m in re.findall(r"(?<![^\W\d_]-)(?<![^\W\d_])[^\W\d_]{4,}(?![^\W\d_]|-)", p.get_text())}
        return self._inteiras

    def sem_vao(self):
        """{("econo", "mistas")}: o espaço que o PDF diz que existe, e que na página tem uma letra em cima."""
        if self._sem_vao is None:
            self._sem_vao = set()
            for linha in (l for p in self.documento for b in p.get_text("rawdict")["blocks"] for l in b.get("lines", [])):
                letras_dela = [(c["c"], c["bbox"][0], c["bbox"][2], s["size"]) for s in linha["spans"] for c in s["chars"]]
                texto = "".join(l[0] for l in letras_dela)
                for k in range(1, len(texto) - 1) if len(texto) == len(letras_dela) else ():
                    if texto[k] in " \u00a0" and texto[k - 1].isalpha() and texto[k + 1].isalpha() and -0.5 < (letras_dela[k + 1][1] - letras_dela[k - 1][2]) / letras_dela[k][3] < 0.04:
                        self._sem_vao.add((re.search(r"[^\W\d_]+$", texto[:k])[0], re.match(r"[^\W\d_]+", texto[k + 1 :])[0]))
        return self._sem_vao

    def com_hifen(self):
        """{("auto", "avaliação")}: as que a prova escreve com o hífen no meio da linha."""
        if self._com_hifen is None:
            self._com_hifen = {(_nome(m[1]), _nome(m[2])) for p in self.documento for m in re.finditer(r"([^\W\d_]+)(?=-([^\W\d_]+))", p.get_text())}
        return self._com_hifen

    def repetidos(self):
        """{("Herpes", "Zóster")}: as que começam a linha de baixo com o hífen, repetido ou não no fim da de cima."""
        if self._repetidos is None:
            self._repetidos = set(re.findall(r"([^\W_]+)[-\u00ad\u2010\u2011]?\s*\n\s*[-\u2010\u2011]([^\W\d_]+)", "\n".join(p.get_text() for p in self.documento)))
        return self._repetidos

    def quebras(self):
        """{("de", "tinham")}: as palavras que a prova partiu no fim da linha, e nunca escreve com o hífen no meio dela."""
        if self._quebras is None:
            texto = "\n".join(p.get_text() for p in self.documento)
            partidas = {(m[1].lower(), m[2]) for m in re.finditer(r"([^\W\d_]+)[-\u00ad\u2010]\s*\n\s*([a-zà-ÿ]+)", texto)}
            inteiras = {(m[1].lower(), m[2].lower()) for m in re.finditer(r"([^\W\d_]+)(?=-([^\W\d_]+))", texto)}
            self._quebras = partidas - inteiras
        return self._quebras

    def no_fim_da_linha(self, com_espaco=False):
        """{"madru": {"gada"}}: o pedaço que a prova deixa no fim de uma linha, com o hífen, e os que abrem a linha de baixo. `com_espaco`:
        os de "madru -"."""
        if self._no_fim_da_linha is None:
            self._no_fim_da_linha = defaultdict(set), defaultdict(set)
            for m in re.finditer(r"([^\W\d_]+)( ?)[-\u00ad\u2010]\s*\n\s*([^\W\d_]+)", "\n".join(p.get_text() for p in self.documento)):
                self._no_fim_da_linha[bool(m[2])][m[1].lower()].add(m[3].lower())
        return self._no_fim_da_linha[com_espaco]

    def codigos(self):
        """{"PMSP/"}: o começo do código que a prova imprime no pé ou no alto de quase metade das páginas."""
        if self._codigos is None:
            vezes = Counter()
            for p in self.documento:
                vezes.update({m[1] for l in p.get_text().split("\n") if (m := pdf.CODIGO_DA_PROVA.fullmatch(l.strip()))})
            self._codigos = {c for c, n in vezes.items() if n >= max(3, len(self.documento) * 0.4)}
        return self._codigos

    def do_pe(self, linha):
        """A linha é do pé ou do alto da folha: o nome do arquivo, o endereço do site ou o código da prova ("CMG/Procurador")."""
        return bool(_RODAPE.search(linha) or (m := pdf.CODIGO_DA_PROVA.fullmatch(linha.strip(" *_"))) and m[1] in self.codigos())

    def _impresso(self, numero):
        texto = "\n".join(self.documento[p].get_text(clip=area) for p, area in self.regioes(numero))
        texto = "\n".join(l for l in texto.split("\n") if not self.do_pe(l))
        texto = re.sub(rf"^\W*(?:quest[ãa]o\s*)?0*{numero}\b\W{{0,3}}", "", texto, count=1, flags=re.I)
        seguintes = next((a for de, _, a, _ in comandos(texto) if de > numero), None)
        if seguintes is None:
            return texto
        inicio = max(texto.rfind("\n\n", 0, seguintes), *(m.start() for m in re.finditer(r"\n(?=(?:leia|considere|para|as|o texto|utilize|observe|texto|a partir|com base|read|based|answer|analise)\b)", texto[:seguintes], re.I)), 0)
        return texto[: inicio or seguintes]

    def tem_desenho(self, areas):
        """Há ali uma imagem, um esquema ou uma tabela? A moldura de um texto, o sublinhado e a marca d'água não contam."""
        cheias = deitadas = 0
        for pagina, area in areas:
            folha, area = self.documento[pagina], pymupdf.Rect(area)
            for i in folha.get_image_info():
                r = pymupdf.Rect(i["bbox"])
                if self._uma_vez_so(i) and min(r.width, r.height) > 14 and (r & area).get_area() > 0.6 * r.get_area() > 500:
                    return True
            vistos = set()
            deitadas += len(self._regras(folha, area))
            for d in folha.get_drawings():
                r = d["rect"]
                marca = tuple(round(v) for v in r)
                if marca in vistos or not (area.x0 + 2 < (r.x0 + r.x1) / 2 < area.x1 - 2 and area.y0 <= (r.y0 + r.y1) / 2 <= area.y1) or r.height > 0.6 * folha.rect.height:
                    continue
                vistos.add(marca)
                if r.width > 40 and r.height > 40 and len(d["items"]) >= 12:  # o fluxograma inteiro num desenho só; a moldura tem no máximo 8 traços
                    return True
                if r.width > 40 and r.height > 40 and any(i[0] == "l" and abs(i[1].x - i[2].x) > 15 < abs(i[1].y - i[2].y) for i in d["items"]):  # o triângulo, a árvore
                    return True
                cheias += r.width > 8 and r.height > 8 or r.height > 12 and area.x0 + 6 < r.x0 < area.x1 - 6
        return cheias >= 3 or deitadas >= 4

    def com_desenho_pequeno(self, areas):
        """Há ali um ícone, o sinal de uma raiz ou um símbolo de poucos riscos ("a placa com o formato ▽")? O texto lido sai sem ele. A
        moldura, a tabela e a lacuna só têm riscos em pé e deitados; a marca do fim da prova é toda de curvas."""
        for pagina, area in areas:
            folha, area = self.documento[pagina], pymupdf.Rect(area)
            for i in folha.get_image_info():
                r = pymupdf.Rect(i["bbox"])
                if self._uma_vez_so(i) and 9 < min(r.width, r.height) and max(r.width, r.height) < 200 and area.contains(r):
                    return True
            for d in folha.get_drawings():
                r, tipos = d["rect"], [i[0] for i in d["items"]]
                if not area.contains(pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)) or r.height < 5 or r.width > 120 or "c" in tipos:
                    continue
                inclinado = any(i[0] == "l" and abs(i[1].x - i[2].x) > 1.2 < abs(i[1].y - i[2].y) for i in d["items"])
                if r.width > 5 and (inclinado or tipos.count("re") >= 3):
                    return True
        return False

    def com_sinal_desenhado(self, areas):
        """Há, entre duas palavras da mesma linha e à meia altura dela, um desenho ("17O₂ ⟶ 16CO", com a seta em riscos)? O texto lido sai
        sem ele. O risco reto e fino é de uma lacuna ou de uma fração."""
        for pagina, area in areas:
            desenhos = [d["rect"] for d in self.documento[pagina].get_drawings() if 5 < d["rect"].width < 80 and 1.5 < d["rect"].height < 11 and area.contains(d["rect"])]
            if not desenhos:
                continue
            palavras = [w for w in self.documento[pagina].get_text("words", clip=pymupdf.Rect(area)) if w[4].strip()]
            for r in desenhos:
                meio = (r.y0 + r.y1) / 2
                na_linha = [w for w in palavras if w[1] + 0.3 * (w[3] - w[1]) < meio < w[3] - 0.3 * (w[3] - w[1])]
                antes, depois = [w for w in na_linha if w[2] <= r.x0 + 1.5], [w for w in na_linha if w[0] >= r.x1 - 1.5]
                if antes and depois and not any(w[0] < r.x1 - 1.5 and w[2] > r.x0 + 1.5 for w in na_linha) and min(w[0] for w in depois) - max(w[2] for w in antes) < r.width + 30:
                    return True
        return False

    def _palavras_por_altura(self, pagina, area):
        """[[(x0, x1, palavra)]]: cada linha impressa ali, de um lado ao outro."""
        linhas = []
        for x0, y0, x1, y1, palavra, *_ in sorted(self.documento[pagina].get_text("words", clip=pymupdf.Rect(area)), key=lambda w: w[1] + w[3]):
            if not linhas or (y0 + y1) / 2 - linhas[-1][0] > 3:
                linhas.append(((y0 + y1) / 2, []))
            linhas[-1][1].append((x0, x1, palavra))
        return [palavras for _, palavras in linhas]

    def valor_perdido_ao_lado(self, areas, texto):
        """"• Arrecadação de receita tributária      R$ 58.400,00": duas linhas seguidas ali estão no texto lido uma depois da outra, e o
        que a prova traz ao lado delas não está?"""
        nuas = letras(texto)[0]
        for pagina, area in areas:
            antes = None  # o começo da linha de cima, quando o que está ao lado dela se perdeu
            for palavras in self._palavras_por_altura(pagina, area):
                celulas = []
                for x0, x1, palavra in sorted(palavras):
                    if celulas and x0 - celulas[-1][0] < 9:
                        celulas[-1] = (x1, celulas[-1][1] + " " + palavra)
                    else:
                        celulas.append((x1, palavra))
                comeco, ao_lado = letras(celulas[0][1])[0], [letras(t)[0] for _, t in celulas[1:] if re.search(r"[^\W_]", t) and not _LIXO.search(t)]
                perdeu = len(comeco) >= 5 and comeco in nuas and any(a not in nuas for a in ao_lado)
                antes = antes + comeco if perdeu and antes and antes + comeco in nuas else comeco if perdeu else None
                if perdeu and antes != comeco and len(antes) >= 30:  # "Máquinas e / Equipamentos", na tabela, também está no enunciado
                    return True
        return False

    def numeros_em_colunas(self, areas):
        """Há ali uma tabela de números sem risco nenhum (um balanço)? Em três linhas ou mais, dois números cada um na sua coluna; ou, em
        duas, quatro. Lida em texto corrido, ela diz "152.500,00 Fornecedores 178.000,00 290.000,00". As alternativas não contam."""
        for pagina, area in areas:
            numericas, todas = [], []
            for palavras in self._palavras_por_altura(pagina, area):
                celulas = []
                for x0, x1, palavra in sorted(palavras):
                    dois_numeros = celulas and _CELULA_DE_NUMERO.fullmatch(palavra) and _CELULA_DE_NUMERO.fullmatch(celulas[-1][2]) and not re.match(r"\d{3}(?!\d)", palavra)
                    if celulas and x0 - celulas[-1][1] < 7 and not dois_numeros:
                        celulas[-1] = (celulas[-1][0], x1, celulas[-1][2] + " " + palavra)
                    else:
                        celulas.append((x0, x1, palavra))
                if re.match(r"\(?[A-E]\)", celulas[0][2]):
                    break
                todas.append(celulas)
                numericas.append([c for c in celulas if _CELULA_DE_NUMERO.fullmatch(c[2])])
            for quantos, vezes, outras in ((2, 3, numericas), (4, 2, todas)):
                for linha in numericas:
                    if len(linha) >= quantos and sum(sum(any(min(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[0] + a[1] - b[0] - b[1]) / 2) < 2.5 for b in outra) for a in linha) >= quantos for outra in outras) >= vezes:
                        return True
        return False

    @staticmethod
    def _regras(folha, area):
        """Os riscos deitados e compridos que há ali, um por altura: os de uma tabela às vezes vêm partidos, um pedaço em cada coluna, ou
        todos num desenho só."""
        por_altura = defaultdict(list)
        for d in folha.get_drawings():
            pedacos = [(i[1].x, i[2].x, i[1].y) for i in d["items"] if i[0] == "l" and abs(i[1].y - i[2].y) < 1.5]
            if not pedacos and d["rect"].height < 3:
                pedacos = [(d["rect"].x0, d["rect"].x1, d["rect"].y0)]
            for a, b, y in pedacos:
                if abs(b - a) > 12 and area.x0 - 12 < (a + b) / 2 < area.x1 + 12 and area.y0 <= y <= area.y1:
                    por_altura[round(y / 2)].append((min(a, b), max(a, b)))
        saida = []
        for altura, partes in por_altura.items():
            largura, fim = 0, float("-inf")
            for a, b in sorted(partes):
                largura, fim = largura + max(0, b - max(a, fim)), max(fim, b)
            if largura > 100:
                saida.append(pymupdf.Rect(min(p[0] for p in partes), 2 * altura, max(p[1] for p in partes), 2 * altura + 1))
        return saida

    def enfeites(self):
        """(os desenhos, as imagens) que se repetem em boa parte das páginas: o cabeçalho, a marca d'água."""
        if self._enfeites is None:
            self._enfeites = pdf._enfeites(self.documento), pdf._imagens_repetidas(self.documento._documento)
        return self._enfeites

    def fotos(self, pagina):
        """Onde estão as fotos e as tirinhas da página, sem a marca d'água."""
        folha = self.documento._documento[pagina]
        fotos = [pymupdf.Rect(i["bbox"]) & folha.rect for i in folha.get_image_info(xrefs=True) if i["xref"] not in self.enfeites()[1]]
        return [r for r in fotos if r.width > 80 and r.height > 40 and r.get_area() < 0.5 * folha.rect.get_area()]

    def tracos_de_cima(self, pagina):
        """Os riscos por cima de umas letras (a reta "AB") e as aspas que são desenhos, e não texto: a leitura os perde, ou os toma pelo
        sublinhado da linha de cima. O sublinhado fica colado ao pé das letras; estes, no alto das letras da linha de baixo."""
        if pagina not in self._de_cima:
            folha, self._de_cima[pagina] = self.documento[pagina], []
            linhas = [(l["spans"][0]["origin"][1], l["spans"][0]["size"], l["bbox"]) for b in folha.get_text("dict")["blocks"] for l in b.get("lines", []) if l["spans"] and abs(l["dir"][0]) > 0.99]
            palavras = [pymupdf.Rect(p[:4]) for p in folha.get_text("words")]
            curtos = [d["rect"] for d in folha.get_drawings() if d["rect"].height < 4 and d["rect"].width < 60]
            for r in curtos:
                meio = (r.x0 + r.x1) / 2
                if any(y - 2 * tamanho < r.y0 <= y + 0.25 * tamanho and x0 - 3 <= meio <= x1 + 3 for y, tamanho, (x0, _, x1, _) in linhas if y - 0.5 * tamanho < r.y0):
                    continue  # é o sublinhado, ou o traço no meio de uma linha
                if not any(x0 - 3 <= meio <= x1 + 3 and 0.35 * tamanho < y - r.y1 < 1.05 * tamanho for y, tamanho, (x0, _, x1, _) in linhas):
                    continue  # não há nada escrito embaixo dele
                risco = r.height < 1.2 and r.width > 3.5 and any(p.x0 - 1.5 <= r.x0 and r.x1 <= p.x1 + 1.5 and p.y0 - 1.5 < r.y0 < p.y0 + 0.4 * p.height for p in palavras)
                aspas = 1 < r.height and r.width < 4 and not any(p.x0 + 0.5 < meio < p.x1 - 0.5 and p.y0 < r.y0 < p.y1 for p in palavras)
                if risco or aspas:
                    self._de_cima[pagina].append(r)
        return self._de_cima[pagina]

    def desenhos_soltos(self, pagina):
        """Os desenhos pequenos, com curvas, que o leitor não pôs em nenhuma figura."""
        if pagina not in self._soltos:
            folha, soltos = self.documento._documento[pagina], []
            tracos, desenhos = pdf._tracos_e_desenhos(folha, folha.rect.height, self.enfeites()[0])
            pdf._figuras(folha, desenhos, tracos, folha.rect.height, self.enfeites()[1], soltos)
            self._soltos[pagina] = [r for r in soltos if 3 <= max(r.width, r.height) and r.height > 1.5]
        return self._soltos[pagina]

    def desenhos(self, pagina):
        """Onde estão os desenhos e as fotos da página, sem os riscos."""
        if pagina not in self._desenhos:
            folha = self.documento[pagina]
            todos = [pymupdf.Rect(i["bbox"]) for i in folha.get_image_info()] + [pymupdf.Rect(d["rect"]) for d in folha.get_drawings()]
            self._desenhos[pagina] = [r for r in todos if min(r.width, r.height) > 4]
        return self._desenhos[pagina]

    def duas_colunas_dentro(self, areas):
        """Há duas colunas dentro da questão ("I. Lixeira   ( ) Exibe os documentos...")? As linhas de uma se misturam com as da outra."""
        for pagina, area in areas:
            escritas = [(r, t.strip()) for r, t in _linhas_dentro(self, pagina, pymupdf.Rect(area)) if len(t.strip()) > 1]
            linhas = [r for r, _ in escritas]
            if _item_que_continua(escritas):
                return True
            esquerda = min((r.x0 for r in linhas), default=0)
            for r in linhas:
                da_direita = [o for o in linhas if abs(o.x0 - r.x0) < 14] if r.x0 > esquerda + 60 else []
                com_vizinha = [o for o in da_direita if any(abs(v.y0 - o.y0) < 3 and v.x1 < o.x0 + 2 and v.x0 < o.x0 - 50 for v in linhas)]
                if len(com_vizinha) >= 2 and len(da_direita) - len(com_vizinha) >= 2 and sum(o.width > 60 for o in da_direita) >= 3:
                    return True
        return False

    def lado_a_lado(self, areas, tamanhos):
        """As figuras do enunciado estão na mesma altura na prova? Guardadas uma embaixo da outra, perdem a ordem e os números de baixo."""
        altura = self._tamanho_do_desenho(areas)[0]
        return len(tamanhos) > 1 and 0 < altura < 0.8 * sum(h for _, h in tamanhos)

    def maior_que(self, areas, tamanhos):
        """O que está desenhado ali é maior que as figuras guardadas ([(largura, altura)], em pontos)? Uma delas saiu cortada, ou falta
        a tabela ao lado."""
        altura, largura = self._tamanho_do_desenho(areas)
        soma, maior = sum(h for _, h in tamanhos), max(w for w, _ in tamanhos)
        return altura > soma - 2.5 or len(tamanhos) == 1 and largura > maior - 2.5  # a figura guardada tem uma margem de 4 a 6 pontos

    def _tamanho_do_desenho(self, areas):
        """(a altura, a largura) do que está desenhado ali."""
        altura = largura = 0
        for pagina, area in areas:
            folha, area = self.documento[pagina], pymupdf.Rect(area)
            rects = [pymupdf.Rect(i["bbox"]) for i in folha.get_image_info() if self._uma_vez_so(i) and min(i["bbox"][2] - i["bbox"][0], i["bbox"][3] - i["bbox"][1]) > 14]
            regras = self._regras(folha, area)
            for d in folha.get_drawings():
                r = d["rect"]
                if r.height > 0.6 * folha.rect.height or d["type"] == "f" and d.get("fill") and min(d["fill"]) > 0.97:
                    continue
                if r.height >= 3 and r.width >= 1:
                    rects.append(r)
            rects += regras if len(regras) >= 3 else []
            rects = [r for r in rects if area.contains(pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))]
            if rects:
                rects += self._medidas_em_volta(pagina, area, rects)
                altura += max(r.y1 for r in rects) - min(r.y0 for r in rects)
                largura = max(largura, max(r.x1 for r in rects) - min(r.x0 for r in rects))
        return altura, largura

    def _medidas_em_volta(self, pagina, area, rects):
        """As letras e medidas escritas do lado de um desenho ("x", "4 m", "vo(t)"): quem corta a figura rente aos riscos as deixa de fora."""
        x0, y0, x1, y1 = min(r.x0 for r in rects), min(r.y0 for r in rects), max(r.x1 for r in rects), max(r.y1 for r in rects)
        if x1 - x0 < 40 or y1 - y0 < 40:
            return []
        curtas = [r for r, t in _linhas_dentro(self, pagina, area) if r.width < 60 and len(t.strip()) <= 12 and not re.match(r"\W*(?:[A-E]\s*\)|\d{1,3}\s*\.\s*$)", t)]
        return [r for r in curtas if y0 < (r.y0 + r.y1) / 2 < y1 and (x0 - 40 < r.x1 < x0 + 3 or x1 - 3 < r.x0 < x1 + 40)]

    def tabela_sem_riscos(self, areas):
        """Duas linhas ou mais com três pedaços separados na mesma altura, antes das alternativas."""
        for pagina, area in areas:
            linhas = [(r, t) for r, t in _linhas_dentro(self, pagina, pymupdf.Rect(area)) if re.search(r"\w", t)]
            fim = min((r.y0 for r, t in linhas if re.match(r"\W*A\s*\)", t)), default=None)
            fileiras = defaultdict(list)
            for r, t in linhas:
                if fim is not None and r.y1 < fim + 2:
                    fileiras[next((y for y in fileiras if abs(y - r.y0) < 3), r.y0)].append(r)
            cheias = 0
            for fila in fileiras.values():
                fila.sort(key=lambda r: r.x0)
                cheias += len(fila) >= 3 and all(b.x0 - a.x1 > 10 for a, b in zip(fila, fila[1:]))
            if cheias >= 2:
                return True
        return False

    def _uma_vez_so(self, imagem):
        """Não é a marca d'água, nem o logotipo que está em todas as folhas."""
        if self._repetidas is None:
            self._repetidas = Counter(tuple(round(v) for v in i["bbox"]) for p in self.documento for i in p.get_image_info())
        return self._repetidas[tuple(round(v) for v in imagem["bbox"])] < 3

    def com_nomes_em_volta(self, areas):
        """A figura tem os nomes das partes ao lado ou dentro dela ("Núcleo →")? No texto eles viram palavras soltas, e a figura fica sem eles."""
        for pagina, area in areas:
            area = pymupdf.Rect(area)
            linhas = [r for r, t, _ in self.prova.linhas[pagina] if len(t.split()) <= 5 and re.search(r"[^\W\d_]{3}", t)]
            for i in self.documento[pagina].get_image_info():
                f = pymupdf.Rect(i["bbox"])
                if f.height > 60 and f.width > 60 and (f & area).get_area() > 0.6 * f.get_area():
                    ao_lado = [r for r in linhas if f.y0 < (r.y0 + r.y1) / 2 < f.y1 and area.x0 - 5 < (r.x0 + r.x1) / 2 < area.x1 + 5]
                    if len(ao_lado) >= 3:  # ou dentro dela: as falas de uma tirinha
                        return True
            todos = [d["rect"] for d in self.documento[pagina].get_drawings() if area.contains(pymupdf.Point((d["rect"].x0 + d["rect"].x1) / 2, (d["rect"].y0 + d["rect"].y1) / 2))]
            riscos = [r for r in todos if r.width > 10 and r.height > 10 and r.height < 0.6 * self.documento[pagina].rect.height]
            if len(riscos) < 3:
                continue
            x0, y0, x1, y1 = min(r.x0 for r in riscos), min(r.y0 for r in riscos), max(r.x1 for r in riscos), max(r.y1 for r in riscos)
            if x1 - x0 < 60 or y1 - y0 < 60:
                continue
            fora = [r for r in linhas if (r.x1 > x1 + 3 or r.x0 < x0 - 3) and area.x0 - 5 < r.x0 and r.x1 < area.x1 + 5]  # a legenda do gráfico passa da beira dele
            desenhadas = [r for r in todos if 1 < r.width <= 10 and 3 <= r.height <= 14 and (r.x0 > x1 + 1 or r.x1 < x0 - 1)]  # e às vezes as letras dela são desenhos
            if any(sum(y0 < (r.y0 + r.y1) / 2 < y1 for r in lado) >= minimo for lado, minimo in ((fora, 3), (desenhadas, 10))):
                return True
        return False

    def em_ordem(self):
        """[(lugar, página, retângulo, texto, em negrito)] de cada linha, na ordem da leitura."""
        saida = []
        for n, linhas in enumerate(self.prova.linhas):
            saida += [(self.prova._lugar(n, r), n, r, texto, negrito) for r, texto, negrito in linhas]
        saida.sort(key=lambda l: l[0])
        for k, linha in enumerate(saida):  # "Venda de Produtos   $ 122.000", com o valor um pouco mais alto que o nome: da esquerda para a direita
            j = k
            while j and saida[j - 1][0][:2] == linha[0][:2] and linha[2].y0 - saida[j - 1][2].y0 < 0.35 * linha[2].height and linha[2].x1 <= saida[j - 1][2].x0 + 2:
                j -= 1
            if j < k:
                saida.insert(j, saida.pop(k))
        return saida

    def antes_da_primeira(self, linha):
        """A linha está impressa antes da primeira questão da prova?"""
        return bool(self.numeros) and linha[0] < min(self.prova._lugar(n, r) for n, r in self.numeros.values())

    def donas(self):
        """[(número da questão em que a linha está, a linha)], da primeira questão à última."""
        if self._donas is not None:
            return self._donas
        inicios = sorted((self.prova._lugar(n, r), numero) for numero, (n, r) in self.numeros.items())
        if not inicios:
            return []
        saida, k = [], -1
        for linha in self.em_ordem():
            lugar = (linha[0][0], linha[0][1], linha[0][2] + 3)
            while k + 1 < len(inicios) and inicios[k + 1][0] <= lugar:
                k += 1
            if k >= 0:
                saida.append((inicios[k][1], linha))
        self._donas = saida
        return saida


def comandos(texto):
    """[(primeira, última, onde começa, onde acaba)] de cada "para responder às questões de números 4 a 6"."""
    saida = []
    for m in _COMANDO.finditer(texto):
        de, ate = int(m[1]), int(m[3])
        if de < ate <= de + 25 and _PEDE.search(texto[max(0, m.start() - 260) : m.end() + 60]) and not _DA_CAPA.search(texto[max(0, m.start() - 60) : m.end() + 80]):
            saida.append((de, ate, m.start(), m.end()))
    for m in _DE_UMA.finditer(texto):
        if re.search(r"respond|resolv", texto[max(0, m.start() - 160) : m.start()], re.I) or re.match(r"\W{0,3}(?:refere|baseia|está relacionad|diz respeito)", texto[m.end() :], re.I):
            saida.append((int(m[1]), int(m[1]), m.start(), m.end()))
    return sorted(saida, key=lambda c: c[2])


# As conferências de uma questão. Cada uma devolve [(tipo, detalhe)].


def _trecho(texto, tamanho=90):
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto if len(texto) <= tamanho else texto[: tamanho - 1] + "…"


def com_recorte(q):
    return bool(q.get("recorte")) or ilegiveis.IMPRESSA in q["enunciado"]


def tem_figura(q, textos):
    apoio = textos.get(str(q.get("texto"))) or {}
    return bool(q["imagens"] or any(q["imagens_alternativas"].values()) or apoio.get("imagens"))


def _comum_a_ela(q):
    """O texto de apoio saiu do enunciado dela mesma, que é a primeira do grupo?"""
    return f"comum da {q['numero']}" in str(q.get("texto"))


def do_texto_com_o_pdf(q, folhas, prova_toda, antes=None, apoio=""):
    """O que sobra na questão e não está no lugar dela na página. `antes()`: o Impresso do que vem entre a questão anterior e ela."""
    impresso = folhas.texto(q["numero"])
    if len(letras(impresso)[0]) < min(20, 0.6 * len(letras(_sem_figuras("".join([q["enunciado"], *q["alternativas"]])))[0])):
        return [("nao achada", "")]
    achados, aqui = [], Impresso(impresso)
    if re.match(rf"\W*0*{q['numero']}\s*[.)]\s", q["enunciado"]) and not re.match(rf"\W*0*{q['numero']}\s*[.)]\s", impresso):
        achados.append(("sobra", "não está na prova: o número da questão no começo"))
    comeco = q["enunciado"].split(ilegiveis.IMPRESSA)[0]
    partes = [comeco] if com_recorte(q) else [comeco, *q["alternativas"]]
    for parte in partes:
        for trecho in aqui.fora(parte):
            if any(de <= q["numero"] <= ate for de, ate, _, _ in comandos(f"para responder: {trecho}")) and not prova_toda.fora(trecho, 3):
                continue  # o aviso do grupo, que a leitura pôs em cada questão dele
            de_outra = not prova_toda.fora(trecho, 3)
            if de_outra and antes is not None and not antes().fora(trecho, 3):
                continue  # "Observe as gravuras.", impresso antes do número da questão
            achados.append(("sobra", ("está em outro lugar da prova: " if de_outra else "não está na prova: ") + _trecho(trecho)))
    if not com_recorte(q) and folhas.duas_colunas_dentro(_so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True)):
        achados.append(("ordem", "há duas colunas dentro da questão"))
    elif not com_recorte(q) and not q["imagens"] and folhas.tabela_sem_riscos(folhas.regioes(q["numero"])):
        achados.append(("ordem", "há uma tabela sem riscos dentro da questão"))
    if not achados and not com_recorte(q) and "[figura" not in q["enunciado"]:
        nuas = letras(impresso)[0]
        do_enunciado = letras(_sem_figuras(("\n".join([apoio, q["enunciado"]]) if _comum_a_ela(q) else q["enunciado"])))[0]
        if _comum_a_ela(q) and (onde := do_enunciado.find(nuas[:10])) >= 0:
            do_enunciado = do_enunciado[onde:]
        if len(do_enunciado) >= 30 and nuas[:10] != do_enunciado[:10] and nuas.find(do_enunciado[:10]) > 12:
            achados.append(("ordem", "a prova começa com: " + _trecho(impresso, 60)))
        elif emendas(q["enunciado"], nuas) >= 4:
            achados.append(("ordem", _trecho(q["enunciado"], 60)))
    return achados


def _letras_da_mesma_fonte(folhas, numero):
    """As alternativas impressas têm todas a mesma fonte? Na pergunta sobre tipos de letra, a diferença entre elas é o desenho."""
    fontes = {}
    for pagina, area in folhas.regioes(numero):
        for bloco in folhas.documento[pagina].get_text("dict", clip=area)["blocks"]:
            for linha in bloco.get("lines", []):
                m = re.match(r"\s*\(?([A-E])\)", "".join(t["text"] for t in linha["spans"]))
                if m:
                    fontes.setdefault(m[1], linha["spans"][-1]["font"])
    return len(set(fontes.values())) <= 1


def das_alternativas(q, quantas, folhas):
    alternativas = q["alternativas"]
    achados = []
    if com_recorte(q) and all(re.fullmatch(r"Alternativa [A-E] da figura", a) for a in alternativas):
        return achados
    nuas = [re.sub(r"\s+", "", a) for a in alternativas]
    if len(alternativas) != quantas and not q.get("so_estas"):
        achados.append(("alternativas", f"tem {len(alternativas)}, e as outras têm {quantas}"))
    if any(not re.search(r"[^\s.]", a) for a in alternativas):
        achados.append(("alternativas", "uma está vazia"))
    if len(set(nuas)) < len(nuas) and not q["imagens_alternativas"] and not com_recorte(q):
        repetida = max(nuas, key=nuas.count)
        impressas = letras(folhas.texto(q["numero"]))[0].count(letras(alternativas[nuas.index(repetida)])[0])
        if not re.search(r"[^\W\d_]{3}", repetida) or impressas < nuas.count(repetida):
            achados.append(("alternativas", "duas são iguais"))  # e não na prova, que às vezes repete mesmo uma alternativa
        elif not _letras_da_mesma_fonte(folhas, q["numero"]):
            achados.append(("sem figura", "a diferença entre as alternativas é o tipo da letra"))
    for a in alternativas:
        if re.search(r"(?:^|\s)\([A-E]\)\s.*\s\([A-E]\)\s", a, re.S):
            achados.append(("alternativas", "uma traz outras dentro: " + _trecho(a)))
    ultima, outras = alternativas[-1], alternativas[:-1]
    if len(outras) > 2 and "[figura" not in ultima and all(re.fullmatch(r"\W*\[figura \d+\]\W*", a) for a in outras):
        achados.append(("alternativas", "as outras são figuras, e a última, não: " + _trecho(ultima)))
    if re.search(r"(?:^|\n)\W*(?:dados?\W{0,4}:|(?<=\n)(?:considere|adote|use|utilize)\b)", ultima, re.I) and not any("\n" in a.strip() for a in outras):
        achados.append(("dados", _trecho(ultima.split("\n", 1)[-1])))
    elif len(ultima) > 400 and len(ultima) > 3 * max(len(a) for a in outras) + 100:
        achados.append(("sobra", "a última alternativa é muito maior que as outras: " + _trecho(ultima[-90:])))
    return achados


_DA_LEITURA = re.compile("[\ue000-\uf8ff\ufffd\ufffc]")


_SEM_NOME = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ\x01-\x08\x0b\x0c\x0e-\x1f]")  # "1,0 ûm", "á-bloqueador"
_DE_SIMBOLOS = re.compile(r"wingdings|webdings|mt-?extra|dingbats|marlett", re.I)


_DE_PROGRAMA = re.compile(r"courier|consol|mono(?!type)|typewriter|cmtt|menlo", re.I)


_SEM_LEITURA = re.compile(bancas._ILEGIVEL.pattern + r"|[\x80-\x9f]|[ûèìòùîÿðþøæåœëïÛÈÌÒÙÎÐÞØÆ]\w*\d|\d[ûèìòùîÿðþøæåœÛÈÌÒÙÎÐÞØÆ]|[ûùìòèðþÿ][íìûùñ]|" + ilegiveis.TROCADAS)  # "\x95 220 mm Hg", que na página é "≥ 220 mm Hg"


def dos_simbolos(q, folhas):
    """Uma seta desenhada com a letra Wingdings: o PDF diz "Æ", e a página mostra "→"."""
    texto = "\n".join([q["enunciado"], *q["alternativas"]])
    for pagina, area in folhas.regioes(q["numero"]):  # "í 6H D SHVVRD" é "– Se a pessoa": o PDF dá o número do desenho (3 é o espaço) no lugar da letra
        impresso = folhas.documento[pagina].get_text(clip=area)
        for trecho in re.findall(r"\S*\x03\S*", impresso):  # "que\x03L\x03\x94": o "que" também está escrito com letra comum
            if trocadas := next((p for p in trecho.split("\x03") if len(p) >= 3 and p in texto and p not in re.findall(r"[^\s\x03]+", re.sub(r"\S*\x03\S*", " ", impresso))), None):
                return [("ilegivel", "as letras saíram trocadas: " + _trecho(texto[max(0, texto.find(trocadas) - 30) :]))]
    if com_recorte(q):
        return []
    if solto := re.search(r"\w?[*_]*\s?[ˆ˜¯˙]", texto):  # "y ˆ", que na página é um "ŷ"
        return [("ilegivel", "o acento de uma fórmula ficou solto: " + _trecho(texto[max(0, solto.start() - 20) : solto.end() + 10]))]
    for pagina, area in _so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True):
        seguidas, acima = 0, None  # as linhas de um programa, uma colada na outra (as alternativas ficam mais longe)
        for bloco in folhas.documento[pagina].get_text("dict", clip=area)["blocks"]:
            for linha in bloco.get("lines", ()):
                antes = ""
                cheios = [p for p in linha["spans"] if p["text"].strip()]
                if cheios and all(_DE_PROGRAMA.search(p["font"]) for p in cheios):
                    y = linha["bbox"][1]
                    if acima is None or abs(y - acima) > 2:
                        seguidas, acima = seguidas + 1 if acima is not None and 0 < y - acima < 16 else 1, y
                    if seguidas >= 3 and not q["imagens"]:
                        return [("ilegivel", "um trecho de programa, que perdeu as linhas: " + _trecho("".join(p["text"] for p in cheios)))]
                for pedaco in linha["spans"]:
                    sinal = pedaco["text"].strip()
                    if re.search(r"symbol", pedaco["font"], re.I) and _SEM_NOME.search(pedaco["text"]):  # o "φ" que saiu "I", o sinal de menos que sumiu
                        return [("ilegivel", "um símbolo da prova saiu como letra, ou sumiu: " + _trecho(antes[-40:] + sinal))]
                    if antes.strip() and _DE_SIMBOLOS.search(pedaco["font"]) and re.fullmatch(r"[^\W\d_]", sinal) and re.search(rf"(?<![^\W_]){re.escape(sinal)}(?![^\W_])", texto):
                        return [("ilegivel", f"“{sinal}” é um símbolo na prova: " + _trecho(antes[-40:] + sinal))]
                    if antes.strip(" \x02") and re.search(r"wingding|webding|dingbat", pedaco["font"], re.I) and re.search(r"[\x01-\x08\x0e-\x1f]", pedaco["text"]):
                        return [("ilegivel", "falta um sinal, como uma seta: " + _trecho(antes[-40:]))]  # "Arquivo → Salvar como", em que a seta não tem nome
                    antes += pedaco["text"]
    return []


def dos_sinais(q, apoio):
    texto = "\n".join([q["enunciado"], *q["alternativas"]])
    achados = []
    for parte in (texto, apoio):
        achado = _DA_LEITURA.search(parte) or _SEM_LEITURA.search(parte)
        if achado:
            achados.append(("ilegivel", _trecho(parte[max(0, achado.start() - 40) : achado.end() + 20])))
    if not com_recorte(q):
        if formulas.desmontada(q["enunciado"], *q["alternativas"]) or formulas.fracoes_desfeitas(q["alternativas"]) or any(formulas.em_pedacos(a) for a in q["alternativas"]):
            achados.append(("formula", _trecho(q["enunciado"][-90:])))
    if _DA_CAPA.search(texto) and len(_DA_CAPA.findall(texto)) >= 2:
        achados.append(("capa", ""))
    return achados


_ORDINAL = re.compile(r"^[\W_]*(?:[aoªº°]s?|as|os|st|nd|rd|th|er|a\.?|o\.?|tm|r|®|©|™)[\W_]*$", re.I)


def _nu(texto):
    """Os sinais de uma conta, para comparar: sem espaços, marcas nem acentos soltos."""
    return re.sub(r"[\s*_^{}()\[\]]", "", unicodedata.normalize("NFKC", texto).replace("−", "-").replace("–", "-")).lower()


_ALTOS = re.compile("[⁰¹²³⁴-⁹⁺⁻⁼⁽⁾ⁿˣⁱʸᵃ-ᵿʰ-ʸᶜᶠᶻᴬ-ᵂ]+")


_LETRA_OU_NUMERO = re.compile(r"^\W*[A-E]\s*\)\s*|^\s*\d{1,3}\s*\.\s+")  # "(A) 10⁻³": a letra não está no texto da alternativa
_DEZ_A_MENOS = re.compile(r"10-\d{1,2}")


def dos_expoentes(q, folhas):
    """O número pequeno e alto da prova ("5ˣ", "10³") que no texto ficou na linha ("5x", "103")."""
    if com_recorte(q):
        return []
    texto = _nu(re.sub(r"\^\(?", "§", _ALTOS.sub("§", "\n".join([q["enunciado"], *q["alternativas"]]))))
    for pagina, area in folhas.regioes(q["numero"]):
        for bloco in folhas.documento[pagina].get_text("dict", clip=area)["blocks"]:
            for linha in bloco.get("lines", []):
                trechos = [t for t in linha["spans"] if t["text"].strip()]
                for k in range(1, len(trechos)):
                    base, alto = trechos[k - 1], trechos[k]
                    escrito = alto["text"].strip()
                    if (len(escrito) > 8 or _ORDINAL.match(escrito) or not re.search(r"\w", escrito) or alto["size"] > 0.82 * base["size"]
                            or alto["origin"][1] > base["origin"][1] - 0.18 * base["size"] or alto["bbox"][0] - base["bbox"][2] > 0.35 * base["size"]):  # fmt: skip
                        continue
                    antes = _nu(_LETRA_OU_NUMERO.sub("", "".join(t["text"] for t in trechos[:k]), count=1))[-9:]
                    depois = _nu("".join(t["text"] for t in trechos[k + 1 :]))[:4]
                    if re.search(r"[\w)|%]$", antes) and len(antes) + len(depois) >= (2 if _DEZ_A_MENOS.fullmatch(antes + _nu(escrito)) else 3) and antes + _nu(escrito) + depois in texto:
                        return [("expoente", f"{antes}[{escrito}]{depois}")]
    return []


def das_letras_desenhadas(q, folhas):
    """Os números de uma fração, o "ℝ" e o nome de uma figura às vezes são desenhos, e não texto: a página mostra "2/5", e a leitura não
    vê nada. Conta o desenho pequeno, com curvas, que não entrou em figura nenhuma e não está em cima de uma palavra escrita."""
    if com_recorte(q):
        return []
    for pagina, area in _so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True):
        soltos = [r for r in folhas.desenhos_soltos(pagina) if area.contains(pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))]
        if soltos:
            palavras = [pymupdf.Rect(p[:4]) for p in folhas.documento[pagina].get_text("words", clip=area)]
            if any(not any((p & r).get_area() > 0.5 * r.get_area() for p in palavras if p.intersects(r)) for r in soltos):
                return [("fracao", "um desenho dela não aparece: números de uma fração, um sinal ou o nome de uma figura")]
    return []


_TRACO_DE_CIMA = "um traço por cima das letras, ou umas aspas, é um desenho e não aparece"
_CODIGO = r"(?:[A-Z]{1,3}\d?|[A-Z][a-z]|[a-z]|\d+(?:[.,]\d+)?%?|→|[ckm]?m)"
_SO_CODIGOS = re.compile(rf"{_CODIGO}(?:\s+{_CODIGO})*")
_NOME_DE_EIXO = re.compile(r"[^\W\d_]{3,}(?: [^\W\d_]+){0,2}(?= \((?:Arquivo|Fonte|Dispon|https?:|www\.)|$)")


def dos_tracos_de_cima(q, folhas):
    """O traço por cima de "AB", ou as aspas, que a página mostra como desenho."""
    if com_recorte(q):
        return []
    areas = _so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True)
    perdidos = [r for pagina, area in areas for r in folhas.tracos_de_cima(pagina) if area.contains(r)]
    return [("fracao", _TRACO_DE_CIMA)] if perdidos else []


def dos_nomes_soltos(q, folhas):
    """O nome de um eixo ("Pressão", escrito de lado), ou a medida de uma figura ("10 m 10 m"), que ficou no texto e não na figura."""
    if com_recorte(q) or not q["imagens"]:
        return []
    linhas = [re.sub(r"\*\*|__|\*", "", l).strip() for l in q["enunciado"].split("\n")]
    figuras = {k for k, l in enumerate(linhas) if _FIGURA.fullmatch(l)}
    dentro = {letras(n)[0] for n in _nomes_da_figura(folhas, folhas.regioes(q["numero"]))} - {""}
    for k, linha in enumerate(linhas):
        perto, ultima = {k - 1, k + 1} & figuras, k == len(linhas) - 1
        if not linha or k in figuras or not perto:
            continue
        if _SO_CODIGOS.fullmatch(linha) or k - 1 in figuras and (not ultima or re.fullmatch(r"[A-ZÀ-Ý][^\W\d_]{3,}", linha)) and _NOME_DE_EIXO.match(linha) or len(linha) <= 40 and letras(linha)[0] in dentro:
            return [("fracao", f"o nome de uma parte da figura ficou fora dela: {_trecho(linha)}")]
    return []


def _numeros(texto):
    return Counter(n.lstrip("0") or "0" for n in re.findall(r"\d+", re.sub("[²³¹⁰-₟]+", lambda m: f" {unicodedata.normalize('NFKC', m[0])} ", texto)))


def _ate_a_ultima_alternativa(impresso, alternativas):
    """O impresso sem o que vem depois das alternativas: ali já é o texto das questões seguintes."""
    if not alternativas or not alternativas[-1].strip():
        return impresso
    fim = impresso.rfind(f"({bancas.LETRAS[len(alternativas) - 1]})")
    tamanho, k = len(letras(alternativas[-1])[0]), fim + 3
    if fim < 0:
        return impresso
    while k < len(impresso) and (tamanho > 0 or impresso[k] != "\n"):  # até o fim da linha em que ela acaba
        tamanho -= len(letras(impresso[k])[0])
        k += 1
    return impresso[:k]


def dos_numeros(q, textos, folhas):
    """Um número que está na página e não está na questão: pequeno demais para a comparação das letras."""
    if com_recorte(q) or tem_figura(q, textos):
        return []
    apoio = (textos.get(str(q.get("texto"))) or {}).get("conteudo", "")
    dela = _numeros(_sem_figuras("\n".join([q["enunciado"], *q["alternativas"], q.get("secao") or "", apoio])))
    impresso = _ate_a_ultima_alternativa(folhas.texto(q["numero"]), q["alternativas"])
    impresso = re.sub(rf"(?m)^\W*0*{q['numero']}\s*[.)]", " ", impresso)  # o número dela, quando há um texto antes
    paginas = {str(p + k) for p, _ in folhas.regioes(q["numero"]) for k in (-1, 0, 1, 2)}
    sozinhos = {n.lstrip("0") for n in re.findall(r"(?m)^\s*(\d{1,3})\s*$", impresso)} & paginas  # o número da página
    faltam = [n for n in _numeros(impresso) - dela if n not in sozinhos]
    return [("corte", "não achei: " + _trecho(" ".join(faltam)))] if faltam else []


_FALA_DO_DESTAQUE = re.compile(r"\bdestacad[ao]s?\b|\b(?:em|n?os?) (?:destaque|negrito|it[áa]lico)\b|\bsublinhad[ao]s?\b|\bgrifad[ao]s?\b|\btermos? destacad", re.I)


def dos_destaques(q, textos):
    """Pergunta da palavra em destaque, e nada está destacado: a resposta ficou impossível."""
    apoio = (textos.get(str(q.get("texto"))) or {}).get("conteudo", "")
    tudo = "\n".join([q["enunciado"], *q["alternativas"]])
    achado = _FALA_DO_DESTAQUE.search(re.sub(r"[*_]", "", q["enunciado"]))
    if not achado or com_recorte(q) or tem_figura(q, textos) or re.search(r"\*\S|__\S|“|\"|'|‘|[A-ZÀ-Ý]{4,}", tudo) or re.search(r"\*\S|__\S", apoio):
        return []
    return [("destaque", _trecho(achado[0]))]


_CONTA = re.compile(r"[\d.,+\-−–×xyzabcnkπ()√²³ ]{1,14}")


def _das_alternativas(folhas, areas):
    """A parte de baixo da questão, da alternativa A em diante."""
    for k, (pagina, area) in enumerate(areas):
        comeco = min((r.y0 for r, t in _linhas_dentro(folhas, pagina, area) if re.match(r"\W*A\s*\)", t)), default=None)
        if comeco is not None:
            return [(pagina, pymupdf.Rect(area.x0, comeco - 8, area.x1, area.y1)), *areas[k + 1 :]]
    return []


def das_fracoes(q, folhas):
    """Um traço curto entre dois números, e a questão sem a imagem: a fração virou dois números soltos."""
    if com_recorte(q) or any(q["imagens_alternativas"].values()):
        return []
    texto = "\n".join([q["enunciado"], *q["alternativas"]])
    areas = folhas.regioes(q["numero"])
    das_letras = _das_alternativas(folhas, areas) if q["imagens"] else areas
    for pagina, area in areas:
        folha = folhas.documento[pagina]
        palavras = folha.get_text("words", clip=area)
        for d in folha.get_drawings():
            r = d["rect"]
            meio = pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
            if not (r.height < 2.5 and 4 <= r.width <= 60 and area.contains(meio)):
                continue
            if not any(n == pagina and a.contains(meio) for n, a in das_letras) and sum(abs((p[1] + p[3]) / 2 - meio.y) < 5 and len(re.findall(r"[^\W\d_]", p[4])) >= 2 for p in palavras) < 4:
                continue  # não está no meio de uma frase: é da figura do enunciado
            em_cima = [p for p in palavras if r.x0 - 3 <= (p[0] + p[2]) / 2 <= r.x1 + 3 and -6.5 <= r.y0 - p[3] <= 5 and (p[1] + p[3]) / 2 < r.y0]
            embaixo = [p for p in palavras if r.x0 - 3 <= (p[0] + p[2]) / 2 <= r.x1 + 3 and -6.5 <= p[1] - r.y1 <= 5 and (p[1] + p[3]) / 2 > r.y1]
            alto, baixo = ("".join(p[4] for p in lado) for lado in (em_cima, embaixo))
            if _CONTA.fullmatch(alto) and _CONTA.fullmatch(baixo) and re.search(r"\w", alto) and re.search(r"\w", baixo) and f"{alto}/{baixo}" not in texto.replace(" ", ""):
                return [("fracao", f"{alto} sobre {baixo}")]
    return _numero_embaixo_da_linha(folhas, das_letras if q["imagens"] else _so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True))


def _numero_embaixo_da_linha(folhas, areas):
    """"foi de 3. Sabendo-se que nessa", com um "11" meia linha abaixo do 3: a fração "3/11" virou dois números soltos na frase."""
    for pagina, area in areas:
        linhas = _linhas_dentro(folhas, pagina, area)
        for r, t in linhas:
            if not re.fullmatch(r"\s*(?:\d{1,4}|[a-z\d+−– ]{1,8})[.,;]?\s*", t) or not re.search(r"\d", t):
                continue
            em_cima = [u for l, u in linhas if l.y0 < r.y0 < l.y1 and 4 <= r.y1 - l.y1 <= 8.5 and l.x0 - 6 <= r.x0 and r.x1 <= l.x1 + 6 and l.width > r.width + 20]
            if em_cima:
                return [("fracao", f"{_trecho(em_cima[0], 20)} sobre {t.strip()}")]
    return []


_VAO = re.compile(r"_{2,}|\.{3,}|…|\[\s*\]|\(\s*\)|[-–—]{3,}|\([IVX\da-e]{1,3}\)|[□◻▭■]")


def das_lacunas_que_faltam(q, folhas):
    """"reduzir o nível de contaminação em , enquanto": a prova desenha um risco ali, e a questão tem menos lacunas do que riscos."""
    if com_recorte(q) or q["imagens"] and not re.search(r"\blacunas?\b", q["enunciado"], re.I):  # o eixo de um gráfico não é lacuna
        return []
    riscos = []
    for pagina, area in _so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True):
        folha, palavras = folhas.documento[pagina], None
        for _, r in pdf._pedacos_dos_desenhos(folha.get_drawings()):
            if r.height <= 2.6 and 20 <= r.width <= 260 and area.x0 - 3 <= r.x0 <= area.x1 + 3 and area.y0 <= r.y0 <= area.y1:
                palavras = palavras or folha.get_text("words")
                if pdf._completa_a_frase(r, palavras) and not any(p == pagina and abs(r.y0 - o.y0) < 2 and min(r.x1, o.x1) > max(r.x0, o.x0) for p, o in riscos):
                    riscos.append((pagina, pymupdf.Rect(r)))
    postas = len(re.findall(r"_{2,}|[→←↔]|\|?—\|?", "\n".join([q["enunciado"], *q["alternativas"]])))
    return [("lacuna", f"a prova tem {len(riscos)}, e a questão, {postas}")] if len(riscos) > postas else []


def das_lacunas(q, textos):
    """Pede para completar as lacunas, e não há lacuna nenhuma nela nem no texto."""
    apoio = textos.get(str(q.get("texto"))) or {}
    tudo = "\n".join([q["enunciado"], *q["alternativas"], apoio.get("conteudo", "")])
    achado = re.search(r"\blacunas?\b", q["enunciado"], re.I)
    if not achado or com_recorte(q) or tem_figura(q, textos) or _VAO.search(tudo) or re.search(r"\blacunas? (?:legal|legislativ|normativ|da lei|na lei|do direito)", q["enunciado"], re.I):
        return []
    return [("lacuna", _trecho(q["enunciado"][max(0, achado.start() - 40) : achado.end() + 30]))]


_PEDE_PARA_VER = re.compile(r"\b(?:leia|observe|analise|considere|veja|examine|vê-se|interprete)\s+(?:atentamente\s+)?(?:[ao]s?|est[ea]s?|ess[ea]s?)\s+(?:seguintes?\s+)?(charge|tir(?:a|inha)|cartum|quadrinh|hist[óo]ria em quadrinhos|figura|imag[e]m|gr[áa]fico|diagrama|mapa|foto|ilustra[çc]|desenho|esquema|circuito|planilha|tabela)", re.I)


_DESENHO = r"(?:figura|gr[áa]fico|tabela|esquema|diagrama|desenho|planta|mapa|ilustra[çc][ãa]o|imagem|croqui)s?"
_MOSTRA_A_FIGURA = re.compile(  # "conforme mostra a figura sem escala definida", "representado na figura", "a tabela a seguir"
    rf"\b(?:conforme|como|segundo)\s+(?:\w+\s+){{0,2}}(?:mostra|ilustra|indica|representa|apresenta|v[êe])\w*\s+(?:[ao]s?|n[ao]s?|pel[ao]s?)\s+(?:seguintes?\s+)?{_DESENHO}\b"
    rf"|\b(?:apresentad|mostrad|representad|indicad|ilustrad|vist)[oa]s? n[ao]s? {_DESENHO}\b|\bfora de escala\b(?! normal)|\bsem escala\b"
    rf"|\b(?:[ndao]?[ao]s?|pel[ao]s?) {_DESENHO}(?: que segue|,? a seguir| abaixo| ao lado| seguintes?)\b", re.I)  # fmt: skip


_DO_DESENHO = re.compile(r"\b(?:n[ao]s?|d[ao]s?|pel[ao]s?|a|est[ae]|ess[ae]|dest[ae]|dess[ae]|nest[ae]|ness[ae])\s+(?:tir(?:inh)?a|charge|cartum|quadrinhos?|hist[óo]ria em quadrinhos)\b", re.I)


_FIGURA_DEMAIS = "a figura que está depois da última alternativa"
_ANTES_DELA = "há um desenho entre a questão anterior e ela"
_AO_LADO = "os valores que a prova traz ao lado das linhas se perderam"


def _sem_a_imagem(texto, imagens):
    """O texto diz "[figura 2]", e a imagem 2 não existe."""
    return any(int(re.search(r"\d+", m[0])[0]) > len(imagens) for m in _FIGURA.finditer(texto or ""))


def das_figuras(q, textos, folhas, por_numero, medir=None):
    apoio = textos.get(str(q.get("texto"))) or {}
    partes = [(q["enunciado"], q["imagens"]), (apoio.get("conteudo"), apoio.get("imagens") or []), *((a, q["imagens_alternativas"].get(l) or []) for l, a in zip(bancas.LETRAS, q["alternativas"]))]
    if any(_sem_a_imagem(t, i) for t, i in partes):
        return [("sem figura", "o texto chama uma figura que não veio")]
    if com_recorte(q):
        return []
    if folhas.valor_perdido_ao_lado(_so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True), q["enunciado"]):
        return [("sem figura", _AO_LADO)]
    if q["imagens"] or any(q["imagens_alternativas"].values()):
        so_na_ultima = [l for l, i in q["imagens_alternativas"].items() if i] == [bancas.LETRAS[len(q["alternativas"]) - 1]]
        if so_na_ultima and all(re.search(r"[^\W_]", _FIGURA.sub("", a)) for a in q["alternativas"]) and re.search(r"[^\W_]\W*(?:\[figura \d+\]\W*)*$", q["alternativas"][-1]):
            return [("sobra", _FIGURA_DEMAIS)]
        if folhas.com_nomes_em_volta(_so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True)):
            return [("sem figura", "os nomes das partes ficaram fora da figura")]
        tamanhos = [medir(i) for i in [*q["imagens"], *(i for lista in q["imagens_alternativas"].values() for i in lista)]] if medir else []
        if tamanhos and folhas.maior_que(_so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True), tamanhos):
            return [("sem figura", "o desenho da prova é maior que a figura dela")]
        if tamanhos and not any(q["imagens_alternativas"].values()) and folhas.lado_a_lado(_so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True), tamanhos):
            return [("sem figura", "as figuras estão lado a lado na prova")]
        return []
    if not (_comum_a_ela(q) and apoio.get("imagens")) and folhas.tem_desenho(_so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True)):
        return [("sem figura", "a prova tem um desenho ou uma tabela junto dela")]
    if not tem_figura(q, textos) and "|" not in q["enunciado"] and len(re.findall(r"\d+", q["enunciado"])) >= 6 and folhas.numeros_em_colunas(_so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True)):
        return [("sem figura", "a prova tem uma tabela de números junto dela")]
    if not tem_figura(q, textos) and folhas.com_sinal_desenhado(_so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True)):
        return [("sem figura", "a prova tem uma seta ou outro sinal desenhado no meio da linha")]
    if not tem_figura(q, textos) and "√" not in q["enunciado"] and folhas.com_desenho_pequeno(_so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True)):
        return [("sem figura", "a prova tem um ícone ou um símbolo desenhado junto dela")]
    if tem_figura(q, textos):
        return []
    antes = _antes_da_questao(folhas, q["numero"], por_numero)
    if antes and folhas.tem_desenho(antes):
        return [("sem figura", _ANTES_DELA)]
    if not tem_figura(q, textos) and (cita := _DO_DESENHO.search(re.sub(r"[*_]", "", q["enunciado"]))) and not re.search(r"tir(?:inh)?a|charge|cartum|quadrinho", (textos.get(str(q.get("texto"))) or {}).get("conteudo", ""), re.I):
        return [("sem figura", cita[0])]
    puro = re.sub(r"\s+", " ", re.sub(r"[*_]", "", q["enunciado"]))
    pede = _PEDE_PARA_VER.search(puro) or _MOSTRA_A_FIGURA.search(puro)
    if pede and "|" not in q["enunciado"]:
        return [("sem figura", pede[0])]
    apoio = (textos.get(str(q.get("texto"))) or {}).get("conteudo", "")
    if ilegiveis.falta_a_figura(q["enunciado"], False) and "|" not in q["enunciado"]:
        achado = ilegiveis.CITA_FIGURA.search(re.sub(r"[*_]", "", q["enunciado"]).replace("\n", " "))
        if achado[0].split()[0].lower() not in apoio.lower():
            return [("sem figura", achado[0])]
    return []


_TEXTO_DE_LEI = re.compile(r" (?:express|constitucional|legal|normativ|vigente|original|consolidad|literal|d[aeo]s? (?:MP|art|lei|constitui|c[óo]digo|estatuto|decreto|s[úu]mula|resolu|medida|projeto|proposta|edital|contrato|ato|norma|emenda|minuta|of[íi]cio|mensagem|carta|e-mail))", re.I)


_OBRA_CITADA = re.compile(r"\((?:[^()]*\W)?(?:19|20)\d\d[a-z]?\)(?=.*?(\bautor(?:a|es|as)?\b))", re.I | re.S)


def _sem_o_autor_citado(q):
    """"Lemov (2023) aborda... Segundo o autor, ...": quem fala é o da obra citada na própria questão, e não o de um texto da prova."""
    puro = re.sub(r"[*_]", "", q["enunciado"])
    obra = _OBRA_CITADA.search(puro)
    if not obra or re.search(r"\bautor", puro[: obra.start()], re.I):
        return q
    return {**q, "enunciado": puro[: obra.end()] + re.sub(r"\bautor(?:a|es|as)?\b", "fulano", puro[obra.end() :], flags=re.I)}


def do_apoio(q, textos):
    """A questão que cita um texto e está sem nenhum."""
    if q.get("texto") is not None or com_recorte(q) or not textos_soltos.cita(q) or not textos_soltos.cita(q := _sem_o_autor_citado(q)) or not textos_soltos._na_prova_de_lingua(q):
        return []
    achado = textos_soltos.CITA_O_TEXTO.search(q["enunciado"]) or textos_soltos._NA_LINGUA.search(q["enunciado"])
    if _TEXTO_DE_LEI.match(re.sub(r"^ final", "", q["enunciado"][achado.end() :])):
        return []
    return [("sem texto", "ela diz: " + _trecho(achado[0]))]


_SUBLINHADO = re.compile(r"(?<!_)__([^_\n]{6,}?)__(?!_)")


def dos_sublinhados(q, folhas):
    """O risco é mais comprido que as palavras em cima dele: é a linha que separa as questões, ou o traço de uma fração."""
    trechos = [m[1] for t in (q["enunciado"], *q["alternativas"]) for m in _SUBLINHADO.finditer(t)]
    if not trechos or com_recorte(q):
        return []
    achados = []
    for pagina, area in folhas.regioes(q["numero"]):
        folha = folhas.documento[pagina]
        palavras = folha.get_text("words", clip=area)
        riscos = [d["rect"] for d in folha.get_drawings() if d["rect"].height < 3 and d["rect"].width > 40 and d["rect"].x0 < area.x1 and d["rect"].x1 > area.x0 and area.y0 - 3 <= d["rect"].y0 <= area.y1 + 3]
        for r in riscos:
            em_cima = [p for p in palavras if p[3] - 3.5 <= r.y0 <= p[3] + 3.5 and r.x0 - 1 <= (p[0] + p[2]) / 2 <= r.x1 + 1]
            if not em_cima or min(p[0] for p in em_cima) - r.x0 <= 9 and r.x1 - max(p[2] for p in em_cima) <= 9:
                continue
            nuas = letras(" ".join(p[4] for p in em_cima))[0]
            falso = next((t for t in trechos if len(nuas) >= 6 and nuas[-12:] in letras(t)[0]), None)
            if falso:
                achados.append(("sublinhado", _trecho(falso)))
    return achados[:1]


_PALAVRA = re.compile(r"(?<![\w@/.\-'’])[^\W\d_]{2,}(?![\w@/\-'’])")
_NA_QUEBRA = re.compile(r"(?<![^\W\d_])([^\W\d_]{2,})-\n([a-zà-ÿ]{2,})(?![\w-])")
_LETRA_SOLTA = re.compile(r"(?<![\w-])([^\W\d_]{4,}) ([b-df-np-zç])(?![\w.)\-/=])")
COMUM, CONHECIDA = 300, 3


def das_palavras(textos_da_questao, frequencia, folhas=None):
    """[(tipo, detalhe)] das palavras partidas ("ti rinha") e coladas ("deacordo"), pelas palavras do banco."""
    return [("palavra", f"“{errada}”, e não “{certa}”") for errada, certa in palavras_erradas(textos_da_questao, frequencia, folhas).items()]


def palavras_erradas(textos_da_questao, frequencia, folhas=None):
    """{"ti rinha": "tirinha", "deacordo": "de acordo"}. Com as `folhas`, fica o que a prova escreve assim: a palavra rara que está
    inteira na página ("microcapilaridade") e o hífen que está no meio da linha ("auto-avaliação")."""
    impressas = folhas.espacos(None).palavras if folhas else ()
    com_hifen = folhas.com_hifen() if folhas else ()
    achados = {}
    if hifens.SOBRE_A_ESCRITA.search(textos_da_questao[0]):
        return {}  # na pergunta sobre a escrita, a palavra errada pode ser a própria pergunta
    for texto in textos_da_questao:
        limpo = re.sub(r"(?:https?:|www\.)\S*", " ", re.sub(r"\*{1,3}|__", "", texto or ""))
        palavras = [(m[0], m.start(), m.end()) for m in _PALAVRA.finditer(limpo)]
        raras = [k for k, (p, _, _) in enumerate(palavras) if frequencia.get(_nome(p), 0) < CONHECIDA]
        for k in raras:
            p, de, ate = palavras[k]
            if p != p.lower() and not (p[0].isupper() and p[1:] == p[1:].lower()):
                continue  # sigla
            for a, b in ((k - 1, k), (k, k + 1)):
                if a < 0 or b >= len(palavras) or limpo[palavras[a][2] : palavras[b][1]] != " ":
                    continue
                junta = _nome(palavras[a][0] + palavras[b][0])
                if palavras[b][0] == palavras[b][0].lower() and frequencia.get(junta, 0) >= 20 and len(junta) >= 5:
                    achados[f"{palavras[a][0]} {palavras[b][0]}"] = palavras[a][0] + palavras[b][0]
                    break
            else:
                if len(p) >= 7 and p == p.lower() and _alnum(p)[0] not in impressas and (corte := _colada(_nome(p), frequencia)):
                    achados[p], i = "", 0
                    for pedaco in corte.split():
                        achados[p], i = f"{achados[p]} {p[i : i + len(pedaco)]}".strip(), i + len(pedaco)
        for (a, _, fim), (b, comeco, _) in zip(palavras, palavras[1:]) if folhas else ():  # "econo mistas": dois pedaços que existem, sem vão na página
            junta = frequencia.get(_nome(a + b), 0)
            if limpo[fim:comeco] == " " and b == b.lower() and len(a + b) >= 5 and junta >= 20 and min(frequencia.get(_nome(a), 0), frequencia.get(_nome(b), 0)) < 3 * junta and (a, b) in folhas.sem_vao():
                achados[f"{a} {b}"] = a + b
        for m in _NA_QUEBRA.finditer(limpo):  # partida no fim da linha
            if frequencia.get(_nome(m[1] + m[2]), 0) >= CONHECIDA:
                achados[m[0]] = m[1] + m[2]
        for m in _LETRA_SOLTA.finditer(limpo):  # "populare s"
            if frequencia.get(_nome(m[1]), 0) < CONHECIDA and frequencia.get(_nome(m[1] + m[2]), 0) >= 20:
                achados[m[0]] = m[1] + m[2]
        for par in sorted(hifens.pares(limpo)):
            if tuple(map(_nome, par.split("-"))) in com_hifen:
                continue
            partida = min(frequencia.get(_nome(p), 0) for p in par.split("-")) < CONHECIDA  # um dos pedaços não é palavra: "da-nificados"
            if frequencia.get(_nome(par.replace("-", "")), 0) >= (20 if partida else hifens.MINIMO_CURTA):
                escrita = re.search(re.escape(par), limpo, re.I)[0]
                achados[escrita] = escrita.replace("-", "")
    return achados


def _nome(palavra):
    sem = "".join(c for c in unicodedata.normalize("NFKD", palavra) if not unicodedata.combining(c))
    return sem.casefold()


_DE_UMA_LETRA = {"a", "e", "o"}


def _alnum(texto):
    """(letras e algarismos em minúsculas e sem acento, o lugar de cada um)."""
    saida, lugares = [], []
    for i, sinal in enumerate(texto):
        for c in unicodedata.normalize("NFKD", sinal.lower()):
            if c.isalnum():
                saida.append(c)
                lugares.append(i)
    return "".join(saida), lugares


class Espacos:
    """Os espaços da página: "aformaverbal**teria**estáempregada" volta a ser "a forma verbal **teria** está empregada"."""

    def __init__(self, impresso):
        self.impresso = re.sub(r"(?<=[^\W\d_])[-\u00ad]\s*\n\s*(?=-?[^\W\d_])", "", impresso)  # a quebra depois do hífen não é um espaço
        self.nuas, self.lugares = _alnum(self.impresso)
        self.palavras = {_alnum(p)[0] for p in self.impresso.split()}

    def coladas(self, texto, frequencia):
        """{pedaço colado: como está na prova}."""
        saida = {}
        for m in re.finditer(r"\S{7,}", re.sub(r"\[figura \d+\]", " ", texto or "")):
            colada = m[0]
            nuas, lugares = _alnum(colada)
            if len(nuas) < 7 or nuas in self.palavras or nuas.isdigit() or re.fullmatch(r"\W*[^\W\d_]+\W*", colada) and frequencia([nuas])[nuas] >= 20 or re.search(r"https?:|www\.|@", colada):
                continue
            k = self.nuas.find(nuas)
            if k < 0:
                continue
            onde, partes, fim = self.lugares[k : k + len(nuas)], [colada[: lugares[0]]], 0
            for i in range(len(nuas) - 1):
                partes.append(colada[lugares[i]] if i == 0 or lugares[i] != lugares[i - 1] else "")
                meu, da_prova = colada[lugares[i] + 1 : lugares[i + 1]], self.impresso[onde[i] + 1 : onde[i + 1]]
                if re.search(r"\s", da_prova) and not re.search(r"\s", meu) and meu != "-":  # "especialistas- -explicam" é só a quebra da linha
                    marca = re.search(r"(?:\*{1,3}|__)+", meu)
                    sem = re.sub(r"\*|__", "", meu)
                    novo = re.sub(r"\s+", " ", da_prova) if re.sub(r"\s", "", da_prova) == sem else f"{sem} "
                    if marca:
                        aberta = "".join(partes).count(marca[0]) % 2
                        novo = marca[0] + novo if aberta else novo + marca[0]
                    partes.append(novo)
                    fim += 1
                else:
                    partes.append(meu)
            nova = "".join(partes) + colada[lugares[-1] :]
            pedacos = [_nome(p) for p in re.findall(r"[^\W\d_]+", nova)]
            if fim and all(frequencia([p])[p] >= CONHECIDA if len(p) > 1 else p in "aeoycdxn" for p in pedacos):
                saida[colada] = nova
        return saida


def _colada(palavra, frequencia):
    """"deacordo" -> "de acordo"; "projetoeadeterminante" -> "projeto e a determinante": só com palavras comuns, e a colada não existe."""
    if frequencia.get(palavra, 0) > 0:
        return None
    n, muito = len(palavra), 20 * COMUM if len(palavra) < 16 else COMUM
    melhor = [None] * (n + 1)  # os pedaços até ali, com o menor número deles
    melhor[0] = []
    for i in range(1, n + 1):
        for j in range(max(0, i - 18), i):
            p = palavra[j:i]
            if melhor[j] is not None and (p in _DE_UMA_LETRA and n >= 16 or len(p) >= 2 and frequencia.get(p, 0) >= (muito if len(p) > 3 else 60 * COMUM)):
                if melhor[i] is None or len(melhor[j]) + 1 < len(melhor[i]):
                    melhor[i] = [*melhor[j], p]
    pedacos = melhor[n]
    return " ".join(pedacos) if pedacos and 2 <= len(pedacos) <= 1 + n / 4 and max(map(len, pedacos)) >= 4 else None


def frequencia_de(textos, contar):
    """{palavra: vezes no banco} de tudo o que `palavras_erradas` vai querer saber destes textos."""
    frequencia = contar(sorted(set().union(*map(pedacos_para_contar, textos))))
    compridas = {_nome(m[0]) for t in textos for m in _PALAVRA.finditer(t or "") if len(m[0]) >= 7 and not frequencia.get(_nome(m[0]))}
    cortes = {p[i:j] for p in compridas for i in range(len(p)) for j in range(i + 2, min(len(p), i + 18) + 1)}
    return {**frequencia, **contar(sorted(cortes))}


def pedacos_para_contar(texto):
    """As palavras cuja frequência `das_palavras` vai querer: cada uma, a emenda com a seguinte e os cortes das compridas."""
    limpo = re.sub(r"[*_]{1,3}", "", texto or "")
    palavras = [_nome(m[0]) for m in _PALAVRA.finditer(limpo)]
    com_hifen = {_nome(p) for par in hifens.pares(limpo) for p in (par.replace("-", ""), *par.split("-"))}
    com_hifen |= {_nome(p) for r in (_NA_QUEBRA, _LETRA_SOLTA) for m in r.finditer(limpo) for p in (m[1], m[1] + m[2])}
    return set(palavras) | {a + b for a, b in zip(palavras, palavras[1:]) if len(a) + len(b) <= 24} | com_hifen


# As conferências da prova toda


def _corrido(linhas):
    """(as linhas num texto só, sem o hífen do fim delas, onde cada uma começa)."""
    texto, onde = "", []
    for linha in linhas:
        onde.append(len(texto))
        linha = linha.rstrip()
        texto += linha[:-1] if re.search(r"[^\W\d_][-\u00ad]$", linha) else linha + " "
    return texto, onde


_ABRE_O_AVISO = re.compile(r"^\W*(?:leia|considere|para|as? |o (?:texto|caso|enunciado|relato|quadro|gr[áa]fico|trecho)|utilize|use|observe|texto|a partir|com base|baseando|read|based|answer|analise|examine|atenç|instru|quest)", re.I)


def avisos(linhas):
    """{posição da linha: (de, até)} das linhas de cada "Leia o texto para responder às questões de números 4 a 6."."""
    texto, onde = _corrido(linhas)
    saida = {}
    for de, ate, a, b in comandos(texto):
        k = max(i for i, o in enumerate(onde) if o <= a)
        fim = max(i for i, o in enumerate(onde) if o < b)
        for i in range(_comeco_do_aviso(linhas, k), fim + 1):
            saida[i] = (de, ate)
    return saida


def _comeco_do_aviso(linhas, k):
    """A linha em que o aviso abre, dada a que traz os números: "Releia o seguinte trecho do texto para responder às" / "questões de números 3 e 4."."""
    primeira = next((i for i in range(k, max(-1, k - 5), -1) if _ABRE_O_AVISO.search(linhas[i])), k)
    if re.match(r"\W*(?:quest|para\b|responder)", linhas[primeira], re.I):  # é o meio da frase
        for i in range(primeira - 1, max(-1, k - 5), -1):
            if re.search(r"[.!?:;]\W*$|^\W*\(?[A-E]\)", linhas[i]):
                break  # a frase de cima acabou
            if _PEDE_NO_AVISO.search(linhas[i]):
                return i
    return primeira


_PEDE_NO_AVISO = re.compile(r"^\W*(?:(?:re)?leia|considere|observe|analise|examine|utilize|use|instru|o (?:texto|caso|enunciado|relato|quadro|gr[áa]fico|trecho)|a (?:tabela|figura|imagem)|os dados|em relação)\b", re.I)


_RESTO_DO_AVISO = re.compile(r"^(?:\W*[^\W\d_]+){0,6}\W*(?:a seguir|abaixo|seguinte (?:trecho|texto|situa[çc][ãa]o)|trecho|texto|fragmento|poema)\W*$", re.I)


def _titulo_de_materia(texto, negrito):
    return bool(titulos_colados.e_titulo(texto) or negrito and (_TITULO_DE_MATERIA.match(texto) or texto.isupper()))


def _esta_na_imagem(q, pagina, r):
    """A linha aparece na imagem da questão? Da figura solta não se sabe o lugar, e a dúvida é a favor dela; o recorte diz de onde saiu."""
    if not q.get("recorte") or not q.get("areas"):
        return True
    x, y = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
    return any(p - 1 == pagina and a[0] - 3 <= x <= a[2] + 3 and a[1] - 3 <= y <= a[3] + 3 for p, a in q["areas"])


def da_cobertura(folhas, questoes, textos):
    """{número: [(tipo, detalhe)]} das linhas impressas que não foram parar na questão delas nem em texto nenhum. O que vem depois do
    aviso de um grupo ("para responder às questões 4 a 6") é dele."""
    achados = defaultdict(list)
    por_numero = {q["numero"]: q for q in questoes}
    secoes = {letras(q.get("secao") or "")[0] for q in questoes}
    com_desenho = {n for n, q in por_numero.items() if com_recorte(q) or tem_figura(q, textos)}
    com_o_texto_em_imagem = {n for n, q in por_numero.items() if (textos.get(str(q.get("texto"))) or {}).get("conteudo", "").startswith(ilegiveis.TEXTO_IMPRESSO)}
    linhas = [l for l in folhas.donas() if not folhas.do_pe(l[1][3])]
    aviso = avisos([l[1][3] for l in linhas])
    dos_textos = [t["conteudo"] for t in textos.values()]
    dela = {}  # onde uma linha da questão pode ter ido parar: nela, num texto, ou no enunciado da seguinte
    for n, q in por_numero.items():
        dela[n] = Impresso(q["enunciado"], *q["alternativas"], *dos_textos, (por_numero.get(n + 1) or {"enunciado": ""})["enunciado"],
                           *(t[-60:] + " " + q["enunciado"][:60] for t in dos_textos))  # a frase que emenda o caso na pergunta
    grupo, ultima, entre = None, max(folhas.numeros, default=0), {}
    com_aviso = {l[0] for k, l in enumerate(linhas) if k in aviso and aviso[k][0] == l[0] + 1}  # depois delas vem o texto de um grupo
    for k, (numero, (lugar, pagina, r, texto, negrito)) in enumerate(linhas):
        if numero == ultima and _ACABOU.search(texto):
            break  # depois da última questão vem a prova discursiva, ou a redação
        if k and linhas[k - 1][0] != numero:
            grupo = None
        if k in aviso:
            grupo = aviso[k] if aviso[k][0] > numero else grupo
            continue
        nuas = letras(texto)[0]
        do_grupo = grupo is not None and not (numero + 1 < grupo[0] and numero + 1 in folhas.numeros)  # a metade direita da tirinha das questões 1 e 2, ao lado e acima do aviso da 3
        donas = [n for n in range(grupo[0], grupo[1] + 1) if n in por_numero] if do_grupo else [numero]
        if grupo is None and numero + 1 in por_numero and numero not in com_aviso and len(nuas) >= 8:  # "Observe a figura.", depois da última alternativa: é da seguinte
            if numero not in entre:
                entre[numero] = {l[0] for l in _linhas_antes(folhas, numero + 1, por_numero)}
            donas = [numero + 1] if lugar in entre[numero] else donas
        if grupo is not None and k - 1 in aviso and _RESTO_DO_AVISO.search(texto):
            continue
        if len(nuas) < 8 or not donas or any(n in com_desenho and (do_grupo and n in com_o_texto_em_imagem or _esta_na_imagem(por_numero[n], pagina, r)) for n in donas):
            continue
        limpo = re.sub(rf"^\W*(?:quest[ãa]o\s*)?0*{numero}\s*[.)–-]\s*", "", texto, flags=re.I)
        limpo = re.sub(r"^\W*\([A-E]\)\s*", "", limpo)
        donas = [n for n in donas if n in dela and dela[n].fora(limpo, 7)]
        if not donas or _LIXO.search(limpo) or any(nuas in s for s in secoes):
            continue
        if _titulo_de_materia(limpo, negrito) or _nome_certo(limpo) != limpo:  # "con ecimentos es ecíficos", sem umas letras
            continue
        for n in donas:
            achados[n].append(("corte", _trecho(limpo)))
    return achados


_DA_ANTERIOR = "começa com o fim da anterior"


def das_coladas(folhas, q, apoio, contar):
    """Os espaços que a leitura perdeu, e a página tem."""
    espacos = folhas.espacos(q["numero"])
    achadas = {}
    for parte in (q["enunciado"], *q["alternativas"]):
        achadas |= espacos.coladas(parte, contar)
    achadas |= folhas.espacos(None).coladas(apoio, contar)
    if not hifens.SOBRE_A_ESCRITA.search(q["enunciado"]):
        for parte in (q["enunciado"], *q["alternativas"], apoio):
            achadas |= _partidas_na_linha(parte, folhas, contar)
    return achadas


_PRONOMES = {"se", "me", "te", "nos", "vos", "lhe", "lhes", "lo", "la", "los", "las", "no", "na", "nas", "o", "a", "os", "as"}


def _partidas_na_linha(texto, folhas, contar):
    """{"de-tinham": "detinham"}: o hífen que na prova está no fim de uma linha, e a palavra inteira existe. O que é da palavra
    ("guarda-chuva", "refere-se") fica, porque a junta delas não é palavra nenhuma."""
    quebras, saida = folhas.quebras(), {}
    for m in re.finditer(r"(?<![^\W\d_])([^\W\d_]+)(?=-([a-zà-ÿ]+)(?![^\W\d_]))", re.sub(r"[*_]", "", texto or "")):  # "ex-pro-fessores": cada hífen
        a, b = m[1].lower(), m[2]
        if (a, b) not in quebras or f"{a}-{b}" in hifens._das_que_tem() or b in _PRONOMES and a[-1] in "áâéêíóôú":  # "dá-nos" não é "danos"
            continue
        if not _num_endereco(m) and _e_da_quebra(a, b, folhas, contar):
            saida[f"{m[1]}-{m[2]}"] = m[1] + m[2]
    # "Herpes -Zóster", "deve- -se", "norma--padrão": a prova repete o hífen na outra linha.
    for m in re.finditer(r"([^\W_]+)(?: |[-\u2010\u2011][ \n]?)[-\u2010\u2011]([^\W\d_]{2,})", re.sub(r"[*_]", "", texto or "")):
        if (m[1], m[2]) in folhas.repetidos():
            saida[m[0]] = f"{m[1]}-{m[2]}"
    return saida


_SEMPRE_COM_HIFEN = {"não", "ex", "vice", "bem", "mal", "sem", "além", "aquém", "recém", "pós", "pré", "pró", "grão", "grã"}
_SEMPRE_JUNTO = {"re", "co", "in", "im", "ir", "dis", "des", "desa", "trans", "pro", "pre"}
_COMECO_DE_NADA = re.compile(r"ç|ss|rr|nh|lh(?!es?$)")  # nenhuma palavra começa assim: "reinterna-ção", "macaqui-nho"
_SO_NO_FIM = set("""mos dos das do da va vam ram rem ria riam rei rão rá remos rmos ndo mente mento mentos dade dades dor dores dora doras vel veis tes
    cia cias cio cios tico tica ticos ticas tivo tiva tivos tivas nal nais""".split())


def _num_endereco(m):
    """A palavra está num endereço da internet? Lá o hífen é dele."""
    comeco, fim = m.string.rfind(" ", 0, m.start()) + 1, m.string.find(" ", m.end())
    inteira = m.string[comeco : fim if fim >= 0 else None]
    return bool(re.search(r"https?:|www|\.(?:com|br|org|net|gov|html?)\b|/\S*/", inteira)) or inteira.count("-") >= 4


def _e_da_quebra(a, b, folhas, contar):
    """O hífen entre `a` e `b`, que na prova está no fim da linha, é só da quebra? Não é quando a palavra se escreve com ele ("couve-flor")."""
    junta, comeco, fim = (_nome(p) for p in (a + b, a, b))
    vezes = contar([junta, comeco, fim])
    if b in _PRONOMES:
        return vezes[junta] >= 20 or vezes[junta] > vezes[fim]
    if a in _SEMPRE_COM_HIFEN or fim in ("feira", "feiras"):
        return a + b in folhas.inteiras() or a not in ("pós", "pré", "pró", "não", "além", "aquém", "recém") and vezes[junta] >= 20
    if a + b in folhas.inteiras() or a in _SEMPRE_JUNTO or _COMECO_DE_NADA.match(b) or b in _SO_NO_FIM and len(a) > 2:
        return True
    if comeco in hifens.PREFIXOS:  # "auto-formação" nunca teve hífen; "anti-inflamatório", "micro-ondas" e "inter-regional" têm
        return vezes[junta] >= 20 or fim[0] not in ("hrsaeioumn" if a == "pan" else "hrsaeiou")
    if a[-1] == "o" and len(a) >= 4 and len(b) >= 5 and vezes[fim] >= 5:  # "médico-pericial", "vermelho-violácea"
        return vezes[junta] >= 20
    return vezes[junta] >= (1 if min(vezes[comeco], vezes[fim]) < 200 else CONHECIDA) or vezes[junta] > vezes[fim] or min(vezes[comeco], vezes[fim]) <= 5


_PARTIDA_SEM_ESPACO = re.compile(r"(?<![^\W\d_])(?<!-)([^\W\d_]{2,})-(\**)([^\W\d_]{2,})(?![^\W\d_])(?!-)")


def _ficou_da_quebra(a, b, folhas, contar):
    """O mesmo, para a palavra que já está ligada: aqui o hífen pode ser dela, e na dúvida fica. "asfal-to" e "resumi-da" não existem; "wi-fi" e
    "Kearns-Sayre" sim."""
    if f"{a}-{b}" in hifens._das_que_tem() or f"{a}-{b}" in folhas.com_hifen_no_meio():
        return False
    junta, comeco, fim = (_nome(p) for p in (a + b, a, b))
    vezes = contar([junta, comeco, fim])
    if vezes[junta] and min(vezes[comeco], vezes[fim]) <= 2:
        return True
    if not vezes[junta]:
        return a + b in folhas.inteiras() or max(vezes[comeco], vezes[fim]) <= 2 and b not in _PRONOMES
    return _e_da_quebra(a, b, folhas, contar)


_PARTIDA_COM_ESPACO = re.compile(r"(?<![^\W\d_])([^\W\d_]{2,})-([*_]*) ([*_]*)(?!(?:ou|nem|para|como|and|or)\b)([^\W\d_]{2,})(?![^\W\d_])")


_PARTIDA_ENTRE_ESPACOS = re.compile(r"(?<![^\W\d_])([^\W\d_]{2,}) -([*_]*) ([*_]*)([^\W\d_]{2,})(?![^\W\d_])")


def sem_o_espaco_da_quebra(texto, folhas, contar):
    """"MADRU- GADA", "*Cas- seta e Planeta*": a palavra que a prova partiu no fim da linha volta a ser uma só ("MADRUGADA"), ou perde só o
    espaço quando o hífen é dela ("Tremembé- SP")."""
    def inteira(m):
        a, b = m[1], m[4]
        if b.lower() not in folhas.no_fim_da_linha().get(a.lower(), ()) or re.fullmatch(r"[IVX]+", a) or m[2] != m[3][::-1]:
            return m[0]
        do_endereco = m.string[: m.start()][-1:] in tuple("-/.")
        de_nome = b[0].isupper() and not (a.isupper() and b.isupper())  # "FTA-Abs"
        verbo = b.lower() in ("o", "a", "os", "as") and a[-1] in "mM"  # "mostram-os"
        junta = not (do_endereco or de_nome or verbo) and _e_da_quebra(a.lower(), b.lower(), folhas, contar)
        return a + b if junta else f"{a}-{b}"

    def sem_o_hifen(m):  # "camada de asfal-to": já sem o espaço
        a, b = m[1], m[3]
        endereco = re.search(r"[@/_.~]$", m.string[: m.start()]) or re.match(r"[@/]|\.\w", m.string[m.end() :])
        if endereco or b.lower() not in folhas.no_fim_da_linha().get(a.lower(), ()) or b[0].isupper() and not a.isupper():
            return m[0]
        return a + m[2] + b if _ficou_da_quebra(a.lower(), b.lower(), folhas, contar) else m[0]

    def entre_espacos(m):  # "correspon - dentes": há provas que põem um espaço antes do hífen da quebra
        a, b = m[1].lower(), m[4].lower()
        if m[2] != m[3][::-1] or not contar:
            return m[0]
        na_pagina, vezes = b in folhas.no_fim_da_linha(True).get(a, ()), contar([_nome(a), _nome(b), _nome(a + b)])
        menor, junta = min(vezes[_nome(a)], vezes[_nome(b)]), vezes[_nome(a + b)]
        nao_e_palavra, existe = menor <= 2, junta >= 5 and junta > menor / 20
        return m[1] + m[4] if na_pagina and (existe or nao_e_palavra) or existe and nao_e_palavra else m[0]

    return _PARTIDA_SEM_ESPACO.sub(sem_o_hifen, _PARTIDA_ENTRE_ESPACOS.sub(entre_espacos, _PARTIDA_COM_ESPACO.sub(inteira, texto))) if texto else texto


def das_colunas_misturadas(q, apoio, folhas):
    """"alunos com necessi- escolas": o pedaço do fim de uma linha seguido do começo de outra, que não é a de baixo."""
    for texto in (q["enunciado"], *q["alternativas"], apoio):
        for m in _PARTIDA_COM_ESPACO.finditer(texto):
            seguintes = folhas.no_fim_da_linha().get(m[1].lower())
            if seguintes and not m[2] and not m[3] and m[4].lower() not in seguintes and m[4].islower() and (_nome(m[1]), _nome(m[4])) not in folhas.com_hifen():
                return [("ordem", _trecho(texto[max(0, m.start() - 20) :]))]
    return []


_CINCO = re.compile(r"\(A\).*?\(B\).*?\(C\).*?\(D\)", re.S)


def das_engolidas(textos):
    """A prova com opção de língua tem dois blocos com os mesmos números ("39 a 44" em inglês e em espanhol). Um deles vai parar dentro de
    um texto de apoio, e não dá para saber de qual é a letra do gabarito: nenhuma das duas serve."""
    achados = {}
    for texto in textos.values():
        conteudo = texto.get("conteudo") or ""
        if len(_CINCO.findall(conteudo)) >= 2:
            for n in re.findall(r"\*\*(?:\d+ )?(\d{1,3})\.?\s?\*\*", conteudo):
                achados[int(n)] = [("repetido", "a outra está dentro de um texto de apoio")]
    return achados


def do_fim(folhas, questoes):
    """{número: ...}: a última alternativa acaba no meio, e o resto dela abre a questão seguinte."""
    achados = {}
    por_numero = {q["numero"]: q for q in questoes}
    for q in questoes:
        seguinte = por_numero.get(q["numero"] + 1)
        if not seguinte or com_recorte(q) or com_recorte(seguinte):
            continue
        impresso, proprio = Impresso(folhas.texto(q["numero"])), Impresso(folhas.texto(seguinte["numero"]))
        comeco = seguinte["enunciado"][:60]
        if len(letras(comeco)[0]) >= 20 and proprio.fora(comeco[:30], 4) and not impresso.fora(comeco[:30], 4) \
                and Impresso("\n".join(l[3] for l in _linhas_antes(folhas, seguinte["numero"], por_numero))).fora(comeco[:30], 4):
            achados[q["numero"]] = [("seguinte", _trecho(comeco))]
            achados[seguinte["numero"]] = [("sobra", f"{_DA_ANTERIOR}: " + _trecho(comeco))]
    return achados


_AVISA_A_FIGURA = re.compile(r"\b(?:à|a|na|da|com a|pela)s? (?:figura|imagem|charge|tir(?:inh)?a|planilha)s? (?:a seguir|abaixo|seguinte)|\bseguintes? (?:figura|imagem|charge|tir(?:inh)?a|planilha)", re.I)  # "referem-se à figura a seguir"
_PARA_UMA_SO = re.compile(r"respond[ae]r?\s+(?:à|a)\s+(?:questão|pergunta)(?!\s*(?:de\s+)?(?:n|\d))", re.I)


_PROMETE = re.compile(r"\b(?:textos?|casos?|situaç(?:ão|ões)|quadros?|poemas?|crônicas?|charges?|tir(?:inh)?as?|figuras?|gráficos?|tabelas?|dados|informaç(?:ão|ões)|enunciados?|relatos?|notícias?|the text|que (?:se )?segue)\b", re.I)
_NAO_VEM = re.compile(r"\blacunas?\b|\bcomplet|\bpreench|\bdiagnóstico\b|\btraduç", re.I)  # "assinale a alternativa que completa os quadrinhos"


def _so_o_aviso(conteudo):
    """O texto de apoio é só "Leia o texto para responder às questões de números 01 a 09.", e o texto não veio?"""
    puro = re.sub(r"[*_]", "", conteudo)
    achados = comandos(puro)
    if len(achados) != 1 or len(puro) > 260 or not _PROMETE.search(puro) or _NAO_VEM.search(puro) or chamadas.TEXTO_CONHECIDO.search(puro):
        return False
    return len(letras(puro[achados[0][3] :])[0]) < 25


def _de_uma_so(conteudo):
    """"Leia a tira, para responder à questão de número 07.": o número dela, quando o texto de apoio diz que é de uma questão só."""
    puro = re.sub(r"[*_]", "", conteudo)[:250]
    achados = comandos(puro)
    return achados[0][0] if len(achados) == 1 and achados[0][0] == achados[0][1] and achados[0][2] < 120 else None


def dos_grupos(folhas, questoes, textos, medir=None):
    """{número: ...}: o que a prova dá para um grupo de questões ("para responder às questões de números 4 a 6") tem de estar em
    todas elas, e só nelas."""
    achados = defaultdict(list)
    por_numero = {q["numero"]: q for q in questoes}
    avisados, linhas, onde = _avisados(folhas)
    texto = _corrido([l[3] for l in linhas])[0]
    onde = [(o, l[0]) for o, l in zip(onde, linhas)]
    inicio = {numero: folhas.prova._lugar(*folhas.numeros[numero]) for numero in folhas.numeros}
    faixas = defaultdict(list)  # questão -> [(de, até)] que a prova dá a ela
    for de, ate, _, _ in avisados:
        for n in range(de, ate + 1):
            faixas[n].append((ate - de, de, ate))
    for de, ate, a, b in avisados:
        fim = next((o for o, lugar in onde if lugar[:2] == inicio[de][:2] and lugar[2] >= inicio[de][2] - 3 or lugar[:2] > inicio[de][:2]), len(texto))
        if fim < b:
            continue  # o aviso está depois da questão: fala das de cima
        dado = letras(texto[b:fim])[0][:6000]
        janelas = [dado[i : i + _JANELA] for i in range(len(dado) - _JANELA + 1)]
        do_grupo = _areas_do_grupo(folhas, (de, ate, a, b), (textos.get(str((por_numero.get(de) or {}).get("texto"))) or {}).get("conteudo", ""))[0]
        desenho = folhas.tem_desenho(do_grupo) or folhas.duas_colunas_dentro(do_grupo) or folhas.numeros_em_colunas(do_grupo) or folhas.com_sinal_desenhado(do_grupo) or bool(_AVISA_A_FIGURA.search(texto[max(0, a - 40) : b + 60]))
        nomes_fora = folhas.com_nomes_em_volta(do_grupo)
        for n in range(de, ate + 1):
            q = por_numero.get(n)
            if q is None or min(faixas[n]) != (ate - de, de, ate):  # um trecho do texto maior: vale o aviso mais próximo da questão
                continue
            apoio = textos.get(str(q.get("texto"))) or {}
            tem = Impresso(q["enunciado"], apoio.get("conteudo", ""))
            if apoio.get("imagens") and nomes_fora and not apoio["conteudo"].startswith(ilegiveis.TEXTO_IMPRESSO):
                achados[n].append(("sem texto", f"questões {de} a {ate}: os nomes das partes ficaram fora da figura"))
                continue
            if medir and apoio.get("imagens") and do_grupo and not apoio["conteudo"].startswith(ilegiveis.TEXTO_IMPRESSO) and _e_o_mesmo(apoio, folhas, (de, ate, a, b)) \
                    and folhas.maior_que(do_grupo, [medir(i) for i in apoio["imagens"]]):
                achados[n].append(("sem texto", f"questões {de} a {ate}: o desenho da prova é maior que a figura do texto"))
                continue
            if apoio and not apoio["conteudo"].startswith(ilegiveis.TEXTO_IMPRESSO) and folhas.valor_perdido_ao_lado(do_grupo, apoio["conteudo"]):
                achados[n].append(("sem texto", _AO_LADO))
                continue
            if desenho and not apoio.get("imagens") and not q["imagens"] and not com_recorte(q):
                achados[n].append(("sem texto", f"questões {de} a {ate}: o texto de apoio tem um desenho ou uma tabela"))
                continue
            if len(janelas) < 25:  # só o aviso, ou uma figura
                proprio = re.sub(r"[*_]", "", q["enunciado"])
                if any(aviso[:2] == (de, ate) and len(letras(proprio[aviso[3] :])[0]) > 60 for aviso in comandos(proprio)):  # o aviso e o caso estão no enunciado dela
                    continue
                if (q.get("texto") is None or _so_o_aviso(apoio.get("conteudo", "")) and not apoio.get("imagens")) and not q["imagens"] and not com_recorte(q):
                    achados[n].append(("sem texto", "a prova avisa: " + _trecho(texto[max(0, a - 70) : b + 30])))
                continue
            tenho = [j in tem.janelas for j in janelas]
            if (sum(tenho) < 0.7 * len(janelas) or sum(tenho[:300]) < 0.5 * len(tenho[:300])) and not apoio.get("imagens") and not (q["imagens"] and n == de) and not com_recorte(q):
                achados[n].append(("sem texto", f"questões {de} a {ate}: " + _trecho(texto[b:fim])))
    for q in questoes:
        apoio = textos.get(str(q.get("texto"))) or {}
        if apoio and not apoio.get("imagens") and not achados.get(q["numero"]) and _com_a_tabela_solta(apoio["conteudo"]):
            achados[q["numero"]].append(("sem texto", _TABELA_SOLTA))
    for q in questoes:  # e o texto de um grupo não passa para a questão de fora dele
        if q.get("texto") is None or faixas.get(q["numero"]):
            continue
        so_dela = _de_uma_so((textos.get(str(q["texto"])) or {}).get("conteudo", ""))
        if so_dela is not None and so_dela != q["numero"]:
            achados[q["numero"]].append(("texto de outra", f"o texto é só da questão {so_dela}"))
            continue
        faixa = textos_soltos._FAIXA.search(re.sub(r"[*_]", "", (textos.get(str(q["texto"])) or {}).get("conteudo", ""))[:250])
        if faixa and not int(faixa[1]) <= q["numero"] <= int(faixa[2]) and not textos_soltos.cita(q):
            achados[q["numero"]].append(("texto de outra", f"o texto é das questões {faixa[1]} a {faixa[2]}"))
    grupos_do_texto = defaultdict(list)  # texto -> [(de, até)] dos grupos a que a prova o dá
    for de, ate, _, _ in avisados:
        if (por_numero.get(de) or {}).get("texto") is not None:
            grupos_do_texto[por_numero[de]["texto"]].append((de, ate))
    for q in questoes:
        dele = grupos_do_texto.get(q.get("texto"))
        if dele and not faixas.get(q["numero"]) and q["numero"] > max(ate for _, ate in dele) and not achados.get(q["numero"]) and not textos_soltos.cita(q):
            achados[q["numero"]].append(("texto de outra", f"o texto é das questões {dele[0][0]} a {dele[0][1]}"))
    primeiras = {}
    for q in questoes:
        conteudo = re.sub(r"[*_]", "", (textos.get(str(q.get("texto"))) or {}).get("conteudo", ""))[:250]
        primeira = primeiras.setdefault(q.get("texto"), q)
        if primeira is q or q.get("texto") is None or faixas.get(q["numero"]) or achados.get(q["numero"]) or textos_soltos._FAIXA.search(conteudo) or textos_soltos.cita(q):
            continue
        if _PARA_UMA_SO.search(conteudo):
            achados[q["numero"]].append(("texto de outra", f"o texto é só da questão {primeira['numero']}"))
        elif q.get("secao") and primeira.get("secao") and _nu(q["secao"]) != _nu(primeira["secao"]):
            achados[q["numero"]].append(("texto de outra", f"o texto é da parte de {primeira['secao']}, onde está a questão {primeira['numero']}"))
    for q in questoes:  # "1 a 7", e a 11 copia uma frase dele "(5.º parágrafo)": vale também para ela
        if achados.get(q["numero"]) and _copia_um_trecho(q, (textos.get(str(q.get("texto"))) or {}).get("conteudo", "")):
            achados[q["numero"]] = [m for m in achados[q["numero"]] if m[0] != "texto de outra"]
    return achados


def _copia_um_trecho(q, conteudo):
    """O enunciado traz, em itálico, em negrito ou entre aspas, uma frase do texto?"""
    tem = letras(conteudo)[0]
    trechos = (next(filter(None, m.groups())) for m in textos_soltos._ENTRE_ASPAS.finditer(q["enunciado"]))
    juntos = letras(re.sub(r"\*\*|__", "", q["enunciado"]))[0] if textos_soltos._PARAGRAFO.search(q["enunciado"]) else ""
    return any(len(t := letras(trecho)[0]) >= 15 and t in tem for trecho in trechos) or any(juntos[k : k + 30] in tem for k in range(0, len(juntos) - 30, 10))


def _destaque(folhas, numero):
    """{letra: (cor, em negrito)} de cada alternativa impressa."""
    saida = {}
    for pagina, area in folhas.regioes(numero):
        for bloco in folhas.documento[pagina].get_text("dict", clip=area)["blocks"]:
            for linha in bloco.get("lines", []):
                escrito = "".join(t["text"] for t in linha["spans"]).strip()
                m = re.match(r"\(?([A-E])\)", escrito)
                if m:
                    # "(C))": o segundo parêntese, em branco sobre branco, é a marca que a FCC deixava na certa, e ninguém a vê.
                    t = [s for s in linha["spans"] if s["color"] != 0xFFFFFF or s["text"].strip() != ")"][-1]
                    saida.setdefault(m[1], (t["color"], "bold" in t["font"].lower()))
    return saida


def da_resposta(folhas, questoes, gabarito):
    """{número: ...} das questões com a alternativa certa pintada ou em negrito, quando isso acontece em várias da prova."""
    destacadas = {}
    for q in questoes:
        vistas = _destaque(folhas, q["numero"])
        vezes = Counter(vistas.values())
        sozinhas = [letra for letra, v in vistas.items() if vezes[v] == 1]
        if len(vistas) >= 4 and len(sozinhas) == 1 and len(vezes) == 2:
            destacadas[q["numero"]] = sozinhas[0]
    certas = [n for n, letra in destacadas.items() if gabarito.get(str(n)) == letra]
    if len(certas) < 3 or len(certas) < 0.6 * len(destacadas):
        return {}
    por_numero = {q["numero"]: q for q in questoes}
    return {n: [("resposta", f"a alternativa {destacadas[n]} está destacada")] for n in certas
            if com_recorte(por_numero[n]) or por_numero[n]["alternativas"]["ABCDE".index(destacadas[n])].startswith(("**", "__"))}  # fmt: skip


def do_recorte(q, folhas):
    """A imagem da questão impressa tem de mostrar tudo o que é dela, e nada de outra."""
    if not q.get("recorte") or not q.get("areas"):
        return []
    areas = [(p - 1, pymupdf.Rect(area)) for p, area in q["areas"]]
    if any(p >= len(folhas.documento) for p, _ in areas):  # o leitor partiu ao meio as folhas deitadas, e a conta das páginas é outra
        return [("recorte", "não dá para achar na prova a página do recorte")]
    letras_impressas = _letras(folhas, areas)
    if not set(letras_impressas) >= set("ABCDE"[: len(q["alternativas"])]):
        return [("recorte", f"só aparecem as alternativas {letras_impressas}" if letras_impressas else "não aparece alternativa nenhuma")]
    if folhas.prova.tem_outra(q["numero"], areas):
        return [("recorte", "o recorte pegou outra questão")]
    onde = folhas.numeros.get(q["numero"])
    if onde and areas and areas[0][0] == onde[0]:
        em_cima = [t for r, t in _linhas_dentro(folhas, *areas[0]) if r.y1 < onde[1].y0 + 2 and re.match(r"\W*[A-E]\s*\)", t)]
        if em_cima:
            return [("recorte", "começa no fim da questão anterior: " + _trecho(em_cima[0]))]
    if any(0.12 < (r & area).get_area() / r.get_area() < 0.88 for pagina, area in areas for r in folhas.fotos(pagina) if r.intersects(area)):
        return [("recorte", "cortou uma figura ao meio")]  # a tirinha da largura da página, que passa por baixo das duas colunas
    faltam, dela = [], _so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True)
    for pagina, area in areas:
        fim = max((a.y1 for p, a in dela if p == pagina and a.x0 < area.x1 and a.x1 > area.x0), default=None)
        for r, t in _linhas_dentro(folhas, pagina, area) if fim is not None else ():
            if fim - 2 < r.y0 < folhas.prova.util[pagina][1] - 12 and len(letras(t)[0]) >= 8 and not _LIXO.search(t) and not folhas.do_pe(t):
                return [("recorte", "passou do fim da questão: " + _trecho(t))]
    for pagina, area in dela:
        if any(n == pagina and a.x0 < r.x0 < a.x1 and r.y0 < a.y1 < r.y1 - 2 for r in folhas.desenhos(pagina) if area.contains(r) for n, a in areas):
            return [("recorte", "cortou um desenho ao meio")]  # o ícone da última alternativa
        for p in folhas.documento[pagina].get_text("words", clip=area):
            if re.search(r"\w", p[4]) and area.y1 >= p[3] - 1 and any(n == pagina and a.x0 < p[0] < a.x1 and p[1] < a.y1 < p[3] - 0.3 * (p[3] - p[1]) for n, a in areas):
                return [("recorte", f"cortou ao meio: {_trecho(p[4])}")]  # o "3" de "2/3", na última linha da folha
            meio = pymupdf.Point((p[0] + p[2]) / 2, (p[1] + p[3]) / 2)
            if re.search(r"\w", p[4]) and not any(n == pagina and a.contains(meio) for n, a in areas):
                faltam.append(p[4])
    if any(_cortado_no_pe(folhas.documento[pagina], area, area.y1) or _linhas_no_pe(folhas, pagina, area, area.y1) for pagina, area in areas):
        return [("recorte", "cortou o pé dela")]
    return [("recorte", "ficou de fora: " + _trecho(" ".join(faltam)))] if len(letras(" ".join(faltam))[0]) >= 12 else []


# Tudo junto


SO_IMAGEM = "a prova é só imagem"
LETRAS_SEM_CODIGO = "o PDF não diz que letras são as dela: aparecem na página, mas o programa não consegue lê-las"


def _por_que_nada(lida, documento, problemas):
    """O motivo de uma prova que não deu nenhuma questão, ou que ficou sem gabarito."""
    if len(lida["questoes"]) < 5:
        texto = "".join(p.get_text() for p in documento)
        legivel = len(re.findall(r"(?<![^\W\d_])(?:de|que|para|com|uma|não|são|dos|das|em)(?![^\W\d_])", texto))
        if len(re.findall(r"[\x01-\x08\x0e-\x1f]", texto)) > 0.1 * len(texto):
            return [LETRAS_SEM_CODIGO]
        return [SO_IMAGEM] if legivel < 8 * len(documento) else ["não tem questões de múltipla escolha: é prova escrita, prática ou de redação"]
    if not lida.get("gabarito") and lida.get("sem_gabarito"):
        return [f"sem gabarito: {lida['sem_gabarito']}"]
    return problemas


def conferir(lida, documento, banca, contar=None, medir=None):
    """{"prova": [motivos para a prova toda ficar], "questoes": {número: {"cor", "motivos": [[tipo, detalhe]]}}}.

    `lida`: bancas.abrir(...); `documento`: o PDF dela, aberto; `contar`: hifens.do_banco(con), quantas vezes o banco tem cada palavra;
    `medir(nome)`: a largura e a altura de uma figura guardada, em pontos."""
    aceitas, problemas = bancas.conferir(lida)
    if not aceitas:
        return {"prova": _por_que_nada(lida, documento, problemas), "questoes": {}}
    textos, saida = lida.get("textos") or {}, defaultdict(list)
    folhas = Folhas(documento, banca, [q["numero"] for q in lida["questoes"]])
    prova_toda = Impresso(*(p.get_text() for p in documento))
    quantas = Counter(len(q["alternativas"]) for q in aceitas).most_common(1)[0][0]
    partes = {q["numero"]: [q["enunciado"], *q["alternativas"], (textos.get(str(q.get("texto"))) or {}).get("conteudo", "")] for q in aceitas}
    frequencia = frequencia_de([t for ts in partes.values() for t in ts], contar) if contar else None
    por_numero = {q["numero"]: q for q in lida["questoes"]}
    for q in aceitas:
        n, apoio = q["numero"], (textos.get(str(q.get("texto"))) or {}).get("conteudo", "")
        saida[n] += do_texto_com_o_pdf(q, folhas, prova_toda, lambda n=n: Impresso("\n".join(l[3] for l in _linhas_antes(folhas, n, por_numero))), apoio) + das_alternativas(q, quantas, folhas) + dos_sinais(q, apoio) + dos_simbolos(q, folhas) + das_figuras(q, textos, folhas, por_numero, medir) + das_lacunas(q, textos) + das_lacunas_que_faltam(q, folhas) + dos_destaques(q, textos) + do_apoio(q, textos)
        saida[n] += dos_expoentes(q, folhas) + das_fracoes(q, folhas) + das_letras_desenhadas(q, folhas) + dos_nomes_soltos(q, folhas) + dos_tracos_de_cima(q, folhas) + dos_numeros(q, textos, folhas) + dos_sublinhados(q, folhas) + do_recorte(q, folhas)
        if frequencia is not None:
            saida[n] += das_palavras(partes[n], frequencia, folhas)
            saida[n] += [("palavra", f"“{errada}”, e não “{certa}”") for errada, certa in das_coladas(folhas, q, apoio, contar).items()]
            saida[n] += [("palavra", f"“{_trecho(antes)}”: o hífen do fim da linha ficou") for antes in partes[n] if not any(m[0] == "palavra" for m in saida[n]) and sem_o_espaco_da_quebra(antes, folhas, contar) != antes]
        saida[n] += do_codigo_da_prova(partes[n], folhas)
        if not com_recorte(q):
            saida[n] += das_colunas_misturadas(q, apoio, folhas)
    for conjunto in (da_cobertura(folhas, lida["questoes"], textos), das_engolidas(textos), do_fim(folhas, aceitas), dos_grupos(folhas, aceitas, textos, medir),
                     da_resposta(folhas, aceitas, lida["gabarito"]["respostas"])):  # fmt: skip
        for n, achados in conjunto.items():
            if n in saida:
                saida[n] += achados
    entram = {q["numero"] for q in aceitas}
    for n in sorted({int(k) for k in lida["gabarito"]["respostas"]} | {q["numero"] for q in lida["questoes"]}):
        if n not in entram:
            motivo = next((p.split(": ", 1)[1] for p in problemas if p.startswith(f"questão {n}:")), "")
            saida[n] = [("nao lida", motivo)]
    questoes = {}
    for q in sorted({**{n: None for n in saida}, **{q["numero"]: q for q in aceitas}}.items()):
        motivos = [list(m) for m in dict.fromkeys(saida[q[0]])]
        amarela = q[1] is not None and com_recorte(q[1])
        questoes[q[0]] = {"cor": VERMELHA if motivos else AMARELA if amarela else VERDE, "motivos": motivos}
    da_prova = []
    if frequencia is not None and (estranhas := _estranhas(partes, frequencia)) > 0.12:
        da_prova.append(f"{estranhas:.0%} das palavras não existem: as letras do PDF estão trocadas")
    vermelhas = sum(q["cor"] == VERMELHA for q in questoes.values())
    if vermelhas > PERDIDA * len(questoes):
        da_prova.append(f"{vermelhas} de {len(questoes)} questões com defeito: a leitura se perdeu")
    return {"prova": da_prova, "questoes": questoes}


def do_codigo_da_prova(textos, folhas):
    """"TJSP/AssistenteSocial", do pé da página, que entrou na questão."""
    linhas = [l.strip(" *_") for t in textos for l in (t or "").split("\n") if "/" in l]
    return [("sobra", f"“{_trecho(l)}” é o código da prova, do pé da página") for l in linhas if (m := pdf.CODIGO_DA_PROVA.fullmatch(l)) and m[1] in folhas.codigos()]


def _tirar_o_codigo_da_prova(crua, folhas):
    """A linha que é só o código, e o que veio no fim do texto junto do número da página ("abertura da sucessão. 7 CMG/Procurador")."""
    if not folhas.codigos():
        return 0
    no_fim = re.compile(r"\s+\d{1,2}\s+(?:" + "|".join(map(re.escape, sorted(folhas.codigos()))) + r")\S*\s*$")
    mudaram = 0
    for onde, chave in [(q, "enunciado") for q in crua["questoes"]] + [(q["alternativas"], n) for q in crua["questoes"] for n in range(len(q["alternativas"]))]:
        antes = onde[chave] or ""
        linhas = [l for l in antes.split("\n") if not ((m := pdf.CODIGO_DA_PROVA.fullmatch(l.strip(" *_"))) and m[1] in folhas.codigos())]
        novo = no_fim.sub("", "\n".join(linhas))
        if novo != antes and novo.strip():
            onde[chave], mudaram = novo, mudaram + 1
    return mudaram


_NOME_DO_ARQUIVO = re.compile(r"(?:(?<=\s)|^)\d{2,3}[_-][\w-]+\.(?:indd|qxd|pmd)\b(?:\s+\d{1,3}(?=\s*$))?")  # "031_Procurador.indd", do pé da folha
# "iniciadas em / 2015. Esse indicador": a linha começa com o número, e não é um item novo.
_NUMERO_DA_FRASE = re.compile(r"(\b(?:em|de|até|para|desde|entre))[ \t]*\n(?=\d{1,4}[.,;)][ \n])|(\b(?:e|a|anos?|por|com)|[^\W\d_]\*?,)[ \t]*\n(?=\d{3,4}[.,;)][ \n])")

_DADO_NA_FRASE = re.compile(r"(?<=[^\s*]) +(?=\*\*(?:Dados?|Obs\.?)(?:\*\*)? ?:)")  # "igual a **Dado:** 1 kgf = 10 N": na prova, é outra linha
_MENOS_DO_EXPOENTE = re.compile(r"(?<=[\w)])(?<![^\W\d_]{4})(?:\*\*[–−-]\*\*|[–−])(?=[⁰¹²³⁴⁵⁶⁷⁸⁹])")  # "10**–**⁶": o sinal também é do expoente


_TITULO_COLADO = re.compile(r"\A((?:Leia [^\n]*\n)?([*_]{1,3})[^*\n]{12,160}[^\s*.!?,;:]\2) (?=[A-ZÀ-Ú“\"])")  # "*A mão da limpeza* O branco inventou": o título é outra linha


_TITULO_NO_ENUNCIADO = re.compile(r"\A([^\n]*(?:a seguir|abaixo)[^\n]{0,30}[.:]\n([*_]{1,3})[^*\n]{25,160}[^\s*.!?,;:]\2) (?=[A-ZÀ-Ú“\"])")
_NO_MEIO_DA_FRASE = re.compile(r"(?<![^\n])([^\n]{40,}[a-zà-ÿ,][*_]{0,3})\n(?=[*_]{0,3}[a-zà-ÿ]{2}[^\n]{50,})")  # "(a vila) mostra / que 40% dos sinos"
_DOIS_ESPACOS = re.compile(r"(?<=[^\W\d_])(-?[*_]{0,3}[,;]?[*_]{0,3}) {2,}(?=[*_]{0,3}[^\W\d_])")  # "e  os processos"
_PONTO_SOLTO = re.compile(r"\A([*_]{0,3})\.\s+(?=[*_]{0,3}[A-ZÀ-Ú])")  # "19. Movimento político": o ponto era do número
_PARENTESE_SOLTO = re.compile(r"\s+\(\s*\Z")
_SO_REPETIDA = re.compile(r"\A([^\W\d_]{4,})(?: \1){2,}\n(?=\S)")  # "maIor maIor maIor", as etiquetas de um desenho
_GLOSSARIO = re.compile(r"(\((?=[^()]*\d{4})[^()]{10,250}(?:Adaptad[oa]|\d{4})\.?\)) (?=[*_]{0,3}(?:\d{1,2}\W{1,3})?[^\W\d_]{3,}[*_]{0,3} ?[=:–])")  # "(...Adaptado) azeitar = temperar"
_HIFEN_REPETIDO = re.compile(r"(?<=[^\W\d_])([*_]{0,3})- ([*_]{0,3})-(?=[*_]{0,3}[^\W\d_])")  # "apresentava- -**se**"


def _arrumar_as_linhas(crua):
    """Tira o nome do arquivo que veio do pé da folha, junta a linha que começa com o número da frase de cima, separa a do "Dado:" e
    põe o sinal de menos no expoente."""
    mudaram = 0
    for dono, campo in [(q, "enunciado") for q in crua["questoes"]] + [(q["alternativas"], k) for q in crua["questoes"] for k in range(len(q["alternativas"]))] + [(t, "conteudo") for t in crua["textos"].values()]:
        antes = dono[campo] or ""
        novo = _NOME_DO_ARQUIVO.sub("", antes).strip() if _NOME_DO_ARQUIVO.search(antes) else antes
        novo = _HIFEN_REPETIDO.sub(r"\1-\2", _MENOS_DO_EXPOENTE.sub("⁻", sem_invisiveis(novo)))
        novo = _DADO_NA_FRASE.sub("\n", _NUMERO_DA_FRASE.sub(lambda m: m[0].rstrip() + " ", novo))
        novo = _DOIS_ESPACOS.sub(r"\1 ", _NO_MEIO_DA_FRASE.sub(r"\1 ", novo))
        novo = _GLOSSARIO.sub(r"\1\n", novo) if campo == "conteudo" else _PARENTESE_SOLTO.sub("", _SO_REPETIDA.sub("", _PONTO_SOLTO.sub(r"\1", novo)))
        if campo in ("conteudo", "enunciado"):
            novo = (_TITULO_COLADO if campo == "conteudo" else _TITULO_NO_ENUNCIADO).sub(r"\1\n", novo)
        if novo != antes and novo:
            dono[campo], mudaram = novo, mudaram + 1
    return mudaram


def _sinais(folha, mais=0):
    """[(a linha, as letras dela)] da página, com o lugar de cada letra."""
    linhas = [l for b in folha.get_text("rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT | mais)["blocks"] for l in b.get("lines", [])]
    return [(l, [c | {"size": s["size"]} for s in l["spans"] if s["size"] > 6 for c in s["chars"]]) for l in linhas]


_UNIDADE = re.compile(r"[mdcµun]?L|pH|[kM]?Hz|[mk]?Eq|dB|[mkM]?[WVA]|kWh|[kM]?Pa|[mk]?Osm")


def _so_a_letra_e_maiuscula(documento):
    """{(palavra de antes, palavra, palavra de depois): como é na página}, com "|" entre as duas formas de uma vizinha; antes da primeira
    palavra da questão ou da alternativa vem "". O PDF às vezes guarda "sus" como o texto a copiar e desenha "SUS": lida sem esse texto a
    copiar, a página diz a letra que foi desenhada."""
    palavras = []  # [a palavra, a certa ou None, se abre uma questão ou alternativa, a linha]
    n = 0
    for folha in documento:
        desenhadas = {(round(c["origin"][0], 1), round(c["origin"][1], 1)): c["c"] for _, sinais in _sinais(folha, pymupdf.TEXT_IGNORE_ACTUALTEXT) for c in sinais}
        for _, sinais in _sinais(folha):
            n, texto = n + 1, "".join(c["c"] for c in sinais)
            if len(texto) != len(sinais):  # uma letra dupla
                continue
            na_folha = [desenhadas.get((round(c["origin"][0], 1), round(c["origin"][1], 1)), "") for c in sinais]
            maior = max((c["size"] for c in sinais), default=0)  # a letra miúda no meio das grandes é de um título em versalete
            na_folha = "".join(outra if c["c"].islower() and outra == c["c"].upper() and c["size"] > 0.8 * maior else c["c"] for c, outra in zip(sinais, na_folha))
            abre = re.match(r"\s*(?:\([A-E]\)|\d{1,3}\s*\.\s)", texto)
            for m in re.finditer(r"[^\W\d_]{2,}", texto):  # "aPoNta Nova foNte": um título em versalete, com umas letras com nome de maiúscula e outras, não
                certa = na_folha[m.start() : m.end()]
                if certa[1:] != m[0][1:] and sum(map(str.isupper, certa)) <= len(certa) / 2 and not _UNIDADE.fullmatch(certa):
                    na_folha = texto
            for m in re.finditer(r"[^\W\d_]+", texto):
                if abre and m.start() < abre.end():
                    continue
                certa = na_folha[m.start() : m.end()]
                if certa[1:] != m[0][1:] and not _UNIDADE.fullmatch(certa):  # "GARFIElD": uma letra em versalete ficou com o nome da minúscula
                    certa = certa.upper()
                palavras.append((m[0], certa if certa != m[0] else None, bool(abre), n))
                abre = None

    def vizinha(k, outra):
        """Como a palavra `outra` pode estar no texto da `k`: a vizinha talvez já tenha sido trocada."""
        if not 0 <= outra < len(palavras) or palavras[max(k, outra)][2]:
            return ""
        return "|".join(dict.fromkeys(filter(None, palavras[outra][:2])))

    def em_maiusculas(k, linha):
        return 0 <= k < len(palavras) and palavras[k][3] == linha and len(palavras[k][1] or "") > 1 and palavras[k][1].isupper()

    def formas(trio):
        """As formas em que o trio pode estar no texto: ("Lei", "Orgânica", "do|DO") são duas."""
        return {(a, trio[1], b) for a in trio[0].split("|") for b in trio[2].split("|")}

    for k, p in enumerate(palavras):  # "NOVA", entre "APONTA" e "FONTE": só a primeira letra tinha nome de maiúscula
        if p[1] and len(p[1]) > 1 and p[1][1:].islower() and (em_maiusculas(k - 1, p[3]) or em_maiusculas(k + 1, p[3])):
            palavras[k] = (p[0], p[1].upper(), *p[2:])
    def as_primeiras(k):
        return tuple(p[0] for p in palavras[k : k + 6] if p[3] == palavras[k][3])

    como_estao = {f for k, p in enumerate(palavras) if not p[1] for f in formas((vizinha(k, k - 1), p[0], vizinha(k, k + 1)))}
    abrem_assim = {as_primeiras(k) for k, p in enumerate(palavras) if p[2] and not p[1]}
    achadas = {}
    for k, (palavra, certa, _, linha) in enumerate(palavras):
        titulo = em_maiusculas(k, linha) and (em_maiusculas(k - 1, linha) or em_maiusculas(k + 1, linha))  # "TRIBUNAL DE JUSTIÇA DO ESTADO": inteiro em maiúsculas, não é de questão
        trio = (vizinha(k, k - 1), palavra, vizinha(k, k + 1))
        soletrada = len(palavra) == 1 and all(re.fullmatch(r"\w(?:\|\w)?", v) for v in (trio[0], trio[2]))  # "R A S C U N H O"
        if certa and not titulo and not soletrada and not formas(trio) & como_estao:  # o que a página também escreve com minúscula fica como está
            achadas[trio] = certa
        elif certa and palavras[k][2] and len(as_primeiras(k)) > 3 and as_primeiras(k) not in abrem_assim:
            # "(D) O prazo máximo entre a", e noutra questão "(A) o prazo": as palavras seguintes dizem qual das duas é
            achadas["", palavra, r"[\W\d_]+".join(f"(?:{vizinha(k + i - 1, k + i)})" for i in range(1, len(as_primeiras(k))))] = certa
    return achadas


def _por_as_maiusculas(crua, documento):
    """Devolve às questões e aos textos as maiúsculas que a página mostra e o PDF guarda como minúsculas. Troca a palavra só entre as mesmas
    vizinhas que ela tem na linha."""
    mudaram = 0
    for (antes, palavra, depois), certa in _so_a_letra_e_maiuscula(documento).items():
        inicio = rf"(?<![^\W\d_])((?:{antes})[\W\d_]+)" if antes else r"(\A[\W\d_]*)"
        acha = re.compile(inicio + palavra + (rf"(?=[\W\d_]+(?:{depois})(?![^\W\d_])|[\W\d_]*\Z)" if depois else r"(?=[\W\d_]*\Z)"))
        por = lambda m: m[1] + certa  # noqa: B023, E731
        for q in crua["questoes"]:
            novas = [acha.sub(por, t) for t in (q["enunciado"], *q["alternativas"])]
            if novas != [q["enunciado"], *q["alternativas"]]:
                (q["enunciado"], *q["alternativas"]), mudaram = novas, mudaram + 1
        for t in crua["textos"].values():
            nova = acha.sub(por, t["conteudo"])
            mudaram, t["conteudo"] = mudaram + (nova != t["conteudo"]), nova
    return mudaram


_MAIUSCULA_NO_MEIO = re.compile(r"(?<![\w@/.#-])([^\W\d_]*[a-zà-ÿ]{3,})([A-ZÀ-Ý][a-zà-ÿ]{3,})(?![\w@/])")


def _separar_na_quebra(crua, folhas, contar):
    """"DiretrizBraspen": a linha acabava em "Diretriz" (com um hífen invisível), e a de baixo começava com "Braspen"."""
    linhas, mudaram = None, 0

    def certa(m):
        nonlocal linhas, mudaram
        if contar([m[0].lower()]).get(m[0].lower()):
            return m[0]
        if linhas is None:
            linhas = [re.sub(r"\xad", "", l[3]).strip() for l in folhas.em_ordem()]
        if any(m[0] in l for l in linhas) or not any(re.search(rf"(?<!\w){m[1]}$", a) and re.match(rf"\W*{m[2]}(?!\w)", b) for a, b in zip(linhas, linhas[1:])):
            return m[0]
        mudaram += 1
        return f"{m[1]} {m[2]}"

    for q in crua["questoes"]:
        q["enunciado"], q["alternativas"] = _MAIUSCULA_NO_MEIO.sub(certa, q["enunciado"]), [_MAIUSCULA_NO_MEIO.sub(certa, a) for a in q["alternativas"]]
    for t in crua["textos"].values():
        t["conteudo"] = _MAIUSCULA_NO_MEIO.sub(certa, t["conteudo"])
    return mudaram


def _estranhas(partes, frequencia):
    palavras = {_nome(m[0]) for ts in partes.values() for t in ts for m in _PALAVRA.finditer(t) if len(m[0]) >= 4 and m[0] == m[0].lower()}
    return sum(not frequencia.get(p) for p in palavras) / max(1, len(palavras))


# As respostas entre provas


def _da_questao(q):
    """(a questão, em qualquer ordem das alternativas; as letras de cada alternativa), ou None quando as letras não bastam."""
    alternativas = [re.sub(r"\W+", "", _nome(_sem_figuras(a))) for a in q["alternativas"]]
    enunciado = re.sub(r"\W+", "", _nome(_sem_figuras(q["enunciado"])))
    if com_recorte(q) or any(q["imagens_alternativas"].values()) or len(set(alternativas)) < len(alternativas) or len(enunciado) + sum(map(len, alternativas)) < 100:
        return None
    return "|".join([enunciado, *sorted(alternativas)]), alternativas


def respostas_diferentes(lidas):
    """{externa: {número: (a letra daqui, a letra da outra, a outra prova)}}: a mesma questão com outra resposta em outra prova.
    `lidas`: [(externa, questões aceitas, com "resposta")]. As anuladas não contam: a outra prova pode não ter tido recurso."""
    vistas = defaultdict(list)
    for externa, questoes in lidas:
        for q in questoes:
            marca = _da_questao(q) if q["resposta"] else None
            if marca:
                vistas[marca[0]].append((externa, q["numero"], q["resposta"], marca[1]["ABCDE".index(q["resposta"])], marca[1]))
    saida, iguais = defaultdict(dict), Counter()
    for grupo in vistas.values():
        certas = Counter(certa for *_, certa, _ in grupo)
        for externa, numero, letra, certa, alternativas in grupo:
            outras = [o for o in grupo if o[0] != externa]
            if not outras:
                continue
            iguais[externa] += any(o[3] == certa for o in outras)
            if all(o[3] != certa for o in outras) or certas[certa] * 2 < sum(certas.values()):
                outra = next(o for o in outras if o[3] != certa)
                saida[externa][numero] = (letra, "ABCDE"[alternativas.index(outra[3])], outra[0])
    return dict(saida), iguais


# A banca inteira

ARQUIVO = "conferencia.json"
DE_FORA = "de-fora.json"  # {prova: motivo} dos lotes que ficaram de fora
VOLTAS = 2  # um conserto às vezes mostra outro defeito
SO_CONFERIDAS = {"fcc", "vunesp"}  # destas, a prova que não passou por aqui não entra no programa
_da_vez = {}  # o que cada processo guarda: a conexão com o banco, para contar as palavras


def _contador(dados):
    if dados and _da_vez.get("dados") != dados:
        con = sqlite3.connect(f"file:{dados}?mode=ro", uri=True)
        contar = hifens.do_banco(con)
        _da_vez.update(dados=dados, contar=contar if contar(["de"])["de"] >= COMUM else None)  # um banco vazio não conhece palavra nenhuma
    return _da_vez.get("contar") if dados else None


# O que a imagem da prova impressa conserta: sempre, ou só quando há um desenho (ou uma tabela) na questão.
_DE_LER = {"expoente", "fracao", "formula", "ilegivel", "sem figura", "lacuna", "destaque"}
_DE_DESENHO = {"sobra", "corte", "ordem", "alternativas", "seguinte", "recorte"}


def _trocar_palavras(crua, achado, folhas, contar):
    """As palavras partidas ou coladas, escritas direito em toda a prova. Devolve em quantas questões e textos."""
    erradas, mudaram = {}, 0
    for q in crua["questoes"]:
        if any(m[0] == "palavra" for m in achado["questoes"].get(q["numero"], {"motivos": ()})["motivos"]):
            apoio = (crua["textos"].get(str(q.get("texto"))) or {}).get("conteudo", "")
            partes = [q["enunciado"], *q["alternativas"], apoio]
            erradas |= palavras_erradas(partes, frequencia_de(partes, contar), folhas) | das_coladas(folhas, q, apoio, contar)
    if not erradas:
        return 0
    padrao = re.compile(r"(?<![^\W_])(?:" + "|".join(re.escape(e).replace("\\-\\\n", r"-[*_]{0,3}\n[*_]{0,3}") for e in sorted(erradas, key=len, reverse=True)) + r")(?![^\W_])")
    for dono, campo in [(q, "enunciado") for q in crua["questoes"]] + [(q["alternativas"], k) for q in crua["questoes"] for k in range(len(q["alternativas"]))] + [(t, "conteudo") for t in crua["textos"].values()]:
        novo = padrao.sub(lambda m: erradas.get(m[0]) or erradas[re.sub(r"-[*_]{0,3}\n[*_]{0,3}", "-\n", m[0])], dono[campo])
        mudaram, dono[campo] = mudaram + (novo != dono[campo]), novo
    return mudaram


def _tirar_os_espacos_da_quebra(crua, folhas, contar):
    mudaram = 0
    for dono, campo in [(q, "enunciado") for q in crua["questoes"]] + [(q["alternativas"], k) for q in crua["questoes"] for k in range(len(q["alternativas"]))] + [(t, "conteudo") for t in crua["textos"].values()]:
        novo = sem_o_espaco_da_quebra(dono[campo], folhas, contar)
        mudaram, dono[campo] = mudaram + (novo != dono[campo]), novo
    return mudaram


_PONTO_NO_ITALICO = re.compile(r"(?<=\w)\*([.,:;]\s+)([^*\n]+?)\*(?!\w)")  # "(Rubem Braga*. Para gostar de ler*."


def sem_asterisco_solto(texto, impressa, prova):
    """O texto sem os asteriscos que a tela mostraria e a prova não tem. O que ela imprime fica: a chamada de nota ("solilóquio*"), a conta
    ("C5*0,5") e a pergunta sobre o próprio asterisco. `impressa`: a questão na página (ou None, num texto de apoio); `prova`: a prova toda.
    As duas como `_com_estrelas` as deixa."""
    if "*" not in (texto or ""):
        return texto
    linhas, mudou = [marcas.arrumar(l) for l in texto.split("\n")], False
    if impressa is not None and impressa.count("*") >= sum(len(marcas.soltas(l)) for l in linhas):
        return texto
    for k, linha in enumerate(linhas):
        soltas, fora = marcas.soltas(linha), []
        for comeco, fim in soltas:
            antes, depois = (_com_estrelas(t).replace("*", "") for t in ("\n".join(linhas[:k])[-40:] + linha[:comeco], linha[fim:]))
            if not (antes and f"{antes[-8:]}*" in prova or len(depois) >= 3 and f"*{depois[:8]}" in prova):
                fora.append((comeco, fim))
        if fora and fora == soltas and not marcas.soltas(nova := _PONTO_NO_ITALICO.sub(r"\1*\2*", linha)):
            linha, fora, mudou = nova, [], True
        for comeco, fim in reversed(fora):
            linha, mudou = linha[:comeco] + linha[fim:], True
        linhas[k] = linha
    return "\n".join(linhas).strip() if mudou else texto


def _com_estrelas(texto):
    return re.sub(r"[^\w*]|_", "", _nome(texto))


_CHAMADA_DA_NOTA = re.compile(r"(?<![*\w])\*(?![*\s)])([^*\n]{2,}[^*\s])\*\*(?![*\w])")


def _com_a_chamada_da_nota(texto):
    """"*pet shops**": um asterisco fecha o itálico, e o outro está impresso e chama a nota do pé. Vira um "∗", que não é marca nenhuma."""
    return "\n".join(_CHAMADA_DA_NOTA.sub(r"*\1*∗", l) if l.count("*") % 2 else l for l in texto.split("\n"))


def _dos_lados(texto, m):
    return "".join(re.findall(r"[^\W_]", texto[max(0, m.start() - 40) : m.start()]))[-7:], "".join(re.findall(r"[^\W_]", texto[m.end() : m.end() + 40]))[:7]


def com_os_asteriscos_impressos(texto, impresso):
    """"No passado* Freud sentenciou* não pode": os asteriscos estão na prova, e não são a marca do itálico. O impresso é achado pelas
    letras dos dois lados dele, e vira "∗"; os que sobram ali são mesmo a marca."""
    if "*" not in texto or "*" not in impresso:
        return texto
    na_prova = [(*_dos_lados(impresso, m), len(m[0])) for m in re.finditer(r"\*+", impresso)]

    def no_impresso(m):
        """Quantos asteriscos a prova tem ali. A alternativa começa sem o "(A)" que está na prova."""
        a, d = _dos_lados(texto, m)
        if not (a and d) and texto.count("*") % 2 == 0:  # "sem *whatsapp*," no fim: a marca está inteira, e a estrela é do título lá em cima
            return 0
        return next((n for x, y, n in na_prova if (x.endswith(a) or a.endswith(x)) and (y.startswith(d) or d.startswith(y)) and min(len(a), len(x)) + min(len(d), len(y)) >= 5), 0)

    def certo(m):
        quantos = no_impresso(m)
        if not quantos or quantos > len(m[0]):
            return m[0]
        antes = m.start() == 0 or not re.match(r"[\w.,;:!?)”\"]", texto[m.start() - 1])
        do_lado = m.end() < len(texto) and not texto[m.end()].isspace()
        estrelas, italico = "∗" * quantos, "*" * (len(m[0]) - quantos)
        return estrelas + italico if antes and do_lado else italico + estrelas

    linhas = texto.split("\n")
    comeco = 0
    for k, linha in enumerate(linhas):
        achados = [m for m in re.finditer(r"\*+", texto) if comeco <= m.start() < comeco + len(linha)]
        impressos = sum(n for m in achados if (n := no_impresso(m)) <= len(m[0]))
        if impressos and impressos != sum(fim - ini for ini, fim in marcas.soltas(marcas.arrumar(linha))):  # algum deles viraria itálico na tela
            novo, ate = "", comeco
            for m in achados:
                novo, ate = novo + texto[ate : m.start()] + certo(m), m.end()
            linhas[k] = novo + texto[ate : comeco + len(linha)]
        comeco += len(linha) + 1
    return "\n".join(linhas)


def _tirar_os_asteriscos(crua, folhas):
    """Os asteriscos soltos da prova inteira. Devolve quantos textos mudaram."""
    prova, mudaram = _com_estrelas("\n".join(p.get_text() for p in folhas.documento)), 0
    for q in crua["questoes"]:
        impressa = _com_estrelas(folhas.texto(q["numero"])) if any("*" in t for t in [q["enunciado"], *q["alternativas"]]) else ""
        for dono, campo in [(q, "enunciado"), *((q["alternativas"], k) for k in range(len(q["alternativas"])))]:
            novo = sem_asterisco_solto(_com_a_chamada_da_nota(com_os_asteriscos_impressos(dono[campo], impressa)), impressa, prova)
            mudaram, dono[campo] = mudaram + (novo != dono[campo]), novo
    for t in crua["textos"].values():
        novo = sem_asterisco_solto(_com_a_chamada_da_nota(com_os_asteriscos_impressos(t["conteudo"], prova)), None, prova)
        mudaram, t["conteudo"] = mudaram + (novo != t["conteudo"]), novo
    return mudaram


def _tirar_o_sublinhado(crua, achado):
    """A linha de uma tabela, ou a que separa as questões, não é sublinhado: saem as marcas."""
    mudaram = 0
    for q in crua["questoes"]:
        for tipo, detalhe in achado["questoes"].get(q["numero"], {"motivos": ()})["motivos"]:
            if tipo != "sublinhado":
                continue
            comeco = re.escape(detalhe.rstrip("…")[:40])
            novo = re.sub(rf"__({comeco}[^_\n]*?)__", r"\1", q["enunciado"])
            mudaram += novo != q["enunciado"]
            q["enunciado"] = novo
            for k, a in enumerate(q["alternativas"]):
                q["alternativas"][k] = re.sub(rf"__({comeco}[^_\n]*?)__", r"\1", a)
                mudaram += q["alternativas"][k] != a
    return mudaram


def _por_o_texto_do_grupo(crua, achado, folhas, guardar, contar):
    """O que a prova dá para um grupo de questões e a leitura perdeu, lido de novo da página. Devolve quantas questões ganharam."""
    mudaram, prontos = 0, {}
    for q in crua["questoes"]:
        apoio = crua["textos"].get(str(q.get("texto")))
        sem_leitura = apoio is not None and (_DA_LEITURA.search(apoio["conteudo"]) or _SEM_LEITURA.search(apoio["conteudo"]))
        if not sem_leitura and not any(m[0] == "sem texto" for m in achado["questoes"].get(q["numero"], {"motivos": ()})["motivos"]):
            continue
        faixas = [c for c in _avisados(folhas)[0] if c[0] <= q["numero"] <= c[1]]
        if q["numero"] in achado["questoes"] and ["sem texto", _TABELA_SOLTA] in achado["questoes"][q["numero"]]["motivos"]:
            faixas, sem_leitura = [c for c in faixas if folhas.numeros_em_colunas(_areas_do_grupo(folhas, c, apoio["conteudo"])[0])], True
        elif q["numero"] in achado["questoes"] and ["sem texto", _AO_LADO] in achado["questoes"][q["numero"]]["motivos"]:
            sem_leitura = True
        faixa = min(faixas, key=lambda c: c[1] - c[0], default=None)
        if faixa is None:
            continue
        if faixa not in prontos:
            prontos[faixa] = _impresso_do_grupo(folhas, faixa, guardar, contar, sem_leitura, (apoio or {}).get("conteudo", ""))
        conteudo, imagens = prontos[faixa]
        if not imagens and _JA_DADOS.search(conteudo):
            conteudo, imagens = _os_dois_textos_de_cima(crua, faixa[0])
        if not conteudo and not imagens or apoio is not None and not imagens and _so_o_aviso(conteudo):
            continue
        if q.get("texto") is None or _so_o_aviso(apoio["conteudo"]) and not apoio.get("imagens"):
            nome = f"grupo {faixa[0]}"
            crua["textos"][nome] = {"conteudo": conteudo, "imagens": imagens}
            q["texto"] = nome
        elif imagens and sem_leitura or imagens and _e_o_mesmo(crua["textos"].get(str(q["texto"])), folhas, faixa):
            nome = f"grupo {faixa[0]}"
            crua["textos"][nome] = {"conteudo": conteudo, "imagens": imagens}
            q["texto"] = nome
        elif imagens and not q["imagens"] and sum(c[0] <= q["numero"] <= c[1] for c in _avisados(folhas)[0]) > 1:  # "comum à charge e ao texto": ela é dos dois
            q["enunciado"], q["imagens"] = "\n".join([*(f"[figura {k}]" for k in range(1, len(imagens) + 1)), q["enunciado"]]), list(imagens)
        elif not imagens and (_dentro(apoio, conteudo) or _mesmas_palavras(apoio, conteudo)):  # "Leia os textos I, II e III", e ela só tem o III: o grupo inteiro, como está na prova
            if (faixa, "imagem") not in prontos:
                prontos[faixa, "imagem"] = _impresso_do_grupo(folhas, faixa, guardar, contar, True)
            nome = f"grupo {faixa[0]}"
            crua["textos"][nome] = dict(zip(("conteudo", "imagens"), prontos[faixa, "imagem"]))
            q["texto"] = nome
        elif not imagens and len(conteudo) < 1500:
            q["enunciado"] = f"{conteudo}\n{q['enunciado']}"
        else:
            continue
        mudaram += 1
        _sem_a_figura_do_grupo(q, crua["textos"].get(str(q["texto"])), folhas)
    return mudaram


_JA_DADOS = re.compile(r"\b(?:dois\s+textos|ambos\s+os\s+textos|textos)\b[^.]{0,20}\b(?:j[áa]\s+apresentados|anteriores)\b", re.I)


def _os_dois_textos_de_cima(crua, numero):
    """"Considere os dois textos, já apresentados, para responder às questões 6 e 7": são os dois últimos dados às questões de cima."""
    nomes = list(dict.fromkeys(str(q["texto"]) for q in crua["questoes"] if q["numero"] < numero and q.get("texto") is not None))[-2:]
    textos = [crua["textos"][n] for n in nomes if n in crua["textos"]]
    if len(textos) < 2 or any(t.get("imagens") or len(t["conteudo"]) < 200 for t in textos):
        return "", []
    return "\n".join(f"**Texto {k}**\n{t['conteudo']}" for k, t in enumerate(textos, 1)), []


_TABELA_SOLTA = "a tabela do texto de apoio virou palavras soltas"
_NUMERO_SOLTO = re.compile(r"(?<![\w.,/–-])\(?[-–]?\d{1,3}(?:\.\d{3})*(?:,\d+)?\)?%?(?![\w/])")


def _com_a_tabela_solta(conteudo):
    """"Caixa 800 600 Títulos Negociáveis 900 700 Estoques...", tudo na mesma linha: ninguém sabe de quem é cada número."""
    for linha in re.sub(r"[*_]", "", conteudo).split("\n"):
        numeros = _NUMERO_SOLTO.findall(linha)
        juntos = len(re.findall(rf"{_NUMERO_SOLTO.pattern} (?={_NUMERO_SOLTO.pattern})", linha))
        if len(numeros) >= 8 and juntos >= 3 and "|" not in linha and ";" not in linha and linha.count("=") < 2 and 1.5 * len(numeros) >= len(re.findall(r"[^\W\d_]{3,}", linha)):
            return True
    return False


_FALA_DO_TEXTO = re.compile(
    r"\b(?:primeiro|segundo|terceiro|quarto|quinto|sexto|[úu]ltimo|pen[úu]ltimo|\d+\.?[ºo°]) par[áa]grafo|\b(?:in|from|of) the (?:first|second|third|fourth|fifth|last) paragraph|\b(?:the text|the author)\b"
    r"|\b(?:segundo|conforme|de acordo com|no|do|ao|pelo) (?:o )?texto\b(?! (?:a seguir|abaixo|constitu|d[aeo]\b))", re.I)  # fmt: skip


def _dar_o_texto_sem_aviso(crua, achado, folhas, abertas):
    """O texto impresso antes da questão 56, sem "leia o texto para responder...", ficou no enunciado dela, e as seguintes falam dele ("no
    segundo parágrafo do texto"): vira texto de apoio de todas elas."""
    questoes, mudaram = crua["questoes"], 0
    for i, q in enumerate(questoes):
        if q.get("texto") is not None or com_recorte(q) or q["imagens"] or len(q["enunciado"]) < 700:
            continue
        antes = letras(_corrido([l[3] for l in _linhas_antes(folhas, q["numero"], abertas) if not _LIXO.search(l[3]) and not folhas.do_pe(l[3])])[0])[0]
        nuas, lugares = letras(q["enunciado"])
        acaba = nuas.find(antes[-25:]) + 25 if len(antes) > 450 else 0
        if acaba < 450 or len(nuas) - acaba < 12:
            continue
        dele = [q]
        for k, seguinte in enumerate(questoes[i + 1 : i + 12], 1):
            if seguinte.get("texto") is not None or com_recorte(seguinte) or seguinte.get("secao") != q.get("secao") or len(seguinte["enunciado"]) > 700:
                break
            if _FALA_DO_TEXTO.search(re.sub(r"[*_]", "", seguinte["enunciado"])) and not _NAO_VEM.search(seguinte["enunciado"]):
                dele = questoes[i : i + k + 1]
        if len(dele) < 2 or any(o["enunciado"].count("paragraph") + o["enunciado"].count("parágrafo") + len(re.findall(r"\btexto?\b", o["enunciado"])) == 0 for o in dele[1:2]):
            continue
        corte = lugares[acaba - 1] + 1
        corte += len(re.match(r"[^\w\s]*[*_]*", q["enunciado"][corte:])[0])
        nome = f"antes da {q['numero']}"
        crua["textos"][nome] = {"conteudo": q["enunciado"][:corte].strip(), "imagens": []}
        q["enunciado"], mudaram = q["enunciado"][corte:].strip(), mudaram + len(dele)
        for o in dele:
            o["texto"] = nome
            achado["questoes"].get(o["numero"], {})["motivos"] = []  # o que se achou nela era a falta disto
    return mudaram


def _dar_o_texto_antes_do_aviso(crua, achado, folhas, abertas, contar):
    """O texto e, depois dele, "Considere a notícia para responder às questões 11 a 13.": a leitura só guardou o aviso, e o texto se perdeu
    depois das alternativas da questão 10. Ele vai para o grupo."""
    por_numero, mudaram = {q["numero"]: q for q in crua["questoes"]}, 0
    avisados, linhas, onde = _avisados(folhas)
    for de, ate, a, _ in avisados:
        de_cima = [m for m in achado["questoes"].get(de - 1, {"motivos": ()})["motivos"]]
        cortes = {m[1] for m in de_cima if m[0] == "corte"}
        if len(cortes) < 3 or de == ate or de not in por_numero:
            continue
        do_aviso = max((i for i, o in enumerate(onde) if o <= a), default=0)
        do_aviso = _comeco_do_aviso([l[3] for l in linhas[: do_aviso + 1]], do_aviso)
        antes = [l for l in _linhas_antes(folhas, de, abertas) if l[0] < linhas[do_aviso][0] and not _LIXO.search(l[3]) and not folhas.do_pe(l[3]) and not _titulo_de_materia(l[3].strip(), l[4])]
        donas = [por_numero[n] for n in range(de, ate + 1) if n in por_numero]
        if len(letras(" ".join(l[3] for l in antes))[0]) < 150 or sum(_trecho(l[3]) in cortes for l in antes) < 0.8 * len(antes) or len({str(q.get("texto")) for q in donas}) > 1:
            continue
        conteudo, tinha = _em_paragrafos([l[3] for l in antes], contar), crua["textos"].get(str(donas[0].get("texto"))) or {"conteudo": "", "imagens": []}
        aviso = next((c for c in comandos(donas[0]["enunciado"]) if c[:2] == (de, ate)), None)
        do_enunciado = donas[0]["enunciado"].find("\n", aviso[3]) if aviso and aviso[2] < 150 else -1
        if do_enunciado > 0:  # o aviso ficou no enunciado da primeira
            conteudo, donas[0]["enunciado"] = conteudo + "\n" + donas[0]["enunciado"][:do_enunciado].strip(), donas[0]["enunciado"][do_enunciado:].strip()
        crua["textos"][f"grupo {de}"] = {"conteudo": (conteudo + "\n" + tinha["conteudo"]).strip(), "imagens": tinha["imagens"]}
        for q in donas:
            q["texto"], mudaram = f"grupo {de}", mudaram + 1
        for n in (de - 1, *(q["numero"] for q in donas)):
            achado["questoes"].get(n, {})["motivos"] = [m for m in achado["questoes"].get(n, {"motivos": ()})["motivos"] if n == de - 1 and m[1] not in {_trecho(l[3]) for l in antes}]
    return mudaram


def _com_o_aviso(apoio, linhas, k, contar):
    """"Para responder às questões 3 a 6, leia o texto de" e, na outra linha, "Ruy Castro.": quando o texto de apoio já tem o que vem
    depois, só falta o aviso, que vai para o alto dele. `linhas`: as impressas antes da questão; `k`: a primeira que falta."""
    tem, lugares = letras((apoio or {}).get("conteudo", ""))
    nuas = [letras(t)[0] for t in linhas]
    ja = [len(n) >= 6 and n in tem for n in nuas]
    if not tem or sum(ja[k:]) < 0.5 * len(ja[k:]):
        return False
    texto = ja.index(True, k)
    if k and ja[k - 1] and len(nuas[k - 1]) >= 15:  # falta uma linha do meio: a assinatura de um comentário
        onde = lugares[tem.index(nuas[k - 1]) + len(nuas[k - 1]) - 1] + 1
        onde += len(re.match(r"\S*", apoio["conteudo"][onde:])[0])
        apoio["conteudo"] = "\n".join([apoio["conteudo"][:onde], _em_paragrafos(linhas[k:texto], contar), apoio["conteudo"][onde:].lstrip()])
        return True
    aviso = next((j for j in range(k, max(-1, k - 5), -1) if _ABRE_O_AVISO.search(linhas[j]) and re.match(r"\W*[A-ZÀ-Ý]", linhas[j])), k)
    if texto - aviso <= 6 and not apoio["conteudo"].startswith(ilegiveis.TEXTO_IMPRESSO):
        apoio["conteudo"] = _em_paragrafos(linhas[aviso:texto], contar) + "\n" + apoio["conteudo"]
    return True


def _sem_a_figura_do_grupo(q, apoio, folhas):
    """A figura do grupo que a leitura pôs também na primeira questão dele: fica só no texto do grupo."""
    abre = re.match(r"(?:\s*\[figura \d+\])+\s*", q["enunciado"])
    if abre and (apoio or {}).get("imagens") and not com_recorte(q) and q["imagens"] != apoio["imagens"] \
            and len(_FIGURA.findall(abre[0])) == len(q["imagens"]) == len(_FIGURA.findall(q["enunciado"])) and not folhas.tem_desenho(folhas.regioes(q["numero"])):
        q["enunciado"], q["imagens"] = q["enunciado"][abre.end() :], []


def _dentro(apoio, conteudo):
    meu, todo = letras((apoio or {}).get("conteudo", ""))[0], letras(conteudo)[0]
    janelas = [meu[i : i + _JANELA] for i in range(0, len(meu) - _JANELA + 1, 5)]
    return len(janelas) >= 5 and sum(j in todo for j in janelas) >= 0.7 * len(janelas)


def _mesmas_palavras(apoio, conteudo):
    """As palavras do grupo já estão quase todas no texto que ela tem, só que em outra ordem."""
    tem, pede = (Counter(re.findall(r"\w+", re.sub(r"[*_]", "", t).lower())) for t in ((apoio or {}).get("conteudo", ""), conteudo))
    return sum((pede - tem).values()) <= 0.1 * sum(pede.values())


def _e_o_mesmo(apoio, folhas, faixa):
    """O texto que a questão tem é o que está impresso naquele grupo (só que sem o desenho)?"""
    conteudo = (apoio or {}).get("conteudo", "")
    impresso = Impresso("\n".join(l[3] for l in _areas_do_grupo(folhas, faixa, conteudo)[1]))
    meu = letras(conteudo)[0]
    janelas = [meu[i : i + _JANELA] for i in range(len(meu) - _JANELA + 1)]
    return sum(j in impresso.janelas for j in janelas) >= 0.3 * len(janelas)


def _avisados(folhas):
    """([(de, até, onde o aviso começa e acaba)], as linhas, onde cada uma começa no texto corrido): os avisos de grupo da prova."""
    capa = 0 if any(pagina == 0 for pagina, _ in folhas.numeros.values()) else 1
    linhas = [l for l in folhas.em_ordem() if l[1] >= capa and not folhas.do_pe(l[3])]
    texto, onde = _corrido([l[3] for l in linhas])
    return [c for c in comandos(texto) if c[0] in folhas.numeros], linhas, onde


def _areas_do_grupo(folhas, faixa, lido=""):
    """([(página, retângulo)], as linhas) do que está impresso entre o aviso do grupo e a primeira questão dele. `lido`: o texto de
    apoio que a leitura guardou; quando o aviso vem depois do texto ("Com base nesses dados, responda às questões 11 e 12"), é por ele que
    se acha onde o texto começa."""
    _, linhas, onde = _avisados(folhas)
    de, _, a, _ = faixa
    k = max(i for i, o in enumerate(onde) if o <= a)
    k = _comeco_do_aviso([l[3] for l in linhas[: k + 1]], k)
    while k and linhas[k - 1][0][:2] == linhas[k][0][:2] and linhas[k][2].y0 - linhas[k - 1][2].y1 < 0.3 * linhas[k][2].height and not re.match(r"\W*[A-E]\)|\W*\d+\s*[.)]", linhas[k - 1][3]) \
            and (linhas[k][3][:1].islower() or linhas[k - 1][2].x1 >= linhas[k][2].x1 - 5 and not re.search(r"[.:;?!”\"]\s*$", linhas[k - 1][3])):  # o aviso é comprido, e a linha continua a de cima
        k -= 1
    comeco = folhas.prova._lugar(*folhas.numeros[de])
    fim = next((i for i in range(k, len(linhas)) if linhas[i][0][:2] == comeco[:2] and linhas[i][0][2] >= comeco[2] - 3 or linhas[i][0][:2] > comeco[:2]), len(linhas))
    abre = letras(re.sub(r"[*_]", "", lido))[0][:24]
    if len(abre) == 24 and fim - k <= 4 and not letras(_corrido([l[3] for l in linhas[k : k + 3]])[0])[0].startswith(abre):  # já começa no aviso
        antes = _corrido([l[3] for l in linhas[max(0, k - 90) : k]])
        nuas, lugares = letras(antes[0])
        achado = nuas.rfind(abre)
        if achado >= 0:
            k = max(0, k - 90) + max(i for i, o in enumerate(antes[1]) if o <= lugares[achado])
    elif fim - k <= 4 and folhas.antes_da_primeira(linhas[k]) and re.search(r"\btextos?\b(?! (?:a seguir|abaixo|seguinte))", _corrido([l[3] for l in linhas[k:fim]])[0], re.I):  # o texto está antes do aviso, e a leitura não guardou nada
        de_cima = k
        while de_cima and k - de_cima < 100 and not _titulo_de_materia(linhas[de_cima - 1][3].strip(), linhas[de_cima - 1][4]):
            de_cima -= 1
        if len(letras(_corrido([l[3] for l in linhas[de_cima:k]])[0])[0]) > 300:
            k = de_cima
    dele = [l for l in linhas[k:fim] if not _LIXO.search(l[3])]
    if not dele or len(dele) > 120:
        return [], []
    areas = {}
    for lugar, pagina, r, _, _ in dele:
        areas[lugar[:2]] = (pagina, areas[lugar[:2]][1] | r if lugar[:2] in areas else pymupdf.Rect(r))
    if comeco[:2] not in areas and comeco[2] > 90:  # só a figura ficou na coluna da primeira questão
        folha = folhas.documento[comeco[0]].rect
        x0, x1 = (folha.width / 2, folha.width - 20) if comeco[1] == 1 else (20, folha.width - 20) if comeco[1] == 2 else (20, folha.width / 2 if folhas.prova.duas_colunas else folha.width - 20)
        areas[comeco[:2]] = (comeco[0], pymupdf.Rect(x0 + 15, folhas.prova.util[comeco[0]][0], x1 - 15, folhas.prova.util[comeco[0]][0] + 1))
    for chave_, (pagina, area) in list(areas.items()):  # numa folha de duas colunas, a tabela do grupo pode ocupar a largura toda
        meio = folhas.documento[pagina].rect.width / 2
        if chave_[1] == 0 and any(l[0][:2] == chave_ and l[2].x0 < meio - 20 and l[2].x1 > meio + 20 for l in dele):
            ate = min(area.y1 + 30, comeco[2] - 3 if chave_ == comeco[:2] else 9999)
            do_lado = [l for l in linhas if l[1] == pagina and l[0][1] == 1 and area.y0 - 2 < l[2].y0 and l[2].y1 < ate]
            if do_lado and not any(p == pagina and r.x0 > meio and area.y0 < r.y0 < area.y1 for p, r in folhas.numeros.values()):
                for l in do_lado:
                    area = area | l[2]
                areas[chave_], dele = (pagina, area), [*dele, *(l for l in do_lado if l not in dele)]
                if (chave_[0], 1) in areas and area.contains(areas[chave_[0], 1][1]):
                    del areas[chave_[0], 1]
    for chave_, (pagina, area) in areas.items():  # a figura pode passar da última linha
        ate = comeco[2] if chave_ == comeco[:2] else folhas.prova.util[pagina][1]
        ate = min([ate, *(l[2].y0 for l in linhas if l[1] == pagina and l[2].y0 > area.y1 and l[2].x0 < area.x1 and l[2].x1 > area.x0 and l not in dele)])  # daí para baixo é outro grupo
        desenhos = sorted([d["rect"] for d in folhas.documento[pagina].get_drawings()] + [pymupdf.Rect(i["bbox"]) for i in folhas.documento[pagina].get_image_info()], key=lambda d: d.y0)
        meio = folhas.documento[pagina].rect.width / 2 if folhas.prova.duas_colunas else 9999
        da_outra = lambda d: d.x0 > meio - 6 and area.x1 < meio + 6  # o desenho começa na outra coluna: é de outra questão  # noqa: B023, E731
        ali = lambda d: d.x0 >= area.x0 - 12 and d.x1 <= area.x1 + 60 and area.y0 - 2 <= d.y0 and d.y1 <= ate and d.height < 400 and not da_outra(d)  # noqa: B023, E731
        for d in desenhos:
            if d.width > 8 and ali(d):
                area = area | d
        for d in desenhos:  # a letra desenhada na beira da figura ("D", o nome do vértice)
            if 1 < d.width <= 8 < d.height + 5 and ali(d) and d.y0 < area.y1 + 12:
                area = area | d
        areas[chave_] = (pagina, area + (-4, -3, 4, 3))
    return [a for a in areas.values() if a[1].height > 8], dele


def _impresso_do_grupo(folhas, faixa, guardar, contar, em_imagem=False, lido=""):
    """(o texto, as imagens) do que a prova dá para o grupo: em texto, ou a imagem da página quando há um desenho ou letras que não se leem."""
    areas, dele = _areas_do_grupo(folhas, faixa, lido)
    if not dele:
        return "", []
    dois_lados = any(a.width > 0.6 * folhas.documento[p].rect.width and l[1] == p and l[0][1] == 1 for p, a in areas for l in dele)
    if em_imagem or dois_lados or _AVISA_A_FIGURA.search(_corrido([l[3] for l in dele[:4]])[0]) or folhas.tem_desenho(areas) or folhas.duas_colunas_dentro(areas) or folhas.numeros_em_colunas(areas) or folhas.com_sinal_desenhado(areas) or any(_SEM_LEITURA.search(l[3]) for l in dele):
        imagens = [guardar(folhas.prova.imagem(p, area & folhas.documento[p].rect)) for p, area in areas]
        return "\n".join([ilegiveis.TEXTO_IMPRESSO, *(f"[figura {n}]" for n in range(1, len(imagens) + 1))]), imagens
    return _em_paragrafos([l[3] for l in dele], contar), []


def _em_paragrafos(linhas, contar):
    conteudo = re.sub(r"(?<=\w)-\s+-(?=\w)", "-", recortes._paragrafos(linhas))  # o hífen que a prova repete na outra linha
    return hifens.juntar([conteudo], contar)[0] if contar else conteudo


_TITULOS = ("Conhecimentos Específicos", "Conhecimentos Gerais", "Conhecimentos Básicos", "Conhecimentos Pedagógicos", "Conhecimentos Pedagógicos e Legislação", "Língua Portuguesa",
            "Matemática", "Raciocínio Lógico", "Legislação", "Atualidades", "Noções de Informática", "Informática", "Língua Inglesa", "Política de Saúde", "Direito Administrativo",
            "Direito Constitucional", "Noções de Direito Administrativo", "Noções de Direito Constitucional", "Conhecimentos Gerais Língua Portuguesa",
            "Direito Civil e Empresarial", "Noções de Direito Constitucional e Administrativo")  # fmt: skip
# O nome de uma tirinha, a coluna de um balanço, "RASCUNHO" escrito de cima para baixo: palavras impressas como título, que não são o da matéria.
_NAO_E_TITULO = re.compile(r"non sequitur|recruta zero|z[ée] do bon[ée]|prefeitura (?:municipal|do munic[íi]pio) de .*|(?:sa[íi]da|entrada|passivo|ativo|receitas?|despesas?|total)|balancete\b.*|perguntas|question[áa]rio|instru[çc][õo]es|\W*(?:[^\W_]\W+)*[^\W_]\W*", re.I)


def _nome_certo(titulo):
    """"Conhecimentos s ecíficos E p", com as letras espalhadas, e "CONHECIMENTOS ES EC FICOS P", sem algumas: o nome conhecido."""
    tem = Counter(letras(re.sub(r"\d", "", titulo))[0])
    for certo in _TITULOS:
        pede = Counter(letras(certo)[0])
        if not tem - pede and (pede - tem).total() <= (3 if pede.total() >= 16 else 0):
            return certo
    return titulo


def _titulos_inteiros(questoes):
    """O nome da matéria impresso com as letras espalhadas ("Conhecimentos s ecíficos E p") volta a ser o nome dela."""
    mudaram, antes = 0, ""
    for q in questoes:
        titulo = q.get("secao") or ""
        novo = antes if titulo and _NAO_E_TITULO.fullmatch(titulo) else _nome_certo(titulo)
        if novo.lower() == titulo.lower():
            novo = _como_nome(titulo) if titulo else titulo  # "MATEMÁTICA": em maiúsculas, como está na prova
        if novo != titulo:
            q["secao"], mudaram = novo, mudaram + 1
        antes = novo
    return mudaram


# Nomes que também são de textos ("História de um sino"): só valem sozinhos, na linha logo acima da questão.
_MATERIA_LOGO_ACIMA = re.compile(r"^(?:geografia|hist[óo]ria|administra[çc][ãa]o|regimento|regime|pol[íi]ticas|direitos|auditoria|contabilidade|lei |leis |estatuto|biologia|qu[íi]mica|f[íi]sica"
                                 r"|constitui[çc][ãa]o|normas|[ée]tica|portugu[êe]s|economia|estat[íi]stica|tecnologia|gest[ãa]o|sa[úu]de|educa[çc][ãa]o|did[áa]tica|filosofia|sociologia|rotinas?)\b", re.I)
_COMPLETO = re.compile(r"conhecimentos (?:gerais|b[áa]sicos|espec[íi]ficos)$", re.I)


_CONTINUA = re.compile(r"\W*(?:d[aeo]s?|e|em|geral)\b|\(", re.I)  # "DA DEFENSORIA PÚBLICA", "E DA GESTÃO ESCOLAR": a segunda linha de um nome


def _nomes_impressos(linhas):
    """As linhas em negrito, cada nome de matéria inteiro: "DIREITO DO TRABALHO E" e "PROCESSUAL DO TRABALHO" são um só. Sem negrito,
    só o nome conhecido em maiúsculas ("DIREITO CIVIL")."""
    saida, antes = [], None
    for lugar, _, r, texto, negrito in linhas:
        nome = re.sub(r"\s+", " ", texto).strip(" :\t")
        if not negrito and not (_TITULO_DE_MATERIA.match(nome) and re.fullmatch(r"[A-ZÀ-Ý ,]{5,60}", nome)) or not letras(nome)[0]:
            continue
        junto = antes and antes[0][:2] == lugar[:2] and r.y0 - antes[1].y1 < 0.6 * r.height
        if junto and (_CONTINUA.match(nome) or _TITULO_DE_MATERIA.match(saida[-1]) and not _COMPLETO.match(saida[-1]) and not _TITULO_DE_MATERIA.match(nome)) and nome.isupper() == saida[-1].isupper():
            saida[-1] += " " + nome
        else:
            saida.append(nome)
        antes = lugar, r
    return saida


def _como_nome(titulo):
    """"conheciMentos esPecíficos", impresso em versalete: "Conhecimentos Específicos". Também "HABILIDADEs ESPECÍFICAs"."""
    palavras = re.findall(r"[^\W\d_]{5,}", titulo)
    misturado = any(p.isupper() and len(p) >= 7 for p in palavras) and not all(map(str.isupper, palavras)) or re.search(r" (?:D[aeo]s?|E|Em|Para|N[ao]) ", titulo)  # "Conhecimentos ESPECÍFICOS", "Noções De Informática"
    if titulo[0].isupper() and (titulo.isupper() or not misturado and not re.search(r"[a-zà-ÿ][A-ZÀ-Ý]|[A-ZÀ-Ý]{4}[a-zà-ÿ]|^[A-ZÀ-Ý]{2}[a-zà-ÿ]{3}", titulo)):
        return titulo
    palavras = [p if misturado and re.fullmatch(r"(?![DN][AEO]S?$|E$|EM$)[A-ZÀ-Ý]{2,5}|(?:[A-Z]\.)+", p) else p.lower() for p in titulo.split()]  # "SUS", "S.A."
    return " ".join(p if k and p in ("de", "da", "do", "das", "dos", "e", "em", "para", "na", "no", "a", "o", "as", "os", "à", "ao") else p[:1].upper() + p[1:] for k, p in enumerate(palavras))


# O logotipo da banca, na última folha, reduzido a 24 por 10 pontos (1 = escuro): só o nome, e o nome com o desenho ao lado.
_LOGOTIPOS = ("0000000000005fec000000000000006ffddf7ef7fd3effff33addd000003", "0000000000200000367fc03e00001e5fbd987fffd87fffb8000310000000")


def e_o_logotipo(caminho):
    """A figura é o logotipo da banca? Ele fica depois da última questão e não é de questão nenhuma."""
    try:
        figura = pymupdf.Pixmap(str(caminho))
    except (RuntimeError, OSError, pymupdf.mupdf.FzErrorBase):  # não abre: outra conferência fala dela
        return False
    if not (24 <= figura.width <= 400 and 10 <= figura.height and 1.4 < figura.width / figura.height < 4.2):
        return False
    figura = pymupdf.Pixmap(figura, 0) if figura.alpha else figura
    figura = pymupdf.Pixmap(pymupdf.Pixmap(pymupdf.csGRAY, figura) if figura.n != 1 else figura, 24, 10, None)
    tom = _na_media([figura.samples[y * figura.stride + x] for y in range(10) for x in range(24)])
    return any(sum(a * b for a, b in zip(tom, _na_media([-int(p) for p in f"{int(l, 16):0240b}"]))) > 0.75 for l in _LOGOTIPOS)


def _na_media(valores):
    media = sum(valores) / len(valores)
    tamanho = sum((v - media) ** 2 for v in valores) ** 0.5 or 1
    return [(v - media) / tamanho for v in valores]


def _sem_o_logotipo(crua, pasta):
    """Tira das questões e dos textos o logotipo da banca, que a leitura toma por uma figura do que vem antes dele."""
    mudaram, sabidos = 0, {}
    e_ele = lambda nome: sabidos[nome] if nome in sabidos else sabidos.setdefault(nome, e_o_logotipo(pasta / nome))  # noqa: E731
    for q in crua["questoes"]:
        if com_recorte(q):
            continue
        for k, imagem in reversed(list(enumerate(q["imagens"]))):
            if e_ele(imagem):
                q["enunciado"], q["imagens"], mudaram = _sem_a_figura(q["enunciado"], k + 1), q["imagens"][:k] + q["imagens"][k + 1 :], mudaram + 1
        for letra, imagens in list((q.get("imagens_alternativas") or {}).items()):
            onde = bancas.LETRAS.index(letra)
            for k, imagem in reversed(list(enumerate(imagens))):
                if e_ele(imagem) and onde < len(q["alternativas"]) and re.search(r"\w", _FIGURA.sub("", q["alternativas"][onde])):
                    q["alternativas"][onde], imagens, mudaram = _sem_a_figura(q["alternativas"][onde], k + 1), imagens[:k] + imagens[k + 1 :], mudaram + 1
            q["imagens_alternativas"] = {**{l: i for l, i in q["imagens_alternativas"].items() if l != letra}, **({letra: imagens} if imagens else {})}
    for t in crua["textos"].values():
        for k, imagem in reversed(list(enumerate(t.get("imagens") or []))):
            if e_ele(imagem):
                t["conteudo"], t["imagens"], mudaram = _sem_a_figura(t["conteudo"], k + 1), t["imagens"][:k] + t["imagens"][k + 1 :], mudaram + 1
    return mudaram


def _sem_a_figura(texto, numero):
    """O texto sem a "[figura N]", e com as de número maior renumeradas."""
    troca = lambda m: "" if int(m[1]) == numero else f"[figura {int(m[1]) - (int(m[1]) > numero)}]"  # noqa: E731
    return re.sub(r"\n{2,}", "\n", re.sub(r"\[figura (\d+)\]", troca, texto)).strip()


def _sem_repetir_o_aviso(crua):
    """O aviso de um grupo ("Nas questões de números 13 e 14, assinale a alternativa com a grafia correta.") que a leitura pôs na questão e
    também no texto de apoio dela: fica num lugar só. E a figura que veio junto do aviso, quando cada questão do grupo tem a sua, é a da
    primeira questão."""
    mudaram = 0
    for chave, t in crua["textos"].items():
        donas, nuas = [q for q in crua["questoes"] if str(q.get("texto")) == str(chave)], letras(_FIGURA.sub("", t["conteudo"]))[0]
        if not donas or not 20 <= len(nuas) <= 260 or t["conteudo"].startswith(ilegiveis.TEXTO_IMPRESSO):
            continue
        if len(donas) > 1 and t.get("imagens") and re.search(r"\bfiguras\b", t["conteudo"], re.I) and comandos(re.sub(r"[*_]", "", t["conteudo"])) and all(q["imagens"] or com_recorte(q) for q in donas):
            t["conteudo"], t["imagens"], mudaram = _FIGURA.sub("", t["conteudo"]).strip(), [], mudaram + 1
        for q in donas:
            impressa = q["enunciado"].find(ilegiveis.IMPRESSA) if com_recorte(q) else -1
            dela = q["enunciado"][:impressa] if impressa >= 0 else q["enunciado"]
            if letras(_FIGURA.sub("", dela))[0] != nuas:
                continue
            if impressa >= 0:
                q["enunciado"], mudaram = q["enunciado"][impressa:], mudaram + 1
            elif not t.get("imagens"):
                q["texto"], mudaram = None, mudaram + 1
    return mudaram


_ULTIMA_LINHA = re.compile(r"\n([ *_]*)([^*\n]{4,90}?)[ *_]*$")


def _sem_o_titulo_no_fim(crua):
    """Tira da última alternativa o nome da matéria seguinte ("e às / **Conhecimentos Pedagógicos e Legislação**"), que a página traz no
    alto da outra coluna. A questão que vem depois ganha esse nome em `_titulos_da_pagina`."""
    mudaram = 0
    for q in crua["questoes"]:
        m = _ULTIMA_LINHA.search((q["alternativas"] or [""])[-1])
        if m and ("**" in m[1] or m[2].isupper()) and _TITULO_DE_MATERIA.match(m[2]) and m[2][-1] not in ".;,":
            q["alternativas"][-1], mudaram = q["alternativas"][-1][:m.start()].rstrip(), mudaram + 1
    return mudaram


_FONTE_NO_FIM = re.compile(
    r"\n(\((?=[^()]*(?:Adaptad|Dispon[íi]vel|https?:|www\.|\d{2}\.\d{2}\.\d{2,4}|(?:19|20)\d\d\.?\)|(?:p[áa]g|vol)\.? ?\d))[^()]{5,250}\))\s*$"
    r"|(?<=\.) (\((?=[A-ZÀ-Ú][^()]*, \*)[^()]{5,120}\))\s*$")  # fmt: skip


def _sem_a_fonte_no_fim(crua):
    """A fonte da figura ("(Quino, *Toda Mafalda*, 2010)"), que está ao lado das alternativas ou no alto da outra coluna, não é da última
    alternativa: vai para junto da figura. No recorte da página ela já aparece."""
    mudaram = 0
    for q in crua["questoes"]:
        alternativas = q["alternativas"] or [""]
        m = _FONTE_NO_FIM.search(alternativas[-1])
        if not m or any(a.rstrip().endswith(")") for a in alternativas[:-1]):
            continue
        fonte, texto = m[1] or m[2], crua["textos"].get(str(q.get("texto")))
        alternativas[-1], mudaram = alternativas[-1][: m.start()].rstrip(), mudaram + 1
        for dono, campo in ((q, "enunciado"), (texto, "conteudo")):
            figuras = [] if q.get("recorte") or not dono else list(re.finditer(r"\[figura \d+\]", dono[campo]))
            if figuras:
                if fonte not in dono[campo]:
                    dono[campo] = dono[campo][: figuras[-1].end()] + "\n" + fonte + dono[campo][figuras[-1].end() :]
                break
    return mudaram


def _titulos_da_pagina(questoes, folhas, abertas):
    """O nome da matéria que a leitura perdeu ("Matemática" no alto da coluna, logo depois da última alternativa): a página o traz entre
    uma questão e a outra, e ele vale até o nome seguinte."""
    mudaram, antigo, novo = 0, None, None
    primeira = min(folhas.numeros, default=None)
    for q in questoes:
        secao = q.get("secao") or ""
        if secao != antigo:
            antigo = novo = None
        if q["numero"] == primeira and not secao:
            pagina, r = folhas.numeros[primeira]
            linhas = [l for l in folhas.em_ordem() if l[1] >= min(pagina, 1) and l[0] < folhas.prova._lugar(pagina, r)]
        else:
            linhas = _linhas_antes(folhas, q["numero"], abertas) or _depois_das_letras(folhas, q["numero"], abertas)
        impressos = [t if letras(certo := _nome_certo(t))[0] == letras(t)[0] else certo for t in _nomes_impressos(linhas)]
        ultima = ((abertas.get(q["numero"] - 1) or {}).get("alternativas") or [""])[-1]
        if not any(map(_TITULO_DE_MATERIA.match, impressos)) and (nome := re.fullmatch(r"\s*\*\*([^*\n]{6,80})\*\*\s*", ultima)) and _TITULO_DE_MATERIA.match(nome[1]):  # a figura da última alternativa se perdeu, e o nome tomou o lugar dela
            impressos.append(nome[1].strip())
        inteiro = _CONTINUA.match(secao) and next((t for t in impressos if letras(t)[0].endswith(letras(secao)[0]) and len(t) > len(secao) + 2), None)
        if inteiro:
            antigo, novo = secao, _como_nome(inteiro)
            q["secao"], mudaram = novo, mudaram + 1
            continue
        nomes = [t for t in impressos if _TITULO_DE_MATERIA.match(t) and len(t) <= 120 and t[-1] not in ".;,?!" and not _NAO_E_TITULO.fullmatch(t)]
        if not nomes and impressos and _MATERIA_LOGO_ACIMA.match(impressos[-1]) and re.fullmatch(r"[^\W\d_][^.;?!(]{3,79}", impressos[-1]) and letras(impressos[-1])[0].endswith(letras(linhas[-1][3])[0]):
            nomes = impressos[-1:]
        if nomes:
            certo = secao and any(letras(t)[0] == letras(secao)[0] for t in impressos) or any(letras(t)[0] in letras(secao)[0] for t in nomes)
            antigo, novo = (None, None) if certo else (secao, _como_nome(nomes[-1]))
        if novo is not None:
            q["secao"], mudaram = novo, mudaram + 1
    return mudaram


def _sem_o_titulo_no_meio(crua):
    """Tira do enunciado a linha que é só o nome da matéria da questão ("Considere o mapa a seguir: / **Geografia do Brasil**"): a página o
    traz acima do número dela, e a leitura das colunas trocou a ordem."""
    mudaram, so_negrito = 0, re.compile(r"\s*\*\*[^*]+\*\*\s*")
    for q in crua["questoes"]:
        materia, linhas = letras(q.get("secao") or "")[0], q["enunciado"].split("\n")
        onde = next((k for k, l in enumerate(linhas) if len(materia) >= 8 and (k == 0 or so_negrito.fullmatch(l)) and letras(l)[0] == materia), None)
        if onde is None or len(linhas) == 1:
            continue
        antes = [] if all(map(so_negrito.fullmatch, linhas[:onde])) else linhas[:onde]  # "**CONHECIMENTOS EM DIREITO** / **Direito Penal**"
        q["enunciado"], mudaram = "\n".join([*antes, *linhas[onde + 1 :]]), mudaram + 1
    materias = {letras(q.get("secao") or "")[0] for q in crua["questoes"]}
    for t in crua.get("textos", {}).values():  # "conheciMentos esPecíFicos", no alto do texto de apoio
        primeira, _, resto = t["conteudo"].partition("\n")
        if resto.strip() and len(letras(primeira)[0]) >= 10 and letras(primeira)[0] in materias and len(primeira) < 70 and not re.search(r"[.!?]$", primeira):
            t["conteudo"], mudaram = resto.strip(), mudaram + 1
    return mudaram


def consertar(caminho, lida, achado, documento, banca, guardar, contar=None):
    """A questão que tem fórmula, figura ou tabela que o PDF não deixa ler ganha a imagem da prova impressa, e a que a leitura não
    separou também; as palavras partidas ou coladas e o texto de um grupo voltam a ser como na página. Muda o arquivo da prova lida;
    devolve quantas mudanças fez. `lida` e `achado`: a prova aberta e a conferência."""
    crua = json.loads(Path(caminho).read_text(encoding="utf8"))
    mudaram = recortes.completar(crua, documento.name, banca, guardar) if documento.name else 0  # o caderno desdobrado não está em arquivo nenhum
    mudaram += _sem_o_titulo_miudo(crua) + _titulos_inteiros(crua["questoes"]) + _com_as_letras_certas(crua)
    abertas = {q["numero"]: q for q in lida["questoes"]}
    folhas = Folhas(documento, banca, list(abertas))
    mudaram += _titulos_da_pagina(crua["questoes"], folhas, abertas) + _sem_o_titulo_no_meio(crua)
    if contar:
        mudaram += _trocar_palavras(crua, achado, folhas, contar) + _tirar_os_espacos_da_quebra(crua, folhas, contar) + _separar_na_quebra(crua, folhas, contar)
    mudaram += _tirar_o_sublinhado(crua, achado) + _tirar_os_asteriscos(crua, folhas) + _tirar_o_codigo_da_prova(crua, folhas) + _arrumar_as_linhas(crua)
    mudaram += _dar_o_texto_antes_do_aviso(crua, achado, folhas, abertas, contar)
    antes = {q["numero"]: q.get("texto") for q in crua["questoes"]}
    mudaram += _por_o_texto_do_grupo(crua, achado, folhas, guardar, contar) + _dar_o_texto_sem_aviso(crua, achado, folhas, abertas)
    for q in crua["questoes"]:
        motivos = achado["questoes"].get(q["numero"], {"motivos": ()})["motivos"]
        if any(m[0] == "texto de outra" for m in motivos):
            q["texto"], mudaram = None, mudaram + 1
            continue
        tipos, aberta = {m[0] for m in motivos}, abertas.get(q["numero"])
        if q.get("texto") != antes[q["numero"]] and tipos == {"corte", "sem texto"} and crua["textos"][str(q["texto"])]["conteudo"].startswith(ilegiveis.TEXTO_IMPRESSO):
            continue  # o que lhe faltava é do grupo, e já está na imagem dele
        if ["sobra", _FIGURA_DEMAIS] in motivos:
            q["alternativas"] = [_FIGURA.sub("", a).strip() for a in q["alternativas"]]
            q["imagens_alternativas"], mudaram = {}, mudaram + 1
            continue
        if ["sem figura", _ANTES_DELA] in motivos and (crua["textos"].get(str(q.get("texto"))) or {}).get("imagens"):
            continue  # o balanço de antes dela já está na imagem do grupo
        if ["sem figura", _ANTES_DELA] in motivos:
            areas = [(p, area & folhas.documento[p].rect) for p, area in _antes_da_questao(folhas, q["numero"], abertas) if folhas.tem_desenho([(p, area)])]
            imagens = [guardar(folhas.prova.imagem(p, area)) for p, area in areas]
            q.update(enunciado="\n".join([*(f"[figura {k}]" for k in range(1, len(imagens) + 1)), q["enunciado"]]), imagens=imagens)
            mudaram += 1
            continue
        cortes = [m[1] for m in motivos if m[0] == "corte"]
        if aberta is not None and cortes and len(cortes) == len(motivos) and not com_recorte(q):
            linhas = [l[3] for l in _linhas_antes(folhas, q["numero"], abertas) if not _LIXO.search(l[3]) and not folhas.do_pe(l[3]) and not _titulo_de_materia(l[3].strip(), l[4])]
            k = next((k for k, t in enumerate(linhas) if _trecho(t) == cortes[0]), None)
            if k is not None and _com_o_aviso(crua["textos"].get(str(q.get("texto"))), linhas, k, contar):
                mudaram += 1
                continue
            if k is not None and all(any(_trecho(t) == c for t in linhas[k:]) for c in cortes):  # os dados, impressos antes do número da questão
                q["enunciado"] = _em_paragrafos(linhas[k:], contar) + "\n" + q["enunciado"]
                mudaram += 1
                continue
        if aberta is not None and com_recorte(q):
            mudaram += _tirar_a_fracao_embaralhada(q, folhas)
        if aberta is None or not tipos & (_DE_LER | _DE_DESENHO):
            continue
        sobras = [m[1].split(": ", 1)[-1] for m in motivos if m[0] == "sobra"]
        if (sobras or any(m[1].startswith(_DA_ANTERIOR) for m in motivos)) and not com_recorte(q):
            certo = _do_comeco_impresso(q["enunciado"], folhas.texto(q["numero"]))
            if certo:
                mudaram, q["enunciado"] = mudaram + 1, certo
                continue
        if not com_recorte(q) and (nova := _sem_o_fim(q["alternativas"][-1] if q["alternativas"] else "", sobras)):
            q["alternativas"][-1], mudaram = nova, mudaram + 1
            continue
        if com_recorte(q):
            mudaram += "recorte" in tipos and _recortar_de_novo(q, folhas, guardar)
            novo = _ate_a_sobra(q["enunciado"], sobras)
            mudaram, q["enunciado"] = mudaram + (novo != q["enunciado"]), novo
            continue
        areas = _so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True)
        embaralhada = any(m[0] == "ordem" or m[0] == "sobra" and m[1].startswith("não está na prova") or m[0] == "corte" and m[1].startswith("não achei") for m in motivos)  # colunas sem riscos, ou a raiz que comeu o número
        if not areas or not tipos & _DE_LER and not embaralhada and not any(folhas.prova.tem_desenho(p, area) for p, area in areas) and not folhas.tem_desenho(areas) and not folhas.numeros_em_colunas(areas) \
                and not folhas.com_sinal_desenhado(areas) and ["sem figura", _AO_LADO] not in motivos:
            continue
        if folhas.prova.tem_outra(q["numero"], areas) or not set(folhas.prova.letras(areas)) >= set(bancas.LETRAS[: len(q["alternativas"])]):
            continue
        imagens = [guardar(folhas.prova.imagem(p, area)) for p, area in areas]
        so_no_enunciado = not any(impressas_nas_alternativas(aberta, folhas, sobras))
        enunciado, alternativas = ilegiveis.com_a_imagem(re.sub(r"[ \t]*\[figura \d+\][ \t]*", "\n", q["enunciado"]), q["alternativas"] if so_no_enunciado else [""] * len(q["alternativas"]), len(imagens))
        q.update(enunciado=_ate_a_sobra(enunciado, sobras), alternativas=alternativas, imagens=imagens, imagens_alternativas={}, recorte=True,
                 areas=[[p + 1, [round(v, 1) for v in area]] for p, area in areas])  # fmt: skip
        _tirar_a_fracao_embaralhada(q, folhas)
        if ["fracao", _TRACO_DE_CIMA] in motivos:  # a leitura o tomou pelo sublinhado da linha de cima
            q["enunciado"], q["alternativas"] = q["enunciado"].replace("__", ""), [a.replace("__", "") for a in q["alternativas"]]
        if "ordem" in tipos:
            q["enunciado"] = _sem_as_linhas_misturadas(q["enunciado"], _linhas_dentro(folhas, *areas[0]) if len(areas) == 1 else ())
        mudaram += 1
    for q in crua["questoes"]:
        if com_recorte(q) and q["alternativas"] and not q.get("imagens_alternativas") and not q["alternativas"][0].startswith("Alternativa A") \
                and (letras_com_desenho(q, folhas) or formulas.fracoes_desfeitas(q["alternativas"]) or _alternativas_iguais(q["alternativas"])):  # "9 2 ." no lugar de 2/9: a fração se lê na imagem
            q["alternativas"], mudaram = [f"Alternativa {letra} da figura" for letra in bancas.LETRAS[: len(q["alternativas"])]], mudaram + 1
        if com_recorte(q) and (novo := sem_os_nomes_da_figura(q, folhas)) != q["enunciado"]:
            q["enunciado"], mudaram = novo, mudaram + 1
    mudaram += _sem_repetir_o_aviso(crua)
    if mudaram:
        _gravar(caminho, crua)
    return mudaram


def _gravar(caminho, crua):
    parcial = Path(caminho).with_suffix(".parcial")
    parcial.write_text(json.dumps(crua, ensure_ascii=False), encoding="utf8")
    parcial.replace(caminho)


def _letras(folhas, areas):
    """As letras das alternativas que aparecem ali; serve também a que perdeu o parêntese ("(E Dois dias depois")."""
    achadas = set(folhas.prova.letras(areas))
    for pagina, area in areas:
        achadas |= {m[1] for _, t in _linhas_dentro(folhas, pagina, area) if (m := re.match(r"\W*\(\s*([A-E])\b", t))}
    return "".join(sorted(achadas))


def _cortado_no_pe(folha, area, y):
    """O pé do recorte, na altura `y`, passa por cima de uma figura, de uma tabela ou da última linha de uma fração? Olha a tinta dos dois
    lados da borda. A linha entre as colunas e a marca d'água, mais clara, não contam."""
    faixa = pymupdf.Rect(area.x0 + 8, y - 1.5, area.x1 - 8, y + 1.5)
    if faixa.is_empty or not folha.rect.contains(faixa):
        return False
    foto, meio = folha.get_pixmap(clip=faixa, dpi=144, colorspace=pymupdf.csGRAY, alpha=False), folha.rect.width / 2
    passam = [x for x in range(foto.width) if all(foto.samples[linha * foto.stride + x] < 205 for linha in range(foto.height))]
    return sum(abs(faixa.x0 + x / 2 - meio) > 6 for x in passam) > 1


def _linhas_no_pe(folhas, pagina, area, y):
    """O pé de cada linha escrita que a borda do recorte, na altura `y`, corta ao meio: o "GT²" de baixo da fração."""
    return [r.y1 for r, _, _ in folhas.prova.linhas[pagina] if r.y0 < y - 1 and y < r.y1 - 1 and area.x0 + 15 <= r.x0 < area.x1 and r.height < 40]


def _ate_acabar(folhas, pagina, area):
    """O recorte com o pé inteiro: desce até a figura ou a fração da última linha acabar, sem chegar à questão seguinte."""
    folha, y = folhas.documento[pagina], area.y1
    limite = min([area.y1 + 75, folha.rect.y1 - 3, *(r.y0 - 2 for p, r in folhas.numeros.values() if p == pagina and r.y0 > area.y1 - 1 and area.x0 <= r.x0 < area.x1)])
    while y <= limite:
        if cortadas := _linhas_no_pe(folhas, pagina, area, y):
            y = max(cortadas) + 1
        elif _cortado_no_pe(folha, area, y) or y > area.y1 and _cortado_no_pe(folha, area, y + 2):  # a figura hachurada tem vãos brancos
            y += 2
        else:
            break
    return pymupdf.Rect(area.x0, area.y0, area.x1, min(y + 2, limite)) if area.y1 < y <= limite else area


def _recortar_de_novo(q, folhas, guardar):
    """O recorte que o leitor fez saiu sem a última alternativa, com o pé dela cortado, ou com a tabela da questão seguinte."""
    areas = [(p, area & folhas.documento[p].rect) for p, area in _so_a_questao(folhas, q["numero"], q["alternativas"], sem_o_seguinte=True)]
    areas = [(p, _ate_acabar(folhas, p, area)) for p, area in areas]
    novas = [[p + 1, [round(v, 1) for v in area]] for p, area in areas]
    if not areas or novas == q.get("areas") or folhas.prova.tem_outra(q["numero"], areas) or not set(_letras(folhas, areas)) >= set(bancas.LETRAS[: len(q["alternativas"])]):
        return False
    comeco, impressa, _ = q["enunciado"].partition(ilegiveis.IMPRESSA)
    if not impressa:
        return False
    imagens = [guardar(folhas.prova.imagem(p, area)) for p, area in areas]
    q.update(enunciado="\n".join([comeco + impressa, *(f"[figura {k}]" for k in range(1, len(imagens) + 1))]), imagens=imagens, areas=novas)
    return True


def _linhas_dentro(folhas, pagina, area):
    return [(r, t) for r, t, _ in folhas.prova.linhas[pagina] if area.contains(pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))]


def _so_a_questao(folhas, numero, alternativas, sem_o_seguinte=False):
    """Onde ela está impressa. A última da prova acaba com as alternativas: o que vem depois é a redação, ou o rascunho.
    `sem_o_seguinte`: para no fim das alternativas; abaixo delas está o texto, o aviso ou a tirinha das questões que vêm depois."""
    areas, quantas = folhas.regioes(numero), len(alternativas)
    if numero == max(folhas.numeros, default=0):
        k = next((k for k in range(1, len(areas)) if set(folhas.prova.letras(areas[:k])) >= set(bancas.LETRAS[:quantas])), len(areas))
        areas = areas[:k]
    if not sem_o_seguinte:
        return areas
    fim = _fim_das_alternativas(folhas, areas, alternativas)
    if fim is not None:
        k, y = fim
        pagina, area = areas[k]
        y = max([y, *(r.y1 for r in folhas.desenhos(pagina) if r.y0 < y < r.y1 and area.contains(r))])  # o ícone da última alternativa é mais alto do que a letra dela
        if len(re.findall(r"[^\W\d_]{2,}", _FIGURA.sub("", alternativas[-1]))) == 0 or re.fullmatch(r"Alternativa [A-E] da figura", alternativas[-1]):
            for r in sorted((r for r in folhas.desenhos(pagina) if area.contains(r)), key=lambda r: r.y0):  # "Referência Cruzada", em letras desenhadas embaixo do ícone
                y = max(y, r.y1) if r.y0 < y + 9 else y
        areas = [*areas[:k], (pagina, pymupdf.Rect(area.x0, area.y0, area.x1, min(area.y1, y + 5)))]
    for k, (pagina, area) in enumerate(areas):
        dentro = _linhas_dentro(folhas, pagina, area)
        depois = min((i for i, (de, _) in avisos([t for _, t in dentro]).items() if de > numero), default=None)
        if depois is not None:
            return [*areas[:k], (pagina, pymupdf.Rect(area.x0, area.y0, area.x1, max(area.y0 + 1, dentro[depois][0].y0 - 2)))]
    return areas


def _fim_das_alternativas(folhas, areas, alternativas):
    """(em qual das áreas, a altura) em que a última alternativa acaba na página; None se ela não é de texto ou não foi achada."""
    ultima = letras(alternativas[-1])[0] if alternativas else ""
    if not ultima:
        return None
    if re.fullmatch(r"Alternativa [A-E] da figura", alternativas[-1]):
        ultima = "x"  # não se sabe o tamanho dela: vai até a linha acabar, e as que estão coladas nela
    marca, faltam, achada = re.compile(rf"^\W*{bancas.LETRAS[len(alternativas) - 1]}\s*\)"), None, None
    for k, (pagina, area) in enumerate(areas):
        anterior = None
        for r, t in sorted(_linhas_dentro(folhas, pagina, area), key=lambda l: (l[0].y0, l[0].x0)):
            if marca.match(t):
                faltam, achada, texto_em = len(ultima), (k, r.y1), r.x0
                t = marca.sub("", t, count=1)
            elif faltam is None:
                continue
            elif faltam <= 0 and not (anterior and abs(r.y0 - anterior.y0) < 3):  # acabou: só a linha colada nela, e recuada como ela, ainda é dela
                if not anterior or r.y0 - anterior.y1 > 0.35 * anterior.height or r.x0 < texto_em + 8:
                    return achada
            faltam, achada, anterior = faltam - len(letras(t)[0]), (k, max(r.y1, achada[1]) if achada[0] == k else r.y1), r
    return achada


def _depois_das_letras(folhas, numero, por_numero):
    """O mesmo que `_linhas_antes` quando as alternativas da questão anterior são figuras, ou só estão na imagem ("Alternativa E da
    figura"): não dá para saber onde a última acaba, e vem tudo o que está abaixo da letra dela."""
    antes = por_numero.get(numero - 1)
    if not antes or not antes["alternativas"] or not re.fullmatch(r"Alternativa [A-E] da figura|(?:\s*\[figura \d+\])+\s*", antes["alternativas"][-1]) or numero not in folhas.numeros:
        return []
    marca, saida, viu = re.compile(rf"^\W*{bancas.LETRAS[len(antes['alternativas']) - 1]}\s*\)"), [], False
    for dona, linha in folhas.donas():
        if dona == numero - 1 and marca.match(linha[3]):
            saida, viu = [], True
        elif dona == numero - 1 and viu:
            saida.append(linha)
    return saida


def _linhas_antes(folhas, numero, por_numero):
    """As linhas impressas entre as alternativas da questão anterior e o número desta (o título, "Observe a figura.", os dados)."""
    antes = por_numero.get(numero - 1)
    ultima = (antes["alternativas"] or [""])[-1] if antes else ""
    ultima = letras(_FIGURA.sub("", ultima))[0] or letras(ultima)[0]  # "basta clicar em [figura 1]."
    if not ultima or numero not in folhas.numeros:
        return []
    marca, faltam, anterior, recuo, saida = re.compile(rf"^\W*{bancas.LETRAS[len(antes['alternativas']) - 1]}\s*\)"), None, None, 0, []
    for dona, linha in folhas.donas():
        if dona != numero - 1:
            continue
        lugar, _, r, texto = linha[:4]
        if marca.match(texto):
            faltam, saida, texto, recuo = len(ultima), [], marca.sub("", texto, count=1), r.x0 + 8
        elif faltam is None:
            continue
        elif faltam <= 0 and (saida or not (anterior and lugar[:2] == anterior[0][:2] and (abs(r.y0 - anterior[1].y0) < 3 or r.x0 >= recuo and r.y0 - anterior[1].y1 < 0.35 * anterior[1].height))):
            saida.append(linha)
            continue
        faltam, anterior = faltam - len(letras(texto)[0]), (lugar, r)
    (pagina, dela), (outra, da_anterior) = folhas.numeros[numero], folhas.numeros.get(numero - 1, (None, None))
    if anterior and pagina == outra and da_anterior.y0 < dela.y0 and abs(da_anterior.x0 - dela.x0) < 30:  # uma embaixo da outra: o que está ao lado da anterior é dela ("Passivo Circulante")
        saida = [l for l in saida if l[2].y0 > anterior[1].y1 - 4]
    elif anterior and saida and anterior[0][0] == outra and _ocupa_a_folha(folhas, numero - 1, anterior[1].y1):  # a metade direita da figura dela não é da questão da outra folha
        saida = [l for l in saida if l[1] != outra or l[2].y0 > anterior[1].y1 - 4]
    return saida


def _ocupa_a_folha(folhas, numero, fim):
    """A questão vai de um lado ao outro da folha, e não numa coluna só?"""
    pagina, r = folhas.numeros[numero]
    meio = folhas.documento[pagina].rect.width / 2
    return any(dona == numero and l[1] == pagina and l[2].x0 < meio - 20 and l[2].x1 > meio + 20 and r.y0 - 3 <= l[2].y0 <= fim for dona, l in folhas.donas())


def _antes_da_questao(folhas, numero, por_numero):
    """[(página, retângulo)] do que está impresso entre as alternativas da questão anterior e o número desta."""
    antes = por_numero.get(numero - 1)
    if antes is None or numero not in folhas.numeros or numero - 1 not in folhas.numeros:
        return []
    areas = folhas.regioes(numero - 1)
    fim = _fim_das_alternativas(folhas, areas, antes["alternativas"])
    if fim is None:
        return []
    k, y = fim
    if k == len(areas) - 1 and areas[k][1].y1 - y < 30:
        return []
    certas = []
    for p, area in [(areas[k][0], pymupdf.Rect(areas[k][1].x0, y + 4, areas[k][1].x1, areas[k][1].y1)), *areas[k + 1 :]]:
        # numa página de uma coluna só, a área da anterior pode levar a folha inteira: ela acaba no primeiro número impresso ali
        numeros = [r.y0 for dela, r in folhas.numeros.values() if dela == p and r.y0 >= area.y0 - 3 and r.y1 <= area.y1 + 3 and area.x0 - 3 <= r.x0 < area.x1]
        if not folhas.cortada_ao_meio(p, area):
            certas.append((p, pymupdf.Rect(area.x0, area.y0, area.x1, min([area.y1, *(n - 2 for n in numeros)]))))
    return [a for a in certas if a[1].height > 25]


def _do_comeco_impresso(enunciado, impresso):
    """O enunciado a partir de onde a questão começa na prova, ou None."""
    nuas, lugares = letras(enunciado)
    comeco = letras(impresso)[0][:20]
    k = nuas.find(comeco) if len(comeco) == 20 else -1
    return enunciado[lugares[k] :].strip() if k > 0 else None


def impressas_nas_alternativas(q, folhas, sobras):
    """Cada alternativa que não serve em texto: tem uma sobra, uma fração ou um expoente que se perdeu."""
    motivos = dos_expoentes(q, folhas) + das_fracoes(q, folhas)
    for a in q["alternativas"]:
        nua = _nu(a)
        yield any(s[:20] in re.sub(r"\s+", " ", a) for s in sobras) or any(m[0] == "expoente" and _nu(m[1].replace("[", "").replace("]", ""))[-8:] in nua for m in motivos) \
            or any(m[0] == "fracao" and _nu(m[1].split(" sobre ")[1]) in nua and len(nua) < 25 for m in motivos)  # fmt: skip


def letras_com_desenho(q, folhas):
    """As alternativas que têm um sinal desenhado no meio da linha: a raiz de "2√3", o traço de cima de "x̄", que no texto somem."""
    achadas, atual = set(), None
    for pagina, area in folhas.regioes(q["numero"]):
        sinais = [d for d in folhas.desenhos(pagina) if 2.5 <= d.width <= 90 and d.height <= 32]
        for r, t in _linhas_dentro(folhas, pagina, area):
            comeca = re.match(r"\W*([A-E])\)", t)
            atual = comeca[1] if comeca else atual
            if atual and any(d.y0 < r.y1 - 1 and d.y1 > r.y0 + 1 and r.x0 + (14 if comeca else -2) < d.x0 < r.x1 + 25 for d in sinais):
                achadas.add(atual)
    return achadas


def _nomes_da_figura(folhas, areas):
    """As linhas da página que estão dentro de um desenho, ou encostadas do lado dele: os nomes das partes e as casas de uma tabela."""
    saida = []
    for pagina, area in areas:
        folha, area = folhas.documento[pagina], pymupdf.Rect(area)
        rects = [pymupdf.Rect(i["bbox"]) for i in folha.get_image_info() if folhas._uma_vez_so(i)]
        rects += [d["rect"] for d in folha.get_drawings() if not (d["type"] == "f" and d.get("fill") and min(d["fill"]) > 0.97) and d["rect"].height >= 3]
        rects = [r for r in rects if r.height < 0.6 * folha.rect.height and area.contains(pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))]
        grupos = [g for g in pdf._juntar(rects, 14) if g.width > 70 and g.height > 55]  # o botão no meio da frase e a fórmula são menores
        linhas = _linhas_dentro(folhas, pagina, area)
        largura = max((r.x1 for r, _ in linhas), default=0) - min((r.x0 for r, _ in linhas), default=0)
        for r, t in linhas:
            meio = (r.y0 + r.y1) / 2
            if r.width < 0.7 * largura and any(g.y0 - 2 < meio < g.y1 + 2 and r.x0 > g.x0 - 60 and r.x1 < g.x1 + 60 for g in grupos):
                saida.append(t)
    return saida


def _sem_as_linhas_misturadas(enunciado, linhas):
    """O enunciado sem as linhas que juntam pedaços de duas colunas de uma tabela ("I. Candidíase a. corrimento incolor, branco-"): a
    imagem da questão já mostra a tabela como ela é. `linhas`: [(onde, texto)] da questão na página, em ordem."""
    antes, impressa, depois = enunciado.partition(ilegiveis.IMPRESSA)
    fim = next((k for k, (_, t) in enumerate(linhas) if re.match(r"\W*A\s*\)", t)), len(linhas))
    lado_a_lado = [k for k in range(fim) if any(j != k and abs(linhas[j][0].y0 - linhas[k][0].y0) < 4 and linhas[j][0].x0 > linhas[k][0].x1 + 5 for j in range(fim))]
    if not impressa or not lado_a_lado:
        return enunciado
    alto, baixo = min(linhas[k][0].y0 for k in lado_a_lado), max(linhas[k][0].y1 for k in lado_a_lado)
    na_folha = letras(" ".join(t for r, t in linhas[:fim] if r.y1 < alto + 3 or r.y0 > baixo - 3))[0]
    primeira, *outras = antes.rstrip("\n").split("\n")
    ficam = [l for l in outras if letras(l)[0][:15] in na_folha]
    return "\n".join([primeira, *ficam, impressa + depois])


def sem_os_nomes_da_figura(q, folhas):
    """O enunciado sem as linhas que são só os nomes de dentro da figura ("CALÇADA"): a imagem da questão já os mostra."""
    antes, impressa, depois = q["enunciado"].partition(ilegiveis.IMPRESSA)
    if not impressa or "\n" not in antes.strip():
        return q["enunciado"]
    nomes = sorted({letras(n)[0] for n in _nomes_da_figura(folhas, folhas.regioes(q["numero"]))} - {""}, key=len, reverse=True)
    linhas = antes.rstrip("\n").split("\n")
    ficam = linhas[:1]
    for linha in linhas[1:]:
        resto = letras(linha)[0]
        for nome in nomes if resto and "[figura" not in linha and not re.search(r"[{};<>=]|^\s{2}", linha) else ():  # nem código
            resto = resto.replace(nome, " ")
        if resto.strip() or not letras(linha)[0]:
            ficam.append(linha)
    return "\n".join([*ficam, impressa + depois])


def _tirar_a_fracao_embaralhada(q, folhas):
    """"Bento então colo- 4 cou mais": numa questão que tem a imagem, o texto dela para antes da frase com a fração."""
    texto, impressa, resto = q["enunciado"].partition(ilegiveis.IMPRESSA)
    outros = "|".join(str(n) for n in folhas.numeros if n != q["numero"])
    limpo = re.sub(rf"(?<=[^\W\d_]) (?:{outros})\. (?=[a-zà-ÿ])", " ", texto) if impressa and outros else texto  # "e ambos 35. receberam": o número da coluna ao lado
    mudou, texto = limpo != texto, limpo
    if mudou:
        q["enunciado"] = limpo + impressa + resto
    achadas = impressa and das_fracoes({**q, "recorte": False, "enunciado": texto.replace(ilegiveis.IMPRESSA, ""), "imagens": [], "imagens_alternativas": {}}, folhas)
    numero = achadas and re.search(rf"(?<![\w,.]){re.escape(achadas[0][1].split(' sobre ')[0])}(?![\w,.])", texto)
    if not numero:
        return mudou
    frases = re.split(r"(?<=[.;:?!])\s", texto[: numero.start()])
    q["enunciado"] = "\n".join(p for p in (" ".join(frases[:-1]).strip(), impressa + resto) if p)
    return mudou or q["enunciado"] != texto + impressa + resto


def _sem_o_fim(alternativa, sobras):
    """A última alternativa sem o texto da questão seguinte, que veio grudado no fim dela; None se não é esse o caso."""
    for sobra in sobras:
        comeco = re.compile(r"\s+".join(map(re.escape, sobra.rstrip("…").split()[:6])))
        m = comeco.search(alternativa)
        if m and alternativa[: m.start()].strip() and len(alternativa) - m.start() <= len(sobra.rstrip("…")) + (400 if sobra.endswith("…") else 3):
            corte = alternativa.rfind(" ", 0, m.start()) if alternativa[m.start() - 1].isalpha() else m.start()  # "L|eia os quadrinhos": a palavra inteira
            return re.sub(r"\s+\($", "", alternativa[: max(corte, 0)].strip()) or None  # "gratuita. (E) usar de violência"
    return None


def _ate_a_sobra(enunciado, sobras):
    """O começo do enunciado, até a frase em que aparece um trecho que não é dele; o resto está na imagem."""
    texto, _, resto = enunciado.partition(ilegiveis.IMPRESSA)
    lugares = [re.search(r"\s+".join(map(re.escape, s.rstrip("…")[:30].split()[:5])), texto) for s in sobras if s.rstrip("…").strip()]
    fim = min((m.start() for m in lugares if m), default=None)
    if not resto or fim is None:
        return enunciado
    frases = re.split(r"(?<=[.;:?!])\s", texto[:fim])
    comeco = " ".join(frases[:-1]) if len(frases) > 1 and frases[-1].strip() else texto[:fim]
    return "\n".join(p for p in (comeco.strip(), ilegiveis.IMPRESSA + resto) if p)


def _uma(fontes, banca, caminho, dados, baixadas, arrumar):
    """(externa, o que a conferência achou nela, as questões que valem). A prova que ela não consegue ler espera, e não para as outras."""
    try:
        return _conferir_uma(fontes, banca, caminho, dados, baixadas, arrumar)
    except (LookupError, ValueError, RuntimeError, TypeError) as erro:
        return f"{banca}:{_externa(fontes, banca, caminho)}", {"prova": [f"a conferência parou no meio ({type(erro).__name__}: {erro})"], "questoes": {}}, []


def _medida(caminho):
    figura = pymupdf.Pixmap(str(caminho))
    return figura.width * 72 / (figura.xres or 96), figura.height * 72 / (figura.yres or 96)


_COLADAS = re.compile(r"([^\W\d_]+)\xad +\n\s*([^\W\d_]+)")


def _separar_as_coladas(crua, documento):
    """"Assinale", um hífen que não aparece e um espaço no fim da linha, e "a alternativa" na de baixo: a leitura tomou o hífen por
    quebra e escreveu "Assinalea". Na quebra de verdade não há espaço depois do hífen."""
    pares = {(m[1], m[2]) for folha in documento for m in _COLADAS.finditer(folha.get_text())}
    if not pares:
        return 0
    trocas = {a + b: f"{a} {b}" for a, b in pares}
    acha = re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, sorted(trocas, key=len, reverse=True)))})(?!\w)")
    mudaram = 0

    def certo(texto):
        nonlocal mudaram
        novo = acha.sub(lambda m: trocas[m[0]], texto)
        mudaram += novo != texto
        return novo

    for q in crua["questoes"]:
        q["enunciado"], q["alternativas"] = certo(q["enunciado"]), [certo(a) for a in q["alternativas"]]
    for texto in crua.get("textos", {}).values():
        texto["conteudo"] = certo(texto["conteudo"])
    return mudaram


# As letras gregas de certas fontes chegam sempre como as mesmas letras latinas, que o português não usa.
_GREGAS = str.maketrans({"ȕ": "β", "Ȗ": "γ", "Į": "α", "ȍ": "Ω", "ǻ": "Δ", "ĳ": "φ", "ĭ": "φ", "ĺ": "→", "Ȥ": "χ", "Ȝ": "λ", "Ȧ": "ω", "Ș": "η", "ȝ": "μ", "ȡ": "ρ", "ы": "ℓ", "Ɛ": "ℓ", "‟": "“", "\u200b": ""})


def letras_certas(texto):
    """As gregas trocadas ("ȕ-bloqueador") e os acentos que vieram separados da letra: "evide ̂ncia", "relaçã o"."""
    texto = re.sub(r"([^\W\d_]) +([\u0300-\u036f])", r"\1\2", texto.translate(_GREGAS))
    texto = unicodedata.normalize("NFC", texto)
    return re.sub(r"(?<!ma)(ç)(ã o|ã os|õ es)\b", lambda m: m[1] + m[2].replace(" ", ""), texto)


def _com_as_letras_certas(crua):
    mudaram = 0
    for q in crua["questoes"]:
        novo = (letras_certas(q["enunciado"]), [letras_certas(a) for a in q["alternativas"]])
        mudaram += novo != (q["enunciado"], q["alternativas"])
        q["enunciado"], q["alternativas"] = novo
    for texto in crua.get("textos", {}).values():
        novo = letras_certas(texto["conteudo"])
        mudaram, texto["conteudo"] = mudaram + (novo != texto["conteudo"]), novo
    return mudaram


def _alternativas_iguais(alternativas):
    """Duas iguais ("O", "O", "OCH3"): o que as distingue é o desenho da fórmula, que só a imagem mostra."""
    limpas = [" ".join(a.split()) for a in alternativas]
    return "[figura" not in "".join(limpas) and len(set(limpas)) < len(limpas)


_TITULO_MIUDO = re.compile(r"\A\*\*(?=[a-zà-ú])[^*\n]{3,60}(?<![.:;?!,)”])\*\*\n(?=.)")
_PAGINA_SOLTA = re.compile(r"\A\*\*(\d{1,3})(?: [^*\n]{3,40})?\*\*\n(?=.)")


def _sem_o_titulo_miudo(crua):
    """O nome da matéria em versalete chega em minúsculas ("medicina legal") e colado na questão de baixo. E o número da página, em
    negrito no alto da coluna: só quando várias questões da mesma prova começam com um."""
    paginas, mudaram = [q for q in crua["questoes"] if _PAGINA_SOLTA.match(q["enunciado"])], 0
    for q in crua["questoes"]:
        novo = _TITULO_MIUDO.sub("", q["enunciado"])
        if len(paginas) >= 3:
            novo = _PAGINA_SOLTA.sub("", novo)
        q["enunciado"], mudaram = novo, mudaram + (novo != q["enunciado"])
    return mudaram


def _com_o_hifen_impresso(crua, documento, contar):
    """"latino-" no fim de uma linha e "americanos" na outra: a leitura juntou. Mas a mesma prova traz "latino-americanos" inteiro no meio
    de uma linha, e nunca "latinoamericanos": o hífen volta. A palavra que o banco conhece sem hífen ("asfalto") fica como está."""
    if not contar:
        return 0
    folhas = "\n".join(folha.get_text() for folha in documento)
    inteiras = {p.lower() for p in re.findall(r"(?<![\w-])[^\W\d_]{5,}(?![\w-])", folhas)}
    pares = {a.lower() + b.lower(): len(a) for a, b in re.findall(r"(?<![\w-])([^\W\d_]{3,})-([^\W\d_]{3,})(?![\w-])", folhas)}
    tudo = [q["enunciado"] + "\n" + "\n".join(q["alternativas"]) for q in crua["questoes"]] + [t["conteudo"] for t in crua.get("textos", {}).values()]
    nossas = {p.lower() for t in tudo for p in re.findall(r"[^\W\d_]{6,}", t)}
    suspeitas = [p for p in pares if p in nossas and p not in inteiras]
    if not suspeitas:
        return 0
    vezes = contar([_nome(p) for p in suspeitas])
    certas = [p for p in suspeitas if vezes.get(_nome(p), 0) < 20]
    if not certas:
        return 0
    acha, mudaram = re.compile(rf"(?<![\w-])(?:{'|'.join(map(re.escape, certas))})(?![\w-])", re.I), 0

    def certo(texto):
        nonlocal mudaram
        novo = acha.sub(lambda m: f"{m[0][: pares[m[0].lower()]]}-{m[0][pares[m[0].lower()] :]}", texto)
        mudaram += novo != texto
        return novo

    for q in crua["questoes"]:
        q["enunciado"], q["alternativas"] = certo(q["enunciado"]), [certo(a) for a in q["alternativas"]]
    for texto in crua.get("textos", {}).values():
        texto["conteudo"] = certo(texto["conteudo"])
    return mudaram


def _conferir_uma(fontes, banca, caminho, dados, baixadas, arrumar):
    lida = bancas.abrir(caminho)
    impressa = ilegiveis._impressa(fontes, banca, lida["externa"].split(":", 1)[1], baixadas)
    if lida.get("fora") or lida.get("repete"):
        return lida["externa"], {"prova": bancas.conferir(lida)[1], "questoes": {}}, []
    if not impressa.is_file():
        return lida["externa"], {"prova": ["não achei o PDF da prova para conferir"], "questoes": {}}, []
    with leitor.desdobrar(pymupdf.open(impressa)) as documento:
        if not lida.get("com_texto") or not lida.get("gabarito") or not lida.get("questoes"):
            return lida["externa"], {"prova": _por_que_nada(lida, documento, bancas.conferir(lida)[1]), "questoes": {}}, []
        crua = json.loads(Path(caminho).read_text(encoding="utf8")) if arrumar else {"questoes": ()}
        if arrumar and _sem_o_titulo_no_fim(crua) + _sem_a_fonte_no_fim(crua) + _sem_o_logotipo(crua, fontes / banca / "lidas" / "imagens") + _por_as_maiusculas(crua, documento) + _separar_as_coladas(crua, documento) + _com_o_hifen_impresso(crua, documento, _contador(dados)):
            _gravar(caminho, crua)
            lida = bancas.abrir(caminho)
        achado = conferir(lida, documento, banca, _contador(dados), lambda nome: _medida(fontes / banca / "lidas" / "imagens" / nome))
        for volta in range(VOLTAS if arrumar else 0):
            if volta and all(q["cor"] != VERMELHA for q in achado["questoes"].values()):
                break
            if not consertar(caminho, lida, achado, documento, banca, lambda png: recortes._guardar(fontes / banca / "lidas" / "imagens", png), _contador(dados)):
                break
            lida = bancas.abrir(caminho)
            achado = conferir(lida, documento, banca, _contador(dados), lambda nome: _medida(fontes / banca / "lidas" / "imagens" / nome))
    return lida["externa"], achado, bancas.conferir(lida)[0]


def conferir_banca(fontes, banca, dados=None, processos=4, avisar=bancas._calado, so=None, baixadas=None, arrumar=True):
    """Confere as provas lidas da banca que ainda não estão no banco e guarda o resultado em `<fontes>/<banca>/conferencia.json`.

    `dados`: o arquivo do banco, para contar as palavras e saber que provas já entraram; `so`: só estas provas ("vunesp:abc");
    `arrumar`: põe a imagem da prova impressa nas questões que ela conserta (muda as provas lidas, nunca o banco)."""
    fontes, ja = Path(fontes), set()
    if dados:
        with closing(sqlite3.connect(f"file:{dados}?mode=ro", uri=True)) as con:
            ja = {r[0] for r in con.execute("SELECT externa FROM prova WHERE externa LIKE ?", (f"{banca}:%",))}
    todas = bancas.lidas(fontes, banca)
    pedidas = [p for p in todas if (f"{banca}:{_externa(fontes, banca, p)}" in so if so else f"{banca}:{_externa(fontes, banca, p)}" not in ja)]
    resultado, lidas = {}, []
    with ProcessPoolExecutor(processos, mp_context=get_context("spawn")) as grupo:
        futuros = [grupo.submit(_uma, fontes, banca, p, str(dados) if dados else None, baixadas, arrumar) for p in pedidas]
        for n, futuro in enumerate(futuros, 1):
            externa, achado, aceitas = futuro.result()
            resultado[externa] = achado
            lidas.append((externa, aceitas))
            if n % 20 == 0:
                avisar(n / len(futuros), f"Conferindo: {n} de {len(futuros)} provas")
    _cruzar(resultado, lidas)
    guardado = fontes / banca / ARQUIVO
    antes = json.loads(guardado.read_text(encoding="utf8")) if guardado.is_file() else {}
    existem = {f"{banca}:{_externa(fontes, banca, p)}" for p in todas}
    juntos = {k: v for k, v in {**antes, **json.loads(json.dumps(resultado))}.items() if k in existem}
    for externa, motivo in _de_fora(fontes / banca).items():
        if externa in juntos and motivo not in juntos[externa]["prova"]:
            juntos[externa]["prova"].append(motivo)
    guardado.write_text(json.dumps(juntos, ensure_ascii=False, indent=1), encoding="utf8")
    return {k: juntos[k] for k in resultado}


def _de_fora(pasta):
    arquivo = pasta / DE_FORA
    return json.loads(arquivo.read_text(encoding="utf8")) if arquivo.is_file() else {}


def deixar_de_fora(fontes, banca, externas, motivo):
    """Um lote que não ficou bom depois de três tentativas: as provas dele não entram, mesmo as que passaram na conferência, até alguém
    as tirar de `<fontes>/<banca>/de-fora.json`."""
    pasta = Path(fontes) / banca
    (pasta / DE_FORA).write_text(json.dumps(_de_fora(pasta) | dict.fromkeys(externas, motivo), ensure_ascii=False, indent=1), encoding="utf8")
    achados = guardada(fontes, banca) or {}
    for externa in externas:
        achado = achados.setdefault(externa, {"prova": [], "questoes": {}})
        if motivo not in achado["prova"]:
            achado["prova"].append(motivo)
    (pasta / ARQUIVO).write_text(json.dumps(achados, ensure_ascii=False, indent=1), encoding="utf8")


def _externa(fontes, banca, caminho):
    return str(caminho.relative_to(fontes / banca / "lidas"))[: -len(".json")]


def _cruzar(resultado, lidas):
    """Marca de vermelho a questão cuja resposta não bate com a da mesma questão em outra prova; se são muitas, a prova toda."""
    diferentes, iguais = respostas_diferentes(lidas)
    for externa, questoes in diferentes.items():
        for numero, (daqui, de_la, outra) in questoes.items():
            q = resultado[externa]["questoes"].get(numero)
            if q:
                q["motivos"].append(["gabarito", f"aqui é {daqui}, e em {outra} é {de_la}"])
                q["cor"] = VERMELHA
        if len(questoes) >= 3 and len(questoes) > iguais[externa]:
            resultado[externa]["prova"].append(f"o gabarito parece ser de outra prova: {len(questoes)} respostas não batem com as mesmas questões em outras provas")


def cores(achado):
    """{cor: quantas questões} de uma prova conferida."""
    return Counter(q["cor"] for q in achado["questoes"].values())


def tirar_as_vermelhas(achado, questoes):
    """(as questões que podem entrar, os motivos das que ficam), pela conferência guardada da prova."""
    if achado["prova"]:
        return [], list(achado["prova"])
    ficam, motivos = [], []
    for q in questoes:
        dela = achado["questoes"].get(str(q["numero"]))
        if dela and dela["cor"] == VERMELHA:
            motivos.append(f"questão {q['numero']}: " + "; ".join(por_extenso(m) for m in dela["motivos"]))
        else:
            ficam.append(q)
    return ficam, motivos


def por_extenso(motivo):
    tipo, detalhe = motivo
    return TIPOS[tipo] + (f" ({detalhe})" if detalhe else "")


def guardada(fontes, banca):
    """{externa: o que a conferência achou}, ou None se a banca nunca passou por ela."""
    arquivo = Path(fontes) / banca / ARQUIVO
    return json.loads(arquivo.read_text(encoding="utf8")) if arquivo.is_file() else None
