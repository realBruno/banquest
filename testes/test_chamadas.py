"""A chamada do texto seguinte colada na última alternativa. Questões inventadas."""

import json

from programa.regras import bancas, chamadas


def _q(numero, alternativas=("Azul.", "Verde.", "Roxo."), texto=None, figuras=None):
    return {"numero": numero, "enunciado": f"Pergunta {numero}?", "alternativas": list(alternativas), "imagens": [],
            "imagens_alternativas": figuras or {}, "texto": texto}  # fmt: skip


def _lida(*questoes, textos=None):
    return {"externa": "vila:1", "questoes": list(questoes), "textos": textos or {}}


def test_o_trecho_e_a_figura_vao_para_as_questoes_citadas():
    ultima = "Roxo. [figura 1]\nTexto para as questões **06** e **07**.\n[figura 2]\nA pipa da Vila Inventada voa com pouco vento."
    lida = _lida(_q(5, ("Azul.", "Verde.", ultima), figuras={"C": ["roxo.png", "pipa.png"]}), _q(6), _q(7), _q(8))
    assert chamadas.levar_adiante(lida) == [5, 6, 7]
    q5, q6, q7, q8 = lida["questoes"]
    assert q5["alternativas"][2] == "Roxo. [figura 1]" and q5["imagens_alternativas"] == {"C": ["roxo.png"]}
    assert q6["texto"] == q7["texto"] and q8["texto"] is None
    texto = lida["textos"][q6["texto"]]
    assert texto["imagens"] == ["pipa.png"] and texto["conteudo"].startswith("Texto para as questões") and "[figura 1]\nA pipa" in texto["conteudo"]


def test_so_o_aviso_sai_e_nao_vira_texto():
    for aviso in ("O texto III norteará as questões 06 e 07.", "**__CONHECIMENTOS ESPECÍFICOS (Questões 6 a 9)__**", "**O texto II refere-se às questões 6 a 9**."):
        lida = _lida(_q(5, ("Azul.", "Verde.", f"Roxo.\n{aviso}")), _q(6), _q(7))
        assert chamadas.levar_adiante(lida) == [5]
        assert lida["questoes"][0]["alternativas"][2] == "Roxo." and lida["textos"] == {} and lida["questoes"][1]["texto"] is None


def test_na_mesma_linha_o_corte_e_no_fim_da_frase():
    ultima = "1/4. Uma caixa da Vila Inventada tem 3 pipas e 5 piões. Com base nestas informações, responda às próximas três questões."
    limpa, colado, citadas = chamadas.separar(ultima, 5, [5, 6, 7, 8, 9], ["1/2.", "1/3."])
    assert limpa == "1/4." and colado.startswith("Uma caixa") and citadas == [6, 7, 8]


def test_quem_ja_tinha_texto_fica_com_os_dois():
    lida = _lida(_q(5, ("Azul.", "Verde.", "Roxo.\nTrecho para a questão 06.\n*O pião da Vila Inventada gira para a esquerda.*")), _q(6, texto="1"), _q(7, texto="1"),
                 textos={"1": {"conteudo": "Texto dos piões.", "imagens": ["piao.png"]}})  # fmt: skip
    chamadas.levar_adiante(lida)
    assert lida["textos"]["1"]["conteudo"] == "Texto dos piões." and lida["questoes"][2]["texto"] == "1"
    junto = lida["textos"][lida["questoes"][1]["texto"]]
    assert junto["conteudo"].startswith("Texto dos piões.\n\nTrecho") and junto["imagens"] == ["piao.png"]


def test_alternativa_que_fala_de_questoes_fica_como_esta():
    for ultima in ("As questões 1 e 2 são exemplos de atividades com pipas.", "A questão 4 pergunta se a pipa voa.", "O manual tem 40 questões abertas."):
        assert chamadas.levar_adiante(_lida(_q(5, ("Azul.", "Verde.", ultima)), _q(6))) == []


def test_a_leitura_guardada_ja_abre_arrumada(tmp_path):
    pasta = tmp_path / "vila" / "lidas"
    pasta.mkdir(parents=True)
    lida = _lida(_q(5, ("Azul.", "Verde.", "Roxo.\nO texto II refere-se às questões 6 e 7.")), _q(6))
    (pasta / "1.json").write_text(json.dumps(lida), encoding="utf8")
    assert bancas.abrir(pasta / "1.json")["questoes"][0]["alternativas"][2] == "Roxo."


