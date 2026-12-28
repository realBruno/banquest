"""Provas baixadas à mão, guardadas em pastas: uma pasta por banca e, dentro dela, uma pasta por prova.

    <pasta da banca>/Cargo - Órgão - Banca - Ano/   (a prova e o gabarito dela)

O nome da pasta pode não saber o órgão e o ano ("Órgão não informado"): aí vale a capa da prova, ou outra
prova do mesmo concurso (a que tem o mesmo gabarito). Arquivos soltos na pasta da banca, com o código ou
o endereço no começo do nome, também servem (é o jeito antigo de baixar, ver regras/lote.py).

O que o programa não consegue decidir sozinho fica num arquivo de ajustes feitos à mão, ao lado das
provas lidas (ajustes.json): {"arquivo da prova": {"orgao", "sigla", "cargo", "ano", "gabarito" (o arquivo),
"versao" (a ordem dela no gabarito), "versao_da_prova" (o número da versão, 1 a 4, na folha da Vunesp), "respostas", "tipo" (preliminar), "banca" (quando não é a
da pasta), "trocar" ({questão: letra}, um erro da folha), "fora" (o motivo de não trazer)}}.

Uma pasta "Órgão não informado" pode juntar provas de concursos diferentes, com os mesmos nomes de arquivo:
aí o gabarito da prova é o que foi baixado junto com ela (ver `juntos`), ou o do mesmo concurso que está em
outra pasta. O que mudou depois dos recursos vem num documento à parte (ver regras/mudancas.py).

Quando a leitura não separa as alternativas (são desenhos, ou uma tabela), a questão entra com o recorte da
página impressa, e as alternativas remetem a ele.

Usa o leitor geral da importação (regras/leitor.py), afinado para a FCC. O que é próprio da Vunesp (a capa, o
código do concurso, a folha de gabaritos) está em fontes/vunesp.py. Ver PLANO-MAIS-QUESTOES.md.
"""

import hashlib
import json
import pickle
import re
from collections import Counter, defaultdict
from pathlib import Path

from programa.fontes import fgv, vunesp
from programa.regras import bancas, gabarito, hifens, ilegiveis, leitor, lote, mudancas, recortes
from programa.regras.texto import chave, uma_linha

LEITOR = 5  # sobe quando a leitura muda, para as provas serem lidas de novo
LEITORES = {"vunesp": 8, "fcc": 8}  # a versão de cada banca, quando não é a geral: melhorar a leitura de uma não relê as outras
BANCAS = {"fcc": ("FCC", "FCC"), "vunesp": ("Vunesp", "Vunesp")}  # pasta das provas lidas -> (nome da banca no programa, pasta baixada)
ORIGEM = Path.home() / "Documents" / "provas-baixadas"

ESTADOS = {
    "AC": "do Acre", "AL": "de Alagoas", "AM": "do Amazonas", "AP": "do Amapá", "BA": "da Bahia", "CE": "do Ceará",
    "ES": "do Espírito Santo", "GO": "de Goiás", "MA": "do Maranhão", "MG": "de Minas Gerais",
    "MS": "de Mato Grosso do Sul", "MT": "de Mato Grosso", "PA": "do Pará", "PB": "da Paraíba", "PE": "de Pernambuco",
    "PI": "do Piauí", "PR": "do Paraná", "RJ": "do Rio de Janeiro", "RN": "do Rio Grande do Norte", "RO": "de Rondônia",
    "RR": "de Roraima", "RS": "do Rio Grande do Sul", "SC": "de Santa Catarina", "SE": "de Sergipe",
    "SP": "de São Paulo", "TO": "do Tocantins",
}  # fmt: skip
TIPOS_DE_ORGAO = {
    "TCE": "Tribunal de Contas do Estado", "DPE": "Defensoria Pública do Estado", "MPE": "Ministério Público do Estado",
    "PGE": "Procuradoria-Geral do Estado", "SEFAZ": "Secretaria da Fazenda do Estado", "TJ": "Tribunal de Justiça do Estado",
    "TRE": "Tribunal Regional Eleitoral", "ALE": "Assembleia Legislativa do Estado",
    "ASSEMBLEIA LEGISLATIVA": "Assembleia Legislativa do Estado",
}  # fmt: skip
ORGAOS = {  # sigla -> nome; quando a capa ou o endereço trazem um dos dois, saem os dois
    "BACEN": "Banco Central do Brasil", "BAHIAGÁS": "Companhia de Gás da Bahia", "COPERGÁS": "Companhia Pernambucana de Gás",
    "PBGÁS": "Companhia Paraibana de Gás", "CNMP": "Conselho Nacional do Ministério Público",
    "METRÔ/SP": "Companhia do Metropolitano de São Paulo", "SABESP": "Companhia de Saneamento Básico do Estado de São Paulo",
    "SANASA": "Sociedade de Abastecimento de Água e Saneamento de Campinas", "MPU": "Ministério Público da União",
    "SEMA/MA": "Secretaria de Estado de Meio Ambiente e Recursos Naturais do Maranhão",
    "SEAD/AP": "Secretaria de Estado da Administração do Amapá",
    "SJDH/BA": "Secretaria da Justiça, Cidadania e Direitos Humanos da Bahia", "AFAP": "Agência de Fomento do Amapá",
    "DNOCS": "Departamento Nacional de Obras Contra as Secas", "UFT": "Universidade Federal do Tocantins",
    "CEAL": "Companhia Energética de Alagoas", "CREMESP": "Conselho Regional de Medicina do Estado de São Paulo",
    "SERGAS": "Sergipe Gás", "NOSSA CAIXA": "Nossa Caixa Desenvolvimento", "ARCE": "Agência Reguladora de Serviços Públicos Delegados do Estado do Ceará",
    "CVM": "Comissão de Valores Mobiliários", "ANS": "Agência Nacional de Saúde Suplementar", "TST": "Tribunal Superior do Trabalho",
    "SEE/MG": "Secretaria de Estado de Educação de Minas Gerais", "MPC/MT": "Ministério Público de Contas do Estado de Mato Grosso",
    "TCM/CE": "Tribunal de Contas dos Municípios do Estado do Ceará", "INFRAERO": "Empresa Brasileira de Infraestrutura Aeroportuária",
    "FUNAPE": "Fundação de Aposentadorias e Pensões dos Servidores do Estado de Pernambuco", "SPPREV": "São Paulo Previdência",
    "FUNDAÇÃO FLORESTAL/SP": "Fundação para a Conservação e a Produção Florestal do Estado de São Paulo",
    "MARE": "Ministério da Administração Federal e Reforma do Estado",
}  # fmt: skip
DE_REGIAO = {"TRT": "Tribunal Regional do Trabalho", "TRF": "Tribunal Regional Federal"}
OUTROS_NOMES = {
    "BANCO CENTRAL": "BACEN", "METRÔ": "METRÔ/SP", "METRO-SP": "METRÔ/SP", "SANASA CAMPINAS": "SANASA", "SANASA/SP": "SANASA",
    "SEGEP/MA": "SEMA/MA", "SERGIPE GÁS S.A.": "SERGAS", "SERGIPE-GAS-S-A": "SERGAS", "NOSSA-CAIXA": "NOSSA CAIXA",
    "PREFEITURA DO MUNICÍPIO DE SÃO PAULO": "Pref. São Paulo/SP", "PREFEITURA MUNICIPAL DO SALVADOR": "Pref. Salvador/BA",
    "GOVERNO DO ESTADO DE SÃO PAULO SECRETARIA DA FAZENDA": "SEFAZ/SP", "GOVERNO DO ESTADO DO PIAUÍ SECRETARIA DA FAZENDA": "SEFAZ/PI",
    "EMPRESA BRASILEIRA DE INFRA-ESTRUTURA AEROPORTUÁRIA": "INFRAERO", "FUNDAÇÃO PARA A CONSERVAÇÃO E A PRODUÇÃO FLORES": "FUNDAÇÃO FLORESTAL/SP",
}  # fmt: skip
_NAO_INFORMADO = re.compile(r"n[ãa]o informad[oa]", re.I)


# Órgão, cargo e ano


def orgao_da_sigla(sigla):
    """"TCE_SP" → ("TCE/SP", "Tribunal de Contas do Estado de São Paulo"); None quando não se conhece."""
    s = uma_linha(sigla).replace("_", "/")
    conhecido = OUTROS_NOMES.get(s.upper())
    if conhecido:
        s = conhecido
    m = re.match(r"^(TRT|TRF)[\s/-]*0?(\d{1,2})\s*[ªº°a]?(?:\s*regi[ãa]o)?$", s, re.I)
    if m:  # "TRT 23ª"
        return f"{m[1].upper()} {m[2]}", f"{DE_REGIAO[m[1].upper()]} da {m[2]}ª Região"
    m = re.match(r"^pref\.?\s+(?:de\s+)?(.+?)(?:/([A-Z]{2}))?$", s, re.I)
    if m:
        lugar = m[1] + (f"/{m[2].upper()}" if m[2] else "")
        return f"Pref. {lugar}", f"Prefeitura de {lugar}"
    for conhecida, nome in ORGAOS.items():
        if chave(conhecida) == chave(s):
            return conhecida, nome
    m = re.match(r"^(.+)/([A-Z]{2})$", s.upper())
    if m and m[1] in TIPOS_DE_ORGAO and m[2] in ESTADOS:
        curta = "ALE" if m[1].startswith("ASSEMB") else m[1]
        return f"{curta}/{m[2]}", f"{TIPOS_DE_ORGAO[m[1]]} {ESTADOS[m[2]]}"
    return None


