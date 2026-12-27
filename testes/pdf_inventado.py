"""PDFs de prova inventados para os testes da leitura (importar.md, critérios 1 a 3 e 6).

Uma prova de 40 questões de 5 alternativas, com capa (e instruções numeradas, que não são questões),
cabeçalho e rodapé em todas as páginas, dois títulos de parte e um texto para as questões 1 a 5. O
mesmo conteúdo sai em uma coluna, em duas colunas ou só como imagem (prova escaneada).
"""

import pymupdf

LARGURA, ALTURA, MARGEM, ENTRE_COLUNAS = 595, 842, 50, 24
CORES = ("azul", "verde", "amarela", "vermelha", "branca")
TEXTO = (
    "A praça central da cidade inventada tem uma bandeira que muda de cor conforme a estação do ano. "
    "No verão, os moradores sobem ao mirante para ver o pano tremular sobre os telhados, e as crianças "
    "contam quantas vezes o vento muda de direção antes do almoço.",
    "Segundo o regulamento municipal, ninguém pode trocar a bandeira sem avisar a associação de moradores, "
    "que guarda as cores antigas num armário de madeira ao lado da biblioteca.",
)


def gabarito(n):
    return "ABCDE"[n % 5]


# Outra prova com outras questões: troca as palavras (a busca de prova repetida não pode achá-las).
_VARIANTES = {
    "cidade": "aldeia", "praça": "feira", "bandeira": "flâmula", "regulamento": "estatuto", "festa": "feriado",
    "central": "principal", "hasteada": "erguida", "municipal": "comunitário", "cor": "tonalidade", "dias": "datas",
    "inventada": "imaginária", "acontece": "ocorre", "situação": "circunstância", "descrita": "relatada",
    "estreita": "fina", "aparece": "surge", "perto": "pouca distância", "faixa": "listra",
}


def variar(texto, variante):
    if not variante:
        return texto
    for velho, novo in _VARIANTES.items():
        texto = texto.replace(velho, novo)
    return f"{texto} [{variante}]"


def enunciado(n):
    if n <= 5:
        return f"De acordo com o texto, o que acontece na situação descrita no item {n} sobre a bandeira da praça?"
    return (f"Na cidade inventada número {n}, a praça central tem uma bandeira hasteada. Segundo o regulamento "
            f"municipal, qual é a cor dessa bandeira nos dias de festa?")  # fmt: skip


def alternativas(n, quantas=5):
    lista = [f"A bandeira {n} é de cor {c}." for c in CORES + ("cinza",)]
    lista[4] = f"A bandeira {n} é de cor branca, com uma faixa estreita no meio que só aparece de perto, nos dias de sol."
    return lista[:quantas]


