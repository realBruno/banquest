"""O que é próprio das provas da Vunesp: a capa, o código no rodapé e a folha de gabaritos.

A capa traz "012. Prova Objetiva", o cargo logo abaixo e "contendo 60 questões objetivas". O rodapé das
páginas de dentro traz o código do concurso, com a sigla do órgão e o ano ("PMIP1801/004-AgAdmPública"). A
folha de gabaritos traz um cargo depois do outro: o número da prova ou o nome do cargo (às vezes vários, um
em cada linha) e, embaixo, "1 - C  2 - B  3 - A...", com N nas anuladas.

A prova só ganha o gabarito quando o cargo é o mesmo e o número de questões também: na dúvida, fica sem ele,
e a prova não entra. Gabarito trocado é pior que prova a menos.

Quem lê as questões é o leitor geral (ver fontes/baixadas.py).
"""

import re
from collections import Counter
from functools import lru_cache

from programa.regras.texto import chave, uma_linha

# "1 - C", "12 ­ B" (com o hífen que o PDF esconde), "7 – N", "8 - ANULADA", "28 - (*)" (a legenda diz: questão anulada)
_RESPOSTA = re.compile(r"(?<![\d.,/])0*(\d{1,3})\s*[-–—\u00ad\u2010-\u2012\u2212]+\s*(anulad[ao]|nula|an|\(\*\)|[A-EN])(?![A-Za-zÀ-ú])", re.I)
SEM_VERSAO = "a folha tem mais de uma versão, e a prova não diz qual é a dela"
MINIMO = 10  # menos respostas que isto em sequência não é o gabarito de uma prova
_NUMERO_DA_PROVA = re.compile(r"\b0*(\d{1,3})\s*[.ªº]\s*prova\b(?!s)", re.I)
_OPCAO = re.compile(r"\bop[çc](?:[ãa]o|[õo]es)\s*:?\s*([\d\s,eaA–-]+)", re.I)
CODIGO = re.compile(r"\b([A-Z]{4}\d{4})\b(?:\s*[/|]\s*0*(\d{1,3}))?")
# O que há na capa e no título do gabarito e não é o cargo.
_DE_FORA = re.compile(
    r"^(?:concurso p[úu]blico|processo seletivo.*|sele[çc][ãa]o p[úu]blica|exame de sele[çc][ãa]o|gabaritos?\b.*|edital\b.*|preliminar|definitivo|[A-Z]{4}\d{4}"
    r"|\d{1,2}[./]\d{1,2}[./]\d{2,4}|p[áa]gina\b.*|www\..*|\d{1,3}|instru[çc][õo]es|confidencial.*|manh[ãa]|tarde|c[óo]d\. ?\d+"
    r"|(?:l[íi]ngua portuguesa|conhecimentos (?:gerais|espec[íi]).*|matem[áa]tica)\b.*)$", re.I)  # fmt: skip
_PEQUENAS = {"de", "da", "do", "das", "dos", "e", "em", "para", "a", "o", "na", "no", "as", "os", "com", "area", "atuacao", "especialidade", "opcao", "opcoes",
             "cargo", "cargos", "prova", "objetiva", "ao", "codigo", "codigos", "cod", "sexo", "ambos"}  # fmt: skip
# "Versão 2", "(1.ª Etapa)", "(Prova Objetiva 039)" e "(opção: 012)" não são do cargo.
_DETALHES = re.compile(r"\bvers[ao]+\s*(?:\d|i{1,3}|iv)\b|\(?\s*\d+\s*\.?\s*[ªa]?\s*(?:etapa|fase)\b\)?|\(\s*parte\s+\w+\s*\)|\bprova objetiva\b\s*\d*|\bop[co]+(?:ao|es)\s*:[\d\s,ea–-]*|\(?sexo \w+\)?")
_IGUAIS = {"analises": "analise", "ti": "informacao", "tic": "informacao"}


def _ligaduras(texto):
    """"Especíﬁ cos" → "Específicos": a letra dupla do PDF, com o espaço que ela deixa."""
    return re.sub(r"([ﬁﬂ]) (?=[a-zà-ú])", r"\1", texto).replace("ﬁ", "fi").replace("ﬂ", "fl")


def palavras(cargo):
    """As palavras que distinguem um cargo do outro, sem acento e sem plural; os números romanos contam
    ("Analista I" não é "Analista II")."""
    saida = set()
    cargo = _DETALHES.sub(" ", chave(_ligaduras(cargo)))
    for p in re.findall(r"[a-z0-9]+", cargo):
        if p in _PEQUENAS or re.fullmatch(r"\d{3,}", p):
            continue
        saida.add(_IGUAIS.get(p) or (p[:-1] if len(p) > 4 and p.endswith("s") else p))
    return saida


def semelhanca(a, b):
    """De 0 a 1: quanto dois cargos (as palavras deles) são o mesmo. A palavra abreviada vale como a inteira."""
    if not a or not b:
        return 0
    iguais = a & b
    sobra_a, sobra_b = a - iguais, set(b - iguais)
    achadas = len(iguais)
    for p in sorted(sobra_a):
        par = next((q for q in sorted(sobra_b) if min(len(p), len(q)) >= 3 and not p.isdigit() and (p.startswith(q) or q.startswith(p))), None)
        if par:
            sobra_b.discard(par)
            achadas += 1
    return achadas / (len(a) + len(b) - achadas)


# A folha de gabaritos


def _numeros(titulo):
    """Os números de prova que o título cita: "004. PROVA OBJETIVA", "(OPÇÕES: 003, 015 E 016)", "002. AUXILIAR"."""
    achados = {int(m) for m in _NUMERO_DA_PROVA.findall(titulo) + re.findall(r"\bprova objetiva\s+0*(\d{1,3})\b", titulo, re.I)}
    for m in _OPCAO.finditer(titulo):
        dela = m[1]
        for de, ate in re.findall(r"(\d{1,3})\s*(?:a|A|–|-)\s*(\d{1,3})", dela):
            achados.update(range(int(de), int(ate) + 1) if int(ate) - int(de) < 60 else ())
        achados.update(int(n) for n in re.findall(r"\b\d{1,3}\b", dela))
    achados.update(int(m) for m in re.findall(r"(?m)^\s*0*(\d{1,3})\s*[.–-]\s*(?=[A-ZÀ-Ú]{2,}|[A-ZÀ-Ú][a-zà-ú]{2,})", titulo))
    return achados


