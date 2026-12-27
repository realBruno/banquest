"""A prova que veio com defeito na impressão ou no arquivo: número trocado, colado, repetido ou que falta; aviso partido em duas
linhas; caso clínico que serve a várias questões; colunas que se encostam. A leitura precisa achar todas as questões mesmo assim.

Provas inventadas, desenhadas aqui mesmo.
"""

import pymupdf
import pytest

from programa.fontes import ceps, fgv, ifsp
from programa.regras import escondido, pdf, recortes

LARGO = "A horta de Vila Inventada fica atrás da escola, e cada turma cuida de um canteiro"


def _desenhar(linhas, x=43, folha=None, y=60, documento=None):
    """Cada linha é um texto; "**" no começo é negrito, "" é um respiro, "@" troca de folha e "~" é uma figura."""
    documento = documento or pymupdf.open()
    folha = folha or documento.new_page()
    for linha in linhas:
        if linha == "@" or y > 770:
            folha, y = documento.new_page(), 60
            if linha == "@":
                continue
        if linha == "~":
            folha.draw_rect(pymupdf.Rect(x, y, x + 120, y + 50), fill=(0.6, 0.7, 0.9))
            folha.draw_line((x, y), (x + 120, y + 50))
            y += 66
            continue
        if linha.startswith("**") and "|" in linha:  # "**7.|O resto da linha não é negrito"
            numero, linha = linha[2:].split("|")
            folha.insert_text((x, y), numero, fontsize=10, fontname="hebo")
            folha.insert_text((x + pymupdf.get_text_length(numero + " ", "hebo", 10), y), linha, fontsize=10, fontname="helv")
            y += 14
            continue
        negrito = linha.startswith("**")
        if linha:
            folha.insert_text((x, y), linha[2:] if negrito else linha, fontsize=10, fontname="hebo" if negrito else "helv")
        y += 14
    return documento


def _q(n, numero=None, enunciado=None, alternativas=5):
    numero = f"**{n}" if numero is None else numero
    texto = [enunciado or f"Qual é a resposta certa da pergunta inventada de número {n}?"]
    return [*([numero] if numero else []), *texto, *[f"({letra}) a resposta {letra.lower()} da questão {n}." for letra in "ABCDE"[:alternativas]], ""]


def _ler(tmp_path, linhas, **mais):
    caminho = tmp_path / "prova.pdf"
    _desenhar(linhas, **mais).save(caminho)
    return fgv.ler_prova(caminho)


def _numeros(lida):
    return [q["numero"] for q in lida["questoes"]]


def _uma(lida, n):
    return next(q for q in lida["questoes"] if q["numero"] == n)


def _seguidas(de, ate):
    return [linha for n in range(de, ate + 1) for linha in _q(n)]


# O número da questão


def test_numero_colado_no_fim_da_alternativa_anterior(tmp_path):
    caminho, documento = tmp_path / "prova.pdf", _desenhar(_seguidas(1, 3))
    folha = documento[0]
    ultima = max((w for w in folha.get_text("words") if w[4] == "3."), key=lambda w: w[3])
    folha.insert_text((ultima[2], ultima[3] - 2.5), "4", fontsize=10, fontname="hebo")
    _desenhar(_q(4, numero=""), folha=folha, y=ultima[3] + 12, documento=documento)
    _desenhar(_seguidas(5, 10), documento=documento)
    documento.save(caminho)
    lida = fgv.ler_prova(caminho)
    assert _numeros(lida) == list(range(1, 11))
    assert _uma(lida, 3)["alternativas"][4] == "a resposta e da questão 3."
    assert _uma(lida, 4)["enunciado"].startswith("Qual é a resposta certa da pergunta inventada de número 4?")


def test_codigo_interno_no_lugar_do_numero(tmp_path):
    lida = _ler(tmp_path, [*_seguidas(1, 5), *_q(6, numero="**NMXY002_03"), *_seguidas(7, 12)])
    assert _numeros(lida) == list(range(1, 13))
    assert "NMXY" not in str(lida["questoes"])


