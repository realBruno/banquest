"""Leitor geral de provas em PDF (etapa 3), só com PDFs inventados."""

import pymupdf
import pytest

from programa.regras import leitor
from programa.regras.erros import ErroDeUso
from testes import pdf_inventado as inventado


def conteudo_de(r):
    return [(q["numero"], q["parte"], q["enunciado"], [a["texto"] for a in q["alternativas"]], q["texto"]) for q in r["questoes"]]


def test_uma_coluna_le_as_40_em_ordem_com_os_textos_certos():
    r = leitor.ler(inventado.prova(colunas=1))
    assert [q["numero"] for q in r["questoes"]] == list(range(1, 41))
    for q in r["questoes"]:
        assert q["enunciado"] == inventado.enunciado(q["numero"])
        assert [a["texto"] for a in q["alternativas"]] == inventado.alternativas(q["numero"])
        assert q["tipo"] == "multipla" and q["avisos"] == []


def test_duas_colunas_dao_as_mesmas_40():
    assert conteudo_de(leitor.ler(inventado.prova(colunas=2))) == conteudo_de(leitor.ler(inventado.prova(colunas=1)))


def test_capa_cabecalho_e_rodape_ficam_de_fora():
    r = leitor.ler(inventado.prova())
    tudo = " ".join(q["enunciado"] + " ".join(a["texto"] for a in q["alternativas"]) for q in r["questoes"])
    assert "Confira se o caderno" not in tudo and "Prefeitura de Vila Inventada" not in tudo and "Página" not in tudo


def test_texto_das_questoes_1_a_5_e_as_partes():
    r = leitor.ler(inventado.prova(colunas=2))
    assert len(r["textos"]) == 1
    texto = r["textos"][0]["conteudo"]
    assert texto.startswith("**A bandeira da praça**") and "armário de madeira" in texto
    assert [q["numero"] for q in r["questoes"] if q["texto"] == 0] == [1, 2, 3, 4, 5]
    partes = {q["numero"]: q["parte"] for q in r["questoes"]}
    assert partes[1] == partes[20] == "CONHECIMENTOS GERAIS" and partes[21] == partes[40] == "CONHECIMENTOS ESPECÍFICOS"


def test_cada_questao_sabe_de_onde_veio():
    conteudo = inventado.prova()
    r = leitor.ler(conteudo)
    documento = pymupdf.open(stream=conteudo, filetype="pdf")
    for q in (r["questoes"][0], r["questoes"][25]):
        assert q["origem"], q["numero"]
        o = q["origem"][0]
        dentro = documento[o["pagina"] - 1].get_textbox(pymupdf.Rect(o["x0"] - 1, o["y0"] - 1, o["x1"] + 1, o["y1"] + 1))
        assert f"{q['numero']}." in dentro and "(A)" in dentro


def test_questao_escrita_por_extenso_e_letras_minusculas():
    r = leitor.ler(inventado.prova(quantas=12, numero="questao", letras="a)", alternativas_por_questao=4))
    assert [q["numero"] for q in r["questoes"]] == list(range(1, 13))
    assert all(len(q["alternativas"]) == 4 for q in r["questoes"])
    assert r["questoes"][6]["alternativas"][0]["texto"] == "A bandeira 7 é de cor azul."


def test_seis_alternativas():
    r = leitor.ler(inventado.prova(quantas=8, alternativas_por_questao=6))
    assert all([a["texto"] for a in q["alternativas"]] == inventado.alternativas(q["numero"], 6) for q in r["questoes"])


def test_certo_ou_errado():
    r = leitor.ler(inventado.certo_errado(10))
    assert [q["numero"] for q in r["questoes"]] == list(range(1, 11))
    assert {q["tipo"] for q in r["questoes"]} == {"certo_errado"}
    assert r["questoes"][2]["enunciado"] == "A bandeira da cidade inventada número 3 é azul nos dias de festa."


def test_trecho_sem_dono_vai_para_o_enunciado_com_aviso():
    r = leitor.ler(inventado.prova(quantas=10, trecho_solto=8))
    q8 = r["questoes"][7]
    assert q8["enunciado"].startswith("Um parágrafo que ficou solto")
    assert q8["avisos"] and "trecho sem dono" in q8["avisos"][0]


