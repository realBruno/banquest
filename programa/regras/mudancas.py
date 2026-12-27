"""As mudanças que a banca faz no gabarito depois dos recursos: questões dadas a todos (atribuídas ou
anuladas) e respostas trocadas. Vêm num documento à parte, que vale para todos os cargos do concurso:

    ALTERAÇÃO DE GABARITOS
    Analista Judiciário – Área Administrativa (C03)
    Questão 60 tipo 1 A
    Questão 60 tipo 2 B

Uma questão com letra teve a resposta trocada; sem letra, foi dada a todos.
"""

import re

from programa.regras.texto import chave

ANULADA = None
PAGINAS = 6  # documento maior do que isto é outra coisa (uma prova, um edital de abertura)

_TITULO = re.compile(r"atribu(?:i|í)|alterar? (?:o|os) gabarito|(?:altera|corre)[çc][ãa]o de gabarito|\banulad", re.I)
_ENTRADA = re.compile(
    # "Questão 12 tipo 1 B", "Questão 2 - Tipo 1 - A para C", "Questão 43 - Tipo 1 - Alterar gabarito de A para B"
    r"(?i:quest[ãa]o)\s+(?P<na>\d{1,3})\s*[-–]?\s*(?i:tipo)\s+(?P<ta>\d)\b"
    r"(?:\s*[-–]?\s*(?i:alterar gabarito de\s+)?(?:[A-E]\s+para\s+(?P<ma>[A-E])|(?P<la>[A-E]))\b(?!\s*[-–/]))?"
    # "TIPO 1 – QUESTÃO Nº 16 – CORRETA ALTERNATIVA: D", "TIPO 1, 2, 3, 4 e 5 – QUESTÃO Nº 25"
    r"|(?i:tipos?)\s+(?P<tb>\d(?:\s*(?:,|e)\s*\d)*)\s*[-–]\s*(?i:quest[ãa]o)\s*(?:(?i:n)[ºo°]\.?\s*)?(?P<nb>\d{1,3})\b"
    r"(?:\s*[-–]\s*(?i:correta alternativa)\s*:?\s*(?P<lb>[A-E])\b)?"
    # tabela: "45 Tipo 1 C para A"
    r"|\b(?P<nc>\d{1,3})\s+Tipo\s+(?P<tc>\d)\b(?:\s+[A-E]\s+para\s+(?P<lc>[A-E])\b)?"
    # tabela: "Tipo 1 39 D", "Tipo 1 47, 51 e 57"
    r"|\bTipo\s+(?P<td>\d)\s+(?P<nd>\d{1,3}(?:(?:\s*,\s*|\s+e\s+)\d{1,3})*)\b(?:\s+(?P<ld>[A-E])\b(?!\s*[-–]))?"
)
_RUIDO = re.compile(
    r"\batribu\S*(?:\s+a\s+todos\s+os\s+candidatos)?|\b(?:altera|corre)[çc][ãa]o\s+de\s+gabaritos?|\bquest[õo]es\s+(?:atribu\S+)?|\banula\S+"
    r"|n[ºu]\S*\s+da\s+quest[ãa]o\s*[-–]\s*tipo\s*[-–]\s*altera[çc][ãa]o|\bn[úu]mero\s+gabarito(?:\s+altera\S+)?|\bprova\s+quest\S+(?:\s+alternativa\s+correta)?",
    re.I)  # fmt: skip
_COMECO_DE_CARGO = re.compile(r"(?=\b(?:analista|t[ée]cnico|auxiliar|oficial)\s+judici[áa]ri[oa]\b|\bpara\s+[oa]s?\s+(?:cargos?|categorias?)\b)", re.I)
_CODIGO = re.compile(r"\(([A-Z]{1,2}\d{0,2})\)|/\s*([A-Z]{1,2}\d{2})\b|\b([A-Z]{1,2}\d{2})\s*[-–]|[-–]\s*([A-Z]{1,2}\d{2})\b|\bCargo\s+([A-Z]{1,2}\d{0,2})\b")
_SEM_PESO = set(
    "area areas especialidade especialidades espec esp apoio especializado especializada para categoria categorias funcional funcionais"
    " cargo cargos dos das com qualificacao codigo opcao".split()
)


