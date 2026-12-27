"""O texto de apoio que a leitura achou, mas não ligou a todas as questões que o citam.

- Depois das questões de um trecho ("Leia o trecho a seguir para responder às questões 5 e 6"), a prova volta ao texto principal.
- O texto que nenhuma questão recebeu, seguido de questões que citam um texto e não têm nenhum, é o delas.
- O texto grudado no enunciado da primeira questão, quando as seguintes o citam, passa a ser de todas.

Só entra a questão que cita o texto e não traz o seu ("Leia a frase a seguir").
"""

import re

# Cita um texto que está fora da questão: "no texto", "segundo parágrafo", "linha 12", "in the text".
CITA_O_TEXTO = re.compile(
    r"\b(?:d?[eo]ste|n[eo]ste|d[eo]sse|n[eo]sse|[dn]?o|ao|pelo) texto\b(?! (?:constituciona|lega|da? (?:lei|constitui|c[óo]digo|art|s[úu]mula)|do (?:art|c[óo]digo|documento|editor)|normativ|original|abaixo|a seguir|seguinte|digitado|selecionado|sujeito))"
    r"|\bautora? do texto\b|\bthe (?:text|passage)\b(?! (?:below|box|file))|\b(?:primeiro|segundo|terceiro|quarto|quinto|[úu]ltimo|\d+[º°]) par[áa]grafo (?:do texto|,)"
    r"|\((?:linhas?|l\.|ℓ\.?|lines?) ?\d+", re.I)  # fmt: skip
# Só vale numa prova de língua: em Direito, "o autor" é o da ação, e o "primeiro parágrafo" é o do artigo.
_NA_LINGUA = re.compile(r"\b(?:autora?|narradora?|cronista|eu l[íi]rico|poeta|entrevistad[oa]|author|writer|cr[ôo]nica|poema|reportagem)\b|\b(?:primeiro|segundo|terceiro|quarto|quinto|sexto|[úu]ltimo|\d+[º°]) par[áa]grafo|\bparagraph\b", re.I)
_LINGUA = re.compile(r"b[áa]sicos|gerais|portugu|l[íi]ngua|ingl|espanh|interpreta|gram[áa]tic|english", re.I)
TRAZ_O_SEU = re.compile(
    r"\b(?:leia|observe|considere|considerando|analise|read|lea|examine|veja)\b.{0,60}\b(?:textos?|trechos?|fragmentos?|frases?|per[íi]odos?|text|passage|sentences?|charge|tira|tirinha|quadrinhos?|poemas?|estrofes?|versos|poem|a seguir|abaixo|seguintes?)\b"
    r"|\btextos? (?:a seguir|abaixo|seguintes?)|\blacunas do (?:texto|trecho)|\b(?:frase|trecho|per[íi]odo)s? (?:a seguir|abaixo)|_{3}|\[figura"
    r"|\b(?:word|writer|excel|powerpoint|outlook|libreoffice|broffice|editor de textos?)\b", re.I)  # fmt: skip
# Instrução ou proposta de redação não é texto de apoio de questão nenhuma.
_NAO_SERVE = re.compile(r"rigorosamente observados|limites? m[íi]nimo|n[ãa]o assine|folha de respostas|s[óo] ser[áa] permitido|\A.{0,300}\breda[çc][ãa]o\b", re.I | re.S)
_FONTE = re.compile(r"^\W*\(.{8,}\)\W*$|\badaptad[oa]\W*$|\bacesso em\b.{0,40}$|\bdispon[íi]vel em\b", re.I)
_NOME = re.compile(r"\b[Tt]e?xto\W+((?=\w*\d)[A-Z0-9]{4,}(?:-[IVX]+)?|[IVX]{1,4}|\d{1,2})\b")  # "texto CG1A1CCC", "texto 3A3-III", "texto II"
_FAIXA = re.compile(r"\b(?:quest(?:[õo]es|ions)|itens|items|preguntas)\b\D{0,30}(\d{1,3})\s*(?:a|e|to|and|through|até|ao?s?|-|–)\s*(\d{1,3})\b", re.I)
_DO_INGLES = frozenset("the of and to is in it that according by was are for with which".split())
_DO_PORTUGUES = frozenset("de que o e do da um uma os em no na para com não se é".split())
LONGO, PERTO = 800, 4