_DA_DIAGRAMACAO = re.compile(r"\(\((?:NG|CL)\)\)")  # "((NG))002. ESPECIALISTA((CL))": o comando do negrito que ficou à mostra no diário oficial


def _linhas_do_titulo(texto):
    linhas = [uma_linha(l) for l in _DA_DIAGRAMACAO.sub("", _ligaduras(texto)).splitlines()]
    return [l for l in linhas if len(re.findall(r"[^\W\d_]", l)) >= 3]


def ler_gabarito(texto):
    """[{"nome", "titulo", "numeros", "mapa"}]: um por cargo (ou grupo de cargos) da folha. `mapa`: {questão: letra, ou
    None se anulada}. Lista vazia quando a folha não é deste jeito."""
    saida, atual, ultimo_fim = [], None, 0

    def fechar():
        nonlocal atual
        if atual and len(atual["mapa"]) >= MINIMO:
            numeros = sorted(atual["mapa"])
            atual["falha"] = numeros != list(range(1, len(numeros) + 1)) or atual["repete"]
            saida.append(atual)
        elif atual:  # três números soltos no edital não são um gabarito: voltam a ser título
            return atual["titulo_cru"]
        atual = None
        return ""

    resto = ""
    for m in _RESPOSTA.finditer(texto):
        n = int(m[1])
        letra = m[2].upper()
        entre = texto[ultimo_fim : m.start()]
        if atual is not None and n != 1 and n not in atual["mapa"] and n > max(atual["mapa"]) and n - max(atual["mapa"]) <= 12:
            atual["mapa"][n] = letra if letra in "ABCDE" else None
        elif n == 1:
            resto = fechar()
            titulo = resto + "\n" + entre
            atual = {"titulo_cru": titulo, "mapa": {1: letra if letra in "ABCDE" else None}, "repete": False}
        elif atual is not None:
            # A mesma questão duas vezes, ou um número que volta: a folha não é o que parece.
            atual["repete"] = atual["repete"] or n in atual["mapa"]
        else:
            continue  # "PADRÃO 8-A", no edital que abre a folha
        ultimo_fim = m.end()
    fechar()
    prontos, do_cargo = [], ([], [])
    for v in saida:
        linhas = _linhas_do_titulo(v["titulo_cru"])[-14:]
        cargos = [l for l in linhas if not _DE_FORA.match(l) and not _NUMERO_DA_PROVA.search(l)]
        numeros = sorted(_numeros("\n".join(v["titulo_cru"].splitlines()[-24:])))
        if _versao_do_titulo(cargos) and not palavras(" ".join(cargos)) and do_cargo[0]:
            # "ANALISTA / Versão 1 / ... / Versão 2 / ...": o cargo está escrito só na primeira.
            cargos, numeros = do_cargo[0] + cargos, do_cargo[1]
        else:
            do_cargo = [l for l in cargos if palavras(l)], numeros
            do_cargo = [re.sub(r"\bvers[ãa]o\s*\w+", "", l, flags=re.I) for l in do_cargo[0]], numeros
        if v["falha"]:
            continue
        prontos.append({"nome": uma_linha(" ".join(cargos[-3:]))[:200] or "Gabarito", "titulo": cargos, "numeros": numeros, "cru": uma_linha(v["titulo_cru"])[-1500:],
                        "codigos": sorted(set(re.findall(r"\b\d{4}\b", v["titulo_cru"]))), "mapa": v["mapa"]})  # fmt: skip
    return prontos


def e_preliminar(primeira_pagina):
    """A folha se diz preliminar (o nome do arquivo nem sempre diz)."""
    alto = chave(uma_linha(primeira_pagina))[:1500]
    return "gabarito preliminar" in alto or "gabaritos preliminares" in alto


def codigo_do_concurso(texto):
    """O código mais repetido no texto ("PMIP1801"), ou None."""
    codigos = Counter(m[1] for m in CODIGO.finditer(texto))
    return codigos.most_common(1)[0][0] if codigos else None


# A capa


def ler_capa(texto, dentro=""):
    """{"numero", "cargo", "questoes", "concurso"} do que a capa e o rodapé das páginas de dentro dizem."""
    texto = _ligaduras(texto.replace("\u00ad", ""))
    saida, linhas = {}, [uma_linha(l) for l in texto.splitlines()]
    linhas = [re.sub(r"^(?:objetiva|bjetiva)\b\s*", "", re.sub(r"^[\W_]+(?=\w)|\s+$", "", l), flags=re.I) if not l.startswith("(") else l for l in linhas]
    onde = next((k for k, l in enumerate(linhas) if re.match(r"0*\d{1,3}\s*[.ªº]\s*\S", l) and not _RESPOSTA.search(l)), None)
    if onde is not None:
        m = re.match(r"0*(\d{1,3})\s*[.ªº]\s*(.*)$", linhas[onde])
        saida["numero"] = int(m[1])
        depois = ([] if re.match(r"provas?\b", m[2], re.I) else [m[2]]) + linhas[onde + 1 : onde + 9]
        if re.match(r"prova\b", m[2], re.I):
            saida["tipo"] = "discursiva" if re.search(r"dissertativa|discursiva|reda[çc][ãa]o|pr[áa]tic|escrita", m[2], re.I) and not re.search(r"objetiva", m[2], re.I) else "objetiva"
        cargo = []
        for l in depois:
            if re.search(r"\b(?:voc[êe] recebeu|instru[çc][õo]es|confira|leia cuidad|este caderno)\b", l, re.I):
                break
            if re.match(r"op[çc][õo]?[ãa]?[oe]s?\b|\(op[çc]", l, re.I) or (_DE_FORA.match(l) and not cargo) or len(re.findall(r"[^\W\d_]", l)) < 1:
                continue
            if re.search(r"conhecimentos espec[íi]ficos|l[íi]ngua portuguesa,|e reda[çc][ãa]o$", l, re.I):
                continue
            cargo.append(l)
        if cargo and len(" ".join(cargo)) < 260:
            saida["cargo"] = uma_linha(" ".join(cargo))
    junto = uma_linha(texto)
    m = re.search(r"\(?\bop[çc][ãa]o\s*:?\s*0*(\d{1,3})\b", junto, re.I)
    if m:
        saida["opcao"] = int(m[1])  # na folha, o cargo às vezes vem com este número, e não com o da prova
    m = re.search(r"con\W{0,3}ten\W{0,3}do\s*(\d{2,3})\s*quest[õo]es(?!\s+(?:discursiv|dissertativ))", junto, re.I)
    if m:
        saida["questoes"] = int(m[1])
    codigos = Counter(m[1] for m in CODIGO.finditer(dentro))
    if codigos:
        saida["concurso"] = codigos.most_common(1)[0][0]
        numeros = Counter(int(m[2]) for m in CODIGO.finditer(dentro) if m[2])
        if numeros:
            saida.setdefault("numero", numeros.most_common(1)[0][0])
    versao = re.search(r"\bvers[ãa]o\s*0*(\d)\b", junto, re.I) or re.search(r"\b[A-Z]{4}\d{4}\s*[/|][^\n]{2,60}?-V(\d)\b", dentro)
    if versao:
        saida["versao"] = versao[1]
    return saida


