"""O que é próprio da Vunesp: a capa, a folha de gabaritos, a versão da prova, o órgão e o ano. Tudo inventado."""

import json

import pytest
from testes.test_baixadas import folhas

from programa.fontes import baixadas, vunesp

CERTAS = "ABCDE" * 5


def folha(*cargos):
    """[(linhas do título, respostas)] → o texto de uma folha de gabaritos."""
    return "\n".join("\n".join([*titulo, " ".join(f"{n} - {r}" for n, r in enumerate(respostas, 1))]) for titulo, respostas in cargos)


def escolher(texto, capa, cargo="", quantas=25, nome="prova.pdf"):
    return vunesp.escolher(vunesp.ler_gabarito(texto), capa, [cargo] if cargo else [], quantas, nome)


# A folha de gabaritos


def test_le_varios_cargos_e_a_questao_anulada():
    texto = folha((["001. PROVA OBJETIVA", "PINTOR DE NUVENS"], CERTAS), (["002. PROVA OBJETIVA", "AFINADOR DE SINOS (OPÇÕES: 003, 005 A 007)"], "N" + CERTAS[1:]))
    um, dois = vunesp.ler_gabarito(texto)
    assert um["nome"].endswith("PINTOR DE NUVENS") and um["mapa"][2] == "B" and um["numeros"] == [1]
    assert dois["mapa"][1] is None and dois["numeros"] == [2, 3, 5, 6, 7]


def test_folha_com_questao_faltando_nao_vale():
    assert vunesp.ler_gabarito(folha((["PINTOR DE NUVENS"], CERTAS)).replace("12 - B", "")) == []


def test_numeros_soltos_no_edital_nao_sao_gabarito():
    assert vunesp.ler_gabarito("O prazo é o do item 1 - A do edital, e o recurso, o do item 2 - B.") == []


def test_folha_grande_e_lida_ate_a_ultima_pagina(tmp_path):
    paginas = [[(50, 60 + 14 * k, l) for k, l in enumerate(_linhas([f"{n:03}. PROVA OBJETIVA", f"PINTOR DE NUVENS - TURMA {n}"], CERTAS))] for n in range(1, 46)]
    folhas(tmp_path / "gabarito.pdf", paginas)
    versoes = baixadas.examinar(tmp_path / "gabarito.pdf", "vunesp")["versoes"]
    assert len(versoes) == 45 and versoes[-1]["numeros"] == [45]


def test_anulada_marcada_com_asterisco():
    (um,) = vunesp.ler_gabarito(folha((["PINTOR DE NUVENS"], CERTAS)).replace("12 - B", "12  -  (*)") + "\n(*) Legenda: Questão anulada.")
    assert um["mapa"][12] is None and um["mapa"][13] == "C" and len(um["mapa"]) == 25


def test_cargo_com_espacos_a_mais_ou_com_o_comando_do_negrito():
    texto = folha((["001. PI NTOR DE NUVENS"], CERTAS), (["002. DI RETOR DE SI NOS/ TORRE"], CERTAS[::-1]))
    assert escolher(texto, {"cargo": "Diretor de Sinos/Torre", "questoes": 25})[0]["mapa"][1] == "E"
    texto = folha((["((NG))GABARITO", "001. PINTOR DE NUVENS I – AQUARELA((CL))"], CERTAS), (["((NG))002. PINTOR DE NUVENS I – GUACHE", "FOSCO((CL))"], CERTAS[::-1]))
    assert escolher(texto, {"cargo": "Pintor de Nuvens I – Guache Fosco", "questoes": 25})[0]["mapa"][1] == "E"


def test_codigo_separa_os_cargos_de_mesmo_nome():
    versoes = [{"nome": n, "titulo": [n], "numeros": [], "codigos": vunesp.codigos_do_cargo(n), "mapa": dict(enumerate(r, 1))}
               for n, r in (("Pintor Trainee - CETAC (CÓD. 7010)", CERTAS), ("Pintor Trainee - CETAC (CÓD. 7011)", CERTAS[::-1]))]  # fmt: skip
    assert vunesp.escolher(versoes, {}, ["Pintor Trainee – 7011"], 25)[0]["mapa"][1] == "E"