def test_alternativa_da_questao_de_cima_no_comeco_sai():
    cinco, seis = _q(5, ("I.", "II.", "I e II.", "I e III.", "II e IV.")), _q(6)
    seis["enunciado"] = "(E) II e IV. Considere as pipas da Vila Inventada e responda."
    assert chamadas.tirar_a_anterior(_lida(cinco, seis)) == [6] and seis["enunciado"] == "Considere as pipas da Vila Inventada e responda."
    cinco["alternativas"][4] = "Alternativa E da figura"
    seis["enunciado"] = "(E) I, IV e V. Em relação às pipas da Vila, é INCORRETO afirmar:"
    assert chamadas.tirar_a_anterior(_lida(cinco, seis)) == [6] and seis["enunciado"].startswith("Em relação às pipas")


def test_enunciado_que_comeca_com_letra_por_outro_motivo_fica():
    cinco, seis = _q(5, ("I.", "II.", "I e II.", "I e III.", "Nenhuma.")), _q(6)
    seis["enunciado"] = "(E) II e IV. Considere as pipas da Vila Inventada e responda."
    assert chamadas.tirar_a_anterior(_lida(cinco, seis)) == [] and seis["enunciado"].startswith("(E)")


def test_texto_partido_entre_a_alternativa_e_a_questao_seguinte():
    """A primeira linha do texto ficou na alternativa e o resto, no começo da questão."""
    colada = "Roxo. Texto para as questões 6 e 7 A média das pipas de uma"
    lida = _lida(_q(5, ("Azul.", "Verde.", colada)), _q(6), _q(7))
    lida["questoes"][1]["enunciado"] = "amostra de 625 crianças da vila é igual a 12.\nO desvio das pipas da vila é"
    chamadas.levar_adiante(lida)
    q5, q6, q7 = lida["questoes"]
    assert q5["alternativas"][2] == "Roxo." and q6["enunciado"] == "O desvio das pipas da vila é" and q6["texto"] == q7["texto"]
    assert lida["textos"][q6["texto"]]["conteudo"].endswith("A média das pipas de uma amostra de 625 crianças da vila é igual a 12.")


def test_a_segunda_linha_da_alternativa_volta_para_ela():
    """A alternativa partida: o fim dela abria a questão seguinte."""
    lida = _lida(_q(5, ("A pipa subiu.", "A pipa caiu.", "A pipa da vila voou até a")), _q(6), _q(7))
    lida["questoes"][1]["enunciado"] = "praça inventada do centro. Sobre as pipas da vila, assinale a opção correta."
    assert chamadas.devolver_o_fim(lida) == [6]
    assert lida["questoes"][0]["alternativas"][2] == "A pipa da vila voou até a praça inventada do centro."
    assert lida["questoes"][1]["enunciado"] == "Sobre as pipas da vila, assinale a opção correta."
    lida = _lida(_q(5, ("A pipa subiu.", "A pipa caiu.", "A pipa voou.")), _q(6))  # a de cima está inteira
    lida["questoes"][1]["enunciado"] = "a casa inventada é azul. Sobre a casa da vila, assinale a opção correta."
    assert chamadas.devolver_o_fim(lida) == [] and lida["questoes"][1]["enunciado"].startswith("a casa")


def test_a_primeira_linha_da_questao_que_ficou_na_alternativa_de_cima():
    lida = _lida(_q(5, ("A pipa subiu.", "A pipa caiu.", "A pipa voou.\nFESTAS DA VILA\nA festa inventada tem as seguintes etapas:")), _q(6))
    lida["questoes"][1]["enunciado"] = "desfile das pipas, música da banda e bolo. Assinale a opção correta."
    assert chamadas.devolver_o_fim(lida) == [6]
    assert lida["questoes"][0]["alternativas"][2] == "A pipa voou."
    assert lida["questoes"][1]["enunciado"] == "A festa inventada tem as seguintes etapas: desfile das pipas, música da banda e bolo. Assinale a opção correta."


_COMPUTADORES = "Os teares inventados da vila têm gabinete, roda e agulha. Dentro do gabinete ficam as memórias do tear. (Jornal da Vila, 2023.)"


def test_o_trecho_que_abre_a_questao_seguinte_sai_da_alternativa():
    lida = _lida(_q(5, ("Azul.", "Verde.", f"Roxo.\n[figura 1]\n{_COMPUTADORES}"), figuras={"C": ["tear.png"]}), _q(6), _q(7))
    lida["questoes"][1]["enunciado"] = "Com relação a essas memórias existentes no tear, assinale a opção correta."
    assert chamadas.levar_o_que_abre_a_seguinte(lida) == [6]
    q5, q6, _ = lida["questoes"]
    assert q5["alternativas"][2] == "Roxo." and q5["imagens_alternativas"] == {} and q6["imagens"] == ["tear.png"]
    assert q6["enunciado"] == f"[figura 1]\n{_COMPUTADORES}\nCom relação a essas memórias existentes no tear, assinale a opção correta."


