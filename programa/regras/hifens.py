"""O hífen de fim de linha que ficou dentro da palavra: "pú-blica" volta a ser "pública".

Ao juntar as linhas do PDF não dá para saber se o hífen é da palavra ("sexta-feira", "refere-se") ou
da quebra de linha. Decide-se pelas palavras do banco: junta quando a palavra inteira existe nele e a
forma com hífen não está na lista das que têm hífen de verdade (com_hifen.txt).
"""

import re
from collections import Counter
from pathlib import Path

from programa.regras.texto import chave

MINIMO = 3  # em quantas questões a palavra inteira precisa aparecer
MINIMO_CURTA = 200  # quando um dos pedaços é curto ("a-tividade") ou é prefixo ("contra-tos")
PREFIXOS = set("""infra contra extra auto anti micro macro inter sub sobre pre pos supra ultra semi multi mini mega
    super hiper hipo omni vaso vice ex co re pro neo pan circum bio socio eletro foto tele geo hidro termo radio psico neuro cardio
    imuno intra trans poli mono retro proto pseudo arqui ante mal bem alem aquem recem nao sem""".split())
_COM_HIFEN = re.compile(r"(?<![^\W\d_])(?<!-)(?![IVX]+-)([^\W\d_]+)-([^\W\d_]+)(?!-)(?![^\W\d_])")
# "enquan- to": a linha acabou no hífen e o espaço sobrou. "pré- e pós-operatório" fica como está, e
# "II- os documentos" também: ali o traço separa o número do item. "I-v; II-f" (o item I é verdadeiro) nunca é quebra de linha.
_COM_ESPACO = re.compile(r"(?<![^\W\d_])(?![IVXivx]+-)([^\W\d_]{2,})- (?!(?:ou|nem|para|como)\b)([^\W\d_]{2,})(?![^\W\d_])")
_DEPOIS_DO_HIFEN = re.compile(r"(?:se|me|te|lhes?|l[oa]s?|feiras?)$", re.I)  # "refere-se", "quinta-feira"
_VERBO_E_PRONOME = re.compile(r"[áéíóúâêô]-(l[oa]s?|se|me|te|nos|vos|lhes?)$", re.I)  # "vê-la", "dá-se"

# "tor-nando-se": o primeiro hífen é da quebra de linha, e o segundo é do pronome. Em "dar-se-lhe" os dois são de pronome.
_PRONOMES = "se|me|nos|vos|lhes?|[ao]s?|[ln][ao]s?"
_COM_PRONOME = re.compile(rf"(?<![^\W\d_])(?<!-)([^\W\d_]{{2,}})-(?!(?:{_PRONOMES})-)([^\W\d_]{{2,}})-({_PRONOMES})(?!-)(?![^\W\d_])")
MINIMO_COM_PRONOME = 20  # em quantas questões (ou vezes, com o banco à mão) aparece a palavra sem o pronome


def _das_que_tem():
    global _lista
    if _lista is None:
        _lista = set((Path(__file__).parent / "com_hifen.txt").read_text(encoding="utf8").split())
    return _lista


_lista = None


def pares(texto):
    """As palavras com um hífen no meio que podem ser quebra de linha, em minúsculas."""
    saida = set()
    for m in _COM_HIFEN.finditer(texto or ""):
        palavra = m[0].lower()
        if m[2] == m[2].lower() and not _VERBO_E_PRONOME.search(palavra) and palavra not in _das_que_tem():
            saida.add(palavra)
    return saida


_SUBLINHADO_PARTIDO = re.compile(r"(?<=\w)-__ __(?=[^\W\d_])")  # "__o transporte públi-__ __co__": um sublinhado em duas linhas


