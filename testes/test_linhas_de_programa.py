"""Programas de computador na questão, e a altura das linhas que decide a ordem de leitura. Tudo inventado."""

import pymupdf
import pytest

from programa.fontes import cebraspe
from programa.regras import linhas_de_programa, pdf

NB = linhas_de_programa.ESPACO


def _linhas(*textos, x=40, y=100, tamanho=10.0):
    """Linhas como o leitor de PDF as entrega: os espaços do começo (ou depois do número) contam no `vao`."""
    saida = []
    for k, t in enumerate(textos):
        do_comeco, do_numero = pdf.re.match(r"(\s*)(?:\d{1,3}[.:]?(\s+))?", t).groups()
        vao = len(do_comeco if do_numero is None else do_numero)
        simples = pdf.re.sub(" {2,}", " ", t)
        saida.append(pdf.Linha(0, x, y + 13 * k, x + 5 * len(t), y + 13 * k + 12, simples, simples, tamanho, False, 0, 0.0, vao))
    return saida


def test_programa_fica_com_uma_linha_em_cada_linha_e_com_o_recuo():
    texto = pdf.juntar_linhas(_linhas(
        "Considere a função a seguir, escrita em Python por um pescador de", "nuvens, e assinale a opção correta.",
        "def soma(peixes):", "    total = 0", "    for p in peixes:", "        total = total + p", "    return total", "print(soma([1, 2]))",
        "O valor que o programa mostra é"))  # fmt: skip
    assert texto.split("\n") == [
        "Considere a função a seguir, escrita em Python por um pescador de nuvens, e assinale a opção correta.",
        "def soma(peixes):", f"{NB * 4}total = 0", f"{NB * 4}for p in peixes:", f"{NB * 8}total = total + p", f"{NB * 4}return total",
        "print(soma([1, 2]))", "O valor que o programa mostra é"]  # fmt: skip


def test_programa_com_as_linhas_numeradas():
    texto = pdf.juntar_linhas(_linhas("Observe o código a seguir.", "1 int farol(int n) {", "2     if (n > 3) {", '3         return n;', "4     }", "5 }", "Ele devolve"))
    assert texto.split("\n") == ["Observe o código a seguir.", "1 int farol(int n) {", f"2 {NB * 4}if (n > 3) {{", f"3 {NB * 8}return n;", f"4 {NB * 4}}}", "5 }", "Ele devolve"]


def test_consulta_ao_banco_de_dados():
    texto = pdf.juntar_linhas(_linhas("Considere a consulta:", "SELECT nome, peso", "FROM peixe", "WHERE peso > 3", "ORDER BY nome;", "Ela mostra os peixes"))
    assert texto.split("\n")[1:5] == ["SELECT nome, peso", "FROM peixe", "WHERE peso > 3", "ORDER BY nome;"]


@pytest.mark.parametrize("linhas", [
    ["(A) o farol, apenas;", "(B) o farol e o barco, apenas;", "(C) o farol, o barco e a rede;"],
    ["a noite estava clara; o pescador recolheu a rede;", "o farol apagou; a lua subiu devagar sobre o mar;", "ninguém viu o barco passar;"],
    ["com febre e tosse. Sinais: Tax = 38º;", "Pulso = 92; PA = 110 x 80 mmHg. Com base nesse", "caso, assinale a opção correta"],
    ["Internet: <www.farol.org/barcos>;", "<www.nuvem.org> (com adaptações)."],
    ["O barco (a canoa) partiu", "O remo (a pá) quebrou", "ENGENHEIRO(A)", "AGRÔNOMO(A)"],
])  # fmt: skip
def test_frase_comum_nao_e_programa(linhas):
    assert linhas_de_programa.recuos(_linhas(*linhas)) == {}


def test_o_programa_nao_ganha_marcas_de_negrito():
    linhas = _linhas("class Barco:", "    def __init__(self, n):", "        self.n = n")
    linhas[1].texto = " **def __init__(self, n):** "
    assert pdf.juntar_linhas(linhas).split("\n")[1] == f"{NB * 4}def __init__(self, n):"


# A altura das linhas


def _span(texto, y, tamanho=10.0, altura=None, x=50.0):
    """Um pedaço de linha escrito em `y`; com `altura`, a fonte diz ser alta assim."""
    cima, baixo = (9.0, 3.0) if altura is None else (altura * 0.6, altura * 0.4)
    return {"text": texto, "size": tamanho, "origin": (x, y), "bbox": (x, y - cima, x + 5 * len(texto), y + baixo)}


def _bloco(*spans_por_linha):
    linhas = []
    for spans in spans_por_linha:
        caixas = [s["bbox"] for s in spans]
        linhas.append({"spans": spans, "dir": (1, 0), "bbox": (min(b[0] for b in caixas), min(b[1] for b in caixas), max(b[2] for b in caixas), max(b[3] for b in caixas))})
    return [{"lines": linhas}]


def test_a_fonte_de_formulas_nao_muda_a_linha_de_lugar():
    blocos = _bloco([_span("o farol tem altura h e a sombra dele", 100)], [_span("mede 3 metros quando ", 113), _span("√h", 113, altura=56, x=160)],
                    [_span("é igual a 2.", 126)], [_span("x² = 4", 139, altura=56)])  # fmt: skip
    pdf._altura_de_verdade(blocos)
    altos = [l["bbox"][1] for l in blocos[0]["lines"]]
    assert altos == [91, 104, 117, 130] and blocos[0]["lines"][3]["bbox"][3] == 142


def test_a_fonte_que_diz_ter_as_letras_bem_acima_nao_muda_a_linha_de_lugar():
    """O travessão vem de uma fonte dessas: a pergunta 8 subia para o meio das alternativas da 7."""
    travessao = {**_span(" – ", 126, x=110), "bbox": (110, 78, 125, 90)}
    blocos = _bloco([_span("(D) o sino da torre.", 100)], [_span("(E) o farol.", 113)], [_span("8. O sineiro", 126), travessao, _span("o da vila", 126, x=125)])
    pdf._altura_de_verdade(blocos)
    assert [l["bbox"][1] for l in blocos[0]["lines"]] == [91, 104, 117]


def test_linhas_apertadas_nao_estao_na_mesma_altura():
    linha = lambda y0, y1, x0=40: pdf.Linha(0, x0, y0, 300, y1, "a", "a", 10.0, False, 1)  # noqa: E731
    assert not cebraspe._mesma_altura(linha(425.7, 439.2), linha(438.0, 451.8))
    assert cebraspe._mesma_altura(linha(436.0, 449.5), linha(438.0, 451.8))
    assert not cebraspe._logo_depois(linha(438.0, 451.8), linha(425.7, 439.2, 58))


def test_fim_da_frase_no_pe_de_duas_paginas_nao_e_rodape():
    documento = pymupdf.open()
    for n in range(4):
        folha = documento.new_page(width=595, height=842)
        for k in range(10):
            folha.insert_text((50, 700 + 12 * k), f"o barco {n}{k} leva peixe, sal e vento para a ilha do farol inventada" if k < 9 else ("devagar." if n < 2 else f"cais {n}."), fontsize=10)
        folha.insert_text((50, 830), "Prova do Farol", fontsize=10)
    lida = pdf.ler(documento)
    textos = [i.simples.strip() for i in lida.itens if not i.figura]
    assert textos.count("devagar.") == 2 and "Prova do Farol" not in textos