# A versão certa


def _janelas(titulo):
    """O cargo pode ocupar uma, duas ou três linhas seguidas do título."""
    for tamanho in (1, 2, 3, 4):
        for k in range(len(titulo) - tamanho + 1):
            yield " ".join(titulo[k : k + tamanho])


def _qual_versao(texto):
    """O número da versão escrito no texto ("Versão 2", "_v2", "versao_iii"), ou None."""
    m = re.search(r"vers[ãa]o[\s_.:-]*0*(\d|iv|i{1,3})(?![a-z0-9])", texto, re.I) or re.search(r"(?:\bcad|[\s_-])v[\s.]?(\d)(?![a-z0-9])", texto, re.I)
    return {"i": "1", "ii": "2", "iii": "3", "iv": "4"}.get(m[1].lower(), m[1]) if m else None


def _versao_do_titulo(titulo):
    return _qual_versao(" ".join(titulo))


def _depois_dos_recursos(finalistas):
    """Entre folhas do mesmo cargo que só diferem em poucas respostas, a definitiva; None quando não dá para saber."""
    if _iguais(finalistas):
        return finalistas[0]
    if any(sum(finalistas[0]["mapa"].get(n) != r for n, r in v["mapa"].items()) > 0.12 * len(v["mapa"]) for v in finalistas):
        return None  # não são a mesma prova
    finais = [v for v in finalistas if not v.get("preliminar")]
    marcadas = [v for v in finais if re.search(r"definitiv|recurso|final|retific|alterad", chave(v.get("arquivo", "")))] or finais
    return marcadas[0] if marcadas and _iguais(marcadas) else None


def escolher(versoes, capa, cargos, quantas, nome=""):
    """(o gabarito desta prova entre os da folha, ou None; por que não). `capa`: ler_capa(); `cargos`: outros nomes do
    cargo (o da pasta), do mais para o menos confiável; `quantas`: a maior questão que a leitura achou."""
    if not versoes:
        return None, "a folha de gabaritos não veio, ou o programa não soube lê-la"
    esperadas = capa.get("questoes") or quantas
    do_tamanho = [v for v in versoes if max(v["mapa"]) == esperadas]
    if not do_tamanho:
        return None, f"nenhum gabarito da folha tem {esperadas} questões"
    dela = capa.get("versao") or _qual_versao(nome)
    da_folha = {_versao_do_titulo(v["titulo"]) for v in do_tamanho} - {None}
    if dela and da_folha:
        # A versão 1 pode ter ficado sem o aviso, no meio do edital que abre a folha.
        do_tamanho = [v for v in do_tamanho if _versao_do_titulo(v["titulo"]) in ((dela,) if dela in da_folha or dela != "1" else (None,))]
    codigos = set(re.findall(r"(?<!\d)\d{4}(?!\d)", f"{capa.get('cargo', '')} {' '.join(cargos)} {nome}")) - {str(a) for a in range(1990, 2040)}
    achada = _pelo_cargo(do_tamanho, capa, cargos, codigos, sozinha=len(versoes) == 1)
    if not achada and _folha_de_um_cargo(versoes, [capa.get("cargo"), *cargos]):
        achada = do_tamanho
    if not achada:
        return None, "nenhum cargo da folha é o da prova"
    if not dela and len(da_folha) > 1 and any(_versao_do_titulo(v["titulo"]) or len(achada) > 1 for v in achada) and not (len(achada) > 1 and _iguais(achada)):
        return None, SEM_VERSAO
    final = _depois_dos_recursos(achada)
    return final, None if final else "a folha tem dois gabaritos diferentes para o mesmo cargo"


def _so_letras(texto):
    return re.sub(r"\W+", "", chave(texto))


def _questao(q):
    """(a questão, em qualquer ordem das alternativas; o texto de cada alternativa), ou (None, None) se não dá para comparar."""
    alternativas = [_so_letras(a) for a in q["alternativas"]]
    if q.get("recorte") or q.get("imagens_alternativas") or len(set(alternativas)) < len(alternativas) or len(q["enunciado"]) + sum(map(len, alternativas)) < 80:
        return None, None
    return "|".join([_so_letras(q["enunciado"]), *sorted(alternativas)]), alternativas


def respostas_conhecidas(lidas):
    """{código do concurso: {questão: o texto da alternativa certa}} das provas que têm gabarito. A que tem duas respostas
    diferentes não serve."""
    saida = {}
    for lida in lidas:
        if lida.get("gabarito") and lida.get("codigo_do_concurso"):
            do_concurso = saida.setdefault(lida["codigo_do_concurso"], {})
            for q in lida["questoes"]:
                letra, (qual, alternativas) = lida["gabarito"]["respostas"].get(str(q["numero"])), _questao(q)
                if qual and letra and "ABCDE".index(letra) < len(alternativas):
                    certa = alternativas["ABCDE".index(letra)]
                    do_concurso[qual] = certa if do_concurso.get(qual, certa) == certa else None
    return saida