class _Folha:
    """Escreve linhas com quebra automática, em uma ou duas colunas, mudando de página quando enche."""

    def __init__(self, colunas):
        self.doc = pymupdf.open()
        self.colunas = colunas
        self.largura_coluna = (LARGURA - 2 * MARGEM - (colunas - 1) * ENTRE_COLUNAS) / colunas
        self.pagina = None
        self.com_seta = False
        self.nova_pagina()

    def nova_pagina(self):
        self.pagina = self.doc.new_page(width=LARGURA, height=ALTURA)
        numero = len(self.doc)
        self.pagina.insert_text((MARGEM, 34), "Prefeitura de Vila Inventada – Concurso Público 2025", fontname="helv", fontsize=8)
        self.pagina.insert_text((LARGURA / 2 - 15, ALTURA - 24), f"Página {numero}", fontname="helv", fontsize=8)
        self.coluna, self.y = 0, 80

    def _proxima_coluna(self):
        if self.coluna + 1 < self.colunas:
            self.coluna += 1
            self.y = 80
        else:
            self.nova_pagina()

    def espaco(self, altura):
        self.y += altura

    def paragrafo(self, pedacos, tamanho=10, recuo=0.0, recuo_seguintes=None, largura_toda=False, seta=False):
        """`pedacos`: [(texto, negrito)]. Quebra nas palavras; as linhas seguintes usam `recuo_seguintes`.
        Com `seta`, um "▶" antes da primeira linha, como na versão com respostas de algumas bancas."""
        recuo_seguintes = recuo if recuo_seguintes is None else recuo_seguintes
        palavras = [(p, negrito) for texto, negrito in pedacos for p in texto.split()]
        largura = (LARGURA - 2 * MARGEM) if largura_toda else self.largura_coluna
        linhas, atual, ocupado, primeira = [], [], 0.0, True
        for palavra, negrito in palavras:
            fonte = "hebo" if negrito else "helv"
            w = pymupdf.get_text_length(palavra + " ", fontname=fonte, fontsize=tamanho)
            limite = largura - (recuo if primeira else recuo_seguintes)
            if atual and ocupado + w > limite:
                linhas.append((atual, recuo if primeira else recuo_seguintes))
                atual, ocupado, primeira = [], 0.0, False
            atual.append((palavra, fonte))
            ocupado += w
        if atual:
            linhas.append((atual, recuo if primeira else recuo_seguintes))
        for palavras_da_linha, recuo_da_linha in linhas:
            if self.y + tamanho > ALTURA - 60:
                self._proxima_coluna()
            x0 = MARGEM + (0 if largura_toda else self.coluna * (self.largura_coluna + ENTRE_COLUNAS)) + recuo_da_linha
            x = x0
            if seta and recuo_da_linha == recuo:
                if not self.com_seta:
                    self.com_seta = True
                    self.pagina.insert_font(fontname="seta", fontbuffer=pymupdf.Font("cjk").buffer)
                elif "seta" not in [f[4] for f in self.pagina.get_fonts()]:
                    self.pagina.insert_font(fontname="seta", fontbuffer=pymupdf.Font("cjk").buffer)
                self.pagina.insert_text((x0 - 9, self.y + tamanho), "▶", fontname="seta", fontsize=tamanho - 2)
                seta = False
            trechos = []  # palavras seguidas na mesma fonte viram um trecho só, com os espaços de verdade
            for palavra, fonte in palavras_da_linha:
                if trechos and trechos[-1][1] == fonte:
                    trechos[-1][0].append(palavra)
                else:
                    trechos.append(([palavra], fonte))
            for k, (grupo, fonte) in enumerate(trechos):
                texto = " ".join(grupo) + (" " if k < len(trechos) - 1 else "")
                self.pagina.insert_text((x, self.y + tamanho), texto, fontname=fonte, fontsize=tamanho)
                x += pymupdf.get_text_length(texto, fontname=fonte, fontsize=tamanho)
            self.y += tamanho * 1.35

    def figura(self, largura=140, altura=70):
        """Um desenho colorido (imagem de verdade, não texto) na coluna atual."""
        if self.y + altura > ALTURA - 60:
            self._proxima_coluna()
        x0 = MARGEM + self.coluna * (self.largura_coluna + ENTRE_COLUNAS) + 20
        desenho = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 30), False)
        desenho.set_rect(desenho.irect, (40, 120, 200))
        desenho.set_rect(pymupdf.IRect(10, 8, 50, 22), (250, 200, 40))
        self.pagina.insert_image(pymupdf.Rect(x0, self.y, x0 + largura, self.y + altura), pixmap=desenho)
        self.y += altura + 6

    def bytes(self):
        if self.com_seta:
            self.doc.subset_fonts()  # a fonte da seta inteira deixaria o arquivo enorme
        return self.doc.tobytes(garbage=3, deflate=True)