def orgao_da_capa(texto):
    """O órgão conhecido cujo nome está no texto da capa; None quando nenhum está."""
    onde = chave(texto)
    m = re.search(r"tribunal regi(?:o)?nal (do trabalho|federal)\s+d[ae]\s+(\d{1,2})\s*[ªºa]?\.?\s*regiao", onde)
    if m:
        return orgao_da_sigla(f"{'TRT' if m[1] == 'do trabalho' else 'TRF'} {m[2]}")
    for nome, sigla in OUTROS_NOMES.items():
        if " " in nome and chave(nome) in onde:
            return orgao_da_sigla(sigla)
    for sigla, nome in ORGAOS.items():
        if chave(nome) in onde:
            return sigla, nome
    for tipo, nome in TIPOS_DE_ORGAO.items():
        if tipo.startswith("ASSEMB"):
            continue
        for uf in sorted(ESTADOS, key=lambda u: -len(ESTADOS[u])):  # "de Mato Grosso do Sul" antes de "de Mato Grosso"
            sem_estado = nome.removesuffix(" do Estado")
            nomes = list(dict.fromkeys([f"{nome} {ESTADOS[uf]}", f"{sem_estado} {ESTADOS[uf]}", f"{sem_estado} do Estado {ESTADOS[uf]}"]))
            if any(chave(n) in onde for n in nomes):
                return f"{tipo}/{uf}", nomes[0]
    m = re.search(r"prefeitura (?:municipal |do munic[íi]pio )?(?:de|do|da) ([A-Za-zÀ-ú]+(?: (?:d[aeo]s? )?[A-ZÀ-Ú][A-Za-zÀ-ú]*)*)", texto, re.I)
    if m:
        lugar = re.split(r"\s+(?:secretaria|concurso|governo)\b", m[1], flags=re.I)[0].strip()
        lugar = lote._titulo(lugar)
        return f"Pref. {lugar}", f"Prefeitura de {lugar}"
    return None


def nao_e_concurso(nome, capa=""):
    """O banco é só de concursos: a prova da OAB, do CFC, do ENEM, de um vestibular ou de título de especialista fica de fora. `nome`: o da pasta e do arquivo."""
    achado = _NAO_E_CONCURSO.search(nome) or _NAO_E_CONCURSO.search((capa or "")[:400])
    return f"não é de concurso: {achado[0].lower().replace('-', ' ')}" if achado else None


def orgao_das_paginas(texto):
    """O órgão pelo código que a FCC imprime no alto das páginas de dentro ("TRT-19R-A.J-A.Jud.-B02", "TRE-RN-CG2",
    "TRESP-Conhecimentos Gerais3"); None quando não há um."""
    m = re.search(r"^\s*(TRT|TRF)\s?-?\s?(\d{1,2})\s?[ªºa]?\s?(?:Regi[ãa]o|R)?\s?-", texto, re.M)
    if m and 1 <= int(m[2]) <= 24:
        return orgao_da_sigla(f"{m[1]} {int(m[2])}")
    siglas = "|".join(t for t in TIPOS_DE_ORGAO if len(t) <= 3 and t != "ALE")
    m = re.search(rf"^\s*({siglas})\s?-?/?({'|'.join(ESTADOS)})\s?-", texto, re.M)
    return orgao_da_sigla(f"{m[1]}/{m[2]}") if m else None


def do_nome_da_pasta(pasta):
    """"Analista - Área 5 - Banco Central - FCC - 2006" → cargo, sigla do órgão e ano (só o que for informado)."""
    pasta = re.sub(r"\s*\(\d+\)$", "", pasta)  # "... - 2013 (1)": a mesma pasta baixada de novo
    partes = pasta.split(" - ")
    if len(partes) < 4:
        return {"cargo": pasta.replace("_", "/")}
    *cargo, orgao, _, ano = partes
    saida = {"cargo": " – ".join(p.strip().replace("_", "/") for p in cargo)}
    if not _NAO_INFORMADO.search(orgao):
        saida["sigla"] = orgao.strip()
    if re.fullmatch(r"(19|20)\d{2}", ano.strip()):
        saida["ano"] = int(ano)
    return saida


def do_endereco(endereco, banca):
    """"advogado-junior-metro-sp-fcc-2012" → sigla e ano. O cargo vem da capa e do gabarito."""
    m = re.match(rf"^(?:prova-)?(.+)-{re.escape(banca.lower())}-((?:19|20)\d{{2}})$", endereco or "")
    if not m:
        return {}
    saida, resto = {"ano": int(m[2])}, m[1]
    prefeitura = re.search(r"-prefeitura-(.+)-([a-z]{2})$", resto)
    if prefeitura:
        saida["sigla"] = f"Pref. {lote._titulo(prefeitura[1].replace('-', ' '))}/{prefeitura[2].upper()}"
        return saida
    pedacos = resto.split("-")
    for quantos in (4, 3, 2, 1):
        fim = pedacos[-quantos:]
        for tentativa in ("-".join(fim), "/".join(fim)):
            if len(fim) == quantos and orgao_da_sigla(tentativa):
                saida["sigla"] = tentativa
                return saida
    return saida


# A versão certa do gabarito


def _codigos(nome, capa_texto):
    base = lote._base(nome)
    achados = lote.codigos_do_caderno(nome, capa_texto)
    achados += re.findall(r"prova_([a-z]{1,3})_(?:tipo|analista|agente)", base)
    # "Caderno de Prova, Cargo U16 , Tipo 001"
    achados += [m.lower() for m in re.findall(r"caderno de prova\s*[,-]?\s*(?:cargo|[áa]rea|op[çc][ãa]o)?\s*['’‘\"]?\s*([A-Z]{1,2}\d{1,3}|[A-Z]{2,3}(?=['’\"\s,]))", capa_texto)]
    return list(dict.fromkeys(a for a in achados if a not in ("de", "do", "da")))


def _parecidas(a, b):
    """Palavras iguais, ou uma abreviando a outra ("manut" e "manutenção")."""
    curta, longa = sorted((a, b), key=len)
    return longa.startswith(curta) and len(curta) >= 3


def versao_pelo_cargo(nomes, cargo):
    """A versão cujas palavras próprias (as que as outras não têm) estão todas no cargo; None sem certeza."""
    da_versao = [lote._palavras(lote._cargo_da_versao(n)) for n in nomes]
    vezes = Counter(p for v in da_versao for p in v)
    do_cargo = lote._palavras(cargo)
    notas = []
    for k, palavras in enumerate(da_versao):
        proprias = {p for p in palavras if vezes[p] <= max(1, 0.5 * len(nomes))}
        achadas = {p for p in proprias if any(_parecidas(p, c) for c in do_cargo)}
        if proprias and len(achadas) >= 0.75 * len(proprias):
            notas.append((len(achadas) / len(proprias), len(achadas), k))
    notas.sort(reverse=True)
    if not notas or (len(notas) > 1 and notas[0][:2] == notas[1][:2]):
        return None
    return notas[0][2]


def caderno(texto):
    """(código, tipo) do rodapé: "Caderno de Prova 'E05', Tipo 001"; None quando não está impresso."""
    m = re.search(r"caderno de prova\s*[,-]?\s*(?:cargo\s*|[áa]rea\s*|op[çc][ãa]o\s*)?['’‘´\"]?\s*([A-Z]{1,2}\d{0,3}|\d{1,3})\s*['’‘´\"]?\s*,?\s*tipo\s*0*(\d)\b", texto, re.I)
    return (m[1].lower(), m[2]) if m else None


def escolher_respostas(versoes, nome, capa_texto, cargo, quantas, do_caderno=None):
    """A versão do gabarito desta prova, entre as de todos os gabaritos da pasta. `quantas`: o maior número de
    questão que a leitura achou. `do_caderno`: ver caderno(). Devolve a versão ou None."""
    codigos, tipo = ([do_caderno[0]], do_caderno[1]) if do_caderno else (_codigos(nome, capa_texto), lote.tipo_do_nome(nome))
    if tipo:  # os outros tipos têm as mesmas questões em outra ordem
        do_tipo = [v for v in versoes if (m := re.search(r"\btipo\D{0,12}(\d)", v["nome"], re.I)) is None or m[1] == tipo]
        versoes = do_tipo or versoes

    def escolher(entre):
        nomes = [v["nome"] for v in entre]
        k = lote.escolher_versao(nomes, codigos, tipo, lote.palavras_do_nome(nome))
        return entre[k] if k is not None else (entre[k] if (k := versao_pelo_cargo(nomes, cargo)) is not None else None)

    if not versoes:
        return None
    # O mesmo código pode ter um gabarito para cada parte (manhã e tarde): o número de questões separa.
    do_tamanho = [v for v in versoes if quantas and max(v["mapa"], default=0) == quantas]
    achada = escolher(versoes)
    if achada is None or max(achada["mapa"]) != quantas:
        achada = (escolher(do_tamanho) if do_tamanho else None) or achada
    return achada or (versoes[0] if len(versoes) == 1 else None)