@pytest.mark.parametrize("impressos", [[1, 2, 3, 4, 5, 7, 7, 8, 9, 10], [1, 2, 3, 4, 5, 6, 7, 3, 9, 10]])
def test_questao_n_com_o_numero_errado(tmp_path, impressos):
    lida = _ler(tmp_path, [linha for certo, n in enumerate(impressos, 1) for linha in _q(certo, numero=f"**QUESTÃO {n:02d}")])
    assert _numeros(lida) == list(range(1, 11))
    assert all(f"número {q['numero']}?" in q["enunciado"] for q in lida["questoes"])


def test_questao_n_que_a_prova_nao_imprimiu(tmp_path):
    lida = _ler(tmp_path, [linha for n in range(1, 13) if n != 6 for linha in _q(n, numero=f"**QUESTÃO {n}")])
    assert _numeros(lida) == [n for n in range(1, 13) if n != 6]


def test_numero_trocado_na_linha_do_enunciado(tmp_path):
    """"37.", "30.", "39.": o do meio é a 38."""
    def linhas(certo, n):
        return _q(certo, numero="", enunciado=f"**{n}.|Qual é a pergunta inventada de número {certo}?")
    lida = _ler(tmp_path, [l for certo, n in enumerate([1, 2, 3, 4, 5, 1, 7, 8, 9, 10], 1) for l in linhas(certo, n)])
    assert _numeros(lida) == list(range(1, 11))
    assert "número 6?" in _uma(lida, 6)["enunciado"]


def test_numero_na_mesma_linha_colado_no_enunciado_em_negrito(tmp_path):
    lida = _ler(tmp_path, [l for n in range(1, 9) for l in _q(n, numero="", enunciado=f"**{n}.Qual é a pergunta inventada {n}?" if n > 4 else f"**{n}.|Qual é a pergunta inventada {n}?")])  # fmt: skip
    assert _numeros(lida) == list(range(1, 9))


def test_o_fim_do_aviso_nao_e_o_numero_da_primeira_questao(tmp_path):
    lida = _ler(tmp_path, ["**Leia o texto a seguir para responder às questões de 01 a", "**08.", "", LARGO, "e escolhe o que vai plantar.", "", *_seguidas(1, 9)])  # fmt: skip
    assert _numeros(lida) == list(range(1, 10))


# O aviso e o texto de apoio


@pytest.mark.parametrize("aviso,dele", [
    (["**Leia o texto a seguir e responda às questões de", "**01 a 03."], [1, 2, 3]),
    (["**Leia o texto a seguir e responda às questões 1, 2 e 3."], [1, 2, 3]),
    (["**Lea el texto siguiente y conteste las preguntas 1 y 2."], [1, 2]),
])  # fmt: skip
def test_aviso_partido_em_lista_ou_em_espanhol(tmp_path, aviso, dele):
    lida = _ler(tmp_path, [*aviso, "", LARGO, "e escolhe o que vai plantar no começo do ano.", "", *_seguidas(1, 8)])
    com_texto = [q["numero"] for q in lida["questoes"] if q["texto"] is not None]
    assert com_texto == dele
    assert "horta de Vila Inventada" in str(lida["textos"][str(_uma(lida, 1)["texto"])] if str(_uma(lida, 1)["texto"]) in lida["textos"] else lida["textos"])


def test_caso_para_varias_questoes_nao_fica_so_na_primeira(tmp_path):
    caso = ["**Caso clínico 1 para responder às questões de 3 a 5.", "Uma paciente inventada, de 40 anos, chega ao posto com febre e dor de cabeça", "há três dias, sem outras queixas."]  # fmt: skip
    lida = _ler(tmp_path, [*_seguidas(1, 2), *caso, "", *_seguidas(3, 9)])
    assert [q["numero"] for q in lida["questoes"] if q["texto"] is not None] == [3, 4, 5]
    assert "paciente inventada" not in "".join(q["enunciado"] for q in lida["questoes"])


# As alternativas


def test_duas_alternativas_na_mesma_linha(tmp_path):
    linhas = [*_seguidas(1, 2), "**3", "Quantos canteiros a horta inventada tem?", "(A) 1. (B) 2.", "(C) 3.", "(D) 4. (E) 5.", "", *_seguidas(4, 8)]
    assert _uma(_ler(tmp_path, linhas), 3)["alternativas"] == ["1.", "2.", "3.", "4.", "5."]


