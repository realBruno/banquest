"""A capa do caderno (as instruções do fiscal) e outras sobras da folha que entraram num texto de apoio ou numa questão.

A capa vem antes do primeiro texto, e às vezes logo antes da primeira questão: a leitura a tomava por um texto de apoio
("Ao sair, você entregará ao fiscal a folha de respostas..."). O título do caderno, a palavra RASCUNHO e o código de barras do pé
da folha entravam no começo da questão seguinte.
"""

import re

# Cada linha é um assunto das instruções: a capa fala de vários, e um texto que cite o fiscal ou o aparelho eletrônico, só de um.
_DA_CAPA = [re.compile(x, re.I) for x in (
    r"\bfisca(?:l|is)\b.*\b(?:sala|caderno|folha|sa[íi]da|entreg|abrir)|\b(?:sala|caderno|folha|entreg\w+|ordem|autoriza[çc][ãa]o)\b.*\bfisca(?:l|is)\b",
    r"folha\s+(?:intermedi[áa]ria\s+|definitiva\s+)?de\s+respostas?\b|\bcart[ãa]o[- ]respostas?\b",
    r"\bcaneta\s+esferogr[áa]fica|\bcaneta\s+de\s+tinta",
    r"impress[õo]es\s+digitais|detec(?:[çc][ãa]o|tor(?:es)?)\s+de\s+metais",
    r"\b(?:este|seu|o)\s+caderno\s+(?:de\s+(?:prova|quest[õo]es)s?\s+)?(?:cont[ée]m|est[áa]\s+completo)|\bcom\s+a\s+capa\s+voltada|\bdestacar\s+esta\s+capa|\bpoder[áa]\s+ser\s+destacada",
    r"\baparelhos\s+eletr[ôo]nicos",
    r"\b(?:dura[çc][ãa]o|tempo\s+(?:dispon[íi]vel|total))\b.*\bprova|\bsa[íi]da\s+(?:definitiva\s+)?da\s+sala|\bsair\s+da\s+sala",
    r"elimina[çc][ãa]o\s+(?:sum[áa]ria\s+)?do\s+(?:candidato|concurso)",
    r"assine\s+seu\s+nome|\bassinatura\s+do(?:\(a\))?\s+candidato|\bconfira\s+seus?\s+(?:nome|dados)",
    r"leia\s+cuidadosamente\s+(?:todas\s+)?as\s+quest[õo]es|voc[êe]\s+(?:receber[áa]|recebeu)\b.*\b(?:folha|caderno)",
    r"letras\s+mai[úu]sculas\s+e\s+min[úu]sculas\W*$|\bboa\s+(?:sorte|prova)\W*!|\bqualquer\s+outro\s+meio\s+que\s+n[ãa]o\s+seja",
    r"^\W*nenhuma\s+reclama[çc][ãa]o\s+sobre|\bcandidatos,?\s+que\s+terminarem|\b[úu]ltim[oa]s?(?:\([oa]s\))?\s+candidat",
)]  # fmt: skip
_FIGURA = re.compile(r"\[figura (\d+)\]")
# O pé e o alto da folha no meio da questão.
_SOBRA = re.compile(
    r"^\W*(?:(?-i:RASCUNHOS?)|espa[çc]o\s+livre)\W*$"
    r"|^.*\bcaderno\s+de\s+prova\s*-\s*tipo\s+\d+\b.*\b[Il1]{3,}\b.*$"
    r"|^\W*CADERNO\s+DE\s+PROVA\s*[–-]\s*\d+\s*[–-](?-i:[^a-z]){10,160}$", re.M | re.I)  # fmt: skip
_NO_COMECO = re.compile(r"^(?:(?:Ti)?po\s+\d\s*[–-]\s*Cor\s+\w+\s*[–-]\s*Página\s+\d+\s*\n|\*\*RASCUNHOS\s*\*\*\s*|(\*\*)RASCUNHOS\s+|RASCUNHOS\s+(?=[A-ZÀ-Ý]))")
_NO_FIM = re.compile(r"\s*(?:\bCADERNO\s+DE\s+PROVA\s*[–-]\s*\d+\s*[–-][^a-z]{10,160}|\bGABARITO\s+1\s+(?:[A-E]|ANULADA)\s+\d+\s+(?:[A-E]|ANULADA)\b[^a-z]*)\s*$")