IGUAIS = 5  # em quantas questões a versão tem de ser posta à prova


def descobrir_versao(ficha, lida, conhecidas, cargos, quantas, nome):
    """A versão ("1" a "4") da prova que não diz a dela, pelas questões que outra prova do mesmo concurso também tem, com
    resposta oficial. As alternativas mudam de lugar de uma versão para a outra, mas o texto da certa é o mesmo: só uma
    versão pode dar todas certas. None quando não há certeza."""
    do_concurso = conhecidas.get(ficha.get("concurso")) or {}
    iguais = {}
    for q in lida["questoes"]:
        qual, alternativas = _questao(q)
        if do_concurso.get(qual):
            iguais[q["numero"]] = "ABCDE"[alternativas.index(do_concurso[qual])]
    if len(iguais) < IGUAIS:
        return None
    acertos = {}
    for versao in "1234":
        achada, _ = escolher(ficha["versoes"], {**ficha["da_vunesp"], "versao": versao}, cargos, quantas, nome)
        if achada:
            acertos[versao] = sum(achada["mapa"].get(n) == letra for n, letra in iguais.items()) / len(iguais)
    certas = [v for v, a in acertos.items() if a == 1]
    return certas[0] if len(certas) == 1 and len(acertos) > 1 and all(a < 0.7 for v, a in acertos.items() if v != certas[0]) else None


def _folha_de_um_cargo(versoes, cargos):
    """A folha só traz as versões 1, 2, 3 e 4 de uma prova, e o cargo desta prova está no edital que a abre."""
    escritas = [_versao_do_titulo(v["titulo"]) for v in versoes]
    if len(versoes) < 2 or None in escritas or len(set(escritas)) != len(escritas):
        return False
    edital = set().union(*(palavras(v.get("cru", "")) for v in versoes))
    return any(n and n <= edital for n in (palavras(c) for c in cargos if c))


def codigos_do_cargo(nome):
    """["6010"] em "Pesquisador Assistente - CETAC (CÓD. 6010)": é o que separa os cargos de mesmo nome."""
    return sorted(set(re.findall(r"\bc[óo]d(?:igo)?\.?\s*:?\s*(\d{4})\b", nome, re.I)))


def _escrito_igual(titulo, cargos):
    """O cargo está no título letra por letra, só com espaços a mais: "012. DI RETOR DE I MAGENS/ TV"."""
    letras = {_so_letras(c) for c in cargos if c} - {""}
    return any(_so_letras(re.sub(r"^\W*\d{1,3}\s*[.–-]\s*", "", j)) in letras for j in _janelas(titulo))


def _pelo_cargo(versoes, capa, cargos, codigos, sozinha):
    """As versões da folha que são deste cargo (mais de uma quando há versões, ou folha preliminar e definitiva)."""
    pelo_codigo = [v for v in versoes if codigos & set(v.get("codigos", ()))]
    if pelo_codigo:
        return pelo_codigo
    nomes = [palavras(c) for c in dict.fromkeys(c for c in (capa.get("cargo"), *cargos) if c)]
    notas = []
    for v in versoes:
        janelas = list(_janelas(v["titulo"]))
        inteiras = [(0, palavras(j)) for j in janelas]
        # "AGENTE ADMINISTRATIVO (Administração, Atendimento, Cobrança...)": o que vem entre parênteses pode ser só detalhe.
        inteiras += [(0.1, palavras(j.split("(")[0])) for j in janelas if "(" in j]
        nota = max((semelhanca(n, j) - 0.02 * k - menos for k, n in enumerate(nomes) for menos, j in inteiras), default=0)
        do_cargo = [l for l in v["titulo"] if palavras(l)][-4:]  # o cargo é a última coisa antes das respostas; o edital que abre a folha cita vários
        if nota >= 0.8 and any(semelhanca(n, palavras(" ".join(do_cargo[-t:]))) >= nota for n in nomes for t in range(1, len(do_cargo) + 1)):
            nota += 0.01
        elif nota < 0.8 and _escrito_igual(v["titulo"], (capa.get("cargo"), *cargos)):
            nota = 0.95
        if {capa.get("numero"), capa.get("opcao")} & set(v["numeros"]) and any(re.match(r"\W*especialidade\b", chave(l)) and palavras(l) and palavras(l) <= nomes[0] for l in v["titulo"] if nomes):
            nota = max(nota, 0.9)  # "ESPECIALIDADE: BIÓLOGO (OPÇÃO: 002)": o cargo só está no alto da folha
        notas.append((nota, v))
    maior = max(n for n, _ in notas)
    do_numero = [(n, v) for n, v in notas if {capa.get("numero"), capa.get("opcao")} & set(v["numeros"])]
    if do_numero:
        # O número da prova e o cargo se confirmam; o número sozinho só vale quando a folha não diz o cargo.
        com_numero = max(n for n, _ in do_numero)
        if com_numero >= 0.5 and com_numero >= maior - 0.2:
            return [v for n, v in do_numero if n >= com_numero - 0.001]
        if maior < 0.5 and all(not palavras(" ".join(v["titulo"])) for _, v in do_numero):
            return [v for _, v in do_numero]
    if maior >= 0.8:
        return [v for n, v in notas if n >= maior - 0.001]
    if sozinha and (maior >= 0.4 or any(n and n <= palavras(versoes[0].get("cru", "")) for n in nomes) or not palavras(" ".join(versoes[0]["titulo"]))):
        return versoes  # a folha é só desta prova
    return []


def _iguais(versoes):
    return all(v["mapa"] == versoes[0]["mapa"] for v in versoes)


# O órgão e o ano

