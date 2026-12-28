"""O PDF que traz o número do desenho no lugar da letra ("QmR" é "não"). As frases são inventadas."""

import pymupdf

from programa.regras import leitor, lote
from programa.regras.letras_trocadas import _LETRAS, _LETRAS_DE_IMPRESSORA, consertar, trocada

FRASE = "O sineiro da vila não toca o sino, e as crianças pedem que ele volte para a torre às 7 horas."


def _numeros(texto, letras=_LETRAS):
    volta = {letra: n for n, letra in reversed(letras.items())}
    return [volta[c] for c in texto]


def _fonte(documento, nome, numeros=None, largura=500):
    """Uma fonte sem a tabela de letras. `numeros`: os desenhos de uma fonte de impressora, um por código, a partir do 1."""
    descricao, fonte, arquivo = documento.get_new_xref(), documento.get_new_xref(), ""
    if "+" in nome:  # com os desenhos dentro do PDF, sejam quais forem: sem eles, o leitor de PDF troca a fonte por outra e acerta as letras
        desenhos = documento.get_new_xref()
        documento.update_object(desenhos, "<<>>")
        documento.update_stream(desenhos, pymupdf.Font("cjk").buffer)
        arquivo = f"/FontFile2 {desenhos} 0 R"
    documento.update_object(descricao, f"<</Type/FontDescriptor/FontName/{nome}/Flags 4/FontBBox[0 -200 1000 900]/ItalicAngle 0/Ascent 900/Descent -200/CapHeight 700/StemV 80{arquivo}>>")
    if numeros:
        nomes, larguras = " ".join(f"/G{n:02X}" for n in numeros), " ".join([str(largura)] * len(numeros))
        documento.update_object(fonte, f"<</Type/Font/Subtype/Type1/BaseFont/{nome}/FirstChar 1/LastChar {len(numeros)}/Widths[{larguras}]/FontDescriptor {descricao} 0 R"
                                       f"/Encoding<</Type/Encoding/Differences[1 {nomes}]>>>>")  # fmt: skip
        return fonte
    dentro = documento.get_new_xref()
    documento.update_object(dentro, f"<</Type/Font/Subtype/CIDFontType2/BaseFont/{nome}/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>"
                                    f"/DW 500/FontDescriptor {descricao} 0 R>>")  # fmt: skip
    documento.update_object(fonte, f"<</Type/Font/Subtype/Type0/BaseFont/{nome}/Encoding/Identity-H/DescendantFonts[{dentro} 0 R]>>")
    return fonte


def _pdf(*linhas):
    """Uma página com estas linhas: ("TimesNewRomanPSMT", [números]) ou ("impressora", [números]) ou (None, "texto comum")."""
    documento = pymupdf.open()
    pagina = documento.new_page()
    pagina.insert_text((40, 30), "Caderno 1")
    fontes, comandos = [], []
    for k, (nome, conteudo, *largura) in enumerate(linhas):
        y = 760 - 20 * k
        if nome is None:
            pagina.insert_text((40, 842 - y), conteudo, fontsize=8)
            continue
        if nome == "impressora":
            desenhos = sorted(set(conteudo))
            fontes.append((f"L{k}", _fonte(documento, f"MSTT{k}", desenhos, *largura)))
            texto = "".join(f"{desenhos.index(n) + 1:02X}" for n in conteudo)
        else:
            fontes.append((f"L{k}", _fonte(documento, nome)))
            texto = "".join(f"{n:04X}" for n in conteudo)
        comandos.append(f"BT /L{k} 8 Tf 40 {y} Td <{texto}> Tj ET")
    recursos = documento.xref_get_key(pagina.xref, "Resources")
    dono, prefixo = (int(recursos[1].split()[0]), "Font") if recursos[0] == "xref" else (pagina.xref, "Resources/Font")
    for apelido, xref in fontes:
        documento.xref_set_key(dono, f"{prefixo}/{apelido}", f"{xref} 0 R")
    pagina.wrap_contents()
    conteudos = pagina.get_contents()
    documento.update_stream(conteudos[-1], documento.xref_stream(conteudos[-1]) + ("\n" + "\n".join(comandos)).encode())
    return documento.tobytes()


def _linhas(documento):
    return [l.strip() for l in documento[0].get_text(flags=pymupdf.TEXT_PRESERVE_WHITESPACE).splitlines() if l.strip()]


def test_a_fonte_ganha_de_volta_a_tabela_de_letras():
    aberto = pymupdf.open(stream=_pdf((None, "A torre."), ("QWERTY+TimesNewRomanPSMT", _numeros(FRASE))), filetype="pdf")
    assert FRASE not in _linhas(aberto)
    assert "\ufffd" in "".join(_linhas(aberto))
    assert _linhas(consertar(aberto)) == ["Caderno 1", "A torre.", FRASE]


def test_o_leitor_e_a_conferencia_abrem_o_pdf_ja_consertado():
    conteudo = _pdf(("TimesNewRomanPSMT", _numeros(FRASE)))
    assert FRASE in _linhas(leitor.abrir(conteudo))
    assert FRASE in _linhas(leitor.desdobrar(pymupdf.open(stream=conteudo, filetype="pdf")))