def escolher_do_concurso(versoes, nome, capa_texto, cargos, quantas, do_caderno=None):
    """A versão de um gabarito que veio com outra prova do mesmo concurso. Como não veio com esta, tudo tem de
    bater: o código do caderno, o cargo, o tipo e o número de questões."""
    codigos, tipo = ([do_caderno[0]], do_caderno[1]) if do_caderno else (_codigos(nome, capa_texto), lote.tipo_do_nome(nome) or "1")
    serve = mudancas.lembra_o_cargo if do_caderno else mudancas.mesmo_cargo  # o código impresso já diz quase tudo
    achadas = []
    for codigo in codigos:
        for v in versoes:
            do_codigo = re.match(rf"0*{re.escape(codigo.lstrip('0') or '0')}\s*[-–:]", chave(v["nome"]))
            do_tipo = re.search(r"\btipo\D{0,12}(\d)", v["nome"], re.I)
            if (do_codigo and (not do_tipo or do_tipo[1] == tipo) and max(v["mapa"], default=0) == quantas
                    and any(mudancas.mesmo_cargo(dela, c) or serve(dela, c) for dela in [lote._cargo_da_versao(v["nome"])] for c in cargos)):  # fmt: skip
                achadas.append(v)
    return achadas[0] if achadas and all(v["mapa"] == achadas[0]["mapa"] for v in achadas) else None


def mudancas_da_prova(ficha, versao, nome):
    """{questão: letra ou None}: o que os recursos mudaram no gabarito desta prova, só das questões que ele tem."""
    do_nome = re.match(r"(?:gabarito\s*[-–]\s*)?([a-z]{1,2}\d{0,2})\s*[-–:]", chave(versao["nome"]))
    do_caderno = ficha.get("caderno")
    codigos = [do_nome[1]] if do_nome else [do_caderno[0]] if do_caderno else _codigos(nome, ficha["capa"].get("texto", ""))
    cargo = lote._cargo_da_versao(versao["nome"])
    cargos = [cargo] if len(mudancas._palavras(cargo)) > 1 else [c for c in (ficha["do_nome"].get("cargo"), ficha["capa"].get("cargo")) if c]
    tipo = re.search(r"\btipo\D{0,12}(\d)", versao["nome"], re.I)
    mudou = mudancas.da_prova(ficha.get("mudou", []), codigos, cargos, tipo[1] if tipo else do_caderno[1] if do_caderno else lote.tipo_do_nome(nome) or "1")
    return {n: r for n, r in mudou.items() if n in versao["mapa"]}


# A leitura


def _versoes(conteudo):
    saida = []
    for v in leitor.ler_gabarito(conteudo):
        lido = gabarito.entender(v["texto"])
        if lido["respostas"] and not lido["conflitos"]:
            mapa = {n: (None if r in (gabarito.ANULADA, "X") else r) for n, r in lido["respostas"].items()}
            saida.append({"nome": v["nome"], "mapa": mapa})
    return saida


def inteira(q, quantas):
    """A leitura separou as alternativas e não deixou nenhuma vazia, nem pôs desenho fora do lugar."""
    alternativas = q["alternativas"]
    if len(alternativas) != quantas or any(not a["texto"].strip() for a in alternativas):
        return False
    # A letra da alternativa seguinte dentro do texto: as alternativas estavam lado a lado e se misturaram.
    juntas = "\n".join([q["enunciado"], *(a["texto"] for a in alternativas)])
    if bancas._ILEGIVEL.search(juntas):
        return False
    return not re.search(r"(?m)^\s*\(?[A-E]\)\s*(\([A-E]\)|$)", juntas)


def numeros_impressos(documento, questoes):
    """{número: (página, x, y)}: onde está impresso o "12." de cada questão, na margem da coluna."""
    margens = defaultdict(Counter)  # em cada metade da página, a margem dos números
    achados = defaultdict(list)
    for n, pagina in enumerate(documento, 1):
        meio = pagina.rect.width / 2
        for x0, y0, _, _, palavra, *_ in pagina.get_text("words"):
            m = re.match(r"^(\d{1,3})\.$", palavra)
            if m:
                achados[int(m[1])].append((n, x0, y0))
                margens[x0 >= meio][round(x0 / 6)] += 1
    saida, lugar = {}, (0, 0, 0)
    for q in questoes:
        paginas = {o["pagina"] for o in q["origem"]}
        certos = []
        for n, x, y in achados[q["numero"]]:
            coluna = int(x >= documento[n - 1].rect.width / 2)
            na_margem = sum(margens[bool(coluna)][round(x / 6) + d] for d in (-1, 0, 1)) >= 3
            if na_margem and (n, coluna, y) > lugar and n in paginas:
                certos.append((n, coluna, y, x))
        if certos:
            n, coluna, y, x = min(certos)
            saida[q["numero"]], lugar = (n, x, y), (n, coluna, y)
    return saida


# O que denuncia texto que a leitura embaralhou: numerador sublinhado de fração ("__3__"), linha só com números
# ou uma letra (a fração, o eixo do gráfico), letras e sinais soltos em fila, a lacuna ("I") fora do lugar.
_EMBARALHADO = re.compile(
    r"__\d[\d ]*__|(?<!\S)__ +__(?!\S)"  # e não o espaço entre dois trechos sublinhados
    r"|^(?:__)?[\d+\-−=.,/ ()×÷%]{1,14}(?:__)?$"
    r"|^(?!(?:END|RET|NOP|FIM|[Ff]im|GO|ou|OU|OK|\.\.\.)$)\S{1,3}$"  # e não a última linha de um programa
    r"|\{ \}"
    r"|(?:(?<=\s)|^)(?:[^\s\w−–\-•]|\w) [^\s−–•](?: \S){5,}(?=\s|$)"
    r"|^(?:\*\*)?[IVX]{1,4}(?:\*\*)?\s*\.?$"
    r"|\*\*[IVX]{1,4}\*\* \. [A-Z]"
    r"|\A\d{1,3}(?: \d{1,3})* (?:d[aeo]s?\b|[A-ZÀ-Ú][\w]* [a-z]|\. )"  # o numerador que subiu para antes da primeira palavra
    r"|^(?=.*\d)\S{1,4}(?: [^\W\d]{1,2}){1,2}$",  # "5 F μ": o valor de uma peça do circuito
    re.M,
)


def enunciado_embaralhado(q):
    return _EMBARALHADO.search(re.sub(r"\n?\[figura \d+\]", "", q["enunciado"])) is not None


def alternativas_embaralhadas(q, seguinte):
    """A fração da alternativa se partiu, ou o numerador dela foi parar no começo da questão seguinte."""
    if any(re.search(r"__[\d ]+__", a["texto"]) or not re.search(r"\w", a["texto"]) for a in q["alternativas"]):
        return True
    return seguinte is not None and re.match(r"\s*(?:__[\d ]+__|[\d+\-−=.,/ ()×÷%]{1,14}(?:\n|$))", seguinte["enunciado"]) is not None


def _riscos(pagina):
    """[(x0, y0, x1, y1)] de cada traço, um por um (a moldura da página vem num desenho só), e das linhas feitas
    com "_____"."""
    saida = []
    for d in pagina.get_drawings():
        for item in d["items"]:
            if item[0] == "l":
                (xa, ya), (xb, yb) = item[1], item[2]
                saida.append((min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)))
            elif item[0] == "re":
                saida.append(tuple(item[1]))
            else:
                saida.append(tuple(d["rect"]))
    return saida + [(w[0], w[3] - 1, w[2], w[3] - 1) for w in pagina.get_text("words") if re.fullmatch(r"_{8,}", w[4])]


def _fim_do_conteudo(pagina, x0, x1, y):
    """Onde acaba o que está impresso na faixa, antes do rodapé."""
    rodape = pagina.rect.height - 40
    baixos = [b[3] for b in pagina.get_text("blocks") if b[6] == 0 and b[2] > x0 and b[0] < x1 and y < b[3] <= rodape and leitor.sem_marca_do_site(b[4]).strip()]
    baixos += [d["rect"].y1 for d in pagina.get_drawings() if d["rect"].x1 > x0 + 3 and d["rect"].x0 < x1 - 3 and y < d["rect"].y1 <= rodape]
    return min(rodape, max(baixos, default=y + 60) + 3)