def test_o_comeco_do_texto_da_questao_seguinte_volta_para_ele():
    comeco = "O TEAR DA VILA\nO tear inventado da vila foi feito por uma pessoa que queria ensinar todas as crianças a tecer com calma e que por isso"
    lida = _lida(_q(5, ("Azul.", "Verde.", f"Roxo.\n{comeco}")), _q(6, texto="2"), textos={"2": {"conteudo": "juntou madeira durante anos.", "imagens": []}})
    assert chamadas.levar_o_que_abre_a_seguinte(lida) == [6]
    assert lida["textos"]["2"]["conteudo"] == f"{comeco} juntou madeira durante anos." and lida["questoes"][0]["alternativas"][2] == "Roxo."


def test_alternativa_comprida_em_duas_linhas_fica_como_esta():
    lida = _lida(_q(5, ("Azul.", "Verde.", f"Roxo.\n{_COMPUTADORES}")), _q(6))  # a seguinte não fala de nada disso
    assert chamadas.levar_o_que_abre_a_seguinte(lida) == [] and lida["questoes"][0]["alternativas"][2].endswith("2023.)")


def test_o_fim_do_programa_volta_para_a_alternativa():
    lida = _lida(_q(5, ("Certo.", "Errado.", "O trecho é correto.\n<html>\n<body>\n\xa0</body>")), _q(6))
    lida["questoes"][1]["enunciado"] = "\xa0</html>\n</vila>\nA respeito do tear, assinale a opção correta."
    assert chamadas.devolver_o_fim(lida) == [6]
    assert lida["questoes"][0]["alternativas"][2].endswith("\xa0</body>\n\xa0</html>\n</vila>")
    assert lida["questoes"][1]["enunciado"] == "A respeito do tear, assinale a opção correta."


def test_o_fim_do_comando_sql_volta_para_a_alternativa():
    lida = _lida(_q(5, ("select a from pipa where cor = 1", "select a from pipa where cor = 2 and b = 3", "select a from pipa where cor = 3")), _q(6))
    lida["questoes"][1]["enunciado"] = "and b = 4\nAnalise o comando abaixo, inventado, e assinale a opção correta."
    lida["questoes"][0]["alternativas"][2] = "select a from pipa where"
    assert chamadas.devolver_o_fim(lida) == [6]
    assert lida["questoes"][0]["alternativas"][2] == "select a from pipa where and b = 4"
    assert lida["questoes"][1]["enunciado"].startswith("Analise o comando")


def test_comando_que_abre_a_propria_questao_fica():
    lida = _lida(_q(5), _q(6))
    lida["questoes"][1]["enunciado"] = "select cor from pipa\nO comando acima, inventado, traz"
    assert chamadas.devolver_o_fim(lida) == [] and lida["questoes"][1]["enunciado"].startswith("select")


def _prova_com_chamada(primeira, *outras, texto=None, imagens=()):
    questoes = [{"numero": 10 + k, "texto": texto, "enunciado": e, "alternativas": ["um", "dois", "três", "quatro"], "imagens": list(imagens) if not k else [], "imagens_alternativas": {}} for k, e in enumerate([primeira, *outras])]
    return {"questoes": questoes, "textos": {"1": {"conteudo": "O texto da prova.", "imagens": ["t.png"]}}}


def test_a_lei_da_chamada_serve_as_tres_questoes():
    lida = _prova_com_chamada("Segundo a Lei nº 12 do Município de Inventada, responda às próximas duas questões.\nAnalise os itens.\nI- Um.\nII- Dois.", "Marque a incorreta.", "Outra coisa.")
    assert chamadas.separar_o_comum(lida) == [10, 11]
    um, dois, tres = lida["questoes"]
    assert um["enunciado"] == "Analise os itens.\nI- Um.\nII- Dois."
    assert um["texto"] == dois["texto"] and tres["texto"] is None
    assert lida["textos"][um["texto"]]["conteudo"] == "Segundo a Lei nº 12 do Município de Inventada, responda às próximas duas questões."