def test_aviso_que_diz_a_lei_das_questoes_e_o_texto_delas():
    aviso = "Atenção: As questões de números 7 à 9 referem-se à Lei Municipal no 12 de Vila Inventada, que trata das bandeiras da praça central."
    r = leitor.ler(inventado.prova(quantas=12, aviso_na=(7, aviso)))
    ligadas = {q["texto"] for q in r["questoes"] if q["numero"] in (7, 8, 9)}
    assert len(ligadas) == 1 and None not in ligadas
    assert r["textos"][ligadas.pop()]["conteudo"] == aviso.removeprefix("Atenção: ")
    assert all(q["texto"] is None for q in r["questoes"] if q["numero"] in (6, 10, 11, 12))
    assert r["questoes"][6]["enunciado"] == inventado.enunciado(7)


def test_aviso_de_um_texto_que_nao_veio_nao_deixa_texto_vazio():
    r = leitor.ler(inventado.prova(quantas=12, aviso_na=(7, "Atenção: Leia o texto a seguir para responder às questões de números 7 a 9.")))
    assert all(q["texto"] is None for q in r["questoes"] if q["numero"] >= 6)


def test_pdf_so_de_imagem_nao_e_legivel():
    conteudo = inventado.so_imagem(inventado.prova(quantas=6))
    exame = leitor.examinar(conteudo)
    assert (exame["paginas"], exame["legivel"], exame["tamanhos"][0]) == (3, False, [595, 842])
    assert leitor.ler(conteudo)["questoes"] == []


def test_arquivo_danificado_e_protegido():
    with pytest.raises(ErroDeUso) as erro:
        leitor.examinar(b"%PDF-1.4 isto nao e um pdf de verdade")
    assert erro.value.codigo == "pdf_danificado" and "continuam preenchidos" in erro.value.preservado
    documento = pymupdf.open(stream=inventado.prova(quantas=2), filetype="pdf")
    protegido = documento.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="segredo", owner_pw="dono")
    with pytest.raises(ErroDeUso) as erro:
        leitor.examinar(protegido)
    assert erro.value.codigo == "pdf_protegido"


def test_andamento_por_pagina_e_cancelar():
    vistas = []
    conteudo = inventado.prova(quantas=20)
    leitor.ler(conteudo, lambda pagina, total: vistas.append((pagina, total)))
    total = leitor.examinar(conteudo)["paginas"]
    assert vistas == [(p, total) for p in range(1, total + 1)]

    def parar(pagina, total):
        if pagina == 2:
            raise leitor.Cancelada()

    with pytest.raises(leitor.Cancelada):
        leitor.ler(conteudo, parar)


def test_pagina_e_recorte_viram_imagem():
    conteudo = inventado.prova(quantas=4)
    png, tamanho = leitor.pagina_png(conteudo, 2, largura=600)
    assert png.startswith(b"\x89PNG") and tamanho == {"largura": 595, "altura": 842}
    assert leitor.recortar(conteudo, 2, (50, 80, 300, 200)).startswith(b"\x89PNG")
    with pytest.raises(ErroDeUso):
        leitor.recortar(conteudo, 2, (50, 80, 51, 81))
    with pytest.raises(ErroDeUso):
        leitor.pagina_png(conteudo, 99)


def test_gabarito_em_pdf_com_duas_versoes():
    tipo1 = {n: "ABCDE"[n % 5] for n in range(1, 41)}
    tipo2 = {n: "EDCBA"[n % 5] for n in range(1, 41)}
    tipo1[7] = "X"
    versoes = leitor.ler_gabarito(inventado.gabarito_pdf([("Tipo 1 - Branca", tipo1), ("Tipo 2 - Amarela", tipo2)]))
    assert [(v["nome"], v["respostas"]) for v in versoes] == [("Tipo 1 - Branca", 40), ("Tipo 2 - Amarela", 40)]
    from programa.regras import gabarito

    lido = gabarito.entender(versoes[0]["texto"])
    assert lido["respostas"] == tipo1 and lido["estranhos"] == []


