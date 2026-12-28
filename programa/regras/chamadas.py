"""O aviso "Texto para as questões 06 e 07" que a leitura deixou colado na última alternativa da questão 5.

O aviso sai da alternativa. O que vem com ele (o trecho, a tabela, a figura) é o texto de apoio das questões
que ele cita: vai para elas.
"""

import re

_M = r"[*_\s]*"  # as marcas de negrito, itálico e sublinhado podem cair no meio da frase
_NUMEROS = rf"\d{{1,3}}(?!\d)(?:{_M}(?:,|e|a|ou|to|and){_M}\d{{1,3}}(?!\d))*"
_CITA = re.compile(rf"\bquest(?:[ãa]o|[õo]es|ions){_M}(?:(?:de{_M})?n[úu]meros?{_M}|de{_M}|n[ºo°.s]*{_M})?({_NUMEROS})|\bpr[óo]xim[ao]s{_M}(?:(duas|tr[êe]s|quatro|cinco|seis){_M})?quest[õo]es(?:{_M}\(({_NUMEROS}))?|\bquest[õo]es{_M}(?:seguintes|abaixo)", re.I)
_PARA_TRAS = re.compile(r"\bacima\b|\b(?:n|d)?es[ts][ae]s?\s+(?:informa|densidade|tabela|dados|texto|quadro|figura|caso)", re.I)
_FIM_DE_FRASE = re.compile(r"(?<!\b[A-Za-z])(?<!\b[DS]r)(?<!\bSra)(?<!\bart)(?<!\bProf)(?<!\.)[.;:!?)”\"][*_]*\s+(?=[*_(]*[A-ZÀ-Ü“\"])")
_QUANTAS = {"duas": 2, "tres": 3, "três": 3, "quatro": 4, "cinco": 5, "seis": 6}
_FIGURA = re.compile(r"\[figura (\d+)\]")
_MAIS_DE = 4  # uma chamada fala das questões logo a seguir; "a questão 40" na alternativa da 12 é outra coisa


def _letras(texto):
    return re.sub(r"[\W_]", "", texto)


def _citadas(chamada, numero, numeros):
    """Os números que a chamada cita: "11, 12 e 13", "37 a 39"; sem número ("as próximas duas questões"), as que vêm logo depois."""
    escritos = chamada[1] or chamada[3]
    if not escritos:
        return [n for n in numeros if numero < n <= numero + _QUANTAS.get((chamada[2] or "duas").lower(), 2)]
    achados = [int(n) for n in re.findall(r"\d+", escritos)]
    if len(achados) == 2 and re.search(rf"\d{_M}(?:a|to){_M}\d", escritos, re.I):
        return [n for n in numeros if achados[0] <= n <= achados[1]]
    return achados


def _onde_comeca(alternativa, cita, outras):
    """Onde acaba a alternativa e começa o que veio colado, com a chamada em `cita`."""
    linha = alternativa.rfind("\n", 0, cita.start())
    frases = [f for f in _FIM_DE_FRASE.finditer(alternativa, 0, cita.start())]
    if not any("\n" in o.strip() or _FIM_DE_FRASE.search(o) for o in outras):
        # As outras são uma frase só, em uma linha: esta também é.
        return min([linha if linha < 0 else alternativa.find("\n"), *(f.end() for f in frases[:1])], key=lambda k: k if k > 0 else len(alternativa))
    negrito = alternativa.rfind("**", linha + 1, cita.start())
    if negrito > linha and alternativa.count("**", linha + 1, cita.start()) % 2 and len(_letras(alternativa[negrito : cita.start()])) > 12:
        corte = negrito if linha < 0 or _letras(alternativa[linha:negrito]) else linha
    elif linha >= 0:
        corte = linha
    else:
        corte = frases[-1].end() if frases else -1
    primeira = alternativa.find("\n")
    if 0 < primeira < corte and _PARA_TRAS.search(alternativa[corte : cita.end() + 60]):
        return primeira  # "de acordo com as informações acima": o que ela cita também está colado
    return corte