def juntar(textos, frequencia):
    """Os textos sem os hífens de quebra de linha. `frequencia(palavras)`: {palavra: em quantas questões do
    banco}, com as palavras sem acento e em minúsculas."""
    textos = [_SUBLINHADO_PARTIDO.sub("- ", t or "") for t in textos]
    if any(_COM_PRONOME.search(t) for t in textos):
        partidas = {chave(m[1] + m[2]) for t in textos for m in _COM_PRONOME.finditer(t) if m[2] == m[2].lower()}
        pedacos = {chave(m[k]) for t in textos for m in _COM_PRONOME.finditer(t) for k in (1, 2)}
        delas = frequencia(sorted(partidas | pedacos))
        textos = [_COM_PRONOME.sub(lambda m: _com_pronome(m, lambda p: delas.get(chave(p), 0)), t) for t in textos]
    achados = set()
    for t in textos:
        achados |= pares(t)
        for m in _COM_ESPACO.finditer(t):
            achados |= pares(f"{m[1]}-{m[2]}")
    if not achados:
        return [_COM_ESPACO.sub(lambda m: _sem_o_espaco(m, ()), t) for t in textos]
    inteira = {p: chave(p.replace("-", "")) for p in achados}
    vezes = frequencia(sorted(set(inteira.values())))

    def quebrada(p):
        a, b = p.split("-")
        curta = min(len(a), len(b)) <= 2 or chave(a) in PREFIXOS
        return vezes.get(inteira[p], 0) >= (MINIMO_CURTA if curta else MINIMO)

    quebradas = {p for p in achados if quebrada(p)}
    textos = [_COM_ESPACO.sub(lambda m: _sem_o_espaco(m, quebradas), t) for t in textos]
    return [_COM_HIFEN.sub(lambda m: m[1] + m[2] if m[0].lower() in quebradas and m[2] == m[2].lower() else m[0], t) for t in textos]


def _com_pronome(m, vezes):
    """"tor-nando-se" vira "tornando-se", se a palavra existe e um dos pedaços quase não aparece sozinho. `vezes(palavra)`."""
    inteira = vezes(m[1] + m[2]) if m[2] == m[2].lower() else 0
    return f"{m[1]}{m[2]}-{m[3]}" if inteira >= MINIMO_COM_PRONOME and inteira > 3 * min(vezes(m[1]), vezes(m[2])) else m[0]


def _sem_o_espaco(m, quebradas):
    """"enquan- to" vira "enquanto"; "refere- se" e "quinta- feira" perdem só o espaço; o resto fica."""
    ligada = f"{m[1]}-{m[2]}"
    if m[2] == m[2].lower() and ligada.lower() in quebradas:
        return m[1] + m[2]
    return ligada if ligada.lower() in _das_que_tem() or _DEPOIS_DO_HIFEN.match(m[2]) else m[0]


def do_banco(con):
    """A `frequencia` tirada do índice da busca. Guarda o que já contou."""
    con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp.busca_palavras USING fts5vocab(main, questao_busca, row)")
    guardadas = {}

    def frequencia(palavras):
        faltam = [p for p in palavras if p not in guardadas]
        for k in range(0, len(faltam), 500):
            parte = faltam[k : k + 500]
            achadas = dict(con.execute(
                f"SELECT term, doc FROM temp.busca_palavras WHERE term IN ({','.join('?' * len(parte))})", parte).fetchall())  # fmt: skip
            guardadas.update({p: achadas.get(p, 0) for p in parte})
        return {p: guardadas[p] for p in palavras}

    return frequencia


# ---------- o banco inteiro de uma vez ----------
#
# Com o banco todo à mão dá para contar as palavras com acento ("co-ré" não se confunde com "core") e
# comparar as duas formas: "infra-estrutura" (grafia antiga) aparece muitas vezes com o hífen, "in-troduziu"
# quase nunca.

