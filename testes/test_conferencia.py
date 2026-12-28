"""A conferência das provas lidas antes de entrarem no programa. Questões inventadas; cada defeito tem o seu teste."""

import json
import subprocess
import sys
from collections import Counter

import pymupdf
import pytest
from testes.test_baixadas import CERTAS, folhas

from programa.fontes import baixadas
from programa.regras import banco, bancas, conferencia, ilegiveis, pdf

COISAS = ["neblina azul", "farol antigo", "ponte de vidro", "moinho torto", "sino rachado", "mapa rasgado", "bússola cega", "relógio parado", "barco virado", "poço seco"]
VERBOS = ["atravessa a vila", "assusta os pombos", "ilumina a praça", "encanta o prefeito", "espanta a chuva"]
TEXTO = ["O carteiro da Vila Inventada guarda as cartas sem dono", "numa gaveta forrada de musgo, e todas as noites lê uma", "delas em voz alta para os gatos do telhado vizinho."]


def pergunta(n):
    return f"O {COISAS[n % 10]} número {n * 7} {VERBOS[n % 5]} e deixa no chão, ao amanhecer, um rastro de"


def opcoes(n):
    return [f"{n * 3 + k} {coisa} pequenas." for k, coisa in enumerate(["conchas", "sementes", "moedas", "penas", "pedras"])]


def linhas_da_prova(quantas=20, mudar=None, antes=None):
    """As folhas de uma prova de uma coluna, 5 questões em cada. `mudar(n, linhas, y)` devolve as linhas da questão n de outro jeito;
    `antes`: {n: linhas impressas em cima da questão n}."""
    paginas = []
    for n in range(1, quantas + 1):
        if (n - 1) % 5 == 0:
            paginas.append([(43, 40, "PREFEITURA DE VILA INVENTADA"), (250, 815, f"ABCD1801/001-Carteiro {len(paginas) + 2}")])
            y = 80
        for texto in (antes or {}).get(n, ()):
            paginas[-1].append((43, y, texto))
            y += 13
        linhas = [(43, y, f"{n}. {pergunta(n)}")] + [(60, y + 14 + 13 * k, f"({letra}) {texto}") for k, (letra, texto) in enumerate(zip("ABCDE", opcoes(n)))]
        paginas[-1] += mudar(n, linhas, y) if mudar else linhas
        y += 100
    return paginas


def lida(quantas=20, **questoes):
    """A leitura certa dessa prova; `questoes`: {"q3": {"enunciado": ...}} põe um defeito na questão 3."""
    todas = [{"numero": n, "secao": "Conhecimentos Específicos", "texto": None, "enunciado": pergunta(n), "alternativas": opcoes(n), "imagens": [], "imagens_alternativas": {},
              **questoes.get(f"q{n}", {})} for n in range(1, quantas + 1)]  # fmt: skip
    return {"externa": "vunesp:inventada", "arquivo": "inventada.pdf", "banca": "Vunesp", "slug": "vila-2020", "concurso": "Prefeitura de Vila Inventada", "sigla": "", "ano": 2020,
            "cargo_pagina": "Carteiro", "com_texto": True, "gabarito": {"tipo": "definitivo", "respostas": {str(n): CERTAS[n - 1] for n in range(1, quantas + 1)}},
            "questoes": todas, "textos": {}}  # fmt: skip


def conferir(prova, paginas=None, contar=None, desenhar=None):
    documento = pymupdf.open(stream=folhas(None, paginas or linhas_da_prova(len(prova["questoes"]))), filetype="pdf")
    if desenhar:
        desenhar(documento)
        documento = pymupdf.open(stream=documento.tobytes(), filetype="pdf")
    return conferencia.conferir(prova, documento, "vunesp", contar)


def motivos(achado):
    """{número: tipos} das vermelhas."""
    assert achado["prova"] == []
    return {n: {m[0] for m in q["motivos"]} for n, q in achado["questoes"].items() if q["cor"] == conferencia.VERMELHA}


def test_a_prova_lida_certa_fica_toda_verde():
    achado = conferir(lida())
    assert motivos(achado) == {} and conferencia.cores(achado) == {conferencia.VERDE: 20}


# O texto da questão


def test_pedaco_de_outra_questao_colado():
    achado = conferir(lida(q3={"enunciado": pergunta(3) + "\n" + pergunta(8)}))
    assert motivos(achado) == {3: {"sobra"}} and "outro lugar da prova" in achado["questoes"][3]["motivos"][0][1]


def test_trecho_que_a_prova_nao_tem():
    assert motivos(conferir(lida(q4={"alternativas": [opcoes(4)[0] + " Rodapé de outro caderno.", *opcoes(4)[1:]]}))) == {4: {"sobra"}}


def test_alternativa_cortada():
    assert motivos(conferir(lida(q5={"alternativas": [*opcoes(5)[:4], "19"]}))) == {5: {"corte"}}


def test_frases_fora_de_ordem():
    inicio, fim = pergunta(6)[:42], pergunta(6)[42:]
    assert "ordem" in motivos(conferir(lida(q6={"enunciado": f"{fim} {inicio}"})))[6]


def test_o_fim_da_alternativa_foi_para_a_questao_seguinte():
    fim = "e um bilhete assinado pelo carteiro da vila."
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: linhas + [(75, y + 79, fim)] if n == 7 else linhas)
    achado = conferir(lida(q8={"enunciado": f"{fim} {pergunta(8)}"}), paginas)
    assert "seguinte" in motivos(achado)[7] and "sobra" in motivos(achado)[8]


def test_instrucoes_da_capa_na_questao_um():
    capa = "Confira seus dados na folha de respostas. A duração da prova é de 3 horas."
    assert motivos(conferir(lida(q1={"enunciado": f"{capa} {pergunta(1)}"})))[1] >= {"capa", "sobra"}


def test_rodape_no_meio_nao_e_falta():
    assert "corte" not in motivos(conferir(lida())).get(5, set())


# As alternativas


def test_alternativas_iguais_ou_a_menos():
    achado = conferir(lida(q2={"alternativas": [*opcoes(2)[:4], opcoes(2)[0]]}))
    assert "alternativas" in motivos(achado)[2]
    assert motivos(conferir(lida(q2={"alternativas": opcoes(2)[:4]})))[2] == {"nao lida"}


def test_quadro_de_dados_dentro_da_ultima_alternativa():
    dados = "Dados: densidade da neblina = 3 gotas"
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: linhas + [(60, y + 80, dados)] if n == 9 else linhas)
    assert motivos(conferir(lida(q9={"alternativas": [*opcoes(9)[:4], f"{opcoes(9)[4]}\n{dados}"]}), paginas)) == {9: {"dados"}}


def test_questao_que_a_leitura_nao_achou():
    prova = lida()
    del prova["questoes"][11]
    achado = conferir(prova)
    assert "nao lida" in motivos(achado)[12]


# O texto de apoio


def com_texto(texto_das=(11, 12, 13), aviso="Leia o texto para responder às questões de números 11 a 13."):
    prova = lida()
    prova["textos"] = {"1": {"conteudo": " ".join(TEXTO), "imagens": []}}
    for q in prova["questoes"]:
        q["texto"] = "1" if q["numero"] in texto_das else None
    return prova, linhas_da_prova(antes={11: [aviso, *TEXTO]})


def test_texto_do_grupo_em_todas():
    assert motivos(conferir(*com_texto())) == {}


def test_texto_so_na_primeira_do_grupo():
    assert motivos(conferir(*com_texto(texto_das=(11,)))) == {12: {"sem texto"}, 13: {"sem texto"}}


def test_texto_do_grupo_na_questao_de_fora():
    prova, paginas = com_texto(texto_das=(11, 12, 13, 14))
    prova["textos"]["1"]["conteudo"] = "Texto para as questões 11 a 13. " + prova["textos"]["1"]["conteudo"]
    assert "texto de outra" in motivos(conferir(prova, paginas))[14]


def test_texto_do_grupo_cortado():
    prova, paginas = com_texto()
    prova["textos"]["1"]["conteudo"] = " ".join(TEXTO[:2])
    assert motivos(conferir(prova, paginas)) == {n: {"corte", "sem texto"} for n in (11, 12, 13)}


def test_cita_o_texto_e_nao_tem_nenhum():
    fala = "De acordo com o texto, o carteiro lê as cartas para"
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: [(43, y, f"{n}. {fala}"), *linhas[1:]] if n == 16 else linhas)
    assert motivos(conferir(lida(q16={"enunciado": fala, "secao": "Língua Portuguesa"}), paginas)) == {16: {"sem texto"}}


# Figuras, fórmulas e sinais


def test_fala_de_uma_figura_que_nao_mostra():
    fala = "Observe a charge e assinale o que o carteiro perdeu na ponte."
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: [(43, y, f"{n}. {fala}"), *linhas[1:]] if n == 2 else linhas)
    assert motivos(conferir(lida(q2={"enunciado": fala}), paginas)) == {2: {"sem figura"}}


def do_expoente(documento):
    antes, tamanho = "O moinho gira 10", 10
    fim = 60 + pymupdf.get_text_length(antes, fontsize=tamanho)
    documento[0].insert_text((60, 470), antes, fontsize=tamanho)
    documento[0].insert_text((fim, 467), "3", fontsize=6)
    documento[0].insert_text((fim + 4, 470), " vezes por dia.", fontsize=tamanho)


def espaco_na_quarta(n, linhas, y):
    """A questão 5 mais para baixo, e a linha do expoente cabe na 4."""
    return [(x, altura + 10, texto) for x, altura, texto in linhas] if n == 5 else linhas


@pytest.mark.parametrize("escrito, vermelha", [("103", True), ("10³", False), ("10^3", False)])
def test_expoente_que_virou_numero_comum(escrito, vermelha):
    paginas = linhas_da_prova(mudar=espaco_na_quarta)
    achado = conferir(lida(q4={"alternativas": [*opcoes(4)[:4], f"{opcoes(4)[4]} O moinho gira {escrito} vezes por dia."]}), paginas, desenhar=do_expoente)
    assert ("expoente" in motivos(achado).get(4, set())) == vermelha


def da_fracao(documento):
    p = documento[0]
    p.insert_text((420, 75), "5", fontsize=8)
    p.insert_text((420, 86), "4", fontsize=8)
    p.draw_line((418, 77.5), (427, 77.5), width=0.5)


def test_fracao_que_perdeu_o_traco():
    assert "fracao" in motivos(conferir(lida(q1={"enunciado": pergunta(1) + " 5 4"}), desenhar=da_fracao))[1]


def test_letra_que_nao_se_le():
    achado = conferir(lida(q3={"alternativas": ["\ue012 conchas", *opcoes(3)[1:]]}))
    assert "ilegivel" in motivos(achado)[3]


def test_sublinhado_mais_comprido_que_as_palavras():
    def regua(documento):
        documento[0].draw_line((43, 182), (560, 182), width=0.7)

    marcada = pergunta(2).replace("número 14", "__número 14__")
    curto = pergunta(2)
    assert "sublinhado" in motivos(conferir(lida(q2={"enunciado": "__" + curto + "__"}), desenhar=regua))[2]
    assert motivos(conferir(lida(q2={"enunciado": marcada}))) == {}


def test_palavras_partidas_coladas_e_com_hifen_da_linha():
    vezes = Counter({"tirinha": 900, "da": 90000, "vila": 5000, "acordo": 80000, "de": 90000, "conhecimento": 50000})
    def contar(palavras):
        return {p: vezes[p] for p in palavras}

    assert conferencia.das_palavras(["a ti rinha da vila"], contar(["ti", "rinha", "tirinha", "da", "vila"])) == [("palavra", "“ti rinha”, e não “tirinha”")]
    assert conferencia.das_palavras(["deacordo"], contar(["deacordo", "de", "acordo"])) == [("palavra", "“deacordo”, e não “de acordo”")]
    assert conferencia.das_palavras(["o conheci-mento da vila"], contar(["conhecimento", "conheci", "mento", "da", "vila"]))[-1] == ("palavra", "“conheci-mento”, e não “conhecimento”")
    assert conferencia.das_palavras(["a tirinha da vila"], contar(["tirinha", "da", "vila"])) == []


def test_palavra_com_um_espaco_escondido_na_pagina():
    """O PDF diz "econo mistas", e na página não há vão nenhum ali; "a fim" tem o vão, e fica."""
    doc = pymupdf.open()
    pagina = doc.new_page(width=595, height=842)
    pagina.insert_text((43, 100), "Os econo ", fontsize=10)
    pagina.insert_text((43 + pymupdf.get_text_length("Os econo", fontsize=10), 100), "mistas sem pre a fim", fontsize=10)
    papel, vezes = conferencia.Folhas(doc, "vunesp", []), {"economistas": 106, "econo": 9, "mistas": 182, "sempre": 900, "sem": 800, "pre": 50, "os": 5000, "a": 9000, "fim": 900, "afim": 40}
    assert papel.sem_vao() == {("econo", "mistas")}
    assert conferencia.palavras_erradas(["Os econo mistas sem pre a fim"], vezes, papel) == {"econo mistas": "economistas"}


def test_prova_com_as_letras_trocadas_espera_inteira():
    assert "letras do PDF" in conferir(lida(), contar=lambda palavras: dict.fromkeys(palavras, 0))["prova"][0]


# A resposta


def test_resposta_a_mostra():
    def mudar(n, linhas, y):
        certa = "ABCDE".index(CERTAS[n - 1]) + 1
        return [(*l, "hebo") if k == certa else l for k, l in enumerate(linhas)]

    prova = lida(**{f"q{n}": {"alternativas": [f"**{a}**" if k == "ABCDE".index(CERTAS[n - 1]) else a for k, a in enumerate(opcoes(n))]} for n in (1, 2, 3)})
    assert motivos(conferir(prova, linhas_da_prova(mudar=mudar))) == {n: {"resposta"} for n in (1, 2, 3)}


def test_a_marca_em_branco_sobre_branco_nao_e_resposta_a_mostra():
    """Nas provas antigas da FCC, a certa é impressa "(C))", com o segundo parêntese em branco: ninguém vê."""
    def destaque(cor):
        pagina = pymupdf.open().new_page()
        for k, letra in enumerate("ABCDE"):
            pagina.insert_text((43, 100 + 14 * k), f"({letra})", fontsize=10)
            if letra == "C":
                pagina.insert_text((43 + pymupdf.get_text_length("(C)", fontsize=10), 100 + 14 * k), ")", fontsize=10, color=cor)
        papel = type("Papel", (), {"documento": [pagina], "regioes": lambda _, numero: [(0, pagina.rect)]})()
        return conferencia._destaque(papel, 1)

    assert len(set(destaque((1, 1, 1)).values())) == 1
    assert [letra for letra, (cor, _) in destaque((1, 0, 0)).items() if cor] == ["C"]


def test_a_mesma_questao_com_outra_resposta_em_outra_prova():
    um, outro = lida()["questoes"], lida()["questoes"]
    um, outro = ([{**q, "resposta": CERTAS[q["numero"] - 1]} for q in qs] for qs in (um, outro))
    outro[4]["resposta"] = "A"
    outro[5]["alternativas"] = outro[5]["alternativas"][::-1]  # em outra ordem, a letra muda e a resposta é a mesma
    outro[5]["resposta"] = "ABCDE"[4 - "ABCDE".index(CERTAS[5])]
    achadas, iguais = conferencia.respostas_diferentes([("x:1", um), ("x:2", outro)])
    assert achadas == {"x:1": {5: ("E", "A", "x:2")}, "x:2": {5: ("A", "E", "x:1")}} and iguais["x:1"] == 19


def test_gabarito_de_outra_prova_segura_a_prova_toda():
    achado = {"prova": [], "questoes": {n: {"cor": "verde", "motivos": []} for n in range(1, 21)}}
    resultado = {e: json.loads(json.dumps(achado), object_hook=lambda d: {int(k) if k.isdigit() else k: v for k, v in d.items()}) for e in ("x:1", "x:2", "x:3")}
    certas = [{**q, "resposta": CERTAS[q["numero"] - 1]} for q in lida()["questoes"]]
    trocadas = [{**q, "resposta": CERTAS[q["numero"]]} for q in certas]
    conferencia._cruzar(resultado, [("x:1", certas), ("x:2", certas), ("x:3", trocadas)])
    assert resultado["x:3"]["prova"] and not resultado["x:1"]["prova"]


# O recorte


def test_recorte_tem_de_mostrar_todas_as_alternativas():
    enunciado = f"{pergunta(3)}\n{ilegiveis.IMPRESSA}\n[figura 1]"
    inteiro = {"enunciado": enunciado, "imagens": ["x.png"], "recorte": True, "areas": [[1, [40, 268, 560, 350]]]}
    assert motivos(conferir(lida(q3=inteiro))) == {}
    assert conferir(lida(q3=inteiro))["questoes"][3]["cor"] == conferencia.AMARELA
    assert motivos(conferir(lida(q3={**inteiro, "areas": [[1, [40, 268, 560, 320]]]}))) == {3: {"recorte"}}
    assert motivos(conferir(lida(q3={**inteiro, "areas": [[1, [40, 268, 560, 450]]]}))) == {3: {"recorte"}}


# O comando


@pytest.fixture
def sala(tmp_path):
    """Uma prova lida e o PDF dela, com três defeitos: um que a imagem impressa conserta e dois que não."""
    fala = "Observe a charge e assinale o que o carteiro perdeu na ponte."
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: [(43, y, f"{n}. {fala}"), *linhas[1:]] if n == 2 else linhas)
    prova = lida(q2={"enunciado": fala}, q7={"enunciado": pergunta(7) + " " + pergunta(9)})
    (tmp_path / "vunesp" / "lidas" / "imagens").mkdir(parents=True)
    (tmp_path / "vunesp" / "inventada").write_bytes(folhas(None, paginas))
    (tmp_path / "vunesp" / "lidas" / "inventada.json").write_text(json.dumps(prova), encoding="utf8")
    return tmp_path


def rodar(*argumentos):
    return subprocess.run([sys.executable, "-m", *map(str, argumentos)], capture_output=True, text=True, check=True).stdout


def test_comando_poe_a_imagem_escreve_a_sala_de_espera_e_so_o_que_passou_entra(sala):
    dados = banco.preparar(sala / "dados")
    saida = rodar("programa.conferir_provas", "vunesp", "--pasta", sala, "--dados", dados, "--processos", 1, "--amostra", 5)
    assert "1 provas passam" in saida and "18 verdes, 1 amarelas e 1 vermelhas" in saida and "PARE" in saida
    assert saida.count("vunesp:inventada#") == 5 and "vunesp:inventada#7" not in saida.split("PDF:")[1].split("\n")
    espera = (sala / "vunesp" / "sala-de-espera.txt").read_text(encoding="utf8")
    assert "questão 7: tem um trecho que não é dela" in espera and "questão 2" not in espera
    dois = json.loads((sala / "vunesp" / "lidas" / "inventada.json").read_text(encoding="utf8"))["questoes"][1]
    assert dois["recorte"] and (sala / "vunesp" / "lidas" / "imagens" / dois["imagens"][0]).is_file()
    saida = rodar("programa.trazer_provas", "vunesp", "--dados", dados, "--fontes", sala)
    assert "1 prova, 19 questões novas" in saida


