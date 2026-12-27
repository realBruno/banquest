"""A matéria que o título impresso na prova diz.

"Noções de Direito Processual do Trabalho", no alto de um grupo de questões, diz a matéria melhor que as
palavras de cada questão: o classificador confunde as matérias pequenas com as grandes vizinhas delas
(Processo do Trabalho com Processo Civil, Raciocínio Lógico com Matemática). Medido nas 858 provas novas da
FCC em 24/12/2026: em uma de cada quatro questões com o título de uma matéria, ele escolhia outra.

O título deixa de valer quando o fim do grupo é claramente de outra matéria: a prova começou outra parte e o
título dela não foi lido. Acontece muito em algumas bancas: na UFSC, "Inglês" ficava valendo para toda a parte
específica, que vem logo depois sem título.
"""

import re
from collections import Counter

from programa.regras.texto import chave, sem_marcas

OUTROS_NOMES = {
    "portugues": "Língua Portuguesa",
    "lingua portuguesa redacao oficial": "Língua Portuguesa",
    "gramatica e interpretacao de texto da lingua portuguesa": "Língua Portuguesa",
    "ingles": "Língua Inglesa",
    "ingles tecnico": "Língua Inglesa",
    "espanhol": "Língua Espanhola",
    "raciocinio logico matematico": "Raciocínio Lógico",
    "raciocinio logico quantitativo": "Raciocínio Lógico",
    "raciocinio logico analitico": "Raciocínio Lógico",
    "microinformatica": "Informática",
    "administracao de recursos humanos": "Gestão de Pessoas",
    "gestao de pessoas nas organizacoes": "Gestão de Pessoas",
    "orcamento publico": "Administração Financeira e Orçamentária",
    "administracao orcamentaria e financeira": "Administração Financeira e Orçamentária",
    "controle externo da administracao publica": "Controle Externo",
    "auditoria governamental": "Auditoria",
    "contabilidade governamental": "Contabilidade Pública",
    "contabilidade aplicada ao setor publico": "Contabilidade Pública",
    "processo do trabalho": "Direito Processual do Trabalho",
    "processo civil": "Direito Processual Civil",
    "processo penal": "Direito Processual Penal",
}
DO_ORGAO = "Estatuto e Legislação Específica do Órgão"
# "Legislação Específica" sozinha não diz de quê: às vezes é a de licitações.
_DO_ORGAO = re.compile(r"(regimento interno|legislacao especifica (do|da|de|aplicada)|estatuto dos (funcionarios|servidores))\b")
_COMECO = re.compile(r"^(\d+ |nocoes (basicas |gerais )?(de|em|sobre) |conhecimentos (de|em) )+")
_FIM = re.compile(r" [ivx]+$")

# As matérias que o classificador põe no lugar da certa. Uma sequência delas no fim do grupo não quer dizer
# que outra parte da prova começou.
CONFUNDE = {
    "Direito Processual do Trabalho": {"Direito Processual Civil", "Direito do Trabalho", "Direito Constitucional"},
    "Direito do Trabalho": {"Direito Processual do Trabalho", "Direito Processual Civil", "Direito Constitucional"},
    "Direito Eleitoral": {"Direito Constitucional", "Direito Administrativo", "Direito Processual Civil", "Direito Penal", "Direito Processual Penal"},
    "Direito Financeiro": {"Administração Financeira e Orçamentária", "Direito Tributário", "Controle Externo", "Direito Constitucional"},
    "Contabilidade Pública": {"Administração Financeira e Orçamentária", "Contabilidade Geral"},
    "Contabilidade Geral": {"Contabilidade Pública", "Auditoria"},
    "Administração Financeira e Orçamentária": {"Contabilidade Pública", "Direito Financeiro", "Economia"},
    "Controle Externo": {"Direito Constitucional", "Direito Administrativo", "Administração Financeira e Orçamentária", "Auditoria"},
    "Administração Pública": {"Administração Geral", "Direito Administrativo", "Gestão de Pessoas"},
    "Administração Geral": {"Administração Pública", "Gestão de Pessoas"},
    "Gestão de Pessoas": {"Administração Geral", "Administração Pública", "Psicologia"},
    "Regulação": {"Direito Administrativo", "Economia"},
    "Raciocínio Lógico": {"Matemática", "Estatística", "Matemática Financeira"},
    "Matemática": {"Raciocínio Lógico", "Estatística", "Matemática Financeira"},
    "Informática": {"Tecnologia da Informação"},
    "Tecnologia da Informação": {"Informática"},
    "Atualidades": {"História", "Geografia", "Economia", "Sociologia", "Comunicação Social", "Direitos Humanos", "Direito Ambiental",
                    "Relações Internacionais e Política Externa"},
    "Língua Portuguesa": {"História", "Geografia", "Comunicação Social", "Pedagogia", "Literatura", "Filosofia", "Sociologia", "Biologia",
                          "Artes e Música", "Língua Inglesa"},
    DO_ORGAO: {"Direito Administrativo", "Direito Constitucional", "Direito Processual Civil", "Direito do Trabalho", "Direito Eleitoral",
               "Direito Processual do Trabalho", "Controle Externo"},
}  # fmt: skip
CURTAS = {DO_ORGAO, "Atualidades"}  # são sempre poucas questões; um grupo grande é título que sobrou
MAXIMO_DAS_CURTAS = 20
NOCOES_DE_INFORMATICA = 12  # acima disto, "Informática" é a parte específica de um cargo de TI