def cita(q):
    enunciado = q.get("enunciado") or ""
    traz, citacao = TRAZ_O_SEU.search(enunciado), CITA_O_TEXTO.search(enunciado)
    if traz and traz[0] == "___" and citacao and citacao.start() < 40:
        traz = None  # "No contexto do texto, qual palavra completa a frase “A ___ chegou”?"
    if len(enunciado) >= 700 or traz or len(enunciado) > 250 and any(_FONTE.search(p) for p in enunciado.split("\n")):
        return False  # traz o próprio texto, com a fonte embaixo
    if citacao and citacao.start() >= 150 and nome_citado(q) is None:
        return False  # um texto curto em cima da pergunta: "[três frases]. O texto refere-se a"
    return citacao is not None or _LINGUA.search(q.get("secao") or "") is not None and _NA_LINGUA.search(enunciado) is not None


def _de_apoio(conteudo):
    return len(conteudo) >= LONGO and not _NAO_SERVE.search(conteudo)


def _da_lingua(q):
    """Sem o nome da matéria: a questão fala de língua ("a correção gramatical do texto", "In the text")."""
    enunciado = q.get("enunciado") or ""
    return _em_ingles(enunciado) or re.search(
        r"gramatica|sentido|express[ãa]o|palavra|voc[áa]bulo|termo|ora[çc][ãa]o|v[íi]rgula|pontua|concord|autor|narrador|depreende|infere|"
        r"ideias|coes|coer|pronome|verb[oa]|adv[ée]rbi|conjun[çc]|l[ée]xico|remete|refere-se|frase|posicionamento|confere ao|texto,? observa|rela[çc][ãa]o ao texto|texto (?:acima|apresentado)|poema|lingu[íi]st|reescrit|segundo o texto|acordo com o texto|(?:base|partir) (?:n?d?o )?texto|tipologia|texto [ée]", enunciado, re.I)  # fmt: skip


def _na_prova_de_lingua(q):
    return _LINGUA.search(q.get("secao") or "") is not None or nome_citado(q) is not None or (
        not re.search(r"espec[íi]fic", q.get("secao") or "", re.I) and bool(_da_lingua(q)))


def nome(conteudo):
    achado = _NOME.search(re.sub(r"[*_]", "", conteudo)[:60])
    return achado[1] if achado else None


def _combina(q, conteudo):
    """A questão que diz "no texto II" só recebe o texto II; a que está em inglês, um texto em inglês; e o texto que diz
    para quais questões serve não vai para outra."""
    enunciado = q.get("enunciado") or ""
    pedido, tem = nome_citado(q), nome(conteudo)
    if pedido is not None and tem != pedido or _em_ingles(enunciado) and not _em_ingles(conteudo):
        return False
    dono = re.search(r"\btexto de ([A-ZÀ-Ú][a-zà-ú]+ [A-ZÀ-Ú][a-zà-ú]+)", re.sub(r"[*_]", "", enunciado))
    if dono and dono[1] not in re.sub(r"[*_]", "", conteudo):
        return False
    faixa = _FAIXA.search(re.sub(r"[*_]", "", conteudo)[:250])
    return faixa is None or int(faixa[1]) <= q["numero"] <= int(faixa[2])


def _em_ingles(texto):
    palavras = re.findall(r"[a-zà-ú]+", texto.lower())
    ingles = sum(p in _DO_INGLES for p in palavras)
    return ingles >= 2 and ingles > sum(p in _DO_PORTUGUES for p in palavras)


def nome_citado(q):
    achado = _NOME.search(re.sub(r"[*_]", "", q.get("enunciado") or ""))
    return achado[1] if achado else None


def ligar(lida):
    """Liga na própria leitura. Devolve quantas questões ganharam texto."""
    questoes, textos = lida.get("questoes") or [], lida.setdefault("textos", {})
    if not isinstance(textos, dict) or any(not q.get("numero") for q in questoes):
        return 0
    tipo = next((type(q["texto"]) for q in questoes if q.get("texto") is not None), int if lida.get("banca") not in ("fcc", "vunesp", "cebraspe") else str)
    antes = {q["numero"] for q in questoes if q.get("texto") is not None}
    _desgrudar(questoes, textos, tipo)
    _adiante(questoes, textos, tipo)
    if _pelo_trecho(questoes, textos, tipo):
        _adiante(questoes, textos, tipo)  # as que citam o texto logo depois das que acabaram de ganhar um
    _para_tras(questoes, textos, tipo)
    _no_meio(questoes, textos, tipo)
    _do_paragrafo(questoes, textos, tipo)
    return sum(q.get("texto") is not None and q["numero"] not in antes for q in questoes)