def test_prova_sem_conferencia_nao_entra(sala):
    dados = banco.preparar(sala / "dados")
    assert "0 provas" in rodar("programa.trazer_provas", "vunesp", "--dados", dados, "--fontes", sala)
    from contextlib import closing

    with closing(banco.abrir(dados)) as con:  # sem pedir a conferência (as outras bancas), entra como antes
        assert bancas.trazer(con, dados, sala, "vunesp")[0]["provas"] == 1


def test_muitas_questoes_com_defeito_seguram_a_prova():
    prova = lida(**{f"q{n}": {"enunciado": pergunta(n) + " " + pergunta(n + 9)} for n in range(1, 7)})
    assert "a leitura se perdeu" in conferir(prova)["prova"][0]


# Os consertos


def saber(palavras):
    return dict.fromkeys(palavras, 5000)


def test_espacos_que_a_leitura_perdeu_voltam_pela_pagina():
    espacos = conferencia.Espacos("Em – a forma verbal teria está em-\npregada em São Paulo. – no verão")
    assert espacos.coladas("aformaverbal**teria**estáempregada", saber) == {"aformaverbal**teria**estáempregada": "a forma verbal **teria** está empregada"}
    assert espacos.coladas("emSãoPaulo.–no verão", saber) == {"emSãoPaulo.–no": "em São Paulo. – no"}
    assert espacos.coladas("está empregada em São Paulo", saber) == {}
    assert conferencia.Espacos("a-solidao-dos-especialistas- -explicam").coladas("a-solidao-dos-especialistas-explicam", saber) == {}


def test_texto_do_grupo_que_faltava_vem_da_pagina(tmp_path):
    prova, paginas = com_texto(texto_das=())
    (tmp_path / "vunesp" / "lidas" / "imagens").mkdir(parents=True)
    (tmp_path / "vunesp" / "inventada").write_bytes(folhas(None, paginas))
    caminho = tmp_path / "vunesp" / "lidas" / "inventada.json"
    caminho.write_text(json.dumps(prova), encoding="utf8")
    achado = conferencia.conferir_banca(tmp_path, "vunesp", processos=1)["vunesp:inventada"]
    assert conferencia.cores(achado) == {conferencia.VERDE: 20}
    agora = json.loads(caminho.read_text(encoding="utf8"))
    doze = next(q for q in agora["questoes"] if q["numero"] == 12)
    assert "gatos do telhado vizinho" in agora["textos"][doze["texto"]]["conteudo"]
    assert next(q for q in agora["questoes"] if q["numero"] == 14)["texto"] is None


def test_lacuna_que_sumiu():
    fala = "Assinale a alternativa que completa a lacuna da placa: É proibido na ponte."
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: [(43, y, f"{n}. {fala}"), *linhas[1:]] if n == 6 else linhas)
    assert motivos(conferir(lida(q6={"enunciado": fala}), paginas)) == {6: {"lacuna"}}


def test_alternativas_que_a_prova_repetiu_mesmo_nao_sao_defeito():
    iguais = [*opcoes(3)[:4], opcoes(3)[1]]
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: [*linhas[:5], (60, y + 66, f"(E) {iguais[4]}")] if n == 3 else linhas)
    assert motivos(conferir(lida(q3={"alternativas": iguais}), paginas)) == {}


def test_texto_de_uma_questao_so_nao_e_falta_na_anterior():
    aviso = "Leia o texto para responder à questão de número 06."
    prova = lida(q6={"texto": "1"})
    prova["textos"] = {"1": {"conteudo": " ".join(TEXTO), "imagens": []}}
    assert motivos(conferir(prova, linhas_da_prova(antes={6: [aviso, *TEXTO]}))) == {}


def test_palavra_partida_na_quebra_ou_com_uma_letra_solta():
    vezes = Counter({"danificados": 122, "da": 90000, "socialistas": 105, "populares": 1000, "vila": 500})
    def erradas(texto):
        return conferencia.palavras_erradas([texto], {p: vezes[p] for p in conferencia.pedacos_para_contar(texto)})

    assert erradas("setores da-nificados") == {"da-nificados": "danificados"}
    assert erradas("união de socia-\nlistas") == {"socia-\nlistas": "socialistas"}
    assert erradas("mandatos populare s e") == {"populare s": "populares"}
    assert erradas("a vila x e a vila y") == {}


def test_desenho_que_ficou_so_na_prova():
    def esquema(documento):
        for k in range(4):
            documento[0].draw_rect((330 + 40 * k, 300, 360 + 40 * k, 340))

    assert "sem figura" in motivos(conferir(lida(), desenhar=esquema))[3]


def test_texto_do_grupo_com_um_desenho_perdido():
    def esquema(documento):
        for k in range(4):
            documento[2].draw_rect((330 + 20 * k, 84, 345 + 20 * k, 104))

    prova, paginas = com_texto()
    assert motivos(conferir(prova, paginas, desenhar=esquema)) == {n: {"sem texto"} for n in (11, 12, 13)}


def test_moldura_e_marca_dagua_nao_sao_desenho():
    def moldura(documento):
        for folha in documento:
            folha.draw_rect((30, 60, 570, 800))
            folha.draw_line((43, 178), (400, 178))

    assert motivos(conferir(lida(), desenhar=moldura)) == {}


def test_numeros_que_sao_desenhos():
    def algarismos(documento):
        for x in (330, 345):  # duas curvas do tamanho de um algarismo, onde não há letra nenhuma
            documento[0].draw_bezier((x, 292), (x + 6, 290), (x + 6, 300), (x, 299), color=None, fill=(0, 0, 0))

    assert "fracao" in motivos(conferir(lida(), desenhar=algarismos))[3]


def test_numero_curto_que_sumiu():
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: [*linhas[:1], (43, y + 7, "Use 3,5 kg.")] + linhas[1:] if n == 4 else linhas)
    certa = pergunta(4) + "\nUse 3,5 kg."
    assert motivos(conferir(lida(q4={"enunciado": certa}), paginas)) == {}
    assert "corte" in motivos(conferir(lida(q4={"enunciado": certa.replace("3,5 ", "")}), paginas))[4]


def test_palavra_em_destaque_sem_destaque():
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: [(43, y, "4. O termo destacado indica posse em")] + linhas[1:] if n == 4 else linhas)
    assert motivos(conferir(lida(q4={"enunciado": "O termo destacado indica posse em"}), paginas)) == {4: {"destaque"}}
    com_ele = ["19 **sementes** pequenas.", *opcoes(4)[1:]]
    assert "destaque" not in motivos(conferir(lida(q4={"enunciado": "O termo destacado indica posse em", "alternativas": com_ele}), paginas)).get(4, set())


def test_numero_da_questao_no_comeco_do_enunciado():
    assert motivos(conferir(lida(q8={"enunciado": "08. " + pergunta(8)}))) == {8: {"sobra"}}


def quadrinho(documento, pagina, onde):
    figura = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 40, 20), False)
    figura.clear_with(90)
    documento[pagina].insert_image(onde, pixmap=figura, keep_proportion=False)




def test_tirinha_entre_duas_questoes_e_da_segunda():
    prova = lida(q4={"enunciado": "Na tirinha, a fala do segundo quadrinho mostra que"})
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: [(43, y, "4. Na tirinha, a fala do segundo quadrinho mostra que")] + linhas[1:] if n == 4 else linhas)
    paginas[0] = [(x, y if y < 370 or y > 800 else y + 120, t) for x, y, t in paginas[0]]

    def tirinha(documento):
        quadrinho(documento, 0, (60, 385, 260, 485))

    achado = conferir(prova, paginas, desenhar=tirinha)
    assert motivos(achado) == {4: {"sem figura"}} and achado["questoes"][4]["motivos"][0][1] == conferencia._ANTES_DELA
    assert motivos(conferir(prova, paginas)) == {4: {"sem figura"}}  # e sem desenho nenhum na página, ela continua sem a tirinha


def test_logotipo_depois_da_ultima_alternativa():
    prova = lida(q20={"imagens_alternativas": {"E": ["logotipo.png"]}})
    assert motivos(conferir(prova, desenhar=lambda d: quadrinho(d, 3, (300, 590, 360, 610)))) == {20: {"sobra"}}


def test_figura_com_os_nomes_das_partes_do_lado_de_fora():
    def celula(n, linhas, y):
        return linhas[:1] + [(60, y + 30, "Vacúolo"), (60, y + 50, "Núcleo"), (60, y + 70, "Parede")] + [(x, yy + 90, t) for x, yy, t in linhas[1:]]

    paginas = linhas_da_prova(5, mudar=lambda n, linhas, y: celula(n, linhas, y) if n == 5 else linhas)
    prova = lida(5, q5={"enunciado": pergunta(5) + "\n[figura 1]\nVacúolo Núcleo Parede", "imagens": ["celula.png"]})
    y = 480
    assert motivos(conferir(prova, paginas, desenhar=lambda d: quadrinho(d, 0, (130, y + 18, 330, y + 82)))) == {5: {"sem figura"}}


def test_hifen_no_fim_da_linha_nao_e_espaco_perdido():
    """"norma-" numa linha e "-padrão" na outra: a questão está certa, e não vira "norma- padrão"."""
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: [(43, y, "4. Segue a norma-"), (43, y + 7, "-padrão da vila e contrapõe-se ao prefeito em")] + linhas[1:] if n == 4 else linhas)

    def contar(palavras):
        return {p: 0 if p in ("normapadrao", "contrapoese") else 500 for p in palavras}

    assert motivos(conferir(lida(q4={"enunciado": "Segue a norma-padrão da vila e contrapõe-se ao prefeito em"}), paginas, contar)) == {}


def test_o_que_diz_o_texto_da_lei_nao_e_texto_de_apoio():
    prova = lida(q4={"enunciado": "Segundo o texto expresso do art. 4º do Regimento da Vila, é dever do carteiro"})
    prova["questoes"][3]["secao"] = "Língua Portuguesa"
    assert conferencia.do_apoio(prova["questoes"][3], {}) == []


def test_o_autor_da_obra_citada_na_questao_nao_pede_texto_de_apoio():
    def achado(enunciado):
        prova = lida(q4={"enunciado": enunciado})
        prova["questoes"][3]["secao"] = "Conhecimentos Gerais"
        return conferencia.do_apoio(prova["questoes"][3], {})

    assert achado("Pipoca (2023) aborda a memória das pipas. Segundo o autor, a pipa se lembra") == []
    assert achado("Sobre a escola da vila, Pipoca (*In*: Farinha *et al.*, 2007) discorda da autora que cita. Para ele, a escola") == []
    assert achado("Segundo o autor, a pipa se lembra") != []
    assert achado("De acordo com o autor, Pipoca (2023) mostrou que a pipa se lembra") != []
    assert achado("Pipoca (2023) aborda a memória das pipas. Segundo o terceiro parágrafo do texto, a pipa se lembra") != []


def test_sobra_no_fim_da_ultima_alternativa_sai():
    assert conferencia._sem_o_fim("52 carretéis. O seguinte conto foi escrito no farol.", ["O seguinte conto foi escrito no farol."]) == "52 carretéis."
    assert conferencia._sem_o_fim("O seguinte conto", ["O seguinte conto"]) is None  # a alternativa inteira: não é sobra


def test_grafico_com_a_legenda_fora_da_figura():
    """A legenda passa da beira do gráfico, e às vezes as letras dela são desenhos: a figura saiu com ela cortada."""
    def folha(legenda):
        documento = pymupdf.open()
        pagina = documento.new_page(width=595, height=842)
        for k in range(4):
            pagina.draw_rect((60 + 30 * k, 200, 80 + 30 * k, 300))
        legenda(pagina)
        return pymupdf.open(stream=documento.tobytes(), filetype="pdf")

    def escrita(pagina):
        for k, nome in enumerate(["Leitura", "Esportes", "Música"]):
            pagina.insert_text((180, 220 + 20 * k), nome, fontsize=9)

    def desenhada(pagina):
        for k in range(12):
            pagina.draw_rect((180 + 6 * k, 220, 184 + 6 * k, 227))

    area = [(0, pymupdf.Rect(30, 150, 290, 400))]
    for legenda, corta in ((escrita, True), (desenhada, True), (lambda p: None, False)):
        assert conferencia.Folhas(folha(legenda), "vunesp", []).com_nomes_em_volta(area) is corta


def test_fracao_embaralhada_sai_do_texto_que_tem_a_imagem():
    def fracao(documento):
        documento[0].insert_text((250, 320), "3", fontsize=9)
        documento[0].insert_text((250, 333), "8", fontsize=9)
        documento[0].draw_line((248, 323), (258, 323))

    documento = pymupdf.open(stream=folhas(None, linhas_da_prova(5)), filetype="pdf")
    fracao(documento)
    documento = pymupdf.open(stream=documento.tobytes(), filetype="pdf")
    q = {"numero": 3, "enunciado": f"O carteiro anda. Ele anda 3 da 8 vila.\n{ilegiveis.IMPRESSA}\n[figura 1]", "alternativas": opcoes(3), "imagens": ["a.png"], "imagens_alternativas": {}, "recorte": True}
    assert conferencia._tirar_a_fracao_embaralhada(q, conferencia.Folhas(documento, "vunesp", [1, 2, 3, 4, 5]))
    assert q["enunciado"] == f"O carteiro anda.\n{ilegiveis.IMPRESSA}\n[figura 1]"
    q["enunciado"] = f"O carteiro anda. Ele e ambos 4. anda 3 da 8 vila.\n{ilegiveis.IMPRESSA}\n[figura 1]"  # e o número da coluna ao lado
    assert conferencia._tirar_a_fracao_embaralhada(q, conferencia.Folhas(documento, "vunesp", [1, 2, 3, 4, 5]))
    assert q["enunciado"] == f"O carteiro anda.\n{ilegiveis.IMPRESSA}\n[figura 1]"


def test_figura_menor_que_o_desenho_da_prova():
    """A árvore saiu só com o meio, ou a tabela embaixo do gráfico virou palavras soltas."""
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.draw_rect((60, 200, 200, 300))
    for y in (320, 340, 360):  # a tabela: riscos partidos, um pedaço em cada coluna
        pagina.draw_line((60, y), (130, y))
        pagina.draw_line((130, y), (200, y))
    papel = conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", [])
    area = [(0, pymupdf.Rect(30, 150, 290, 400))]
    assert papel.maior_que(area, [(145, 105)]) and papel.maior_que(area, [(90, 170)]) and not papel.maior_que(area, [(145, 165)])
    assert papel.maior_que(area, [(140, 165)])  # só o "x" da medida ficou de fora


def test_hifen_que_a_prova_so_tem_no_fim_da_linha():
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: [(43, y, "4. Os sineiros que de-"), (43, y + 7, "tinham o guarda-chuva da vila e a confede-"), (43, y + 11, "rada do farol em")] + linhas[1:] if n == 4 else linhas)

    def contar(palavras):
        return {p: {"detinham": 5, "guardachuva": 0, "confederada": 9, "confede": 0, "rada": 0}.get(p, 500) for p in palavras}

    prova = lida(q4={"enunciado": "Os sineiros que de-tinham o guarda-chuva da vila e a confederada do farol em"})
    achado = conferir(prova, paginas, contar)
    assert motivos(achado) == {4: {"palavra"}} and achado["questoes"][4]["motivos"] == [["palavra", "“de-tinham”, e não “detinham”"]]


def test_hifen_da_quebra_quando_outra_linha_traz_a_palavra_inteira():
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: [(43, y, "4. Os vizinhos se desen-"), (43, y + 7, "cantam e desencantam, e a vila dá-"), (43, y + 11, "nos o farol em")] + linhas[1:] if n == 4 else linhas)

    def contar(palavras):
        return {p: {"desencantam": 1, "cantam": 25, "desen": 10, "danos": 900}.get(p, 500) for p in palavras}

    prova = lida(q4={"enunciado": "Os vizinhos se desen-cantam e desencantam, e a vila dá-nos o farol em"})
    assert conferir(prova, paginas, contar)["questoes"][4]["motivos"] == [["palavra", "“desen-cantam”, e não “desencantam”"]]


def test_o_que_a_prova_imprime_antes_do_numero_e_da_questao(tmp_path):
    """ "Observe as gravuras." vem depois da última alternativa de uma, e é da seguinte."""
    def mudar(n, linhas, y):
        return linhas + [(43, linhas[-1][1] + 16, "Observe a gravura do mastro.")] if n == 3 else linhas

    paginas = linhas_da_prova(mudar=mudar)
    assert motivos(conferir(lida(), paginas)) == {4: {"corte"}}  # e não a 3, que está inteira
    com_ela = lida()
    com_ela["questoes"][3]["enunciado"] = "Observe a gravura do mastro.\n" + com_ela["questoes"][3]["enunciado"]
    assert motivos(conferir(com_ela, paginas)) == {}
    (tmp_path / "vunesp" / "lidas" / "imagens").mkdir(parents=True)
    (tmp_path / "vunesp" / "inventada").write_bytes(folhas(None, paginas))
    caminho = tmp_path / "vunesp" / "lidas" / "inventada.json"
    caminho.write_text(json.dumps({**lida(), "arquivo": "inventada"}), encoding="utf8")
    achado = conferencia.conferir_banca(tmp_path, "vunesp", processos=1)["vunesp:inventada"]
    assert conferencia.cores(achado) == {conferencia.VERDE: 20}
    assert json.loads(caminho.read_text(encoding="utf8"))["questoes"][3]["enunciado"] == com_ela["questoes"][3]["enunciado"]


def test_tabela_desenhada_num_traco_so():
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    forma = pagina.new_shape()
    for y in (200, 216, 232, 248):  # tudo num desenho só, um pedaço em cada coluna
        for x0, x1 in ((60, 110), (110, 160), (160, 220)):
            forma.draw_line((x0, y), (x1, y))
    forma.finish(width=0.5)
    forma.commit()
    papel = conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", [])
    assert papel.tem_desenho([(0, pymupdf.Rect(30, 180, 290, 300))]) and not papel.tem_desenho([(0, pymupdf.Rect(30, 260, 290, 300))])


def test_lote_que_fica_de_fora_nao_entra_nem_conferido_de_novo(tmp_path):
    (tmp_path / "vunesp" / "lidas" / "imagens").mkdir(parents=True)
    (tmp_path / "vunesp" / "inventada").write_bytes(folhas(None, linhas_da_prova()))
    (tmp_path / "vunesp" / "lidas" / "inventada.json").write_text(json.dumps({**lida(), "arquivo": "inventada"}), encoding="utf8")
    assert conferencia.conferir_banca(tmp_path, "vunesp", processos=1)["vunesp:inventada"]["prova"] == []
    conferencia.deixar_de_fora(tmp_path, "vunesp", ["vunesp:inventada"], "o lote não ficou bom")
    assert conferencia.tirar_as_vermelhas(conferencia.guardada(tmp_path, "vunesp")["vunesp:inventada"], lida()["questoes"]) == ([], ["o lote não ficou bom"])
    assert conferencia.conferir_banca(tmp_path, "vunesp", processos=1)["vunesp:inventada"]["prova"] == ["o lote não ficou bom"]


