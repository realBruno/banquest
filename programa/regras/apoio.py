"""O texto de apoio ligado a questões que não são dele.

As provas trazidas do projeto anterior têm dois defeitos:

- o texto de um grupo de questões ficou ligado às questões seguintes, até o fim da prova (`de_fora`);
- em provas do Cebraspe, a parte básica inteira ficou colada antes do comando da parte específica
  (`cortar_colados`).

Na dúvida, a questão continua com o texto: texto a mais atrapalha menos que texto que falta.
"""

import re
from collections import Counter

LINGUA = {"Língua Portuguesa", "Literatura", "Língua Inglesa", "Língua Espanhola", "Língua Francesa", "Linguística"}
PASSO = 5  # quantas questões seguidas podem não citar o texto e ainda ser dele
POUCAS = 5  # até aqui, só solta quando o texto diz de quais questões ele é
MUITAS = 12  # acima disso, o texto quase nunca é de todas
COPIA = 9  # letras: a partir daqui, um trecho igual ao do texto é cópia dele
REPETIDA = 4  # em tantas questões, um trecho igual é rodapé da prova, e não cópia do texto
JANELA = 30  # letras seguidas iguais, quando o trecho tem cortes ou palavras trocadas
CERTEZA = 0.7  # da matéria dada pelo classificador; abaixo disso ela não serve de prova

_GENERO = r"(?:texto|trecho|fragmento|excerto|tirinha|charge|poema|tira|cartum|passagem|text|passage)"
# A questão traz o seu próprio texto: "Leia o texto a seguir".
_PROPRIO = re.compile(
    rf"\b{_GENERO}s?\s+(?:(?:\w+\s+){{0,3}})?(?:a seguir|abaixo|seguintes?|below)|\bseguintes? {_GENERO}"
    rf"|\b(?:leia|considere|observe|analise|read) (?:o|a|os|as|the)?\s*{_GENERO}", re.I)  # fmt: skip
# "O texto da Constituição" não é o texto de apoio.
_DE_LEI = r"(?!\s+(?:constitucional|legal|normativo|d[aoe]s?\s+(?:constitui|lei|cf\b|decreto|resolu|c[óo]digo|estatuto|emenda|conven|norma|art)))"
_CITA = re.compile(
    r"\b(?:n?[oa]s?|d[oa]s?|a[oa]s?|à|pel[oa]|este|esse|deste|desse|neste|nesse|the|this|del?|el|al|le|du|segundo|conforme)\s+"
    r"(?:primeiro |segundo |terceiro |último |passage |second |first |last )?"
    rf"(?:textos?{_DE_LEI}|poema|cr[ôo]nica|tirinha|tira|charge|cartum|text|passage|article|paragraph|autora?s? d[oe] texto|texte)\b"
    r"|\btexto\s+(?:[IVX]+|\d)\b|\blinhas? \d+|\blines? \d+|\bl\. ?\d+|[^\W\d_][”\"*_\]]*,? (?:par[áa]grafo )?§ ?\d+\b(?! ?[ºo°])", re.I)  # fmt: skip
_CITA_DE_LEVE = re.compile(
    r"\b(?:textos?|autora?|narrador|cronista|poeta|eu l[íi]rico|par[áa]grafos?|text|paragraph|author|passage|article|according to)\b", re.I)
# "O trecho a seguir, extraído do texto": traz um trecho, mas do texto de apoio.
_TIRADO = re.compile(r"\b(?:transcrit|extra[íi]d|retirad|destacad|modificad|reescrit|adaptad)[oa]s?\s+d[oa]s?\s+(?:texto|poema|cr[ôo]nica)", re.I)
# "Considerando o mesmo quadro", "O dado citado": continua a questão anterior.
_CONTINUA = re.compile(
    r"\bmesm[oa]s?\b|\b(?:supra)?(?:citad|mencionad|referid|apresentad|descrit|exibid|mostrad|retratad|ilustrad|anterior)(?:[oa]s?|es)?\b"
    r"|\bacima\b|\bess[ea]s?\b|\b[dn]ess[ea]s?\b|\bainda\b|\bap[óo]s o\b|\b(?:à|a|da|do) paciente\b", re.I)  # fmt: skip
_ENTRE_ASPAS = re.compile(r"[“\"‘]([^”\"’]{6,300})[”\"’]|(?<!\*)\*([^*]{6,300})\*(?!\*)")
_NUMERO = r"(?:n[úu]meros?\s*|n\.?\s*[ºo°]s?\s*|n\^\(os\)\s*)?\d{1,3}"
_ALCANCE = re.compile(rf"\bquest(?:ões|oes|ão|ao)\s+(?:de\s+)?({_NUMERO}(?:\s*(?:,|e|a|ao|à|até|-|–)\s*{_NUMERO})*)(?!\s*[%\d])", re.I)
_POR_EXTENSO = {"duas": 2, "três": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10}
_QUANTAS = re.compile(
    r"\b(?:(duas|três|quatro|cinco|seis|sete|oito|nove|dez)\s+(?:pr[óo]ximas\s+questões|questões\s+(?:a seguir|seguintes))"
    r"|pr[óo]ximas\s+(duas|três|quatro|cinco|seis|sete|oito|nove|dez)\s+questões)", re.I)  # fmt: skip