def separar(alternativa, numero, numeros, outras=()):
    """(a alternativa limpa, o que veio colado nela, as questões citadas), ou None se não há chamada."""
    for cita in _CITA.finditer(alternativa):
        citadas = _citadas(cita, numero, numeros)
        if not citadas or not numero < citadas[0] <= numero + _MAIS_DE or any(n <= numero for n in citadas):
            continue
        corte = _onde_comeca(alternativa, cita, outras)
        if corte <= 0 or not _letras(alternativa[:corte]):
            continue
        fica, sai = alternativa[:corte].strip(), alternativa[corte:].strip()
        if fica.count("**") % 2:  # o corte caiu no meio do negrito
            fica, sai = (fica[:-2].rstrip(), "**" + sai) if fica.endswith("**") else (fica + "**", "**" + sai)
        ultima = re.search(r"\[figura \d+\]$", fica)
        if ultima and re.match(r"[*_]*Figura para", sai):  # a legenda vem depois da figura
            fica, sai = fica[: ultima.start()].rstrip(), ultima[0] + "\n" + sai
        return fica, sai, citadas
    return None


def _so_aviso(colado):
    """Só o título ou o aviso ("O texto III norteará as questões 06 e 07."), sem nada para ler nem ver."""
    if _FIGURA.search(colado):
        return False
    cita = _CITA.search(colado)
    if cita and re.search(rf"[.:;]{_M}\n", colado[cita.end() :]) and len(_letras(colado[cita.end() :].split("\n", 1)[1])) >= 20:
        return False  # depois do aviso, em outra linha, vem o trecho
    resto = _CITA.sub("", colado)
    return resto.strip().startswith("**Obs") or len(_letras(resto)) < 90 and not re.search(rf"[:“\"]{_M}\S.{{12}}", resto, re.S) or _letras(colado).isupper()


def _com_o_resto(colado, questoes, numero, citadas):
    """"50. Texto para as questões 27 e 28 / A média dos salários de uma" e, no começo da 27, "amostra de 625 empregados é 600 reais. / O
    intervalo...": a frase foi partida. O pedaço que ficou na 27 volta para o texto. Devolve o texto inteiro, ou None."""
    seguinte, cita = questoes.get(numero + 1), _CITA.search(colado)
    comeco = colado[cita.end() :].strip() if cita else ""
    enunciado = (seguinte or {}).get("enunciado") or ""
    if len(citadas) < 2 or citadas[0] != numero + 1 or seguinte is None or seguinte.get("texto") or len(_letras(comeco)) < 15:
        return None
    if re.search(r"[.:;!?][*_]*$", comeco) or not re.match(r"[*_]*[a-zà-ú]", enunciado) or "\n" not in enunciado:
        return None
    fim = re.search(r"[.:;!?)][*_]*\n", enunciado)
    if fim is None:
        return None
    resto, pergunta = enunciado[: fim.end()].strip().replace("\n", " "), enunciado[fim.end() :]
    if len(_letras(pergunta)) < 15:
        return None
    seguinte["enunciado"] = pergunta.strip()
    # "As questões 6 a 9 devem ser respondidas / com base na lei": a frase do aviso continua. "Texto para as questões 6 e 7 / A média...": começa outra.
    return colado[: cita.end()].strip() + (" " if comeco[0].islower() else ".\n") + comeco + " " + resto