def regioes(lido, k, documento, numeros):
    """Os pedaços da página onde está a questão `k`: do número impresso dela até o da seguinte (ou até o texto
    que vem antes da seguinte), passando para a outra coluna ou página quando a questão continua lá."""
    questoes = lido["questoes"]
    if questoes[k]["numero"] not in numeros:
        return []
    n, x, y = numeros[questoes[k]["numero"]]
    pagina = documento[n - 1]
    meio, largura = pagina.rect.width / 2, pagina.rect.width
    seguinte = numeros.get(questoes[k + 1]["numero"]) if k + 1 < len(questoes) else None
    inicios = [(o["pagina"], o["x0"], o["y0"]) for t in lido["textos"] for o in t["origem"][:1]] + ([seguinte] if seguinte else [])

    def linha_larga(pag, de, ate):
        """A questão ocupa a página inteira: as palavras de alguma linha dela atravessam o meio, e não há o
        risco vertical que separa as colunas."""
        if any(x1 - x0 < 3 and y1 - y0 > 60 and abs(x0 - meio) < 15 and y0 < min(ate, de + 60) and y1 > de for x0, y0, x1, y1 in _riscos(documento[pag - 1])):
            return False
        linhas = defaultdict(list)
        for w in documento[pag - 1].get_text("words"):
            if de - 3 <= w[1] < ate and not re.fullmatch(r"_+|pcimarkpci|www\.pci\S+|\S{60,}", w[4]):
                linhas[round(w[3])].append((w[0], w[2]))
        for palavras in linhas.values():
            antes, depois = [b for a, b in palavras if a < meio], [a for a, b in palavras if a >= meio]
            if antes and (max(antes) > meio + 4 or (depois and min(depois) - max(antes) < 9 and len(palavras) > 5)):
                return True
        return False

    def alto(pag, faixa, y):
        """Uma fração na primeira linha passa acima do número: o recorte sobe até o risco que separa as questões."""
        riscos = [y1 for x0, y0, x1, y1 in _riscos(documento[pag - 1])
                  if y1 - y0 < 3 and x1 - x0 > 100 and x1 > faixa[0] and x0 < faixa[1] and y - 45 < y1 <= y]  # fmt: skip
        return max(riscos) + 1 if riscos else y - 5

    direita = x >= meio - 5
    mesma = [b for a, c, b in inicios if a == n and b > y + 5 and (c >= meio - 5) == direita]
    larga = not direita and linha_larga(n, y, min(mesma, default=pagina.rect.height))
    faixa = (meio - 2, largura - 8) if direita else (8, largura - 8 if larga else meio + 4)
    fim = min(mesma, default=None)
    topo = alto(n, faixa, y)
    if fim is not None:
        return [(n, (faixa[0], topo, faixa[1], fim - 4))]
    saida = [(n, (faixa[0], topo, faixa[1], _fim_do_conteudo(pagina, *faixa, y)))]
    if not seguinte:
        return saida
    # Continua na coluna (ou página) seguinte, acima do que vier depois.
    if direita or larga:
        n, direita, larga = n + 1, False, None
    else:
        direita = True
    if n > len(documento) or (n, direita) > (seguinte[0], seguinte[1] >= meio - 5):
        return saida
    abaixo = [b for a, c, b in inicios if a == n and (c >= meio - 5) == direita]
    if abaixo and min(abaixo) > 70:
        larga = linha_larga(n, 0, min(abaixo)) if larga is None else False
        faixa = (meio - 2, largura - 8) if direita else (8, largura - 8 if larga else meio + 4)
        no_alto = [w for w in documento[n - 1].get_text("words") if faixa[0] < w[0] < faixa[1] and 34 < w[1] < min(abaixo) - 14]
        if no_alto:
            saida.append((n, (faixa[0], min(w[1] for w in no_alto) - 4, faixa[1], min(abaixo) - 4)))
    return saida


def _linhas_da_regiao(documento, regiao, y, numero):
    """[(y, x, texto)] do que está impresso no recorte, do número da questão para baixo, sem o número."""
    pagina, (x0, _, x1, y1) = regiao
    linhas = defaultdict(list)
    escondidos = [s["bbox"] for b in documento[pagina - 1].get_text("dict")["blocks"] for l in b.get("lines", [])
                  for s in l["spans"] if s["color"] == 0xFFFFFF]  # fmt: skip
    for w in documento[pagina - 1].get_text("words"):
        if any(a - 1 <= w[0] and w[2] <= c + 1 and b - 1 <= w[1] and w[3] <= d + 1 for a, b, c, d in escondidos):
            continue
        if x0 <= w[0] < x1 and y - 3 <= w[1] < y1 and not re.fullmatch(r"pcimarkpci|_{8,}", w[4]):
            lugar = next((a for a in linhas if abs(a - w[3]) <= 3), w[3])
            linhas[lugar].append((w[0], w[4]))
    saida = []
    for baixo in sorted(linhas):
        palavras = sorted(linhas[baixo])
        if re.fullmatch(rf"0*{numero}\.", palavras[0][1]):
            palavras = palavras[1:]
        if palavras:
            saida.append((baixo, palavras[0][0], leitor.sem_marca_do_site(" ".join(p for _, p in palavras))))
    return saida


def _juntar(linhas):
    junto = ""
    for parte in linhas:
        junto = junto + parte if re.search(r"[^\W\d_]-$", junto) else f"{junto} {parte}".strip()
    return uma_linha(junto)


def _comeco_do_enunciado(linhas):
    """O texto impresso logo depois do número, até a primeira alternativa ou a primeira linha quebrada (fração)."""
    partes = []
    for _, _, texto in linhas:
        if re.match(r"^\(?[A-E]\)|^I\s*\.", texto) or len(re.findall(r"[^\W\d_]", texto)) < 6 or bancas._ILEGIVEL.search(texto):
            if not partes and not re.match(r"^\(?[A-E]\)", texto):
                continue
            break
        partes.append(texto)
    return _juntar(partes)


def _so_texto(documento, regiao, linhas, letras, da_chave=()):
    """(enunciado, alternativas) lidos direto da página, quando a questão é só texto e a leitura geral se
    perdeu; None quando há desenho, tabela ou fração."""
    pagina, (x0, y0, x1, y1) = regiao
    if recortes.DESTAQUE.search(" ".join(t for _, _, t in linhas)):
        return None  # aqui se perderia o negrito, e a pergunta é sobre ele
    area = (x0, linhas[0][0] - 9, x1, linhas[-1][0] + 1) if linhas else regiao[1]
    for a, b, c, d in _riscos(documento[pagina - 1]):
        # Risco fino e curto é sublinhado; o vertical da beirada separa as colunas.
        if c > area[0] and a < area[2] - 4 and d > area[1] and b < area[3] and c - a > 3 and (d - b > 3 or c - a > 0.6 * (x1 - x0)):
            return None
    # A marca d'água é a figura que se repete no mesmo lugar em várias páginas.
    lugares = Counter(tuple(round(v) for v in i["bbox"]) for p in documento for i in p.get_image_info())
    if any(i["bbox"][3] > area[1] and i["bbox"][1] < area[3] and i["bbox"][2] > area[0] and i["bbox"][0] < area[2]
           and lugares[tuple(round(v) for v in i["bbox"])] < 3 for i in documento[pagina - 1].get_image_info()):  # fmt: skip
        return None
    if any(b[0] - a[0] < 7.5 for a, b in zip(linhas, linhas[1:])):  # expoente, fração
        return None
    partes, atual = {"": []}, ""
    for texto in [texto for _, _, texto in linhas] + [f"({letra}) {a}" for letra, a in zip(letras, da_chave)]:
        m = re.match(r"^\(([A-E])\)\s?\)?\s*(.*)$", texto)
        if m and len(partes) - 1 < len(letras) and m[1] == letras[len(partes) - 1]:
            atual, texto = m[1], m[2]
            partes[atual] = []
        if texto:
            partes[atual].append(texto)
    if len(partes) != len(letras) + 1 or not all(partes.values()) or bancas._ILEGIVEL.search(" ".join(t for _, _, t in linhas)):
        return None
    # Os itens (I., II.) e os traços começam parágrafo.
    paragrafos = [[]]
    for texto in partes[""]:
        if re.match(r"^(?:[IVX]+\s*[.\-–]|[−–-]\s|[a-e1-9][.)]\s)", texto) or (paragrafos[-1] and re.search(r"[.:;]$", paragrafos[-1][-1])):
            paragrafos.append([])
        paragrafos[-1].append(texto)
    return "\n".join(_juntar(p) for p in paragrafos if p), [_juntar(partes[letra]) for letra in letras]


_CHAVE = re.compile(
    r"quest[õo]es\s+(?:de\s+)?(?:n[úu]meros\s+)?(\d{1,3})\s+(a|e)\s+(\d{1,3})\b[^()]{0,200}?\bchave\b[^()]{0,200}?((?:\([A-E]\)\s?\)?[^()]{3,250}?){5})(?=\n\s*\d{1,3}\.|\n\s*\n|\Z)", re.I)  # fmt: skip


def chaves(documento):
    """{número da questão: as cinco alternativas}: "Para responder às questões de números 53 a 56, considere a
    chave a seguir", com as alternativas impressas uma vez só."""
    saida = {}
    for pagina in documento:
        for m in _CHAVE.finditer(leitor.sem_marca_do_site(pagina.get_text())):
            alternativas = [uma_linha(p) for p in re.split(r"\([A-E]\)\s?\)?", m[4])[1:]]
            for n in range(int(m[1]), int(m[3]) + 1):
                saida[n] = alternativas
    return saida