def _letras(texto):
    """Só as letras, para achar um trecho apesar do hífen de quebra, da pontuação e do número das linhas."""
    return re.sub(r"[\W\d_]+", "", texto.lower())


def _trechos(enunciado, alternativas):
    """Os pedaços entre aspas ou em itálico, que podem ser cópia do texto."""
    tudo = re.sub(r"__|\*\*", "", " ".join([enunciado, *alternativas]))
    trechos = (_letras(a or b) for a, b in _ENTRE_ASPAS.findall(tudo))
    return [t for t in trechos if len(t) >= COPIA]


def alcance(conteudo, primeira):
    """Os números das questões, quando o próprio texto diz ("para responder às questões de 5 a 8"), ou None.
    `primeira`: o menor número entre as questões ligadas a ele."""
    comeco = re.sub(r"[*_]+", "", conteudo[:400])
    m = _ALCANCE.search(comeco)
    if m:
        pedacos = re.findall(r"(a|ao|à|até|-|–)?\s*(?:n[^\d\s]*\s*)?(\d{1,3})", re.sub(r"\s+", " ", m[1]), re.I)
        numeros = set()
        anterior = None
        for ligacao, n in pedacos:
            n = int(n)
            if ligacao and anterior is not None and anterior < n:
                numeros.update(range(anterior, n + 1))
            numeros.add(n)
            anterior = n
        return numeros
    m = _QUANTAS.search(comeco)
    if m:
        return set(range(primeira, primeira + _POR_EXTENSO[(m[1] or m[2]).lower()]))
    return None


