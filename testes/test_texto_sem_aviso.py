"""O texto de apoio impresso sem "Leia o texto a seguir" serve a todas as questões que o citam, e não só à primeira.

Provas inventadas, desenhadas aqui mesmo.
"""

import pymupdf

from programa.fontes import fgv
from programa.regras import pdf

FRASES = [
    "A biblioteca de Vila Inventada abre às nove horas, e na entrada um relógio sem",
    "ponteiros avisa os leitores de que ali o tempo é outro. Quem devolve um livro",
    "atrasado paga a multa em histórias: uma para cada dia. A bibliotecária anota",
    "todas num caderno azul, que já tem mais páginas do que qualquer livro da estante.",
    "Um dia o caderno sumiu, e a cidade inteira passou a semana contando de novo as",
    "histórias que tinha pago, para que ninguém pudesse dizer que a multa não valeu.",
]
ENGLISH = [
    "The library of Invented Village opens at nine, and at the door a clock without",
    "hands tells the readers that time is different in there. Whoever returns a book",
    "late pays the fine in stories: one for each day. The librarian writes them all",
    "down in a blue notebook that already has more pages than any book on the shelf.",
]


def _prova(caminho, partes, na_folha_seguinte=()):
    """`partes`: ("titulo"|"texto"|"aviso", linhas) ou (número, enunciado, alternativas)."""
    documento = pymupdf.open()
    folha, y = documento.new_page(), 60

    def escrever(linha, fonte="helv", tamanho=10, x=43):
        nonlocal folha, y
        if y > 760:
            folha, y = documento.new_page(), 60
        folha.insert_text((x, y), linha, fontsize=tamanho, fontname=fonte)
        y += tamanho * 1.25

    for k, parte in enumerate(partes):
        if k in na_folha_seguinte:
            folha, y = documento.new_page(), 60
        if parte[0] == "titulo":
            escrever(parte[1], "hebo", 13)
        elif parte[0] in ("texto", "aviso"):
            for linha in parte[1]:
                escrever(linha, "hebo" if parte[0] == "aviso" else "helv")
        else:
            numero, enunciado, alternativas = parte
            escrever(str(numero), "hebo")
            escrever(enunciado)
            for letra, alternativa in zip("ABCDE", alternativas):
                escrever(f"({letra}) {alternativa}")
        y += 14
    documento.save(caminho)
    return fgv.ler_prova(caminho)


def _questao(n, enunciado):
    return n, enunciado, [f"a resposta {letra} da questão {n}." for letra in "abcde"]


def _textos(lida):
    return {q["numero"]: q["texto"] for q in lida["questoes"]}


def test_texto_sem_aviso_serve_a_todas_que_o_citam(tmp_path):
    lida = _prova(tmp_path / "p.pdf", [
        ("titulo", "Língua Portuguesa"), ("texto", FRASES),
        _questao(1, "O relógio da entrada mostra que o tempo ali"), _questao(2, "No primeiro parágrafo do texto, a multa é"),
        _questao(3, "A palavra que tem o mesmo sentido de sumir é"), _questao(4, "O autor do texto trata o caderno como"),
        ("titulo", "Matemática das Nuvens"), _questao(5, "Quantas nuvens cabem num dia de sol?"),
    ])  # fmt: skip
    assert _textos(lida) == {1: 1, 2: 1, 3: 1, 4: 1, 5: None}
    assert lida["textos"][1][0].startswith("A biblioteca de Vila Inventada") and lida["textos"][1][0].endswith("a multa não valeu.")
    assert lida["questoes"][0]["enunciado"] == "O relógio da entrada mostra que o tempo ali"