def test_texto_que_a_prova_da_a_uma_questao_so():
    """ "Leia a tirinha para responder à questão.": ela não acompanha as contas que vêm depois."""
    prova = lida()
    prova["textos"] = {"1": {"conteudo": "Leia a tirinha para responder à questão.\n[figura 1]", "imagens": ["a.png"]}}
    for q in prova["questoes"][9:12]:
        q["texto"] = "1"
    achado = conferencia.dos_grupos(conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova()), filetype="pdf"), "vunesp", list(range(1, 21))), prova["questoes"], prova["textos"])
    assert achado == {11: [("texto de outra", "o texto é só da questão 10")], 12: [("texto de outra", "o texto é só da questão 10")]}


def test_texto_que_passou_para_a_outra_materia():
    prova = lida(q9={"texto": "1", "secao": "Língua Portuguesa"}, q10={"texto": "1", "secao": "LÍNGUA PORTUGUESA"}, q11={"texto": "1", "secao": "Matemática"})
    prova["textos"] = {"1": {"conteudo": " ".join(TEXTO), "imagens": []}}
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova()), filetype="pdf"), "vunesp", list(range(1, 21)))
    assert conferencia.dos_grupos(papel, prova["questoes"], prova["textos"]) == {11: [("texto de outra", "o texto é da parte de Língua Portuguesa, onde está a questão 9")]}


def test_trecho_de_programa_que_perdeu_as_linhas():
    def desenhar(documento):
        for k, linha in enumerate(("while(sino){", "badala(3);", "}")):
            documento[0].insert_text((300, 92 + 11 * k), linha, fontname="cour", fontsize=9)

    achado = conferir(lida(q1={"enunciado": pergunta(1) + " while(sino){ badala(3); }"}), desenhar=desenhar)
    assert "ilegivel" in motivos(achado)[1] and any("trecho de programa" in m[1] for m in achado["questoes"][1]["motivos"])


def test_recorte_que_cortou_a_ultima_linha_ao_meio():
    paginas = linhas_da_prova(mudar=lambda n, linhas, y: [*linhas, (75, linhas[-1][1] + 12, "e mais 3")] if n == 5 else linhas)
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, paginas), filetype="pdf"), "vunesp", list(range(1, 21)))
    q = {**lida(q5={"alternativas": [*opcoes(5)[:4], opcoes(5)[4] + " e mais 3"]})["questoes"][4], "recorte": True}
    ultima = next(r for r, t in conferencia._linhas_dentro(papel, *papel.regioes(5)[-1]) if t == "e mais 3")
    alto = papel.regioes(5)[0][1].y0
    assert conferencia.do_recorte({**q, "areas": [[1, [0, alto, 595, ultima.y1 + 4]]]}, papel) == []
    assert conferencia.do_recorte({**q, "areas": [[1, [0, alto - 30, 595, ultima.y1 + 4]]]}, papel)[0][1].startswith("começa no fim da questão anterior")
    assert conferencia.do_recorte({**q, "areas": [[1, [0, alto, 595, (ultima.y0 + ultima.y1) / 2]]]}, papel)[0][1].startswith("cortou ao meio")


def test_texto_do_grupo_nao_segue_adiante():
    """Em espanhol também: "Lea el texto para responder a las preguntas 11 y 13"."""
    prova, paginas = com_texto(texto_das=(11, 12, 13, 14, 15), aviso="Lea el siguiente texto para responder a las preguntas 11 al 13.")
    assert motivos(conferir(prova, paginas)) == {14: {"texto de outra"}, 15: {"texto de outra"}}


def test_figuras_lado_a_lado():
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    for x in (60, 130, 200):
        pagina.draw_rect((x, 200, x + 50, 240))
    papel = conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", [])
    area = [(0, pymupdf.Rect(30, 150, 290, 400))]
    assert papel.lado_a_lado(area, [(52, 42)] * 3) and not papel.lado_a_lado(area, [(195, 42)])


def test_fluxograma_num_desenho_so():
    def folha(partes):
        documento = pymupdf.open()
        forma = documento.new_page(width=595, height=842).new_shape()
        for k in range(partes):
            forma.draw_rect((60, 200 + 30 * k, 160, 220 + 30 * k))
            forma.draw_line((110, 220 + 30 * k), (110, 230 + 30 * k))
        forma.finish(width=0.5)
        forma.commit()
        return conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", [])

    area = [(0, pymupdf.Rect(30, 150, 290, 500))]
    assert folha(6).tem_desenho(area) and not folha(1).tem_desenho(area)


def test_icone_ou_simbolo_desenhado_que_nao_veio():
    """"O símbolo a seguir indica", "a placa com o formato": o desenho é pequeno, e a leitura saiu sem ele."""
    def triangulo(folha):
        forma = folha.new_shape()
        forma.draw_polyline([(200, 270), (230, 270), (215, 290), (200, 270)])
        forma.finish(width=0.7)
        forma.commit()

    def raiz(folha):
        forma = folha.new_shape()
        forma.draw_polyline([(200, 285), (203, 290), (206, 277), (220, 277)])
        forma.finish(width=0.5)
        forma.commit()

    def icone(folha):
        folha.insert_image((200, 270, 214, 284), pixmap=pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 14, 14), False))

    def linhas_iguais(folha):
        forma = folha.new_shape()
        for k in range(4):
            forma.draw_rect((200, 270 + 3 * k, 214, 271 + 3 * k))
        forma.finish(fill=(0, 0, 0), width=0)
        forma.commit()

    def lacuna(folha):
        folha.draw_line((200, 280), (240, 280), width=0.5)

    def marca_do_fim(folha):
        folha.draw_circle((210, 280), 6)

    for desenho, falta in ((triangulo, True), (raiz, True), (icone, True), (linhas_iguais, True), (lacuna, False), (marca_do_fim, False)):
        documento = pymupdf.open()
        desenho(documento.new_page(width=595, height=842))
        papel = conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", [])
        assert papel.com_desenho_pequeno([(0, pymupdf.Rect(30, 150, 290, 400))]) is falta, desenho.__name__
        assert not papel.com_desenho_pequeno([(0, pymupdf.Rect(30, 420, 290, 600))])
    achado = conferir(lida(), desenhar=lambda d: triangulo(d[0]))
    assert [m[0] for q in achado["questoes"].values() for m in q["motivos"]] == ["sem figura"]


def test_hifen_que_a_prova_repete_na_outra_linha():
    assert conferencia._em_paragrafos(["Disponível em: www.vila.example/o-farol-dos-", "-sineiros"], None).endswith("o-farol-dos-sineiros")


def test_acento_de_formula_que_ficou_solto():
    achado = conferir(lida(q4={"enunciado": pergunta(4) + " y ˆ = 2 + 3x"}))
    assert "ilegivel" in motivos(achado)[4]


def test_motivo_da_prova_sem_questoes():
    vazia = {**lida(), "questoes": [], "gabarito": None, "sem_gabarito": "nenhum gabarito da folha tem 0 questões"}
    letras_sem_codigo = [[(43, 80 + 12 * k, "\x01\x02\x03 # $ %") for k in range(20)]]
    assert conferir(vazia, letras_sem_codigo)["prova"] == [conferencia.LETRAS_SEM_CODIGO]
    assert conferir(vazia, [[(43, 80, "4")]])["prova"] == [conferencia.SO_IMAGEM]
    escrita = [[(43, 80 + 12 * k, "Redija um texto de uma página para o farol") for k in range(20)]]
    assert "prova escrita" in conferir(vazia, escrita)["prova"][0]
    assert conferir({**lida(), "gabarito": None, "sem_gabarito": "nenhum cargo da folha é o da prova"})["prova"] == ["sem gabarito: nenhum cargo da folha é o da prova"]


def test_grupo_de_dois_textos_em_que_a_questao_so_tem_o_segundo():
    outro = ["O velho carteiro da vila guardava todas as cartas que", "ninguém vinha buscar, e nas noites de chuva abria uma", "delas para o cachorro, com voz de quem lê notícia boa."]
    prova, _ = com_texto()
    paginas = linhas_da_prova(antes={11: ["Leia os textos para responder às questões de números 11 a 13.", "Texto 1", *outro, "Texto 2", *TEXTO]})
    achado = conferir(prova, paginas)
    assert all("sem texto" in m for m in motivos(achado).values()) and set(motivos(achado)) == {11, 12, 13}


def test_duas_colunas_dentro_da_questao():
    """ "I. Lixeira   ( ) Exibe os documentos...": lidas juntas, as linhas de uma entram no meio das da outra."""
    def mudar(n, linhas, y):
        if n != 5:
            return linhas
        tabela = [(43, y + 14, "I. Sineiro"), (150, y + 14, "( ) Toca o sino da vila de"), (162, y + 25, "manhã e no fim da tarde."), (43, y + 40, "II. Faroleiro"), (150, y + 40, "( ) Acende a luz do farol e"),
                  (162, y + 51, "vigia os barcos da barra."), (43, y + 66, "III. Carteiro"), (150, y + 66, "( ) Entrega as cartas a pé.")]  # fmt: skip
        return [linhas[0], *tabela, *((x, alto + 80, t) for x, alto, t in linhas[1:])]

    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova(mudar=mudar)), filetype="pdf"), "vunesp", list(range(1, 21)))
    assert papel.duas_colunas_dentro(papel.regioes(5)) and not papel.duas_colunas_dentro(papel.regioes(4))


def test_recorte_que_passou_do_fim():
    aviso = "Leia o texto para responder às questões de números 04 a 06."
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova(antes={4: [aviso]})), filetype="pdf"), "vunesp", list(range(1, 21)))
    q, area = {**lida()["questoes"][2], "recorte": True}, papel.regioes(3)[0][1]
    assert conferencia.do_recorte({**q, "areas": [[1, [0, area.y0, 595, area.y1 + 26]]]}, papel)[0][1].startswith("passou do fim")


def test_icone_da_ultima_alternativa_mais_alto_que_a_letra():
    """O recorte acabava na altura da letra "(E)", e o ícone ao lado dela saía pela metade."""
    def mudar(n, linhas, y):
        return [linhas[0], *((60, y + 30 + 40 * k, f"({letra})") for k, letra in enumerate("ABCDE"))] if n == 20 else linhas

    documento = pymupdf.open(stream=folhas(None, linhas_da_prova(mudar=mudar)), filetype="pdf")
    ultima = documento[len(documento) - 1]
    letra = ultima.search_for("(E)")[-1]
    icone = pymupdf.Rect(80, letra.y0 - 3, 105, letra.y1 + 9)
    ultima.draw_rect(icone)
    papel = conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", list(range(1, 21)))
    q = {**lida()["questoes"][19], "recorte": True, "alternativas": [f"Alternativa {l} da figura" for l in "ABCDE"]}
    n, area = conferencia._so_a_questao(papel, 20, q["alternativas"], sem_o_seguinte=True)[-1]
    assert area.y1 >= icone.y1
    assert conferencia.do_recorte({**q, "areas": [[n + 1, [0, area.y0, 595, letra.y1 + 5]]]}, papel) == [("recorte", "cortou um desenho ao meio")]


def test_letras_trocadas_pelo_numero_do_desenho(monkeypatch):
    """ "6H D SHVVRD" é "Se a pessoa": naquele trecho o PDF dá o número do desenho no lugar da letra, e 3 é o espaço."""
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova()), filetype="pdf"), "vunesp", list(range(1, 21)))
    q = {**lida()["questoes"][3], "enunciado": pergunta(4) + " 6H D SHVVRD uma rede"}
    assert conferencia.dos_simbolos(q, papel) == []
    papel.documento[papel.numeros[4][0]]._lido.clear()
    monkeypatch.setattr(pymupdf.Page, "get_text", lambda *a, **k: "4. O sino\n6H\x03D\x03SHVVRD\x03\numa rede")
    assert conferencia.dos_simbolos(q, papel)[0][1].startswith("as letras saíram trocadas")


def test_aviso_igual_ao_do_grupo_de_cima():
    """Dois grupos com o mesmo aviso ("Observe a imagem e responda às questões de números..."): o segundo não começa no primeiro."""
    aviso = "Observe a imagem e responda às questões de números {} e {}."
    paginas = linhas_da_prova(antes={3: [aviso.format("03", "04")], 5: [aviso.format("05", "06")]})
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, paginas), filetype="pdf"), "vunesp", list(range(1, 21)))
    faixa = next(x for x in conferencia._avisados(papel)[0] if x[0] == 5)
    _, dele = conferencia._areas_do_grupo(papel, faixa, aviso.format("**05**", "**06**"))
    assert [l[3] for l in dele] == [aviso.format("05", "06")]


def test_figura_chamada_que_nao_veio():
    achado = conferir(lida(q4={"alternativas": [*opcoes(4)[:4], opcoes(4)[4] + "\n[figura 1]"]}))
    assert motivos(achado) == {4: {"sem figura"}}


def test_logotipo_tirado_da_ultima_alternativa(tmp_path):
    prova = lida(q20={"imagens_alternativas": {"E": ["logotipo.png"]}, "alternativas": [*opcoes(20)[:4], opcoes(20)[4] + "\n[figura 1]"]})
    documento = pymupdf.open(stream=folhas(None, linhas_da_prova()), filetype="pdf")
    quadrinho(documento, 3, (300, 590, 360, 610))
    caminho = tmp_path / "prova.json"
    caminho.write_text(json.dumps(prova), encoding="utf8")
    aberta = bancas.abrir(caminho)
    conferencia.consertar(caminho, aberta, conferencia.conferir(aberta, documento, "vunesp"), documento, "vunesp", None)
    ultima = json.loads(caminho.read_text(encoding="utf8"))["questoes"][19]
    assert ultima["alternativas"] == opcoes(20) and ultima["imagens_alternativas"] == {}


def test_fracao_no_meio_da_frase_de_uma_questao_com_figura():
    """ "altura igual a 7/4 da medida": a fração da frase conta, e a que está escrita na figura não."""
    def riscar(documento, x, y):
        documento[0].insert_text((x, y - 4), "7", fontsize=9)
        documento[0].insert_text((x, y + 9), "4", fontsize=9)
        documento[0].draw_line((x - 2, y), (x + 8, y))
        return conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", [1, 2, 3, 4, 5])

    def nova():
        paginas = linhas_da_prova(5, mudar=lambda n, linhas, y: [linhas[0], *((x, alto + 50, t) for x, alto, t in linhas[1:])] if n == 3 else linhas)
        return pymupdf.open(stream=folhas(None, paginas), filetype="pdf")

    q = {**lida()["questoes"][2], "imagens": ["bloco.png"], "enunciado": "[figura 1]\n" + pergunta(3)}
    onde = conferencia.Folhas(nova(), "vunesp", [1, 2, 3, 4, 5]).numeros[3][1]
    meio = (onde.y0 + onde.y1) / 2
    assert conferencia.das_fracoes(q, riscar(nova(), 480, meio))[0][0] == "fracao"
    assert conferencia.das_fracoes(q, riscar(nova(), 200, meio + 30)) == []


def test_item_da_esquerda_que_continua_no_meio_da_direita():
    """Na lista de duas colunas, "de bronze" é o resto do item II, e a leitura o põe entre os itens b e c."""
    linhas = [(50, 100, "I. Sino"), (200, 100, "a. toca ao meio-dia"), (50, 114, "II. Sineta da torre"), (200, 114, "b. toca na chuva"), (62, 126, "de bronze"), (200, 126, "c. não toca"), (50, 140, "III. Gongo")]
    area = [(0, pymupdf.Rect(20, 80, 580, 200))]
    assert caderno(*linhas).duas_colunas_dentro(area)
    assert not caderno(*[l for l in linhas if l[2] != "de bronze"]).duas_colunas_dentro(area)  # sem o resto, a leitura linha por linha está certa


def caderno(*linhas, desenhar=None):
    """Uma página só com estas linhas (x, y, texto), sem questões."""
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    for x, y, texto in linhas:
        pagina.insert_text((x, y), texto, fontsize=9)
    if desenhar:
        desenhar(pagina)
    return conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", [])


def test_simbolo_que_saiu_como_letra(monkeypatch):
    """O "φ" da letra Symbol sem tabela sai como "I", e o sinal de menos some."""
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova()), filetype="pdf"), "vunesp", list(range(1, 21)))
    q = lida()["questoes"][3]

    def com(letra):
        pedacos = [{"font": "Times", "text": "o ângulo do solo "}, {"font": "SymbolMT", "text": letra}]
        return lambda *a, **k: {"blocks": [{"lines": [{"spans": pedacos, "bbox": (0, 0, 9, 9)}]}]} if a[1:2] == ("dict",) else ""

    monkeypatch.setattr(conferencia._Folha, "get_text", com("φ"))
    assert conferencia.dos_simbolos(q, papel) == []
    for letra in ("I", " \x10 "):
        monkeypatch.setattr(conferencia._Folha, "get_text", com(letra))
        assert conferencia.dos_simbolos(q, papel)[0][1].startswith("um símbolo da prova")


def test_tabela_sem_riscos():
    alternativas = [(43, 260 + 14 * k, f"({l}) {k}") for k, l in enumerate("ABCDE")]
    fileiras = [(x, y, t) for y, partes in ((200, ("Farol", "12 m", "azul")), (214, ("Sino", "3 m", "ouro"))) for x, t in zip((60, 130, 200), partes)]
    area = [(0, pymupdf.Rect(30, 150, 290, 400))]
    assert caderno((43, 180, "1. Observe os dados da vila"), *fileiras, *alternativas).tabela_sem_riscos(area)
    assert not caderno((43, 180, "1. Observe os dados da vila"), *fileiras[:3], *alternativas).tabela_sem_riscos(area)
    juntas = [(x, y + 80, t) for x, y, t in fileiras]
    assert not caderno((43, 180, "1. Observe os dados da vila"), (43, 262, "(A) 1"), *juntas).tabela_sem_riscos(area)


def test_medida_escrita_ao_lado_do_desenho():
    area = [(0, pymupdf.Rect(30, 150, 290, 400))]
    papel = caderno((205, 250, "4 m"), desenhar=lambda p: p.draw_rect((60, 200, 200, 300)))
    assert papel.maior_que(area, [(145, 105)]) and not papel.maior_que(area, [(163, 105)])


def test_tabela_do_grupo_na_largura_toda_da_folha():
    """Em cima, o balanço ocupa as duas colunas; embaixo, as questões voltam a ficar em duas."""
    aviso = "Considere o balanço da vila, apresentado a seguir, para responder às questões de números 3 a 4, sem arredondar"
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    linhas = [(43, 80, aviso), *((x, 110 + 14 * k, t) for k in range(4) for x, t in ((43, f"Sino {k}"), (330, f"Farol {k}"), (520, f"{k}00")))]
    for n, x in ((3, 43), (4, 310)):
        linhas += [(x, 200, f"{n}. Quanto vale o farol da vila"), *((x + 17, 214 + 13 * k, f"({l}) {n * k} reais") for k, l in enumerate("ABCDE"))]
    for x, y, texto in linhas:
        pagina.insert_text((x, y), texto, fontsize=9)
    papel = conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", [3, 4])
    papel.prova.duas_colunas = True
    papel.numeros.update({3: (0, pymupdf.Rect(43, 192, 180, 203)), 4: (0, pymupdf.Rect(310, 192, 450, 203))})
    areas, dele = conferencia._areas_do_grupo(papel, conferencia._avisados(papel)[0][0])
    assert len(areas) == 1 and areas[0][1].x1 > 520 and areas[0][1].y1 < 195
    assert {l[3] for l in dele} >= {"Farol 0", "300"}