# sigla -> nome. O que não está aqui e a pasta só diz pela sigla fica com a sigla.
ORGAOS = {
    "ITESP": "Fundação Instituto de Terras do Estado de São Paulo", "CETESB": "Companhia Ambiental do Estado de São Paulo",
    "Fundação CASA": "Fundação Centro de Atendimento Socioeducativo ao Adolescente", "Imprensa Oficial/SP": "Imprensa Oficial do Estado de São Paulo",
    "SPTrans": "São Paulo Transporte", "CREA/SP": "Conselho Regional de Engenharia e Agronomia do Estado de São Paulo",
    "IPT": "Instituto de Pesquisas Tecnológicas do Estado de São Paulo", "UNESP": "Universidade Estadual Paulista", "CESP": "Companhia Energética de São Paulo",
    "CEAGESP": "Companhia de Entrepostos e Armazéns Gerais de São Paulo", "Hospital Sírio-Libanês": "Hospital Sírio-Libanês",
    "TJM/SP": "Tribunal de Justiça Militar do Estado de São Paulo", "EMPLASA": "Empresa Paulista de Planejamento Metropolitano",
    "DCTA": "Departamento de Ciência e Tecnologia Aeroespacial", "SPCINE": "Empresa de Cinema e Audiovisual de São Paulo", "PM/SP": "Polícia Militar do Estado de São Paulo",
    "PC/SP": "Polícia Civil do Estado de São Paulo", "BNDES": "Banco Nacional de Desenvolvimento Econômico e Social", "CREMESP": "Conselho Regional de Medicina do Estado de São Paulo",
    "SAP/SP": "Secretaria da Administração Penitenciária do Estado de São Paulo", "São Paulo Urbanismo": "São Paulo Urbanismo",
    "IAMSPE": "Instituto de Assistência Médica ao Servidor Público Estadual", "PRODEST/ES": "Instituto de Tecnologia da Informação e Comunicação do Estado do Espírito Santo",
    "UNIFESP": "Universidade Federal de São Paulo", "UFABC": "Universidade Federal do ABC", "UFSCAR": "Universidade Federal de São Carlos",
    "CRF/SP": "Conselho Regional de Farmácia do Estado de São Paulo", "HCFAMEMA": "Hospital das Clínicas da Faculdade de Medicina de Marília",
    "SEE/SP": "Secretaria da Educação do Estado de São Paulo", "COREN/SP": "Conselho Regional de Enfermagem de São Paulo",
    "CREFITO/SP": "Conselho Regional de Fisioterapia e Terapia Ocupacional de São Paulo", "CREF4/SP": "Conselho Regional de Educação Física de São Paulo",
    "CRO/SP": "Conselho Regional de Odontologia de São Paulo", "CAU/SP": "Conselho de Arquitetura e Urbanismo de São Paulo",
    "FUNDUNESP": "Fundação para o Desenvolvimento da Unesp", "FAMERP": "Faculdade de Medicina de São José do Rio Preto",
    "SAEG": "Companhia de Serviço de Água, Esgoto e Resíduos de Guaratinguetá", "SEJUS/ES": "Secretaria de Estado da Justiça do Espírito Santo",
    "IMESC": "Instituto de Medicina Social e de Criminologia de São Paulo", "ARSESP": "Agência Reguladora de Serviços Públicos do Estado de São Paulo",
    "Desenvolve SP": "Agência de Fomento do Estado de São Paulo", "CEETEPS": "Centro Estadual de Educação Tecnológica Paula Souza",
    "ARES-PCJ": "Agência Reguladora dos Serviços de Saneamento das Bacias dos Rios Piracicaba, Capivari e Jundiaí",
    "FAPESP": "Fundação de Amparo à Pesquisa do Estado de São Paulo", "PROCON/SP": "Fundação de Proteção e Defesa do Consumidor de São Paulo",
    "DETRAN/SP": "Departamento Estadual de Trânsito de São Paulo", "Instituto Butantan": "Instituto Butantan", "INVESTE/SP": "Agência Paulista de Promoção de Investimentos e Competitividade",
    "FUNAP/SP": "Fundação Professor Doutor Manoel Pedro Pimentel", "IBGE": "Instituto Brasileiro de Geografia e Estatística", "RioPretoPrev": "Regime Próprio de Previdência Social de São José do Rio Preto",
    "PC/RR": "Polícia Civil do Estado de Roraima", "NOSSA CAIXA": "Nossa Caixa Desenvolvimento", "TCM/SP": "Tribunal de Contas do Município de São Paulo",
    "Exército Brasileiro": "Exército Brasileiro", "FUNDAÇÃO FLORESTAL/SP": "Fundação para a Conservação e a Produção Florestal do Estado de São Paulo",
}  # fmt: skip
_OUTROS = {
    "MP/SP": "MPE/SP", "MPSP": "MPE/SP", "MP/ES": "MPE/ES", "MPE-SP": "MPE/SP", "SEED/SP": "SEE/SP", "SEDUC/SP": "SEE/SP", "SEE": "SEE/SP", "CREMESP/SP": "CREMESP", "Polícia Militar/SP": "PM/SP",
    "Polícia Civil/SP": "PC/SP", "Agência de Fomento/SP": "Desenvolve SP", "Desenvolve/SP": "Desenvolve SP", "ALESP": "ALE/SP", "Assembleia Legislativa/SP": "ALE/SP",
    "IPT/SP": "IPT", "CESP/SP": "CESP", "CETESB/SP": "CETESB", "ITESP/SP": "ITESP", "TJME/SP": "TJM/SP", "SEFAZ-SP": "SEFAZ/SP", "TRF 3ª": "TRF 3", "Instituto Butantan/SP": "Instituto Butantan",
    "SPTrans/SP": "SPTrans", "Fundação Casa/SP": "Fundação CASA", "UNESP/SP": "UNESP", "Prodest": "PRODEST/ES", "Procon": "PROCON/SP", "PREVI Rio Preto": "RioPretoPrev",
    "Banco Nossa Caixa": "NOSSA CAIXA", "Nossa Caixa Desenvolvimento": "NOSSA CAIXA", "Policia Civil/RR": "PC/RR", "FADESP": "FAPESP", "FESC": "Fundação CASA",
}  # fmt: skip
_LUGARES = {"itanhaem": "Itanhaém", "santa-barbara-d-oeste": "Santa Bárbara d'Oeste", "sao-bernardo-do-campo": "São Bernardo do Campo"}
_LUGAR = re.compile(r"(?:^|-)(prefeitura|pref|camara|cam)-(?:municipal-)?(?:d[aeo]-)?(?!das?-)([a-z-]+?)(?:-([a-z]{2}))?$")


def _em_pedacos(nome):
    """"Fundação CASA" → "fundacao-casa": como o endereço escreve."""
    return re.sub(r"[^a-z0-9]+", "-", chave(nome)).strip("-")