def levar_adiante(lida):
    """Muda a leitura: tira as chamadas das alternativas e dá o texto às questões citadas. Devolve os números mexidos."""
    questoes = {q["numero"]: q for q in lida["questoes"] if isinstance(q["numero"], int)}
    mexidas = []
    for numero, q in sorted(questoes.items()):
        if not q.get("alternativas"):
            continue
        achado = separar(q["alternativas"][-1], numero, sorted(questoes), q["alternativas"][:-1])
        if not achado:
            continue
        limpa, colado, citadas = achado
        letra = "ABCDE"[len(q["alternativas"]) - 1]
        figuras = list(q["imagens_alternativas"].get(letra) or [])
        ficam = [int(n) for n in _FIGURA.findall(limpa)]
        vao = [int(n) for n in _FIGURA.findall(colado)]
        if any(n > len(figuras) for n in ficam + vao):
            continue
        q["alternativas"][-1] = _FIGURA.sub(lambda m: f"[figura {ficam.index(int(m[1])) + 1}]", limpa)
        q["imagens_alternativas"] = {k: v for k, v in q["imagens_alternativas"].items() if k != letra}
        if ficam:
            q["imagens_alternativas"][letra] = [figuras[n - 1] for n in ficam]
        mexidas.append(numero)
        if not vao:
            colado = _com_o_resto(colado, questoes, numero, citadas) or colado
        if _so_aviso(colado):
            continue
        levadas = [figuras[n - 1] for n in vao]
        novo = None
        for n in citadas:
            seguinte = questoes.get(n)
            if seguinte is None:
                continue
            tinha = lida["textos"].get(str(seguinte["texto"])) if seguinte.get("texto") else None
            if tinha and _letras(colado) in _letras(tinha["conteudo"]):
                continue
            if tinha:  # já tem um texto: os dois ficam, cada um com as suas figuras
                k = len(tinha["imagens"])
                conteudo = tinha["conteudo"] + "\n\n" + _FIGURA.sub(lambda m: f"[figura {vao.index(int(m[1])) + 1 + k}]", colado)
                texto = {"conteudo": conteudo, "imagens": [*tinha["imagens"], *levadas]}
                chave = f"{seguinte['texto']}+{numero}"
            else:
                texto = {"conteudo": _FIGURA.sub(lambda m: f"[figura {vao.index(int(m[1])) + 1}]", colado), "imagens": levadas}
                chave = novo = novo or f"da {numero}"
            lida["textos"].setdefault(chave, texto)
            seguinte["texto"] = chave
            mexidas.append(n)
    return mexidas


def _leva_o_comeco(anterior, q):
    """O contrário: "...e passivo permanente. / ORÇAMENTO / O processo é composto das seguintes etapas:" na última alternativa, e a questão
    seguinte começando em "fixação de metas...": a linha solta (sem o título da matéria) é o começo dela."""
    *outras, ultima = anterior.get("alternativas") or [""]
    linhas = ultima.split("\n")
    while len(linhas) > 1 and linhas[1].isupper():
        del linhas[1]
    if len(linhas) != 2 or any("\n" in o for o in outras) or not re.search(r"[.;][*_]*$", linhas[0]):
        return False
    if not re.match(r"[*_]*[A-ZÀ-Ú]", linhas[1]) or not re.search(r"[a-zà-ú:,][*_]*$", linhas[1]) or len(_letras(linhas[1])) < 15:
        return False
    anterior["alternativas"][-1] = linhas[0]
    q["enunciado"] = linhas[1] + " " + q["enunciado"]
    return True