def test_o_papel_decide_o_hifen_e_a_palavra_colada():
    """"ex-pro-fessores" acabou a linha no "pro-"; "auto-farol" a prova escreve assim, no meio da linha; "microvilarejo" é rara, e está inteira."""
    vezes = Counter({"professores": 90000, "autofarol": 900, "auto": 9000, "farol": 9000, "micro": 9000, "vilarejo": 9000, "de": 900000, "acordo": 90000, "formula": 9000, "mula": 900, "for": 9000})
    contar = lambda palavras: {p: vezes[p] for p in palavras}  # noqa: E731
    papel = caderno((43, 80, "a carta dos ex-pro-"), (43, 92, "fessores do microvilarejo com auto-farol, de"), (43, 104, "acordo com a fór mula"))
    assert conferencia._partidas_na_linha("dos ex-pro-fessores", papel, contar) == {"pro-fessores": "professores"}

    def erradas(texto, folhas=None):
        return conferencia.palavras_erradas([texto], conferencia.frequencia_de([texto], contar), folhas)

    assert erradas("com auto-farol do microvilarejo deacordo") == {"auto-farol": "autofarol", "microvilarejo": "micro vilarejo", "deacordo": "de acordo"}
    assert erradas("com auto-farol do microvilarejo deacordo", papel) == {"deacordo": "de acordo"}
    assert papel.espacos(None).coladas("com a fórmula", contar) == {}


def test_o_asterisco_que_nao_esta_na_prova_sai():
    prova = conferencia._com_estrelas("(Rui Vila. Para contar. São João) Fim: a tirinha* do sino, enfim* só. Médico. =C5*0,5 2015 * previsão")

    def limpo(texto, impressa=None):
        return conferencia.sem_asterisco_solto(texto, impressa, prova)

    assert limpo("(Rui Vila*. Para contar*. São João)") == "(Rui Vila. *Para contar*. São João)"
    fica = "a tirinha* do sino, enfim* só"
    assert limpo(fica) == fica and limpo("=C5*0,5") == "=C5*0,5" and limpo("*Para contar*") == "*Para contar*"
    assert limpo("a vila*") == "a vila" and limpo("*", conferencia._com_estrelas("(C) *")) == "*"


def test_raiz_desenhada_na_alternativa():
    """A raiz de "2√3" é um desenho, e no texto fica "2 3": a questão que já tem a imagem mostra as alternativas nela."""
    def raiz(documento):
        x, y = next((r.x0, r.y0) for r in documento[0].search_for("(B)"))
        documento[0].draw_polyline([(x + 24, y + 6), (x + 27, y + 11), (x + 30, y), (x + 42, y)])

    documento = pymupdf.open(stream=folhas(None, linhas_da_prova()), filetype="pdf")
    q = {"numero": 1, "alternativas": opcoes(1)}
    assert conferencia.letras_com_desenho(q, conferencia.Folhas(documento, "vunesp", list(range(1, 21)))) == set()
    raiz(documento)
    documento = pymupdf.open(stream=documento.tobytes(), filetype="pdf")
    assert conferencia.letras_com_desenho(q, conferencia.Folhas(documento, "vunesp", list(range(1, 21)))) == {"B"}


def test_letra_desenhada_no_pe_da_figura_do_grupo():
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    for x, y, texto in [(43, 80, "Observe a figura do sino para responder às questões de números 3 a 4."), (43, 300, "3. Quanto vale o sino"), *((60, 314 + 13 * k, f"({l}) {k}") for k, l in enumerate("ABCDE"))]:
        pagina.insert_text((x, y), texto, fontsize=9)
    pagina.draw_rect((60, 100, 200, 200))
    pagina.draw_rect((190, 204, 195, 211))  # o "D", em curvas
    papel = conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", [3, 4])
    papel.numeros.update({3: (0, pymupdf.Rect(43, 292, 180, 303))})
    areas, _ = conferencia._areas_do_grupo(papel, conferencia._avisados(papel)[0][0])
    assert 211 < areas[0][1].y1 < 290


def test_a_figura_do_grupo_nao_se_repete_na_questao():
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova()), filetype="pdf"), "vunesp", list(range(1, 21)))
    q = {"numero": 3, "enunciado": "[figura 1]\nQuanto vale o sino?", "imagens": ["a.png"], "alternativas": opcoes(3)}
    conferencia._sem_a_figura_do_grupo(q, {"conteudo": "[figura 1]", "imagens": ["grupo.png"]}, papel)
    assert (q["enunciado"], q["imagens"]) == ("Quanto vale o sino?", [])
    q = {"numero": 3, "enunciado": "[figura 1]\nQuanto vale o sino?", "imagens": ["a.png"], "alternativas": opcoes(3)}
    conferencia._sem_a_figura_do_grupo(q, {"conteudo": "Um texto", "imagens": []}, papel)
    assert q["imagens"] == ["a.png"]


def test_hifen_do_fim_da_linha_e_hifen_da_palavra():
    vezes = Counter({"reinterna": 9, "cao": 389, "couve": 45, "flor": 189, "autoformacao": 1, "auto": 1626, "formacao": 11156, "pres": 18, "medico": 9000,
                     "pericial": 300, "pan": 900, "demico": 1, "terrorista": 52, "ex": 1768, "herpes": 90, "zoster": 40, "subi": 3, "dos": 9000, "caminho": 900})  # fmt: skip
    contar = lambda palavras: {p: vezes[p] for p in palavras}  # noqa: E731
    pares = [("reinterna", "ção"), ("couve", "flor"), ("auto", "formação"), ("pres", "cindimos"), ("médico", "pericial"), ("pan", "dêmico"), ("ex", "terrorista"), ("subi", "dos"), ("caminho", "flor")]
    papel = caderno(*((43, 80 + 24 * k + 12 * j, t) for k, (a, b) in enumerate(pares) for j, t in enumerate((f"o sino {a}-", b))), (43, 700, "a vila e o Herpes-"), (43, 712, "-Zóster"), (43, 730, "o sino do público"), (43, 742, "-alvo da vila"))

    def junta(texto):
        return conferencia._partidas_na_linha(texto, papel, contar)

    juntas = {f"{a}-{b}" for a, b in pares if junta(f"o {a}-{b} do sino")}
    assert juntas == {"reinterna-ção", "auto-formação", "pres-cindimos", "pan-dêmico", "subi-dos"}
    assert junta("a vila e o Herpes -Zóster") == {"Herpes -Zóster": "Herpes-Zóster"}
    assert junta("a vila e o Herpes- \u2011Zóster") == {"Herpes- \u2011Zóster": "Herpes-Zóster"}
    assert junta("a vila e o Herpes--Zóster") == {"Herpes--Zóster": "Herpes-Zóster"} and junta("a vila--o sino") == {}
    assert caderno((43, 80, "=B4-"), (43, 92, "-MÉDIA(A1)")).repetidos() == {("B4", "MÉDIA")}
    assert junta("o sino do público -alvo da vila") == {"público -alvo": "público-alvo"}
    assert junta("o vento -norte da vila") == {}  # na página não há quebra ali
    assert junta("(www.vila.com/pres-cindimos/sino)") == {}


def test_folha_de_duas_colunas_que_embaixo_tem_uma_so():
    """Em cima as questões 1 a 3 em duas colunas; embaixo, na largura toda, a tirinha e a questão 4."""
    linhas = []
    for n, (x, y) in {1: (34, 60), 2: (305, 60), 3: (305, 190)}.items():
        linhas += [(x, y, f"0{n}. O sino da vila toca no dia {n * 7}"), (x + 17, y + 14, "e assusta os pombos do telhado")]
        linhas += [(x + 17, y + 32 + 18 * k, f"({letra}) {n * 9 + k} conchas pequenas.") for k, letra in enumerate("ABCDE")]
    linhas += [(34, 360, "Leia a tira para responder às questões de números 04 e 05."), (120, 560, "(O Sineiro e o Gato. Jornal da Vila Inventada, folha da tarde, muito adaptado para a prova)")]
    linhas += [(34, 590, "04. A partir da leitura da tira, pode-se afirmar que")]
    linhas += [(51, 610 + 18 * k, f"({letra}) o gato {k} defende que o sino da vila só deve tocar depois do almoço, e não de manhã cedo.") for k, letra in enumerate("ABCDE")]
    documento = pymupdf.open(stream=caderno(*linhas).documento.tobytes(), filetype="pdf")
    documento[0].draw_rect(pymupdf.Rect(150, 380, 450, 540), color=(0, 0, 0))
    papel = conferencia.Folhas(documento, "vunesp", [])
    papel.prova.duas_colunas, papel.prova.numeros = True, {n: next((0, r) for r, t, _ in papel.prova.linhas[0] if t.startswith(f"0{n}.")) for n in (1, 2, 3, 4)}
    assert 340 < papel.prova._corte[0] < 360
    ordem = [l[3] for l in papel.em_ordem()]
    assert [t[:3] for t in ordem if t[0] == "0"] == ["01.", "02.", "03.", "04."] and ordem.index("(E) 31 conchas pequenas.") < next(i for i, t in enumerate(ordem) if t.startswith("Leia a tira"))
    (_, uma), (_, tres), (_, quatro) = (papel.prova.regioes(n)[0] for n in (1, 3, 4))
    assert uma.x1 < 310 and uma.y1 < 360 and tres.x0 > 280 and tres.y1 < 360 and quatro.x0 < 40 and quatro.x1 > 400 and quatro.y0 > 540


def test_questao_curta_logo_abaixo_das_duas_colunas():
    """A direita acaba na questão 9, e "10. Leia a tira." abre a parte de uma coluna só: a linha é curta, e parecia da coluna da esquerda."""
    linhas = []
    for n, (x, y) in {7: (34, 60), 8: (34, 190), 9: (305, 60)}.items():
        linhas += [(x, y, f"0{n}. O sino da vila toca no dia {n * 7}"), (x + 17, y + 14, "e assusta os pombos do telhado")]
        linhas += [(x + 17, y + 32 + 18 * k, f"({letra}) {n * 9 + k} conchas pequenas.") for k, letra in enumerate("ABCDE")]
    linhas += [(34, 360, "10. Leia a tira."), (51, 560, "A alternativa que reescreve a fala do gato, de acordo com a norma-padrão da vila, escrita por extenso, é:")]
    linhas += [(51, 580 + 18 * k, f"({letra}) o gato {k} dorme.") for k, letra in enumerate("ABCDE")]
    documento = pymupdf.open(stream=caderno(*linhas).documento.tobytes(), filetype="pdf")
    documento[0].draw_rect(pymupdf.Rect(150, 380, 450, 540), color=(0, 0, 0))
    ordem = [i.simples[:3] for i in pdf.ler(documento).itens if not i.figura and i.simples[:1] in "01"]
    assert ordem == ["07.", "08.", "09.", "10."]
    prova = conferencia.Folhas(documento, "vunesp", []).prova
    assert 340 < prova._corte[0] < 360
    prova.numeros = {n: next((0, r) for r, t, _ in prova.linhas[0] if t.startswith(f"0{n}.")) for n in (7, 8, 9)}  # a leitura perdeu a 10
    assert prova.tem_outra(9, [(0, pymupdf.Rect(20, 50, 580, 700))]) and not prova.tem_outra(9, [(0, pymupdf.Rect(300, 50, 580, 200))])


def test_aviso_curto_abre_a_parte_de_uma_coluna():
    """"Para as questões 9 e 10, use a tabela." é curto, e a 9 vem embaixo dele: a parte de uma coluna começa no aviso, e não na 9."""
    linhas = []
    for n, (x, y) in {7: (34, 60), 8: (305, 60)}.items():  # as duas no alto da folha
        linhas += [(x, y, f"0{n}. O sino da vila toca no dia {n * 7}"), (x + 17, y + 14, "e assusta os pombos do telhado")]
        linhas += [(x + 17, y + 32 + 18 * k, f"({letra}) {n * 9 + k} conchas pequenas.") for k, letra in enumerate("ABCDE")]
    linhas += [(34, 260, "Para as questões 9 e 10, use a tabela dos sinos."), (34, 420, "09. O sino que mais tocou na vila durante o inverno, conforme a tabela dos sinos do alto da folha, foi")]
    linhas += [(51, 440 + 18 * k, f"({letra}) o sino {k}.") for k, letra in enumerate("ABCDE")]
    prova = conferencia.Folhas(pymupdf.open(stream=caderno(*linhas).documento.tobytes(), filetype="pdf"), "vunesp", []).prova
    assert 240 < prova._corte[0] < 260


def test_nome_de_dentro_da_figura_nao_fica_solto_no_enunciado():
    linhas = linhas_da_prova(mudar=lambda n, l, y: [l[0], (330, y + 60, "CALÇADA"), (60, y + 14, "e a medida do canteiro é"), *[(60, y + 24 + 13 * k, t[2]) for k, t in enumerate(l[1:])]] if n == 3 else l)
    documento = pymupdf.open(stream=folhas(None, linhas), filetype="pdf")
    for pagina in documento:
        for r in pagina.search_for("CALÇADA"):
            pagina.draw_rect(pymupdf.Rect(r.x0 - 120, r.y0 - 40, r.x0 - 8, r.y1 + 30), color=(0, 0, 0))
    papel = conferencia.Folhas(documento, "vunesp", list(range(1, 21)))
    q = lida()["questoes"][2] | {"imagens": ["a.png"], "recorte": True}
    comeco = pergunta(3) + "\ne a medida do canteiro é"
    q["enunciado"] = f"{comeco}\nCALÇADA\n{ilegiveis.IMPRESSA}\n[figura 1]"
    assert conferencia.sem_os_nomes_da_figura(q, papel) == f"{comeco}\n{ilegiveis.IMPRESSA}\n[figura 1]"
    q["enunciado"] = f"{comeco}\n}}\nCALÇADA = 3;\n{ilegiveis.IMPRESSA}\n[figura 1]"  # código não sai
    assert conferencia.sem_os_nomes_da_figura(q, papel) == q["enunciado"]


def test_opcao_de_lingua_com_dois_blocos_de_mesmo_numero():
    """O bloco em inglês foi parar dentro do texto em espanhol: a letra do gabarito pode ser de qualquer um dos dois."""
    def bloco(n):
        return f"**{n}**\nThe old bell of the village rings\n(A) at noon.\n(B) at dawn.\n(C) at night.\n(D) never.\n(E) always."

    prova = lida(q7={"texto": "1"}, q8={"texto": "1"})
    prova["textos"] = {"1": {"conteudo": "La campana del pueblo toca siempre a la misma hora.\n" + bloco(7) + "\n" + bloco(8), "imagens": []}}
    achado = conferir(prova)
    assert "repetido" in motivos(achado)[7] and "repetido" in motivos(achado)[8] and "repetido" not in motivos(achado).get(6, ())
    assert conferencia.das_engolidas({"1": {"conteudo": "**7** (A) um só (B) grupo (C) de (D) letras", "imagens": []}}) == {}  # a lista de opções de um grupo


def test_valor_um_pouco_mais_alto_que_o_nome_da_conta():
    papel = caderno((43, 100, "Venda de sinos"), (230, 99, "$ 32.000"), (43, 116, "Venda de cordas"), (230, 115, "$ 800"))
    assert [l[3] for l in papel.em_ordem()] == ["Venda de sinos", "$ 32.000", "Venda de cordas", "$ 800"]


def test_o_grupo_que_ela_ja_tem_em_outra_ordem():
    dela = {"conteudo": "*Saldos da vila:*\nVenda de sinos $ 32.000 Venda de cordas $ 800"}
    assert conferencia._mesmas_palavras(dela, "Saldos da vila:\n$ 32.000 Venda de sinos $ 800 Venda de cordas")
    assert not conferencia._mesmas_palavras(dela, "O carteiro da vila guarda as cartas sem dono numa gaveta") and not conferencia._mesmas_palavras(None, "Saldos da vila")


def test_nome_da_materia_com_as_letras_espalhadas():
    questoes = [{"secao": t} for t in ("MATEMÁTICA", "Mate mática", "Conhecimentos s ecíficos E p", "R A S C U N H O", "NON SEQUITUR", "Direito Consititucional", "Faróis e Sinos", "")]
    assert conferencia._titulos_inteiros(questoes) == 5
    assert [q["secao"] for q in questoes] == ["MATEMÁTICA", "Matemática", *["Conhecimentos Específicos"] * 3, "Direito Constitucional", "Faróis e Sinos", ""]


def test_prova_que_nao_e_de_concurso():
    assert baixadas.nao_e_concurso("Exame de Ordem 9º - exame-de-ordem-9-oab-vila-2003/versao1.pdf") == "não é de concurso: exame de ordem"
    assert baixadas.nao_e_concurso("prova.pdf", "Universidade da Vila Inventada Vestibular 2020 Prova de Sinos") == "não é de concurso: vestibular"
    assert baixadas.nao_e_concurso("Advogado - Ordem dos Sineiros da Vila - 2020/advogado.pdf", "Concurso público 1/2020 Advogado") is None


def test_hifen_do_fim_da_linha_que_ficou_com_o_espaco():
    papel = caderno((43, 100, "O plantão da MADRU-"), (43, 112, "GADA em Vilanova-"), (43, 124, "SP trouxe a revista Cas-"), (43, 136, "seta e um guarda-"), (43, 148, "chuva; itens II-"), (43, 160, "Sinos e mostram-"), (43, 172, "os."))
    contar = lambda palavras: {p: {"guarda": 900, "chuva": 900, "gada": 1, "casseta": 9}.get(p, 0) for p in palavras}  # noqa: E731
    certo = {"MADRU- GADA": "MADRUGADA", "*Cas- seta e Planeta*": "*Casseta e Planeta*", "Vilanova- SP": "Vilanova-SP", "guarda- chuva": "guarda-chuva",
             "II- Sinos": "II- Sinos", "mostram- os": "mostram-os", "pré- operatório": "pré- operatório", "": ""}  # fmt: skip
    assert {t: conferencia.sem_o_espaco_da_quebra(t, papel, contar) for t in certo} == certo


def test_colunas_que_a_leitura_misturou():
    papel = caderno((43, 100, "alunos com necessi-"), (43, 112, "dades especiais"), (320, 100, "as escolas da vila"))
    q = {"numero": 1, "enunciado": "os alunos com necessi- escolas dades especiais da vila", "alternativas": ["um", "dois"]}
    assert [m[0] for m in conferencia.das_colunas_misturadas(q, "", papel)] == ["ordem"]
    assert conferencia.das_colunas_misturadas({**q, "enunciado": "os alunos com necessi- dades especiais"}, "", papel) == []
    assert conferencia.das_colunas_misturadas({**q, "enunciado": "o prefixo **necessi-** tem o mesmo sentido"}, "", papel) == []