def _tem_figura(lido, q):
    """A questão, uma alternativa dela ou o texto de apoio têm alguma figura?"""
    return bool(q["imagens"] or any(a["imagens"] for a in q["alternativas"]) or q["texto"] is not None and lido["textos"][q["texto"]]["imagens"])


def _com_recorte(conteudo, documento, lido, k, letras, guardar, numeros, da_chave=None, alternativas=None):
    """A questão que a leitura não separou, com a página impressa no lugar das alternativas."""
    q = lido["questoes"][k]
    areas = regioes(lido, k, documento, numeros)
    if not areas:
        return None
    linhas = _linhas_da_regiao(documento, areas[0], numeros[q["numero"]][2], q["numero"])
    if len(areas) == 1 and not q["imagens"]:
        so_texto = _so_texto(documento, areas[0], linhas, letras)
        if not so_texto and da_chave and not any(re.match(r"^\(?A\)", texto) for _, _, texto in linhas):
            so_texto = _so_texto(documento, areas[0], linhas, letras, da_chave)
        if so_texto:
            return {"enunciado": so_texto[0], "imagens": [], "alternativas": so_texto[1], "imagens_alternativas": {}}
    imagens = [guardar(leitor.recortar(conteudo, pagina, area)) for pagina, area in areas]
    marcas = "\n".join(f"[figura {n}]" for n in range(1, len(imagens) + 1))
    comeco = _comeco_do_enunciado(linhas)
    return {
        "enunciado": "\n".join(x for x in (comeco, "A questão, como está na prova impressa:", marcas) if x), "imagens": imagens,
        "alternativas": alternativas or [f"Alternativa {letra} da figura" for letra in letras], "imagens_alternativas": {}, "recorte": True,
        "areas": [[pagina, [round(v, 1) for v in area]] for pagina, area in areas],
    }  # fmt: skip


def respostas_impressas(documento, questoes):
    """{número: letra}. Nas provas antigas da FCC, a alternativa certa ficou com um parêntese a mais, "(C))",
    quase sempre em branco sobre branco. Só vale quando está em quase toda a prova: um ou outro é erro de
    digitação. Confere com o gabarito oficial em 99% das questões (o resto mudou nos recursos)."""
    saida = {}
    for n, pagina in enumerate(documento, 1):
        for bloco in pagina.get_text("dict")["blocks"]:
            for linha in bloco.get("lines", []):
                for m in re.finditer(r"\(([A-E])\)\s?\)", "".join(s["text"] for s in linha["spans"])):
                    x, y = linha["bbox"][0], (linha["bbox"][1] + linha["bbox"][3]) / 2
                    dona = next((q for q in questoes for o in q["origem"]
                                 if o["pagina"] == n and o["x0"] - 25 <= x <= o["x1"] and o["y0"] - 2 <= y <= o["y1"] + 2), None)  # fmt: skip
                    if dona:
                        saida.setdefault(dona["numero"], m[1])
    return saida if len(saida) >= 0.8 * len(questoes) else {}


TEXTO_PARA_MUITAS = 12  # acima disto, desconfia-se de um texto que ficou aberto por falta de aviso
TEXTO_SEM_CITACAO = 5  # quando nenhuma questão cita o texto
_CITA_O_TEXTO = re.compile(r"\b(textos?|autora?|par[áa]grafos?|cr[ôo]nica|poema|text|paragraph|author|passage|article|according to)\b", re.I)


def soltar_textos(questoes, com_numeros=()):
    """O texto cujo aviso não diz até onde vai fica preso a todas as questões seguintes, até as de outra
    matéria. Ele vale até a última questão seguida que ainda o cita. Nos `com_numeros`, o aviso diz as questões."""
    do_texto = defaultdict(list)
    for q in questoes:
        if q["texto"]:
            do_texto[q["texto"]].append(q)
    for texto, dele in do_texto.items():
        if len(dele) <= TEXTO_PARA_MUITAS or texto in com_numeros:
            continue
        ultima = -1
        for n, q in enumerate(dele):
            cita = _CITA_O_TEXTO.search(" ".join([q["enunciado"], *q["alternativas"]]))
            if cita and n - ultima <= TEXTO_SEM_CITACAO:
                ultima = n
        for q in dele[ultima + 1 if ultima >= 0 else TEXTO_SEM_CITACAO :]:
            q["texto"] = None


def ler_prova(conteudo, guardar, frequencia=None):
    """A prova no formato das outras fontes: {"questoes", "textos", "com_texto"}."""
    lido = leitor.ler(conteudo)
    if not lido["questoes"]:
        return {"questoes": [], "textos": {}, "com_texto": lido["com_texto"]}
    documento = leitor.abrir(conteudo)
    quantas = Counter(len(q["alternativas"]) for q in lido["questoes"]).most_common(1)[0][0]
    letras = leitor.LETRAS[:quantas]
    questoes, impressas = [], respostas_impressas(documento, lido["questoes"])
    numeros, da_chave = numeros_impressos(documento, lido["questoes"]), chaves(documento)
    for k, q in enumerate(lido["questoes"]):
        base = {"numero": q["numero"], "marcada": q["resposta"] or impressas.get(q["numero"]), "secao": q["parte"], "texto": str(q["texto"] + 1) if q["texto"] is not None else None}
        seguinte = lido["questoes"][k + 1] if k + 1 < len(lido["questoes"]) else None
        separadas = inteira(q, quantas) and not alternativas_embaralhadas(q, seguinte)
        incompleta = separadas and q["numero"] in numeros and (
            enunciado_embaralhado(q) or ilegiveis.precisa_da_imagem(q["enunciado"], [a["texto"] for a in q["alternativas"]], _tem_figura(lido, q)))  # fmt: skip
        if separadas and not incompleta:
            base.update(
                enunciado=q["enunciado"], imagens=[guardar(i) for i in q["imagens"]],
                alternativas=[a["texto"] for a in q["alternativas"]],
                imagens_alternativas={letra: [guardar(i) for i in a["imagens"]] for letra, a in zip(letras, q["alternativas"]) if a["imagens"]},
            )  # fmt: skip
        else:
            com_recorte = _com_recorte(conteudo, documento, lido, k, letras, guardar, numeros, da_chave.get(q["numero"]),
                                       [a["texto"] for a in q["alternativas"]] if separadas and not any(a["imagens"] for a in q["alternativas"]) else None)  # fmt: skip
            if com_recorte is None:  # sem saber onde ela está na página, melhor deixar de fora
                continue
            base.update(com_recorte)
        questoes.append(base)
    soltar_textos(questoes, {str(n) for n, t in enumerate(lido["textos"], 1) if t["com_numeros"]})
    textos = {str(n): {"conteudo": t["conteudo"], "imagens": [guardar(i) for i in t["imagens"]]} for n, t in enumerate(lido["textos"], 1)}
    if frequencia:
        partes = [(t, "conteudo") for t in textos.values()] + [(q, "enunciado") for q in questoes]
        partes += [(q["alternativas"], n) for q in questoes for n in range(len(q["alternativas"]))]
        for (dono, campo), novo in zip(partes, hifens.juntar([d[c] for d, c in partes], frequencia)):
            dono[campo] = novo
    return {"questoes": questoes, "textos": textos, "com_texto": True}


# Preparar


def _assinatura(conteudo):
    """O site muda o arquivo a cada download: a identidade é o texto dele, sem a marca do site."""
    return lote._assinatura(conteudo) or hashlib.sha256(conteudo).hexdigest()[:24]