# O cabeçalho da folha seguinte, que caiu no começo da questão (ou no fim da alternativa, ou do texto).
_CABECALHO = re.compile(
    r"\A\W*Concurso\s+P[úu]blico\s*[–-]\s*N[úu]cleo\s+de\s+Concursos\s+e\s+Promo[çc][õo]es\s+de\s+Eventos\s*[–-]\s*NUCEPE\s*\*\*\s*/\s*CARGO:[^*\n]+\*\*\s*"
    r"|\A(?:[^\n]{4,90}\n)?\*\*PREFEITURA\s+DE\s+[A-ZÀ-Ý ]{3,40}/\s*20\d\d(?:\s+CONCURSO\s+P[ÚU]BLICO)?\*\*\n"
    r"|(?:\nPROVA\s+DE\s+REDA[ÇC][ÃA]O)?\n\*\*PREFEITURA\s+DE\s+[A-ZÀ-Ý ]{3,40}/\s*20\d\d(?:\s+CONCURSO\s+P[ÚU]BLICO)?\*\*\s*\Z"
    r"|\A\*\*(?-i:[a-zà-ú]{1,9})\.?\*\*\n(?=(?-i:[A-ZÀ-Ý]))|\A\*\*(?-i:encontram|est[ãa]o)[^*\n]{0,20}\bfinal\s+da\s+prova[^*\n]{0,40}\*\*\n"
    r"|\A\W*Concurso\s+P[úu]blico\s+para\s+[^\n]{10,90}\s+FGV\s*[‐-]\s*Projetos\s*\n"
    r"|\s*\*\*__Universidade\s+Federal\s+Fluminense__\*\*\s*\Z|\A\*\*__Universidade\s+Federal\s+Fluminense__\*\*\s*")
_ENDERECO_DO_BUSCADOR = re.compile(r"^https?://www\.google\.com(?:\.br)?/?[ ]*(?:\n|\Z)", re.M)  # a "fonte" da figura


def tirar(lida):
    """Tira a capa e as sobras dos textos e das questões de uma prova lida. Um texto que era só a capa deixa de existir."""
    textos = lida.get("textos") or {}
    vazios = set()
    for chave, t in textos.items():
        conteudo, imagens = sem_capa(t["conteudo"], t.get("imagens") or [])
        t["conteudo"], t["imagens"] = sem_sobras(conteudo), imagens
        if not t["conteudo"] and not imagens:
            vazios.add(str(chave))
    if vazios:
        lida["textos"] = {k: t for k, t in textos.items() if str(k) not in vazios}
    for q in lida.get("questoes") or []:
        if vazios and str(q.get("texto")) in vazios:
            q["texto"] = None
        if q.get("enunciado"):
            conteudo, imagens = sem_capa(q["enunciado"], q.get("imagens") or [], da_questao=True)
            q["enunciado"], q["imagens"] = sem_sobras(conteudo), imagens
        q["alternativas"] = [sem_sobras(a) for a in q.get("alternativas") or []]


def sem_capa(conteudo, imagens, da_questao=False):
    """(conteúdo, imagens) sem as instruções da capa. São três linhas de instrução ou mais, de dois assuntos (de quatro, na questão)."""
    linhas = conteudo.split("\n")
    marcadas = {k: {n for n, assunto in enumerate(_DA_CAPA) if assunto.search(l)} for k, l in enumerate(linhas)}
    marcadas = {k: quais for k, quais in marcadas.items() if quais}
    if len(marcadas) < 3 or len(set().union(*marcadas.values())) < (4 if da_questao else 2):
        return conteudo, imagens
    antes, depois = linhas[: min(marcadas)], linhas[max(marcadas) + 1 :]
    if not da_questao and not _tem_texto(depois):
        depois = []  # a data, "Folha Intermediária de Respostas", os títulos das partes
    if len(depois) > 5 and all(_FIGURA.fullmatch(l.strip()) for l in depois[:5]):  # as fileiras de bolinhas da folha de respostas
        depois = depois[next((k for k, l in enumerate(depois) if not _FIGURA.fullmatch(l.strip())), 0) :]
    while antes and not re.search(r"[.?!:;)”\"\]]\W*$", antes[-1]):
        antes.pop()  # o título do caderno, em cima das instruções
    if not _tem_texto(antes):
        antes = []
    if da_questao and not "".join(depois).strip():
        return conteudo, imagens
    return _renumerar("\n".join(antes + depois).strip(), imagens)


def _tem_texto(linhas):
    return any(len(_FIGURA.sub("", l).strip()) >= 60 and re.search(r"[.,;:?!]", l) for l in linhas)


def _renumerar(conteudo, imagens):
    ficam = []

    def nova(m):
        n = int(m[1])
        if not 1 <= n <= len(imagens):
            return m[0]
        if n not in ficam:
            ficam.append(n)
        return f"[figura {ficam.index(n) + 1}]"

    conteudo = _FIGURA.sub(nova, conteudo)
    return conteudo, [imagens[n - 1] for n in ficam]


def _sem_sobras(texto):
    if not texto:
        return texto
    limpo = _NO_FIM.sub("", _NO_COMECO.sub(lambda m: m[1] or "", _SOBRA.sub("", texto)))
    if limpo == texto:
        return texto
    return re.sub(r"\n{3,}", "\n\n", limpo).strip() or texto


def sem_sobras(texto):
    texto = _sem_sobras(texto)
    if "‟" in (texto or ""):  # a letra da folha troca as aspas simples: „outras vozes‟
        texto = texto.replace("„", "‘").replace("‟", "’")
    limpo = _ENDERECO_DO_BUSCADOR.sub("", _CABECALHO.sub("", texto or ""))
    return texto if limpo == (texto or "") else limpo.strip() or texto
