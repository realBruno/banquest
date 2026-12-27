"""As instruções da capa e as sobras da folha não fazem parte dos textos nem das questões."""

import json

from programa.regras import bancas, capa

CAPA = "\n".join([
    "Leia cuidadosamente as questões e escolha a resposta que você considera correta.",
    "Marque, na folha intermediária de respostas, a letra correspondente.",
    "Ao sair, você entregará ao fiscal a folha de respostas e este caderno.",
    "Aguarde a ordem do fiscal para abrir este caderno.",
])  # fmt: skip
TEXTO = "A coruja inventada subiu a torre de vidro, olhou a praça inteira e voltou para casa bem devagar."


def _lida(conteudo, imagens=(), **questao):
    q = {"numero": 1, "enunciado": "Segundo o texto, a coruja", "alternativas": ["voa.", "anda."], "texto": "1", "imagens": [], **questao}
    return {"textos": {"1": {"conteudo": conteudo, "imagens": list(imagens)}}, "questoes": [q]}


def test_texto_que_era_so_a_capa_deixa_de_existir():
    lida = _lida(CAPA + "\n[figura 1]\n23.01.2031 tarde\n**Folha Intermediária de Respostas**\n**Língua Portuguesa**", ["a.png"])
    capa.tirar(lida)
    assert lida["textos"] == {} and lida["questoes"][0]["texto"] is None


def test_o_texto_depois_da_capa_fica_com_as_figuras_dele():
    lida = _lida("[figura 1]\n" + CAPA + "\n" + "\n".join(f"[figura {n}]" for n in range(2, 9)) + "\n" + TEXTO + "\n[figura 9]", [f"{n}.png" for n in range(1, 10)])
    capa.tirar(lida)
    assert lida["textos"]["1"] == {"conteudo": TEXTO + "\n[figura 1]", "imagens": ["9.png"]}


def test_o_texto_antes_da_capa_fica():
    lida = _lida(TEXTO + "\nANALISTA DE CORUJAS\n" + CAPA)
    capa.tirar(lida)
    assert lida["textos"]["1"]["conteudo"] == TEXTO


def test_texto_que_so_fala_do_assunto_nao_muda():
    conteudo = "\n".join([
        "Os aparelhos eletrônicos chegaram à torre.", "A coruja desconfiou dos aparelhos eletrônicos.", "Os aparelhos eletrônicos foram embora.", TEXTO,
    ])  # fmt: skip
    lida = _lida(conteudo, enunciado=conteudo)
    capa.tirar(lida)
    assert lida["textos"]["1"]["conteudo"] == conteudo and lida["questoes"][0]["enunciado"] == conteudo


def test_capa_dentro_da_primeira_questao():
    enunciado = CAPA + "\nUse caneta esferográfica preta.\nBoa sorte!\nSegundo a lenda inventada, a coruja"
    lida = _lida(TEXTO, enunciado=enunciado)
    capa.tirar(lida)
    assert lida["questoes"][0]["enunciado"] == "Segundo a lenda inventada, a coruja"


def test_sobras_da_folha():
    assert capa.sem_sobras("**RASCUNHOS** Leia a frase inventada.") == "Leia a frase inventada."
    assert capa.sem_sobras("**RASCUNHOS CONHECIMENTOS GERAIS**\nA coruja") == "**CONHECIMENTOS GERAIS**\nA coruja"
    assert capa.sem_sobras("**____ Caderno de Prova - Tipo 001 Hill III III lllll II**\nA coruja") == "A coruja"
    assert capa.sem_sobras("CADERNO DE PROVA – 107 – ANALISTA DE CORUJAS CONCURSO PÚBLICO 1/2031\nA coruja") == "A coruja"
    assert capa.sem_sobras("a coruja voa. GABARITO 1 C 26 ANULADA 2 D 27 ANULADA") == "a coruja voa."
    assert capa.sem_sobras("220.\n**RASCUNHO.**") == "220."
    assert capa.sem_sobras("po 1 – Cor Branca – Página 4\nA coruja") == "A coruja"
    for certo in ("Rascunhos\nEnviadas", "É preciso manter espaço livre na sala.", "O rascunho da carta", "O caderno de prova é azul."):
        assert capa.sem_sobras(certo) == certo