def test_seta_da_versao_com_respostas_vira_a_resposta():
    lida = leitor.ler(inventado.prova(colunas=2, quantas=12, com_seta=True))
    assert [q["numero"] for q in lida["questoes"]] == list(range(1, 13))
    assert [q["resposta"] for q in lida["questoes"]] == [inventado.gabarito(n) for n in range(1, 13)]
    assert [a["texto"] for a in lida["questoes"][3]["alternativas"]] == inventado.alternativas(4)
    assert all(q["resposta"] is None for q in leitor.ler(inventado.prova(quantas=6))["questoes"])


def test_gabarito_com_todas_as_respostas_antes_dos_titulos():
    """Há PDF que guarda primeiro as respostas das versões da página, e só depois os títulos delas."""
    doc = pymupdf.open()
    p = doc.new_page()
    certas = {"Tipo 1": "ABCDEABCDE", "Tipo 2": "EDCBAEDCBA"}
    for k, letras in enumerate(certas.values()):
        for n, letra in enumerate(letras, 1):
            p.insert_text((60, 120 + 300 * k + 18 * n), f"{n:03d} - {letra}", fontsize=10)
    for k, titulo in enumerate(certas):
        p.insert_text((60, 120 + 300 * k), f"Cargo A01 - ANALISTA DE NUVENS - {titulo}", fontsize=10)
    versoes = leitor.ler_gabarito(doc.tobytes())
    assert len(versoes) == 2 and ["Tipo 1" in versoes[0]["nome"], "Tipo 2" in versoes[1]["nome"]] == [True, True]
    from programa.regras import gabarito

    assert ["".join(gabarito.entender(v["texto"])["respostas"].values()) for v in versoes] == list(certas.values())


@pytest.mark.parametrize("cabecalho", ["www.vilainventada.com.br", "Tribunal da Vila Inventada"])
def test_gabarito_partido_pela_virada_da_pagina(cabecalho):
    doc = pymupdf.open()
    certas = {n: "ABCDE"[n % 5] for n in range(1, 21)}
    doc.new_page()
    doc.new_page()
    p, outra = doc[0], doc[1]
    p.insert_text((60, 60), "Cargo A01 - ANALISTA DE NUVENS", fontsize=10)
    outra.insert_text((60, 60), cabecalho, fontsize=10)
    for n, letra in certas.items():  # as linhas 1 a 6 de cada coluna numa página, o resto na outra
        coluna, linha = divmod(n - 1, 10)
        (p if linha < 6 else outra).insert_text((60 + 90 * coluna, 90 + 16 * linha), f"{n:03d} - {letra}", fontsize=10)
    versoes = leitor.ler_gabarito(doc.tobytes())
    from programa.regras import gabarito

    assert [(v["nome"], v["respostas"]) for v in versoes] == [("A01 - ANALISTA DE NUVENS", 20)]
    assert gabarito.entender(versoes[0]["texto"])["respostas"] == certas


def test_dois_gabaritos_inteiros_nao_se_juntam():
    assert not leitor._continua(set(range(1, 11)), set(range(11, 21)))  # duas provas, a segunda numerada em sequência
    assert not leitor._continua({1, 2, 5, 6}, {1, 2, 3, 4})
    assert leitor._continua({1, 2, 5, 6}, {3, 4, 7, 8})


def _cadeia(numeros):
    lista = [(k, n, "") for k, n in enumerate(numeros)]
    return [n for _, n, _ in leitor._mais_pesada(lista, [11] * len(lista))[0]]


def test_caderno_sem_uma_pagina_no_meio_fica_com_as_duas_partes():
    assert _cadeia([*range(1, 31), *range(37, 81)]) == [*range(1, 31), *range(37, 81)]
    assert _cadeia([*range(1, 31), *range(45, 81)]) == [*range(45, 81)]  # salto grande demais: não é a mesma sequência


def test_numero_solto_depois_do_fim_nao_vira_questao():
    assert _cadeia([*range(1, 31), 36]) == [*range(1, 31)]
    assert _cadeia([*range(1, 31), 36, 37, 38]) == [*range(1, 31)]


