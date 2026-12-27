"""Prova e gabarito inventados em PDF com a diagramação da NUCEPE-UESPI. Tudo aqui é inventado.

A prova tem, para o leitor aprender a lidar:

- capa com "CARGO: AGENTE DE NUVENS" e "DATA: 10/05/2026" dentro de uma moldura, e instruções
  numeradas com o número em negrito ("01. Você deve receber..."), que ficam de fora;
- duas colunas; no alto de toda página o concurso, embaixo o número da página;
- "01." em negrito no começo do enunciado; alternativas "a)" a "e)";
- questão 1 com uma lista numerada em negrito ("1." e "2."), recuada, dentro do enunciado;
- questão 2 com o ponto fora do negrito ("**02**.") e uma lista "a) ... b) ..." no enunciado;
- questão 3 com alternativas "A)" maiúsculas e uma alternativa de duas linhas;
- questão 4 com o número sem negrito ("4." comum, como sai às vezes do Word);
- questão 5 sem as letras das alternativas (a lista numerada do Word que não vira texto no PDF):
  cinco linhas recuadas, uma delas com duas linhas;
- questão 6 com o número sozinho na linha e o enunciado na linha de baixo;
- depois da questão 6, a "PROVA DISSERTATIVA" e o "RASCUNHO", que ficam de fora.

O gabarito: "GABARITO DEFINITIVO – PROVA ESCRITA OBJETIVA – TIPO A", "CARGO: AGENTE DE NUVENS" (com o
resto do nome na linha de baixo), uma tabela em duas colunas de "01 C"; "NULA" na questão anulada;
"*B" na questão alterada depois dos recursos; "02*" no número de outra; e uma resposta um pouco acima
da linha do seu número.

Usa a fonte DejaVu do sistema. Para gerar os PDFs:

    .venv/bin/python -m testes.prova_nucepe_em_pdf PASTA
"""

import sys
from pathlib import Path

import pymupdf

LARGURA, ALTURA = 595, 842
COLUNAS = (40, 310)
LARGURA_DA_COLUNA = 245
FONTES = Path("/usr/share/fonts/truetype/dejavu")
NORMAL, NEGRITO = FONTES / "DejaVuSans.ttf", FONTES / "DejaVuSans-Bold.ttf"


def disponivel():
    return NORMAL.is_file() and NEGRITO.is_file()


def respostas_certas():
    """Tipo A: número -> letra; None na anulada (4)."""
    return {1: "C", 2: "A", 3: "E", 4: None, 5: "B", 6: "D"}


