"""O texto de apoio que a leitura achou, mas não ligou a todas as questões que o citam. Provas inventadas."""

import json

from programa.regras import bancas, textos_soltos

TEXTO = "O farol do porto inventado apaga de dia para descansar os olhos. " * 14 + "\n(Jornal do Porto Inventado. Adaptado)"
INGLES = "The lighthouse of the invented harbour sleeps in the morning and wakes up to work at night. " * 10


def _lida(questoes, textos=(), **mais):
    """`questoes`: (número, texto, enunciado[, seção])."""
    return {"banca": "fcc", "textos": {str(k): {"conteudo": t, "imagens": []} for k, t in enumerate(textos, 1)}, **mais,
            "questoes": [{"numero": q[0], "texto": q[1], "enunciado": q[2], "secao": q[3] if len(q) > 3 else "Língua Portuguesa",
                          "alternativas": [], "imagens": [], "imagens_alternativas": {}} for q in questoes]}  # fmt: skip


def _ligados(lida):
    textos_soltos.ligar(lida)
    return {q["numero"]: q["texto"] for q in lida["questoes"]}


def test_o_texto_principal_volta_depois_de_um_trecho():
    lida = _lida([(1, "1", "Segundo o texto, o farol"), (2, "2", "Nesse trecho, o mar"), (3, None, "No último parágrafo do texto, a luz"),
                  (4, None, "Leia a frase a seguir. O sol saiu. No texto, ela"), (5, None, "A palavra céu tem acento porque"),
                  (6, None, "Segundo o texto, a ação será proposta", "Direito das Nuvens – conhecimentos específicos")], [TEXTO, "O mar é azul."])  # fmt: skip
    assert _ligados(lida) == {1: "1", 2: "2", 3: "1", 4: None, 5: None, 6: None}


def test_texto_que_ninguem_recebeu_e_das_questoes_seguintes_que_o_citam():
    lida = _lida([(1, "1", "Segundo o texto, o farol"), (2, None, "According to the text, the lighthouse", "Inglês"), (3, None, "In the text, it means", "Inglês"),
                  (4, None, "According to the text, the sea is", "Inglês")], [TEXTO, INGLES])  # fmt: skip
    assert _ligados(lida) == {1: "1", 2: "2", 3: "2", 4: "2"}
    so_portugues = _lida([(1, "1", "Segundo o texto, o farol"), (2, None, "According to the text, the lighthouse")], [TEXTO])
    assert _ligados(so_portugues)[2] is None  # a questão em inglês não recebe o texto em português


def test_nome_e_faixa_do_texto_mandam():
    lida = _lida([(1, "1", "Segundo o texto CB1A1, o farol"), (2, "2", "No texto CB1A2, o mar"), (3, None, "O verbo dormir, no texto CB1A1, indica"),
                  (4, None, "O verbo dormir, no texto CB1A3, indica")], ["Texto CB1A1\n" + TEXTO, "Texto CB1A2\n" + TEXTO])  # fmt: skip
    assert _ligados(lida) == {1: "1", 2: "2", 3: "1", 4: None}
    com_faixa = _lida([(1, "1", "Segundo o texto, o farol"), (2, None, "Segundo o texto, o mar")], ["Texto para a questão 1 e as questões 1 a 1.\n" + TEXTO])
    assert _ligados(com_faixa)[2] is None


def test_texto_grudado_na_primeira_questao_passa_a_ser_de_todas():
    lida = _lida([(1, None, TEXTO + "\nPara o autor do texto, o farol é um"), (2, None, "No texto, a palavra olhos"), (3, None, "O mesmo sentido de apagar é"),
                  (4, None, "Assinale a ideia principal do texto."), (5, None, "Uma palavra com hiato é")])  # fmt: skip
    assert _ligados(lida) == {1: "1", 2: "1", 3: "1", 4: "1", 5: None}
    assert lida["questoes"][0]["enunciado"] == "Para o autor do texto, o farol é um" and lida["textos"]["1"]["conteudo"] == TEXTO


def test_texto_que_so_a_primeira_usa_fica_no_enunciado():
    lida = _lida([(1, None, TEXTO + "\nO texto fala de um"), (2, None, "O mar inventado tem ondas porque"), (3, None, "Uma palavra com hiato é")])
    assert _ligados(lida) == {1: None, 2: None, 3: None} and not lida["textos"]