def test_versoes_seguintes_herdam_o_cargo_escrito_so_na_primeira():
    texto = folha((["PINTOR DE NUVENS", "Versão 1"], CERTAS), (["Versão 2"], CERTAS[::-1]), (["AFINADOR DE SINOS", "Versão 1"], "C" * 25), (["Versão 2"], "D" * 25))
    versoes = vunesp.ler_gabarito(texto)
    assert ["PINTOR" in " ".join(v["titulo"]) for v in versoes] == [True, True, False, False]
    achada, _ = vunesp.escolher(versoes, {"cargo": "Afinador de Sinos", "questoes": 25, "versao": "2"}, [], 25)
    assert set(achada["mapa"].values()) == {"D"}


# A capa


def test_capa_diz_o_numero_o_cargo_as_questoes_e_o_concurso():
    capa = vunesp.ler_capa(
        "CONCURSO PÚBLICO\n012. PROVA OBJETIVA\nPINTOR DE NUVENS\n(Área: Céu Especíﬁ co)\nVocê recebeu sua folha de respostas e este caderno con-\ntendo 60 questões objetivas.",
        "2\nABCD1801/012-PintorNuvens-V3\n1. Texto\nABCD1801/012-PintorNuvens-V3",
    )
    assert capa == {"numero": 12, "tipo": "objetiva", "cargo": "PINTOR DE NUVENS (Área: Céu Específico)", "questoes": 60, "concurso": "ABCD1801", "versao": "3"}


# O gabarito certo


def test_o_cargo_parecido_nao_serve():
    texto = folha((["TÉCNICO EM NUVENS II"], CERTAS), (["AUXILIAR DE SINOS"], CERTAS[::-1]))
    assert escolher(texto, {"cargo": "Técnico em Nuvens II", "questoes": 25})[0]["mapa"][1] == "A"
    assert escolher(texto, {"cargo": "Bibliotecário", "questoes": 25}) == (None, "nenhum cargo da folha é o da prova")


def test_numero_de_questoes_tem_de_ser_o_mesmo():
    achada, porque = escolher(folha((["PINTOR DE NUVENS"], CERTAS)), {"cargo": "Pintor de Nuvens", "questoes": 40})
    assert achada is None and "40 questões" in porque


QUATRO = folha(*((["PINTOR DE NUVENS", f"Versão {n}"], CERTAS[n:] + CERTAS[:n]) for n in (1, 2, 3, 4)))


@pytest.mark.parametrize("nome", ["pintor_v2.pdf", "pintor_versao_2.pdf", "pintor_versao2.pdf", "pintor_versao_ii.pdf", "cadv2.pdf"])
def test_versao_no_nome_do_arquivo(nome):
    achada, _ = escolher(QUATRO, {"cargo": "Pintor de Nuvens", "questoes": 25}, nome=nome)
    assert "Versão 2" in achada["titulo"]


def test_sem_saber_a_versao_a_prova_fica_sem_gabarito():
    achada, porque = escolher(QUATRO, {"cargo": "Pintor de Nuvens", "questoes": 25})
    assert achada is None and "não diz qual" in porque


def test_folha_so_de_um_cargo_escrito_no_edital():
    abre = "A Comissão DIVULGA os gabaritos da prova objetiva para o cargo de Pintor de Nuvens, realizada no\ndia 12 de março."
    texto = folha(([abre, "Versão 1"], CERTAS), (["COMISSÃO DE CONCURSO", "Versão 2"], CERTAS[::-1]))
    assert escolher(texto, {"cargo": "Pintor de Nuvens", "questoes": 25, "versao": "2"})[0]["mapa"][1] == "E"
    assert escolher(texto, {"cargo": "Afinador de Sinos", "questoes": 25, "versao": "2"})[0] is None


def test_cargo_citado_no_edital_da_folha_nao_vale_mais_que_o_do_titulo():
    abre = "A Comissão DIVULGA os gabaritos das provas dos cargos de\nAfinador de Sinos\ne Pintor de Nuvens, realizadas no dia 12."
    texto = folha(([abre, "PINTOR DE NUVENS"], CERTAS), (["AFINADOR DE SINOS"], CERTAS[::-1]))
    assert escolher(texto, {"cargo": "Afinador de Sinos", "questoes": 25})[0]["mapa"][1] == "E"


def test_depois_dos_recursos_vale_mais_que_o_preliminar():
    antes, depois = (vunesp.ler_gabarito(folha((["PINTOR DE NUVENS"], r)))[0] for r in (CERTAS, "N" + CERTAS[1:]))
    versoes = [{**antes, "preliminar": True, "arquivo": "gab_preliminar.pdf"}, {**depois, "preliminar": False, "arquivo": "gab_apos_recursos.pdf"}]
    assert vunesp.escolher(versoes, {"cargo": "Pintor de Nuvens", "questoes": 25}, [], 25)[0]["mapa"][1] is None