def test_os_dados_que_vem_depois_da_chamada_vao_com_a_figura():
    primeira = "Considere o balanço a seguir para responder às questões 10 e 11.\n[figura 1]\nFonte: inventada.\nO valor do ativo, na\n[figura 2]\né de"
    lida = _prova_com_chamada(primeira, "O valor do passivo é de", texto="1", imagens=["a.png", "b.png"])
    chamadas.separar_o_comum(lida)
    um, dois = lida["questoes"]
    assert (um["enunciado"], um["imagens"]) == ("O valor do ativo, na\n[figura 1]\né de", ["b.png"])
    texto = lida["textos"][dois["texto"]]
    assert texto["conteudo"] == "O texto da prova.\n\nConsidere o balanço a seguir para responder às questões 10 e 11.\n[figura 2]\nFonte: inventada."
    assert texto["imagens"] == ["t.png", "a.png"] and um["texto"] == dois["texto"]


def test_caso_e_pergunta_no_mesmo_paragrafo():
    caso = "Atenção: o caso a seguir refere-se às duas próximas questões:\nAna trabalha há dez anos na prefeitura de uma cidade inventada."
    lida = _prova_com_chamada(caso + " Nesse caso, Ana poderá", "Sobre as férias de Ana, assinale a correta.")
    chamadas.separar_o_comum(lida)
    assert lida["questoes"][0]["enunciado"] == "Nesse caso, Ana poderá"
    assert lida["textos"][lida["questoes"][1]["texto"]]["conteudo"] == caso


def test_chamada_sem_pergunta_separada_deixa_a_primeira_como_esta():
    lida = _prova_com_chamada("Conforme a Lei nº 9, responda às próximas duas questões.", "Marque a incorreta.")
    chamadas.separar_o_comum(lida)
    assert lida["questoes"][0]["texto"] is None and lida["questoes"][0]["enunciado"].startswith("Conforme")
    assert lida["textos"][lida["questoes"][1]["texto"]]["conteudo"].startswith("Conforme a Lei nº 9")


def test_quem_ja_tem_outro_texto_nao_muda():
    lida = _prova_com_chamada("Conforme a Lei nº 9, responda às próximas duas questões.\nMarque a correta.", "Marque a incorreta.")
    lida["questoes"][1]["texto"] = "1"
    assert chamadas.separar_o_comum(lida) == [] and lida["questoes"][0]["texto"] is None


def test_o_texto_de_outra_faixa_nao_acompanha():
    lida = _prova_com_chamada("Texto para as questões 10 e 11.\nA pipa voa.\nSobre a pipa, é correto que", "A pipa é", texto="1")
    lida["textos"]["1"]["conteudo"] = "Leia o texto para responder às questões 4 a 9.\nO outro texto."
    chamadas.separar_o_comum(lida)
    assert lida["textos"][lida["questoes"][1]["texto"]]["conteudo"] == "Texto para as questões 10 e 11.\nA pipa voa."


def test_texto_que_e_so_o_aviso_ganha_a_figura():
    lida = _prova_com_chamada("[figura 1]\nFonte: inventada.\nA força na barra 1 é", "A força na barra 2 é", texto="1", imagens=["a.png"])
    lida["textos"]["1"] = {"conteudo": "Considere a figura a seguir para responder às questões **10** e **11**.", "imagens": []}
    chamadas.separar_o_comum(lida)
    um, dois = lida["questoes"]
    assert um["enunciado"] == "A força na barra 1 é" and um["texto"] == dois["texto"]
    assert lida["textos"][um["texto"]] == {"conteudo": "Considere a figura a seguir para responder às questões **10** e **11**.\n[figura 1]\nFonte: inventada.", "imagens": ["a.png"]}


def test_aviso_que_so_cita_a_lei_fica_como_esta():
    lida = _prova_com_chamada("São penas da lei a multa. A outra é a", "Marque a certa.", texto="1")
    lida["textos"]["1"] = {"conteudo": "Considere a Lei nº 12 para responder às questões 10 e 11.", "imagens": []}
    chamadas.separar_o_comum(lida)
    assert [q["texto"] for q in lida["questoes"]] == ["1", "1"] and lida["questoes"][0]["enunciado"].startswith("São penas")


def test_sobra_do_aviso_nao_e_texto():
    lida = _prova_com_chamada("A coruja.", "A pipa.", texto="1")
    lida["textos"]["1"] = {"conteudo": "**questões.**", "imagens": []}
    chamadas.separar_o_comum(lida)
    assert [q["texto"] for q in lida["questoes"]] == [None, None]


