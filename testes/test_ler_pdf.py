"""Leitura de provas e gabaritos em PDF, com provas inventadas (testes/prova_em_pdf.py).

Critérios de importar.md cobertos aqui, na parte da leitura: 1, 2, 3, 4, 5 e 6.
"""

import json
import re

import pymupdf
import pytest

from programa.fontes import fgv
from programa.regras import pdf
from testes import prova_em_pdf


@pytest.fixture(scope="module")
def pasta(tmp_path_factory):
    return tmp_path_factory.mktemp("pdf")


@pytest.fixture(scope="module")
def uma(pasta):
    return fgv.ler_prova(prova_em_pdf.prova(pasta / "uma.pdf"))


@pytest.fixture(scope="module")
def duas(pasta):
    return fgv.ler_prova(prova_em_pdf.prova(pasta / "duas.pdf", prova_em_pdf.DUAS_COLUNAS))


def _questao(lida, numero):
    return next(q for q in lida["questoes"] if q["numero"] == numero)


def test_uma_coluna_da_40_questoes_em_ordem(uma):
    """Critério 1."""
    assert [q["numero"] for q in uma["questoes"]] == list(range(1, 41))
    assert all(len(q["alternativas"]) == 5 for q in uma["questoes"])
    q = _questao(uma, 25)
    assert q["enunciado"].startswith("Uma nuvem despeja 250 litros de chuva em 10 minutos.")
    assert q["alternativas"][0] == "azul, com 250 litros."


def test_duas_colunas_dao_a_mesma_ordem_e_os_mesmos_textos(uma, duas):
    """Critério 2."""
    sem_figura = lambda lida: [{**q, "imagens": len(q["imagens"])} for q in lida["questoes"]]  # noqa: E731
    assert sem_figura(duas) == sem_figura(uma)
    assert duas["textos"].keys() == uma["textos"].keys()
    assert [t[0] for t in duas["textos"].values()] == [t[0] for t in uma["textos"].values()]


def test_texto_vale_para_as_questoes_1_a_5(uma):
    """Critério 3 (a leitura): as cinco apontam para o mesmo texto, e a 6 não."""
    ligados = {q["numero"]: q["texto"] for q in uma["questoes"] if q["texto"]}
    assert set(ligados) == {1, 2, 3, 4, 5}
    assert len(set(ligados.values())) == 1
    conteudo, imagens = uma["textos"][ligados[1]]
    assert conteudo.split("\n") == [
        f"**{prova_em_pdf.TITULO_DO_TEXTO}**",
        *prova_em_pdf.PARAGRAFOS_DO_TEXTO,
        prova_em_pdf.FONTE_DO_TEXTO,
    ]
    assert imagens == []
    assert "ATENÇÃO" not in conteudo


def test_secao_da_prova_acompanha_a_questao(uma):
    assert _questao(uma, 20)["secao"] == "Língua Portuguesa"
    assert _questao(uma, 21)["secao"] == "Matemática das Nuvens"


def test_cabecalho_e_rodape_dizem_orgao_e_cargo(uma):
    assert uma["orgao"] == prova_em_pdf.ORGAO
    assert uma["cargo"] == prova_em_pdf.CARGO
    assert "PÁGINA" not in " ".join(q["enunciado"] for q in uma["questoes"])


def test_figura_no_enunciado_vira_imagem_no_lugar_certo(uma):
    q = _questao(uma, 6)
    assert q["enunciado"].split("\n") == [
        "O gráfico a seguir mostra os empréstimos da biblioteca em cada dia da semana.",
        "[figura 1]",
        "Segundo o gráfico, o dia com mais empréstimos foi",
    ]
    assert len(q["imagens"]) == 1 and q["imagens"][0].startswith(b"\x89PNG")
    assert sum(len(x["imagens"]) for x in uma["questoes"]) == 1


def test_negrito_sublinhado_e_italico_viram_marcas(uma):
    assert _questao(uma, 7)["enunciado"] == "Assinale a frase em que a palavra **__não__** está empregada no sentido *figurado*."


def test_itens_e_alternativas_longas(uma):
    assert _questao(uma, 8)["enunciado"].split("\n") == [
        "Avalie as afirmativas a seguir sobre o regulamento inventado.",
        "I. O leitor pode levar três livros.",
        "II. A multa é paga em histórias.",
        "III. O caderno azul fica na entrada.",
        "Está correto o que se afirma em",
    ]
    _, _, _, alternativas, _ = prova_em_pdf.questoes()[9]
    assert _questao(uma, 10)["alternativas"] == alternativas


def test_gabarito_fica_com_o_tipo_1_do_cargo(pasta):
    grupos = fgv.ler_gabarito(prova_em_pdf.gabarito(pasta / "gabarito.pdf"))
    assert [c for c, _ in grupos] == ["Analista de Nuvens - 1 - Turno Manhã", "Analista de Nuvens - 2 - Turno Manhã"]
    assert fgv.casar_gabarito("ANALISTA DE NUVENS - MANHÃ", grupos) == prova_em_pdf.gabarito_certo()
    assert fgv.casar_gabarito("Fiscal de Ventos", grupos) is None


def test_cabecalho_com_o_nome_de_outro_caderno_nao_serve():
    """O nome do PDF ("Oficial da Nuvem – Meteorologista") tem metade das palavras do cabeçalho "Aluno
    Oficial Nuvem", que é o nome de outro caderno do concurso: não serve. Com o nome da página, acha o seu."""
    grupos = [("Aluno Oficial Nuvem – Tipo 1", {1: "A"}), ("Aluno Oficial Nuvem – Tipo 2", {1: "C"}),
              ("Aluno Oficial De Saúde Nuvem- Oficiais Meteorologistas - Meteorologia – Tipo 1", {1: "B"})]  # fmt: skip
    pdf, pagina = "Oficial da Nuvem – Meteorologista", "Aluno Oficial De Saúde Nuvem - Oficiais Meteorologistas - Meteorologia"
    assert fgv.casar_gabarito(pdf, grupos) == {1: "A"}  # sem saber dos outros cadernos, parece o "Aluno Oficial Nuvem"
    assert fgv.casar_gabarito(pdf, grupos, outros=["Aluno Oficial Nuvem"]) is None
    assert fgv.casar_gabarito("Aluno Oficial Nuvem", grupos, outros=["Aluno Oficial Nuvem"]) == {1: "A"}  # o próprio caderno
    gabaritos = [{"tipo": "definitivo", "data": "2026-06-01", "lido": grupos}]
    prova = {"cargo": [pdf, pagina], "data": "2026-05-10", "outros": ["Aluno Oficial Nuvem", pagina]}
    assert fgv.escolher_gabarito(prova, gabaritos) == ("definitivo", {1: "B"})


def test_cabecalho_de_outro_caderno_ainda_conta_no_empate():
    """Três cabeçalhos parecem igual com o nome do PDF; dois são de outros cadernos. O que sobra não fica
    com a prova só porque os outros saíram: o empate mostra que o nome do PDF não diz qual é."""
    grupos = [("Auditor de Garoa - Granizzo - 1", {1: "C"}), ("Auditor de Garoa - Chuva - 1", {1: "A"}), ("Auditor de Garoa - Neve - 1", {1: "B"})]
    outros = ["Auditor de Garoa - Chuva", "Auditor de Garoa - Neve", "Auditor de Garoa - Granizo"]
    assert fgv.casar_gabarito("Auditor de Garoa (Computação)", grupos, outros) is None  # os três com 0,5
    assert fgv.casar_gabarito("Auditor de Garoa - Granizzo", grupos, outros) == {1: "C"}


def test_outro_caderno_do_mesmo_cargo_nao_tira_o_gabarito():
    """O concurso tem dois cadernos do mesmo cargo (manhã e tarde, ou outra aplicação). O nome do outro
    é quase igual a este: o cabeçalho continua servindo para os dois."""
    grupos = [("Auditor de Garoa Externo - Engenharia de Nuvens - 1", {1: "A"}), ("Auditor de Garoa Externo - Direito - 1", {1: "B"})]
    outros = ["Auditor de Garoa Externo - Engenharia de Nuvens", "Auditor de Garoa Externo - Direito"]
    assert fgv.casar_gabarito("Auditor de Garoa - Engenharia de Nuvens", grupos, outros) == {1: "A"}


def test_quando_o_mais_parecido_e_de_outro_caderno_nao_vale_o_cabecalho_generico():
    """Os cabeçalhos mais parecidos com o nome são de outros cadernos ("Granizologista Pediátrico").
    O genérico "Médico - Turno Tarde" tem todas as palavras no nome, mas não serve: sem certeza."""
    grupos = [("Médico RQE - Granizologista Pediátrico - 1 - Turno Tarde", {1: "A"}), ("Médico - 1 - Turno Tarde", {1: "B"})]
    outros = ["Médico RQE Granizologista Pediátrico", "Médico"]
    assert fgv.casar_gabarito("Médico RQE - Meteorologista Pediátrico - TARDE", grupos, outros) is None
    assert fgv.casar_gabarito("Médico - Tarde", grupos, outros) == {1: "B"}  # o próprio caderno genérico


def test_quando_o_mais_parecido_e_de_outro_caderno_vale_o_cabecalho_abreviado_proprio():
    """O cabeçalho mais parecido é o do caderno de Direito. O abreviado "CIÊNCIAS NEBULOSAS" tem
    palavras que nenhum outro caderno tem: é deste."""
    grupos = [("AUDITOR DE GAROA – ÁREA DE FISCALIZAÇÃO - DIREITO - PROVA TIPO 1", {1: "A"}),
              ("CIÊNCIAS NEBULOSAS - PROVA TIPO 1", {1: "B"}), ("ENGENHARIA - PROVA TIPO 1", {1: "C"})]  # fmt: skip
    outros = ["Auditor de Garoa - Fiscalização - Direito", "Auditor de Garoa - Fiscalização - Engenharia Civil"]
    assert fgv.casar_gabarito("AUDITOR DE GAROA - FISCALIZAÇÃO - CIÊNCIAS NEBULOSAS", grupos, outros) == {1: "B"}
    assert fgv.casar_gabarito("AUDITOR DE GAROA - FISCALIZAÇÃO - ENGENHARIA", grupos, outros) is None  # "engenharia" está em outro


def test_nome_do_pdf_vale_antes_do_nome_da_pagina():
    """A página chama o caderno de Odontologia de "Enfermagem" por engano; o PDF diz Odontologia."""
    grupos = [("Analista de Garoas - Enfermagem - 1", {1: "A"}), ("Analista de Garoas - Odontologia - 1", {1: "B"})]
    gabaritos = [{"tipo": "definitivo", "data": "2026-06-01", "lido": grupos}]
    prova = {"cargo": ["A10 - Analista de Garoas - Odontologia", "Analista de Garoas/Enfermagem"], "data": "2026-05-10",
             "outros": ["Analista de Garoas/Enfermagem"]}  # fmt: skip
    assert fgv.escolher_gabarito(prova, gabaritos) == ("definitivo", {1: "B"})


def test_gabarito_com_39_respostas_aponta_a_que_falta(pasta):
    """Critério 4 (a leitura): a 17 fica sem resposta, e nenhuma outra resposta se desloca."""
    grupos = fgv.ler_gabarito(prova_em_pdf.gabarito(pasta / "faltando.pdf", faltando=(17,)))
    respostas = fgv.casar_gabarito("Analista de Nuvens", grupos)
    certo = prova_em_pdf.gabarito_certo()
    assert sorted(set(range(1, 41)) - set(respostas)) == [17]
    assert respostas == {n: r for n, r in certo.items() if n != 17}


def test_anulada_no_gabarito_fica_sem_resposta(pasta):
    """Critério 5 (a leitura): "*" no gabarito é questão anulada."""
    grupos = fgv.ler_gabarito(prova_em_pdf.gabarito(pasta / "anulada.pdf", anuladas=(20,)))
    respostas = fgv.casar_gabarito("Analista de Nuvens", grupos)
    assert respostas[20] is None and respostas[21] == prova_em_pdf.gabarito_certo()[21]