def test_alternativa_igual_no_pe_de_varias_paginas_nao_e_rodape(tmp_path):
    documento = pymupdf.open()
    for n in range(1, 7):
        folha = documento.new_page()
        for k, linha in enumerate([f"{n}. Julgue os itens da pergunta inventada {n}.", "a) Somente o item I está correto.", "b) Somente o item II está correto."]):
            folha.insert_text((43, 780 + 12 * k), linha, fontsize=10, fontname="hebo" if k == 0 else "helv")
    lidas = pdf.ler(documento)
    assert sum("Somente o item II" in i.simples for i in lidas.itens if not i.figura) == 6


def test_letra_a_sozinha_no_alto_das_paginas_nao_e_cabecalho():
    class Linha:
        figura = False

        def __init__(self, pagina, texto):
            self.pagina, self.simples, self.texto, self.y0 = pagina, texto, texto, 40
    itens = [Linha(p, t) for p in range(6) for t in ("(A)", "PROCESSO SELETIVO INVENTADO")]
    assert not any("(A)" in c for c in map(str, ceps._cabecalhos(itens)))


def test_ifsp_enunciado_todo_em_negrito_com_o_numero_colado(tmp_path):
    caminho = tmp_path / "prova.pdf"
    linhas = [l for n in range(1, 9) for l in [f"**{n}.{'' if n % 2 else ' '}De acordo com a regra inventada {n}, é certo:", *[f"{letra}) a resposta {letra} da {n}." for letra in "abcde"], ""]]  # fmt: skip
    _desenhar(linhas).save(caminho)
    lida = fgv.ler_prova(caminho, None, ifsp._ajustar)
    assert _numeros(lida) == list(range(1, 9)) and all(len(q["alternativas"]) == 5 for q in lida["questoes"])


# As colunas


def test_figuras_que_se_encostam_no_vao_das_colunas_sao_duas():
    documento = pymupdf.open()
    folha = documento.new_page()
    meio = folha.rect.width / 2
    for x in (43, meio + 8):
        for k in range(12):
            folha.insert_text((x, 80 + 13 * k), "uma linha inventada que ocupa a coluna quase", fontsize=10)
    foto = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 20), False)
    for tom, (x0, x1) in enumerate(((60, meio - 1), (meio + 1, 540))):
        foto.set_rect(foto.irect, (90 + 80 * tom, 120, 200))
        folha.insert_image(pymupdf.Rect(x0, 300, x1, 400), pixmap=foto, keep_proportion=False)
    figuras = [i for i in pdf.ler(documento).itens if i.figura]
    assert len(figuras) == 2
    assert {i.coluna for i in figuras} == {0, 1}


def test_numero_da_questao_de_largura_inteira_embaixo_das_colunas(tmp_path):
    documento = pymupdf.open()
    folha = documento.new_page()
    meio = folha.rect.width / 2
    for x, n in ((43, 1), (meio + 12, 2)):
        folha.insert_text((x, 60), str(n), fontsize=10, fontname="hebo")
        for k in range(10):
            folha.insert_text((x, 76 + 13 * k), f"linha {k} do enunciado inventado da questão {n}, bem", fontsize=9)
        for k, letra in enumerate("ABCDE"):
            folha.insert_text((x, 210 + 13 * k), f"({letra}) a resposta {letra.lower()} da questão {n}.", fontsize=9)
    folha.insert_text((43, 300), "3", fontsize=10, fontname="hebo")
    for k in range(3):
        folha.insert_text((43, 316 + 13 * k), "A questão três ocupa a largura toda da página, porque traz um gráfico grande que não cabe em uma coluna só.", fontsize=9)
    for k, letra in enumerate("ABCDE"):
        folha.insert_text((43, 360 + 13 * k), f"({letra}) a resposta {letra.lower()} da questão 3.", fontsize=9)
    documento.save(tmp_path / "prova.pdf")
    lida = fgv.ler_prova(tmp_path / "prova.pdf")
    assert _numeros(lida) == [1, 2, 3]
    assert "largura toda" in _uma(lida, 3)["enunciado"] and "largura toda" not in str(_uma(lida, 2))


# O sinal da versão do caderno e o texto escondido


