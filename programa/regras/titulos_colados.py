"""Títulos da prova que a leitura colou na questão.

"CONHECIMENTOS ESPECÍFICOS", "NOÇÕES DE INFORMÁTICA" ou "CONCURSO PÚBLICO", impressos no alto de uma parte da prova, vinham no
começo do enunciado seguinte, ou no fim da última alternativa (ou do último item) da parte anterior.

Título de poema, de notícia ou de quadro não sai: só sai o que nomeia uma parte da prova.
"""

import re

_MATERIAS = (
    r"CONHECIMENTOS?\b|NOÇÕES\s+(?:BÁSICAS\s+|GERAIS\s+)?(?:DE|EM|SOBRE)\b|(?:DIDÁTICA\s+GERAL\s+E\s+)?LEGISLAÇÃO\b|LEG\.\s+APLICADA"
    r"|LÍNGUAS?\s+(?:PORTUGUESA|INGLESA|ESPANHOLA|ESTRANGEIRA|FRANCESA)|RACIOCÍNIO\s+LÓGICO|(?:MICRO)?INFORMÁTICA\s*(?:$|BÁSICA|E\s|APLICADA)|MATEMÁTICA\s*(?:$|E\s|BÁSICA|FINANCEIRA)"
    r"|ATUALIDADES?\s*(?:$|E\s|[,/–-])|DIREITOS?\s+(?:CIVIL|PENAL|PROCESSUA|CONSTITUCIONAL|ADMINISTRATIVO|TRIBUTÁRIO|FINANCEIRO|EMPRESARIAL|COMERCIAL|DO\s+(?:TRABALHO|CONSUMIDOR)|PREVIDENCIÁRIO|ELEITORAL|AMBIENTAL|INTERNACIONAL|ECONÔMICO|AGRÁRIO|URBANÍSTICO|HUMANOS)"
    r"|ÉTICA\s+(?:E\s+\w+\s+)?NO\s+SERVIÇO|CRIMINOLOGIA\s*$|CIDADANIA\s+E\s+NOÇÕES|FORMAÇÃO\s+(?:GERAL|ESPECÍFICA)\s*$|PROVA\s+OBJETIVA\s*$|PORTUGUÊS\s*$|INGLÊS\s*$|FÍSICA\s*$|QUÍMICA\s*$|BIOLOGIA\s*$|HISTÓRIA\s*$|GEOGRAFIA\s*$"
)
_DA_PROVA = (
    r"(?:.*\bCONCURSO\s+PÚBL|CADERNO\s+DE\s+PROVA|PREFEITURA\s.*20\d\d|PROFISSIONAL\s+DE\s+EDUCAÇÃO\s+[IVX]+\s*[-–]|(?:BLOCO|GRUPO|MÓDULO|PARTE)\s+(?:[IVX]+|\d)\s*$|RASCUNHOS?\s*$|[A-ZÀ-Ý][A-ZÀ-Ý .–-]*\s?/\s?20\d\d\s*$|\(SE\s+NECESSÁRIO,\s+UTILIZE)"
)
_TITULO = re.compile(rf"(?:\d{{1,3}}\s*[.–-]\s*)?(?:{_MATERIAS}|{_DA_PROVA})")
_INSTRUCAO = re.compile(r"folha de respostas|correção da sua prova|errar a resposta|divergências entre estas|=\s*(?:Superior\s+)?Tribunal", re.I)


def _nua(linha):
    return re.sub(r"\s*[–-]\s*\d{1,3}\s+[Qq]uest(?:ões|ão)$", "", re.sub(r"[*_]", "", linha).strip(" .:\t"))


def _maiusculas(linha):
    nua = _nua(linha)
    return bool(nua) and not re.search(r"[a-zà-ÿ]", nua) and "[FIGURA" not in nua and "[figura" not in linha


def e_titulo(linha):
    nua = _nua(linha)
    return _maiusculas(linha) and len(re.findall(r"[A-ZÀ-Ý]", nua)) >= 6 and _TITULO.match(nua) is not None


def do_comeco(texto):
    """Sem os títulos do alto. Também sem o fim da questão anterior, quando ele vem antes do título."""
    linhas = (texto or "").split("\n")
    fica = 0
    for k, linha in enumerate(linhas[:6]):
        if e_titulo(linha):
            fica = k + 1
        elif not _maiusculas(linha) and linha.strip() and not re.fullmatch(r"[*_\d,;. e]+", linha):
            break
    if not fica:
        # ". / (D) responsabilidade... / CONHECIMENTOS ESPECÍFICOS / Segundo a literatura...": o resto da questão anterior.
        k = next((k for k, l in enumerate(linhas) if e_titulo(l) and re.match(r"CONHECIMENTOS?\b", _nua(l))), None)
        antes = "\n".join(linhas[:k]) if k else ""
        if antes and "[figura" not in antes and (re.match(r"[\s.,;)]|[a-zà-ÿ]", antes) or re.match(r"[\s.]*\([B-E]\)", antes)) and re.search(r"\([C-E]\)", antes):
            fica = k + 1
    resto = "\n".join(linhas[fica:]).strip()
    if not fica or len(re.findall(r"[^\W\d_]", resto)) < 15 or re.match(r"[*_]*[a-zà-ÿ,;]", resto):
        return texto
    return resto