def test_pdf_so_de_imagem_e_avisado_e_nao_da_questoes(pasta):
    """Critério 6 (a leitura): o PDF escaneado é reconhecido antes de tentar separar questões."""
    lida = fgv.ler_prova(prova_em_pdf.so_imagem(pasta / "foto.pdf"))
    assert lida["com_texto"] is False and lida["questoes"] == []


@pytest.mark.parametrize(
    ("aviso", "seguinte", "alcance"),
    [
        ("ATENÇÃO: O texto a seguir se refere às cinco próximas questões.", 1, [1, 2, 3, 4, 5]),
        ("ATENÇÃO: O texto a seguir se refere às 3 próximas questões.", 11, [11, 12, 13]),
        ("Leia o texto a seguir para responder às questões 6 a 8.", 6, [6, 7, 8]),
        ("ATENÇÃO: O texto a seguir se refere à próxima questão.", 9, [9]),
        ("ATENÇÃO: O texto a seguir deve ser usado para as próximas três questões", 47, [47, 48, 49]),
        ("Leia o texto para responder às próximas cinco questões.", 1, [1, 2, 3, 4, 5]),
        ("ATENÇÃO: Leia o texto com cuidado.", 9, None),
    ],
)
def test_alcance_do_aviso(aviso, seguinte, alcance):
    assert fgv._alcance(aviso, seguinte) == alcance


def test_escolhe_o_definitivo_mais_recente_da_mesma_aplicacao():
    grupos = lambda letra: [("Analista de Nuvens - 1 - Turno Manhã", {1: letra, 2: "B"})]  # noqa: E731
    gabaritos = [
        {"tipo": "definitivo", "data": "2025-01-10", "lido": grupos("E")},  # de outra aplicação, antes da prova
        {"tipo": "preliminar", "data": "2026-05-11", "lido": grupos("A")},
        {"tipo": "definitivo", "data": "2026-06-01", "lido": grupos("C")},
        {"tipo": "definitivo", "data": "2026-06-20", "lido": grupos("D")},  # retificado
    ]
    prova = {"cargo": "Analista de Nuvens", "data": "2026-05-10"}
    assert fgv.escolher_gabarito(prova, gabaritos) == ("definitivo", {1: "D", 2: "B"})
    assert fgv.escolher_gabarito(prova, gabaritos[:2]) == ("preliminar", {1: "A", 2: "B"})
    assert fgv.escolher_gabarito(prova, gabaritos[:1]) == (None, None)


def _trinta(**trocas):
    """Um gabarito de 30 questões, com algumas respostas trocadas (q7="A") ou anuladas (q7=None)."""
    respostas = {n: "ABCDE"[n * 7 % 5] for n in range(1, 31)}
    return {**respostas, **{int(q[1:]): r for q, r in trocas.items()}}


def test_definitivo_com_o_cargo_escrito_de_outro_jeito_casa_pelas_respostas():
    """O preliminar acha o cargo pelo nome; o definitivo só diz a sigla: vale o que é quase igual ao preliminar."""
    outro_cargo = {n: "BCDEA"[n * 3 % 5] for n in range(1, 31)}
    definitivo = {"tipo": "definitivo", "data": "2026-07-01", "lido": [("CTNA - 1", _trinta(q7="A", q9=None)), ("PNA - 1", outro_cargo)]}
    preliminar = {"tipo": "preliminar", "data": "2026-06-01", "lido": [("Controlador de Nuvens - TIPO 1", _trinta())]}
    prova = {"cargo": "Controlador de Nuvens", "data": "2026-05-31"}
    assert fgv.escolher_gabarito(prova, [preliminar, definitivo]) == ("definitivo", _trinta(q7="A", q9=None))
    so_de_outros = {**definitivo, "lido": [("PNA - 1", outro_cargo)]}
    assert fgv.escolher_gabarito(prova, [preliminar, so_de_outros]) == ("preliminar", _trinta())
    # Dois definitivos do mesmo dia igualmente parecidos, com respostas diferentes: sem certeza.
    dois = {**definitivo, "lido": [("CTNA - 1", _trinta(q7="A")), ("CTNA - 1", _trinta(q9="E" if _trinta()[9] != "E" else "A"))]}
    assert fgv.escolher_gabarito(prova, [preliminar, dois])[0] == "preliminar"


def test_prova_ja_lida_escolhe_o_gabarito_de_novo_sem_mudar_as_questoes(pasta):
    """Quando mudam só as regras da escolha, a prova não é lida outra vez."""
    raiz = pasta / "fgv"
    (raiz / "pdf" / "nuvens26").mkdir(parents=True)
    prova_em_pdf.prova(raiz / "pdf" / "nuvens26" / "analista.pdf")
    prova = {"arquivo": "pdf/nuvens26/analista.pdf", "cargo": "Analista de Nuvens", "data": "2026-05-10", "nome": "Analista de Nuvens"}
    destino = raiz / "lidas" / "nuvens26" / "analista.json"
    destino.parent.mkdir(parents=True)
    guardada = {"versao": fgv.LEITOR, "banca": "FGV", "escolha": 0, "externa": "fgv:pdf/nuvens26/analista.pdf", "cargo_pdf": "Analista de Nuvens",
                "gabarito": None, "questoes": [{"numero": 1, "enunciado": "Uma pergunta inventada."}], "com_texto": True}  # fmt: skip
    destino.write_text(json.dumps(guardada), encoding="utf8")
    gabaritos = [{"tipo": "definitivo", "data": "2026-06-01", "lido": [("Analista de Nuvens - TIPO 1", {1: "C", 2: None})]}]
    fgv.escolher_de_novo(raiz, {"slug": "nuvens26", "titulo": "Nuvens", "provas": [prova]}, prova, gabaritos)
    depois = json.loads(destino.read_text(encoding="utf8"))
    assert depois["gabarito"] == {"tipo": "definitivo", "respostas": {"1": "C", "2": None}}
    assert depois["questoes"] == guardada["questoes"] and depois["escolha"] == fgv.ESCOLHA


def test_gabarito_publicado_pouco_antes_da_prova_aparecer_na_pagina_vale():
    """Às vezes o caderno de provas entra na página depois do gabarito; mais de 90 dias antes, não."""
    grupos = [("Analista de Nuvens - 1 - Turno Manhã", {1: "B"})]
    gabaritos = [{"tipo": "definitivo", "data": "2026-06-22", "lido": grupos}]
    assert fgv.escolher_gabarito({"cargo": "Analista de Nuvens", "data": "2026-08-11"}, gabaritos) == ("definitivo", {1: "B"})
    assert fgv.escolher_gabarito({"cargo": "Analista de Nuvens", "data": "2026-12-01"}, gabaritos) == (None, None)


def test_cabecalho_abreviado_do_gabarito_casa_se_nao_houver_duvida():
    grupos = [("Auditoria e Fiscalização - MANHÃ - TIPO 1", {1: "A"}), ("Auditoria e Fiscalização - TARDE - TIPO 1", {1: "C"}),
              ("Tributação - MANHÃ - TIPO 1", {1: "E"})]  # fmt: skip
    assert fgv.casar_gabarito("Auditor Fiscal da Receita (Auditoria e Fiscalização) - MANHÃ", grupos) == {1: "A"}
    assert fgv.casar_gabarito("Auditor Fiscal da Receita (Auditoria e Fiscalização)", grupos) is None  # manhã ou tarde?
    # O mesmo cabeçalho duas vezes, com respostas diferentes (duas provas do mesmo cargo): sem certeza.
    repetido = [("Auditor Fiscal – Tipo 1", {1: "A"}), ("Auditor Fiscal – Tipo 1", {1: "D"})]
    assert fgv.casar_gabarito("Auditor Fiscal P1", repetido) is None


def test_simbolos_de_fonte_especial_saem_do_texto():
    """Marcadores de fontes de símbolos (área de uso privado do Unicode) viravam quadrados vazios."""
    from programa.regras import pdf

    assert pdf._PRIVADOS.sub("", "\uf020\uf0a3 Em Libras, a configuração") == " Em Libras, a configuração"


def test_gabarito_de_um_cargo_so_sem_nome_no_cabecalho():
    """No CFC o gabarito diz só "PROVA TIPO 1": há um cargo só, então é ele."""
    grupos = [("PROVA TIPO 1", {1: "A"}), ("PROVA TIPO 2", {1: "C"})]
    assert fgv.casar_gabarito("Contador", grupos) == {1: "A"}
    dois = grupos + [("PROVA TIPO 1", {1: "E"})]
    assert fgv.casar_gabarito("Contador", dois) is None


def test_gabarito_da_aplicacao_seguinte_nao_vale_para_a_anterior():
    """Duas aplicações na mesma página: cada prova fica com o gabarito publicado até a próxima prova."""
    grupos = lambda letra: [("PROVA TIPO 1", {1: letra})]  # noqa: E731
    gabaritos = [
        {"tipo": "preliminar", "data": "2024-07-01", "lido": grupos("A")},
        {"tipo": "definitivo", "data": "2024-07-29", "lido": grupos("B")},
        {"tipo": "preliminar", "data": "2024-08-12", "lido": grupos("C")},
        {"tipo": "definitivo", "data": "2024-09-04", "lido": grupos("D")},
    ]
    primeira = {"cargo": "Contador", "data": "2024-07-01"}
    assert fgv.escolher_gabarito(primeira, gabaritos, ate="2024-08-12") == ("definitivo", {1: "B"})
    assert fgv.escolher_gabarito({"cargo": "Contador", "data": "2024-08-12"}, gabaritos) == ("definitivo", {1: "D"})


def test_aviso_de_tira_ou_grafico_abre_texto_associado():
    for aviso in ("A tira a seguir se refere às questões 18, 19 e 20.", "O gráfico abaixo serve de base para as próximas duas questões.",
                  "Os quadrinhos a seguir referem-se às questões 4 e 5.",
                  "A partir do fragmento a seguir, responda às questões 31 e 32."):  # fmt: skip
        assert fgv._AVISO.search(aviso), aviso
    for frase in ("A tira mostra que a questão ambiental se refere à próxima geração.", "a medida se refere à questão central"):
        assert not fgv._AVISO.search(frase), frase


def test_sublinhado_de_uma_palavra_no_meio_da_linha_e_espaco_nao_quebravel(tmp_path):
    """A linha inteira vem num pedaço só do PDF, com espaços "não quebráveis"; só "ou" está sublinhado."""
    import pymupdf

    from programa.regras import pdf

    documento = pymupdf.open()
    pagina = documento.new_page()
    frase = "Choveu\u00a0nas\u00a0nuvens,\u00a0ou\u00a0 talvez\u00a0não."
    pagina.insert_text((72, 400), frase, fontsize=10, fontname="helv")
    fonte = pymupdf.Font("helv")
    inicio = 72 + fonte.text_length("Choveu nas nuvens, ", fontsize=10)
    pagina.draw_rect(pymupdf.Rect(inicio, 401.5, inicio + fonte.text_length("ou", fontsize=10), 402.1), color=None, fill=(0, 0, 0))
    linhas = [i.texto for i in pdf.ler(documento).itens if not i.figura]
    assert linhas == ["Choveu nas nuvens, __ou__ talvez não."]


def test_letra_da_alternativa_sai_mesmo_com_marca_no_meio():
    assert fgv._sem_letra("(A) texto", "A") == "texto"
    assert fgv._sem_letra("**(B) negrito**", "B") == "**negrito**"
    assert fgv._sem_letra("(C__)__", "C") == ""
    assert fgv._sem_letra("(D__)__ a __vírgula__", "D") == "a __vírgula__"


# Regras gerais do leitor de PDF, com páginas inventadas desenhadas aqui mesmo.