def _maiusculas(nome):
    return " ".join(p if p in ("de", "da", "do", "das", "dos", "e") else p[:1].upper() + p[1:] for p in nome.lower().split())


_pedacos_do_texto = lru_cache(maxsize=None)(_em_pedacos)


@lru_cache(maxsize=None)
def _escritas(pedacos, textos):
    """Como os `textos` escrevem o lugar. São milhares: só se olha de perto o que tem os mesmos pedaços, e uma vez por lugar."""
    quantas = pedacos.count("-") + 1
    achadas = Counter()
    molde = re.compile(r"[-\s]+".join(r"[^\W\d_]{%d}" % len(p) for p in pedacos.split("-")))
    for texto in textos:
        if pedacos not in _pedacos_do_texto(texto):
            continue
        for m in molde.finditer(texto):
            if _em_pedacos(m[0]) == pedacos and len(m[0].split()) <= quantas:
                achadas[_maiusculas(re.sub(r"[-\s]+", " ", m[0]))] += 1
    return achadas


def com_acento(pedacos, textos):
    """"sao-joao-da-boa-vista" → "São João da Boa Vista", procurando nos `textos` (capas, folhas, nomes de pasta) como
    o lugar se escreve; sem achar, só com as maiúsculas."""
    achadas = _escritas(pedacos, tuple(textos))
    if pedacos in _LUGARES:
        return _LUGARES[pedacos]
    com = [n for n, _ in achadas.most_common() if not n.isascii()]
    return com[0] if com else achadas.most_common(1)[0][0] if achadas else _maiusculas(pedacos.replace("-", " "))


def _do_endereco_cortado(endereco, cargo):
    """O órgão de um endereço cortado no meio, quando o que sobrou basta: "...-imprensa-oficial-s~cfe19403"."""
    resto = "-" + endereco.split("~")[0]
    lugar = re.search(r"-((?:prefeitura|camara)-(?:de-)?[a-z-]+?-(?:sp|es|pa|mt|rr))-(?:v[a-z]*-?|f[a-z]*-?)?-?$", resto)
    if lugar:
        return lugar[1]
    fim = [p for p in resto.strip("-").split("-")]
    do_cargo = _em_pedacos(cargo).split("-")
    while fim and do_cargo and fim[0] == do_cargo[0]:
        fim, do_cargo = fim[1:], do_cargo[1:]
    fim = "-".join(fim)
    if len(fim) < 4:
        return None
    curtos = {_em_pedacos(n): n for n in (*ORGAOS, *_OUTROS)}
    achados = {_OUTROS.get(n, n) for c, n in curtos.items() if c.startswith(fim) or (len(c) >= 4 and fim.startswith(c + "-"))}
    return achados.pop() if len(achados) == 1 else None


def do_endereco(endereco, cargo):
    """(pedaço do órgão, ano) do nome curto da página: "advogado-prefeitura-aruja-sp-vunesp-2019". O endereço cortado
    ("...-prefeitur~f6537ea2") só às vezes diz o órgão."""
    if "~" in endereco:
        return _do_endereco_cortado(endereco, cargo), None
    m = re.match(r"^(?:prova-)?(.+?)(?:-fundacao)?-vunesp-((?:19|20)\d{2})(?:-\d+)?$", endereco)
    if not m:
        return None, None
    resto = m[1]
    lugar = _LUGAR.search(resto)
    if lugar:
        return resto[lugar.start() :].strip("-"), int(m[2])
    for curto in sorted((_em_pedacos(n) for n in (*ORGAOS, *_OUTROS)), key=len, reverse=True):
        if resto.endswith("-" + curto):
            return curto, int(m[2])
    fim = resto.split("-")
    if len(fim) > 1 and re.fullmatch(r"[a-z]{2}", fim[-1]) and fim[-2] in ("mpe", "tj", "tce", "ale", "pge", "dpe", "sefaz", "tre", "trt", "trf"):
        return "-".join(fim[-2:]), int(m[2])
    do_cargo = [p for p in _em_pedacos(cargo).split("-") if p not in _PEQUENAS]
    while fim and (fim[0] in do_cargo or fim[0] in _PEQUENAS):
        fim = fim[1:]
    return ("-".join(fim) or None), int(m[2])


def orgao(nome, conhecido, textos=()):
    """(sigla, nome) do que a pasta diz: "MP_SP", "Pref. Itatiba_SP", "camara-de-araras-sp". `conhecido`: a função das
    provas baixadas que sabe os órgãos de todas as bancas."""
    s = uma_linha(nome).replace("_", "/")
    if "~" in s:  # um pedaço do cargo, cortado
        return None
    if re.search(r"(?:^|\W)(?:unesp|c[âa]mpus)\b", s, re.I) and not re.search(r"fund", s, re.I):
        s = "UNESP"
    for outro, certo in _OUTROS.items():
        if _em_pedacos(outro) == _em_pedacos(s):
            s = certo
    for sigla, por_extenso in ORGAOS.items():
        if _em_pedacos(sigla) == _em_pedacos(s):
            return sigla, por_extenso
    lugar = _LUGAR.search(_em_pedacos(s))
    if lugar:
        proprio = com_acento(lugar[2], [s]) if not s.isascii() else ""  # a pasta já diz com acento
        onde = (proprio if not proprio.isascii() else com_acento(lugar[2], textos)) + (f"/{lugar[3].upper()}" if lugar[3] else "")
        return (f"Pref. {onde}", f"Prefeitura de {onde}") if lugar[1].startswith("pref") else (f"Câmara {onde}", f"Câmara Municipal de {onde}")
    m = re.fullmatch(r"([a-z]{2,5})-([a-z]{2}|\d{1,2})", s)
    achado = conhecido(f"{m[1].upper()}/{m[2].upper()}".replace("/", " " if m[2].isdigit() else "/") if m else s)
    if achado:
        return achado
    m = re.fullmatch(r"(saae|ipsm\w*)-(?:de-)?([a-z-]+)-([a-z]{2})", s)
    if m:
        s = f"{m[1].upper()} {com_acento(m[2], textos)}/{m[3].upper()}"
    s = s.upper() if re.fullmatch(r"[a-z]{3,8}(?:/[a-z]{2})?", s) else s
    return s, s