def test_dois_gabaritos_diferentes_para_o_mesmo_cargo_nao_servem():
    texto = folha((["PINTOR DE NUVENS"], CERTAS), (["PINTOR DE NUVENS"], CERTAS[::-1]))
    assert escolher(texto, {"cargo": "Pintor de Nuvens", "questoes": 25})[0] is None


def _lida(gabarito=None, troca=lambda n: False):
    """Vinte e cinco questões; `troca`: em quais as alternativas estão em outra ordem."""
    questoes = []
    for n in range(1, 26):
        alternativas = [f"a nuvem passou {n * 10 + k} vezes por cima da vila" for k in range(5)]
        questoes.append({"numero": n, "enunciado": f"Sobre a nuvem {n}, que passou devagar, assinale a certa.", "alternativas": alternativas[::-1] if troca(n) else alternativas})
    return {"questoes": questoes, "codigo_do_concurso": "PMAR1801", "gabarito": gabarito and {"respostas": {str(n): r for n, r in enumerate(gabarito, 1)}}}


def test_descobre_a_versao_pelas_questoes_iguais_de_outra_prova():
    ficha = {"concurso": "PMAR1801", "da_vunesp": {"cargo": "Pintor de Nuvens", "questoes": 25}, "versoes": vunesp.ler_gabarito(QUATRO)}
    terceira = CERTAS[3:] + CERTAS[:3]
    conhecidas = vunesp.respostas_conhecidas([_lida(terceira)])
    assert vunesp.descobrir_versao(ficha, _lida(), conhecidas, [], 25, "prova.pdf") == "3"
    # Com as alternativas em outra ordem, a certa é a do mesmo texto: aqui o A da irmã virou E, e nenhuma versão serve.
    assert vunesp.descobrir_versao(ficha, _lida(troca=lambda n: True), conhecidas, [], 25, "prova.pdf") is None
    outra_ordem = vunesp.respostas_conhecidas([_lida("".join("EDCBA"["ABCDE".index(r)] for r in terceira), troca=lambda n: True)])
    assert vunesp.descobrir_versao(ficha, _lida(), outra_ordem, [], 25, "prova.pdf") == "3"
    # Só quatro questões em comum: não dá para saber.
    poucas = {"PMAR1801": dict(list(conhecidas["PMAR1801"].items())[:4])}
    assert vunesp.descobrir_versao(ficha, _lida(), poucas, [], 25, "prova.pdf") is None
    # As questões iguais têm respostas que nenhuma versão dá: também não.
    assert vunesp.descobrir_versao(ficha, _lida(), vunesp.respostas_conhecidas([_lida("A" * 25)]), [], 25, "prova.pdf") is None


# O órgão e o ano


@pytest.mark.parametrize(
    "endereco,cargo,esperado",
    [
        ("pintor-prefeitura-aruja-sp-vunesp-2019", "Pintor", ("prefeitura-aruja-sp", 2019)),
        ("pintor-camara-de-itatiba-sp-fundacao-vunesp-2025", "Pintor", ("camara-de-itatiba-sp", 2025)),
        ("pintor-de-nuvens-cetesb-vunesp-2009", "Pintor de Nuvens", ("cetesb", 2009)),
        ("pintor-de-nuvens-imprensa-oficial-s~cfe19403", "Pintor de Nuvens", ("Imprensa Oficial/SP", None)),
        ("pintor-de-nuvens-prefeitura-aruja-sp-v~cfe19403", "Pintor de Nuvens", ("prefeitura-aruja-sp", None)),
        ("pintor-de-nuv~cfe19403", "Pintor de Nuvens", (None, None)),
    ],
)
def test_endereco_diz_o_orgao_e_o_ano(endereco, cargo, esperado):
    assert vunesp.do_endereco(endereco, cargo) == esperado