def test_sinal_da_versao_no_pe_da_pagina_nao_entra_na_questao():
    documento = pymupdf.open()
    for n in range(4):
        folha = documento.new_page()
        folha.insert_text((43, 60), f"Uma linha inventada da página {n}.", fontsize=10)
        folha.insert_htmlbox(pymupdf.Rect(300, 785, 330, 805), "Ш")
    assert not any("Ш" in i.simples for i in pdf.ler(documento).itens if not i.figura)


def test_etiqueta_do_rascunho_nao_entra_na_linha_ao_lado():
    documento = pymupdf.open()
    folha = documento.new_page()
    folha.insert_text((43, 60), "Acerca dos canteiros inventados, julgue os itens", fontsize=10)
    folha.insert_text((304, 60), "Espaço livre", fontsize=10)
    folha.insert_text((43, 74), "a seguir.", fontsize=10)
    assert [i.simples.strip() for i in pdf.ler(documento).itens if not i.figura] == ["Acerca dos canteiros inventados, julgue os itens", "a seguir."]


def _com_actualtext(paginas):
    """Um PDF em que o "ActualText" vazio cobre parte da página."""
    documento = pymupdf.open()
    for coberto in paginas:
        folha = documento.new_page()
        folha.insert_text((43, 60), "Esta linha inventada todos leem.", fontsize=10)
        folha.insert_text((43, 90), "Esta outra linha inventada o arquivo esconde.", fontsize=10)
        if coberto:
            xref = folha.get_contents()[-1]
            documento.update_stream(xref, b"/Span <</ActualText ()>> BDC\n" + documento.xref_stream(xref) + b"\nEMC\n")
    return pymupdf.open("pdf", documento.tobytes())


def test_texto_que_o_actualtext_esconde_aparece():
    documento = _com_actualtext([False, True])
    assert not escondido.esconde(documento[0]) and escondido.esconde(documento[1])
    assert "o arquivo esconde" in documento[1].get_text()
    assert "o arquivo esconde" in " ".join(i.simples for i in pdf.ler(documento).itens if not i.figura and i.pagina == 1)


# O recorte da prova impressa


def _lida_com_buraco(tmp_path, linhas_da_3, quantas=5):
    caminho = tmp_path / "prova.pdf"
    _desenhar([*_seguidas(1, 2), *linhas_da_3, *_seguidas(4, 8)]).save(caminho)
    lida = fgv.ler_prova(caminho)
    lida["gabarito"] = {"tipo": "definitivo", "respostas": {str(n): "A" for n in range(1, 9)}}
    guardadas = []

    def guardar(png):
        guardadas.append(png)
        return f"{len(guardadas)}.png"
    return lida, recortes.completar(lida, caminho, "inventada", guardar), guardadas


def test_alternativas_que_sao_desenhos_entram_com_a_imagem_da_prova(tmp_path):
    lida, mudaram, guardadas = _lida_com_buraco(tmp_path, ["**3.", "Qual destas placas inventadas manda parar?", *[l for letra in "ABCDE" for l in (f"({letra})", "~")]])  # fmt: skip
    q = _uma(lida, 3)
    assert mudaram == 1 and len(guardadas) >= 1 and guardadas[0].startswith(b"\x89PNG")
    assert q["recorte"] and q["alternativas"][0] == "Alternativa A da figura" and len(q["alternativas"]) == 5
    assert q["enunciado"].startswith("Qual destas placas inventadas manda parar?") and "[figura 1]" in q["enunciado"]
    assert _numeros(lida) == list(range(1, 9))


def test_alternativas_com_as_letras_dentro_da_figura(tmp_path):
    caminho = tmp_path / "prova.pdf"
    documento = _desenhar([*_seguidas(1, 2), "**3.", "Quanto vale a integral inventada?", *[""] * 9, *_seguidas(4, 8)])
    folha = documento[0]
    y = folha.search_for("Quanto vale")[0].y1 + 6
    figura = pymupdf.open()
    papel = figura.new_page(width=120, height=100)
    for k, letra in enumerate("abcde"):
        papel.insert_text((4, 16 + 18 * k), f"{letra}) {k} metros", fontsize=11)
    folha.insert_image(pymupdf.Rect(43, y, 163, y + 100), stream=papel.get_pixmap().tobytes("png"))
    documento.save(caminho)
    lida = fgv.ler_prova(caminho)
    lida["gabarito"] = {"tipo": "definitivo", "respostas": {str(n): "A" for n in range(1, 9)}}
    assert recortes.completar(lida, caminho, "inventada", lambda png: "figura.png") == 1
    q = _uma(lida, 3)
    assert q["recorte"] and q["imagens"] == ["figura.png"] and len(q["alternativas"]) == 5