def _texto_de_largura(largura, inicio, tamanho=10):
    """Uma frase inventada, começando por `inicio`, com quase exatamente essa largura em Helvetica."""
    import pymupdf

    fonte, palavras = pymupdf.Font("helv"), [inicio]
    for n in range(200):
        tentativa = " ".join(palavras + [f"nuvem{n}"])
        if fonte.text_length(tentativa, fontsize=tamanho) > largura:
            break
        palavras.append(f"nuvem{n}")
    frase = " ".join(palavras)
    while fonte.text_length(frase + ".", fontsize=tamanho) <= largura:
        frase += "."
    return frase


def _linhas(documento):
    from programa.regras import pdf

    return [i for i in pdf.ler(documento).itens]


def test_colunas_com_vao_estreito_nao_se_misturam():
    """A linha da esquerda passa um pouco do meio da página e a da direita começa logo depois, na
    mesma altura: são duas linhas, cada uma na sua coluna."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    esquerda = [_texto_de_largura(260, f"E{n}") for n in range(8)]
    direita = [f"D{n} texto da coluna da direita." for n in range(8)]
    for x, coluna in ((43, esquerda), (306, direita)):  # uma coluna inteira, depois a outra
        for n, texto in enumerate(coluna):
            pagina.insert_text((x, 200 + 14 * n), texto, fontname="helv", fontsize=10)
    itens = _linhas(documento)
    assert not any(i.figura for i in itens)
    assert max(i.x1 for i in itens if i.simples.startswith("E")) > 297.6 + 2  # passa do meio
    assert [i.simples.strip() for i in itens] == [t.strip() for t in esquerda + direita]


def test_numero_de_linha_do_texto_da_direita_nao_gruda_na_linha_da_esquerda():
    """O texto da coluna da direita tem números de linha logo depois do meio da página, um pouco fora
    do alinhamento uns dos outros. O "10" na altura de uma linha da esquerda não é o fim dela."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    esquerda = [f"E{n} linha inventada da coluna da esquerda" for n in range(8)]
    for n, texto in enumerate(esquerda):
        pagina.insert_text((57, 200 + 14 * n), texto, fontname="helv", fontsize=10)
    pagina.insert_text((289 - pymupdf.get_text_length("termina perto do meio", "helv", 10), 200 + 14 * 8),
                       "termina perto do meio", fontname="helv", fontsize=10)  # fmt: skip
    for n in range(10):
        pagina.insert_text((309, 200 + 14 * n), f"D{n} texto da coluna da direita.", fontname="helv", fontsize=10)
    for n, x in ((2, 295.5), (5, 296.2), (8, 296.9)):  # "05", "10", "15" na margem, cada um num x
        pagina.insert_text((x, 200 + 14 * n), f"{5 * (n // 3 + 1):02d}", fontname="helv", fontsize=10)
    itens = _linhas(documento)
    assert "termina perto do meio" in [i.simples.strip() for i in itens]  # sem o "15" grudado
    assert all(i.coluna != -1 for i in itens)


def _pagina_com_numeros_de_linha(x_dos_numeros, margem_cheia):
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    for n in range(8):
        pagina.insert_text((57, 200 + 14 * n), f"E{n} linha inventada da coluna da esquerda", fontname="helv", fontsize=10)
    pagina.insert_text((x_dos_numeros - 4 - pymupdf.get_text_length("termina perto do meio", "helv", 10), 200 + 14 * 8),
                       "termina perto do meio", fontname="helv", fontsize=10)  # fmt: skip
    for n in range(10):
        pagina.insert_text((309, 200 + 14 * n), f"D{n} texto da coluna da direita.", fontname="helv", fontsize=10)
    for n in (2, 5, 8) if margem_cheia else (8,):
        pagina.insert_text((x_dos_numeros, 200 + 14 * n), f"{5 * (n // 3 + 1):02d}", fontname="helv", fontsize=10)
    return _linhas(documento)


def test_numero_de_linha_um_pouco_antes_do_meio_tambem_nao_gruda():
    """Os números de linha do texto da direita começam uns pontos antes do meio da página."""
    itens = _pagina_com_numeros_de_linha(293, margem_cheia=True)
    assert "termina perto do meio" in [i.simples.strip() for i in itens]
    assert all(i.coluna != -1 for i in itens)


def test_numero_sozinho_depois_do_meio_continua_na_linha():
    """Sem outros números na mesma margem, o "15" é o fim da linha da esquerda, como antes."""
    itens = _pagina_com_numeros_de_linha(293, margem_cheia=False)
    assert "termina perto do meio 15" in [i.simples.strip() for i in itens]


def test_linha_com_espacos_no_fim_fica_na_sua_coluna():
    """Linha da coluna da esquerda com vários espaços no fim (texto justificado): a caixa dela passa do
    meio da página, mas ela não ocupa as duas colunas. Antes, a coluna da direita entrava no meio da
    da esquerda."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    esquerda = [f"E{n} linha da coluna da esquerda." for n in range(8)]
    direita = [f"D{n} linha da coluna da direita." for n in range(8)]
    for n, texto in enumerate(esquerda):
        if n == 4:
            texto = _texto_de_largura(200, "E4") + " " * 40  # os espaços passam do meio da página
            esquerda[4] = texto
        pagina.insert_text((43, 200 + 14 * n), texto, fontname="helv", fontsize=10)
    for n, texto in enumerate(direita):
        pagina.insert_text((330, 200 + 14 * n), texto, fontname="helv", fontsize=10)
    caixas = [pymupdf.Rect(l["bbox"]) for b in pagina.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)["blocks"]
              for l in b.get("lines", []) if "E4" in "".join(s["text"] for s in l["spans"])]  # fmt: skip
    assert caixas and caixas[0].x1 > 297.6 + 5  # a caixa do PDF passa mesmo do meio
    itens = _linhas(documento)
    assert [i.simples.strip() for i in itens] == [t.strip() for t in esquerda + direita]
    assert all(i.coluna == 0 for i in itens if i.simples.startswith("E"))


def _pagina_em_faixas(linhas, emenda, fontes=("helv", "hebo")):
    """Página como a do "Microsoft Print to PDF": cada faixa desenha a linha inteira, recortada na sua
    largura (de 0 até `emenda` e de `emenda` em diante). linhas: [(y, texto, negrito)], só ASCII.
    fontes: (normal, negrito)."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    for f in fontes:
        pagina.insert_text((10, 10), "x", fontname=f, fontsize=1)  # só para a página ter as fontes
    partes = []
    for x0, x1 in ((0, emenda), (emenda, 595)):
        for y, texto, negrito in linhas:
            fonte = fontes[1] if negrito else fontes[0]
            partes.append(f"q {x0} 0 {x1 - x0} 842 re W n BT /{fonte} 10 Tf 43 {842 - y} Td ({texto}) Tj ET Q")
    xrefs = pagina.get_contents()
    documento.update_stream(xrefs[0], "\n".join(partes).encode())
    for x in xrefs[1:]:
        documento.update_stream(x, b"")
    return documento


def test_pdf_impresso_em_faixas_nao_repete_a_letra_da_emenda():
    """A letra cortada pela emenda das faixas aparece nos dois pedaços, no mesmo lugar: fica uma só.
    Pedaços que só se encostam são da mesma palavra (sem espaço no meio)."""
    import pymupdf

    fonte = pymupdf.Font("helv")
    # A emenda corta o "l" de "brasileiro" ao meio; nas outras linhas, cai num ponto conveniente.
    antes = fonte.text_length("Vila Inventada fica no estado brasi", fontsize=10)
    emenda = 43 + antes + fonte.text_length("l", fontsize=10) / 2
    linhas = [(200, "Vila Inventada fica no estado brasileiro de Alagoas.", False),
              (214, "Doacao de orgaos cresce na vila de Alagoas.", True),
              (228, "Uma frase normal com outro pedaco.", False)]  # fmt: skip
    itens = _linhas(_pagina_em_faixas(linhas, emenda))
    assert [i.simples.strip() for i in itens] == [t for _, t, _ in linhas]
    assert itens[1].texto.strip() == "**Doacao de orgaos cresce na vila de Alagoas.**"


def test_emenda_das_faixas_depois_do_meio_nao_vira_coluna():
    """A emenda das faixas fica depois do meio da página, sempre no mesmo x, como o começo de uma
    coluna. Mas os pedaços se encostam ou se cobrem (a letra repetida): é a mesma linha. Antes, cada
    linha virava dois pedaços, um na "coluna da direita"."""
    # Courier: toda letra tem 6 pontos; a emenda corta a 46ª letra ao meio, em todas as linhas.
    emenda = 43 + 6 * 45 + 3
    linhas = []
    for n in range(8):
        texto = f"Linha {n} de um texto de apoio que ocupa a largura da pagina toda, de margem a margem."
        if n == 3:  # aqui a emenda cai num espaço
            texto = "Esta linha tem o espaco bem no lugar da emend a e segue depois dela ate o fim."
        linhas.append((200 + 14 * n, texto, False))
    documento = _pagina_em_faixas(linhas, emenda, fontes=("cour", "cobo"))
    assert linhas[3][1][45] == " "
    itens = _linhas(documento)
    assert [i.simples.strip() for i in itens] == [t for _, t, _ in linhas]


def test_duas_colunas_embaixo_de_um_texto_largo():
    """Texto de apoio na largura toda, no alto, e as questões em duas colunas embaixo. As linhas largas
    são mais que as da coluna da direita, mas a página tem duas colunas: lê o texto, a coluna da
    esquerda inteira e depois a da direita. Antes, lia as duas colunas linha a linha, misturadas."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    largas = [_texto_de_largura(500, f"L{n}") for n in range(14)]
    esquerda = [_texto_de_largura(240, f"E{n}") for n in range(10)]
    direita = [_texto_de_largura(240, f"D{n}") for n in range(10)]
    for n, texto in enumerate(largas):
        pagina.insert_text((43, 60 + 14 * n), texto, fontname="helv", fontsize=10)
    for n, texto in enumerate(esquerda):
        pagina.insert_text((43, 300 + 13 * n), texto, fontname="helv", fontsize=10)
    for n, texto in enumerate(direita):
        pagina.insert_text((312, 302 + 13.5 * n), texto, fontname="helv", fontsize=10)  # outro passo de linha
    itens = _linhas(documento)
    assert [i.simples.strip() for i in itens] == [t.strip() for t in largas + esquerda + direita]


def test_tabela_de_texto_numa_pagina_de_uma_coluna_continua_lida_por_linha():
    """Página de uma coluna com uma tabela só de texto (célula curta à esquerda e à direita): a tabela
    não é uma segunda coluna. Lê linha por linha."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    largas = [_texto_de_largura(500, f"L{n}") for n in range(14)]
    for n, texto in enumerate(largas):
        pagina.insert_text((43, 60 + 14 * n), texto, fontname="helv", fontsize=10)
    esperado = [t.strip() for t in largas]
    for n in range(9):
        pagina.insert_text((43, 300 + 14 * n), f"Item {n}", fontname="helv", fontsize=10)
        pagina.insert_text((350, 300 + 14 * n), f"Valor {n}", fontname="helv", fontsize=10)
        esperado += [f"Item {n}", f"Valor {n}"]
    itens = _linhas(documento)
    assert [i.simples.strip() for i in itens] == esperado