def prova(colunas=1, quantas=40, numero="negrito", letras="(A)", alternativas_por_questao=5, trecho_solto=None, figura_na=None,
          com_seta=False, capa=(), semente="", variante="", aviso_na=None):
    """A prova inventada em PDF (bytes).

    `numero`: "negrito" ("12." em negrito) ou "questao" ("Questão 12" sozinho na linha).
    `letras`: "(A)" ou "a)". `trecho_solto`: número da questão antes da qual aparece um parágrafo sem aviso.
    `figura_na`: número da questão que tem uma figura entre o enunciado e as alternativas.
    `com_seta`: a versão com respostas, com "▶" antes da alternativa certa (a de `gabarito(n)`).
    `capa`: linhas a mais na capa (órgão, cargo, data). `semente`: muda o texto da capa, para duas provas
    inventadas não serem o mesmo arquivo. `variante`: outras palavras nas questões, para ser outra prova.
    `aviso_na`: (número, aviso) de um aviso sem texto embaixo, antes daquela questão."""
    folha = _Folha(colunas)
    # Capa, com instruções numeradas
    folha.paragrafo([("CADERNO DE PROVA OBJETIVA", True)], tamanho=18, largura_toda=True)
    for linha in capa:
        folha.paragrafo([(linha, False)], largura_toda=True)
    if semente:
        folha.paragrafo([(f"Caderno {semente}", False)], largura_toda=True)
    folha.espaco(20)
    folha.paragrafo([("INSTRUÇÕES", True)], tamanho=11, largura_toda=True)
    for k, instrucao in enumerate(("Confira se o caderno tem 40 questões.", "Use caneta azul ou preta.",
                                   "Não converse durante a prova.", "Entregue o cartão ao fiscal.",
                                   "A prova dura quatro horas."), 1):  # fmt: skip
        folha.paragrafo([(f"{k}. {instrucao}", False)], largura_toda=True)
    folha.nova_pagina()
    for n in range(1, quantas + 1):
        if n == 1:
            folha.paragrafo([("CONHECIMENTOS GERAIS", True)], tamanho=12)
            folha.espaco(8)
            folha.paragrafo([("Leia o texto a seguir para responder às questões de 1 a 5.", False)])
            folha.espaco(4)
            folha.paragrafo([("A bandeira da praça", True)])
            for p in TEXTO:
                folha.paragrafo([(p, False)], recuo=14, recuo_seguintes=0)
            folha.espaco(10)
        if n == 21:
            folha.espaco(6)
            folha.paragrafo([("CONHECIMENTOS ESPECÍFICOS", True)], tamanho=12)
            folha.espaco(8)
        if trecho_solto == n:
            folha.paragrafo([("Um parágrafo que ficou solto entre as questões, sem aviso nenhum antes dele.", False)])
            folha.espaco(12)
        if aviso_na and aviso_na[0] == n:
            folha.paragrafo([(aviso_na[1], False)])
            folha.espaco(12)
        if numero == "questao":
            folha.paragrafo([(f"Questão {n}", True)])
            folha.paragrafo([(variar(enunciado(n), variante), False)])
        else:
            folha.paragrafo([(f"{n}.", True), (variar(enunciado(n), variante), False)])
        folha.espaco(3)
        if figura_na == n:
            folha.figura()
        for letra, texto in list(zip("ABCDEF", [variar(a, variante) for a in alternativas(n, alternativas_por_questao)])):
            marca = f"({letra})" if letras == "(A)" else f"{letra.lower()})"
            folha.paragrafo([(marca, False), (texto, False)], recuo=10, recuo_seguintes=28, seta=com_seta and letra == gabarito(n))
        folha.espaco(12)
    return folha.bytes()


def so_imagem(conteudo):
    """O mesmo PDF, com cada página virando uma imagem: não há texto para ler."""
    origem = pymupdf.open(stream=conteudo, filetype="pdf")
    saida = pymupdf.open()
    for pagina in origem:
        imagem = pagina.get_pixmap(dpi=72)
        nova = saida.new_page(width=pagina.rect.width, height=pagina.rect.height)
        nova.insert_image(nova.rect, pixmap=imagem)
    return saida.tobytes()


def certo_errado(quantas=10):
    """Prova de certo ou errado: um texto de apoio e itens numerados para julgar."""
    folha = _Folha(1)
    folha.paragrafo([("Julgue os itens a seguir, marcando C (certo) ou E (errado).", False)])
    folha.espaco(8)
    for n in range(1, quantas + 1):
        folha.paragrafo([(f"{n}", True), (f"A bandeira da cidade inventada número {n} é azul nos dias de festa.", False)])
        folha.espaco(6)
    return folha.bytes()


def gabarito_pdf(versoes):
    """Gabarito em PDF: para cada versão, um título e a tabela (uma linha de números e uma de letras)."""
    folha = _Folha(1)
    folha.paragrafo([("GABARITO DEFINITIVO", True)], tamanho=14)
    for nome, respostas in versoes:
        folha.espaco(10)
        folha.paragrafo([(nome, True)])
        numeros = sorted(respostas)
        for inicio in range(0, len(numeros), 10):
            bloco = numeros[inicio:inicio + 10]
            folha.paragrafo([("  ".join(f"{n:02d}" for n in bloco), False)])
            folha.paragrafo([("  ".join(f" {respostas[n]}" for n in bloco), False)])
    return folha.bytes()