def test_codigo_da_prova_que_entrou_na_questao():
    doc = pymupdf.open()
    for _ in range(4):
        doc.new_page(width=595, height=842).insert_text((43, 747), "VILA/Sineiro", fontsize=8)
    papel = conferencia.Folhas(doc, "vunesp", [1])
    assert [t for t, _ in conferencia.do_codigo_da_prova(["VILA/Sineiro\nO sino da vila é", "TCP/IP", "o sino"], papel)] == ["sobra"]
    assert conferencia.do_codigo_da_prova(["TCP/IP", "SINO/Vento"], papel) == []
    prova = {"questoes": [{"enunciado": "VILA/Sineiro\nO sino\nTCP/IP", "alternativas": ["a sucessão. 7 VILA/Sineiro/Port", "um", "7 TCP/IP"]}]}
    assert conferencia._tirar_o_codigo_da_prova(prova, papel) == 2
    assert prova["questoes"] == [{"enunciado": "O sino\nTCP/IP", "alternativas": ["a sucessão.", "um", "7 TCP/IP"]}]


def test_nome_do_arquivo_e_linha_que_comeca_com_numero():
    assert conferencia._DADO_NA_FRASE.sub("\n", "é igual a **Dado:** 1 sino. **Dados** da **Obs**: vila") == "é igual a\n**Dado:** 1 sino. **Dados** da\n**Obs**: vila"
    assert conferencia._MENOS_DO_EXPOENTE.sub("⁻", "10**–**⁶ m, 3 dm–³, o -¹H, a vila–² e o sino**–**¹") == "10⁻⁶ m, 3 dm⁻³, o -¹H, a vila–² e o sino**–**¹"
    prova = {"questoes": [{"enunciado": "O sino tocou até\n2015. Depois parou.\n1. sino, e\n2. vento", "alternativas": ["um sino\n031_VilaSineira.indd", "arquivo.indd"]}],
             "textos": {"1": {"conteudo": "O sino, em\n1990, caiu.\n031_VilaSineira.indd 4"}}}
    assert conferencia._arrumar_as_linhas(prova) == 3
    assert prova["questoes"] == [{"enunciado": "O sino tocou até 2015. Depois parou.\n1. sino, e\n2. vento", "alternativas": ["um sino", "arquivo.indd"]}]
    assert prova["textos"]["1"]["conteudo"] == "O sino, em 1990, caiu."


def test_lacuna_que_a_leitura_perdeu():
    """A página tem o risco no meio da frase, e a questão lida ficou sem ele; a régua embaixo das palavras não conta."""
    def riscar(documento):
        x = max(p[2] for p in documento[0].get_text("words") if 165 < p[1] < 175) + 3
        documento[0].draw_line((x, 181), (x + 40, 181), width=0.5)
        documento[0].draw_line((43, 281.5), (120, 281.5), width=0.5)

    assert motivos(conferir(lida(), desenhar=riscar)) == {2: {"lacuna"}}
    assert motivos(conferir(lida(q2={"enunciado": pergunta(2) + " _____"}), desenhar=riscar)) == {}


def test_nome_da_materia_com_letras_faltando_ou_em_duas_linhas():
    assert [conferencia._nome_certo(t) for t in ("CONHECIMENTOS ES EC FICOS P", "C0nhecimentos específicos", "Conhementos Específicos", "Políticas de Saúde", "Matemátic", "Conhecimentos", "")] \
        == ["Conhecimentos Específicos"] * 3 + ["Políticas de Saúde", "Matemátic", "Conhecimentos", ""]
    def linha(y, texto):
        return (0, 0, y), None, pymupdf.Rect(300, y, 400, y + 11), texto, True
    assert conferencia._nomes_impressos([linha(25, "ESTATUTO E PRINCÍPIOS"), linha(39, "DA VILA DOS SINOS")]) == ["ESTATUTO E PRINCÍPIOS DA VILA DOS SINOS"]
    assert conferencia._nomes_impressos([linha(25, "Observe o sino"), linha(90, "Da vila")]) == ["Observe o sino", "Da vila"]


def test_nome_da_materia_no_fim_da_ultima_alternativa():
    fins = ["o sino e a vila\n**Conhecimentos Pedagógicos e Legislação**", "o sino\nNOÇÕES DE VENTO", "o sino\nDireito de tocar", "o sino\n**Direito** de tocar.", "Matemática", ""]
    prova = {"questoes": [{"alternativas": ["um", fim]} for fim in fins] + [{"alternativas": []}]}
    assert conferencia._sem_o_titulo_no_fim(prova) == 2
    assert [q["alternativas"][-1:] for q in prova["questoes"]] == [["o sino e a vila"], ["o sino"], *([f] for f in fins[2:]), []]


def test_nome_da_materia_com_maiusculas_misturadas():
    questoes = [{"secao": s} for s in ("HABILIDADEs ESPECÍFICAs", "COnhecimentos específicos", "Legislação do SUS", "MATEMÁTICA", "", None)]
    assert conferencia._titulos_inteiros(questoes) == 2
    assert [q["secao"] for q in questoes] == ["Habilidades Específicas", "Conhecimentos Específicos", "Legislação do SUS", "MATEMÁTICA", "", None]


def test_nome_da_materia_que_a_leitura_perdeu():
    """ "Matemática", em negrito, está impresso em cima da questão 11: ela e as seguintes são dessa matéria, até o próximo nome."""
    paginas = linhas_da_prova(antes={1: ["Língua Portuguesa"], 11: ["Matemática"], 16: ["ConheciMentos esPecíficos"]})
    paginas = [[(*l, "hebo") if l[2] in ("Língua Portuguesa", "Matemática", "ConheciMentos esPecíficos") else l for l in p] for p in paginas]
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, paginas), filetype="pdf"), "vunesp", list(range(1, 21)))
    questoes = [{**q, "secao": "" if q["numero"] == 1 else "Língua Portuguesa"} for q in lida()["questoes"]]
    assert conferencia._titulos_da_pagina(questoes, papel, {q["numero"]: q for q in questoes}) == 11
    assert [questoes[n]["secao"] for n in (0, 1, 9, 10, 14, 15, 19)] == ["Língua Portuguesa"] * 3 + ["Matemática"] * 2 + ["Conhecimentos Específicos"] * 2


def test_nome_da_materia_depois_de_alternativas_em_imagem():
    """As alternativas da questão 10 só estão na imagem dela, e "Matemática" vem logo abaixo da última."""
    paginas = linhas_da_prova(antes={11: ["Matemática"]})
    paginas = [[(*l, "hebo") if l[2] == "Matemática" else l for l in p] for p in paginas]
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, paginas), filetype="pdf"), "vunesp", list(range(1, 21)))
    questoes = [{**q, "secao": "Língua Portuguesa"} for q in lida()["questoes"]]
    questoes[9]["alternativas"] = [f"Alternativa {l} da figura" for l in "ABCDE"[: len(questoes[9]["alternativas"])]]
    assert conferencia._titulos_da_pagina(questoes, papel, {q["numero"]: q for q in questoes}) == 10
    assert [questoes[n]["secao"] for n in (9, 10, 19)] == ["Língua Portuguesa", "Matemática", "Matemática"]


def test_materia_sem_negrito_e_a_que_tem_nome_de_texto():
    """ "DIREITO CIVIL" em maiúsculas vale sem negrito; "História da Vila", só quando está logo acima da questão."""
    paginas = linhas_da_prova(antes={6: ["DIREITO CIVIL"], 11: ["História da Vila"], 16: ["História de um Sino", "O sineiro subiu a torre e cantou."]})
    paginas = [[(*l, "hebo") if str(l[2]).startswith("História") else l for l in p] for p in paginas]
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, paginas), filetype="pdf"), "vunesp", list(range(1, 21)))
    questoes = [{**q, "secao": "Língua Portuguesa"} for q in lida()["questoes"]]
    conferencia._titulos_da_pagina(questoes, papel, {q["numero"]: q for q in questoes})
    assert [questoes[n]["secao"] for n in (4, 5, 9, 10, 15, 19)] == ["Língua Portuguesa", "DIREITO CIVIL", "DIREITO CIVIL"] + ["História da Vila"] * 3


def test_fim_da_alternativa_corta_a_palavra_inteira():
    assert conferencia._sem_o_fim("o sino poderá Leia os quadrinhos da vila", ["eia os quadrinhos da vila"]) == "o sino poderá"
    assert conferencia._sem_o_fim("o sino poderá", ["Leia os quadrinhos"]) is None


def test_letras_trocadas_no_texto_de_apoio():
    achado = conferir(lida(q3={"enunciado": pergunta(3) + " §êí¶£Üü#Ü"}))
    assert "ilegivel" in motivos(achado)[3]


def test_linha_antes_do_aviso_e_da_questao_anterior():
    """A fonte da figura da questão 10 está logo acima de "Leia o texto para responder às questões de números 11 e 12": não é da 11."""
    aviso = ["(Fonte: Almanaque dos Sinos)", "O caso que segue ilustra as questões de números 11 e 12.", *TEXTO]
    prova = lida(**{f"q{n}": {"texto": "1"} for n in (11, 12)})
    prova["textos"] = {"1": {"conteudo": "\n".join(TEXTO), "imagens": []}}
    achado = motivos(conferir(prova, linhas_da_prova(antes={11: aviso})))
    assert not achado.get(11) and not achado.get(12) and achado[10] == {"corte"}


def test_aviso_que_cita_tres_questoes():
    assert [c[:2] for c in conferencia.comandos("O texto a seguir refere-se às questões de números 37, 38 e 39.")] == [(37, 39)]
    assert [c[:2] for c in conferencia.comandos("As questões de números 46 a 50 estão relacionadas ao enunciado do sino.")] == [(46, 50)]
    assert conferencia.comandos("As questões de números 46 a 50 valem dois sinos.") == []


def test_expoente_logo_depois_da_letra_da_alternativa():
    documento = pymupdf.open()
    for linhas in linhas_da_prova(mudar=lambda n, linhas, y: [linhas[0], *((x, yy, f"{t[:4]}10|- {k}|.") for k, (x, yy, t) in enumerate(linhas[1:], 3))] if n == 3 else linhas):
        folha = documento.new_page()
        for x, y, texto in linhas:
            for k, pedaco in enumerate(texto.split("|")):  # o do meio é o expoente
                folha.insert_text((x, y - 3 * (k == 1)), pedaco, fontsize=6.5 if k == 1 else 10)
                x += pymupdf.get_text_length(pedaco, fontsize=6.5 if k == 1 else 10)

    def tipos(alternativas):
        achado = conferencia.conferir(lida(q3={"alternativas": alternativas}), documento, "vunesp", None)
        return motivos(achado).get(3, set())

    assert "expoente" in tipos([f"10- {k}." for k in range(3, 8)])
    assert "expoente" not in tipos([f"10⁻{k}." for k in "³⁴⁵⁶⁷"])


def _figura(pasta, nome, pontos=None):
    """Um desenho de 24 por 10 quadradinhos; `pontos`: quais são escuros."""
    desenho = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 96, 40))
    desenho.clear_with(255)
    for k, escuro in enumerate(pontos):
        if escuro == "1":
            desenho.set_rect(pymupdf.IRect(4 * (k % 24), 4 * (k // 24), 4 * (k % 24) + 4, 4 * (k // 24) + 4), (20,))
    desenho.save(pasta / nome)
    return nome


def test_logotipo_da_banca_nao_e_figura_da_questao(tmp_path):
    logotipo = _figura(tmp_path, "logo.png", f"{int(conferencia._LOGOTIPOS[0], 16):0240b}")
    sino = _figura(tmp_path, "sino.png", "".join("1" if 6 < k % 24 < 16 else "0" for k in range(240)))
    assert conferencia.e_o_logotipo(tmp_path / logotipo) and not conferencia.e_o_logotipo(tmp_path / sino) and not conferencia.e_o_logotipo(tmp_path / "falta.png")
    prova = {"questoes": [{"enunciado": "Olhe.\n[figura 1]\n[figura 2]", "imagens": [logotipo, sino], "alternativas": ["um", "dois\n[figura 1]"], "imagens_alternativas": {"B": [logotipo]}}],
             "textos": {"1": {"conteudo": "O texto do sino.\n[figura 1]", "imagens": [logotipo]}}}  # fmt: skip
    assert conferencia._sem_o_logotipo(prova, tmp_path) == 3
    questao = prova["questoes"][0]
    assert (questao["enunciado"], questao["imagens"]) == ("Olhe.\n[figura 1]", [sino])
    assert (questao["alternativas"], questao["imagens_alternativas"]) == (["um", "dois"], {})
    assert prova["textos"]["1"] == {"conteudo": "O texto do sino.", "imagens": []}


def test_figura_depois_da_ultima_alternativa_e_de_outra_questao():
    prova = lida(q3={"alternativas": [*opcoes(3)[:4], opcoes(3)[4] + "\n[figura 1]"], "imagens_alternativas": {"E": ["a.png"]}})
    assert "sobra" in motivos(conferir(prova))[3]
    prova = lida(q3={"alternativas": [f"{t}\n[figura 1]" for t in opcoes(3)], "imagens_alternativas": {l: ["a.png"] for l in "ABCDE"}})
    assert "sobra" not in motivos(conferir(prova)).get(3, [])


def test_aviso_do_grupo_fica_num_lugar_so():
    aviso = "Nas questões de números 13 e 14, há figuras de sinos. Assinale a alternativa que diz de onde eles são."
    dupla = {"questoes": [{"texto": "1", "enunciado": aviso, "imagens": []}, {"texto": "1", "enunciado": aviso, "imagens": []}], "textos": {"1": {"conteudo": aviso, "imagens": []}}}
    assert conferencia._sem_repetir_o_aviso(dupla) == 2 and [q["texto"] for q in dupla["questoes"]] == [None, None]
    impressa = f"{ilegiveis.IMPRESSA}\n[figura 1]"
    placas = {"questoes": [{"texto": "1", "enunciado": f"{aviso}\n{impressa}", "imagens": ["a"], "recorte": True}, {"texto": "1", "enunciado": "[figura 1]", "imagens": ["b"]}],
              "textos": {"1": {"conteudo": f"{aviso}\n[figura 1]", "imagens": ["c"]}}}  # fmt: skip
    assert conferencia._sem_repetir_o_aviso(placas) == 2
    assert [q["enunciado"] for q in placas["questoes"]] == [impressa, "[figura 1]"] and placas["textos"]["1"] == {"conteudo": aviso, "imagens": []}
    outra = {"questoes": [{"texto": "1", "enunciado": "De onde é o sino?", "imagens": []}], "textos": {"1": {"conteudo": aviso, "imagens": []}}}
    assert conferencia._sem_repetir_o_aviso(outra) == 0


def test_grupo_que_fala_de_uma_figura_sem_ela():
    """ "As questões de números 11 e 12 referem-se à figura a seguir", e o que se leu dela foram só os números da régua."""
    aviso = ["As questões de números 11 e 12 referem-se à figura a seguir.", "1 000 m 500 0 1 000 2 000 m", "(Almanaque dos Sinos)"]
    prova = lida(**{f"q{n}": {"texto": "1"} for n in (11, 12)})
    prova["textos"] = {"1": {"conteudo": "\n".join(aviso), "imagens": []}}
    achado = motivos(conferir(prova, linhas_da_prova(antes={11: aviso})))
    assert achado[11] == achado[12] == {"sem texto"}


def test_palavras_coladas_na_quebra_da_linha():
    class papel:
        em_ordem = staticmethod(lambda: [(None, 0, None, linha, False) for linha in ("3. O sino segue a Cartilha\xad", "Badalada de toque e deixa no chão um rastro de")])

    prova = {"questoes": [{"enunciado": "O sino segue a *CartilhaBadalada de toque*", "alternativas": ["PowerPoint"]}], "textos": {"1": {"conteudo": "CartilhaBadalada"}}}
    conhecidas = lambda palavras: {p: 0 for p in palavras}  # noqa: E731
    assert conferencia._separar_na_quebra(prova, papel, conhecidas) == 2
    assert prova["questoes"][0] == {"enunciado": "O sino segue a *Cartilha Badalada de toque*", "alternativas": ["PowerPoint"]} and prova["textos"]["1"]["conteudo"] == "Cartilha Badalada"


class _FolhaDeLetras:
    """Uma folha em que se escolhe a largura de cada letra: "S~us" é "sus" com o "s" desenhado como maiúscula."""

    def __init__(self, linhas):
        self.linhas = linhas

    def get_text(self, tipo, flags):
        assert tipo == "rawdict"
        como_e = bool(flags & pymupdf.TEXT_IGNORE_ACTUALTEXT)
        linhas = [{"spans": [{"size": 10, "chars": [{"c": par[como_e], "origin": (10 * k, 20 * n)} for k, par in enumerate(linha)]}]} for n, linha in enumerate(self.linhas)]
        return {"blocks": [{"lines": linhas}]}


def test_maiuscula_que_o_pdf_guarda_como_minuscula():

    def linha(guardada, desenhada):
        return list(zip(guardada, desenhada))

    papel = [_FolhaDeLetras([linha("diretrizes do sus, considere", "diretrizes do SUS, considere"), linha("(E) concluído o toque", "(E) Concluído o toque"), linha("no código civil da vila", "no Código Civil da vila"),
                             linha("tribunal de contas do sino", "TRIBUNAL DE CONTAS DO SINO"), linha("bebeu 20 ml de chá", "bebeu 20 mL de chá"),
                             linha("festa na vila nova", "fEsTa Na vIla nova"), linha("olhe garfo, o sineiro", "olhe GARfO, o sineiro")])]  # fmt: skip
    prova = {"questoes": [{"enunciado": "As diretrizes do sus, considere. O sus é bom.", "alternativas": ["Ali, concluído o toque", "concluído o toque, *no código civil* da vila", "tribunal de contas do sino", "bebeu 20 ml de chá na festa na vila nova"]}],
             "textos": {"2": {"conteudo": "olhe *garfo*, o sineiro"}, "1": {"conteudo": "no código\ncivil da vila"}}}  # fmt: skip
    assert conferencia._por_as_maiusculas(prova, papel) > 0
    assert prova["questoes"][0]["enunciado"] == "As diretrizes do SUS, considere. O sus é bom."
    assert prova["questoes"][0]["alternativas"] == ["Ali, concluído o toque", "Concluído o toque, *no Código Civil* da vila", "tribunal de contas do sino", "bebeu 20 mL de chá na festa na vila nova"]
    assert prova["textos"]["2"]["conteudo"] == "olhe *GARFO*, o sineiro"
    assert prova["textos"]["1"]["conteudo"] == "no Código\nCivil da vila"


def test_titulo_colado_ao_comeco_do_texto():
    prova = {"questoes": [], "textos": {str(k): {"conteudo": t} for k, t in enumerate(["*A história do sino da vila* O sineiro subiu.", "*O sino da vila tocou.* Todos ouviram.", "*Sino* Ele tocou."])}}
    assert conferencia._arrumar_as_linhas(prova) == 1
    assert prova["textos"]["0"]["conteudo"] == "*A história do sino da vila*\nO sineiro subiu."


def test_fonte_da_figura_que_ficou_na_ultima_alternativa():
    prova = {"questoes": [
        {"texto": None, "enunciado": "Olhe o sino.\n[figura 1]\nEle é", "imagens": ["a"], "alternativas": ["de prata.", "de bronze.\n(Lia Prado. *O sineiro*, 2010)"]},
        {"texto": "1", "enunciado": "O sineiro está", "imagens": [], "alternativas": ["rouco.", "surdo.\n(Lia Prado. *O sineiro*. Adaptado)"]},
        {"texto": None, "enunciado": "Como na prova:\n[figura 1]", "imagens": ["b"], "recorte": True, "alternativas": ["120 latas.", "140 latas. (Vila, *Sinos*)"]},
        {"texto": None, "enunciado": "O fungo é", "imagens": [], "alternativas": ["do sino.", "da corda (*Fungus sineirus*)."]},
        {"texto": None, "enunciado": "Leia", "imagens": [], "alternativas": ["um\n(Lia, 2009)", "dois\n(Lia, 2010)"]},
    ], "textos": {"1": {"conteudo": "Leia a tira.\n[figura 1]", "imagens": ["c"]}}}  # fmt: skip
    assert conferencia._sem_a_fonte_no_fim(prova) == 3
    assert [q["alternativas"][-1] for q in prova["questoes"]] == ["de bronze.", "surdo.", "140 latas.", "da corda (*Fungus sineirus*).", "dois\n(Lia, 2010)"]
    assert prova["questoes"][0]["enunciado"] == "Olhe o sino.\n[figura 1]\n(Lia Prado. *O sineiro*, 2010)\nEle é"
    assert prova["textos"]["1"]["conteudo"] == "Leia a tira.\n[figura 1]\n(Lia Prado. *O sineiro*. Adaptado)"
    assert prova["questoes"][2]["enunciado"] == "Como na prova:\n[figura 1]"


def test_maiuscula_que_a_pagina_tambem_escreve_com_minuscula():
    """O título diz "do ESTADO de", e a questão, "do Estado de": sem saber qual é qual, a questão fica como está."""
    papel = [_FolhaDeLetras([list(zip("do estado de Vila Nova", "do ESTADO de Vila Nova")), list(zip("(A) do estado de Vila Velha", "(A) do estado de Vila Velha"))])]
    prova = {"questoes": [{"enunciado": "O sino", "alternativas": ["é do estado de Vila Velha."]}], "textos": {}}
    assert conferencia._por_as_maiusculas(prova, papel) == 0


def test_folha_de_uma_coluna_no_meio_de_uma_prova_de_duas():
    """A fonte alinhada à direita, no alto da folha larga, é da questão dela, e não do começo da coluna da direita."""
    documento = pymupdf.open()
    numero = 0
    for _ in range(2):
        folha = documento.new_page()
        for x in (43, 310):
            for y in (80, 260):
                numero += 1
                folha.insert_text((x, y), f"{numero}. {pergunta(numero)}"[:48], fontsize=10)
                for k, texto in enumerate(opcoes(numero)):
                    folha.insert_text((x + 17, y + 14 + 13 * k), f"({'ABCDE'[k]}) {texto}", fontsize=10)
    folha = documento.new_page()
    for n, y in ((9, 80), (10, 400)):
        folha.insert_text((43, y), f"{n}. O sineiro da vila sobe a torre todas as manhãs para tocar o sino, e os vizinhos", fontsize=10)
        for k in range(4):
            folha.insert_text((60, y + 14 + 13 * k), "contam as badaladas, uma por uma, até que a última se perca no vale distante.", fontsize=10)
        for k, texto in enumerate(opcoes(n)):
            folha.insert_text((60, y + 90 + 13 * k), f"({'ABCDE'[k]}) {texto}", fontsize=10)
    folha.insert_text((400, 145), "(Lia Prado, O sineiro)", fontsize=8)
    papel = conferencia.Folhas(documento, "vunesp", list(range(1, 11)))
    assert papel.prova.duas_colunas
    assert [n for n, linha in papel.donas() if "Lia Prado" in linha[3]] == [9]
    assert "Lia Prado" in papel.texto(9) and "Lia Prado" not in papel.texto(10)


def test_codigo_da_prova_que_abre_a_folha():
    codigo = "PMVN/Sineiro"
    paginas = [[(43, 60, codigo), *linhas] for linhas in linhas_da_prova()]
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, paginas), filetype="pdf"), "vunesp", list(range(1, 21)))
    assert papel.do_pe(codigo) and papel.do_pe("PMVN/Sineiro 4") and not papel.do_pe("e/ou") and not papel.do_pe("ABC/sino")