def _adiante(questoes, textos, tipo):
    """A questão que cita um texto e não tem nenhum fica com o das anteriores, ou com o que sobrou solto entre elas."""
    usados = {str(q["texto"]) for q in questoes if q.get("texto") is not None}
    livres = [k for k, t in textos.items() if k not in usados and k.isdigit() and _de_apoio(t["conteudo"])]
    principal = None  # (texto, número da última questão que o usou, seção)
    for k, q in enumerate(questoes):
        if principal and (q.get("secao") or "") != principal[2]:
            principal = None
        if q.get("texto") is not None:
            t = textos.get(str(q["texto"]))
            if t and _de_apoio(t["conteudo"]):
                principal = (str(q["texto"]), q["numero"], q.get("secao") or "")
            continue
        if not cita(q):
            continue
        pelo_nome = [t for t, c in textos.items() if nome_citado(q) and nome(c["conteudo"]) == nome_citado(q) and len(c["conteudo"]) >= 200 and _combina(q, c["conteudo"])]
        if len(pelo_nome) == 1:
            q["texto"] = tipo(pelo_nome[0])
            continue
        depois = next((int(o["texto"]) for o in questoes[k + 1 :] if o.get("texto") is not None and str(o["texto"]).isdigit()), 10**6)
        ultimo = max((int(o["texto"]) for o in questoes[:k] if o.get("texto") is not None and str(o["texto"]).isdigit()), default=0)
        entre = [t for t in livres if ultimo < int(t) < depois and _combina(q, textos[t]["conteudo"])]
        if len(entre) == 1:
            livres.remove(entre[0])
            principal = (entre[0], q["numero"], q.get("secao") or "")
        if principal and _na_prova_de_lingua(q) and q["numero"] - principal[1] <= PERTO and _combina(q, textos[principal[0]]["conteudo"]):
            q["texto"] = tipo(principal[0])
            principal = (principal[0], q["numero"], principal[2])


_ENTRE_ASPAS = re.compile(r"“([^“”]{15,400})”|\"([^\"]{15,400})\"|‘([^‘’]{15,400})’|\*\*([^*]{15,400})\*\*|(?<!\*)\*([^*]{15,400})\*(?!\*)|__([^_]{15,400})__")
_LACUNA_COM_NOME = re.compile(r"\[[A-Z][A-Z ]{2,}\]|_{2,}[A-Z]_{2,}")


def _palavras(texto):
    return " ".join(re.findall(r"\w+", re.sub(r"[*_\[\]]", " ", re.sub(r"[-\xad\u2010\u2011]\s*\n?", "", texto)).lower()))


def _pelo_trecho(questoes, textos, tipo):
    """A questão que copia um trecho do texto entre aspas ou em destaque (quatro palavras ou mais) é dele, se ele é de questões
    vizinhas. O mesmo vale para a lacuna que só existe no texto ("substitui corretamente a lacuna [VERB]")."""
    corridos = {k: " " + _palavras(t["conteudo"]) + " " for k, t in textos.items() if k.isdigit() and len(t["conteudo"]) >= 400 and not _NAO_SERVE.search(t["conteudo"])}
    ganhou = 0
    donos = {k: [q["numero"] for q in questoes if str(q.get("texto")) == k] for k in corridos}
    for q in questoes:
        enunciado = q.get("enunciado") or ""
        if q.get("texto") is not None or not corridos or len(enunciado) > 1500 or len(enunciado) > 300 and any(_FONTE.search(p) for p in enunciado.split("\n")):
            continue
        trechos = [next(g for g in m.groups() if g) for m in _ENTRE_ASPAS.finditer(enunciado)]
        trechos = [_palavras(t) for t in trechos if re.search(r"\b[a-zà-ú]{4,}", t)]  # "Folha de S. Paulo", "O Pagador de Promessas": nomes
        trechos = [t for t in trechos if len(t.split()) >= (4 if not TRAZ_O_SEU.search(enunciado) else 7)]
        nomes = set(_LACUNA_COM_NOME.findall(enunciado))
        achados = [k for k, c in corridos.items() if any(f" {t} " in c for t in trechos) or nomes and all(n in textos[k]["conteudo"] for n in nomes)]
        if len(achados) == 1 and (not donos[achados[0]] or min(abs(n - q["numero"]) for n in donos[achados[0]]) <= 12) and _combina(q, "" if nomes else textos[achados[0]]["conteudo"]):
            q["texto"] = tipo(achados[0])
            donos[achados[0]].append(q["numero"])
            ganhou += 1
    return ganhou


_DO_AUTOR = re.compile(r"\W*(?:(?:para|segundo|na opinião d[ao]|de acordo com)\s+)?[ao]\s+autora?\s+(?:é|do texto|considera|afirma|defende|,)|\W*(?:para|segundo)\s+[ao]\s+autora?\b", re.I)


_PARAGRAFO = re.compile(r"\(\s*\d{1,2}\s*\.?\s*[º°oª]\s*\.?\s*(?:§|par[áa]grafo)[^)]{0,20}\)", re.I)