def examinar(caminho, banca=None):
    """O que dá para saber de um PDF sem ler as questões. `papel`: prova, gabarito ou mudancas (do gabarito).
    `banca`: a pasta dela, quando a capa e a folha de gabaritos têm um jeito próprio."""
    conteudo = Path(caminho).read_bytes()
    papel = lote.papel_pelo_conteudo(conteudo) or lote.papel_pelo_nome(Path(caminho).name)
    saida = {"papel": papel, "assinatura": _assinatura(conteudo), "quando": Path(caminho).stat().st_mtime}
    documento = leitor.abrir(conteudo)
    texto = leitor.sem_marca_do_site(lote._texto(documento)) if len(documento) <= mudancas.PAGINAS else ""
    if papel == "prova" and texto.count("(A)") < 5 and re.search(r"rela[çc][ãa]o dos gabaritos|divulga[çc][ãa]o dos? gabaritos?", texto, re.I):
        papel = saida["papel"] = "gabarito"  # a página do site da banca, impressa
    # Da folha de gabaritos, todas as páginas: a de um concurso grande passa de 60, e os cargos do fim ficavam sem resposta.
    da_vunesp = [leitor.sem_marca_do_site(documento[i].get_text()) for i in range(len(documento) if papel == "gabarito" else min(40, len(documento)))] if banca == "vunesp" else None
    versoes = []
    if papel == "gabarito":
        versoes = (vunesp.ler_gabarito("\n".join(da_vunesp)) if da_vunesp else []) or _versoes(conteudo)
        if da_vunesp:  # a folha de outro jeito, lida pelo leitor geral
            versoes = [{"titulo": [v["nome"]], "numeros": [], "codigos": vunesp.codigos_do_cargo(v["nome"]), **v} for v in versoes]
    if papel == "gabarito" and not versoes and len(documento) > mudancas.PAGINAS and lote.papel_pelo_nome(Path(caminho).name) == "prova":
        papel = saida["papel"] = "prova"
    if not versoes and len(re.findall(r"\([A-E]\)", texto)) < 60 and (mudou := mudancas.ler(texto)):
        return {**saida, "papel": "mudancas", "mudancas": mudou}
    if papel == "gabarito":
        saida["versoes"] = versoes
        saida["preliminar"] = "prelim" in chave(Path(caminho).name)
        if da_vunesp:
            saida["concurso"] = vunesp.codigo_do_concurso("\n".join(da_vunesp))
            saida["preliminar"] = saida["preliminar"] or vunesp.e_preliminar(da_vunesp[0])
    else:
        saida["capa"] = lote.capa(conteudo)
        saida["caderno"] = caderno(lote._texto(documento, 3))
        if REFEITA.search(" ".join(lote._texto(documento, 1).split())):
            saida["fora"] = "refeita por inteligência artificial: não é a prova oficial"
        if da_vunesp:
            saida["da_vunesp"] = vunesp.ler_capa(da_vunesp[0], "\n".join(da_vunesp[1:9]))
            saida["capa"]["texto"] = saida["capa"].get("texto") or uma_linha(da_vunesp[0])[:3000]
        saida["das_paginas"] = orgao_das_paginas("\n".join(documento[i].get_text() for i in range(1, min(4, len(documento)))))
    return saida


REFEITA = re.compile(r"reconstru[íi]d[ao] por intelig[êe]ncia artificial", re.I)  # o aviso que esses arquivos trazem na capa
_NAO_E_CONCURSO = re.compile(r"\bexame[ -]de[ -]ordem\b|\bvestibular\b|\benem\b|\bexame nacional do ensino m[ée]dio|\bexame de (qualifica[çc][ãa]o t[ée]cnica|sufici[êe]ncia)\b|\bfebrasgo\b|\bt[íi]tulo de especialista\b", re.I)
JUNTOS = 22  # segundos entre dois arquivos da mesma página do site; de uma prova para a outra passa mais


def juntos(nomes, exames):
    """Os arquivos baixados um logo depois do outro: cada lista é uma prova com os documentos dela."""
    saida = []
    for n in sorted(nomes, key=lambda n: (exames[n].get("quando", 0), n)):
        if saida and exames[n].get("quando", 0) - exames[saida[-1][-1]].get("quando", 0) <= JUNTOS:
            saida[-1].append(n)
        else:
            saida.append([n])
    return saida


def _do_papel(nomes, exames, papel):
    return [n for n in nomes if exames[n]["papel"] == papel and (papel != "gabarito" or exames[n]["versoes"])]


def documentos_da_prova(nome, nomes, exames, informada):
    """(gabaritos, mudanças) da pasta que valem para a prova. `informada`: o nome da pasta diz o órgão, então
    tudo nela é do mesmo concurso."""
    vizinhos = next(j for j in juntos(nomes, exames) if nome in j)
    com_prova = [j for j in juntos(nomes, exames) if any(exames[n]["papel"] == "prova" for n in j)]
    de_todas = nomes if informada or len(com_prova) == 1 else []
    return tuple(_do_papel(vizinhos, exames, p) or _do_papel(de_todas, exames, p) for p in ("gabarito", "mudancas"))


def grupos(pasta):
    """{grupo: [arquivos]}: cada subpasta é um grupo; os soltos se juntam pelo começo do nome."""
    pasta, saida = Path(pasta), defaultdict(list)
    for caminho in sorted(pasta.rglob("*.pdf")):
        relativo = caminho.relative_to(pasta)
        if len(relativo.parts) > 1:
            saida[relativo.parts[0]].append(str(relativo))
            continue
        chaves = lote.chaves_do_nome(caminho.name)
        saida[chaves.get("endereco") or chaves.get("codigo") or chaves.get("resto") or caminho.stem].append(str(relativo))
    return dict(saida)


def _cargo_da_prova(da_pasta, versao, capa):
    if da_pasta.get("cargo"):
        return da_pasta["cargo"]
    do_gabarito = lote._cargo_da_versao(versao["nome"]) if versao else ""
    da_capa = capa.get("cargo", "")
    # O gabarito abrevia ("AG TEC LEG ESPEC"); a capa escreve por extenso, mas às vezes só o começo.
    if do_gabarito and not (da_capa and re.search(r"\b\w{2,5}\.", do_gabarito)):
        return do_gabarito
    return da_capa or do_gabarito


def _versoes_de(gabaritos, exames):
    return [{**v, "preliminar": exames[n].get("preliminar", False), "arquivo": Path(n).name} for n in gabaritos for v in exames[n]["versoes"]]


def _completar(saida, exames):
    """O que está em outra pasta e é do mesmo concurso: `do_concurso`, os gabaritos com vários cargos, para a
    prova que ficou sem o dela; `mudou`, as mudanças depois dos recursos."""
    por_assinatura = {}
    for e in exames.values():
        por_assinatura.setdefault(e["assinatura"], e)
    gabaritos, mudou, do_gabarito = defaultdict(set), defaultdict(set), defaultdict(set)
    for f in saida:
        concurso = (f["orgao"], f["ano"]) if f["orgao"] and f["ano"] else None
        varios = [g for g in f["gabaritos"] if len(por_assinatura[g]["versoes"]) > 1]
        if concurso:
            gabaritos[concurso].update(varios)
            mudou[concurso].update(f["mudancas"])
        for g in varios:
            do_gabarito[g].update(f["mudancas"])
    for f in saida:
        concurso = (f["orgao"], f["ano"]) if f["orgao"] and f["ano"] else None
        f["do_concurso"] = [{**v, "preliminar": por_assinatura[g].get("preliminar", False), "concurso": por_assinatura[g].get("concurso")}
                            for g in sorted(gabaritos.get(concurso, ())) for v in por_assinatura[g]["versoes"]]  # fmt: skip
        dela = {*f["mudancas"], *mudou.get(concurso, ()), *(m for g in f["gabaritos"] for m in do_gabarito.get(g, ()))}
        f["mudou"] = [b for m in sorted(dela) for b in por_assinatura[m]["mudancas"]]


def fichas(pasta, banca, exames, ajustes):
    """Uma ficha por prova diferente: arquivo, dados e gabarito. `exames`: {arquivo: examinar(arquivo)}."""
    saida, vistas, do_gabarito = [], {}, {}
    da_vunesp = any("da_vunesp" in e for e in exames.values())
    textos = (*(g.replace("_", " ") for g in grupos(pasta)), *(e["capa"].get("texto", "") for e in exames.values() if e["papel"] == "prova")) if da_vunesp else ()
    for grupo, nomes in grupos(pasta).items():
        em_pasta = "/" in nomes[0]
        do_nome = do_nome_da_pasta(grupo) if em_pasta else do_endereco(grupo, banca)
        for n in nomes:
            exame = exames[n]
            if exame["papel"] != "prova":
                continue
            capa, a_mao = exame["capa"], ajustes.get(n, {})
            # Os soltos já se juntam pelo código da página no nome.
            gabaritos, mudou = documentos_da_prova(n, nomes, exames, bool(do_nome.get("sigla")) or not em_pasta)
            if a_mao.get("versao") is not None:  # a ordem contada à mão é a de todos os gabaritos da pasta
                gabaritos = _do_papel(nomes, exames, "gabarito") + ([a_mao["gabarito"]] if a_mao.get("gabarito") in exames else [])
            elif a_mao.get("gabarito") in exames:
                gabaritos = [a_mao["gabarito"]]
            versoes = _versoes_de(gabaritos, exames)
            ficha = {"arquivo": n, "grupo": grupo, "assinatura": exame["assinatura"], "capa": capa, "versoes": versoes, "caderno": exame.get("caderno"),
                     "do_nome": do_nome if em_pasta else {k: v for k, v in do_nome.items() if k != "cargo"}, "a_mao": a_mao,
                     "mudancas": [exames[m]["assinatura"] for m in mudou], "gabaritos": [exames[g]["assinatura"] for g in gabaritos]}  # fmt: skip
            orgao = orgao_da_sigla(do_nome["sigla"]) if do_nome.get("sigla") else None
            # O código impresso nas páginas vale mais que o nome da pasta: o site já trocou "TRF 4" por "TRT 4ª".
            ficha["orgao"] = exame.get("das_paginas") or orgao or orgao_da_capa(capa.get("texto", "") + " " + capa.get("orgao", ""))
            ficha["fora"] = exame.get("fora") or nao_e_concurso(n, capa.get("texto"))
            ficha["ano"] = do_nome.get("ano") or (int(capa["ano"]) if capa.get("ano") else None)
            if da_vunesp:
                ficha.update(vunesp.dados_da_prova(do_nome, exame, [exames[g] for g in gabaritos], textos, orgao_da_sigla, orgao_da_capa))
            ficha["dos_gabaritos"] = [exames[g]["assinatura"] for g in gabaritos if len(exames[g]["versoes"]) > 1]
            if ficha["orgao"] and ficha["ano"]:
                for g in ficha["dos_gabaritos"]:
                    do_gabarito.setdefault(g, (ficha["orgao"], ficha["ano"]))
            igual = vistas.get(ficha["assinatura"])
            if igual is None or (len(versoes) and not saida[igual]["versoes"]):
                if igual is None:
                    vistas[ficha["assinatura"]] = len(saida)
                    saida.append(ficha)
                else:
                    saida[igual] = {**ficha, "ano": ficha["ano"] or saida[igual]["ano"], "orgao": ficha["orgao"] or saida[igual]["orgao"]}
                continue
            # A mesma prova baixada de novo: o que uma não sabe, a outra pode saber.
            outra = saida[igual]
            outra["orgao"], outra["ano"] = outra["orgao"] or ficha["orgao"], outra["ano"] or ficha["ano"]
            outra.setdefault("repetidas", []).append(n)
    if da_vunesp:
        vunesp.completar_orgaos(saida)
    for f in saida:
        irma = next((do_gabarito[g] for g in f["dos_gabaritos"] if g in do_gabarito), None)
        if irma:
            f["orgao"], f["ano"] = f["orgao"] or irma[0], f["ano"] or irma[1]
        if f["a_mao"].get("sigla") and not f["a_mao"].get("orgao"):
            f["orgao"] = orgao_da_sigla(f["a_mao"]["sigla"]) or f["orgao"]
        elif f["a_mao"].get("orgao"):
            f["orgao"] = (f["a_mao"].get("sigla", ""), f["a_mao"]["orgao"])
        f["ano"] = f["a_mao"].get("ano") or f["ano"]
    _completar(saida, exames)
    return saida