def test_comando_sombreado_continua_texto_e_tabela_colorida_continua_figura():
    """Comando da questão num fundo cinza feito de faixas (retângulos claros, sem contorno): o texto
    por cima é texto, não vira figura. Uma tabela só de retângulos coloridos, com duas células lado a
    lado em cada linha, continua figura."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    comando = ["Tendo isso em mente, assinale a alternativa", "que preenche adequadamente o enunciado."]
    for k in range(4):  # quatro faixas de 12 pontos, cada uma em dois pedaços
        for x0, x1 in ((40, 200), (200, 290)):
            pagina.draw_rect(pymupdf.Rect(x0, 150 + 12 * k, x1, 162 + 12 * k), color=None, fill=(0.85, 0.85, 0.85))
    for k, linha in enumerate(comando):
        pagina.insert_text((43, 160 + 12 * k), linha, fontname="helv", fontsize=9)
    for k in range(4):  # tabela: duas colunas coloridas, um número em cada célula
        for x0, x1 in ((40, 160), (160, 290)):
            pagina.draw_rect(pymupdf.Rect(x0, 400 + 14 * k, x1, 414 + 14 * k), color=None, fill=(0.9, 0.9, 1))
            pagina.insert_text((x0 + 5, 411 + 14 * k), f"{x0 + k}", fontname="helv", fontsize=9)
    itens = _linhas(documento)
    textos = [i.simples.strip() for i in itens if not i.figura]
    assert textos[:2] == comando
    figuras = [i for i in itens if i.figura]
    assert len(figuras) == 1 and figuras[0].y0 >= 399
    assert not any(t.isdigit() for t in textos)  # os números da tabela ficam no recorte


def test_alternativa_marcada_com_marca_texto_continua_texto():
    """Prova publicada com a alternativa certa pintada de rosa, linha por linha, atrás do texto: a letra
    "B)" e o texto recuado ao lado dela. O texto continua texto; um quadro vermelho forte continua figura."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    linhas = [(43, "B)"), (64, "mesmo quando chove pouco, a nuvem inventada"), (64, "continua no céu.")]
    for k, (x0, x1) in enumerate(((43, 256), (64, 264))):
        pagina.draw_rect(pymupdf.Rect(x0, 300 + 11 * k, x1, 311 + 11 * k), color=None, fill=(1, 0, 1))
    pagina.insert_text((43, 309), "B)", fontname="helv", fontsize=9)
    pagina.insert_text((64, 309), linhas[1][1], fontname="helv", fontsize=9)
    pagina.insert_text((64, 320), linhas[2][1], fontname="helv", fontsize=9)
    for k in range(3):  # tabela de três faixas vermelhas fortes, sem texto: figura
        pagina.draw_rect(pymupdf.Rect(40, 500 + 12 * k, 290, 512 + 12 * k), color=None, fill=(0.8, 0, 0))
    itens = _linhas(documento)
    textos = " ".join(i.simples.strip() for i in itens if not i.figura)
    assert "B)" in textos and "mesmo quando chove pouco" in textos and "continua no céu." in textos
    figuras = [i for i in itens if i.figura]
    assert len(figuras) == 1 and figuras[0].y0 >= 499


def test_reguas_da_coluna_num_desenho_so_nao_viram_figura():
    """A régua do alto e a de baixo da coluna, desenhadas num caminho só: o retângulo desse desenho é a
    coluna inteira. Ele não pode juntar os outros desenhos da coluna numa figura que engole o texto."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    reguas = pagina.new_shape()
    reguas.draw_rect(pymupdf.Rect(27, 100, 215, 100.5))
    reguas.draw_rect(pymupdf.Rect(27, 700, 215, 700.5))
    reguas.finish(color=None, fill=(0, 0, 0))
    reguas.commit()
    for k, linha in enumerate(["Primeira linha do texto da coluna.", "Segunda linha do texto da coluna."]):
        pagina.draw_rect(pymupdf.Rect(27, 150 + 12 * k, 215, 162 + 12 * k), color=None, fill=(0.85, 0.85, 0.85))
        pagina.insert_text((28, 159 + 12 * k), linha, fontname="helv", fontsize=9)
    pagina.insert_text((28, 300), "Terceira linha, sem fundo.", fontname="helv", fontsize=9)
    itens = _linhas(documento)
    assert not any(i.figura for i in itens)
    assert [i.simples.strip() for i in itens] == ["Primeira linha do texto da coluna.", "Segunda linha do texto da coluna.",
                                                 "Terceira linha, sem fundo."]  # fmt: skip


def test_contorno_branco_no_vao_das_colunas_nao_junta_a_pagina_numa_figura():
    """Um retângulo de contorno branco no vão entre as colunas, da altura da página: não aparece no
    papel e não pode ligar os fundos cinza das questões numa figura do tamanho da página."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.draw_rect(pymupdf.Rect(289.6, 80, 308, 760), color=(1, 1, 1), fill=None, width=1)
    for topo in (150, 400):
        for k in range(2):
            pagina.draw_rect(pymupdf.Rect(27, topo + 12 * k, 568, topo + 12 * (k + 1)), color=None, fill=(0.85, 0.85, 0.85))
            pagina.insert_text((28, topo + 12 * k + 9), f"Linha {k + 1} do comando em {topo}, de uma margem a outra da página.",
                               fontname="helv", fontsize=9)  # fmt: skip
    pagina.draw_rect(pymupdf.Rect(300, 600, 400, 700), color=(0, 0, 0), fill=(0.2, 0.2, 0.2))
    pagina.draw_circle((350, 650), 30, color=(1, 0, 0))
    itens = _linhas(documento)
    textos = [i.simples.strip() for i in itens if not i.figura]
    assert textos[0] == "Linha 1 do comando em 150, de uma margem a outra da página." and len(textos) == 4
    figuras = [i for i in itens if i.figura]
    assert len(figuras) == 1 and figuras[0].y0 >= 590  # só o desenho de verdade


def test_linha_entre_colunas_e_reguas_da_pagina_nao_engolem_o_texto():
    """Uma linha vertical separa as colunas e duas réguas atravessam a página; com faixinhas cinza
    encostadas nelas, tudo se ligava numa figura do tamanho da página."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=628, height=826)
    pagina.draw_line((314, 74), (314, 769), width=0.5)
    pagina.draw_line((60, 72), (568, 72), width=1)
    pagina.draw_line((60, 772), (568, 772), width=1)
    pagina.draw_rect(pymupdf.Rect(140, 133, 312, 138), color=None, fill=(0.6, 0.6, 0.6))
    pagina.draw_rect(pymupdf.Rect(400, 300, 567, 305), color=None, fill=(0.6, 0.6, 0.6))
    textos = [f"Linha {n} de uma prova inventada." for n in range(10)]
    for n, t in enumerate(textos[:5]):
        pagina.insert_text((62, 160 + 14 * n), t, fontname="helv", fontsize=10)
    for n, t in enumerate(textos[5:]):
        pagina.insert_text((330, 160 + 14 * n), t, fontname="helv", fontsize=10)
    itens = _linhas(documento)
    assert [i.simples.strip() for i in itens if not i.figura] == textos
    for figura in (i for i in itens if i.figura):
        assert (figura.x1 - figura.x0) * (figura.y1 - figura.y0) < 0.1 * 628 * 826


def test_fundo_cinza_atras_do_texto_nao_vira_figura():
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.draw_rect(pymupdf.Rect(50, 300, 300, 420), color=None, fill=(0.8, 0.8, 0.8))
    textos = [f"Instrução inventada número {n}." for n in range(6)]
    for n, t in enumerate(textos):
        pagina.insert_text((90, 320 + 15 * n), t, fontname="helv", fontsize=10)
    itens = _linhas(documento)
    assert [i.simples.strip() for i in itens if not i.figura] == textos
    assert not any(i.figura for i in itens)


def test_enfeite_repetido_em_todas_as_paginas_fica_de_fora():
    import pymupdf

    documento = pymupdf.open()
    for n in range(5):
        pagina = documento.new_page(width=595, height=842)
        pagina.draw_rect(pymupdf.Rect(480, 300, 540, 360), color=None, fill=(0.2, 0.3, 0.6))
        pagina.insert_text((43, 400), f"Página {n} de uma prova inventada.", fontname="helv", fontsize=10)
    itens = _linhas(documento)
    assert not any(i.figura for i in itens)
    assert len(itens) == 5


def _png(largura, altura, cor):
    import pymupdf

    imagem = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, largura, altura), False)
    imagem.set_rect(imagem.irect, cor)
    return imagem.tobytes("png")


def test_figura_em_faixas_que_comeca_no_alto_da_pagina_fica_inteira():
    """A faixa de cima começa na faixa do cabeçalho (até 71 pontos); a figura é uma só, de 60 a 140."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.insert_image(pymupdf.Rect(40, 60, 280, 100), stream=_png(240, 40, (90, 90, 90)))
    pagina.insert_image(pymupdf.Rect(40, 100, 280, 140), stream=_png(240, 40, (150, 150, 150)))
    pagina.insert_text((43, 170), "A figura precedente é inventada.", fontname="helv", fontsize=10)
    figuras = [(round(i.y0), round(i.y1)) for i in _linhas(documento) if i.figura]
    assert figuras == [(60, 140)]


def test_imagem_de_fundo_no_alto_nao_engole_o_texto_da_questao():
    """A imagem começa no alto e fica atrás do número e do enunciado: o texto continua sendo lido."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.insert_image(pymupdf.Rect(43, 40, 286, 125), stream=_png(240, 80, (255, 255, 255)))
    pagina.insert_text((43, 66), "41", fontname="hebo", fontsize=10)  # número da questão, em negrito
    pagina.insert_text((43, 81), "Em uma comunidade inventada, a seca chegou cedo.", fontname="helv", fontsize=10)
    itens = _linhas(documento)
    assert [i.simples.strip() for i in itens if not i.figura] == ["41", "Em uma comunidade inventada, a seca chegou cedo."]
    assert not any(i.figura for i in itens)


def test_linha_que_a_figura_so_pega_na_beirada_continua_texto():
    """Embaixo da tirinha, uma imagem fina (a legenda) avança uns pontos sobre a linha da questão
    seguinte. A linha continua sendo lida; o que está bem dentro da figura e um rótulo de uma letra só na
    beirada vão no recorte."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.insert_image(pymupdf.Rect(43, 100, 286, 300), stream=_png(240, 200, (200, 60, 60)))
    pagina.insert_text((60, 200), "fala do balão", fontname="helv", fontsize=10)  # dentro da tirinha
    pagina.insert_text((150, 106), "B", fontname="helv", fontsize=10)  # rótulo que passa da borda de cima
    pagina.insert_image(pymupdf.Rect(60, 296, 270, 322), stream=_png(200, 24, (60, 60, 200)))  # a legenda
    pagina.insert_text((43, 322), "10 O título da tirinha inventada sugere", fontname="helv", fontsize=10)
    pagina.insert_text((43, 336), "uma crítica a quem não gosta de chuva.", fontname="helv", fontsize=10)
    itens = _linhas(documento)
    assert [i.simples.strip() for i in itens if not i.figura] == ["10 O título da tirinha inventada sugere",
                                                                   "uma crítica a quem não gosta de chuva."]  # fmt: skip
    assert len([i for i in itens if i.figura]) == 1