@pytest.mark.parametrize(
    "nome,sigla",
    [("MP_SP", "MPE/SP"), ("MPSP", "MPE/SP"), ("Pref. Arujá_SP", "Pref. Arujá/SP"), ("prefeitura-de-aruja-sp", "Pref. Arujá/SP"), ("camara-de-itatiba-sp", "Câmara Itatiba/SP"),
     ("Campus de Araçatuba", "UNESP"), ("Polícia Militar_SP", "PM/SP"), ("TJ_PA", "TJ/PA"), ("saae-de-aruja-sp", "SAAE Arujá/SP"), ("IPREX", "IPREX")],
)  # fmt: skip
def test_orgao_do_nome(nome, sigla):
    assert vunesp.orgao(nome, baixadas.orgao_da_sigla, ["PREFEITURA MUNICIPAL DE ARUJÁ", "Arujá"])[0] == sigla


def test_pedaco_do_cargo_cortado_nao_e_orgao():
    assert vunesp.orgao("Redes e Tel~8a409d4e", baixadas.orgao_da_sigla) is None


def test_provas_do_mesmo_concurso_ensinam_o_orgao_e_o_ano():
    casa = ("Pref. Arujá/SP", "Prefeitura de Arujá/SP")
    provas = [
        {"orgao": casa, "ano": 2019, "concurso": "PMAR1801"},
        {"orgao": None, "ano": None, "concurso": "PMAR1801"},
        {"orgao": ("Pref. Arujá", "Prefeitura de Arujá"), "ano": 2004, "concurso": "PMAR2402"},  # a página errou o ano
        {"orgao": None, "ano": None, "concurso": None},
    ]
    vunesp.completar_orgaos(provas)
    assert [(p["orgao"], p["ano"]) for p in provas] == [(casa, 2019), (casa, 2019), (casa, 2024), (None, None)]


# O texto


def test_letra_dupla_e_hifen_da_quebra():
    lida = vunesp.limpar({"questoes": [{"enunciado": "Especíﬁ cos e denun\u00ad ciando", "alternativas": ["gené\u00adrica", ""]}], "textos": {"1": {"conteudo": "ﬂor"}}})
    assert lida["questoes"][0] == {"enunciado": "Específicos e denunciando", "alternativas": ["genérica", ""]} and lida["textos"]["1"]["conteudo"] == "flor"


# Tudo junto


def _questoes(quantas=25, y0=120):
    paginas, y, itens = [], y0, []
    for n in range(1, quantas + 1):
        if y > 640:
            paginas.append(itens)
            y, itens = y0, []
        itens.append((50, y, f"{n}. Sobre a nuvem de numero {n}, que passou devagar, assinale a certa."))
        itens += [(60, y + 14 * (k + 1), f"({letra}) a nuvem {letra.lower()}{n} mudou de forma") for k, letra in enumerate("ABCDE")]
        y += 100
    return [*paginas, itens]


def _baixar(origem, pasta, cargo, versao, folha_de_gabaritos):
    capa = [(50, 80, "CONCURSO PÚBLICO"), (50, 110, "003. PROVA OBJETIVA"), (50, 130, cargo), (50, 200, "Você recebeu sua folha de respostas e este caderno contendo 25 questões objetivas.")]
    paginas = [[*itens, (50, 800, f"PMAR1801/003-Pintor{versao}")] for itens in _questoes()]
    folhas(origem / pasta / "prova.pdf", [capa, *paginas])
    folhas(origem / pasta / "gabarito.pdf", [[(50, 60 + 14 * k, l) for k, l in enumerate(folha_de_gabaritos)]])


def _linhas(titulo, respostas):
    pares = [f"{n} - {r}" for n, r in enumerate(respostas, 1)]
    return [*titulo, *("   ".join(pares[k : k + 5]) for k in range(0, len(pares), 5))]


def test_le_a_pasta_inteira(tmp_path):
    origem, fontes = tmp_path / "Vunesp", tmp_path / "fontes"
    titulos = [["GABARITO", "003. PROVA OBJETIVA", "PINTOR DE NUVENS", f"Versão {n}"] for n in (1, 2)]
    dupla = _linhas(titulos[0], CERTAS) + _linhas(titulos[1], CERTAS[::-1])
    _baixar(origem, "Pintor de Nuvens - Pref. Arujá_SP - VUNESP - 2019", "PINTOR DE NUVENS", "-V2", dupla)
    baixadas.preparar(fontes, lambda m: None, 1, nome="vunesp", origem=origem)
    (lida,) = [json.loads(p.read_text(encoding="utf8")) for p in (fontes / "vunesp" / "lidas").glob("*.json")]
    assert (lida["banca"], lida["sigla"], lida["ano"], lida["cargo_pagina"]) == ("Vunesp", "Pref. Arujá/SP", 2019, "Pintor de Nuvens")
    assert lida["versao"] == baixadas.LEITORES["vunesp"] and lida["codigo_do_concurso"] == "PMAR1801"
    assert len(lida["questoes"]) == 25 and [lida["gabarito"]["respostas"][str(n)] for n in (1, 2)] == ["E", "D"]