def devolver_o_fim(lida):
    """"...observando-se as regras para a" na última alternativa e, no começo da questão seguinte, "execução de títulos. Um servidor...":
    a segunda linha da alternativa volta para ela. Só quando as outras alternativas acabam em ponto e aquela não."""
    questoes = {q["numero"]: q for q in lida["questoes"] if isinstance(q["numero"], int)}
    mexidas = []
    for numero, q in sorted(questoes.items()):
        anterior, enunciado = questoes.get(numero - 1), q.get("enunciado") or ""
        if anterior is not None and re.match(r"[a-zà-ú]{2,}", enunciado) and _leva_o_comeco(anterior, q):
            mexidas.append(numero)
            continue
        fecho = re.match(r"(?:\s*</[\w:]+>\n)+", enunciado)  # o fim do programa da última alternativa
        if fecho and anterior is not None and "<" in (anterior.get("alternativas") or [""])[-1]:
            anterior["alternativas"][-1] += "\n" + enunciado[: fecho.end() - 1]
            q["enunciado"] = enunciado[fecho.end() :]
            mexidas.append(numero)
            continue
        comando = re.match(r"(?:(?:select|from|where|inner|left|right|full|join|on|and|or|group|order|having|union|values|set|constraint|primary|foreign|with)\b[^\n]*\n)+(?=[*_“\"]*[A-ZÀ-Ú])", enunciado, re.I if re.match(r"[A-Z]+\b", enunciado) else 0)
        if comando and anterior is not None and (anterior.get("alternativas") or [""])[-1]:
            *outras, ultima = anterior["alternativas"]
            da_figura = re.fullmatch(r"Alternativa [A-E] da figura", ultima) is not None
            do_mesmo = len({(o.split() or [""])[0].lower() for o in [*outras, ultima]}) == 1 and (
                len(ultima) < min(map(len, outras), default=0) or ultima.count("(") > ultima.count(")") or ultima.rstrip().endswith(","))
            if da_figura or do_mesmo:  # o fim do comando SQL da alternativa E
                if do_mesmo and not da_figura:
                    anterior["alternativas"][-1] += ("\n" if any("\n" in o for o in outras) else " ") + comando[0].strip()
                q["enunciado"] = enunciado[comando.end() :]
                mexidas.append(numero)
                continue
        m = re.match(r"([a-zà-ú][^\n]{2,220}?[a-zà-ú)”\"][*_]*[.;])\s+(?=[*_“\"]*[A-ZÀ-Ú])", enunciado)
        if anterior is None or not m or len(_letras(enunciado[m.end() :])) < 15 or not q.get("alternativas"):
            continue
        *outras, ultima = anterior.get("alternativas") or [""]
        if re.fullmatch(r"Alternativa [A-E] da figura", ultima):  # a de cima já é a figura inteira: o pedaço só sobra aqui
            q["enunciado"] = enunciado[m.end() :]
            mexidas.append(numero)
        elif len(_letras(ultima)) >= 8 and re.search(r"[a-zà-ú,][*_]*$", ultima) and sum(re.search(r"[.;][*_]*$", o) is not None for o in outras) >= len(outras) - 1 > 0:
            anterior["alternativas"][-1] = ultima + " " + m[1]
            q["enunciado"] = enunciado[m.end() :]
            mexidas.append(numero)
    return mexidas


_FALA_DO_QUE_VEIO_ANTES = re.compile(r"\b(?:[nd]?ess[ea]s?|[nd]?est[ea]s?|acima|suporte|descrit[oa]s?|anterior(?:es)?|[nd]?aquel[ea]s?|the text|no texto|do texto)\b", re.I)


def _colado_no_fim(q):
    """O que veio, em outra linha, depois da última alternativa já completa, quando as outras são de uma linha só e bem menores."""
    *outras, ultima = q.get("alternativas") or [""]
    if len(outras) < 2 or "\n" not in ultima or any("\n" in o for o in outras):
        return None
    fica, sai = ultima.split("\n", 1)
    maior = max(map(len, outras))
    completa = re.search(r"[.;:!?”)][*_]*$", fica) or not any(re.search(r"[.;][*_]*$", o) for o in outras)
    if not completa or len(_letras(sai)) < 60 or len(ultima) < 2 * maior + 60 or len(fica) > 3 * maior + 40 or re.search(r"situação hipotética|\btrecho\b|:[*_]*$", fica):
        return None
    if not re.match(r"[*_“\"(\[]*(?:figura \d+\]\n)?[*_“\"(]*[A-ZÀ-Ú\d]", sai) or re.match(r"<|I{1,3} ", sai):
        return None
    return fica, sai


def _compridas(texto):
    return set(re.findall(r"[^\W\d_]{5,}", texto.lower()))