def dados_da_prova(do_nome, exame, gabaritos, textos, conhecido, da_capa):
    """{"da_vunesp", "orgao", "ano", "concurso"} de uma prova, pelo nome da pasta, pela capa e pela folha de gabaritos.
    `conhecido` e `da_capa`: as funções das provas baixadas que sabem os órgãos de todas as bancas."""
    capa, parte, ano = exame["da_vunesp"], do_nome.get("sigla"), do_nome.get("ano")
    if parte and re.fullmatch(r"[a-z0-9~-]+", parte):
        parte, ano = do_endereco(parte, do_nome.get("cargo", ""))
    texto = exame["capa"].get("texto", "")
    dela = (orgao(parte, conhecido, textos) if parte else None) or orgao_da_capa(texto) or da_capa(texto)
    codigo = capa.get("concurso") or next((g["concurso"] for g in gabaritos if g.get("concurso")), None)
    if not ano and not codigo:
        anos = {int(m) for g in gabaritos for v in g["versoes"] for m in re.findall(r"\b\d{1,2}[./]\d{1,2}[./]((?:19|20)\d{2})\b", v.get("cru", ""))}
        ano = max(anos) if anos else None
    return {"da_vunesp": capa, "orgao": dela, "ano": ano, "concurso": codigo}


def do_mesmo_concurso(ficha):
    """Os gabaritos de outras pastas que são deste concurso: só os que trazem o mesmo código."""
    return [v for v in ficha.get("do_concurso", ()) if v.get("concurso") and v["concurso"] == ficha.get("concurso")]


_MACIO = re.compile("(?<=[^\\W\\d_])\u00ad\\s?(?=[^\\W\\d_])")  # o hífen que só aparece na quebra da linha
_MACIO_REPETIDO = re.compile("(?<=[^\\W\\d_])\u00ad\\s?-(?=[^\\W\\d_])")  # "pré\u00ad/-escolas": o hífen da palavra, repetido na outra linha


_CONTROLE = re.compile("[\x00-\x08\x0b-\x1f\u00ad]")  # a marca invisível que vem depois do "•", e o hífen que sobrou
_NEGRITO = r"\*\*[^*\n]{3,90}\*\*"
_TITULOS_NO_COMECO = re.compile(rf"\s*({_NEGRITO})[ \t]*\n")
_TITULOS_NO_FIM = re.compile(rf"(?<=\S)\s+({_NEGRITO})\s*$")
_TITULO = re.compile(r"r ?a ?s ?c ?u ?n ?h ?o\b|conhecimentos (?:gerais|basicos|especificos|de informatica)|nocoes d|legislacao\b|matematica\b|raciocinio logico|atualidades$|"
                     r"lingua (?:portuguesa|inglesa|espanhola)|informatica$|direitos? (?:constitucional|administrativo|civil|penal|tributario|processual|humanos)|"
                     r"administracao publica$|regimento interno$|politica de saude$|estatuto do servidor|realidades municipais|regime juridico unico|gestao governamental$|redacao$")  # fmt: skip
_RODAPE_NO_COMECO = re.compile(r"^(?:BNDES|[A-Z]{4}\d{4})/[^\n]{2,60}\n")
_COMANDO = re.compile(r"\s+(?:Leia|Observe|Utilize|Considere|Para responder|Nas quest|As quest|as quest|A quest|Enunciado para|O enunciado a seguir|A seguinte descri|De acordo com)"
                      r"[^\n]*?quest(?:ão|ões) de números?\s+\**0?(\d{1,3})\b.*$", re.S)  # fmt: skip


_RASCUNHO = re.compile(r"(?:(?<=\n)|^|(?<=\S)\s+)(?:\*\*r ?a ?s ?c ?u ?n ?h ?o\*\*|r a s c u n h o)\s*(?=\n|$)", re.I)  # só em negrito ou espaçado: "Folha e rascunho" fica


def _sem_titulos(texto, onde):
    """Tira o nome da matéria seguinte ("**Atualidades**") e o "rascunho", que ficam grudados na questão."""
    while (m := onde.search(texto) if onde is _TITULOS_NO_FIM else onde.match(texto)) and _TITULO.match(chave(m[1].strip("*"))):
        texto = texto[: m.start()] if onde is _TITULOS_NO_FIM else texto[m.end() :]
    return texto


# "*Nobel da Paz* O Nobel da Paz é um dos prêmios...": o título do texto, que tinha uma linha só para ele.
_TITULO_DO_TEXTO = re.compile(r"\A((?:(?:Leia|Considere)[^\n]*\n)?(\*{1,2})[^*\n]{3,90}(?<![,;:(\s])\2) (?=[“\"'(–—]?[A-ZÀ-Ý][^\n]{60})")


def _titulo_na_linha_dele(texto, palavras=1):
    m = _TITULO_DO_TEXTO.match(texto or "")
    return f"{m[1]}\n{texto[m.end() :]}" if m and len(m[1].split()) >= palavras else texto


# "transformaram-/-se", o hífen repetido na outra linha; e "Auto-/Forma", que ficou com um espaço.
_HIFEN_NA_QUEBRA = re.compile(r"(?<=[^\W\d_])-[ \n]-(?=[^\W\d_])|(?<=[a-zà-ÿ]{3})-[ \n](?=[A-ZÀ-Ý][a-zà-ÿ]{2})")


def _titulo_da_secao(texto):
    """"ConheCimentos espeCífiCos": o título em versalete, que o PDF escreve com as letras misturadas."""
    return texto.capitalize() if texto and re.search(r"[a-zà-ÿ][A-ZÀ-Ý]", texto) else texto


# "ABCD/011-Sineiro 12/7/2007 10:20:40": o carimbo da impressão, no pé da folha.
_CARIMBO = re.compile(r"\s*(?:\b[A-Z]{4}/\d{2,3}-\S+\s+)?\b\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}:\d{2}(?:\s+\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}:\d{2})*")


_MARCA_SOZINHA = re.compile(r"(?:(?<=\n)|\A)[ \t]*\*{1,4}[ \t]*(?:\n|\Z)")  # o negrito de uma linha em branco: "constituição de renda\n**"