def test_questao_completa_nao_ganha_recorte(tmp_path):
    lida, mudaram, guardadas = _lida_com_buraco(tmp_path, _q(3))
    assert mudaram == 0 and guardadas == [] and not any(q.get("recorte") for q in lida["questoes"])


def test_letra_repetida_na_impressao(tmp_path):
    lida, mudaram, guardadas = _lida_com_buraco(tmp_path, ["**3", "Quais itens da lista inventada estão certos?", "(A) I e V.", "(B) I e III.", "(C) II e III.", "(C) IV e V.", "(E) III e V.", ""])  # fmt: skip
    assert _uma(lida, 3)["alternativas"] == ["I e V.", "I e III.", "II e III.", "IV e V.", "III e V."] and guardadas == []


def test_questao_que_a_prova_imprimiu_com_uma_alternativa_a_menos(tmp_path):
    from programa.regras import bancas
    lida, _, guardadas = _lida_com_buraco(tmp_path, _q(3, alternativas=4))
    q = _uma(lida, 3)
    assert q["so_estas"] and len(q["alternativas"]) == 4 and guardadas == []
    aceitas, problemas = bancas.conferir({**lida, "com_texto": True, "ano": 2025})
    assert [a["numero"] for a in aceitas] == list(range(1, 9)) and problemas == []


# O Cebraspe


def _item_do_cebraspe(tmp_path, desenhar):
    from programa.fontes import cebraspe

    documento = pymupdf.open()
    folha = documento.new_page()
    desenhar(folha, documento)
    documento.save(tmp_path / "caderno.pdf")
    lida = cebraspe.ler_prova(tmp_path / "caderno.pdf", list(range(1, 9)), recortar=lambda d, f: "figura.png")
    return {q["numero"]: q for q in lida["questoes"]}, lida["textos"]


def _itens(folha, de, ate, y, x=28):
    for n in range(de, ate + 1):
        folha.insert_text((x, y), str(n), fontsize=9, fontname="hebo")
        folha.insert_text((x + 18, y), f"A horta inventada de número {n} tem couve.", fontsize=10)
        y += 26
    return y


def test_resultado_prometido_pelo_item_fica_com_ele(tmp_path):
    def desenhar(folha, _):
        folha.insert_text((28, 60), "Acerca das hortas inventadas, julgue os itens.", fontsize=10)
        y = _itens(folha, 1, 4, 80)
        folha.insert_text((28, y), "5", fontsize=9, fontname="hebo")
        folha.insert_text((46, y), "O comando inventado mostra o resultado a seguir.", fontsize=10)
        folha.insert_text((120, y + 14), "canteiro couve", fontsize=10)
        folha.insert_text((120, y + 26), "1 12", fontsize=10)
        folha.draw_line((28, y + 38), (290, y + 38))
        folha.insert_text((28, y + 56), "A respeito de couves inventadas, julgue os itens.", fontsize=10)
        _itens(folha, 6, 8, y + 76)
    questoes, textos = _item_do_cebraspe(tmp_path, desenhar)
    assert questoes[5]["enunciado"].endswith("canteiro couve 1 12") or questoes[5]["enunciado"].endswith("canteiro couve\n1 12")
    assert "canteiro" not in str(textos)


def _provas_de_casos(folha, _):
    for k, linha in enumerate((
        "    Joana, dona de uma horta inventada, resolveu plantar no quintal", "couve, alface e um pé de jiló, e regou tudo duas vezes por dia.",
        "Com base nessa situação hipotética, julgue os itens a seguir.")):  # fmt: skip
        folha.insert_text((46 if k == 0 else 28, 60 + 12 * k), linha.strip(), fontsize=10)
    y = _itens(folha, 1, 3, 104)
    folha.insert_text((28, y), "Ainda com relação à situação hipotética anterior, julgue os itens.", fontsize=10)
    y = _itens(folha, 4, 5, y + 18)
    folha.insert_text((28, y), "Acerca da edição de textos em hortas inventadas, julgue os itens.", fontsize=10)
    _itens(folha, 6, 8, y + 18)