def test_imagem_que_invade_a_outra_coluna_nao_leva_as_letras_de_la():
    """A caixa de uma imagem recortada no PDF começa fora da página e passa do meio, por baixo das
    linhas da coluna da direita. As linhas compridas da direita saem pelo outro lado da caixa; as
    letras "(A)" e "(B)", curtas, ficam todas dentro dela, mas são da questão da direita."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.insert_image(pymupdf.Rect(-23, 100, 357, 300), stream=_png(380, 200, (255, 255, 255)))
    for n in range(6):
        pagina.insert_text((305, 110 + 12 * n), f"Linha {n + 1} da questão da coluna da direita, comprida", fontname="helv", fontsize=10)
    for k, letra in enumerate("AB"):
        pagina.insert_text((305, 200 + 15 * k), f"({letra})", fontname="helv", fontsize=10)
        pagina.insert_text((328, 200 + 15 * k), f"Resposta curta {letra}.", fontname="helv", fontsize=10)
    pagina.insert_text((40, 330), "Texto da coluna da esquerda, embaixo da figura.", fontname="helv", fontsize=10)
    itens = _linhas(documento)
    textos = [i.simples.strip() for i in itens if not i.figura]
    assert "(A) Resposta curta A." in textos and "(B) Resposta curta B." in textos
    figura = next(i for i in itens if i.figura)
    assert figura.x0 >= 0 and figura.x1 < 305 and figura.coluna == 0


def test_imagem_com_texto_por_cima_fica_so_no_vao_sem_texto():
    """A caixa da imagem (uma planilha) cobre meia página, nas duas colunas, mas o que aparece é só o vão
    sem texto da coluna da esquerda. O texto por cima da caixa, nas duas colunas, continua texto."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.insert_image(pymupdf.Rect(26, 200, 601, 520), stream=_png(300, 160, (255, 255, 255)))
    esquerda = ["Observe a planilha inventada a seguir, feita à mão", "numa folha de papel quadriculado."]
    for k, linha in enumerate(esquerda):
        pagina.insert_text((30, 212 + 12 * k), linha, fontname="helv", fontsize=10)
    for k in range(6):  # depois do vão da planilha
        pagina.insert_text((30, 352 + 12 * k), f"Linha {k + 1} do enunciado, depois da planilha inventada", fontname="helv", fontsize=10)
    for k in range(25):  # a coluna da direita, cheia de texto
        pagina.insert_text((305, 212 + 12 * k), f"Linha {k + 1} da outra questão, na coluna da direita", fontname="helv", fontsize=10)
    itens = _linhas(documento)
    textos = [i.simples.strip() for i in itens if not i.figura]
    assert esquerda[0] in textos and "Linha 6 do enunciado, depois da planilha inventada" in textos
    assert "Linha 25 da outra questão, na coluna da direita" in textos
    figura = next(i for i in itens if i.figura)
    assert figura.coluna == 0 and 220 < figura.y0 < 232 and 330 < figura.y1 < 345 and figura.x1 < 300