def test_fonte_de_impressora_antiga():
    frase = "O sineiro não toca – para ele, a REGIÃO da torre é das crianças."
    aberto = pymupdf.open(stream=_pdf(("impressora", _numeros(frase, _LETRAS_DE_IMPRESSORA))), filetype="pdf")
    assert frase not in _linhas(aberto)
    assert _linhas(consertar(aberto)) == ["Caderno 1", frase]


def test_pouco_texto_basta_numa_fonte_de_costume():
    pouco = "II. eficiência do sineiro"
    assert _linhas(consertar(pymupdf.open(stream=_pdf(("CourierNewPSMT", _numeros(pouco))), filetype="pdf"))) == ["Caderno 1", pouco]
    # Noutra fonte, só quando a do resto do documento já se confirmou.
    linhas = ("Tahoma", _numeros("CONHECIMENTOS DA VILA")), ("Verdana", _numeros("07. "))
    sozinhas = pymupdf.open(stream=_pdf(*linhas), filetype="pdf")
    assert consertar(sozinhas) is sozinhas
    juntas = consertar(pymupdf.open(stream=_pdf(("ArialMT", _numeros(FRASE)), *linhas), filetype="pdf"))
    assert _linhas(juntas) == ["Caderno 1", FRASE, "CONHECIMENTOS DA VILA", "07."]


def test_o_sinal_de_igual_nao_vira_espaco():
    aberto = consertar(pymupdf.open(stream=_pdf(("ArialMT", _numeros(FRASE)), ("ArialMT", _numeros("sinos = 2 + 3")), ("ArialMT", [55, 999, 68])), filetype="pdf"))
    assert _linhas(aberto)[2] == "sinos = 2 + 3"
    assert _linhas(aberto)[3] == "T\ufffda"  # o desenho que a lista não conhece fica como ilegível, e não como outra letra


def test_nao_mexe_no_pdf_que_se_le_nem_no_de_outra_ordem():
    certo = pymupdf.open(stream=_pdf((None, FRASE)), filetype="pdf")
    assert consertar(certo) is certo
    # Desenhos numerados na ordem em que aparecem: esta lista não serve.
    em_ordem = {c: n for n, c in enumerate(dict.fromkeys(FRASE), 3)}
    outro = pymupdf.open(stream=_pdf(("TimesNewRomanPSMT", [em_ordem[c] for c in FRASE * 3])), filetype="pdf")
    assert consertar(outro) is outro
    simbolos = pymupdf.open(stream=_pdf(("Wingdings-Regular", _numeros(FRASE))), filetype="pdf")
    assert consertar(simbolos) is simbolos


def test_o_que_conta_como_letra_trocada():
    assert trocada("".join(map(chr, _numeros(FRASE))), FRASE)
    assert not trocada(FRASE, "".join(_LETRAS.get(ord(c), "\ufffd") for c in FRASE))
    # Uma palavra comum que aparece por acaso no meio do texto trocado não esconde a troca.
    assert trocada("".join(map(chr, _numeros(FRASE))) + " Do", FRASE + " a`")
    assert not trocada("07.", "07.") and not trocada("", "")


def test_a_fonte_que_so_tem_sinais():
    """O texto se lê; só os sinais vêm noutra fonte, a de símbolos, e sem a tabela eles somem."""
    aberto = pymupdf.open(stream=_pdf((None, "o sino toca"), ("impressora", [16]), ("impressora", [32]), ("impressora", [14, 31, 33]), ("impressora", [120])), filetype="pdf")
    assert _linhas(consertar(aberto)) == ["Caderno 1", "o sino toca", "–", "=", "+<>", "•"]


def test_a_linha_pontilhada_da_lacuna_nao_vira_algarismo():
    aberto = pymupdf.open(stream=_pdf((None, "o sino"), ("impressora", [16]), ("impressora", [21, 21])), filetype="pdf")
    assert _linhas(consertar(aberto))[:3] == ["Caderno 1", "o sino", "–"] and "22" not in _linhas(consertar(aberto))


def test_o_igual_sozinho_se_conhece_pela_largura():
    igual = pymupdf.open(stream=_pdf((None, "sineiro"), ("impressora", [32], 549)), filetype="pdf")
    assert _linhas(consertar(igual))[-1] == "="
    espaco = pymupdf.open(stream=_pdf((None, "sineiro"), ("impressora", [32], 250)), filetype="pdf")
    assert consertar(espaco) is espaco


def test_fonte_numerada_desde_o_um_nao_e_de_sinais():
    aberto = pymupdf.open(stream=_pdf((None, "sineiro"), ("impressora", [1, 2, 3, 14, 16]), ("impressora", [16])), filetype="pdf")
    assert consertar(aberto) is aberto


def test_o_conserto_nao_muda_a_identidade_da_prova(monkeypatch):
    """A assinatura diz se a prova já está no programa: tem de ser a de antes do conserto."""
    conteudo = _pdf((None, FRASE), (None, FRASE), (None, FRASE), ("ArialMT", _numeros(FRASE)), ("impressora", [16, 32]))
    com = lote._assinatura(conteudo)
    monkeypatch.setattr("programa.regras.letras_trocadas.consertar", lambda documento: documento)
    assert com and lote._assinatura(conteudo) == com