def test_o_que_so_a_primeira_usa_continua_no_enunciado_dela(tmp_path):
    lida = _prova(tmp_path / "p.pdf", [
        ("titulo", "Matemática das Nuvens"), ("texto", FRASES),
        _questao(1, "Quantas horas a biblioteca fica aberta?"), _questao(2, "Quantas nuvens cabem num dia de sol?"), _questao(3, "Dois mais dois é"),
    ])  # fmt: skip
    assert _textos(lida) == {1: None, 2: None, 3: None} and not lida["textos"]
    assert lida["questoes"][0]["enunciado"].startswith("A biblioteca de Vila Inventada")


def test_o_texto_volta_depois_das_questoes_de_um_trecho(tmp_path):
    lida = _prova(tmp_path / "p.pdf", [
        ("titulo", "Língua Portuguesa"), ("texto", FRASES + FRASES),
        _questao(1, "Segundo o texto, a biblioteca"),
        ("aviso", ["Leia o trecho a seguir para responder às questões 2 e 3."]), ("texto", ["Quem devolve um livro atrasado paga a multa em histórias."]),
        _questao(2, "Nesse trecho, a multa é"), _questao(3, "Ainda nesse trecho, o livro é"),
        _questao(4, "No último parágrafo do texto, a cidade"), _questao(5, "Leia a frase a seguir: O sol saiu. No texto, ela"),
        _questao(6, "A palavra céu tem acento porque"),
    ])  # fmt: skip
    textos = _textos(lida)
    assert textos[1] == textos[4] is not None and textos[2] == textos[3] != textos[1]
    assert textos[5] is None and textos[6] is None  # uma traz a própria frase; a outra não cita texto


def test_aviso_em_ingles_e_em_espanhol():
    assert fgv._AVISO.search("READ TEXT II AND ANSWER QUESTIONS 41 TO 45") and fgv._alcance("READ TEXT II AND ANSWER QUESTIONS 41 TO 45", 41) == [41, 42, 43, 44, 45]
    assert fgv._AVISO.search("Read the following passage and answer questions 7 and 8.") and fgv._alcance("Read the passage and answer questions 7 and 8.", 7) == [7, 8]
    assert fgv._AVISO.search("Lea el texto siguiente y conteste las preguntas 11 a 13.") and fgv._alcance("conteste las preguntas 11 a 13", 11) == [11, 12, 13]
    assert not fgv._AVISO.search("Read the sentence below and choose the right option.")


def test_texto_em_ingles_sem_aviso(tmp_path):
    lida = _prova(tmp_path / "p.pdf", [
        ("titulo", "Língua Inglesa"), ("texto", ENGLISH + ENGLISH),
        _questao(1, "The clock at the door shows that"), _questao(2, "According to the passage, the fine is"), _questao(3, "In the text, the notebook is"),
    ])  # fmt: skip
    assert _textos(lida) == {1: 1, 2: 1, 3: 1}


def test_aviso_sem_texto_embaixo_nao_serve_a_prova_toda(tmp_path):
    lida = _prova(tmp_path / "p.pdf", [
        ("titulo", "Língua Espanhola"), ("texto", ["Lea el texto y conteste las preguntas:"]),
        *[_questao(n, f"La nube número {n} es") for n in range(1, 7)],
    ])  # fmt: skip
    assert set(_textos(lida).values()) == {None}


def test_texto_na_folha_antes_da_primeira_questao(tmp_path):
    def itens(capa, folha):
        documento = pymupdf.open()
        for linhas in (["Capa da prova"], capa, folha, ["1 Quantas nuvens?", "(A) uma", "(B) duas"]):
            pagina = documento.new_page()
            for k, linha in enumerate(linhas):
                pagina.insert_text((43, 90 + 13 * k), linha, fontsize=10)
        return pdf.ler(documento).itens

    longo = FRASES * 3
    lidos = itens(["O candidato deve assinar a folha de respostas."], longo)
    comeco = fgv.onde_comeca(lidos, 3)
    assert lidos[comeco].pagina == 2 and lidos[comeco].simples.startswith("A biblioteca")
    com_titulo = itens(["O candidato deve assinar a folha de respostas.", "LÍNGUA PORTUGUESA"] + longo, longo)
    assert com_titulo[fgv.onde_comeca(com_titulo, 3)].simples.strip() == "LÍNGUA PORTUGUESA"
    instrucoes = itens([], ["O candidato deve assinar a folha de respostas."] + longo)
    assert instrucoes[fgv.onde_comeca(instrucoes, 3)].pagina == 3