def montar(ficha, conteudo, banca, prefixo, guardar, frequencia=None):
    """A prova lida, pronta para bancas.trazer."""
    lida = ler_prova(conteudo, guardar, frequencia)
    return completar(ficha, vunesp.limpar(lida) if ficha.get("da_vunesp") is not None else lida, banca, prefixo)


def completar(ficha, lida, banca, prefixo):
    """Junta às questões lidas o gabarito e os dados da prova. Não abre o PDF: pode ser refeito quando chega
    outro arquivo ou um ajuste à mão. `lida`: o que ler_prova devolve."""
    numeros = [q["numero"] for q in lida["questoes"]]
    a_mao, nome, sem_gabarito = ficha["a_mao"], Path(ficha["arquivo"]).name, None
    cargo = ficha["do_nome"].get("cargo") or ficha["capa"].get("cargo", "")
    if a_mao.get("respostas"):
        versao = {"nome": "", "mapa": {int(n): r for n, r in a_mao["respostas"].items()}}
    elif a_mao.get("versao") is not None:
        versao = ficha["versoes"][a_mao["versao"]]
    elif ficha.get("da_vunesp") is not None:
        cargos = [c for c in (ficha["do_nome"].get("cargo"),) if c]
        qual = a_mao.get("versao_da_prova") or ficha.get("versao_descoberta")
        dela = {**ficha["da_vunesp"], "versao": qual} if qual else ficha["da_vunesp"]
        versao, sem_gabarito = vunesp.escolher(ficha["versoes"], dela, cargos, max(numeros, default=0), nome)
        if versao is None:
            versao, _ = vunesp.escolher(vunesp.do_mesmo_concurso(ficha), dela, cargos, max(numeros, default=0), nome)
    else:
        # A capa por último: o nome da pasta às vezes é de outra versão do mesmo cargo.
        versao = escolher_respostas(ficha["versoes"], nome, ficha["capa"].get("texto", ""), f"{cargo} {ficha['capa'].get('cargo', '')}", max(numeros, default=0), ficha.get("caderno"))
    if versao is None and ficha.get("da_vunesp") is None:
        versao = escolher_do_concurso(ficha.get("do_concurso", []), nome, ficha["capa"].get("texto", ""),
                                      [c for c in (cargo, ficha["capa"].get("cargo")) if c], max(numeros, default=0), ficha.get("caderno"))  # fmt: skip
    marcadas = {q["numero"]: q["marcada"] for q in lida["questoes"] if q.get("marcada")}
    diferentes = [n for n, letra in marcadas.items() if versao and versao["mapa"].get(n) not in (letra, None)]
    if len(marcadas) >= 20 and (not versao or len(diferentes) > 0.3 * len(marcadas)):
        # Sem gabarito, ou com o de outro caderno: vale a marca impressa na própria prova (ver respostas_impressas).
        versao = {"nome": "marca impressa na prova", "mapa": marcadas, "preliminar": True}
    mudou = mudancas_da_prova(ficha, versao, nome) if versao and not a_mao.get("respostas") else {}
    if mudou:
        versao = {**versao, "mapa": {**versao["mapa"], **mudou}, "preliminar": False}
    if versao and a_mao.get("trocar"):  # a folha tem um erro que outra folha do mesmo concurso desmente
        versao = {**versao, "mapa": {**versao["mapa"], **{int(n): r for n, r in a_mao["trocar"].items()}}}
    tipo = a_mao.get("tipo") or ("preliminar" if versao and versao.get("preliminar") else "definitivo")
    sigla, orgao = ficha["orgao"] or ("", "")
    cargo = a_mao.get("cargo") or _cargo_da_prova(ficha["do_nome"], versao, ficha["capa"])
    saida = {
        "versao": LEITORES.get(prefixo, LEITOR), "banca": a_mao.get("banca") or banca, "externa": f"{prefixo}:{ficha['assinatura']}", "arquivo": ficha["arquivo"],
        "slug": f"{chave(sigla or orgao)}-{ficha['ano']}", "concurso": orgao, "sigla": sigla, "cargo_pagina": cargo,
        "orgao_pdf": "", "cargo_pdf": "", "com_texto": lida["com_texto"], "ano": ficha["ano"], "codigo": None,
        "tipo_da_prova": "1", "fora": a_mao.get("fora") or ficha.get("fora"), "versao_do_gabarito": versao["nome"] if versao else None,
        "gabarito": {"tipo": tipo, "respostas": {str(n): r for n, r in sorted(versao["mapa"].items())}} if versao else None,
        "mudou": {str(n): r for n, r in sorted(mudou.items())}, "questoes": lida["questoes"], "textos": lida["textos"],
    }  # fmt: skip
    if ficha.get("da_vunesp") is not None:
        # O código do concurso e o motivo de estar sem gabarito servem à conferência (ver vunesp.descobrir_versoes).
        saida.update(codigo_do_concurso=ficha["da_vunesp"].get("concurso"), sem_gabarito=None if versao else sem_gabarito, questoes=vunesp.inteiras(lida["questoes"]))
    return saida


def repetir_mudancas(pasta):
    """A questão que mudou depois dos recursos muda também nas outras provas do mesmo concurso que a têm igual:
    o documento diz "Especialidade Contabilidade" e a pasta diz "Contador", e aí o nome do cargo não basta.
    Devolve quantas questões mudaram."""
    concursos, quantas = defaultdict(list), 0
    for caminho in sorted(Path(pasta).glob("*.json")):
        lida = json.loads(caminho.read_text(encoding="utf8"))
        if lida["gabarito"]:
            concursos[lida["slug"]].append((caminho, lida))

    def questao(q):
        return uma_linha(q["enunciado"]), *map(uma_linha, q["alternativas"]), *q.get("imagens", [])

    for provas in concursos.values():
        mudou = defaultdict(set)
        for _, lida in provas:
            for q in lida["questoes"]:
                if str(q["numero"]) in lida.get("mudou", {}) and len(q["enunciado"]) >= 40 and not q.get("recorte"):
                    mudou[questao(q)].add(lida["mudou"][str(q["numero"])])
        for caminho, lida in provas if mudou else ():
            novas = {}
            for q in lida["questoes"]:
                n, respostas = str(q["numero"]), lida["gabarito"]["respostas"]
                if n in respostas and n not in lida["mudou"] and len(nova := mudou.get(questao(q), ())) == 1 and respostas[n] not in nova:
                    novas[n] = next(iter(nova))
            if novas:
                quantas += len(novas)
                lida["gabarito"]["respostas"].update(novas)
                lida["mudou"].update(novas)
                caminho.write_text(json.dumps(lida, ensure_ascii=False), encoding="utf8")
    return quantas


def ja_no_programa(dados, prefixo):
    """Os `externa` das provas desta banca que o programa já tem. `dados`: o banco, aberto só para leitura."""
    import sqlite3

    con = sqlite3.connect(f"file:{dados}?mode=ro", uri=True)
    try:
        return {r[0] for r in con.execute("SELECT externa FROM prova WHERE externa LIKE ?", (f"{prefixo}:%",))}
    finally:
        con.close()