def test_primeira_linha_do_paragrafo_com_recuo_nao_se_separa_do_resto(tmp_path):
    questoes, textos = _item_do_cebraspe(tmp_path, _provas_de_casos)
    caso = textos[questoes[1]["texto"]][0]
    assert "no quintal couve, alface" in caso and "\n\n" not in caso


def test_o_caso_vale_de_novo_so_quando_o_comando_fala_dele(tmp_path):
    questoes, textos = _item_do_cebraspe(tmp_path, _provas_de_casos)
    de_novo, outro = textos[questoes[4]["texto"]][0], textos[questoes[6]["texto"]][0]
    assert "Joana" in de_novo and "um pé de jiló" in de_novo and "Ainda com relação" in de_novo
    assert outro == "Acerca da edição de textos em hortas inventadas, julgue os itens."


def test_codigo_interno_antes_do_texto_novo_fecha_o_item(tmp_path):
    def desenhar(folha, documento):
        folha.insert_text((28, 60), "Acerca das hortas inventadas, julgue os itens.", fontsize=10)
        _itens(folha, 1, 5, 80)
        outra = documento.new_page()
        outra.insert_text((47, 60), "999CB101000000", fontsize=10)
        outra.insert_text((56, 74), "Uma horta inventada cresce", fontsize=10)
        outra.insert_text((28, 88), "ao lado da escola inventada, julgue os itens.", fontsize=10)
        _itens(outra, 6, 8, 110)
    questoes, textos = _item_do_cebraspe(tmp_path, desenhar)
    assert questoes[5]["enunciado"] == "A horta inventada de número 5 tem couve."
    assert "999CB" not in str(textos) and "cresce" in str(textos)


def test_sinais_sem_nome_so_viram_espaco_quando_sao_espacos():
    class Pagina:
        def __init__(self, texto):
            self.texto = texto

        def get_text(self, modo):
            return self.texto

    def ler(texto):
        blocos = [{"lines": [{"spans": [{"text": texto}]}]}]
        pdf._espacos_sem_nome(Pagina(texto), blocos)
        return blocos[0]["lines"][0]["spans"][0]["text"]
    assert ler("uma\x03horta\x03" * 12) == "uma horta " * 12
    formula = "\x03\x07\x1a" * 12
    assert ler(formula) == formula


def test_ifsp_enunciado_em_negrito_com_a_formula_fora_do_negrito(tmp_path):
    caminho = tmp_path / "prova.pdf"
    linhas = []
    for n in range(1, 9):
        linhas += [f"**{n}. Considere a função inventada** f(x) = {n}x" if n % 2 else f"**{n}. De acordo com a regra inventada {n},**", "**assinale o que é certo:**"]
        linhas += [*[f"{letra}) a resposta {letra} da {n}." for letra in "abcde"], ""]
    _desenhar(linhas).save(caminho)
    lida = fgv.ler_prova(caminho, None, ifsp._ajustar)
    assert _numeros(lida) == list(range(1, 9)) and all(len(q["alternativas"]) == 5 for q in lida["questoes"])
    assert not any("**" in q["enunciado"] for q in lida["questoes"])  # tudo em negrito não destaca nada


def test_numero_da_questao_impresso_por_cima_de_outro():
    documento = pymupdf.open()
    folha = documento.new_page()
    for k, y in enumerate((100, 200, 300), 1):
        for n in (1, k):  # "Questão 01", o modelo, e por cima dele o número certo
            folha.insert_text((60, y), f"Questão {n:02d}", fontname="hebo", fontsize=12)
        folha.insert_text((60, y + 20), f"O que diz a regra inventada {k}?", fontsize=10)
    titulos = [i.simples.strip() for i in pdf.ler(documento).itens if i.simples.startswith("Questão")]
    assert titulos == ["Questão 01", "Questão 02", "Questão 03"]