def test_cabecalho_da_folha_seguinte():
    nucepe = "Concurso Público –Núcleo de Concursos e Promoções de Eventos - NUCEPE **/CARGO:Contador de Corujas de 3ª Classe** "
    assert capa.sem_sobras(nucepe + "A coruja voa") == "A coruja voa"
    assert capa.sem_sobras("Matemática\n**PREFEITURA DE CORUJAS/2031 CONCURSO PÚBLICO**\nLeia o texto.") == "Leia o texto."
    assert capa.sem_sobras("(Autor inventado, 2019).\nPROVA DE REDAÇÃO\n**PREFEITURA DE CORUJAS/2031**") == "(Autor inventado, 2019)."
    assert capa.sem_sobras("a filha’”. **__Universidade Federal Fluminense__**") == "a filha’”."
    assert capa.sem_sobras("[figura 1]\nhttps://www.google.com.br/\nMarque a certa.") == "[figura 1]\nMarque a certa."
    assert capa.sem_sobras("**ão**\nOs três voos da coruja") == "Os três voos da coruja"
    assert capa.sem_sobras("**estão no final da prova.**\nDez corujas") == "Dez corujas"
    assert capa.sem_sobras("trouxe „outras corujas‟ ao texto") == "trouxe ‘outras corujas’ ao texto"
    assert capa.sem_sobras("Der Ausdruck „die Eule“ kann") == "Der Ausdruck „die Eule“ kann"
    assert capa.sem_sobras("**coruja**\n(co·ru·ja) ave") == "**coruja**\n(co·ru·ja) ave"
    assert capa.sem_sobras("\xa0\xa0se corre:") == "\xa0\xa0se corre:"


def test_texto_de_apoio_do_acerto_feito_a_mao(tmp_path):
    q = {"secao": "", "alternativas": ["um", "dois", "três", "quatro"], "imagens": [], "imagens_alternativas": {}, "texto": None}
    lida = {"externa": "vila:1", "textos": {}, "gabarito": {"tipo": "definitivo", "respostas": {"1": "A", "2": "B"}},
            "questoes": [{**q, "numero": 1, "enunciado": "A coruja.\n(Fulano, 2031) No texto, a coruja"}, {**q, "numero": 2, "enunciado": "Outra."}]}  # fmt: skip
    pasta = tmp_path / "vila" / "lidas"
    pasta.mkdir(parents=True)
    (pasta / "1.json").write_text(json.dumps(lida), encoding="utf8")
    acerto = {"separar": {"1": {"ate": "(Fulano, 2031)", "questoes": [1]}}, "textos": {"novo": "O texto perdido."}, "questoes": {"2": {"texto": "novo"}}}
    (pasta.parent / "acertos.json").write_text(json.dumps({"vila:1": acerto}), encoding="utf8")
    lida = bancas.abrir(pasta / "1.json")
    um, dois = lida["questoes"]
    assert um["enunciado"] == "No texto, a coruja" and lida["textos"][um["texto"]]["conteudo"] == "A coruja.\n(Fulano, 2031)"
    assert lida["textos"][dois["texto"]]["conteudo"] == "O texto perdido."


def test_troca_de_um_trecho_na_prova_inteira(tmp_path):
    q = {"secao": "", "alternativas": ["� um", "dois"], "imagens": [], "imagens_alternativas": {}, "texto": "1"}
    lida = {"externa": "vila:1", "textos": {"1": {"conteudo": "Coruja � Leitura", "imagens": []}}, "gabarito": {"tipo": "definitivo", "respostas": {"1": "A"}},
            "questoes": [{**q, "numero": 1, "enunciado": "Pipa � vento"}]}  # fmt: skip
    pasta = tmp_path / "vila" / "lidas"
    pasta.mkdir(parents=True)
    (pasta / "1.json").write_text(json.dumps(lida), encoding="utf8")
    (pasta.parent / "acertos.json").write_text(json.dumps({"vila:1": {"trocas": [["�", "→"]]}}), encoding="utf8")
    lida = bancas.abrir(pasta / "1.json")
    assert (lida["questoes"][0]["enunciado"], lida["questoes"][0]["alternativas"][0], lida["textos"]["1"]["conteudo"]) == ("Pipa → vento", "→ um", "Coruja → Leitura")


def test_acerto_junta_a_palavra_partida_so_quando_e_a_palavra_inteira(tmp_path):
    (tmp_path / "banca/lidas").mkdir(parents=True)
    q = {"numero": 1, "enunciado": "Na ti rinha, a anti rinha foi uti lizada; identi fi cado.", "alternativas": ["ti rinhas", "a ti rinha"], "texto": "t1"}
    (tmp_path / "banca/lidas/p.json").write_text(json.dumps({"externa": "banca:p", "questoes": [q], "textos": {"t1": {"conteudo": "Leia a ti rinha.", "imagens": []}}}))
    (tmp_path / "banca/acertos.json").write_text(json.dumps({"banca:p": {"juntar": ["ti rinha", "uti lizada", "identi fi", "identifi cado"]}}))
    lida = bancas.abrir(tmp_path / "banca/lidas/p.json")
    assert lida["questoes"][0]["enunciado"] == "Na tirinha, a anti rinha foi utilizada; identificado."
    assert lida["questoes"][0]["alternativas"] == ["ti rinhas", "a tirinha"]
    assert lida["textos"]["t1"]["conteudo"] == "Leia a tirinha."