class Diagramador:
    def __init__(self):
        self.doc = pymupdf.open()
        self.capa()
        self.paginas = 1
        self.nova_pagina()

    def _fontes(self, pagina):
        pagina.insert_font(fontname="dvs", fontfile=str(NORMAL))
        pagina.insert_font(fontname="dvb", fontfile=str(NEGRITO))

    def capa(self):
        p = self.doc.new_page(width=LARGURA, height=ALTURA)
        self._fontes(p)
        p.insert_text((150, 50), "NÚCLEO DE CONCURSOS INVENTADOS", fontname="dvb", fontsize=12)
        p.insert_text((150, 70), "Universidade Estadual Inventada", fontname="dvs", fontsize=9)
        p.draw_rect(pymupdf.Rect(37, 100, 410, 150), color=(0, 0, 0), width=1)  # a moldura vira figura
        p.insert_text((45, 118), "CARGO: AGENTE DE NUVENS", fontname="dvb", fontsize=11)
        p.insert_text((45, 140), "DATA: 10/05/2026 – HORÁRIO: 8h30 às 12h30", fontname="dvs", fontsize=9)
        p.insert_text((69, 175), "LEIA AS INSTRUÇÕES:", fontname="dvb", fontsize=10)
        y = 195
        for numero, linha in (("01.", "Você deve receber do fiscal este caderno com 6 questões inventadas."),
                              ("02.", "Verifique se o tipo do caderno é o mesmo da folha de respostas."),
                              ("03.", "Marque só uma alternativa em cada questão.")):  # fmt: skip
            p.insert_text((43, y), numero, fontname="dvb", fontsize=9)
            p.insert_text((63, y), linha, fontname="dvs", fontsize=9)
            y += 14
        p.insert_text((295, 815), "1", fontname="dvs", fontsize=9)

    def nova_pagina(self):
        self.pagina = self.doc.new_page(width=LARGURA, height=ALTURA)
        self._fontes(self.pagina)
        self.paginas += 1
        self.pagina.insert_text((120, 25), "CONCURSO PÚBLICO – PREFEITURA INVENTADA – AGENTE DE NUVENS", fontname="dvs", fontsize=8)
        self.pagina.insert_text((295, 815), str(self.paginas), fontname="dvs", fontsize=9)
        self.coluna, self.y = 0, 45

    def proxima_coluna(self):
        if self.coluna == 0:
            self.coluna, self.y = 1, 45
        else:
            self.nova_pagina()

    @property
    def x(self):
        return COLUNAS[self.coluna]

    def _quebrar(self, texto, cabe, negrito=False, tamanho=9):
        fonte = pymupdf.Font(fontfile=str(NEGRITO if negrito else NORMAL))
        linhas, atual = [], ""
        for palavra in texto.split(" "):
            tentativa = f"{atual} {palavra}" if atual else palavra
            if atual and fonte.text_length(tentativa, fontsize=tamanho) > cabe:
                linhas.append(atual)
                atual = palavra
            else:
                atual = tentativa
        return linhas + [atual]

    def _linha(self, x, texto, negrito=False, tamanho=9):
        if self.y + tamanho * 1.3 > 790:
            self.proxima_coluna()
        self.pagina.insert_text((self.x + x, self.y + tamanho), texto, fontname="dvb" if negrito else "dvs", fontsize=tamanho)
        self.y += tamanho * 1.4

    def escrever(self, texto, recuo=18, negrito=False, tamanho=9):
        for linha in self._quebrar(texto, LARGURA_DA_COLUNA - recuo, negrito, tamanho):
            self._linha(recuo, linha, negrito, tamanho)

    def questao(self, numero, enunciado, negrito=True, ponto_fora=False, sozinho=False):
        """O número na margem ("01." em negrito) e o enunciado ao lado, com recuo nas linhas seguintes.
        ponto_fora: "**02**." (só o número em negrito); sozinho: o número numa linha só para ele."""
        self.y += 8
        linhas = self._quebrar(enunciado, LARGURA_DA_COLUNA - 18)
        if self.y + 12 > 790:
            self.proxima_coluna()
        rotulo = f"{numero:02d}" if ponto_fora else (f"{numero:02d}." if negrito else f"{numero}.")
        self.pagina.insert_text((self.x, self.y + 9), rotulo, fontname="dvb" if negrito else "dvs", fontsize=9)
        if ponto_fora:
            largura = pymupdf.Font(fontfile=str(NEGRITO)).text_length(rotulo, fontsize=9)
            self.pagina.insert_text((self.x + largura, self.y + 9), ".", fontname="dvs", fontsize=9)
        if sozinho:
            self.y += 9 * 1.4
        for linha in linhas:
            self._linha(18, linha)

    def lista_numerada(self, itens, recuo=32):
        """"1. ..." com o número em negrito, recuada em relação aos números das questões."""
        for numero, texto in enumerate(itens, 1):
            if self.y + 12 > 790:
                self.proxima_coluna()
            self.pagina.insert_text((self.x + recuo, self.y + 9), f"{numero}.", fontname="dvb", fontsize=9)
            primeira, *resto = self._quebrar(texto, LARGURA_DA_COLUNA - recuo - 12)
            self.pagina.insert_text((self.x + recuo + 12, self.y + 9), primeira, fontname="dvs", fontsize=9)
            self.y += 9 * 1.4
            for linha in resto:
                self._linha(recuo + 12, linha)

    def alternativas(self, textos, letras="abcde"):
        for letra, texto in zip(letras, textos):
            primeira, *resto = self._quebrar(texto, LARGURA_DA_COLUNA - 32)
            self._linha(18, f"{letra}) {primeira}")
            for linha in resto:
                self._linha(32, linha)

    def alternativas_sem_letra(self, textos):
        """Lista numerada do Word que perdeu as letras: só o texto, recuado; a linha que continua a
        alternativa fica no mesmo recuo e a de cima vai até a margem direita."""
        for texto in textos:
            for linha in self._quebrar(texto, LARGURA_DA_COLUNA - 32):
                self._linha(32, linha)