def _copiado(trecho, letras_do_texto):
    """O trecho está no texto, inteiro ou com cortes ("O Brasil [...] é")?"""
    return trecho in letras_do_texto or any(
        trecho[k : k + JANELA] in letras_do_texto for k in range(0, len(trecho) - JANELA + 1, JANELA // 3))


def _ligacao(enunciado, alternativas, letras_do_texto):
    """Quanto a questão fala do texto: 3 copia um trecho dele, 2 cita, 1 cita de leve, 0 nada."""
    if any(_copiado(t, letras_do_texto) for t in _trechos(enunciado, alternativas)):
        return 3
    limpo = re.sub(r"\*+|__", "", " ".join([enunciado, *alternativas]))
    if _TIRADO.search(limpo):
        return 2
    if _PROPRIO.search(limpo):
        return 0
    return 2 if _CITA.search(limpo) else 1 if _CITA_DE_LEVE.search(limpo) else 0


def _sem_aspas(questoes, letras_do_texto):
    """Os códigos das questões que copiam um pedaço do texto sem usar aspas. A frase que está em várias
    questões do grupo não conta: é rodapé da prova ("As respostas poderão sofrer alteração")."""
    copiam = {}
    for q in questoes:
        for parte in (q["enunciado"], *q["alternativas"]):
            letras = _letras(parte)
            for k in range(0, len(letras) - JANELA + 1, JANELA // 3):
                if letras[k : k + JANELA] in letras_do_texto:
                    lugar = letras_do_texto.index(letras[k : k + JANELA]) // JANELA
                    copiam.setdefault(lugar, set()).add(q["codigo"])
    return {codigo for codigos in copiam.values() if len(codigos) < REPETIDA for codigo in codigos}


def de_fora(questoes, conteudo):
    """Das questões ligadas ao texto, os códigos das que não são dele.

    questoes: dicts com codigo, numero, materia, chance (None: classificação conferida), enunciado e alternativas.
    """
    if not questoes:
        return []
    letras_do_texto = _letras(conteudo)
    qs = [dict(q, liga=_ligacao(q["enunciado"], q["alternativas"], letras_do_texto),
               proprio=bool(_PROPRIO.search(re.sub(r"[*_]+", "", q["enunciado"]))),
               continua=bool(_CONTINUA.search(q["enunciado"][:120]))) for q in questoes]  # fmt: skip
    numeros = sorted({q["numero"] for q in qs})

    sem_aspas = _sem_aspas(qs, letras_do_texto)
    dele = alcance(conteudo, numeros[0])
    if dele is not None and numeros[0] in dele:
        # Fora do alcance, só fica a questão que copia um trecho inteiro do texto, ou a que vem logo
        # depois dele, o cita e copia sem aspas (o aviso às vezes erra a conta).
        while any(q["numero"] == max(dele) + 1 and q["liga"] >= 2 and q["codigo"] in sem_aspas for q in qs):
            dele.add(max(dele) + 1)
        return [q["codigo"] for q in qs if q["numero"] not in dele
                and not any(t in letras_do_texto for t in _trechos(q["enunciado"], q["alternativas"]))]
    if len(qs) <= POUCAS:
        return []

    for q in qs:
        if q["codigo"] in sem_aspas:
            q["liga"] = 3
    muitas = len(qs) > MUITAS
    lugar = {n: i for i, n in enumerate(numeros)}
    por_numero = {n: [q for q in qs if q["numero"] == n] for n in numeros}
    do_comeco = {q["materia"] for q in qs if lugar[q["numero"]] < 2}
    ultima = -1  # até onde vai a fila de questões que falam do texto
    for i, n in enumerate(numeros):
        if muitas and do_comeco & LINGUA and i - ultima > 1:
            for q in por_numero[n]:  # em prova de português, quem é de outra matéria e só diz "o texto", longe da fila, fala de outro
                if q["liga"] == 2 and q["materia"] not in do_comeco | LINGUA and (q["chance"] is None or q["chance"] >= CERTEZA):
                    q["liga"] = 1
        fala = any(q["liga"] >= 2 or (q["liga"] == 1 and (q["materia"] in LINGUA or q["materia"] in do_comeco)) for q in por_numero[n])
        segue = i - ultima == 1 and ultima >= 0 and any(q["continua"] and not q["proprio"] for q in por_numero[n])
        if (fala and i - ultima <= PASSO) or segue:
            ultima = i
    materias = {q["materia"] for q in qs if lugar[q["numero"]] <= max(ultima, 2 if muitas else 0)}
    lingua = bool(materias & LINGUA)

    def mesma_materia(q):
        return q["materia"] in materias or (lingua and q["materia"] in LINGUA)

    fora, acabou = [], False
    for n in numeros[ultima + 1 :]:
        perto = not acabou and lugar[n] - ultima <= PASSO

        def fica(q):
            if q["liga"] >= 2:
                return not muitas or lingua or ultima < 0 or q["materia"] in materias
            if not muitas:
                return not acabou and (mesma_materia(q) or (q["chance"] is not None and q["chance"] < CERTEZA))
            if not lingua and ultima >= 0:
                return False
            return perto and (q["materia"] in LINGUA if lingua else mesma_materia(q)) and not (q["proprio"] and q["liga"] < 3)

        saem = [q["codigo"] for q in por_numero[n] if not fica(q)]
        fora += saem
        if len(saem) * 2 >= len(por_numero[n]):
            acabou = True
    return fora


def dono(enunciado, alternativas, textos, minimo=25):
    """Entre os textos da mesma prova ({id: conteudo}), o de onde a questão copia um trecho comprido.
    None quando nenhum serve ou quando mais de um serve."""
    trechos = [t for t in _trechos(enunciado, alternativas) if len(t) >= minimo]
    if not trechos:
        return None
    achados = [t for t, conteudo in textos.items() if any(x in _letras(conteudo) for x in trechos)]
    return achados[0] if len(achados) == 1 else None


# ---------- a parte básica colada ----------

COLADO = 12_000  # letras: nenhum texto de apoio de verdade chega perto disso
_FIM = 40  # quantas letras do fim da parte básica servem para reconhecê-la
_FIGURA = re.compile(r"\[figura (\d+)\]", re.I)


def cortar_colados(textos):
    """Tira a parte básica da prova colada antes do texto da parte específica.

    A mesma parte básica está em vários textos (um para cada cargo): ela acaba onde acaba o primeiro
    bloco que se repete. textos: {id: conteudo}. Devolve {id: (conteudo novo, [figuras que ficam])}, com
    as figuras pela ordem antiga (0 é a primeira).
    """
    grandes = {t: c for t, c in textos.items() if len(c) >= COLADO}
    fins = Counter(re.sub(r"\s+", "", c.split("\n\n")[0])[-_FIM:] for c in grandes.values())
    fins = [re.compile(r"\s*".join(map(re.escape, f))) for f, vezes in fins.items() if vezes > 1]
    saida = {}
    for t, c in grandes.items():
        achados = [m.end() for f in fins for m in f.finditer(c)]
        novo = c[max(achados) :].strip() if achados else ""
        if not novo:
            continue
        figuras = sorted({int(n) - 1 for n in _FIGURA.findall(novo)})
        novo = _FIGURA.sub(lambda m: f"[figura {figuras.index(int(m[1]) - 1) + 1}]", novo)
        saida[t] = (novo, figuras)
    return saida