def levar_o_que_abre_a_seguinte(lida):
    """O trecho que abre a questão 16, impresso antes do número dela, ficou no fim da última alternativa da 15. Vai para a 16; se a 16
    já tem um texto que começa no meio da frase, vai para o começo dele. Sem aviso que o diga, só vale se a 16 fala do que veio antes
    ("nesse contexto", "a discussão descrita") ou se a prova inteira é assim."""
    questoes = {q["numero"]: q for q in lida["questoes"] if isinstance(q["numero"], int)}
    achados = [(n, q, c) for n, q in sorted(questoes.items()) if n + 1 in questoes and (c := _colado_no_fim(q))]
    mexidas = []
    for numero, q, (fica, sai) in achados:
        seguinte = questoes[numero + 1]
        letra = "ABCDE"[len(q["alternativas"]) - 1]
        figuras = list(q["imagens_alternativas"].get(letra) or [])
        ficam, vao = [int(n) for n in _FIGURA.findall(fica)], [int(n) for n in _FIGURA.findall(sai)]
        if any(n > len(figuras) for n in ficam + vao) or not (seguinte.get("enunciado") or "").strip():
            continue
        texto = lida["textos"].get(str(seguinte.get("texto"))) if seguinte.get("texto") is not None else None
        cortado = texto is not None and re.match(r"[*_]*(?:⁽[⁰¹²³⁴-⁹]+⁾\s*)?[a-zà-ú]", texto["conteudo"]) and not re.search(r"[.!?)”][*_]*$", sai)
        cortado = cortado or (texto is not None and re.match(r"[*_]*Tópico: ", sai) is not None)
        em_comum = _compridas(seguinte["enunciado"][:600]) & _compridas(sai) - _compridas(q.get("enunciado") or "")
        em_negrito = re.fullmatch(r"\*\*[^*]+\*\*", sai) and not any("**" in o for o in q["alternativas"][:-1])
        dados = re.match(r"(?:Considere|Suponha|Admita|Sejam?)\b", sai) and len(fica) <= max(map(len, q["alternativas"][:-1])) + 10
        if not (cortado or len(achados) > 2 or len(em_comum) > 2 or em_negrito or dados or _FALA_DO_QUE_VEIO_ANTES.search(seguinte["enunciado"][:250])):
            continue
        alvo, campo = (texto, "conteudo") if cortado else (seguinte, "enunciado")
        antes = _FIGURA.sub(lambda m: f"[figura {vao.index(int(m[1])) + 1}]", sai)
        depois = _FIGURA.sub(lambda m: f"[figura {int(m[1]) + len(vao)}]", alvo[campo])
        alvo[campo] = antes + (" " if cortado else "\n") + depois
        alvo["imagens"] = [figuras[n - 1] for n in vao] + list(alvo.get("imagens") or [])
        q["alternativas"][-1] = _FIGURA.sub(lambda m: f"[figura {ficam.index(int(m[1])) + 1}]", fica)
        q["imagens_alternativas"] = {k: v for k, v in q["imagens_alternativas"].items() if k != letra} | ({letra: [figuras[n - 1] for n in ficam]} if ficam else {})
        mexidas.append(numero + 1)
    return mexidas


_ALTERNATIVA_NO_COMECO = re.compile(r"[*_\s]*\(?([B-E])\)[*_]*\s+")


def tirar_a_anterior(lida):
    """A última alternativa da questão de cima, repetida no começo da seguinte ("(E) II e IV. Considere as situações..."), sai.
    Só sai quando é mesmo a alternativa de cima, ou quando a de cima ficou como figura e o pedaço é curto."""
    questoes = {q["numero"]: q for q in lida["questoes"] if isinstance(q["numero"], int)}
    mexidas = []
    for numero, q in sorted(questoes.items()):
        anterior, m = questoes.get(numero - 1), _ALTERNATIVA_NO_COMECO.match(q.get("enunciado") or "")
        if not m or not anterior or len(anterior.get("alternativas") or []) != "ABCDE".index(m[1]) + 1:
            continue
        resto, de_cima = q["enunciado"][m.end() :], anterior["alternativas"][-1]
        if anterior.get("recorte") or de_cima.startswith("Alternativa "):
            curta = re.match(r"[^.\n]{1,60}\.[*_]*\s+(?=[*_“\"]*[A-ZÀ-Ý])", resto)
            corte = curta.end() if curta else 0
        else:
            letras, corte = _letras(de_cima), 0
            for k in range(1, len(resto) + 1):
                if len(_letras(resto[:k])) >= len(letras):
                    corte = k if letras and _letras(resto[:k]) == letras else 0
                    break
        novo = re.sub(r"^[\s.;*_]*(?=[*_“\"]*[A-ZÀ-Ý])", "", resto[corte:])
        if corte and len(_letras(novo)) >= 20:
            q["enunciado"] = novo
            mexidas.append(numero)
    return mexidas