# O que cada questão conta a favor (as da matéria do título) ou contra (as de outra): o logaritmo da razão entre
# a frequência disso numa parte sem título e na parte do título. Três contra, no fim do grupo, bastam.
DE_OUTRA, DA_MESMA, CORTE = 1.8, -2.1, 5.0

_LINGUAS = {
    "Língua Inglesa": set("the of and is are to in that for with by was were which this from".split()),
    "Língua Espanhola": set("el los las una del y su es pero muy como al lo por en con".split()),
}
_PORTUGUES = re.compile(
    r"\b(text(o|ual)|trecho|cr[ôo]nica|poema|verso|crase|v[íi]rgula|pontua[çc]|concord[âa]ncia|reg[êe]ncia|ortogr|acentu|pronom|verb(o|al)|"
    r"ora[çc][ãa]o|ora[çc][õo]es|per[íi]odo|frase|sin[ôo]nim|ant[ôo]nim|gram[áa]tic|norma[ -](culta|padr[ãa]o)|sublinhad|reda[çc][ãa]o|"
    r"sujeito|predicado|adv[ée]rbi|adjetiv|substantiv|conjun[çc]|voz passiva|discurso (in)?direto|sentido)", re.I)  # fmt: skip

TRABALHISTA = "Direito Processual do Trabalho"
CIVIL = "Direito Processual Civil"
_TRABALHISTA = re.compile(
    r"recursos? de revista|agravos? de peti[çc][ãa]o|reclama(?:[çc][ãa]o|[çc][õo]es|t[óo]rias?) trabalhistas?|diss[íi]dios? (?:individua|coletivo)|"
    r"varas? do trabalho|ju[íi]z(?:es)? do trabalho|processos? (?:do trabalho|(?:judicial |judiciário )?trabalhista)|execu[çc][ãa]o trabalhista|"
    r"recursos? trabalhistas?|consolida[çc][ãa]o das leis do trabalho|tribunal superior do trabalho|\bCLT\b|\bTST\b", re.I)  # fmt: skip


def _limpo(titulo):
    return " ".join(re.findall(r"[a-z0-9]+", chave(sem_marcas(titulo or ""))))


def materia_do_titulo(titulo, materias):
    """O nó da matéria que o título nomeia, ou None. `materias`: {nome: nó}. Título com duas matérias não diz qual."""
    limpo = _limpo(titulo)
    if _DO_ORGAO.match(limpo):
        return materias.get(DO_ORGAO)
    limpo = _FIM.sub("", _COMECO.sub("", limpo))
    if not limpo:
        return None
    if limpo in OUTROS_NOMES:
        return materias.get(OUTROS_NOMES[limpo])
    return next((no for nome, no in materias.items() if _limpo(nome) == limpo), None)


