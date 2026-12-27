"""Letras que o PDF guarda como espaço: "Presid ncia" volta a ser "Presidência". Tudo inventado."""

import pymupdf
import pytest

from programa.regras import letras_perdidas, pdf
from testes import prova_cebraspe_em_pdf as inventada


def test_le_a_tabela_de_letras_nos_tres_jeitos():
    texto = """2 beginbfchar
<0018> <0020>
<001C> <00450046>
endbfchar
2 beginbfrange
<0026> <0028> [<0020> <0047> <00E9>]
<0103> <0106> <00E0>
endbfrange"""
    assert letras_perdidas.ler_tabela(texto) == {0x18: " ", 0x1C: "EF", 0x26: " ", 0x27: "G", 0x28: "é", 0x103: "à", 0x104: "á", 0x105: "â", 0x106: "ã"}


def test_a_tabela_escrita_se_le_de_volta():
    tabela = {n: chr(60 + n) for n in range(4, 240)} | {300: "𝑥"}
    assert letras_perdidas.ler_tabela(letras_perdidas._escrever(tabela)) == tabela


def _estragar(documento, paginas, letras):
    """Na fonte das páginas dadas, a tabela passa a dizer "espaço" para `letras`."""
    for n in paginas:
        for fonte in documento.get_page_fonts(n, full=True):
            onde = int(documento.xref_get_key(fonte[0], "ToUnicode")[1].split()[0])
            tabela = letras_perdidas.ler_tabela(documento.xref_stream(onde).decode("latin-1"))
            documento.update_stream(onde, letras_perdidas._escrever({k: " " if v in letras else v for k, v in tabela.items()}).encode())


@pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")
def test_as_letras_voltam_pela_outra_copia_da_fonte():
    frase = "A Presidência da vila inventada, em 1998, criou o Órgão de Teares."
    partes = []
    for _ in range(2):  # dois arquivos juntados num só: cada um traz a sua cópia da fonte
        parte = pymupdf.open()
        pagina = parte.new_page()
        pagina.insert_font(fontname="F0", fontfile=str(inventada.NORMAL))
        pagina.insert_text((60, 120), frase, fontname="F0", fontsize=10)
        partes.append(parte)
    documento = partes[0]
    documento.insert_pdf(partes[1])
    _estragar(documento, [1], "ê,9Ó")
    documento = pymupdf.open(stream=documento.tobytes(), filetype="pdf")
    assert "Presid ncia" in pymupdf.open(stream=documento.tobytes(), filetype="pdf")[1].get_text()
    linhas = [i.simples.strip() for i in pdf.ler(documento).itens if not i.figura]
    assert linhas == [frase, frase]
    assert letras_perdidas.devolver(documento) == 0  # já consertado


def test_letras_conhecidas_da_fonte_e_espaco_de_verdade():
    sabida = letras_perdidas.conhecidas()["Calibri"]
    assert "".join(sabida[n] for n in (28, 272, 286, 289, 853, 1012)) == "Eceê,8"
    assert all(3 not in t for t in letras_perdidas.conhecidas().values())