def _palavras(cargo):
    cargo = re.sub(r"\ban\.?\s+jud", "analista jud", chave(cargo))
    return {p for p in re.findall(r"[a-z]{3,}", cargo) if p not in _SEM_PESO}


def _parecidas(a, b):
    curta, longa = sorted((a, b), key=len)
    return longa.startswith(curta)


def mesmo_cargo(a, b):
    """As mesmas palavras nos dois, sem contar "área", "especialidade"… e aceitando abreviaturas."""
    a, b = _palavras(a), _palavras(b)
    return bool(a and b) and all(any(_parecidas(x, y) for y in b) for x in a) and all(any(_parecidas(x, y) for x in a) for y in b)


_CARREIRA = set("analista tecnico auxiliar agente oficial judiciario judiciaria judicial controle externo ext cont contr jud tec ana aux nivel".split())


def lembra_o_cargo(a, b):
    """Uma palavra que diz a área, em comum: "AN DE CONT EXT - ESP JURÍDICA" e "Analista de Controle Externo - Jurídica".
    É pouco para juntar duas provas sozinho; serve para confirmar o código impresso no caderno."""
    a, b = (_palavras(x) - _CARREIRA for x in (a, b))
    return any(x[:5] == y[:5] for x in a for y in b if min(len(x), len(y)) >= 5)


def _cargos(titulo):
    """({códigos}, [cargos]) do que está escrito acima das questões."""
    codigos = {next(g for g in m if g).lower() for m in _CODIGO.findall(titulo)}
    limpo = re.sub(r"\s+", " ", _RUIDO.sub(" ", titulo))
    pedacos = _COMECO_DE_CARGO.split(limpo)[1:]
    cargos = []
    for p in pedacos:
        p = re.sub(r"^para\s+[oa]s?\s+(?:cargos?|categorias?\s+funciona\w+)\s*", "", p, flags=re.I)
        p = re.split(r":\s*(?=$)|\s+\b(?:I{1,3}|IV|V)\s*\.|\s\d\.\s", p)[0]
        varias = re.match(r"(.*)especialidades\s*:?\s*(.+)$", p, re.I)
        if varias:  # "Especialidades: Contadoria e Informática"
            cargos += [f"{varias[1]} {e}" for e in re.split(r"\s*,\s*|\s+e\s+", varias[2]) if e.strip(" .")]
        elif _palavras(p):
            cargos.append(re.sub(r"[\s,;:–-]*(?:\be\b)?[\s,;:.–-]*$", "", p))
    return codigos, cargos


def ler(texto):
    """[{"codigos", "cargos", "mudancas": [(tipo, questão, letra ou None)]}]; vazio se não for um desses documentos."""
    texto = re.sub(r"\s+", " ", texto)
    if not _TITULO.search(texto):
        return []
    blocos, fim = [], 0
    for m in _ENTRADA.finditer(texto):
        codigos, cargos = _cargos(texto[fim : m.start()])
        fim = m.end()
        if codigos or cargos:
            blocos.append({"codigos": sorted(codigos), "cargos": cargos, "mudancas": []})
        if not blocos:
            continue
        g = m.groupdict()
        numeros = re.findall(r"\d+", g["na"] or g["nb"] or g["nc"] or g["nd"])
        tipos = re.findall(r"\d", g["ta"] or g["tb"] or g["tc"] or g["td"])
        letra = g["ma"] or g["la"] or g["lb"] or g["lc"] or g["ld"] or ANULADA
        blocos[-1]["mudancas"] += [(t, int(n), letra) for t in tipos for n in numeros]
    return [b for b in blocos if b["mudancas"]]


def da_prova(blocos, codigos, cargos, tipo):
    """{questão: letra ou None} do que muda para esta prova. O código do caderno vale mais do que o nome do cargo."""
    saida = {}
    for b in blocos:
        serve = bool(set(b["codigos"]) & set(codigos)) if b["codigos"] else any(mesmo_cargo(a, c) for a in b["cargos"] for c in cargos)
        if serve:
            saida.update({n: letra for t, n, letra in b["mudancas"] if t == (tipo or "1")})
    return saida