def combina(nome, enunciado, alternativas=(), apoio=""):
    """A própria questão mostra que é da matéria, mesmo que o assunto do texto dela engane o classificador?"""
    if nome in _LINGUAS:
        juntas = set(re.findall(r"[a-záéíóúñ]+", " ".join([enunciado, *alternativas, apoio]).lower()))
        return len(juntas & _LINGUAS[nome]) >= 5
    return nome == "Língua Portuguesa" and bool(_PORTUGUES.search(enunciado))


def onde_vale(nome, grupo):
    """Até que questão do grupo o título vale. `nome`: a matéria do título; `grupo`: para cada questão, em ordem, o
    nome da matéria que o classificador escolheu e se a questão combina() com o título."""
    if nome in CURTAS and len(grupo) > MAXIMO_DAS_CURTAS:
        return 0
    aceitas = CONFUNDE.get(nome, set()) | {nome, None}
    if nome == "Informática" and len(grupo) > NOCOES_DE_INFORMATICA:
        aceitas -= {"Tecnologia da Informação"}
    corte, soma, maior = len(grupo), 0.0, CORTE
    for k in range(len(grupo) - 1, -1, -1):
        escolhida, da_materia = grupo[k]
        soma += DA_MESMA if da_materia or escolhida in aceitas else DE_OUTRA
        if soma > maior:
            corte, maior = k, soma
    return corte


def e_processo_do_trabalho(enunciado, alternativas=()):
    """A questão de processo fala da Justiça do Trabalho? O classificador a confundia com Processo Civil."""
    return bool(_TRABALHISTA.search(" ".join([enunciado, *alternativas])))


PORTUGUESA = "Língua Portuguesa"
# A pergunta é sobre a própria língua, seja qual for o assunto do texto ("Amazônia", "bancos", "escola").
_DA_LINGUA = re.compile(
    r"\bcorre[çc][ãa]o\s+gramatical\b|\bgramaticalmente\s+corret|\bsentidos?\s+origina(?:l|is)\s*(?:$|[.,;]|(?:d[aeo]s?|n[ao])\s+(?:texto|trecho|per[íi]odo|frase|fragmento|ora[çc]|informa))"
    r"|\binforma[çc][õo]es\s+originais\s+do\s+(?:texto|per[íi]odo|trecho)"
    r"|\bindicativo\s+d[ea]\s+crase\b|\b(?:uso|emprego|ocorr[êe]ncia)\s+d[ao]\s+(?:acento\s+(?:grave|indicativo)|crase)\b|\bacento\s+(?:grave|gr[áa]fico)\b|\bacentua[çc][ãa]o\s+gr[áa]fica\b"
    r"|\b(?:concord[âa]ncia|reg[êe]ncia)s?\s+(?:(?:verba|nomina)(?:l|is)\b|d[oa]\s+(?:verbo|termo))|\bora[çc](?:[ãa]o|[õo]es)\s+(?:subordinad|coordenad|reduzid)"
    r"|\bsujeito\s+(?:da\s+(?:ora[çc][ãa]o|forma\s+verbal|locu[çc][ãa]o)|do\s+verbo|gramatical|simples\b|composto|oculto|el[íi]ptico|indeterminado|inexistente)"
    r"|\b(?:adjunto\s+(?:adverbial|adnominal)|complemento\s+nominal|objeto\s+(?:direto|indireto)(?!\s+d[aeo]s?\s+(?:crime|delito|obriga|contrat|licita|a[çc][ãa]o))|voz\s+passiva|coloca[çc][ãa]o\s+pronominal|part[íi]cula\s+apassivadora)\b"
    r"|\bpronomes?\s+(?:relativ|obl[íi]qu|possessiv|demonstrativ|indefinid)"
    r"|\bnorma[- ]padr[ãa]o\s+(?:escrita\s+)?da\s+l[íi]ngua\s+portuguesa\b.{0,120}(?::|\bem\b|frase|reda[çc][ãa]o)"
    r"|\b(?:reda[çc][ãa]o|frase|pontua[çc][ãa]o|crase|grafia)\b[^.]{0,90}\bnorma[- ](?:padr[ãa]o|culta)\b"
    r"|\bemprego\s+d[ao]s?\s+(?:v[íi]rgulas?|dois[- ]pontos|ponto\s+e\s+v[íi]rgula|travess(?:[ãa]o|[õo]es)|aspas)\b|\bisolad[ao]s?\s+por\s+v[íi]rgulas?\b", re.I | re.S)  # fmt: skip