def test_prova_de_titulo_de_especialista_nao_e_concurso():
    assert baixadas.nao_e_concurso("Ginecologia - FEBRASGO - VUNESP - 2007/prova.pdf") == "não é de concurso: febrasgo"
    assert baixadas.nao_e_concurso("prova.pdf", "Concurso para título de especialista em sinos") == "não é de concurso: título de especialista"
    assert baixadas.nao_e_concurso("Médico - Pref. Vila Inventada/prova.pdf", "Concurso público. Prova de títulos") is None


def test_nome_da_figura_que_e_desenho_e_ficou_de_fora():
    """A questão tem a figura, mas o "Figura 1", longe dela e sem letras de verdade, não aparece em lugar nenhum."""
    q = {"numero": 7, "enunciado": "Olhe.", "alternativas": ["um", "dois"], "imagens": ["a.png"], "imagens_alternativas": {}}

    class papel:
        documento = {0: type("Folha", (), {"get_text": staticmethod(lambda *a, **k: [(50, 50, 80, 60, "escrita")])})}
        soltos = []
        desenhos_soltos = staticmethod(lambda pagina: papel.soltos)

    original = conferencia._so_a_questao
    try:
        conferencia._so_a_questao = lambda *a, **k: [(0, pymupdf.Rect(0, 0, 300, 300))]
        assert conferencia.das_letras_desenhadas(q, papel) == []
        papel.soltos = [pymupdf.Rect(400, 50, 410, 60), pymupdf.Rect(52, 51, 58, 59)]  # fora da questão, e em cima de uma palavra
        assert conferencia.das_letras_desenhadas(q, papel) == []
        papel.soltos = [pymupdf.Rect(100, 100, 106, 107)]
        assert [m[0] for m in conferencia.das_letras_desenhadas(q, papel)] == ["fracao"]
        assert conferencia.das_letras_desenhadas({**q, "recorte": True, "enunciado": f"{ilegiveis.IMPRESSA}\n[figura 1]"}, papel) == []
    finally:
        conferencia._so_a_questao = original


def test_titulo_no_lugar_da_figura_da_ultima_alternativa():
    figuras = {l: ["a.png"] for l in "ABCD"}
    prova = lida(q3={"alternativas": ["[figura 1]"] * 4 + ["**Política do Sino**"], "imagens_alternativas": figuras})
    assert "alternativas" in motivos(conferir(prova))[3]


def test_recorte_que_corta_a_tirinha_ao_meio():
    """A tirinha da largura da página fica embaixo das duas colunas, e o recorte levou só metade dela."""
    tirinha = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 200, 40))
    tirinha.clear_with(120)
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova()), filetype="pdf"), "vunesp", list(range(1, 21)))
    pagina, area = papel.regioes(20)[0]

    def desenhar(documento):
        documento[pagina].insert_image(pymupdf.Rect(60, area.y1 + 5, 500, area.y1 + 85), stream=tirinha.tobytes("png"), keep_proportion=False)

    def achados(largura):
        prova = lida(q20={"recorte": True, "imagens": ["a.png"], "enunciado": f"{pergunta(20)}\n{ilegiveis.IMPRESSA}\n[figura 1]"})
        next(q for q in prova["questoes"] if q["numero"] == 20)["areas"] = [[pagina + 1, [area.x0, area.y0, largura, area.y1 + 90]]]
        return [d for t, d in conferir(prova, desenhar=desenhar)["questoes"][20]["motivos"] if t == "recorte"]

    assert achados(280) == ["cortou uma figura ao meio"] and "cortou uma figura ao meio" not in achados(520)


def test_recorte_desce_ate_a_ultima_linha_da_fracao():
    """O recorte acabava no traço de "7/9", e o 9 ficou de fora."""
    documento = pymupdf.open(stream=folhas(None, linhas_da_prova()), filetype="pdf")
    papel = conferencia.Folhas(documento, "vunesp", list(range(1, 21)))
    pagina, area = papel.regioes(20)[0]
    folha = documento[pagina]
    folha.insert_text((80, area.y1 + 12), "9", fontsize=11)
    folha.draw_rect(pymupdf.Rect(80, area.y1 + 30, 140, area.y1 + 60), color=(0, 0, 0), fill=(0, 0, 0))
    papel = conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", list(range(1, 21)))
    pela_metade, no_quadro, no_branco = (pymupdf.Rect(area.x0, area.y0, area.x1, area.y1 + y) for y in (8, 45, 24))
    assert area.y1 + 12 < conferencia._ate_acabar(papel, pagina, pela_metade).y1 < area.y1 + 24
    assert conferencia._ate_acabar(papel, pagina, no_quadro).y1 > area.y1 + 60
    assert conferencia._ate_acabar(papel, pagina, no_branco) == no_branco


def test_materia_depois_de_alternativas_que_sao_figuras():
    """As alternativas da 5 são ícones, e o título "Matemática" está no alto da folha seguinte."""
    paginas = linhas_da_prova(antes={6: ["Matemática"]}, mudar=lambda n, linhas, y: [linhas[0], *((x, y, t[:3]) for x, y, t in linhas[1:])] if n == 5 else linhas)
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, paginas), filetype="pdf"), "vunesp", list(range(1, 21)))
    figuras = {"alternativas": ["[figura 1]"] * 5, "imagens_alternativas": {letra: ["a.png"] for letra in "ABCDE"}}
    questoes = lida(q5=figuras)["questoes"]
    abertas = {q["numero"]: q for q in questoes}
    assert "Matemática" in [l[3] for l in conferencia._depois_das_letras(papel, 6, abertas)]


def test_nome_da_materia_no_meio_do_enunciado():
    prova = {"questoes": [
        {"secao": "Geografia da Vila", "enunciado": "Olhe o mapa:\n**Geografia da Vila**\n[figura 1]\nO sino fica"},
        {"secao": "Direito do Sino", "enunciado": "**conhecimentos em direito**\n**Direito do Sino**\nO sineiro deve"},
        {"secao": "Direito do Sino", "enunciado": "O **Direito do Sino**\ndiz que"},
        {"secao": "Direito do Sino", "enunciado": "Direito do Sino\nEntre os objetivos dele está"},
        {"secao": "Direito do Sino", "enunciado": "Direito do Sino"},
    ]}  # fmt: skip
    assert conferencia._sem_o_titulo_no_meio(prova) == 3
    assert [q["enunciado"] for q in prova["questoes"]] == ["Olhe o mapa:\n[figura 1]\nO sino fica", "O sineiro deve", "O **Direito do Sino**\ndiz que", "Entre os objetivos dele está", "Direito do Sino"]


def test_nome_de_eixo_solto_fora_da_figura():
    class SemDesenho:
        def regioes(self, numero):
            return []

    def solto(enunciado, **mais):
        return bool(conferencia.dos_nomes_soltos({"numero": 1, "imagens": ["a"], "alternativas": ["um", "dois"], "enunciado": enunciado} | mais, SemDesenho()))

    assert solto("Olhe o sino.\n[figura 1]\nPressão\nEle é")
    assert solto("Olhe o sino.\n[figura 1]\nTemperatura (Arquivo pessoal)\nEle é")
    assert solto("Olhe o sino.\n10 m 10 m\n[figura 1]\nEle é")
    assert not solto("Olhe o sino.\n[figura 1]\n(Lia Prado)\nEsse sino é")
    assert not solto("Olhe o sino.\n[figura 1]\nEsse sino é")
    assert not solto("Olhe o sino.\nPressão\nEle é")


def test_folha_com_um_vao_no_meio_da_palavra_nao_parte_a_certa():
    """Uma das folhas traz "respecti vamente"; a leitura já tinha juntado, e a conferência a partia de novo."""
    espacos = conferencia.Espacos("os sinos tocam, respecti vamente, na vila e na torre dosino")
    contar = lambda palavras: {p: 50 if p == "respectivamente" else 9 for p in palavras}  # noqa: E731
    assert espacos.coladas("os sinos tocam, respectivamente, na vila", contar) == {}
    assert conferencia.palavras_erradas(["veja www.vila.com/porquesaopaulo e o arquivo sino_inicial.txt"], {"porque": 900000, "sao": 900000, "paulo": 900000, "sino": 900000, "inicial": 900000, "veja": 90, "arquivo": 90}) == {}


def test_hifen_que_a_prova_repete_com_um_espaco():
    prova = {"questoes": [{"enunciado": "O sino apresentava- -**se** mudo - -", "alternativas": ["mudar- -lhe o som", "3 - -2"]}], "textos": {}}
    assert conferencia._arrumar_as_linhas(prova) == 2
    assert prova["questoes"][0]["enunciado"] == "O sino apresentava-**se** mudo - -"
    assert prova["questoes"][0]["alternativas"] == ["mudar-lhe o som", "3 - -2"]


def test_linhas_que_misturam_as_colunas_de_uma_tabela_saem_do_texto():
    """A imagem da questão mostra a tabela; o texto que a leitura fez dela mistura as duas colunas."""
    folha = [(43, 100, "Ligue os sinos aos seus sons."), (43, 120, "I. Sino"), (150, 120, "a. som grave, que se"), (43, 133, "da torre"), (150, 133, "ouve de longe"),
             (43, 160, "Assinale a certa."), (43, 175, "(A) I-a."), (43, 188, "(B) I-b.")]  # fmt: skip
    linhas = [(pymupdf.Rect(x, y, x + 5 * len(t), y + 11), t) for x, y, t in folha]
    enunciado = f"Ligue os sinos aos seus sons.\nI. Sino a. som grave, que se da torre ouve de longe\nAssinale a certa.\n{ilegiveis.IMPRESSA}\n[figura 1]"
    assert conferencia._sem_as_linhas_misturadas(enunciado, linhas) == f"Ligue os sinos aos seus sons.\nAssinale a certa.\n{ilegiveis.IMPRESSA}\n[figura 1]"


def test_titulo_colado_e_frase_partida_dentro_do_enunciado():
    prova = {"questoes": [
        {"enunciado": "Considere o texto a seguir.\n*O sino que ninguém ouviu na vila* Um estudo dos sineiros da Vila Inventada mostra\nque quase todos os sinos da vila tocam na hora errada quando chove.", "alternativas": []},
        {"enunciado": "O sino da cigarra\nque distrai da fadiga, seria uma barra o trabalho da formiga na vila", "alternativas": []},
        {"enunciado": "*O sino da vila* Ele toca", "alternativas": []},
    ], "textos": {}}  # fmt: skip
    assert conferencia._arrumar_as_linhas(prova) == 1
    assert prova["questoes"][0]["enunciado"].split("\n") == [
        "Considere o texto a seguir.", "*O sino que ninguém ouviu na vila*",
        "Um estudo dos sineiros da Vila Inventada mostra que quase todos os sinos da vila tocam na hora errada quando chove."]  # fmt: skip


def test_risco_por_cima_das_letras_e_aspas_desenhadas():
    """A reta "AB" tem um risco em cima, e as aspas são dois desenhos: a leitura punha um sublinhado na linha de cima."""
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova()), filetype="pdf"), "vunesp", list(range(1, 21)))

    def soltos(desenhar):
        documento = pymupdf.open(stream=folhas(None, linhas_da_prova()), filetype="pdf")
        folha = documento[papel.numeros[7][0]]
        palavra = next(p for p in folha.get_text("words") if p[4] == "sementes" and p[1] > papel.numeros[7][1].y1)
        baseline = next(l["spans"][0]["origin"][1] for b in folha.get_text("dict")["blocks"] for l in b["lines"] if abs(l["bbox"][1] - palavra[1]) < 2)
        desenhar(folha, palavra[0], palavra[2], baseline)
        outra = conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", list(range(1, 21)))
        return conferencia.dos_tracos_de_cima(lida()["questoes"][6], outra)

    assert soltos(lambda f, x0, x1, y: f.draw_line((x0, y - 8.2), (x1, y - 8.2), width=0.5))
    assert soltos(lambda f, x0, x1, y: f.draw_line((x0, y + 1), (x1, y + 1), width=0.5)) == []
    assert soltos(lambda f, x0, x1, y: None) == []


def test_fracao_sem_traco_que_virou_dois_numeros_soltos():
    """"foi de 3. Sabendo-se", com o 11 meia linha abaixo do 3: é a fração 3/11. O fim de um parágrafo ("de 2014.") não é."""
    def com(*linhas):
        documento = pymupdf.open(stream=folhas(None, linhas_da_prova(5)), filetype="pdf")
        onde = conferencia.Folhas(documento, "vunesp", [1, 2, 3, 4, 5]).numeros[3][1]
        for x, abaixo, texto in linhas:
            documento[0].insert_text((x, onde.y1 + abaixo), texto, fontsize=9)
        papel = conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", [1, 2, 3, 4, 5])
        return conferencia._numero_embaixo_da_linha(papel, [(0, pymupdf.Rect(20, onde.y0 - 3, 580, onde.y0 + 90))])

    assert com((300, 3, "3. Sabendo-se que nessa vila"), (300, 9, "11"))
    assert com((300, 3, "a vila tem os seus sinos desde"), (300, 15, "de 2014.")) == []


def _pagina_de_duas_colunas(desenhar):
    """À esquerda, um texto para as questões 1 e 2, e depois elas; à direita, a questão 3, com um desenho."""
    documento = pymupdf.open()
    folha = documento.new_page(width=595, height=842)
    direita = [(60, "3. Assinale a alternativa que traz o nome certo do sino."), *((80 + 16 * k, f"({l}) sino de número {k}") for k, l in enumerate("ABCDE"))]
    esquerda = [(60, "Leia o texto para responder às questões de"), (72, "números 1 e 2."), (96, "O sino da vila inventada toca todo dia bem cedo, e a torre"), (108, "dele foi pintada de verde na primavera."),
                (300, "1. Segundo o texto, o sino da vila toca"), *((316 + 16 * k, f"({l}) no dia de número {k}") for k, l in enumerate("ABCDE")),
                (420, "2. Segundo o texto, a torre foi pintada de"), *((436 + 16 * k, f"({l}) uma cor de número {k}") for k, l in enumerate("ABCDE"))]  # fmt: skip
    for x, linhas in ((40, esquerda), (320, direita)):
        for y, texto in linhas:
            folha.insert_text((x, y), texto, fontsize=9)
    desenhar(folha)
    papel = conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", [1, 2, 3])
    papel.prova.duas_colunas = True
    papel.numeros.update({1: (0, pymupdf.Rect(40, 292, 200, 303)), 2: (0, pymupdf.Rect(40, 412, 200, 423)), 3: (0, pymupdf.Rect(320, 52, 560, 63))})
    faixa = conferencia._avisados(papel)[0][0]
    return conferencia._areas_do_grupo(papel, faixa)[0]