def test_o_texto_do_grupo_nao_sai_em_dobro():
    """O texto de apoio já estava na questão, e o enunciado da primeira traz o aviso com ele inteiro outra vez."""
    texto = "O carteiro da Vila Inventada guarda as cartas sem dono numa gaveta forrada de musgo, e todas as noites lê uma delas em voz alta para os gatos."
    aviso = "Considere o texto a seguir para responder às questões 10 e 11:"

    def prova(enunciado, apoio, imagens=()):
        return {"questoes": [{"numero": 10, "texto": "1", "enunciado": enunciado, "imagens": [], "alternativas": []}, {"numero": 11, "texto": "1", "enunciado": "Quem ouve?", "imagens": [], "alternativas": []}],
                "textos": {"1": {"conteudo": apoio, "imagens": list(imagens)}}}  # fmt: skip

    lida = prova(f"{aviso}\n{texto}\nQuem lê?", texto)
    chamadas.separar_o_comum(lida)
    assert lida["questoes"][0]["enunciado"] == "Quem lê?"
    assert [lida["textos"][q["texto"]]["conteudo"] for q in lida["questoes"]] == [f"{aviso}\n{texto}"] * 2
    lida = prova(f"{aviso}\n{texto}\nQuem lê?", f"{aviso}\n{texto}\n(Almanaque dos Sinos)")
    chamadas.separar_o_comum(lida)
    assert [q["texto"] for q in lida["questoes"]] == ["1", "1"] and list(lida["textos"]) == ["1"]


def test_aviso_que_ja_esta_no_enunciado_da_outra():
    aviso = "Nas questões de números 13 e 14, assinale a alternativa em que o sino está escrito corretamente."
    lida = {"questoes": [{"numero": n, "texto": None, "enunciado": aviso, "imagens": [], "alternativas": []} for n in (13, 14)], "textos": {}}
    chamadas.separar_o_comum(lida)
    assert [q["texto"] for q in lida["questoes"]] == [None, None]


def test_aviso_que_a_conferencia_pos_fica_como_esta():
    """A conferência viu na página que o grupo só tem o aviso: a lista da primeira questão não é dele."""
    aviso = "Considere o texto constante da Cartilha dos Sinos para responder às questões de números 35 e 36."
    lida = {"questoes": [{"numero": 35, "texto": "grupo 35", "enunciado": "Relacione os sinos (1; 2) a que se referem (a; b).\n1. Sino da torre velha.\n2. Sino da praça nova.\na. Toca cedo.\nA relação correta é:", "imagens": [], "alternativas": []},
                         {"numero": 36, "texto": "grupo 35", "enunciado": "O sino toca", "imagens": [], "alternativas": []}], "textos": {"grupo 35": {"conteudo": aviso, "imagens": []}}}  # fmt: skip
    chamadas.separar_o_comum(lida)
    assert [q["texto"] for q in lida["questoes"]] == ["grupo 35"] * 2 and lida["textos"]["grupo 35"]["conteudo"] == aviso


def test_a_imagem_da_primeira_vale_para_o_grupo():
    """O caso das duas ficou na primeira, que virou imagem da prova: a outra leva o caso e a mesma imagem."""
    impressa = "A questão, como está na prova impressa:"
    lida = _prova_com_chamada(f"Considere o caso a seguir para responder às questões 10 e 11.\nA pipa pesa 3 gramas.\n{impressa}\n[figura 1]", "A pipa é", imagens=["a.png"])
    lida["questoes"][0]["recorte"] = True
    antes = lida["questoes"][0]["enunciado"]
    chamadas.separar_o_comum(lida)
    um, dois = lida["questoes"]
    assert um["enunciado"] == antes and um["imagens"] == ["a.png"]
    apoio = lida["textos"][dois["texto"]]
    assert "A pipa pesa 3 gramas." in apoio["conteudo"] and "A questão 10, como está na prova impressa:\n[figura 1]" in apoio["conteudo"] and apoio["imagens"] == ["a.png"]


def test_o_caso_do_grupo_que_so_tem_o_aviso_vai_para_as_outras():
    lida = _prova_com_chamada("A pipa pesa 3 gramas e voa a 20 metros do chão da praça.\nO peso da pipa é", "A altura da pipa é", texto="grupo 10")
    lida["textos"] = {"grupo 10": {"conteudo": "Considere o caso a seguir para responder às questões de números 10 e 11.", "imagens": []}}
    lida["questoes"][1]["texto"] = "grupo 10"
    chamadas.separar_o_comum(lida)
    um, dois = lida["questoes"]
    assert um["texto"] == dois["texto"] and "A pipa pesa 3 gramas" in lida["textos"][dois["texto"]]["conteudo"] and um["enunciado"] == "O peso da pipa é"