def test_limpa_o_que_ficou_grudado_na_questao():
    lida = {
        "textos": {},
        "questoes": [
            {"numero": 20, "enunciado": "**r a s c u n h o**\n**Atualidades**\nO sino tocou:\n• \x07cedo.", "alternativas": ["um", "dois", "três", "quatro", "de \xadbronze. **r a s c u n h o** **Noções de Informática**"]},
            {"numero": 25, "enunciado": "**A torre**\nPMIP1801/004-Sineiro\nA torre", "alternativas": ["a", "b", "c", "d", "à realidade **R a s c u n h o**\nDe acordo com o quadro a seguir, responda às questões de números **26** a **28**."]},
            {"numero": 30, "enunciado": "PMIP1801/004-Sineiro\nAcertaram", "alternativas": ["**Matemática**", "Parágrafos e Rascunho", "Rascunho", "o sino R A S C U N H O", "66 pessoas acertaram a questão de número 4."]},
        ],
    }  # fmt: skip
    a, b, c = vunesp.limpar(lida)["questoes"]
    assert a["enunciado"] == "O sino tocou:\n• cedo." and a["alternativas"][-1] == "de bronze."
    assert b["enunciado"].startswith("**A torre**\n") and b["alternativas"][-1] == "à realidade"
    assert c["enunciado"] == "Acertaram" and c["alternativas"][:4] == ["**Matemática**", "Parágrafos e Rascunho", "Rascunho", "o sino"] and c["alternativas"][-1].endswith("número 4.")


def test_questao_que_engoliu_outra_fica_de_fora():
    boa = {"numero": 1, "enunciado": "O sino (A) e o (B) tocam", "alternativas": ["a", "b"]}
    ruim = {"numero": 2, "enunciado": "O sino\n(A) um. (B) dois. (C) três. (D) quatro.", "alternativas": ["a", "b"]}
    assert vunesp.inteiras([boa, ruim]) == [boa]


def test_titulo_do_texto_fica_na_linha_dele():
    corpo = "O carteiro da Vila Inventada guarda as cartas sem dono numa gaveta forrada de musgo, e as lê para os gatos."
    prova = {"textos": {"1": {"conteudo": f"*Cartas sem dono* {corpo}"}}, "questoes": [{"numero": 1, "alternativas": [], "enunciado": f"*Vila* {corpo}"}]}
    vunesp.limpar(prova)
    assert prova["textos"]["1"]["conteudo"] == f"*Cartas sem dono*\n{corpo}"
    assert prova["questoes"][0]["enunciado"] == f"*Vila* {corpo}"  # uma palavra em itálico no começo da questão não é título


def test_carimbo_da_impressao_no_pe_da_folha():
    questao = {"numero": 5, "enunciado": "O sino toca às", "alternativas": ["seis horas.", "sete horas. ABCD/011-Sineiro 12/7/2007 10:20:40 12/7/2007 10:20:40", "10:20 de 12/7/2007."]}
    assert vunesp.limpar({"questoes": [questao], "textos": {}})["questoes"][0]["alternativas"] == ["seis horas.", "sete horas.", "10:20 de 12/7/2007."]


def test_titulo_da_secao_em_versalete():
    assert [vunesp._titulo_da_secao(t) for t in ("cONHECIMENTOS eSPECÍFICOS", "ConheCimentos GerAis", "LÍNGUA PORTUGUESA", "Noções de Informática")] == [
        "Conhecimentos específicos", "Conhecimentos gerais", "LÍNGUA PORTUGUESA", "Noções de Informática"]  # fmt: skip


def test_hifen_repetido_na_outra_linha_e_marca_sozinha():
    questao = {"numero": 1, "enunciado": "As creches e pré\u00ad -escolas da vila", "alternativas": ["encontram-se\n**", "o sino", "*", "*\n**\n***"]}
    q = vunesp.limpar({"questoes": [questao], "textos": {}})["questoes"][0]
    assert q["enunciado"] == "As creches e pré-escolas da vila"
    assert q["alternativas"] == ["encontram-se", "o sino", "*", "*\n**\n***"]  # o desenho que um programa imprime fica