def test_texto_curto_em_cima_da_pergunta_e_proposta_de_redacao_nao_contam():
    curto = "O farol de Vila Inventada foi trocado por uma lua de papel, e os barcos aprenderam a voltar para casa pelo cheiro do pão. " * 2
    lida = _lida([(1, "1", "Segundo o texto, o farol"), (2, None, curto + "O texto refere-se a")], [TEXTO])
    assert _ligados(lida)[2] is None
    redacao = _lida([(1, None, "Segundo o texto, o farol")], ["Na prova de redação, escreva de 20 a 30 linhas. " + TEXTO])
    assert _ligados(redacao)[1] is None


def test_vale_quando_a_prova_lida_e_aberta(tmp_path):
    lida = _lida([(1, "1", "Segundo o texto, o farol"), (2, None, "No segundo parágrafo do texto, a luz")], [TEXTO], externa="fcc:1")
    arquivo = tmp_path / "fcc" / "lidas" / "1.json"
    arquivo.parent.mkdir(parents=True)
    arquivo.write_text(json.dumps(lida), encoding="utf8")
    assert [q["texto"] for q in bancas.abrir(arquivo)["questoes"]] == ["1", "1"]


def test_trecho_copiado_do_texto():
    """A questão que copia uma frase do texto é dele, mesmo sem dizer "no texto"."""
    texto = "A coruja inventada subiu a torre de vidro e olhou a praça inteira. " * 8
    q = [
        {"numero": 1, "enunciado": "Segundo o texto, a coruja", "texto": "1"},
        {"numero": 2, "enunciado": "Em “subiu a torre de vidro e olhou”, o verbo está no", "texto": None},
        {"numero": 3, "enunciado": "Em “o gato inventado dormiu na sala”, o verbo está no", "texto": None},
        {"numero": 4, "enunciado": "A história saiu na “Folha de S. Paulo Inventada”. O verbo está no", "texto": None},
    ]
    lida = {"banca": "vunesp", "questoes": q, "textos": {"1": {"conteudo": texto + "Folha de S. Paulo Inventada", "imagens": []}}}
    textos_soltos.ligar(lida)
    assert [x["texto"] for x in q] == ["1", "1", None, None]


def test_lacuna_que_so_existe_no_texto():
    texto = "The invented owl [VERB] the tower and the city was happy with it. " * 14
    q = [{"numero": 1, "enunciado": "According to the text, the owl", "texto": "1"}, {"numero": 2, "enunciado": "A palavra que preenche a lacuna [VERB] é", "texto": None}]
    textos_soltos.ligar({"banca": "fcc", "questoes": q, "textos": {"1": {"conteudo": texto, "imagens": []}}})
    assert q[1]["texto"] == "1"


def test_frase_do_paragrafo_e_questao_de_antes_do_texto():
    texto = "A coruja inventada nunca imaginou que a gente pudesse subir a torre de vidro sem avisar ninguém. " * 10
    q = [
        {"numero": 1, "enunciado": "A autora é de opinião que", "texto": None},
        {"numero": 2, "enunciado": "Para a autora, a coruja", "texto": "1"},
        {"numero": 3, "enunciado": "Leia a frase: nunca imaginou que a gente pudesse subir a torre. (1.º parágrafo) O verbo está no", "texto": None},
        {"numero": 4, "enunciado": "Leia a frase: os tios inventados vinham de longe para ver a menina. (1.º parágrafo) O verbo está no", "texto": None},
    ]
    textos_soltos.ligar({"banca": "vunesp", "questoes": q, "textos": {"1": {"conteudo": texto, "imagens": []}}})
    assert [x["texto"] for x in q] == ["1", "1", "1", None]


def test_no_meio_das_questoes_do_mesmo_texto():
    texto = "A coruja inventada subiu a torre de vidro e olhou a praça inteira. " * 14
    q = [
        {"numero": 20, "enunciado": "Segundo o texto, a coruja", "texto": 1, "secao": "LÍNGUA PORTUGUESA"},
        {"numero": 22, "enunciado": "De acordo com o texto, a praça", "texto": None, "secao": "ESPECÍFICOS"},
        {"numero": 23, "enunciado": "Na CSS, o parágrafo de uma aparência só pode ser mudado com um atributo que fica dentro do texto. Ele é", "texto": None, "secao": "ESPECÍFICOS"},
        {"numero": 25, "enunciado": "O título do texto", "texto": 1, "secao": "ESPECÍFICOS"},
    ]
    textos_soltos.ligar({"banca": "funcern", "questoes": q, "textos": {"1": {"conteudo": texto, "imagens": []}}})
    assert [x["texto"] for x in q] == [1, 1, None, 1]