PALAVRA = 40  # vezes no banco para um pedaço contar como palavra ("grama", e não "gramação")
RARA = 5  # o mesmo, para o segundo pedaço de uma palavra composta ("anti-arrítmicos", "espino-talâmico")
VEZES_MAIS = 10  # a palavra inteira aparece ao menos tantas vezes mais que a com hífen
VEZES_MAIS_DUAS = 20  # quando os dois pedaços são palavras ("con-tratos", mas "check-list")
CONHECIDA = 20  # vezes no banco para a forma com hífen contar como palavra ("teórico-metodológico")
COM_PREFIXO = (1000, 100)  # prefixo mais palavra ("inter-esse", mas "auto-avaliação"): vezes, vezes mais
_TRACO = "[-\u2010\u2011]"
_UMA = re.compile(r"[^\W\d_]+")
_LIGADA = re.compile(rf"(?<![^\W\d_])(?<!{_TRACO})([^\W\d_]+){_TRACO}([^\W\d_]+)(?!{_TRACO})(?![^\W\d_])")
_SOLTA = re.compile(rf"(?<![^\W\d_])(?<!{_TRACO})([^\W\d_]{{2,}}){_TRACO}(?:[ \t]|\n)([^\W\d_]{{2,}})(?!{_TRACO})(?![^\W\d_])")
_MACIO = re.compile("(?<=[^\\W\\d_])\u00ad\\s?(?=[^\\W\\d_])")  # hífen que só aparece na quebra
# "infl uência", "obti do", "relaçã o": depois da ligadura (fi, fl, ti) ou do acento, o PDF deixou um espaço dentro da palavra.
PARTIDA = re.compile(r"(?<![^\W\d_])(?<!-)([^\W\d_]*(?:f[fil]|ti|ft|ã|õ|ç))[ \t]([^\W\d_]+)(?!-)(?![^\W\d_])", re.I)
VEZES_MAIS_PARTIDA = 10  # a palavra inteira, em vezes mais que o primeiro pedaço ("anfitriã o" pode ser duas palavras)
_ROMANO = re.compile(r"[ivx]+$", re.I)
_VI_A = re.compile(r"[ií]-[oa]s?$", re.I)  # "vi-a": verbo e pronome, e não "via"
_FI_LO = re.compile(r"-l[oa]s?$", re.I)  # "fi-lo" fica; "Pau-lo" junta
_NUNCA_COM_HIFEN = {"pre", "pro"}  # sem acento não é prefixo com hífen: "pre-paradas"
_COMUNS = {"co", "ex", "re", "pan", "mal", "bem", "nao", "sem"}  # também são começo de muita palavra
# A questão é sobre a escrita: ali o hífen pode ser a própria pergunta.
SOBRE_A_ESCRITA = re.compile(
    r"h[íi]fen|s[íi]lab|sil[áa]b|translinea|ortogr|\bgraf(?:ia|ad)|acentua|prefix|sufix|\bradica(?:l|is)\b|ditong|hiato|d[íi]grafo"
    r"|encontros? (?:voc[áa]lic|conson)|fonema|fon[ée]tic|morfema|justaposi|aglutina|forma[çc][ãa]o d[ae]s? palavras?"
    r"|separa[çc][ãa]o das palavras|escrit[ao]s? (?:corret|incorret|de (?:forma|modo|maneira))", re.I)  # fmt: skip


# Nestas, qualquer palavra com hífen pode ser o assunto.
SOBRE_O_HIFEN = re.compile(r"h[íi]fen|s[íi]lab|sil[áa]b|translinea|divis[ãa]o|dividid|separa[çcd]|partid[ao]s? (?:corret|em)|tra[çc]o de uni[ãa]o", re.I)


def da_escrita(contas, textos):
    """Os textos da questão sobre a escrita ([enunciado, *alternativas]) sem os hífens de quebra de linha que estão no meio das
    frases. Fica o que pode ser exemplo: a palavra entre aspas ou marcada, a da alternativa curta e a que a questão também
    traz inteira ("“poucos”, dividida em pou-cos")."""
    if SOBRE_O_HIFEN.search(" ".join(textos)):
        return [contas.ligar(t) for t in textos]
    inteiras = {m[0].lower() for t in textos for m in _UMA.finditer(_LIGADA.sub(" ", t))}

    def exemplo(m):
        antes, depois = m.string[: m.start()][-1:], m.string[m.end() :][:1]
        return (m[1] + m[2]).lower() in inteiras or antes in tuple("“\"'‘*_") or depois in tuple("”\"'’*_")

    return [contas.juntar(t, exemplo) if k == 0 or len(t.split()) > 4 else contas.ligar(t) for k, t in enumerate(textos)]