# O que a chamada manda ler está depois dela: "considere o caso a seguir", "observe a figura".
_VEM_DEPOIS = re.compile(r"\b(?:a seguir|abaixo|seguintes?|below|following|(?:texto|caso|situa[çc][ãa]o(?: hipot[ée]tica)?|imagens?|dados|informa[çc][õo]es)[*_]* (?:para|refere)|dados que podem|que (?:se )?segue)\b", re.I)
_MANDA_LER = re.compile(r"^[*_]*(?:leia|observe|considere|analise|use|releia|read|look)\b", re.I)
_AO_CONTRARIO = re.compile(rf"()\b(duas|dois|tr[êe]s|quatro|cinco|seis){_M}pr[óo]xim[ao]s{_M}quest[õo]es()", re.I)
_DO_QUE_SE_LE = re.compile(r"\b(?:textos?|figuras?|imagem|imagens|charge|tirinha|tabela|gr[áa]fico|quadro|poema|fragmento|trecho|caso|situa[çc][ãa]o|dados|informa[çc][õo]es|enunciado|suporte|tiras?|quadrinhos?|cartaz|an[úu]ncio|propaganda|not[íi]cia|circuito|proposi[çc][õo]es)\b", re.I)
TEXTO_CONHECIDO = re.compile(r"\b(?:texto|caso|quadro|informa[çc][õo]es|dados)\s+(?:constantes? d[aeo]s? [A-ZÀ-Ú]|(?:d[aeo]s?|contid[oa]s n[ao])\s+(?:Lei|Pol[íi]tica|Declara|Constitui|Estatuto|C[óo]digo|Resolu|Portaria|Decreto|LDB|CLT|RDC|Norma|Manual|Caderno))|\bintitulad|\bpublica[çc][ãa]o\b|\bj[áa] apresentad", re.I)  # não está na prova
_SO_AS_LACUNAS = re.compile(r"\blacunas?\b|\b(?:primeiro|segundo|terceiro) par[áa]grafo|\bcasos das quest[õo]es\b", re.I)
_ITEM = re.compile(r"[*_]*(?:[IVX]{1,4}\s*[-–—.)]|\(\s*\)|\([\dIVX]{1,4}\)|\d{1,2}\s*[-–).]\s|[a-e]\)|[•●▪])")
_SO_FIGURA = re.compile(r"(?:\s*\[figura \d+\]\s*)+")
_FECHO = re.compile(r"[*_]*(?:assinale|est[áã]o? (?:in)?corret|[ée] correto|s[ãa]o (?:in)?corret|a sequ[êe]ncia|a ordem|quanto aos itens|das (?:afirm|assert)|marque|indique|aponte)", re.I)


def _onde_pergunta(paragrafos):
    """Em qual parágrafo começa a pergunta: o último, ou o que abre a lista de itens que acaba nela."""
    k = len(paragrafos) - 1
    while k > 0 and _SO_FIGURA.fullmatch(paragrafos[k]):
        k -= 1
    if k > 1 and _ITEM.match(paragrafos[k - 1]) and _FECHO.match(paragrafos[k]):
        k -= 1
    while k > 0 and (_ITEM.match(paragrafos[k]) or re.match(r"[*_]*[a-zà-ú]", paragrafos[k]) or re.search(r":[*_]*$", paragrafos[k - 1])):
        k -= 1  # um item da lista, a linha que continua a frase de cima ou o trecho que a frase de cima anuncia
        while k > 0 and _SO_FIGURA.fullmatch(paragrafos[k]):
            k -= 1
    return k


