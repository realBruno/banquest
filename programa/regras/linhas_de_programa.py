"""Programas de computador impressos na questão: cada linha do programa fica na sua linha, com o recuo dela.

Quem junta as linhas do PDF em parágrafos (`pdf.juntar_linhas`) juntava também as do programa: "def f(x): return x * 2 print(f(3))".
Em Python, o recuo diz o que está dentro do quê: sem ele, a questão não tem resposta."""

import re

ESPACO = "\u00a0"  # o recuo: a tela junta os espaços comuns, e este não
_NUMERO_DA_LINHA = re.compile(r"^(\d{1,3})[.:]?(?:\s+(?=\S)|$)")
_NUMERO = re.compile(r"^\W{0,2}\d{1,3}[.:]?\s+(?=\S)")
_SQL = (r"SELECT|FROM|WHERE|INSERT(?: INTO)?|CREATE|UPDATE|DELETE(?: FROM)?|ALTER|DROP|GRANT|REVOKE|VALUES?|SET|GROUP BY|ORDER BY|HAVING|UNION|EXCEPT|INTERSECT|"
        r"(?:INNER |LEFT |RIGHT |FULL |OUTER |NATURAL )*JOIN|BEGIN|END|DECLARE|COMMIT|ROLLBACK|PRIMARY KEY|FOREIGN KEY|REFERENCES|CONSTRAINT|LIMIT")  # fmt: skip
_FORTES = re.compile(
    r"^(?:</?[A-Za-z!?][^>]*>?|<\?|//|/\*|\*/|--\s?\w|#\s*(?:include|define|!/)|[{}]+[)\]]*[;,]?$|[)\]]+;$|\}\s*(?:else|catch|while|finally|;)|@\w+$)"
    r"|^(?:import|using|package)\s+[\w.*]+;?$|^from\s+[\w.]+\s+import\b|^(?:namespace|use)\s+[\w\\]+(?:\s+as \w+)?;"
    r"|^(?:public|private|protected|static|final|abstract|internal)\s+(?:\w|<)"
    r"|^(?:abstract |final )?(?:class|interface)\s+\w+\s+(?:extends|implements)\s+\w"
    r"|^(?:def|function|procedure|class|interface|struct|void|int|float|double|char|boolean|bool|string|long|unsigned|var|let|const|enum)\s+[\w&$*\[\]<>]+.{0,2}[\s({:;=,\[]*"
    r"(?:[({:;=]|$)"
    r"|^(?:for|foreach|while|if|elif|else if|switch|catch|with|until|enquanto|para|se|repita|caso)\b.*(?:[({:;]|\)|\b(?:do|then|fa[çc]a|ent[ãa]o))\s*$"
    r"|^(?:else|try|do|finally|sen[ãa]o|in[íi]cio|begin|end|fim|fimse|fim[- ]?(?:se|para|enquanto|algoritmo|fun[çc][ãa]o)|end(?:if|while|for)?|repita|var|vari[áa]veis)\s*[:;.{]?$"
    r"|^(?:print\w*|echo|return|break|continue|write\w*|read\w*|escreva\w*|leia|scanf|cout|cin|puts|console\.\w+|System\.\w+[\w.]*)\b\s*(?:[(;\"'<>$-]|$|\w+(?:\s*[-+*/%]\s*\w+)*;?$|.*[;(])"
    r"|^[$@]?[\w.$\[\]>-]+(?:\[[^\]]*\])*\s*(?:=|:=|<-|←|\+=|-=|\*=|\+\+|--)\s*(?:[^\s=].*)?$"
    r"|^(?:\w+\s+)?[\w.]+(?:\((?!(?:as?|[eo]?s|AS?|[EO]?S|\.+|…)\))|\s\((?=[^()\s]+, ))[^()]*(?:\([^()]*\)[^()]*)*\)\s*[;{:]?$"
    r"|^\s*[.#][\w-]+\s*\{|^(?:color|background|font|text|margin|padding|border|width|height|display|position|float|top|left|right|bottom|overflow|flex|grid)[\w-]*\s*:[^:;]+;?$"
    r"|[{}]\s*$|^(?:\w+[\s*]+){0,2}[*&$]?[\w.$\[\]>+*-]+\s*=.*;\s*$|(?:\w\([^()]*\)|[A-Za-z_]\w*\.[a-z]\w*|->|::|\w\[[^\]]*\]|\w\s*\+\+|\"\s*\)).*;\s*$|^[A-Za-z_]\w*[*\s]\s*[*\w]+(?:\[\w*\])*(?:,\s*[*\w]+)*;$|^(?:" + _SQL + r")(?:\s|\(|;|$)"
)  # fmt: skip
_PALAVRA = re.compile(r"(?<![\w.(\"'“‘$/<-])[a-zà-ü]{2,}(?=[\s,]|$)")
_DE_PROGRAMA = {"def", "for", "in", "if", "else", "while", "do", "int", "void", "char", "float", "double", "string", "public", "static", "private", "class", "new",
                "return", "print", "import", "from", "as", "and", "or", "not", "range", "var", "let", "const", "function", "select", "where", "begin", "end", "then",
                "se", "para", "de", "até", "faça", "então", "enquanto", "leia", "escreva", "inteiro", "real", "echo", "integer", "values", "into", "table",
                "null", "true", "false", "extends", "implements", "throws", "try", "catch", "boolean", "long", "varchar", "set", "by", "on", "is", "like"}  # fmt: skip