def test_instrucoes_do_grupo_sao_o_texto_das_questoes_dele():
    aviso = "Instruções: Para responder às questões de números 7 a 9, considere que a banda de Vila Inventada tem 12 tambores e 8 cornetas."
    r = leitor.ler(inventado.prova(quantas=12, aviso_na=(7, aviso)))
    ligadas = {q["texto"] for q in r["questoes"] if q["numero"] in (7, 8, 9)}
    assert len(ligadas) == 1 and None not in ligadas
    assert "12 tambores e 8 cornetas" in r["textos"][ligadas.pop()]["conteudo"]
    assert all(q["texto"] is None for q in r["questoes"] if q["numero"] in (6, 10, 11, 12))
    assert r["questoes"][6]["enunciado"] == inventado.enunciado(7)


@pytest.mark.parametrize(
    "linha, abre",
    [
        ("Instruções: As questões de números 1 a 10 referem-se ao texto abaixo.", True),
        ("Instrução: Utilize as informações a seguir.", True),
        ("Instruções para as questões 32 e 33.", True),
        ("Para resolver as questões de números 4 a 6, considere a tabela.", True),
        ("Instruções: Verifique se este caderno contém 60 questões, numeradas de 1 a 60.", False),
        ("Para responder ao ofício, o prefeito deve", False),
    ],
)
def test_linhas_que_abrem_o_texto_de_um_grupo(linha, abre):
    assert bool(leitor._AVISO.search(linha)) is abre


class _Linha:
    figura, recuo, pagina, coluna, x0, x1, tamanho, negrito = False, 0, 0, 0, 50, 500, 10, False

    def __init__(self, texto, y0=0):
        self.texto, self.simples, self.y0, self.y1 = texto, leitor._MARCAS.sub("", texto), y0, y0 + 10


@pytest.mark.parametrize(
    "aviso, comeco",
    [
        ("__Instruções__: Para responder às questões de números 4 e 5, considere os dados abaixo.", ""),
        ("Atenção: As questões de números 1 a 10 referem-se ao tex- to seguinte.", ""),
        ("Atenção: As questões de números 11 a 18 baseiam-se no", ""),
        ("__Instruções__: Para responder às questões 46 a 49, considere os saldos abaixo e indique o valor pedido.",
         "Considere os saldos abaixo e indique o valor pedido.\n"),
        ("Atenção: Para responder às questões de números 4 e 5, considere que a fábrica fez 30 pipas.", "Considere que a fábrica fez 30 pipas.\n"),
        ("Instrução: Nas questões de números 30 a 33, assinale a alternativa que completa a frase.", "Assinale a alternativa que completa a frase.\n"),
    ],
)  # fmt: skip
def test_o_aviso_fica_no_texto_quando_diz_mais_do_que_leia(aviso, comeco):
    assert leitor._com_o_aviso([_Linha(aviso)], "Pipas em estoque: 12") == comeco + "Pipas em estoque: 12"


def _montagem_com(linhas):
    m = leitor._Montagem(None, 10, "parenteses")
    for y, (texto, negrito, inicio) in enumerate(linhas):
        item = _Linha(texto, 40 * y)
        item.negrito = negrito
        m.receber(item, inicio)
    return m


def test_titulo_da_materia_em_negrito_e_a_parte_da_prova():
    q1 = [("1. A ponte é", False, (1, "A ponte é")), ("(A) azul.", False, None), ("(B) verde.", False, None)]
    q2 = [("2. O rio é", False, (2, "O rio é")), ("(A) largo.", False, None), ("(B) raso.", False, None)]
    m = _montagem_com([*q1, ("Direito das Bandeiras", True, None), *q2])
    assert [(q["parte"], len(q["enunciado"])) for q in m.questoes] == [("", 1), ("Direito das Bandeiras", 1)]
    m = _montagem_com([*q1, ("O prefeito assinou o decreto.", True, None), *q2])  # frase inteira: continua no enunciado
    assert [(q["parte"], len(q["enunciado"])) for q in m.questoes] == [("", 1), ("", 2)]


def _aviso(texto):
    return (texto, False, None)