def test_caixa_em_volta_do_titulo_da_materia_nao_e_figura():
    documento = pymupdf.open()
    folha = documento.new_page()
    folha.insert_text((100, 118), "LÍNGUA PORTUGUESA", fontsize=11, fontname="hebo")
    for r in ((40, 100, 290, 101.5), (40, 126, 290, 127.5), (40, 100, 41.5, 127.5), (288.5, 100, 290, 127.5)):
        folha.draw_rect(pymupdf.Rect(r), color=None, fill=(0, 0, 0))
    for k, linha in enumerate(FRASES):
        folha.insert_text((43, 160 + 13 * k), linha, fontsize=10)
    lidos = pdf.ler(documento).itens
    assert not any(i.figura for i in lidos) and any("LÍNGUA PORTUGUESA" in i.simples for i in lidos)


def _lidas(linhas, numero):
    """As linhas numeradas na margem: `numero(k)` é o que está impresso à esquerda da linha k (ou None)."""
    documento = pymupdf.open()
    folha = documento.new_page()
    for k, linha in enumerate(linhas, 1):
        if numero(k):
            folha.insert_text((30, 100 + 13 * k), numero(k), fontsize=8)
        folha.insert_text((60, 100 + 13 * k), linha, fontsize=10)
    return pdf.juntar_linhas(pdf.sem_numeros_de_linha(pdf.ler(documento).itens))


def test_numero_da_linha_sai_do_meio_da_frase():
    todas = _lidas(FRASES * 2, lambda k: f"{k:02d}")
    assert "entrada um relógio sem ponteiros avisa os leitores" in todas
    assert "⁽⁵⁾ Um dia o caderno sumiu" in todas and "⁽¹⁰⁾" in todas and "04" not in todas and "⁽⁴⁾" not in todas
    de_cinco = _lidas(FRASES * 4, lambda k: str(k) if k % 5 == 0 else None)
    assert "⁽⁵⁾ Um dia o caderno sumiu" in de_cinco and "⁽²⁰⁾" in de_cinco and "20" not in de_cinco


def test_lista_numerada_e_programa_ficam_como_estao():
    lista = _lidas(["Considere as nuvens:", "1 branca", "2 cinza", "3 azul", "e diga qual delas chove."] + FRASES, lambda k: None)
    assert "1 branca" in lista and "3 azul" in lista
    documento = pymupdf.open()
    folha = documento.new_page()
    for k in range(1, 10):
        folha.insert_text((43, 100 + 13 * k), f"{k} Nuvem número {k}.", fontsize=10)
    lidos = pdf.ler(documento).itens
    assert "3 Nuvem" in pdf.juntar_linhas(pdf.sem_numeros_de_linha(lidos, de_apoio=False))
    programa = _lidas(["int nuvem = 1;", "while (nuvem < 9) {", "nuvem = nuvem + 1;", "}", "int chuva = 0;", "chuva = nuvem;", "return chuva;"], str)
    assert "2" in programa and "⁽⁵⁾" not in programa


def test_titulo_do_texto_fica_com_ele(tmp_path):
    lida = _prova(tmp_path / "p.pdf", [
        ("titulo", "LÍNGUA PORTUGUESA"), ("titulo", "O caderno azul"), ("texto", FRASES),
        _questao(1, "Segundo o texto, o caderno"), _questao(2, "No primeiro parágrafo do texto, a multa é"),
    ])  # fmt: skip
    assert lida["textos"][1][0].startswith("**O caderno azul**\nA biblioteca") and [q["secao"] for q in lida["questoes"]] == ["LÍNGUA PORTUGUESA"] * 2