class Contas:
    """Quantas vezes cada palavra aparece no banco, inteira e com hífen, com os acentos."""

    def __init__(self):
        self.inteiras, self.com_hifen, self._guardadas = Counter(), Counter(), {}

    def somar(self, texto):
        if not texto:
            return
        self.inteiras.update(m[0].lower() for m in _UMA.finditer(_LIGADA.sub(self._ligada, texto)))

    def _ligada(self, m):
        self.com_hifen[f"{m[1]}-{m[2]}".lower()] += 1
        return " "

    def quebrada(self, a, b):
        """O hífen entre `a` e `b` (em minúsculas) é da quebra de linha?"""
        if (a, b) not in self._guardadas:
            self._guardadas[a, b] = self._quebrada(a, b)
        return self._guardadas[a, b]

    def _quebrada(self, a, b):
        ligada = f"{a}-{b}"
        inteira = self.inteiras[a + b]
        vezes_mais = inteira / max(1, self.com_hifen[ligada])
        if inteira < MINIMO or vezes_mais < VEZES_MAIS or ligada in _das_que_tem() or _VERBO_E_PRONOME.search(ligada):
            return False
        if len(b) < 2 or (len(a) < 2 and (chave(a) not in "aeiou" or len(b) < 4)):  # "V-rms", "a-tividade"
            return False
        if _VI_A.search(ligada):
            return False
        muito = inteira >= COM_PREFIXO[0] and vezes_mais >= COM_PREFIXO[1]
        if _FI_LO.search(ligada) and self.inteiras[a] >= PALAVRA:
            return muito
        prefixo = chave(a)
        if prefixo in _NUNCA_COM_HIFEN:
            return self.inteiras[b] < PALAVRA or (inteira >= PALAVRA and vezes_mais >= PALAVRA)
        if prefixo in PREFIXOS and self.inteiras[b] >= (PALAVRA if prefixo in _COMUNS else RARA):
            return muito
        if a.endswith("o") and len(a) >= 4 and len(b) >= 5 and self.inteiras[b] >= RARA:  # "hemato-encefálica"
            return muito
        if min(len(a), len(b)) <= 2 or (self.inteiras[a] >= PALAVRA and self.inteiras[b] >= PALAVRA):
            return inteira >= VEZES_MAIS_DUAS and vezes_mais >= VEZES_MAIS_DUAS
        return True

    def _da_palavra(self, a, b):
        """O hífen é da palavra, e só o espaço sobrou ("quinta- feira", "refere- se")?"""
        ligada = f"{a}-{b}"
        return ligada in _das_que_tem() or self.com_hifen[ligada] >= CONHECIDA

    def ligar(self, texto):
        """O texto sem o espaço que o PDF deixou dentro da palavra ("infl uência")."""

        def ligada(m):
            a, b = m[1].lower(), m[2].lower()
            inteira = self.inteiras[a + b]
            mesma_caixa = m[2] == m[2].upper() if len(a) > 1 and m[1] == m[1].upper() else m[2] == b and m[1][1:] == a[1:]
            um, outro = self.inteiras[a], self.inteiras[b]
            if a in ("fi", "fl"):  # não são palavras
                certa = inteira >= CONHECIDA
            elif a == "ti":  # é ("para ti mesmo"): só com um resto que não é palavra ("ti po")
                certa = inteira >= CONHECIDA and inteira >= VEZES_MAIS_PARTIDA * outro
            else:
                certa = inteira >= CONHECIDA and inteira >= VEZES_MAIS_PARTIDA * um or inteira >= RARA and max(um, outro) <= inteira
            return m[1] + m[2] if mesma_caixa and certa else m[0]

        return PARTIDA.sub(ligada, texto) if texto else texto

    def juntar(self, texto, fica=None):
        """O texto sem os hífens de quebra de linha. `fica(m)`: a palavra achada que não se mexe."""
        if not texto:
            return texto

        def ligada(m):
            if fica and fica(m):
                return m[0]
            mesma_caixa = m[2] == m[2].lower() or (len(m[1]) > 1 and m[0] == m[0].upper() and len(m[0]) >= 7)
            return m[1] + m[2] if mesma_caixa and self.quebrada(m[1].lower(), m[2].lower()) else m[0]

        def solta(m):
            a, b = m[1].lower(), m[2].lower()
            if m[2] != b or _ROMANO.match(a) or fica and fica(m):
                return m[0]
            if self.quebrada(a, b) and self.com_hifen[f"{a}-{b}"] < self.inteiras[a + b]:
                return m[1] + m[2]
            return f"{m[1]}-{m[2]}" if self._da_palavra(a, b) else m[0]

        def com_pronome(m):
            return m[0] if fica and fica(m) else _com_pronome(m, lambda p: self.inteiras[p.lower()])

        return _COM_PRONOME.sub(com_pronome, _LIGADA.sub(ligada, _SOLTA.sub(solta, self.ligar(_MACIO.sub("", texto)))))