def test_grupo_menor_dentro_do_maior_vale_junto_e_o_maior_volta_depois():
    q = lambda n: [(f"{n}. A ponte {n} é", False, (n, f"A ponte {n} é")), ("(A) azul.", False, None), ("(B) verde.", False, None)]  # noqa: E731
    m = _montagem_com([
        _aviso("Atenção: As questões de números 1 a 4 referem-se ao texto abaixo."), _aviso("Era uma vez uma ponte."),
        *q(1), _aviso("Instruções: Para responder às questões de números 2 e 3, considere o segmento abaixo."), _aviso("A ponte balança."), *q(2), *q(3), *q(4), *q(5),
    ])  # fmt: skip
    assert [x["texto"] for x in m.questoes] == [0, 1, 1, 0, None]
    assert [t["dentro_de"] for t in m.textos] == [None, 0]
    # Um grupo que vem depois do outro não está dentro dele.
    m = _montagem_com([
        _aviso("Atenção: As questões de números 1 e 2 referem-se ao texto abaixo."), _aviso("Era uma vez uma ponte."), *q(1), *q(2),
        _aviso("Instruções: Para responder às questões de números 3 e 4, considere o que segue."), _aviso("A ponte balança."), *q(3), *q(4),
    ])  # fmt: skip
    assert [x["texto"] for x in m.questoes] == [0, 0, 1, 1] and m.textos[1]["dentro_de"] is None


def test_juntar_o_texto_de_fora_com_o_de_dentro():
    de_fora = {"conteudo": "Era uma vez.\n[figura 1]", "imagens": [b"a"]}
    assert leitor._juntar_textos(de_fora, "Veja:\n[figura 1]", [b"b"]) == ("Era uma vez.\n[figura 1]\nVeja:\n[figura 2]", [b"a", b"b"])
    assert leitor._juntar_textos(de_fora, "", []) == ("Era uma vez.\n[figura 1]", [b"a"])


@pytest.mark.parametrize(
    "linha, sai",
    [("18/05/04 - 13:26", True), ("TRT5R-Conhecimentos Gerais³", True), ("TRT-23R-CG¹", True), ("Em 18/05/04 - 13:26 choveu", False), ("CD-ROM", False)],
)
def test_marcas_da_pagina_saem(linha, sai):
    assert leitor._sem_marcas_da_pagina([_Linha(linha)]) == [] if sai else len(leitor._sem_marcas_da_pagina([_Linha(linha)])) == 1


def test_numero_pendurado_na_coluna_da_direita_comeca_a_questao():
    """O número da questão fica para fora da coluna ("5. O sino..."), na altura de uma linha da esquerda que vai até
    o vão: as duas não se juntam numa linha só."""
    doc = pymupdf.open()
    for parte in range(2):
        pagina = doc.new_page(width=595, height=842)
        pagina.insert_text((57, 40), f"Prova da Vila Inventada, caderno {'azul' if parte else 'verde'}", fontsize=10)

        def linha(x, y, texto, ate=None):
            cabe = 9 * (ate - x) / pymupdf.get_text_length(texto, fontsize=9) if ate else 9
            pagina.insert_text((x, y), texto, fontsize=min(cabe, 10))

        for q in range(4):
            y = 120 + 150 * q
            for x, dentro, numero, ate in ((37, 57, parte * 8 + q + 1, 290), (296, 310, parte * 8 + q + 5, None)):
                linha(x, y, f"{numero}. O sino numero {numero} da vila inventada tocou muito cedo hoje, e", ate)
                linha(dentro, y + 13, "todos ouviram, ate quem ainda dormia. Assinale a certa.", ate)
                for k, letra in enumerate("ABCDE"):
                    linha(dentro, y + 27 + 13 * k, f"({letra}) o sino {numero} tocou {k + 2} vezes")
    r = leitor.ler(doc.tobytes())
    assert [q["numero"] for q in r["questoes"]] == list(range(1, 17)) and all(len(q["alternativas"]) == 5 for q in r["questoes"])