def test_cartaz_com_frases_por_cima_fica_inteiro():
    """Um cartaz dentro da coluna, com quatro frases largas escritas por cima no pé dele: as frases são
    parte do cartaz e vão no recorte; a figura não encolhe."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.insert_image(pymupdf.Rect(46, 400, 281, 660), stream=_png(235, 260, (230, 230, 230)))
    for k, frase in enumerate(["Senhoras nuvens inventadas: podem chover", "sem medo de molhar ninguém hoje.",
                               "É a lei da chuva garantindo a sua", "diversão na praça inventada."]):  # fmt: skip
        pagina.insert_text((66, 590 + 14 * k), frase, fontname="helv", fontsize=11)
    pagina.insert_text((77, 680), "Fonte: cartaz inventado.", fontname="helv", fontsize=8)
    itens = _linhas(documento)
    figura = next(i for i in itens if i.figura)
    assert (round(figura.y0), round(figura.y1)) == (400, 660)
    assert [i.simples.strip() for i in itens if not i.figura] == ["Fonte: cartaz inventado."]


def test_logotipo_do_cabecalho_repetido_nao_e_figura():
    """O logotipo passa um pouco da faixa do cabeçalho, mas se repete em todas as páginas."""
    import pymupdf

    documento = pymupdf.open()
    logotipo = _png(60, 40, (20, 60, 160))
    for n in range(5):
        pagina = documento.new_page(width=595, height=842)
        pagina.insert_image(pymupdf.Rect(40, 30, 100, 90), stream=logotipo)
        pagina.insert_text((43, 400), f"Página {n} de uma prova inventada.", fontname="helv", fontsize=10)
    assert not any(i.figura for i in _linhas(documento))


def test_figura_que_passa_um_pouco_do_meio_fica_na_sua_coluna():
    from types import SimpleNamespace as Item

    from programa.regras import pdf

    def item(nome, x0, y0, x1, y1, figura=False):
        return Item(nome=nome, x0=x0, y0=y0, x1=x1, y1=y1, figura=figura, coluna=None)

    itens = [item("e1", 46, 80, 289, 95), item("d1", 318, 80, 561, 95),
             item("figura", 292 - 6, 113, 570, 482, figura=True),
             item("e2", 46, 430, 289, 444), item("e3", 46, 448, 289, 462), item("d2", 318, 490, 561, 504)]  # fmt: skip
    ordem = [i.nome for i in pdf._ordem(itens, 297.6)]
    assert ordem == ["e1", "e2", "e3", "d1", "figura", "d2"]


def test_meio_das_colunas():
    from types import SimpleNamespace as Item

    from programa.regras import pdf

    def linhas(*faixas):
        return [Item(x0=a, x1=b, figura=False) for a, b in faixas for _ in range(10)]

    # Colunas de largura diferente: o vão fica à direita do centro.
    assert 330 <= pdf._meio(linhas((43, 330), (345, 555)), 595) <= 345
    # Colunas normais, com alguns pedaços soltos atravessando outro ponto: vale o centro.
    normal = linhas((43, 288), (312, 555)) + [Item(x0=320, x1=440, figura=False)] * 2
    assert pdf._meio(normal, 595) == 595 / 2


def test_juntar_desenhos_que_se_tocam_da_o_mesmo_que_comparar_todos_os_pares():
    import random

    import pymupdf

    from programa.regras import pdf

    def todos_os_pares(retangulos, folga):
        grupos = [pymupdf.Rect(r) for r in retangulos]
        mudou = True
        while mudou:
            mudou = False
            for i in range(len(grupos)):
                for j in range(i + 1, len(grupos)):
                    if (grupos[i] + (-folga, -folga, folga, folga)).intersects(grupos[j]):
                        grupos[i] |= grupos.pop(j)
                        mudou = True
                        break
                if mudou:
                    break
        return grupos

    sorteio = random.Random(7)
    for _ in range(150):
        retangulos = []
        for _ in range(sorteio.randint(0, 30)):
            x, y = sorteio.uniform(0, 500), sorteio.uniform(0, 700)
            retangulos.append(pymupdf.Rect(x, y, x + sorteio.uniform(0.5, 60), y + sorteio.uniform(0.5, 60)))
        arredondar = lambda rs: sorted(tuple(round(v, 3) for v in r) for r in rs)  # noqa: E731
        assert arredondar(pdf._juntar(retangulos, 3)) == arredondar(todos_os_pares(retangulos, 3))


def test_numero_enorme_na_capa_nao_e_numero_de_questao():
    """O "1" grande do "Tipo 1" na capa não abre a questão 1."""
    from types import SimpleNamespace as Item

    def numero(texto, tamanho):
        return Item(figura=False, negrito=True, tamanho=tamanho, simples=texto, texto=f"**{texto}**")

    capa, primeira = numero("1 ", 28), numero("1 ", 11)
    assert fgv._numero_da_questao(capa, 1, corpo=10) is None
    assert fgv._numero_da_questao(primeira, 1, corpo=10) == ""
    assert fgv._primeiro_numero([capa, numero("41", 11)], corpo=10) == 41


def _pagina_com_riscos(escrever):
    doc = pymupdf.open()
    pagina = doc.new_page()
    for i in range(3):
        pagina.insert_text((60, 100 + 14 * i), "O sineiro da torre toca o sino de bronze todas as manhãs.", fontsize=10)
    escrever(pagina)
    return "\n".join(i.texto for i in pdf.ler(doc).itens if not i.figura)


def test_risco_sobre_espacos_vira_lacuna():
    def escrever(pagina):
        antes = pymupdf.get_text_length("O sineiro", fontsize=10)
        vao = pymupdf.get_text_length(" " * 20, fontsize=10)
        pagina.insert_text((60, 200), "O sineiro" + " " * 20 + ", que toca o sino.", fontsize=10)
        pagina.draw_line((60 + antes + 2, 201), (60 + antes + vao, 201), width=0.5)

    assert "O sineiro _____, que toca o sino." in _pagina_com_riscos(escrever)


def test_risco_entre_dois_pedacos_da_linha_vira_lacuna():
    def escrever(pagina):
        # Dois riscos num desenho só, como a Vunesp faz; os pedaços da linha não têm espaços entre eles.
        a, b = pymupdf.get_text_length("O sino é de ", fontsize=10), pymupdf.get_text_length("e a torre alta é de ", fontsize=10)
        pagina.insert_text((60, 200), "O sino é de ", fontsize=10)
        pagina.insert_text((60 + a + 50, 200), " polido", fontsize=10)
        pagina.insert_text((60, 214), "e a torre alta é de ", fontsize=10)
        pagina.insert_text((60 + b + 40, 214), ".", fontsize=10)
        forma = pagina.new_shape()
        forma.draw_line((60 + a, 201), (60 + a + 50, 201))
        forma.draw_line((60 + b, 215), (60 + b + 40, 215))
        forma.finish(width=0.5, closePath=False)
        forma.commit()

    texto = _pagina_com_riscos(escrever)
    assert "O sino é de _____ polido" in texto and "e a torre alta é de _____." in texto


def test_lacuna_no_alto_da_pagina_e_com_a_linha_de_baixo_encostada():
    """O traço comprido das primeiras linhas parecia enfeite do cabeçalho; e a linha de baixo, encostada nele, fazia dele um sublinhado."""
    doc = pymupdf.open()
    for n in range(4):
        pagina = doc.new_page(width=595, height=842)
        for k in range(12):
            pagina.insert_text((43, 200 + 14 * k), f"O sineiro {'abcdefghijkl'[k]} da torre {'nsol'[n]} toca o sino de bronze todas as manhãs.", fontsize=10)
        if n == 1:
            fim = 43 + pymupdf.get_text_length("O sineiro da vila ", fontsize=10)
            pagina.insert_text((43, 40), "O sineiro da vila ", fontsize=10)
            pagina.insert_text((fim + 82, 40), "a corda do sino, sem pressa nenhuma.", fontsize=10)
            pagina.draw_line((fim, 41), (fim + 80, 41), width=0.5)
            pagina.insert_text((43, 49), "Os pombos da praça olham para cima e esperam o meio-dia chegar.", fontsize=10)
    texto = "\n".join(i.texto for i in pdf.ler(doc).itens if not i.figura)
    assert "O sineiro da vila _____ a corda do sino" in texto


def test_marca_de_recuo_depois_do_ponto_da_lista():
    """ "• \\x07_____ no sino": a marca, que ninguém vê, parecia uma letra em cima do risco, e a questão, ilegível."""
    def pedaco(texto):
        return {"text": texto, "chars": [{"c": c, "bbox": (60 + 5 * k, 189, 65 + 5 * k, 202)} for k, c in enumerate(texto)]}

    limpos = pdf._sem_a_marca_de_recuo([pedaco("\u2022 "), pedaco("\x07"), pedaco(" no sino")])
    assert [s["text"] for s in limpos] == ["\u2022 ", " no sino"]
    assert [s["text"] for s in pdf._sem_a_marca_de_recuo([pedaco("\x07\x12\x05")])] == ["\x07\x12\x05"]  # aí ela é uma letra trocada
    letras = pdf._letras_da_pagina([{"lines": [{"spans": [pedaco("\x07"), pedaco("e")]}]}], [])
    assert len(letras) == 1


def test_lacuna_no_comeco_do_enunciado():
    from programa.regras import leitor

    assert leitor._limpar_marcas("_____ no sino mora um pombo") == "_____ no sino mora um pombo"
    assert leitor._limpar_marcas("**** O sino") == "O sino" and leitor._limpar_marcas("QUESTÃO"[7:] + "______") == ""


def test_fracao_sublinhado_e_tabela_nao_viram_lacuna():
    def escrever(pagina):
        a = pymupdf.get_text_length("O sino pesa ", fontsize=10)
        pagina.insert_text((60, 200), "O sino pesa ", fontsize=10)
        pagina.insert_text((60 + a + 5, 195), "3", fontsize=8)
        pagina.insert_text((60 + a + 5, 208), "4", fontsize=8)
        pagina.draw_line((60 + a, 199), (60 + a + 16, 199), width=0.5)
        pagina.insert_text((60 + a + 17, 200), " da torre", fontsize=10)
        pagina.insert_text((60, 260), "A torre alta", fontsize=10)
        pagina.draw_line((60, 261.5), (60 + pymupdf.get_text_length("A torre alta", fontsize=10), 261.5), width=0.5)
        pagina.insert_text((60, 300), "Sino" + " " * 20 + "Peso", fontsize=10)
        pagina.draw_line((55, 305), (260, 305), width=0.5)

    texto = _pagina_com_riscos(escrever)
    assert "_____" not in texto and "__A torre alta__" in texto and "Sino" in texto


def _escrever_com_lacuna(pagina, x, y, antes, numero, depois):
    """ "antes ...... depois", com o número em cima dos pontos, como a FCC imprime."""
    largura = pymupdf.get_text_length(antes + " ", fontsize=10)
    pontos = pymupdf.get_text_length("......", fontsize=10)
    pagina.insert_text((x, y), antes, fontsize=10)
    pagina.insert_text((x + largura, y + 2), "......", fontsize=10)
    pagina.insert_text((x + largura + 5, y - 3), numero, fontsize=10, fontname="cour")
    pagina.insert_text((x + largura + pontos + 3, y), depois, fontsize=10)


def test_lacuna_numerada_fica_no_lugar_dela_na_frase():
    def escrever(pagina):
        _escrever_com_lacuna(pagina, 60, 200, "O sineiro puxa a", "I", "do sino de bronze")
        _escrever_com_lacuna(pagina, 60, 220, "e sobe a escada da", "II", ", que range.")
        pagina.insert_text((60, 250), "As lacunas I e II são preenchidas por", fontsize=10)

    texto = _pagina_com_riscos(escrever)
    assert "O sineiro puxa a ___I___ do sino de bronze" in texto
    assert "e sobe a escada da ___II___, que range." in texto
    assert "As lacunas I e II são preenchidas por" in texto  # sem os pontos embaixo, continua um número comum


def test_lacuna_numerada_dos_textos_em_ingles():
    def escrever(pagina):
        _escrever_com_lacuna(pagina, 60, 200, "The old bell", "56", "every morning")
        pagina.insert_text((60, 230), "Item 7 ...... 12", fontsize=10)

    texto = _pagina_com_riscos(escrever)
    assert "The old bell ___56___ every morning" in texto and "Item 7 ...... 12" in texto


def _pedaco(texto, fonte, x, base, largura=6):
    letras = [{"c": c, "origin": (x + i * largura, base), "bbox": (x + i * largura, base - 8, x + (i + 1) * largura, base + 2)} for i, c in enumerate(texto)]
    return {"font": fonte, "flags": 0, "color": 0, "size": 9, "chars": letras, "bbox": (x, base - 8, x + len(texto) * largura, base + 2)}


def _linha_do_pdf(*spans):
    x0, y0, x1, y1 = zip(*(s["bbox"] for s in spans))
    return {"spans": list(spans), "bbox": (min(x0), min(y0), max(x1), max(y1)), "dir": (1, 0)}


def test_pontos_da_fonte_de_sinais_e_numero_partido():
    # Os seis pontos são dois sinais da fonte de equações, e o "II" vem como dois "I", cada um na sua linha.
    blocos = [{"lines": [_linha_do_pdf(_pedaco("sobe ", "Arial", 60, 100), _pedaco("KK", "MTExtra", 90, 106)),
                         _linha_do_pdf(_pedaco("I", "Courier", 97, 97)), _linha_do_pdf(_pedaco("I", "Courier", 91, 97)),
                         _linha_do_pdf(_pedaco(", e desce", "Arial", 104, 100))]}]  # fmt: skip
    assert pdf._pode_ter_lacuna_numerada(blocos)
    pdf._lacunas_numeradas(blocos)
    linhas = sorted(blocos[0]["lines"], key=lambda l: l["bbox"][0])
    assert ["".join(c["c"] for s in l["spans"] for c in s["chars"]) for l in linhas] == ["sobe", "___II___", ", e desce"]
    assert {l["bbox"][1] for l in linhas} == {92}  # as três na mesma altura


def test_sinais_da_fonte_de_equacoes():
    blocos = [{"lines": [_linha_do_pdf(_pedaco("x, ", "Arial", 60, 100), _pedaco("K", "MTExtra", 80, 100), _pedaco(", z", "Arial", 90, 100)),
                         _linha_do_pdf(_pedaco("0,5 ", "Arial", 60, 120), _pedaco("l", "MT-Extra", 90, 120), _pedaco("1442443", "MTExtra", 100, 120))]}]  # fmt: skip
    pdf._lacunas_numeradas(blocos)
    linhas = sorted(blocos[0]["lines"], key=lambda l: (l["bbox"][1], l["bbox"][0]))
    assert ["".join(c["c"] for s in l["spans"] for c in s["chars"]) for l in linhas] == ["x,", "...", ", z", "0,5 ℓ"]


def test_linhas_afastadas_da_frase_com_lacuna_ficam_no_mesmo_paragrafo():
    def linha(y, texto):
        return pdf.Linha(1, 60, y, 300, y + 10, texto, texto, 10, False)

    texto = pdf.juntar_linhas([linha(100, "O sineiro sobe a ___I___ e pu-"), linha(125, "xa a corda do sino, que"), linha(150, "toca bem ___II___."), linha(175, "As lacunas são")])
    assert texto == "O sineiro sobe a ___I___ e pu-xa a corda do sino, que toca bem ___II___.\nAs lacunas são"


def test_reticencias_da_fonte_de_sinais_ficam_na_linha():
    # Os pontos da lacuna sem número vêm um pouco mais baixos que as letras, em dois pedaços.
    linhas = [_linha_do_pdf(_pedaco("caso ", "Arial", 60, 100)), _linha_do_pdf(_pedaco("K", "MTExtra", 98, 100.3)),
              _linha_do_pdf(_pedaco("K", "MTExtra", 90, 100)), _linha_do_pdf(_pedaco(" difícil", "Arial", 104, 100))]  # fmt: skip
    for l in linhas[1:3]:
        l["bbox"] = (l["bbox"][0], 94, l["bbox"][2], 106)
    blocos = [{"lines": linhas}]
    pdf._lacunas_numeradas(blocos)
    juntas = sorted(blocos[0]["lines"], key=lambda l: l["bbox"][0])
    assert ["".join(c["c"] for s in l["spans"] for c in s["chars"]).strip() for l in juntas] == ["caso", "......", "difícil"]
    assert len({(l["bbox"][1], l["bbox"][3]) for l in juntas}) == 1


def test_seta_e_intervalo_nao_sao_lacuna():
    def escrever(pagina):
        antes = pymupdf.get_text_length("O sino é de 8 ", fontsize=10)
        for y in (200, 220, 240):
            pagina.insert_text((60, y), "O sino é de 8 ", fontsize=10)
            pagina.insert_text((60 + antes + 20, y), " 12 quilos", fontsize=10)
            pagina.draw_line((60 + antes, y - 2), (60 + antes + 20, y - 2), width=0.5)
        pagina.draw_line((60 + antes, 195.8), (60 + antes, 200.2), width=0.5)  # o tracinho em pé do intervalo
        ponta = pagina.new_shape()  # a ponta da seta
        x = 60 + antes + 20
        ponta.draw_polyline([(x + 4, 218), (x - 1, 216.5), (x - 1, 219.5), (x + 4, 218)])
        ponta.finish(fill=(0, 0, 0), color=None)
        ponta.commit()

    linhas = [l for l in _pagina_com_riscos(escrever).splitlines() if "quilos" in l]
    assert linhas == ["O sino é de 8 |— 12 quilos", "O sino é de 8 → 12 quilos", "O sino é de 8 _____ 12 quilos"]


def test_numero_da_lacuna_entre_parenteses():
    # "(I)" em cima dos pontos, uns pontos acima da linha da frase: os parênteses são do número, e não da frase.
    blocos = [{"lines": [_linha_do_pdf(_pedaco("uma ", "Arial", 40, 100)), _linha_do_pdf(_pedaco("K", "MTExtra", 60, 101)), _linha_do_pdf(_pedaco("K", "MTExtra", 66, 101)),
                         _linha_do_pdf(_pedaco("(", "Arial", 59, 95.8)), _linha_do_pdf(_pedaco("I", "Courier", 64, 95.8)), _linha_do_pdf(_pedaco(")", "Arial", 69, 95.8)),
                         _linha_do_pdf(_pedaco(", e", "Arial", 76, 100))]}]  # fmt: skip
    pdf._lacunas_numeradas(blocos)
    juntas = sorted(blocos[0]["lines"], key=lambda l: l["bbox"][0])
    assert ["".join(c["c"] for s in l["spans"] for c in s["chars"]).strip() for l in juntas] == ["uma", "___I___", ", e"]


def test_parentese_sozinho_nao_vira_expoente():
    assert pdf._sobrescrito(")") is None and pdf._sobrescrito("(") is None
    assert pdf._sobrescrito("(2)") == "⁽²⁾" and pdf._sobrescrito("+") == "⁺"


def test_lacuna_na_ultima_linha_da_pagina():
    def escrever(pagina):
        antes = pymupdf.get_text_length("A pipa azul é ", fontsize=10)
        y = pagina.rect.height * 0.945
        pagina.insert_text((60, y), "A pipa azul é ", fontsize=10)
        pagina.insert_text((60 + antes + 20, y), " que a verde", fontsize=10)
        pagina.draw_line((60 + antes, y - 1), (60 + antes + 20, y - 1), width=0.5)

    assert "A pipa azul é _____ que a verde" in _pagina_com_riscos(escrever)


def test_sublinhado_comprido_na_ultima_linha_da_pagina():
    def escrever(ate):
        def na_pagina(pagina):
            y = pagina.rect.height * 0.945
            antes = pymupdf.get_text_length("O menino ", fontsize=10)
            pagina.insert_text((60, y), "O menino soltou a pipa amarela no quintal", fontsize=10)
            pagina.draw_line((60 + antes, y + 1.5), (60 + antes + ate, y + 1.5), width=0.5)

        return na_pagina

    trecho = pymupdf.get_text_length("soltou a pipa amarela", fontsize=10)
    assert "O menino __soltou a pipa amarela__ no quintal" in _pagina_com_riscos(escrever(trecho))
    # Um risco que não acompanha as palavras é enfeite de rodapé ou linha de tabela.
    assert "__" not in _pagina_com_riscos(escrever(trecho + 60))


def test_o_risco_que_separa_as_questoes_nao_e_sublinhado():
    """Embaixo da última linha da questão há um risco da largura da coluna; o da palavra sublinhada continua valendo."""

    def na_pagina(pagina):
        pagina.insert_text((60, 400), "A capivara inventada dorme de dia e, no fim da tarde,", fontsize=10)
        pagina.insert_text((60, 412), "nada no lago da praça.", fontsize=10)
        pagina.draw_line((52, 414), (330, 414), width=0.9)
        antes, palavra = (pymupdf.get_text_length(t, fontsize=10) for t in ("O barco ", "azul e amarelo do Tonico"))
        pagina.insert_text((60, 440), "O barco azul e amarelo do Tonico voltou", fontsize=10)
        pagina.draw_line((60 + antes, 441.5), (60 + antes + palavra, 441.5), width=0.5)

    lido = _pagina_com_riscos(na_pagina)
    assert "nada no lago da praça." in lido and "__nada" not in lido
    assert "O barco __azul e amarelo do Tonico__ voltou" in lido


def _folha(caminho, linhas):
    """Um PDF de gabarito, uma linha de texto embaixo da outra."""
    import pymupdf

    documento = pymupdf.open()
    for inicio in range(0, len(linhas), 60):
        pagina = documento.new_page()
        for k, linha in enumerate(linhas[inicio : inicio + 60]):
            pagina.insert_text((50, 40 + 12 * k), linha, fontsize=9)
    documento.save(caminho)
    return caminho


def test_cargo_especifico_ganha_do_cabecalho_geral():
    """"Administrativa" aparece no nome de todos; quem decide é a palavra que só um cabeçalho tem."""
    grupos = [("Analista Nublado - Administrativa – TIPO 1", {1: "A"}), ("Analista Nublado - Administrativa - Contas – TIPO 1", {1: "B"}),
              ("Analista Nublado - Apoio Especializado - Pipas – TIPO 1", {1: "C"}), ("Analista Nublado - Apoio Especializado - Ventos – TIPO 1", {1: "D"}),
              ("Analista Nublado - Apoio Especializado - Chuvas – TIPO 1", {1: "E"}), ("Técnico Nublado - Administrativa – TIPO 1", {1: "E"})]  # fmt: skip
    assert fgv.casar_gabarito("Analista Nublado (Área Administrativa - Pipas)", grupos) == {1: "C"}
    assert fgv.casar_gabarito("Analista Nublado (Área Administrativa - Contas)", grupos) == {1: "B"}
    assert fgv.casar_gabarito("Analista Nublado (Área Administrativa)", grupos) == {1: "A"}


def test_tecnico_nao_fica_com_o_gabarito_do_analista():
    grupos = [("Técnico Nublado - Pipas – Tipo 1", {1: "A"})]
    assert fgv.casar_gabarito("Analista Nublado - Pipas", grupos) is None
    gabaritos = [{"tipo": "definitivo", "lido": grupos}]
    prova = {"cargo": ["Analista Nublado - Área de Apoio - Pipas", "Área Nublado - Pipas"]}
    assert fgv.escolher_gabarito(prova, gabaritos) == (None, None)  # o nome da página não diz o nível, mas o do PDF diz


def test_perfis_com_numeros_diferentes_sao_cargos_diferentes():
    grupos = [("Inspetor - Perfil 1 - Nuvens - Tipo 1", {1: "A"}), ("Inspetor - Perfil 2 - Nuvens - Tipo 1", {1: "B"})]
    assert fgv.casar_gabarito("Inspetor - Perfil 2 - Nuvens", grupos) == {1: "B"}


def test_o_turno_separa_os_dois_cadernos_do_mesmo_cargo(pasta):
    """O turno pode estar no nome do arquivo do gabarito, no cabeçalho, ou só no alto da folha."""
    manha, tarde = [("Fiscal - Tipo 1", {1: "A"})], [("Fiscal - Tipo 1", {1: "B"})]
    gabaritos = [{"tipo": "definitivo", "turno": "manha", "lido": manha}, {"tipo": "definitivo", "turno": "tarde", "lido": tarde}]
    assert fgv.escolher_gabarito({"cargo": "Fiscal", "turno": "manha"}, gabaritos) == ("definitivo", {1: "A"})
    assert fgv.escolher_gabarito({"cargo": "Fiscal", "turno": "tarde"}, gabaritos) == ("definitivo", {1: "B"})
    folha = _folha(pasta / "turnos.pdf", ["GABARITOS – PROVAS DO DIA 20/03/2022 - Manhã", "Fiscal de Pipas - Tipo 1", "1 2", "A B",
                                          "GABARITOS – PROVAS DO DIA 20/03/2022 - Tarde", "Fiscal de Pipas - Tipo 1", "1 2", "C D"])  # fmt: skip
    grupos = fgv.ler_gabarito(folha)
    assert fgv.casar_gabarito("Fiscal de Pipas", grupos, turno="manha") == {1: "A", 2: "B"}
    assert fgv.casar_gabarito("Fiscal de Pipas (Tarde)", grupos) == {1: "C", 2: "D"}
    assert fgv.casar_gabarito("Fiscal de Pipas", grupos) is None  # sem saber o turno, sem certeza
    assert fgv.dia_do_gabarito(folha) == "2022-03-20"
    so_um = [("Fiscal de Pipas - 1 - Turno Manhã", {1: "E"})]
    assert fgv.casar_gabarito("Fiscal de Pipas", so_um, turno="tarde") == {1: "E"}  # um turno só: não há o que separar


def test_sem_datas_na_pagina_vale_o_dia_da_prova():
    """O concurso reaplicado: o caderno criado em setembro é da prova de outubro, não da de fevereiro."""
    gabaritos = [{"tipo": "preliminar", "dia": "2022-10-16", "lido": [("Pedagogo - Tipo 1", {1: "A"})]},
                 {"tipo": "definitivo", "dia": "2023-02-13", "lido": [("Pedagogo - Tipo 1", {1: "B"})]}]  # fmt: skip
    assert fgv.escolher_gabarito({"cargo": "Pedagogo", "criado": "2022-09-27"}, gabaritos) == ("preliminar", {1: "A"})
    assert fgv.escolher_gabarito({"cargo": "Pedagogo", "criado": "2023-02-02"}, gabaritos) == ("definitivo", {1: "B"})
    assert fgv.escolher_gabarito({"cargo": "Pedagogo"}, gabaritos) == ("definitivo", {1: "B"})


def test_formatos_de_gabarito(pasta):
    cargo_em_cima = ["CONCURSO DE PIPAS", "ANALISTA - VENTOS - TARDE", "GABARITO DEFINITIVO TIPO 01 - COR BRANCA", "Língua Portuguesa", "Atualidades",
                     "1 - D", "2 - B", "3 - *", "ANALISTA - VENTOS - TARDE", "GABARITO DEFINITIVO TIPO 02 - COR VERDE", "Língua Portuguesa", "1 - A", "2 - C", "3 - B"]  # fmt: skip
    assert fgv.ler_gabarito(_folha(pasta / "materias.pdf", cargo_em_cima)) == [
        ("ANALISTA - VENTOS - TARDE - Tipo 1", {1: "D", 2: "B", 3: None}), ("ANALISTA - VENTOS - TARDE - Tipo 2", {1: "A", 2: "C", 3: "B"})]  # fmt: skip
    alterado = ["Fiscal de Pipas - Tipo 1", "1 2 3", "A B** C.", "(**) Gabarito alterado"]
    assert fgv.ler_gabarito(_folha(pasta / "alterado.pdf", alterado)) == [("Fiscal de Pipas - Tipo 1", {1: "A", 2: "B", 3: "C"})]
    colunas = ["FISCAL DE PIPAS", *("1 A 1 B 1 C 1 D 2 E 2 A 2 B 2 C 3 D 3 E 3 A 3 B".split())]
    assert fgv.ler_gabarito(_folha(pasta / "colunas.pdf", colunas)) == [("FISCAL DE PIPAS", {1: "A", 2: "E", 3: "D"})]  # os 4 tipos lado a lado: o 1
    sem_cargo = ["Analista de Nuvens", "PROVA TIPO 1", "1 2", "A B"]
    assert fgv.ler_gabarito(_folha(pasta / "embaixo.pdf", sem_cargo)) == [("Analista de Nuvens PROVA TIPO 1", {1: "A", 2: "B"})]


def test_linha_esticada_letra_por_letra_volta_a_ser_palavra():
    """A linha justificada com um vão entre as letras vinha "O m e t a b ó l i t o"."""
    documento = pymupdf.open()
    pagina = documento.new_page()
    fonte = pymupdf.Font("helv")

    def escrever(palavras, x, y, vao):
        for palavra in palavras.split():
            for letra in palavra:
                pagina.insert_text((x, y), letra, fontsize=10, fontname="helv")
                x += fonte.text_length(letra, 10) + vao
            x += 6

    escrever("O planador inventado da vila", 60, 120, 1.7)
    pagina.insert_text((60, 140), "voou até a praça. A b c d e são os lados.", fontsize=10, fontname="helv")
    linhas = [i.simples.strip() for i in pdf.ler(documento).itens if not i.figura]
    assert linhas == ["O planador inventado da vila", "voou até a praça. A b c d e são os lados."]


def _folha_em_colunas(esquerda, direita, larga=None):
    """Uma página com 16 linhas em cada coluna. `esquerda` e `direita`: onde a coluna começa e a largura das linhas dela."""
    documento = pymupdf.open()
    pagina = documento.new_page()
    fonte = pymupdf.Font("helv")
    for nome, (x, largura) in (("azul", esquerda), ("verde", direita)):
        for n in range(16):
            texto = f"{nome} {n:02d}"
            while fonte.text_length(texto + " tear", 10) <= largura:
                texto += " tear"
            pagina.insert_text((x, 100 + 14 * n), texto, fontsize=10, fontname="helv")
            if nome == "azul" and n == larga:
                pagina.insert_text((x + fonte.text_length(texto, 10), 100 + 14 * n), "zz", fontsize=10, fontname="helv")
    return [i.simples.split()[:2] for i in pdf.ler(documento).itens if not i.figura]


@pytest.mark.parametrize("esquerda, direita", [((45, 285), (342, 205)), ((45, 205), (258, 285)), ((45, 240), (305, 240))])
def test_colunas_separadas_fora_do_meio_da_folha(esquerda, direita):
    """A coluna da esquerda pode ir até 330 numa folha de 595: as duas não se misturam."""
    assert _folha_em_colunas(esquerda, direita) == [[cor, f"{n:02d}"] for cor in ("azul", "verde") for n in range(16)]


def test_linha_da_esquerda_que_passa_um_pouco_do_meio_nao_e_larga():
    assert _folha_em_colunas((45, 250), (315, 230), larga=5) == [[cor, f"{n:02d}"] for cor in ("azul", "verde") for n in range(16)]


def test_linha_larga_no_fim_da_coluna_da_direita_continua_larga():
    """"71. O catálogo..." passa um pouco do meio, abaixo de onde a coluna da direita acaba: as figuras e alternativas dela ocupam a folha."""
    documento = pymupdf.open()
    pagina = documento.new_page()
    for n in range(14):
        pagina.insert_text((40, 100 + 14 * n), f"azul {n:02d} tear tear tear tear tear tear tear", fontsize=10, fontname="helv")
        pagina.insert_text((325, 100 + 14 * n), f"verde {n:02d} tear tear tear tear tear tear", fontsize=10, fontname="helv")
    pagina.insert_text((40, 320), "larga 71 tear tear tear tear tear tear tear tear tear tear tear tear tea", fontsize=10, fontname="helv")
    lidas = [i.simples.split()[0] for i in pdf.ler(documento).itens if not i.figura]
    assert lidas == ["azul"] * 14 + ["verde"] * 14 + ["larga"]


def _prova_com_aviso(pasta, *aviso):
    """Quatro questões; o aviso, em negrito, ocupa mais de uma linha e vem antes da 2 e da 3."""
    documento = pymupdf.open()
    pagina = documento.new_page()
    y = 90

    def escrever(texto, fonte="helv", x=50, desce=13):
        nonlocal y
        pagina.insert_text((x, y), texto, fontsize=9, fontname=fonte)
        y += desce

    for n in range(1, 5):
        if n == 2:
            y += 12
            for linha in aviso:
                escrever(linha, "hebo", desce=11)
            y += 4
            escrever("O tear da vila foi montado por uma professora que queria ensinar a tecer.", desce=11)
            escrever("Com ele, a vila inteira aprendeu.", desce=24)
        escrever(str(n), "hebo")
        escrever(f"Assinale a cor da pipa inventada de número {n}.")
        for letra in "ABCDE":
            escrever(f"({letra}) cor {n}{letra}.")
        y += 14
    documento.save(pasta / "aviso.pdf")
    lida = fgv.ler_prova(pasta / "aviso.pdf")
    donas = [q["numero"] for q in lida["questoes"] if q["texto"] is not None]
    return donas, next(iter(lida["textos"].values()))[0] if isinstance(lida["textos"], dict) else lida["textos"][0][0]


def test_aviso_em_negrito_que_continua_na_linha_de_baixo(tmp_path):
    """"...responda às duas próximas" / "questões.": o "questões." era lido como o começo do texto."""
    donas, texto = _prova_com_aviso(tmp_path, "Atenção: leia o texto a seguir e responda às duas próximas", "questões.")
    assert donas == [2, 3] and texto.startswith("O tear da vila foi montado")


def test_aviso_que_traz_dados_fica_no_texto(tmp_path):
    donas, texto = _prova_com_aviso(tmp_path, "Atenção: a vila inventada tem doze teares de madeira e nove de", "metal. Com esses dados, responda às duas próximas questões.")
    assert donas == [2, 3]
    assert texto.startswith("**Atenção: a vila inventada tem doze teares de madeira e nove de metal. Com esses dados") and "O tear da vila" in texto


def test_a_figura_guardada_em_tirinhas_vira_uma_figura_so(tmp_path):
    """Há PDF que corta a charge em centenas de imagens de meio ponto de altura: nenhuma delas sozinha é figura."""
    ponto = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 4, 1))
    ponto.clear_with(90)
    with pymupdf.open() as doc:
        pagina = doc.new_page()
        for i in range(200):
            pagina.insert_image(pymupdf.Rect(60, 200 + i * 0.5, 260, 200.5 + i * 0.5), pixmap=ponto, keep_proportion=False)
        for i in range(2):  # duas tirinhas soltas são riscos
            pagina.insert_image(pymupdf.Rect(60, 500 + i * 40, 260, 500.5 + i * 40), pixmap=ponto, keep_proportion=False)
        doc.save(tmp_path / "charge.pdf")
    with pymupdf.open(tmp_path / "charge.pdf") as doc:
        figuras = pdf._figuras(doc[0], [], [], doc[0].rect.height)
    assert [[round(v) for v in f] for f in figuras] == [[60, 200, 260, 300]]


def test_o_fundo_da_pagina_em_tirinhas_nao_e_figura():
    folha = pymupdf.Rect(0, 0, 600, 800)
    tirinhas = [pymupdf.Rect(0, i, 600, i + 1) for i in range(800)]
    linhas = [pymupdf.Rect(60, 100 + 20 * i, 500, 112 + 20 * i) for i in range(20)]
    assert pdf._juntar_fatias(tirinhas, linhas, folha) == []
    assert len(pdf._juntar_fatias(tirinhas, [], folha)) == 1


def _linha_letra_por_letra(pagina, y, texto, espaco):
    """Escreve a linha com cada letra no lugar; o espaço ocupa `espaco` pontos."""
    fonte, escrita, x = pymupdf.Font("helv"), pymupdf.TextWriter(pagina.rect), 60
    for letra in texto:
        escrita.append((x, y), letra, font=fonte, fontsize=10)
        x += espaco if letra == " " else fonte.text_length(letra, 10)
    escrita.write_text(pagina)


def test_letras_espacadas_se_juntam_e_a_linha_apertada_fica_com_os_espacos(tmp_path):
    with pymupdf.open() as doc:
        pagina = doc.new_page()
        _linha_letra_por_letra(pagina, 100, "Uma das novidades da nuvem é o caráter livre e a chuva", 1.8)
        _linha_letra_por_letra(pagina, 130, "como consequências i n a r r e d á v e i s da nuvem", 1.8)
        doc.save(tmp_path / "linhas.pdf")
    with pymupdf.open(tmp_path / "linhas.pdf") as doc:
        blocos = doc[0].get_text("dict")["blocks"]
        pdf._juntar_letras_espacadas(blocos, lambda: doc[0].get_text("rawdict")["blocks"])
        linhas = " / ".join("".join(s["text"] for s in l["spans"]) for b in blocos for l in b["lines"])
    assert "Uma das novidades da nuvem é o caráter livre e a chuva" in linhas
    assert "inarredáveis" in linhas and "como consequências" in linhas and "da nuvem" in linhas


def test_hifen_impresso_nas_duas_linhas():
    def linha(y, texto):
        return pdf.Linha(1, 60, y, 300, y + 10, texto, texto, 10, False)

    assert pdf.juntar_linhas([linha(100, "O sineiro contrapõe-"), linha(111, "-se ao prefeito da vila.")]) == "O sineiro contrapõe-se ao prefeito da vila."


def test_duas_lacunas_seguidas_ficam_duas():
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.insert_text((60, 100), "O sineiro da vila sobe a torre. Ainda", fontsize=10)
    pagina.insert_text((220, 112), "sinos em relação ao vento", fontsize=10)
    for x0, x1 in ((60, 130), (142, 216)):  # nenhuma palavra encosta no primeiro risco
        pagina.draw_line((x0, 113), (x1, 113), width=0.5)
    lidas = " ".join(i.simples for i in pdf.ler(pymupdf.open(stream=documento.tobytes(), filetype="pdf")).itens)
    assert "Ainda _____ _____ sinos em relação ao vento" in re.sub(r"\s+", " ", lidas)


def test_dois_riscos_sobre_os_mesmos_espacos_sao_duas_lacunas():
    riscos = [pymupdf.Rect(60, 100, 90, 100), pymupdf.Rect(20, 100, 50, 100), pymupdf.Rect(20, 100.2, 50, 100.2)]
    assert [r.x0 for r in pdf._um_ao_lado_do_outro(riscos)] == [20, 60]


def test_espaco_que_vem_junto_do_expoente_fica():
    documento = pymupdf.open()
    documento.new_page(width=595, height=842).insert_htmlbox((60, 90, 400, 130), "<p style='font-size:12px'>O tanque de 50 m<sup>3 </sup>é da vila, e o de 9 m<sup>3 </sup>.</p>")
    lidas = " ".join(i.simples for i in pdf.ler(pymupdf.open(stream=documento.tobytes(), filetype="pdf")).itens)
    assert "50 m³ é da vila" in lidas and "³ ." not in lidas


def test_nome_na_beira_do_desenho_aparece_inteiro():
    """"110 VAC" começa fora do circuito e acaba em cima do fio: a figura cresce até ele; uma frase inteira ao lado, não."""
    circuito = pymupdf.Rect(100, 50, 220, 150)
    nome, frase, letra = pymupdf.Rect(88, 95, 118, 103), pymupdf.Rect(40, 100, 200, 110), pymupdf.Rect(89, 60, 97, 70)
    assert pdf._com_os_nomes_da_beira(circuito, [nome, frase]) == pymupdf.Rect(88, 50, 220, 150)
    assert pdf._com_os_nomes_da_beira(circuito, [frase]) == circuito
    assert pdf._com_os_nomes_da_beira(circuito, [nome, letra]) == circuito  # pegaria o "(A)" que está ao lado
    eixo = pymupdf.Rect(85, 44, 106, 53)  # "e (m)", na ponta do eixo do gráfico
    assert pdf._com_os_nomes_da_beira(circuito, [eixo, frase], [(eixo, False), (frase, False)]) == pymupdf.Rect(85, 44, 220, 150)
    assert pdf._com_os_nomes_da_beira(circuito, [eixo, letra], [(eixo, False)]) == circuito
    origem, numero = pymupdf.Rect(130, 146, 136, 158), pymupdf.Rect(97, 146, 104, 158)  # o "0" embaixo do eixo, e o "7" ao lado do desenho
    assert pdf._com_os_nomes_da_beira(circuito, [origem], [(origem, True)]) == pymupdf.Rect(100, 50, 220, 158)
    assert pdf._com_os_nomes_da_beira(circuito, [numero], [(numero, True)]) == circuito


def test_codigo_da_prova_acima_da_faixa_do_rodape(tmp_path):
    """O código fica a 715 pontos, longe do pé da folha, e muda com a matéria. O enunciado que se repete no pé de duas páginas fica."""
    doc = pymupdf.open()
    for n, codigo in enumerate(("VILA/Sineiro/Port", "VILA/Sineiro/Port", "VILA/Sineiro/Port/Mat", "VILA/Sineiro/Mat", "VILA/Sineiro/Mat")):
        pagina = doc.new_page(width=595, height=842)
        for k in range(20):
            pagina.insert_text((60, 90 + 28 * k), f"Frase {'abcdefghijklmnopqrst'[k]} da folha {'cinco dedos da mao'.split()[n % 4]} sobre o sino da vila antiga", fontsize=10)
        pagina.insert_text((60 if n % 2 else 480, 715), codigo, fontsize=8)
        pagina.insert_text((520 if n % 2 else 60, 715), str(n + 2), fontsize=8)
        pagina.insert_text((450, 730), f"18/4/2008 10:25:{20 + n}", fontsize=6)
        pagina.insert_text((60, 730), f"017_VilaSineiro_Sinos{n + 1} {n + 1}", fontsize=6)
        if n in (1, 3):
            pagina.insert_text((60, 795), "Considere os sinos abaixo:", fontsize=10)
    lida = pdf.ler(doc)
    textos = [i.simples for i in lida.itens if not i.figura]
    assert not [t for t in textos if "VILA" in t or "10:25" in t or "017_" in t or t.strip().isdigit()]
    assert sum("Considere os sinos" in t for t in textos) == 2
    assert sum("Frase" in t for t in textos) == 100


def _escrever_com_riscos(pagina, x, y, altura=7, letras=1):
    """Letras que o PDF traz como desenhos, com curvas, e não como texto."""
    for k in range(letras):
        pagina.draw_circle((x + 2.5 + 6 * k, y + altura / 2), min(altura / 2, 2.5), color=None, fill=(0, 0, 0))
        pagina.draw_rect(pymupdf.Rect(x + 2 + 6 * k, y, x + 3 + 6 * k, y + altura), color=None, fill=(0, 0, 0))


def _caixa_com_medidas():
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.insert_text((50, 100), "O reservatório do sino da vila tem as medidas da figura.", fontsize=10)
    for r in ((100, 140, 200, 200), (110, 150, 190, 190), (120, 160, 180, 180)):
        pagina.draw_rect(pymupdf.Rect(r), color=(0, 0, 0))
    return documento, pagina


def test_medidas_desenhadas_em_volta_da_figura_entram_nela():
    """O "1" encosta na caixa e o "m" fica um pouco adiante: a figura saía com a medida cortada."""
    documento, pagina = _caixa_com_medidas()
    _escrever_com_riscos(pagina, 202, 165)  # "1"
    _escrever_com_riscos(pagina, 212, 165)  # "m"
    _escrever_com_riscos(pagina, 140, 206, letras=2)  # "4 m", embaixo
    _escrever_com_riscos(pagina, 88, 130)  # "A", no canto
    _escrever_com_riscos(pagina, 300, 165)  # longe: não é da figura
    pagina.insert_text((50, 225), "Quantos litros cabem no reservatório do sino da vila?", fontsize=10)
    figura = next(i for i in _linhas(documento) if i.figura)
    assert (round(figura.x0), round(figura.y0), round(figura.x1), round(figura.y1)) == (88, 130, 217, 213)


def test_letra_desenhada_do_lado_do_texto_nao_puxa_o_texto_para_a_figura():
    documento, pagina = _caixa_com_medidas()
    pagina.insert_text((50, 212), "Quantos litros cabem no reservatório do sino da vila?", fontsize=10)
    _escrever_com_riscos(pagina, 40, 205)  # a bolinha de um item
    itens = _linhas(documento)
    figura = next(i for i in itens if i.figura)
    assert round(figura.y1) == 200 and "Quantos litros cabem no reservatório do sino da vila?" in [i.simples.strip() for i in itens if not i.figura]


def test_figura_da_alternativa_no_pe_da_pagina_nao_e_rodape():
    """A alternativa (E) é um ícone, e fica na última linha da folha: ele era tomado por enfeite do rodapé."""
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.insert_text((50, 700), "Qual ícone toca o sino?", fontsize=10)
    for k, y in enumerate((740, 785)):
        pagina.insert_text((50, y + 10), f"({'DE'[k]})", fontsize=10)
        for lado in (24, 16, 8):
            pagina.draw_rect(pymupdf.Rect(75, y, 75 + lado, y + lado), color=(0, 0, 0), fill=(0.8, 0.8, 0.8))
    for lado in (24, 16, 8):
        pagina.draw_rect(pymupdf.Rect(400, 785, 400 + lado, 785 + lado), color=(0, 0, 0), fill=(0.8, 0.8, 0.8))  # o enfeite
    figuras = [i for i in _linhas(documento) if i.figura]
    assert [(round(f.x0), round(f.y0)) for f in figuras] == [(75, 740), (75, 785)]