def _o_que_e_comum(enunciado, cita):
    """O pedaço do enunciado que serve a todas as questões da chamada, e o resto, que é a pergunta da primeira. Se não dá para
    separar, tudo é comum e a primeira fica como está (o resto vem None)."""
    fim = enunciado.find("\n", cita.end())
    fim = len(enunciado) if fim < 0 else fim
    chamada, depois = enunciado[:fim], enunciado[fim:].strip("\n")
    comeco = max(chamada.rfind("\n", 0, cita.start()) + 1, max((f.end() for f in _FIM_DE_FRASE.finditer(chamada, 0, cita.start())), default=0))
    while comeco > 1 and enunciado[comeco - 1] == "\n" and re.match(r"[*_]*[a-zà-ú]", enunciado[comeco:]):
        comeco = enunciado.rfind("\n", 0, comeco - 1) + 1  # a frase da chamada começou na linha de cima
    frase = next((f for f in _FIM_DE_FRASE.finditer(chamada, cita.end()) if chamada[f.start()] in ".;:!?"), None)
    fala = chamada[comeco : frase.end() if frase else len(chamada)]
    antes = _letras(chamada[:comeco])
    anuncia = re.search(r":[*_]*\s*$", fala) and not re.search(r"quest[õo]es\W*$", fala, re.I)  # "constam do documento:"
    adiante = anuncia or _VEM_DEPOIS.search(fala) or ((len(antes) < 40 or _MANDA_LER.search(fala)) and _DO_QUE_SE_LE.search(fala))
    if adiante and depois:
        paragrafos = depois.split("\n")
        k = _onde_pergunta(paragrafos)
        if k:
            return (chamada + "\n" + "\n".join(paragrafos[:k])).strip(), "\n".join(paragrafos[k:]).strip()
    if adiante:  # tudo em um parágrafo: a pergunta é a última frase
        ultima = [f.end() for f in _FIM_DE_FRASE.finditer(enunciado, cita.end())]
        if ultima and len(_letras(enunciado[cita.end() : ultima[-1]])) >= 40 and len(_letras(enunciado[ultima[-1] :])) >= 12:
            return enunciado[: ultima[-1]].strip(), enunciado[ultima[-1] :].strip()
        return enunciado.strip(), None
    if frase and len(_letras(chamada[frase.end() :])) >= 12:  # "...responda às próximas três questões. Aponte a incorreta."
        return chamada[: frase.end()].strip(), (chamada[frase.end() :] + "\n" + depois).strip()
    return (chamada.strip(), depois) if len(_letras(depois)) >= 12 else (enunciado.strip(), None)


def _chamadas(enunciado):
    """As chamadas que dizem quantas ou quais questões: "às próximas duas questões", "às duas próximas questões", "às questões 4 e 5"."""
    achadas = [*_CITA.finditer(enunciado, 0, 1500), *_AO_CONTRARIO.finditer(enunciado, 0, 1500)]
    return sorted((c for c in achadas if c[1] or c[3] or c[2]), key=lambda c: c.start())


def _devolver_a_chamada(lida):
    """O texto de apoio que é só o aviso ("Observe a figura 8 a seguir para responder às questões 39 e 40"), com a figura no enunciado
    da 39: o aviso volta para a 39, e separar_o_comum divide de novo. A sobra de um aviso ("**questões.**") não é texto de ninguém."""
    for chave, t in list((lida.get("textos") or {}).items()):
        conteudo, donas = t["conteudo"], [q for q in lida["questoes"] if q.get("texto") is not None and str(q["texto"]) == str(chave)]
        if t.get("imagens") or not donas or len(_letras(conteudo)) > 160 or TEXTO_CONHECIDO.search(conteudo):
            continue
        cita = next(iter(_chamadas(conteudo)), None)
        if cita is None:
            if len(_letras(conteudo)) < 40 and re.fullmatch(r"\*\*[a-zà-ú][^*\n]*\*\*", conteudo.strip()):
                for q in donas:
                    q["texto"] = None
            continue
        primeira = donas[0]
        if len(_letras(conteudo[cita.end() :])) > 25 or _SO_AS_LACUNAS.search(conteudo) or not (_VEM_DEPOIS.search(conteudo) or _DO_QUE_SE_LE.search(conteudo)):
            continue
        if _citadas(cita, primeira["numero"] - 1 if not (cita[1] or cita[3]) else 0, [q["numero"] for q in donas])[:1] != [primeira["numero"]]:
            continue
        comum, pergunta = _o_que_e_comum(conteudo.strip() + "\n" + (primeira.get("enunciado") or ""), next(iter(_chamadas(conteudo.strip()))))
        if pergunta is None or len(donas) < 2 or len(_letras(comum)) < len(_letras(conteudo)) + 40 and "[figura" not in comum:
            continue
        primeira["enunciado"] = conteudo.strip() + "\n" + primeira["enunciado"]
        for q in donas:
            q["texto"] = None