def marcar_repetidas(pasta, no_programa=()):
    """A mesma prova em dois arquivos diferentes (um sem a capa, por exemplo): só a primeira entra. Provas
    iguais de cargos diferentes ficam: o banco guarda a questão uma vez e a liga às duas. `no_programa`: os
    `externa` das que já entraram; a repetida é a nova, senão a prova entraria duas vezes."""
    do_concurso = defaultdict(list)
    for caminho in sorted(Path(pasta).glob("*.json")):
        lida = json.loads(caminho.read_text(encoding="utf8"))
        marcas = {re.sub(r"\W+", "", chave(q["enunciado"] + "".join(q["alternativas"])))[:400] for q in lida["questoes"]}
        # Primeiro a que já entrou; depois a que tem gabarito e a leitura mais inteira.
        ordem = (lida["externa"] not in no_programa, not lida["gabarito"], bool(lida.get("fora")), sum(bool(q.get("recorte")) for q in lida["questoes"]), lida["arquivo"])
        do_concurso[lida["slug"]].append((ordem, caminho, lida, marcas))
    for provas in do_concurso.values():
        ficam = []
        for _, caminho, lida, marcas in sorted(provas, key=lambda p: p[0]):
            igual = next((f for f, m in ficam if marcas and chave(f["cargo_pagina"]) == chave(lida["cargo_pagina"]) and len(marcas & m) >= 0.85 * max(len(marcas), len(m))), None)
            if igual is None:
                ficam.append((lida, marcas))
            if lida.get("repete") != (igual and igual["arquivo"]):
                lida["repete"] = igual and igual["arquivo"]
                caminho.write_text(json.dumps(lida, ensure_ascii=False), encoding="utf8")


def _descobrir_versoes(todas, destino, banca, prefixo):
    """Dá o gabarito às provas da Vunesp que não dizem a versão delas (ver vunesp.descobrir_versao). Cada uma que se
    descobre pode ajudar as irmãs. Devolve quantas."""
    lidas = {f["assinatura"]: json.loads(p.read_text(encoding="utf8")) for f in todas if (p := destino / f"{f['assinatura']}.json").is_file()}
    quantas, mudou = 0, True
    while mudou:
        mudou, conhecidas = False, vunesp.respostas_conhecidas(lidas.values())
        for ficha in todas:
            lida = lidas.get(ficha["assinatura"])
            if not lida or lida.get("sem_gabarito") != vunesp.SEM_VERSAO or ficha.get("versao_descoberta"):
                continue
            cargos = [c for c in (ficha["do_nome"].get("cargo"),) if c]
            maior = max((q["numero"] for q in lida["questoes"]), default=0)
            versao = vunesp.descobrir_versao(ficha, lida, conhecidas, cargos, maior, Path(ficha["arquivo"]).name)
            if versao:
                ficha["versao_descoberta"], mudou, quantas = versao, True, quantas + 1
                lidas[ficha["assinatura"]] = lida = completar(ficha, lida, banca, prefixo)
                (destino / f"{ficha['assinatura']}.json").write_text(json.dumps(lida, ensure_ascii=False), encoding="utf8")
    return quantas


def _exame(argumentos):
    pasta, nome, banca = argumentos
    return nome, examinar(Path(pasta) / nome, banca)


def _trabalho(argumentos):
    pasta, ficha, banca, prefixo, destino, dados = argumentos
    imagens = destino / "imagens"
    frequencia, con = None, None
    try:
        if dados:
            import sqlite3

            con = sqlite3.connect(f"file:{dados}?mode=ro", uri=True)
            frequencia = hifens.do_banco(con)
        saida = montar(ficha, (Path(pasta) / ficha["arquivo"]).read_bytes(), banca, prefixo,
                       lambda png: fgv._guardar_png(imagens, png), frequencia)  # fmt: skip
        parcial = destino / f"{ficha['assinatura']}.parcial"
        parcial.write_text(json.dumps(saida, ensure_ascii=False), encoding="utf8")
        parcial.replace(destino / f"{ficha['assinatura']}.json")
        return ficha["arquivo"], saida, None
    except Exception as erro:  # um PDF estragado não para as outras provas
        return ficha["arquivo"], None, f"{type(erro).__name__}: {erro}"
    finally:
        if con is not None:
            con.close()


EXAME = 2  # sobe quando `examinar` muda


def _examinar_todos(grupo_de_processos, origem, nomes, nome, guardado):
    """{arquivo: examinar(arquivo)}. O arquivo que não mudou não é examinado de novo: o exame fica em `guardado`."""
    def marca(n):
        dados = (origem / n).stat()
        return EXAME, dados.st_size, dados.st_mtime_ns

    antes = pickle.loads(guardado.read_bytes()) if guardado.is_file() else {}
    marcas = {n: marca(n) for n in nomes}
    novos = [n for n in nomes if antes.get(n, (None,))[0] != marcas[n]]
    exames = {n: antes[n][1] for n in nomes if n not in set(novos)}
    if novos:
        exames.update(grupo_de_processos.map(_exame, [(origem, n, nome) for n in novos], chunksize=4))
        parcial = guardado.with_suffix(".parcial")
        parcial.write_bytes(pickle.dumps({n: (marcas[n], exames[n]) for n in nomes}))
        parcial.replace(guardado)
    return exames


def preparar(pasta, avisar=print, processos=4, nome="fcc", origem=None, dados=None, lote=None):
    """Lê as provas da pasta baixada que ainda não foram lidas por esta versão do leitor. `dados`: o banco do
    programa (só leitura), para saber quais hífens são de quebra de linha. `lote`: lê só as próximas tantas que o
    programa ainda não tem (na ordem da assinatura, que mistura os concursos)."""
    from concurrent.futures import ProcessPoolExecutor

    banca, da_banca = BANCAS[nome]
    origem = Path(origem) if origem else ORIGEM / da_banca
    destino = Path(pasta) / nome / "lidas"
    (destino / "imagens").mkdir(parents=True, exist_ok=True)
    arquivo_de_ajustes = Path(pasta) / nome / "ajustes.json"
    ajustes = json.loads(arquivo_de_ajustes.read_text(encoding="utf8")) if arquivo_de_ajustes.is_file() else {}
    nomes = [n for lista in grupos(origem).values() for n in lista]
    totais = {"provas": 0, "questoes": 0, "com_gabarito": 0, "com_recorte": 0, "sem_texto": 0, "refeitas": 0, "erros": 0, "mudadas": 0}
    if not nomes:
        return totais
    with ProcessPoolExecutor(processos) as grupo_de_processos:
        exames = _examinar_todos(grupo_de_processos, origem, nomes, nome, Path(pasta) / nome / "exames.pickle")
        avisar(f"{banca}: {len(nomes)} arquivos")
        trabalhos = []
        provas = {e["assinatura"] for e in exames.values() if e["papel"] == "prova"}
        for exame in exames.values():  # lido antes como prova, mas é um gabarito
            if exame["papel"] != "prova" and exame["assinatura"] not in provas:
                (destino / f"{exame['assinatura']}.json").unlink(missing_ok=True)
        todas = fichas(origem, banca, exames, ajustes)
        for ficha in todas:
            pronta = destino / f"{ficha['assinatura']}.json"
            if pronta.is_file():
                antes = json.loads(pronta.read_text(encoding="utf8"))
                if antes.get("versao") == LEITORES.get(nome, LEITOR):
                    # O PDF já foi lido; o gabarito e os ajustes podem ter mudado.
                    agora = completar(ficha, antes, banca, nome)
                    if agora != {k: v for k, v in antes.items() if k != "repete"}:
                        pronta.write_text(json.dumps(agora, ensure_ascii=False), encoding="utf8")
                        totais["refeitas"] += 1
                    continue
            trabalhos.append((origem, ficha, banca, nome, destino, dados))
        if lote is not None:
            ja = ja_no_programa(dados, nome) if dados else ()
            trabalhos = sorted((t for t in trabalhos if f"{nome}:{t[1]['assinatura']}" not in ja), key=lambda t: t[1]["assinatura"])
            avisar(f"Faltam {len(trabalhos)} provas novas; este lote tem {min(lote, len(trabalhos))}")
            trabalhos = trabalhos[:lote]
        for n, (arquivo, lida, erro) in enumerate(grupo_de_processos.map(_trabalho, trabalhos, chunksize=2), 1):
            if erro:
                totais["erros"] += 1
                avisar(f"   não deu para ler {arquivo}: {erro}")
                continue
            totais["provas"] += 1
            totais["questoes"] += len(lida["questoes"])
            totais["com_gabarito"] += bool(lida["gabarito"])
            totais["com_recorte"] += sum(bool(q.get("recorte")) for q in lida["questoes"])
            totais["sem_texto"] += not lida["com_texto"]
            if n % 50 == 0 or n == len(trabalhos):
                avisar(f"[{n}/{len(trabalhos)}] lidas; {totais['questoes']} questões até aqui")
    if nome == "vunesp":
        totais["versoes_descobertas"] = _descobrir_versoes(todas, destino, banca, nome)
    totais["mudadas"] = repetir_mudancas(destino)
    marcar_repetidas(destino, ja_no_programa(dados, nome) if dados else ())
    return totais