def prova(caminho):
    d = Diagramador()
    d.questao(1, "Vila Inventada tem uma praça redonda e um relógio que adianta cinco minutos por dia.")
    d.lista_numerada(["A praça é redonda.", "O relógio fica no coreto."])
    d.escrever("Segundo o texto, o relógio da praça")
    d.alternativas(["atrasa cinco minutos por dia.", "fica dentro do coreto.", "adianta cinco minutos por dia.",
                    "foi trocado no domingo.", "toca às seis horas."])  # fmt: skip
    d.questao(2, "Considere as afirmações sobre as nuvens inventadas:", ponto_fora=True)
    d.escrever("a) as nuvens de Vila Inventada são brancas;", recuo=24)
    d.escrever("b) as nuvens de Vila Inventada chovem às terças.", recuo=24)
    d.escrever("Assinale a alternativa correta.")
    d.alternativas(["Só a afirmação a está correta.", "Só a afirmação b está correta.", "As duas estão corretas.",
                    "Nenhuma está correta.", "Não há como saber."])  # fmt: skip
    d.questao(3, "Assinale a alternativa em que a palavra está escrita corretamente.")
    d.alternativas(["Excessão.", "Previlégio.", "Beneficiente.",
                    "Paralização, conforme o uso inventado da gramática de Vila Inventada, que é muito antiga.",
                    "Exceção."], letras="ABCDE")  # fmt: skip
    d.proxima_coluna()
    d.questao(4, "Quantas sílabas tem a palavra inventada “nuvolário”?", negrito=False)
    d.alternativas(["Duas.", "Três.", "Quatro.", "Cinco.", "Seis."])
    d.questao(5, "Se todas as nuvens inventadas são brancas e esta é uma nuvem inventada, então ela é")
    d.alternativas_sem_letra(["cinza.", "branca, como todas as outras nuvens inventadas que passam sobre a praça de Vila "
                              "Inventada no fim da tarde.", "azul.", "verde.", "preta."])  # fmt: skip
    d.questao(6, "Quantas nuvens inventadas cabem numa caixa vazia de chuva?", sozinho=True)
    d.alternativas(["Zero.", "Uma.", "Duas.", "Três.", "Quatro."])
    d.nova_pagina()
    d.escrever("PROVA DISSERTATIVA", negrito=True, tamanho=13, recuo=60)
    d.escrever("Escreva sobre a formação das nuvens inventadas.")
    d.nova_pagina()
    d.escrever("RASCUNHO", negrito=True, tamanho=13, recuo=80)
    caminho = Path(caminho)
    d.doc.save(caminho)
    return caminho


def gabarito(caminho, respostas=None, tipo="A"):
    respostas = respostas_certas() if respostas is None else respostas
    doc = pymupdf.open()
    p = doc.new_page(width=LARGURA, height=ALTURA)
    p.insert_font(fontname="dvs", fontfile=str(NORMAL))
    p.insert_font(fontname="dvb", fontfile=str(NEGRITO))
    p.insert_text((480, 60), "Universidade Inventada", fontname="dvs", fontsize=8)
    p.insert_text((90, 120), f"GABARITO DEFINITIVO – PROVA ESCRITA OBJETIVA – TIPO {tipo}", fontname="dvb", fontsize=11)
    p.insert_text((120, 145), "CARGO: AGENTE DE NUVENS", fontname="dvb", fontsize=11)
    p.insert_text((125, 162), "DA PREFEITURA INVENTADA", fontname="dvb", fontsize=11)
    p.insert_text((200, 190), "DATA PÓS RECURSO: 20/06/2026", fontname="dvb", fontsize=10)
    p.insert_text((140, 215), "DISCIPLINAS", fontname="dvb", fontsize=9)
    p.insert_text((380, 215), "DISCIPLINAS", fontname="dvb", fontsize=9)
    metade = (len(respostas) + 1) // 2
    for k, (numero, letra) in enumerate(sorted(respostas.items())):
        coluna, linha = divmod(k, metade)
        x, y = (180, 400)[coluna], 240 + 20 * linha
        rotulo = f"{numero:02d}" + ("*" if numero == 2 else "")  # "02*": a resposta mudou depois dos recursos
        p.insert_text((x, y), rotulo, fontname="dvb", fontsize=11)
        valor = "NULA" if letra is None else ("*" + letra if numero == 5 else letra)
        acima = 3 if numero == 3 else 0  # a resposta um pouco acima da linha do número
        p.insert_text((x + 48, y - acima), valor, fontname="dvb", fontsize=11)
    p.insert_text((230, 400), "*ALTERAÇÃO DE GABARITO", fontname="dvs", fontsize=8)
    caminho = Path(caminho)
    doc.save(caminho)
    return caminho


if __name__ == "__main__":
    pasta = Path(sys.argv[1])
    pasta.mkdir(parents=True, exist_ok=True)
    print(prova(pasta / "prova-nucepe-inventada.pdf"), gabarito(pasta / "gabarito-nucepe-inventado.pdf"))