def _quanto_de(pedaco, texto):
    """Que parte de `pedaco` já está em `texto` (de 0 a 1)."""
    pedaco, texto = _letras(_FIGURA.sub("", pedaco)), _letras(_FIGURA.sub("", texto))
    janelas = [pedaco[k : k + 12] for k in range(0, max(1, len(pedaco) - 11), 4)]
    return sum(j in texto for j in janelas) / len(janelas) if pedaco else 0


def separar_o_comum(lida):
    """"Segundo a Lei X, responda às próximas três questões. / Marque a incorreta.": a leitura deixou tudo no enunciado da primeira, e as
    outras duas ficaram sem saber de que lei se fala. O que serve a todas vira texto de apoio delas."""
    _devolver_a_chamada(lida)
    questoes = {q["numero"]: q for q in lida.get("questoes") or [] if isinstance(q["numero"], int)}
    numeros, mexidas = sorted(questoes), []
    for numero in numeros:
        q = questoes[numero]
        enunciado = q.get("enunciado") or ""
        for cita in _chamadas(enunciado):
            proximas = not (cita[1] or cita[3])
            citadas = [n for n in _citadas(cita, numero - 1 if proximas else numero, numeros) if n in questoes]
            if len(citadas) > 1 and citadas[0] == numero and citadas[-1] <= numero + 20 and citadas == sorted(set(citadas)):
                break
        else:
            continue
        outras = [questoes[n] for n in citadas[1:]]
        do_grupo = q.get("texto")
        if any(o.get("texto") not in (None, do_grupo) for o in outras):
            continue
        k = enunciado.find("\nA questão, como está na prova impressa") if q.get("recorte") else -1
        comum, pergunta = _o_que_e_comum(enunciado[:k] if k > cita.end() else enunciado, cita)
        if k > cita.end():
            pergunta = None  # a primeira fica inteira, com a imagem dela; as outras levam o que é comum e a mesma imagem (a tabela, o esquema)
            comum += f"\nA questão {numero}, como está na prova impressa:" + re.sub(r"\s*(\[figura \d+\])", r"\n\1", "".join(f[0] for f in _FIGURA.finditer(enunciado, k)))
        figuras = list(q.get("imagens") or [])
        vao = [int(n) for n in _FIGURA.findall(comum)]
        ficam = [int(n) for n in _FIGURA.findall(pergunta or "")]
        if any(n > len(figuras) for n in vao + ficam):
            continue
        tinha = lida["textos"].get(str(do_grupo)) if do_grupo is not None else None
        if tinha and (dele := _CITA.search(tinha["conteudo"], 0, 300)) and (dele[1] or dele[3]) and numero not in _citadas(dele, 0, numeros):
            tinha = None  # "Leia o texto para responder às questões 22 a 27": não é desta, que é a 28
        repetido = tinha and _quanto_de(comum, tinha["conteudo"]) >= 0.95  # o texto de apoio já diz tudo isso
        if tinha and not repetido and not tinha["imagens"] and _quanto_de(tinha["conteudo"], comum) >= 0.95:
            tinha = None  # e aqui o enunciado é que tem o texto inteiro, com o aviso
        ja = list(tinha["imagens"]) if tinha else []
        conteudo = _FIGURA.sub(lambda m: f"[figura {vao.index(int(m[1])) + 1 + len(ja)}]", comum)
        chave = f"{do_grupo}+comum da {numero}" if tinha else f"comum da {numero}"
        if repetido and not vao:
            chave = do_grupo
        else:
            lida["textos"][chave] = {"conteudo": (tinha["conteudo"] + "\n\n" if tinha else "") + conteudo, "imagens": ja + [figuras[n - 1] for n in vao]}
        if pergunta is not None:
            q["enunciado"] = _FIGURA.sub(lambda m: f"[figura {ficam.index(int(m[1])) + 1}]", pergunta)
            q["imagens"] = [figuras[n - 1] for n in ficam]
            q["texto"] = chave
        for o in outras:
            if _quanto_de(comum, o.get("enunciado") or "") < 0.95 or vao:  # se o aviso já está no enunciado dela, não precisa vir de novo
                o["texto"] = chave
        mexidas += citadas if pergunta is not None else citadas[1:]
    return mexidas