def test_figura_da_outra_coluna_nao_entra_no_texto_do_grupo():
    [(_, so_texto)] = _pagina_de_duas_colunas(lambda f: None)
    [(_, com_a_dele)] = _pagina_de_duas_colunas(lambda f: f.draw_rect((50, 130, 230, 200)))
    [(_, com_a_da_outra)] = _pagina_de_duas_colunas(lambda f: (f.draw_rect((305, 100, 320, 118)), f.draw_rect((330, 100, 378, 120)), f.draw_rect((380, 90, 430, 125))))
    assert so_texto.x1 < 298 and so_texto.y1 < 125
    assert com_a_dele.y1 >= 200
    assert com_a_da_outra == so_texto


def test_fim_do_aviso_vai_para_o_texto_de_apoio_sem_repetir_o_texto():
    """O texto já está ligado à questão, e só faltava a linha "Bento Sineiro.": a conferência colava o texto inteiro no enunciado."""
    corpo = ["O sino da vila inventada toca todo dia bem cedo e", "acorda os pombos do telhado da torre.", "Quem mora perto já nem escuta mais."]
    apoio = {"conteudo": " ".join(corpo), "imagens": []}
    impressas = ["Para responder às questões de números 3 a 6, leia o texto de", "Bento Sineiro.", *corpo]
    assert conferencia._com_o_aviso(apoio, impressas, 1, None)
    assert apoio["conteudo"] == "Para responder às questões de números 3 a 6, leia o texto de Bento Sineiro.\n" + " ".join(corpo)
    # a assinatura no meio do texto volta para o lugar dela
    apoio = {"conteudo": f"{corpo[0]} {corpo[1]} {corpo[2]}", "imagens": []}
    assert conferencia._com_o_aviso(apoio, [corpo[0], corpo[1], "B.S. Postado em 15/06.", corpo[2]], 2, None)
    assert apoio["conteudo"].split("\n") == [f"{corpo[0]} {corpo[1]}", "B.S. Postado em 15/06.", corpo[2]]
    # o texto de apoio é outro: o que está impresso antes da questão é dela
    assert not conferencia._com_o_aviso({"conteudo": "A vila tem uma feira de peixe aos domingos.", "imagens": []}, impressas, 1, None)
    assert not conferencia._com_o_aviso(None, impressas, 1, None)


def test_letras_invisiveis_saem_do_texto():
    assert conferencia.sem_invisiveis("questões de n\u00adúmeros 3 e 4") == "questões de números 3 e 4"
    assert conferencia.sem_invisiveis("uma rapo\u00ad sinha") == "uma raposinha"
    assert conferencia.sem_invisiveis("faz\u2028os sinos.\u200b \u200bA vila  tem") == "faz os sinos. A vila tem"
    assert conferencia.sem_invisiveis("Total:   3") == "Total:   3"  # sem nada invisível, os espaços ficam como estão
    prova = {"questoes": [{"enunciado": "( ) \x07Tocar o sino", "alternativas": ["a s\u00adacola"]}], "textos": {}}
    assert conferencia._arrumar_as_linhas(prova) == 2 and prova["questoes"][0] == {"enunciado": "( ) Tocar o sino", "alternativas": ["a sacola"]}


def test_nome_da_materia_no_lugar_da_ultima_figura():
    """As alternativas da 5 são ícones, o último se perdeu, e "conhecimentos específicos", do alto da outra folha, ficou no lugar dele."""
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova(10)), filetype="pdf"), "vunesp", list(range(1, 11)))
    questoes = [{**q, "secao": "Matemática"} for q in lida(10)["questoes"]]
    questoes[4] = {**questoes[4], "alternativas": ["[figura 1]"] * 4 + ["**conhecimentos específicos**"]}
    conferencia._titulos_da_pagina(questoes, papel, {q["numero"]: q for q in questoes})
    assert [q["secao"] for q in questoes] == ["Matemática"] * 5 + ["Conhecimentos Específicos"] * 5


def test_nome_da_materia_com_maiusculas_trocadas():
    certo = {"Conhecimentos ESPECÍFICOS": "Conhecimentos Específicos", "Noções De Sinos": "Noções de Sinos", "CONHECIMENTOS dos sinos": "Conhecimentos dos Sinos",
             "LEGISLAÇÃO DO SUS": "LEGISLAÇÃO DO SUS", "Legislação do SUS": "Legislação do SUS", "Conhecimentos gerais": "Conhecimentos gerais"}  # fmt: skip
    assert {t: conferencia._como_nome(t) for t in certo} == certo


# Defeitos dos lotes da Vunesp


def test_hifen_da_quebra_que_ficou_dentro_da_palavra():
    """ "camada de asfal-to": a folha só tem esse hífen no fim da linha. "wi-fi" e "Kearns-Sayre" ficam como estão."""
    papel = caderno((43, 100, "A camada de asfal-"), (43, 112, "to da praça foi resumi-"), (43, 124, "da; o wi-"), (43, 136, "fi da síndrome de Kearns-"), (43, 148, "Sayre, e o wi-fi, ver-"), (43, 160, "se com o ferreiro-"), (43, 172, "mor"))
    contar = lambda palavras: {p: {"asfalto": 90, "asfal": 1, "to": 3000, "resumida": 150, "resumi": 1, "da": 9000, "verse": 0, "ver": 5000, "se": 9000, "ferreiro": 40, "mor": 30}.get(p, 0) for p in palavras}  # noqa: E731
    certo = {"de asfal-to": "de asfalto", "*asfal-**to**": "*asfal**to**", "resumi-da;": "resumida;", "o wi-fi": "o wi-fi", "Kearns-Sayre": "Kearns-Sayre", "ver-se": "ver-se",
             "ferreiro-mor": "ferreiro-mor", "a@asfal-to.br": "a@asfal-to.br"}  # fmt: skip
    assert {t: conferencia.sem_o_espaco_da_quebra(t, papel, contar) for t in certo} == certo


def test_restos_pequenos_saem_do_texto():
    prova = {"questoes": [{"enunciado": "*. O sineiro subiu e  desceu realiza-  dos.", "alternativas": ["só o sino. (", "o sino (velho)"]}, {"enunciado": "maIor maIor maIor\nOlhe os sinos:", "alternativas": []},
                          {"enunciado": "... e o sino tocou", "alternativas": []}],
             "textos": {"1": {"conteudo": "O sino tocou.\n(Almanaque, 2010. Adaptado) azeitar = temperar"}, "2": {"conteudo": "O sino tocou.\n(Almanaque, 2010) Depois ele parou."}}}  # fmt: skip
    conferencia._arrumar_as_linhas(prova)
    assert prova["questoes"][0] == {"enunciado": "*O sineiro subiu e desceu realiza- dos.", "alternativas": ["só o sino.", "o sino (velho)"]}
    assert [q["enunciado"] for q in prova["questoes"][1:]] == ["Olhe os sinos:", "... e o sino tocou"]
    assert [t["conteudo"] for t in prova["textos"].values()] == ["O sino tocou.\n(Almanaque, 2010. Adaptado)\nazeitar = temperar", "O sino tocou.\n(Almanaque, 2010) Depois ele parou."]


def test_nome_da_materia_no_alto_do_texto_de_apoio():
    prova = {"questoes": [{"secao": "Conhecimentos dos Sinos", "enunciado": "O sino"}], "textos": {"1": {"conteudo": "conheciMentos dos sInos\nLeia o balanço."}, "2": {"conteudo": "Conhecimentos dos sinos."}}}
    assert conferencia._sem_o_titulo_no_meio(prova) == 1
    assert [t["conteudo"] for t in prova["textos"].values()] == ["Leia o balanço.", "Conhecimentos dos sinos."]


def test_letras_trocadas_junto_de_numeros():
    for trocado in ("se o sino pesar =66 ûí5èd4", "\u00d3 `T\u00a7S\u00edF n\u00e3o tocou 4\u00fb"):
        assert "ilegivel" in motivos(conferir(lida(q4={"enunciado": f"{pergunta(4)} {trocado}"})))[4]


def test_o_que_vem_antes_da_questao_para_no_primeiro_numero():
    """A área da questão anterior levava a folha seguinte inteira, e a 11 ganhava a "figura" dela mesma com a 12."""
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova()), filetype="pdf"), "vunesp", list(range(1, 21)))
    por_numero = {q["numero"]: q for q in lida()["questoes"]}
    pagina, r = papel.numeros[10]
    papel._regioes[10] = [(pagina, pymupdf.Rect(30, r.y0 - 2, 565, 800)), (pagina + 1, pymupdf.Rect(30, 30, 565, 800))]
    assert all(area.y1 < papel.numeros[11][1].y0 for p, area in conferencia._antes_da_questao(papel, 11, por_numero) if p == pagina + 1)
    # e a metade direita de uma folha de uma coluna só não é coluna nenhuma
    papel._regioes[10] = [(pagina, pymupdf.Rect(30, r.y0 - 2, 565, 800)), (pagina + 1, pymupdf.Rect(250, 30, 565, 800))]
    assert not [p for p, _ in conferencia._antes_da_questao(papel, 11, por_numero) if p == pagina + 1]


def test_o_que_esta_ao_lado_da_anterior_e_dela():
    """O "Passivo", impresso à direita do "Ativo" da questão 1, entrou no enunciado da 2, que está embaixo dela na folha."""
    papel = caderno((43, 100, "1. Olhe o balanço da feira."), (43, 120, "Ativo da feira"), *((60, 160 + 14 * k, f"({l}) sino {k}") for k, l in enumerate("ABCDE")), (43, 300, "2. O sineiro deve"))
    papel.numeros.update({1: (0, pymupdf.Rect(43, 92, 200, 103)), 2: (0, pymupdf.Rect(43, 292, 200, 303))})
    linha = lambda y, texto, x=43: ((0, 0, y), "vunesp", pymupdf.Rect(x, y - 8, x + 100, y + 3), texto, False)  # noqa: E731
    papel.donas = lambda: [(1, linha(160 + 14 * k, f"({l}) sino {k}")) for k, l in enumerate("ABCDE")] + [(1, linha(120, "Passivo da feira", 320)), (1, linha(260, "Observe a torre."))]
    achadas = conferencia._linhas_antes(papel, 2, {1: {"alternativas": [f"sino {k}" for k in range(5)]}, 2: {}})
    assert [l[3] for l in achadas] == ["Observe a torre."]


def test_maiuscula_pelo_comeco_inteiro_da_alternativa():
    """Noutra questão há "(A) o prazo" com minúscula mesmo: as palavras seguintes dizem qual das duas é."""
    papel = [_FolhaDeLetras([list(zip("(A) o prazo da vila nova", "(A) O prazo da vila nova")), list(zip("(B) o prazo do sino velho", "(B) o prazo do sino velho"))])]
    prova = {"questoes": [{"enunciado": "É certo:", "alternativas": ["o prazo da vila nova", "o prazo do sino velho"]}], "textos": {}}
    assert conferencia._por_as_maiusculas(prova, papel) == 1
    assert prova["questoes"][0]["alternativas"] == ["O prazo da vila nova", "o prazo do sino velho"]


BALANCO = [(x, 200 + 14 * k, t) for k, partes in enumerate((("Caixa", "800,00", "600,00"), ("Sinos", "1.900,00", "700,00"), ("Cordas", "50,00", "1.040,00"))) for x, t in zip((43, 150, 230), partes)]


def test_tabela_de_numeros_sem_riscos():
    area = [(0, pymupdf.Rect(30, 150, 290, 400))]
    alternativas = [(43, 260 + 14 * k, f"({l}) {k}") for k, l in enumerate("ABCDE")]
    assert caderno((43, 180, "1. Olhe o balanço da feira"), *BALANCO, *alternativas).numeros_em_colunas(area)
    assert not caderno((43, 180, "1. Olhe o balanço da feira"), *BALANCO[:6], *alternativas).numeros_em_colunas(area)
    assert not caderno((43, 180, "(A) 10"), *BALANCO).numeros_em_colunas(area)  # as alternativas em colunas
    assert caderno(*((43 + 8 * j, 200 + 14 * k, str(j + 1)) for k in range(5) for j in range(k + 1))).numeros_em_colunas(area)  # 1 / 1 2 / 1 2 3...
    nomes = [(43 + 40 * k, y, t) for y, linha in ((200, ("Ana", "Rui", "Bia", "Leo")), (214, ("150", "130", "140", "120"))) for k, t in enumerate(linha)]
    assert caderno(*nomes).numeros_em_colunas(area)
    assert not caderno((43, 200, "A sequência 5, 9, 6, 9, 11, 14, 11, 15 segue"), (43, 214, "um padrão, e 1 000 sinos tocam às 7."), (43, 228, "São 3 de 40.")).numeros_em_colunas(area)


def test_tabela_do_texto_que_virou_palavras_soltas():
    solta = "Caixa 800 600 Sinos 1.900 700 Cordas 50 1.040 Total 2.750 2.340"
    assert conferencia._com_a_tabela_solta(solta) and not conferencia._com_a_tabela_solta("Caixa | 800 | 600 | Sinos | 900 | 700 | Cordas | 50 | 40 | Total | 50")
    assert not conferencia._com_a_tabela_solta("Jan 100,00 Fev 110,00 Mar 120,00 Abr 220,00 Mai 240,00 Jun 260,00 Jul 300,00 Ago 310,00")
    assert not conferencia._com_a_tabela_solta("Dados: 1 dia = 86 400 segundos 1 metro = 1 000 litros 1 litro = 1 000 mililitros 1 quilo = 1 000 gramas = 1 000 000 miligramas")
    prova = lida(**{f"q{n}": {"texto": "1"} for n in (11, 12)})
    prova["textos"] = {"1": {"conteudo": f"Olhe o balanço da feira dos sinos.\n{solta}", "imagens": []}}
    achado = conferir(prova)
    assert all(["sem texto", conferencia._TABELA_SOLTA] in achado["questoes"][n]["motivos"] for n in (11, 12))


def test_seta_desenhada_no_meio_da_linha():
    """ "2 sinos ⟶ 3 cordas", com a seta em riscos: o texto lido dizia "2 sinos 3 cordas"."""
    def com(desenho):
        def desenhar(pagina):
            for forma in desenho:
                pagina.draw_polyline(forma, closePath=False)
        return caderno((43, 200, "2 sinos"), (110, 200, "3 cordas"), desenhar=desenhar).com_sinal_desenhado([(0, pymupdf.Rect(30, 150, 290, 400))])

    assert com([[(82, 197), (102, 197), (98, 195.5), (102, 197), (98, 198.5)]])
    assert not com([]) and not com([[(82, 197), (102, 197)]])  # o risco de uma lacuna
    assert not com([[(82, 230), (102, 230), (98, 228), (102, 230), (98, 232)]])  # fora da linha


def test_sinal_que_a_prova_desenha_com_uma_letra_sem_nome(monkeypatch):
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova()), filetype="pdf"), "vunesp", list(range(1, 21)))
    q = lida()["questoes"][3]

    def com(*pedacos):
        return lambda *a, **k: {"blocks": [{"lines": [{"spans": [{"font": f, "text": t} for f, t in pedacos], "bbox": (0, 0, 9, 9)}]}]} if a[1:2] == ("dict",) else ""

    monkeypatch.setattr(conferencia._Folha, "get_text", com(("Times", "menu Arquivo "), ("Wingdings-Regular", "\x02"), ("Times", " Salvar")))
    assert conferencia.dos_simbolos(q, papel) == [("ilegivel", "falta um sinal, como uma seta: menu Arquivo")]
    monkeypatch.setattr(conferencia._Folha, "get_text", com(("Wingdings-Regular", "\x02"), ("Times", " Salvar")))
    assert conferencia.dos_simbolos(q, papel) == []  # a bolinha de uma lista
    monkeypatch.setattr(conferencia._Folha, "get_text", com(("Times", "poros de 1,0 "), ("SymbolMT", "û"), ("Times", "m")))
    assert conferencia.dos_simbolos(q, papel)[0][1].startswith("um símbolo da prova")


def test_legenda_desenhada_embaixo_do_ultimo_icone():
    def mudar(n, linhas, y):
        return [linhas[0], *((60, y + 30 + 40 * k, f"({letra})") for k, letra in enumerate("ABCDE"))] if n == 20 else linhas

    documento = pymupdf.open(stream=folhas(None, linhas_da_prova(mudar=mudar)), filetype="pdf")
    ultima = documento[len(documento) - 1]
    letra = ultima.search_for("(E)")[-1]
    icone, legenda, longe = (pymupdf.Rect(80, letra.y0 + a, 130, letra.y0 + b) for a, b in ((-3, 20), (25, 34), (60, 70)))
    for r in (icone, legenda, longe):
        ultima.draw_rect(r)
    papel = conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", list(range(1, 21)))
    _, area = conferencia._so_a_questao(papel, 20, [f"Alternativa {l} da figura" for l in "ABCDE"], sem_o_seguinte=True)[-1]
    assert legenda.y1 <= area.y1 < longe.y0


def test_figura_de_poucos_riscos():
    """O triângulo e o terreno têm dois ou três riscos: já são figura. A moldura de um texto não é."""
    area = [(0, pymupdf.Rect(30, 90, 290, 400))]
    assert caderno((43, 100, "O terreno da torre"), desenhar=lambda p: p.draw_polyline([(60, 150), (160, 150), (110, 220)], closePath=True)).tem_desenho(area)
    assert not caderno((43, 100, "O terreno da torre"), desenhar=lambda p: p.draw_rect((40, 110, 280, 220))).tem_desenho(area)


def test_conforme_mostra_a_figura_e_ela_nao_veio():
    for frase, tipos in (("O terreno foi cercado, conforme mostra a figura, com corda.", {"sem figura"}), ("O preço está representado na figura.", {"sem figura"}),
                         ("O sino estava fora de escala normalizada.", None), ("O sineiro mostra a figura do santo.", None)):  # fmt: skip
        def mudar(n, linhas, y, frase=frase):
            return [(43, y - 13, f"4. {frase}"), (43, y, pergunta(4)), *linhas[1:]] if n == 4 else linhas

        assert motivos(conferir(lida(q4={"enunciado": f"{frase} {pergunta(4)}"}), linhas_da_prova(mudar=mudar))).get(4) == tipos


def test_texto_de_apoio_que_e_so_o_aviso():
    assert conferencia._so_o_aviso("Leia o texto para responder às questões de números **11** a **13**.")
    assert not conferencia._so_o_aviso("Nas questões de números 11 a 13, assinale a alternativa que preenche as lacunas.")
    assert not conferencia._so_o_aviso("Considere o texto da Lei nº 9 para responder às questões de números 11 a 13.")
    assert conferencia._de_uma_so("Leia a tira, para responder à questão de número 07.") == 7
    assert conferencia._de_uma_so("Leia a tira para responder às questões de números 07 e 08.") is None
    aviso = "Leia o texto para responder às questões de números 11 a 13."
    prova, paginas = com_texto(aviso=aviso)
    prova["textos"]["1"]["conteudo"] = aviso
    assert all("sem texto" in motivos(conferir(prova, paginas))[n] for n in (11, 12, 13))


def test_o_recorte_so_desculpa_a_linha_que_esta_dentro_dele():
    q = {"recorte": True, "areas": [[3, [30, 100, 290, 200]]]}
    assert conferencia._esta_na_imagem(q, 2, pymupdf.Rect(40, 150, 200, 160))
    assert not conferencia._esta_na_imagem(q, 2, pymupdf.Rect(40, 230, 200, 240)) and not conferencia._esta_na_imagem(q, 3, pymupdf.Rect(40, 150, 200, 160))
    assert conferencia._esta_na_imagem({"imagens": ["a.png"]}, 2, pymupdf.Rect(40, 230, 200, 240))