def test_chamada_de_comeco_incomum_que_vale_para_varias_questoes():
    """"Considere o modelo..., para / responder às questões de nú- / meros 2 e 3.": os dados são das duas, não só da primeira."""
    q = lambda n: [(f"{n}. A ponte {n} é", False, (n, f"A ponte {n} é")), ("(A) azul.", False, None), ("(B) verde.", False, None)]  # noqa: E731
    chamada = ["Utilize o seguinte modelo de ponte, desenhado na linguagem das tábuas, para", "responder às questões de nú-", "meros 2 e 3."]
    m = _montagem_com([*q(1), *map(_aviso, chamada), _aviso("A ponte tem 12 tábuas."), *q(2), *q(3), *q(4)])
    assert [(x["texto"], len(x["enunciado"])) for x in m.questoes] == [(None, 1), (0, 1), (0, 1), (None, 1)]
    assert len(m.textos[0]["aviso_itens"]) == 3 and [i.simples for i in m.textos[0]["itens"]] == ["A ponte tem 12 tábuas."]
    # O número que não é o da questão que vem agora não vale: o trecho fica no enunciado dela, como antes.
    m = _montagem_com([*q(1), _aviso("Utilize o modelo de ponte nas questões de números 7 e 8."), *q(2), *q(3)])
    assert [(x["texto"], len(x["enunciado"])) for x in m.questoes] == [(None, 1), (None, 2), (None, 1)]


def test_alcance_do_aviso():
    assert leitor._alcance("Enunciado para as questões de números de números 43 e 44.", 43) == [43, 44]
    assert leitor._alcance("Responda às questões 41, 42 e 43.", 41) == [41, 42, 43]
    assert leitor._RASCUNHO.match("R A S C U N H O") and not leitor._RASCUNHO.match("O rascunho do prefeito")


def test_folha_com_duas_paginas_na_ordem_de_dobrar():
    """Quatro folhas deitadas, com as páginas 8 e 1, 2 e 7, 6 e 3, 4 e 5: volta a ser uma página por folha, em ordem."""
    documento = pymupdf.open()
    for esquerda, direita in ((8, 1), (2, 7), (6, 3), (4, 5)):
        folha = documento.new_page(width=1190, height=842)
        for x, pagina in ((60, esquerda), (660, direita)):
            for k in range(3):
                n = 3 * (pagina - 1) + k + 1
                folha.insert_text((x, 100 + 200 * k), f"{n}. A cor inventada da pipa {n} é", fontsize=11, fontname="hebo")
                for j, letra in enumerate("ABCDE"):
                    folha.insert_text((x + 15, 120 + 200 * k + 16 * j), f"({letra}) cor {n}{letra}.", fontsize=11, fontname="helv")
    lida = leitor.ler(documento.tobytes())
    assert lida["paginas"] == 8 and [q["numero"] for q in lida["questoes"]] == list(range(1, 25))
    assert [a["texto"] for a in lida["questoes"][23]["alternativas"]] == [f"cor 24{letra}." for letra in "ABCDE"]


def test_folha_dobrada_com_uma_ou_duas_questoes_por_pagina():
    """Com questão comprida, a página só tem uma ou duas, às vezes com o ponto solto do número ("21" e "."): a ordem de dobrar vale igual."""
    documento, onde = pymupdf.open(), {1: [], 2: [21], 3: [22, 23], 4: [24], 5: [25, 26], 6: [27], 7: [28], 8: [29, 30]}
    for esquerda, direita in ((8, 1), (2, 7), (6, 3), (4, 5)):
        folha = documento.new_page(width=1190, height=842)
        for x, pagina in ((60, esquerda), (660, direita)):
            for k, n in enumerate(onde[pagina]):
                y = 100 + 300 * k
                folha.insert_text((x, y), f"{n}", fontsize=11, fontname="hebo")
                folha.insert_text((x + 13, y), f". A cor inventada da pipa {n}, conforme a tabela 7. acima, é", fontsize=11, fontname="helv")
                for j, letra in enumerate("ABCDE"):
                    folha.insert_text((x + 15, y + 20 + 16 * j), f"({letra}) cor {n}{letra}.", fontsize=11, fontname="helv")
    lida = leitor.ler(documento.tobytes())
    assert [q["numero"] for q in lida["questoes"]] == list(range(21, 31))