def do_fim(texto):
    """Sem o título da parte seguinte da prova, depois do ponto final da frase."""
    linhas = (texto or "").split("\n")
    for k in range(1, len(linhas)):
        if not e_titulo(linhas[k]) or not re.search(r"[.;!?”\"][*_\s]*$", linhas[k - 1]):
            continue
        depois = linhas[k:]
        if "[figura" not in "\n".join(depois) and (all(_maiusculas(l) for l in depois if l.strip()) or len(depois) <= 4 and re.match(r"CONHECIMENTOS?\b|LEGISLAÇÃO|NOÇÕES", _nua(linhas[k]))):
            return "\n".join(linhas[:k]).rstrip()
    ultimas = len(linhas)
    while ultimas > 1 and _nome_de_materia(linhas[ultimas - 1]):
        ultimas -= 1
    if ultimas < len(linhas) and re.search(r"[^\W\d_]{3}[)”\"]?[.;][*_\s]*$", linhas[ultimas - 1]):
        return "\n".join(linhas[:ultimas]).rstrip()
    m = re.match(r"([\d.,]+\s?%?\.?)\s+(.+)$", texto or "", re.S)  # a alternativa "72%", com o título na mesma linha
    if m and e_titulo(m[2].split("\n")[0]) and all(_maiusculas(l) for l in m[2].split("\n")):
        return m[1]
    return texto


def _nome_de_materia(linha):
    """"SISTEMAS HIDRÁULICOS DE SANEAMENTO", sozinho depois do ponto final: só palavras, nada de sigla, código ou fórmula."""
    nua = _nua(linha)
    palavras = re.findall(r"[^\W\d_]+", nua)
    return _maiusculas(linha) and re.fullmatch(r"(?:\d{1,2}\s+)?[A-ZÀ-Ý ,/–-]+", nua) is not None and len(palavras) >= 2 and sum(len(p) >= 5 for p in palavras) >= 2


# As últimas frases das instruções do Cebraspe, que às vezes ficavam na frente do primeiro texto.
_FIM_DAS_INSTRUCOES = re.compile(
    r"(?:utilizad[oa]s?\s+para\s+(?:anotações(?:,\s*rascunhos?)?(?:\s+etc)?|rascunhos?)|premissas?(?:\(s\))?\s+para\s+o\s+julgamento\s+da\s+assertiva\s+proposta"
    r"|documento\s+válido\s+para\s+a\s+correção\s+d[ae]s?\s+suas?\s+provas?(?:\s+objetivas?)?|respostas,\s+único\s+docume[^.\n]{0,60})\s*\.?\s*")
_FIM_DO_TEXTO = re.compile(r"\s*!\s?F\s?i\s?m\s?D\s?o\s?T\s?e\s?x\s?t\s?o\s?!\s*")


def _sem_instrucoes(conteudo):
    fim = max((m.end() for m in _FIM_DAS_INSTRUCOES.finditer(conteudo[:4000])), default=0)
    resto = conteudo[fim:].lstrip(" \n•▪")
    return resto if fim and "[figura" not in conteudo[:fim] and len(re.findall(r"[^\W\d_]", resto)) >= 40 else conteudo


def do_texto(conteudo):
    """O texto de apoio sem as instruções da prova que vieram antes dele, e com a primeira linha do parágrafo junto do resto dele."""
    conteudo = _sem_instrucoes(_FIM_DO_TEXTO.sub("\n\n", conteudo or "").strip())
    conteudo = re.sub(r"(?<=[^\s.!?:;…\]>)”\"*_])\n\n(?=[a-zà-ú(])", " ", conteudo)
    linhas = conteudo.split("\n")
    for k, linha in enumerate(linhas):
        antes = "\n".join(linhas[:k])
        if e_titulo(linha) and (not antes.strip() or _INSTRUCAO.search(antes) and "[figura" not in antes):
            resto = "\n".join(linhas[k + 1 :]).strip()
            return resto if len(re.findall(r"[^\W\d_]", resto)) >= 40 else conteudo
        if antes.strip() and not _INSTRUCAO.search(antes) and len(antes) > 1500:
            break
    return conteudo


def arrumar(enunciado, alternativas):
    """(enunciado, alternativas) sem os títulos colados."""
    novas = [do_fim(a) for a in alternativas]
    return do_comeco(enunciado) if novas else do_fim(do_comeco(enunciado)), novas