def test_texto_sem_aviso_e_de_todas_as_que_falam_dele():
    """O texto em inglês vem antes da 11, sem "leia o texto", e a leitura o deixou só no enunciado dela."""
    texto = [f"The old bell number {n} of the invented village rings early and wakes the doves of tower {n}." for n in range(1, 10)]
    perguntas = {11: "According to the text, the bell rings", 12: "In the second paragraph, the doves are", 13: "The author says the tower is", 14: pergunta(14)}

    def mudar(n, linhas, y):
        return [(43, y, f"{n}. {perguntas[n]}"), *linhas[1:]] if n in perguntas else linhas

    paginas = linhas_da_prova(mudar=mudar, antes={11: texto})
    prova = lida(**{f"q{n}": {"enunciado": p} for n, p in perguntas.items()})
    prova["questoes"][10]["enunciado"] = " ".join(texto) + "\n" + perguntas[11]
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, paginas), filetype="pdf"), "vunesp", list(range(1, 21)))
    achado = {"questoes": {n: {"motivos": [["sobra", "x"]]} for n in (11, 12, 13)}}
    assert conferencia._dar_o_texto_sem_aviso(prova, achado, papel, {q["numero"]: q for q in lida()["questoes"]}) == 3
    assert [q["texto"] for q in prova["questoes"][9:14]] == [None, "antes da 11", "antes da 11", "antes da 11", None]
    assert prova["questoes"][10]["enunciado"] == perguntas[11] and prova["textos"]["antes da 11"]["conteudo"] == " ".join(texto)
    assert achado["questoes"][11]["motivos"] == []


def test_texto_impresso_antes_do_aviso():
    """O texto, e só depois dele "Considere a notícia para responder às questões 11 a 13": a leitura guardou só o aviso."""
    texto = [f"O sino número {n} da vila inventada toca cedo e acorda os pombos da torre velha." for n in range(1, 6)]
    aviso = "Considere a notícia para responder às questões de números 11 a 13."
    prova = lida(**{f"q{n}": {"texto": "1"} for n in (11, 12, 13)})
    prova["textos"] = {"1": {"conteudo": aviso, "imagens": []}}
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova(antes={11: [*texto, aviso]})), filetype="pdf"), "vunesp", list(range(1, 21)))
    achado = {"questoes": {10: {"motivos": [["corte", conferencia._trecho(t)] for t in texto]}}}
    assert conferencia._dar_o_texto_antes_do_aviso(prova, achado, papel, {q["numero"]: q for q in lida()["questoes"]}, None) == 3
    assert {q["texto"] for q in prova["questoes"][10:13]} == {"grupo 11"} and achado["questoes"][10]["motivos"] == []
    assert prova["textos"]["grupo 11"]["conteudo"].startswith(texto[0]) and prova["textos"]["grupo 11"]["conteudo"].endswith(aviso)


def test_valores_ao_lado_da_lista_que_se_perderam():
    area = [(0, pymupdf.Rect(30, 150, 500, 400))]
    lista = ["• Venda do sino de prata da torre", "• Compra de corda para o sineiro", "• Conserto do telhado da vila"]
    papel = caderno(*((43, 200 + 14 * k, t) for k, t in enumerate(lista)), *((330, 200 + 14 * k, f"R$ {k + 2}00,00") for k in range(3)))
    assert papel.valor_perdido_ao_lado(area, "Em maio:\n" + "\n".join(lista))
    assert not papel.valor_perdido_ao_lado(area, "\n".join(f"{t} R$ {k + 2}00,00" for k, t in enumerate(lista)))
    assert not papel.valor_perdido_ao_lado(area, "Olhe a tabela:\n[figura 1]")
    # "Cordas e / Sinetas", nomes da tabela que está na figura, também estão na frase
    assert not caderno((43, 200, "Cordas e"), (330, 214, "300"), (43, 214, "Sinetas"), (330, 200, "20 m")).valor_perdido_ao_lado(area, "Comprou cordas e sinetas.\n[figura 1]")


def test_valores_do_texto_de_apoio_que_se_perderam_viram_imagem(tmp_path):
    aviso = "Considere os dados a seguir para responder às questões de números 11 e 12."
    lista = ["• Venda do sino de prata da torre velha", "• Compra de corda para o sineiro novo"]
    prova = lida(**{f"q{n}": {"texto": "1"} for n in (11, 12)})
    prova["textos"] = {"1": {"conteudo": "\n".join([aviso, *lista]), "imagens": []}}
    paginas = linhas_da_prova(antes={11: [aviso, *lista]})
    for linhas in paginas:
        linhas += [(330, y, "R$ 7.400,00") for x, y, t, *_ in list(linhas) if t in lista]
    (tmp_path / "vunesp" / "lidas" / "imagens").mkdir(parents=True)
    (tmp_path / "vunesp" / "inventada").write_bytes(folhas(None, paginas))
    caminho = tmp_path / "vunesp" / "lidas" / "inventada.json"
    caminho.write_text(json.dumps({**prova, "arquivo": "inventada"}), encoding="utf8")
    achado = conferencia.conferir_banca(tmp_path, "vunesp", processos=1)["vunesp:inventada"]
    assert conferencia.VERMELHA not in conferencia.cores(achado)
    agora = json.loads(caminho.read_text(encoding="utf8"))
    textos = [agora["textos"][q["texto"]] for q in agora["questoes"][10:12]]
    assert all(t["conteudo"].startswith(conferencia.ilegiveis.TEXTO_IMPRESSO) and t["imagens"] for t in textos)


def test_materia_depois_de_alternativa_que_acaba_num_icone():
    """A marca "[figura 1]" contava como letras da alternativa, e "conhecimentos específicos", logo depois dela, passava por alternativa."""
    def mudar(n, linhas, y):
        return [*linhas[:-1], (43, linhas[-1][1], "(E) clicar em"), (43, linhas[-1][1] + 30, "conhecimentos específicos", "hebo")] if n == 5 else linhas

    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova(10, mudar=mudar)), filetype="pdf"), "vunesp", list(range(1, 11)))
    questoes = [{**q, "secao": "Matemática"} for q in lida(10)["questoes"]]
    questoes[4]["alternativas"][-1] = "clicar em\n[figura 1]"
    conferencia._titulos_da_pagina(questoes, papel, {q["numero"]: q for q in questoes})
    assert [q["secao"] for q in questoes] == ["Matemática"] * 5 + ["Conhecimentos Específicos"] * 5


def test_o_que_esta_na_imagem_do_grupo_nao_falta_a_ninguem():
    """A 12 tem a imagem dela, e o texto do grupo tem outra: a linha do caso está na do grupo."""
    aviso = "Considere os dados a seguir para responder às questões de números 11 e 12."
    caso = "O sino de prata da torre velha custa muito mais do que a corda dele."
    prova = lida(q11={"texto": "1"}, q12={"texto": "1", "recorte": True, "imagens": ["b.png"], "areas": [[1, [0, 0, 5, 5]]]})
    prova["textos"] = {"1": {"conteudo": conferencia.ilegiveis.TEXTO_IMPRESSO + "\n[figura 1]", "imagens": ["a.png"]}}
    paginas = linhas_da_prova(antes={11: [aviso, caso]})
    assert "corte" not in motivos(conferir(prova, paginas)).get(12, set())
    prova["textos"]["1"]["conteudo"] = aviso
    prova["textos"]["1"]["imagens"] = []
    assert "corte" in motivos(conferir(prova, paginas)).get(12, set())


def test_questao_de_fora_do_grupo_que_copia_uma_frase_do_texto():
    """O texto é das questões 1 a 3, e a 5 pede o contrário de uma palavra desta frase dele: ele acompanha a 5 também."""
    prova, paginas = com_texto()
    frase = next(l for l in prova["textos"]["1"]["conteudo"].split("\n")[-1].split(". ") if len(l) > 40)
    prova["questoes"][13]["texto"] = "1"
    assert "texto de outra" in motivos(conferir(prova, paginas))[14]
    prova["questoes"][13]["enunciado"] = f"*{frase}* {prova['questoes'][13]['enunciado']}"
    assert "texto de outra" not in motivos(conferir(prova, paginas)).get(14, set())


def test_asterisco_impresso_que_chama_a_nota():
    certo = {"o sino em *pet shops** e feiras": "o sino em *pet shops*∗ e feiras", "*Mortes na torre**": "*Mortes na torre*∗", "**O sino** tocou *cedo*.": "**O sino** tocou *cedo*.",
             "VILA **(*) TOTAL COBRADO**": "VILA **(*) TOTAL COBRADO**", "*O sino **velho***": "*O sino **velho***"}  # fmt: skip
    assert {t: conferencia._com_a_chamada_da_nota(t) for t in certo} == certo


def test_aviso_em_duas_linhas():
    def donas(*linhas):
        return sorted(conferencia.avisos(list(linhas)))

    assert donas("(E) sino de prata.", "Releia o seguinte trecho do primeiro parágrafo do texto para", "responder às questões de números 03 e 04.", "O sino") == [1, 2]
    assert donas("(E) sino de prata", "Considere a seguinte passagem do texto para responder às", "questões de números 05 a 07.") == [1, 2]
    assert donas("Considere o sino da torre.", "Questões de números 05 a 07 referem-se ao texto.") == [1]
    assert donas("(E) sino", "Leia trechos da cantiga dos sineiros Lia", "Prado, Bento Corda e Rui Badalo", "para responder às questões de números 06 a 08.") == [1, 2, 3]


def test_hifen_da_quebra_entre_dois_espacos():
    """ "correspon - dentes": a prova põe um espaço antes do hífen do fim da linha."""
    papel = caderno((43, 100, "O sino e a corda correspon -"), (43, 112, "dentes foram pagos de -"), (43, 124, "mais; tocou sino -"), (43, 136, "corda na vila"))
    contar = lambda palavras: {p: {"correspondentes": 900, "dentes": 900, "demais": 5000, "de": 90000, "mais": 80000, "sino": 50, "corda": 50, "vila": 90, "torre": 90, "sa": 200, "sarampo": 300}.get(p, 0) for p in palavras}  # noqa: E731
    certo = {"corda correspon - dentes": "corda correspondentes", "pagos **de - mais**": "pagos **demais**", "sino - corda": "sino - corda", "vila - torre": "vila - torre", "o sa - rampo": "o sarampo"}
    assert {t: conferencia.sem_o_espaco_da_quebra(t, papel, contar) for t in certo} == certo


def test_metade_direita_da_figura_que_ocupa_a_folha():
    """A 1 vai de um lado ao outro da folha, com uma tela de computador; a 2 está no alto da folha seguinte, e não leva a metade direita dela."""
    documento = pymupdf.open()
    um = documento.new_page(width=595, height=842)
    um.insert_text((43, 100), "1. Observe a tela a seguir, em que o sineiro da vila inventada guarda os arquivos e as pastas dele.", fontsize=9)
    um.insert_text((330, 140), "Pasta dos sinos da torre", fontsize=9)
    for k, l in enumerate("ABCDE"):
        um.insert_text((60, 200 + 14 * k), f"({l}) sino {k}", fontsize=9)
    um.insert_text((43, 300), "Observe a corda.", fontsize=9)
    documento.new_page(width=595, height=842).insert_text((43, 60), "2. O sineiro deve", fontsize=9)
    papel = conferencia.Folhas(pymupdf.open(stream=documento.tobytes(), filetype="pdf"), "vunesp", [1, 2])
    papel.prova.duas_colunas = True
    papel.numeros.update({1: (0, pymupdf.Rect(43, 92, 500, 103)), 2: (1, pymupdf.Rect(43, 52, 200, 63))})
    em_ordem = [(43, 100, 500, "1. Observe a tela a seguir"), *((60, 200 + 14 * k, 110, f"({l}) sino {k}") for k, l in enumerate("ABCDE")), (43, 300, 120, "Observe a corda."), (330, 140, 440, "Pasta dos sinos da torre")]
    papel.donas = lambda: [(1, ((0, 0, y), 0, pymupdf.Rect(x, y - 8, x1, y + 3), t, False)) for x, y, x1, t in em_ordem]
    por_numero = {1: {"alternativas": [f"sino {k}" for k in range(5)]}, 2: {}}
    assert [l[3] for l in conferencia._linhas_antes(papel, 2, por_numero)] == ["Observe a corda."]


def test_tirinha_ao_lado_do_aviso_do_grupo_seguinte():
    """O aviso da 3 está na coluna da esquerda, embaixo da 1; a fala à direita, acima da 2, é da tirinha das duas primeiras."""
    papel = conferencia.Folhas(pymupdf.open(stream=folhas(None, linhas_da_prova(10)), filetype="pdf"), "vunesp", list(range(1, 11)))
    certas, k = papel.donas(), next(k for k, (n, _) in enumerate(papel.donas()) if n == 2)
    molde = certas[k][1]
    novas = [(1, (*molde[:3], t, False)) for t in ("Leia o texto para responder às questões de números 3 a 5.", "ESTAMOS FALANDO DOS SINOS")]
    papel.donas = lambda: [*certas[:k], *novas, *certas[k:]]
    achado = conferencia.da_cobertura(papel, lida(10)["questoes"], {})
    assert 1 in achado and not {3, 4, 5} & set(achado)


def test_dois_textos_ja_apresentados():
    """O aviso da 6 só cita os dois textos de cima: ela leva os dois, e não o aviso sozinho."""
    sinos, cordas = "Os sinos da vila tocam de manhã. " * 8, "As cordas da torre são novas. " * 9
    crua = {"questoes": [{"numero": n, "texto": t} for n, t in ((1, "2"), (2, "2"), (3, "3"), (4, None), (5, "3"), (6, None))], "textos": {"1": {"conteudo": "capa"}, "2": {"conteudo": sinos}, "3": {"conteudo": cordas}}}
    assert conferencia._JA_DADOS.search("Considere os dois textos, já apresentados, para responder às questões de números 06 e 07.")
    assert not conferencia._JA_DADOS.search("Leia os textos a seguir para responder às questões de números 06 e 07.")
    assert conferencia._os_dois_textos_de_cima(crua, 6) == (f"**Texto 1**\n{sinos}\n**Texto 2**\n{cordas}", [])
    assert conferencia._os_dois_textos_de_cima(crua, 3) == ("", [])


def test_palavras_coladas_pelo_hifen_invisivel():
    """Hífen invisível e espaço no fim da linha: são duas palavras. Sem o espaço, é quebra de verdade."""

    class Folha:
        def get_text(self):
            return "o sino novo. Assinale\xad \na alternativa que diz o ba\xad\ndalo certo\n"

    crua = {"questoes": [{"enunciado": "O sino novo. Assinalea alternativa.", "alternativas": ["o badalo certo"]}], "textos": {"1": {"conteudo": "Assinalea torre."}}}
    assert conferencia._separar_as_coladas(crua, [Folha()]) == 2
    assert crua["questoes"][0] == {"enunciado": "O sino novo. Assinale a alternativa.", "alternativas": ["o badalo certo"]}
    assert crua["textos"]["1"]["conteudo"] == "Assinale a torre."
    assert conferencia._separar_as_coladas(crua, [Folha()]) == 0


def test_fracao_desfeita_na_questao_que_ja_tem_a_imagem():
    """"9 2 ." no lugar de 2/9, e a questão já mostra a prova impressa: as alternativas passam a ser as da figura."""
    assert conferencia.formulas.fracoes_desfeitas(["9 2 .", "9 3.", "9 6.", "9"])


def test_asteriscos_impressos_nao_viram_italico():
    """A questão pergunta dos asteriscos: os dois estão na prova, e na tela virariam itálico."""
    impresso = "(A) No sino* da torre* não há corda.\n(B) O sineiro* tocou.\nUm sino inventado: fala do bronze*."
    assert conferencia.com_os_asteriscos_impressos("No sino *da torre* não há corda.", impresso.replace("sino* da", "sino *da")) == "No sino ∗da torre∗ não há corda."
    assert conferencia.com_os_asteriscos_impressos("O sineiro* tocou.", impresso) == "O sineiro* tocou."
    assert conferencia.com_os_asteriscos_impressos("Um *sino* inventado", impresso) == "Um *sino* inventado"


def test_hifen_que_a_propria_prova_mostra():
    """"latino-americanos" está inteiro numa linha da prova, e a leitura juntou o da quebra. "Asfalto", o banco conhece."""

    class Folha:
        def get_text(self):
            return "os sineiros latino-americanos e o asfal-to da torre\nos sinos latino-\namericanos\n"

    crua = {"questoes": [{"enunciado": "Os sinos latinoamericanos.", "alternativas": ["o asfalto da torre", "Latinoamericanos"]}], "textos": {}}
    assert conferencia._com_o_hifen_impresso(crua, [Folha()], lambda palavras: {"asfalto": 900}) == 2
    assert crua["questoes"][0] == {"enunciado": "Os sinos latino-americanos.", "alternativas": ["o asfalto da torre", "Latino-americanos"]}


def test_alternativas_iguais_valem_as_da_figura():
    """Na prova há cinco fórmulas diferentes, e a leitura só viu a letra de cada uma."""
    assert conferencia._alternativas_iguais(["O", "O", "OCH3", "O", "N"])
    assert not conferencia._alternativas_iguais(["um sino", "dois sinos", "três sinos"])
    assert not conferencia._alternativas_iguais(["[figura 1]", "[figura 1]"])


def test_titulo_em_versalete_e_numero_da_pagina_no_comeco():
    """O nome da matéria e o número da página ficam no alto da coluna, e não são da questão."""

    def prova(*enunciados):
        return {"questoes": [{"enunciado": e} for e in enunciados]}

    crua = prova("**arte dos sinos**\nO sino tocou", "**Poema do sino**\no sino toca", "**o sino toca.**\nQuem escreveu?", "**4**\nDos sinos, sobram")
    assert conferencia._sem_o_titulo_miudo(crua) == 1
    assert [q["enunciado"] for q in crua["questoes"]] == ["O sino tocou", "**Poema do sino**\no sino toca", "**o sino toca.**\nQuem escreveu?", "**4**\nDos sinos, sobram"]
    crua = prova("**4**\nO sino", "**5 Música**\nA torre", "A corda", "**6**\nO bronze")
    assert conferencia._sem_o_titulo_miudo(crua) == 3
    assert [q["enunciado"] for q in crua["questoes"]] == ["O sino", "A torre", "A corda", "O bronze"]


def test_letras_gregas_trocadas_e_acentos_separados():
    assert conferencia.letras_certas("o ȕ-sino, de 200 ȍ, com Į = 3 e ǻt = 2") == "o β-sino, de 200 Ω, com α = 3 e Δt = 2"
    separados = "a evide \u0302ncia da relac \u0327a \u0303 o do sino e das func\u0327o\u0303 es do sineiro"
    assert conferencia.letras_certas(separados) == "a evidência da relação do sino e das funções do sineiro"
    assert conferencia.letras_certas("a maçã os sineiros comeram, e o sino é são") == "a maçã os sineiros comeram, e o sino é são"