def limpar(lida):
    """O que o PDF da Vunesp estraga nas questões: as letras ("Especíﬁ cos", "denun\u00ad ciando"), o título da matéria
    seguinte no fim da alternativa, e o comando das próximas questões ("... responda às questões de números 26 a 28")."""

    def certo(texto):
        texto = _CONTROLE.sub("", _MACIO.sub("", _MACIO_REPETIDO.sub("-", _ligaduras(texto)))) if texto else texto
        texto = _CARIMBO.sub("", _HIFEN_NA_QUEBRA.sub("-", texto)).strip() if texto else texto
        if texto and len(_MARCA_SOZINHA.findall(texto)) == 1:  # com mais de uma, é o desenho que um programa imprime
            texto = _MARCA_SOZINHA.sub("", texto).strip() or texto
        return texto

    def sem_rascunho(texto):  # o papel de rascunho no meio da coluna
        return _RASCUNHO.sub("", texto).strip() or texto

    for q in lida["questoes"]:
        if q.get("secao"):
            q["secao"] = _titulo_da_secao(q["secao"])
        q["enunciado"] = _RODAPE_NO_COMECO.sub("", _sem_titulos(sem_rascunho(certo(q["enunciado"])), _TITULOS_NO_COMECO))
        q["alternativas"] = [_sem_titulos(sem_rascunho(certo(a)), _TITULOS_NO_FIM) for a in q["alternativas"]]
        if q["alternativas"] and (m := _COMANDO.search(q["alternativas"][-1])) and int(m[1]) > q["numero"] and m.start() > 0:
            q["alternativas"][-1] = _sem_titulos(q["alternativas"][-1][: m.start()], _TITULOS_NO_FIM)
        q["enunciado"] = re.sub(rf"\A0*{q.get('numero')}\.\s+(?=[A-ZÀ-Ý“\"*])", "", _titulo_na_linha_dele(q["enunciado"], 4))
    for t in lida["textos"].values():
        t["conteudo"] = _titulo_na_linha_dele(certo(t["conteudo"]))
    return lida


_OUTRA_DENTRO = re.compile(r"\(A\).{1,900}?\(B\).{1,900}?\(C\).{1,900}?\(D\)", re.S)


def inteiras(questoes):
    """Sem as que engoliram as alternativas de outra: a página veio com as colunas misturadas."""
    return [q for q in questoes if not any(_OUTRA_DENTRO.search(t) for t in (q["enunciado"], *q["alternativas"]))]


# As letras do código do concurso que a Vunesp usa para alguns órgãos.
_LETRAS = {"CASA": "Fundação CASA", "SEAP": "SAP/SP", "ITSP": "ITESP", "VNSP": "UNESP", "UJCA": "UNESP", "UNAS": "UNESP", "USJC": "UNESP", "UESO": "UNESP", "EMUB": "São Paulo Urbanismo", "PDES": "PRODEST/ES", "SEED": "SEE/SP",
           "CTSB": "CETESB", "IMOF": "Imprensa Oficial/SP", "PMPP": "Pref. Presidente Prudente/SP"}  # fmt: skip


def orgao_da_capa(texto):
    """O órgão deste módulo cujo nome está na capa, ou None. (O das outras bancas: ver baixadas.orgao_da_capa.)"""
    onde = re.sub(r"\s+", " ", chave(texto))
    if re.search(r"\bcampus de [a-z]+|\bcampus do litoral|universidade estadual paulista", onde):
        return "UNESP", ORGAOS["UNESP"]
    achados = [(sigla, nome) for sigla, nome in ORGAOS.items() if len(nome) > 18 and re.sub(r" (?:do estado )?de sao paulo$", "", chave(nome)) in onde]
    return max(achados, key=lambda a: len(a[1])) if achados else None


def _maioria(contagem, parte=0.7):
    if not contagem:
        return None
    qual, quantas = contagem.most_common(1)[0]
    return qual if quantas >= parte * sum(contagem.values()) else None


def completar_orgaos(provas):
    """Provas com o mesmo código de concurso (o do rodapé) são do mesmo órgão e ano: a que não sabe aprende com as
    irmãs. `provas`: [{"orgao", "ano", "concurso"}], mudadas aqui. O código também diz o ano (PMIP1801: 2018)."""
    do_codigo, das_letras, anos = {}, {}, {}
    # "Pref. Suzano", tirado da capa, e "Pref. Suzano/SP", do nome da pasta: vale o que diz o estado.
    com_estado = {p["orgao"][0].split(" ", 1)[1].split("/")[0]: p["orgao"][0][-3:] for p in provas if p["orgao"] and re.match(r"(?:Pref\.|Câmara) .+/[A-Z]{2}$", p["orgao"][0])}
    for p in provas:
        if p["orgao"] and re.match(r"(?:Pref\.|Câmara) [^/]+$", p["orgao"][0]):
            estado = com_estado.get(p["orgao"][0].split(" ", 1)[1], "")
            p["orgao"] = p["orgao"][0] + estado, p["orgao"][1] + estado
    for p in provas:
        codigo = p.get("concurso")
        if codigo and p["ano"] and abs(p["ano"] - 2000 - int(codigo[4:6])) > 2:
            p["ano"] = None  # a página disse 2004, e a prova impressa é de 2025
        if codigo and p["orgao"]:
            do_codigo.setdefault(codigo, Counter())[p["orgao"]] += 1
            das_letras.setdefault(codigo[:4], Counter())[p["orgao"]] += 1
        if codigo and p["ano"]:
            anos.setdefault(codigo, Counter())[p["ano"]] += 1
    for p in provas:
        codigo = p.get("concurso")
        if not codigo:
            continue
        certo = _LETRAS.get(codigo[:4])
        if certo:
            p["orgao"] = (certo, ORGAOS.get(certo) or f"Prefeitura de {certo[6:]}")
        elif not p["orgao"]:
            p["orgao"] = _maioria(do_codigo.get(codigo)) or _maioria(das_letras.get(codigo[:4]))
        if not p["ano"]:
            do_ano = int(codigo[4:6])
            p["ano"] = anos[codigo].most_common(1)[0][0] if codigo in anos else 2000 + do_ano if do_ano < 40 else None