_TRECHO_CITADO = re.compile(r"[“\"‘'][^”\"’']{1,200}[”\"’'],?\s*\((?:[RLℓl]{1,3}|linhas?)\s*\.?\s*\d+[^)]{0,12}\)", re.I)
_DO_TRECHO = re.compile(
    r"\b(?:express(?:[ãa]o|[õo]es)|palavras?|voc[áa]bulos?|termos?|pronomes?|preposi[çc][ãa]o|conjun[çc][ãa]o|adv[ée]rbios?|adjetivos?|substantivos?|verbos?|formas?\s+verba|trechos?"
    r"|v[íi]rgulas?|ora[çc][ãa]o|per[íi]odo|substitu[íi]|reescrit|sentido|refere-se|retoma|coesiv|locu[çc][ãa]o|segmento|flex[ãa]o|empregad)", re.I)  # fmt: skip
# O programa de computador, o editor de textos, a aula de português, a língua dos sinais e as estrangeiras.
_NAO_E_DA_LINGUA = re.compile(
    r"\b(?:la[çc]o|algoritmo|c[óo]digo|procedure|classe\s+(?:abstrata|java)|vetor|vari[áa]ve(?:l|is)|diagrama|Word|Writer|editor(?:es)?\s+de\s+textos?|tecla|menu|verificador|corretor\s+ortogr[áa]fico"
    r"|libras|surd[oa]s?|crian[çc]as?|alun[oa]s?|ensino\s+d[aeo]|aprendiz\w*|alfabetiz\w*|ingl[êe]s\w*|espanhol\w*|franc[êe]s\w*|english)\b", re.I)  # fmt: skip
_FALA_DO_TEXTO = re.compile(r"\b(?:text(?:o|ual|ualmente)|autora?|(?:infere|depreende|conclui|subentende|deduz)-se|argumenta\w+)\b|\((?:[RLℓl]{1,3}|linhas?)\s*\.?\s*\d+", re.I)


def e_de_portugues(enunciado):
    """A questão é da língua portuguesa, pelas palavras? ("O emprego da vírgula...", "a expressão “uma vez que” (R.27)")."""
    texto = re.sub(r"[*_]", "", enunciado)
    if _NAO_E_DA_LINGUA.search(texto):
        return False
    return bool(_DA_LINGUA.search(texto) or _TRECHO_CITADO.search(texto) and _DO_TRECHO.search(texto))


def fala_do_texto(enunciado):
    """A questão pergunta do texto de apoio ("Infere-se do texto que...")?"""
    return bool(_FALA_DO_TEXTO.search(enunciado))


_COMUNS_NOSSAS = set("de do da dos das que não uma um para com por em no na os as ao se mais são é e o a".split())


def lingua_do_texto(texto):
    """"Língua Inglesa", "Língua Espanhola" ou "Língua Portuguesa", pelas palavras miúdas do texto de apoio; None se ele é curto."""
    palavras = re.findall(r"[^\W\d_]+", (texto or "").lower())
    if len(palavras) < 25:
        return None
    partes = {nome: sum(p in miudas for p in palavras) / len(palavras) for nome, miudas in _LINGUAS.items()}
    nossas = sum(p in _COMUNS_NOSSAS for p in palavras) / len(palavras)
    maior = max(partes, key=partes.get)
    # O espanhol tem "de", "que" e "se" como nós: só "el", "los", "y", "su" contam contra.
    if maior == "Língua Espanhola":
        return maior if partes[maior] > 0.12 and not re.search(r"\b(?:não|uma|são|você|também)\b", texto, re.I) else PORTUGUESA
    return maior if partes[maior] > 0.2 and nossas < 0.12 else PORTUGUESA