def _do_paragrafo(questoes, textos, tipo):
    """"Leia a frase: Não imagino que a coruja... (1.º parágrafo)": é do texto da questão vizinha, até seis de distância."""
    for k, q in enumerate(questoes):
        enunciado = q.get("enunciado") or ""
        if q.get("texto") is not None or len(enunciado) >= 900 or not _PARAGRAFO.search(enunciado):
            continue
        vizinhas = sorted((abs(o["numero"] - q["numero"]), str(o["texto"])) for o in questoes[max(0, k - 6) : k + 7] if o.get("texto") is not None)
        if not vizinhas or len({t for _, t in vizinhas}) != 1:
            continue
        conteudo, palavras = textos.get(vizinhas[0][1], {}).get("conteudo", ""), _palavras(enunciado).split()
        corrido = f" {_palavras(conteudo)} "
        if _de_apoio(conteudo) and any(f" {' '.join(palavras[n : n + 6])} " in corrido for n in range(len(palavras) - 5)):  # a frase é mesmo dele
            q["texto"] = tipo(vizinhas[0][1])


def _no_meio(questoes, textos, tipo):
    """Entre duas questões vizinhas do mesmo texto, a que cita o texto é dele, mesmo quando começa outra parte da prova."""
    for k, q in enumerate(questoes):
        citacao = CITA_O_TEXTO.search(q.get("enunciado") or "")
        if q.get("texto") is not None or not cita(q) or citacao is None or citacao.start() > 80:
            continue
        antes = next((o for o in reversed(questoes[:k]) if o.get("texto") is not None), None)
        depois = next((o for o in questoes[k + 1 :] if o.get("texto") is not None), None)
        if antes and depois and str(antes["texto"]) == str(depois["texto"]) and depois["numero"] - antes["numero"] <= 10:
            conteudo = textos.get(str(antes["texto"]), {}).get("conteudo", "")
            if _de_apoio(conteudo) and _combina(q, conteudo):
                q["texto"] = tipo(antes["texto"])


def _para_tras(questoes, textos, tipo):
    """O texto impresso na outra coluna foi ligado só à questão que veio depois dele: as de antes, que o citam, também são dele."""
    for k, q in enumerate(questoes):
        fala_do_autor = _DO_AUTOR.match(q.get("enunciado") or "") is not None
        if q.get("texto") is not None or not (cita(q) or fala_do_autor) or not _na_prova_de_lingua(q) or any(o.get("texto") is not None for o in questoes[:k]):
            continue
        dono = next((o for o in questoes[k + 1 :] if o.get("texto") is not None), None)
        if dono is None or dono["numero"] - q["numero"] > 5 or (dono.get("secao") or "") != (q.get("secao") or ""):
            continue
        conteudo = textos.get(str(dono["texto"]), {}).get("conteudo", "")
        if _de_apoio(conteudo) and _combina(q, conteudo):
            q["texto"] = tipo(dono["texto"])


def _desgrudar(questoes, textos, tipo):
    for k, q in enumerate(questoes):
        partes = (q.get("enunciado") or "").split("\n")
        if q.get("texto") is not None or len(q.get("enunciado") or "") < 900 or len(partes) < 2:
            continue
        seguintes = [o for o in questoes[k + 1 : k + 6] if (o.get("secao") or "") == (q.get("secao") or "")]
        citam = [o for o in seguintes if o.get("texto") is None and cita(o) and _na_prova_de_lingua(o) and _combina(o, q["enunciado"])]
        if len(citam) < 2 or any(o.get("texto") is not None for o in seguintes[: seguintes.index(citam[-1])]):
            continue
        fonte = next((n for n, p in enumerate(partes[:-1]) if _FONTE.search(p) and len("\n".join(partes[: n + 1])) >= 500), None)
        if fonte is None and not any(re.match(r"\W*(?:[IVX]+|\d+)\s*[.)–-]", p) for p in partes):
            fonte = len(partes) - 2
        if fonte is None:
            continue
        texto, resto = "\n".join(partes[: fonte + 1]), "\n".join(partes[fonte + 1 :]).strip()
        if len(texto) < 500 or len(re.findall(r"[^\W\d_]", resto)) < 15 or "[figura" in texto or _FONTE.search(resto) or CITA_O_TEXTO.search(partes[fonte]):
            continue
        novo = str(max([int(t) for t in textos if t.isdigit()], default=0) + 1)
        textos[novo] = {"conteudo": texto, "imagens": []}
        q["enunciado"] = resto
        da_lingua = _LINGUA.search(q.get("secao") or "") is not None
        for o in questoes[k : questoes.index(citam[-1]) + 1]:
            if o is q or o in citam or da_lingua and len(o.get("enunciado") or "") < 250 and _combina(o, texto) and not TRAZ_O_SEU.search(o.get("enunciado") or ""):
                o["texto"] = tipo(novo)