_ITEM = re.compile(r"^(?:[IVX]+\s*[.)–-]|\(\s*\)|\(?[a-eA-E]\s?\)|[-•●▪])\s*")
_SO_CONTA = re.compile(r"^[A-Za-z]{0,3}\w?\s*(?:\([^)]*\))?\s*=[^;\"']*$")  # "x = 3", "f(x) = 2x + 1": pode ser conta


_COMENTARIO = re.compile(r"(?<=[;{})\w])\s*(?://|#\s|--\s|/\*).*$")


_ENDERECO = re.compile(r"<\s*(?:https?:|www\.|[\w-]+\.[\w.-]+/)|Internet:|Acesso em|Dispon[íi]vel em")
_MEDIDA = re.compile(r"\d\s*(?:mmHg|irpm|bpm|º|°)|\w\. [A-ZÀ-Ü][a-zà-ü]+ [a-zà-ü]+")  # "PA = 90 × 60 mmHg. Com base nesse"


def _limpa(linha):
    texto = _NUMERO.sub("", linha.simples.strip().replace("\u200b", ""))
    return _COMENTARIO.sub("", texto).strip()


def forte(texto):
    """A linha só pode ser de um programa (ou quase)."""
    if not texto or _ITEM.match(texto) or not _FORTES.search(texto) or _ENDERECO.search(texto) or _MEDIDA.search(texto):
        return False
    if texto[-1] == ";" and not re.search(r"[=(){}<>\[\]._$&*\\]|^(?:private|public|protected|import|using|package|int|char|float|double|return|break|continue|end|long|string|bool|var)\b|^(?:" + _SQL + r")\b", texto[:-1]):
        return False
    comuns = [p for p in _PALAVRA.findall(re.sub(r"\"[^\"]*\"|'[^']*'|“[^”]*”|//.*|/\*.*|#.*", "", texto)) if p not in _DE_PROGRAMA]
    return len(comuns) <= 3 or len(comuns) <= 6 and len(re.findall(r"[=(){};<>$\[\]]", texto)) >= len(comuns)


def _numeradas(textos, fortes):
    """As posições das linhas de um programa com as linhas numeradas: 1, 2, 3... com os pedaços de linha que ficam no meio."""
    saida, k = set(), 0
    while k < len(textos):
        if (m := _NUMERO_DA_LINHA.match(textos[k])) is None or int(m[1]) > 1:
            k += 1
            continue
        fila, n, j = [k], int(m[1]), k + 1
        while j < len(textos) and j - fila[-1] <= 4:
            if (m := _NUMERO_DA_LINHA.match(textos[j])) is not None and int(m[1]) == n + 1:
                fila.append(j)
                n += 1
            j += 1
        if len(fila) >= 3 and sum(fortes[x] for x in fila) >= 0.4 * len(fila):
            saida |= set(range(fila[0], fila[-1] + 1))
        k = fila[-1] + 1
    return saida


def recuos(linhas):
    """{posição da linha: (recuo dela, recuo depois do número da linha), em espaços} das linhas que são de um programa."""
    visiveis = [k for k, l in enumerate(linhas) if not l.figura and l.simples.strip()]
    textos = [_limpa(linhas[k]) for k in visiveis]
    fortes = [forte(t) for t in textos]
    if sum(fortes) < 2:
        return {}
    numeradas = _numeradas([linhas[k].simples.strip() for k in visiveis], fortes)
    fortes = [f or i in numeradas for i, f in enumerate(fortes)]
    saida, i = {}, 0
    while i < len(visiveis):
        if not fortes[i]:
            i += 1
            continue
        fim, j = i, i + 1
        while j < len(visiveis) and j - fim <= 2:  # uma linha no meio que não parece de programa não o interrompe
            if fortes[j] and all(_do_meio(textos[m]) for m in range(fim + 1, j)):
                fim = j
            j += 1
        grupo = range(i, fim + 1)
        contas = sum(bool(_SO_CONTA.match(textos[g])) for g in grupo)
        if sum(fortes[g] for g in grupo) >= 2 and contas < 0.8 * len(grupo):
            saida |= _medir({visiveis[g]: linhas[visiveis[g]] for g in grupo})
        i = fim + 1
    return saida


def _medir(grupo):
    margem = {}
    for l in grupo.values():  # cada coluna de cada página tem a sua margem
        lugar = (l.pagina, l.coluna)
        margem[lugar] = min(margem.get(lugar, l.x0), l.x0)
    com_numero = {k for k, l in grupo.items() if _NUMERO_DA_LINHA.match(l.simples.strip())}
    menor = min(l.vao for k, l in grupo.items() if not com_numero or k in com_numero)
    saida = {}
    for k, l in grupo.items():
        if k in com_numero:
            saida[k] = (0, min(24, l.vao - menor))
        else:
            saida[k] = (min(24, round((l.x0 - margem[l.pagina, l.coluna]) / max(3.0, 0.5 * l.tamanho)) + (l.vao - menor if not com_numero else 0)), 0)
    return saida


def com_recuo(texto, recuo):
    antes, depois = recuo
    numero = _NUMERO_DA_LINHA.match(texto)
    if depois and numero:
        texto = f"{numero[0].rstrip()} {ESPACO * depois}{texto[numero.end():]}"
    return ESPACO * antes + texto


def _do_meio(texto):
    """Pode estar no meio de um programa: curta, ou com sinais de programa."""
    return len(texto) <= 40 and not re.search(r"[.!?]$", texto) or bool(re.search(r"[=(){};<>$\[\]]", texto)) and len(_PALAVRA.findall(texto)) <= 6
