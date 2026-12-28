"""As provas baixadas à mão, em pastas com a prova e o gabarito. Tudo aqui é inventado."""

import json
import os
import re

import pymupdf
import pytest

from programa.fontes import baixadas
from programa.regras import bancas, gabarito, hifens, leitor, pdf


def folhas(caminho, paginas, tamanho=10):
    """Um PDF com as linhas dadas: (x, y, texto[, fonte[, cor]]), uma lista por página."""
    doc = pymupdf.open()
    for linhas in paginas:
        p = doc.new_page(width=595, height=842)
        for linha in linhas:
            x, y, texto, fonte, cor = (*linha, "helv", (0, 0, 0))[:5] if len(linha) == 3 else (*linha, (0, 0, 0))[:5]
            p.insert_text((x, y), texto, fontsize=tamanho, fontname=fonte, color=cor)
    conteudo = doc.tobytes()
    if caminho:
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_bytes(conteudo)
    return conteudo


CERTAS = "ABCDE" * 5


def prova_inventada(quantas=25, y0=120, marcar=False, assunto="nuvem"):
    """Questões simples, 5 por página, com alternativas "(A)"."""
    paginas = []
    for n in range(1, quantas + 1):
        if (n - 1) % 5 == 0:
            paginas.append([(43, 40, "PREFEITURA DE VILA INVENTADA")])
            y = y0
        paginas[-1].append((43, y, f"{n}.  A {assunto} de número {n * 7} passa pela Vila Inventada e deixa cair"))
        for k, letra in enumerate("ABCDE"):
            altura, texto = y + 16 + 14 * k, f" {n + k * 3} gotas de chuva azul."
            if marcar and letra == CERTAS[n - 1]:  # "(A)) 1 gotas...", com o parêntese a mais em branco
                fim = 60 + pymupdf.get_text_length(f"({letra})", fontsize=10)
                mais = pymupdf.get_text_length(")", fontsize=10)
                paginas[-1] += [(60, altura, f"({letra})"), (fim, altura, ")", "helv", (1, 1, 1)), (fim + mais, altura, texto)]
            else:
                paginas[-1].append((60, altura, f"({letra}){texto}"))
        y += 110
    return paginas


def gabarito_inventado(cargo="Analista de Nuvens", respostas=CERTAS):
    linhas = [(43, 60, "GABARITO DEFINITIVO"), (43, 80, f"Cargo: {cargo}")]
    linhas += [(43 + 90 * ((n - 1) // 10), 110 + 16 * ((n - 1) % 10), f"{n:03d} - {r}") for n, r in enumerate(respostas, 1)]
    return [linhas]


# Nome da pasta, órgão e grupos


def test_nome_da_pasta_diz_cargo_orgao_e_ano():
    d = baixadas.do_nome_da_pasta("Analista de Nuvens - DPE_SP - FCC - 2013")
    assert (d["cargo"], d["sigla"], d["ano"]) == ("Analista de Nuvens", "DPE_SP", 2013)
    assert baixadas.do_nome_da_pasta("Analista de Nuvens - DPE_SP - FCC - 2013 (1)") == d  # baixada duas vezes
    vazio = baixadas.do_nome_da_pasta("Analista de Nuvens - Órgão não informado - Banca não informada - Ano não informado")
    assert vazio["cargo"] == "Analista de Nuvens" and not vazio.get("sigla") and not vazio.get("ano")


def test_cada_pasta_e_um_grupo(tmp_path):
    for nome in ("Cargo Um - X - FCC - 2010/prova.pdf", "Cargo Um - X - FCC - 2010/gabarito.pdf", "Cargo Dois - X - FCC - 2010/prova.pdf"):
        folhas(tmp_path / nome, [[(43, 60, "nada")]])
    g = baixadas.grupos(tmp_path)
    assert len(g) == 2 and len(g["Cargo Um - X - FCC - 2010"]) == 2


# O caminho inteiro


@pytest.fixture
def baixada(tmp_path):
    origem = tmp_path / "baixadas"
    folhas(origem / "Analista de Nuvens - DPE_SP - FCC - 2013/prova.pdf", prova_inventada())
    folhas(origem / "Analista de Nuvens - DPE_SP - FCC - 2013/gabarito.pdf", gabarito_inventado())
    folhas(origem / "Fiscal de Chuva - DPE_SP - FCC - 2013/prova.pdf", prova_inventada(assunto="garoa"))
    return origem


def test_junta_a_prova_ao_gabarito_da_mesma_pasta(baixada, tmp_path):
    totais = baixadas.preparar(tmp_path / "fontes", lambda m: None, 1, origem=baixada)
    assert (totais["provas"], totais["questoes"], totais["com_gabarito"], totais["erros"]) == (2, 50, 1, 0)
    lidas = {l["cargo_pagina"]: l for l in (json.loads(c.read_text()) for c in bancas.lidas(tmp_path / "fontes", "fcc"))}
    com = lidas["Analista de Nuvens"]
    assert com["sigla"] == "DPE/SP" and com["ano"] == 2013
    assert [com["gabarito"]["respostas"][str(n)] for n in range(1, 26)] == list(CERTAS)
    assert com["questoes"][3]["alternativas"][1] == "7 gotas de chuva azul."
    sem = lidas["Fiscal de Chuva"]
    assert sem["gabarito"] is None and bancas.conferir(sem)[0] == []


def test_ler_de_novo_nao_repete_o_que_ja_foi_lido(baixada, tmp_path):
    baixadas.preparar(tmp_path / "fontes", lambda m: None, 1, origem=baixada)
    assert baixadas.preparar(tmp_path / "fontes", lambda m: None, 1, origem=baixada)["provas"] == 0


def test_ajuste_feito_a_mao_vale_mais_e_pode_tirar_a_prova(baixada, tmp_path):
    pasta = tmp_path / "fontes" / "fcc"
    pasta.mkdir(parents=True)
    (pasta / "ajustes.json").write_text(json.dumps({
        "Fiscal de Chuva - DPE_SP - FCC - 2013/prova.pdf": {"cargo": "Fiscal de Garoa", "ano": 2014, "respostas": {str(n): "B" for n in range(1, 26)}},
        "Analista de Nuvens - DPE_SP - FCC - 2013/prova.pdf": {"fora": "não é prova"}}), encoding="utf8")  # fmt: skip
    baixadas.preparar(tmp_path / "fontes", lambda m: None, 1, origem=baixada)
    lidas = {l["cargo_pagina"]: l for l in (json.loads(c.read_text()) for c in bancas.lidas(tmp_path / "fontes", "fcc"))}
    assert lidas["Fiscal de Garoa"]["ano"] == 2014 and lidas["Fiscal de Garoa"]["gabarito"]["respostas"]["9"] == "B"
    assert bancas.conferir(lidas["Analista de Nuvens"]) == ([], ["não é prova"])


def test_a_mesma_prova_em_dois_arquivos_entra_uma_vez(tmp_path):
    origem = tmp_path / "baixadas"
    # A segunda cópia tem uma linha a mais: o arquivo é outro, as questões são as mesmas.
    outra = prova_inventada()
    outra[0].append((43, 60, "Segunda via do caderno de prova da vila"))
    for pasta, paginas in (("Fiscal - DPE_SP - FCC - 2013", prova_inventada()), ("Fiscal - DPE_SP - FCC - 2013 (1)", outra)):
        folhas(origem / pasta / "prova.pdf", paginas)
        folhas(origem / pasta / "gabarito.pdf", gabarito_inventado("Fiscal"))
    baixadas.preparar(tmp_path / "fontes", lambda m: None, 1, origem=origem)
    lidas = [json.loads(c.read_text()) for c in bancas.lidas(tmp_path / "fontes", "fcc")]
    assert len(lidas) == 2 and sum(bool(l.get("repete")) for l in lidas) == 1


# Pastas que juntam provas de concursos diferentes

SEM_ORGAO = "Órgão não informado - Banca não informada - Ano não informado"
OUTRAS = "BCDEA" * 5


def capa(*linhas):
    return [[(43, 60 + 20 * k, linha) for k, linha in enumerate(linhas)]]


def baixar(caminho, paginas, segundo):
    """Guarda o PDF como se tivesse sido baixado naquele segundo."""
    folhas(caminho, paginas)
    os.utime(caminho, (1_700_000_000 + segundo,) * 2)


def ler_tudo(origem, fontes):
    baixadas.preparar(fontes, lambda m: None, 1, origem=origem)
    return {l["arquivo"]: l for l in (json.loads(c.read_text()) for c in bancas.lidas(fontes, "fcc"))}


def respostas(lida):
    return "".join(lida["gabarito"]["respostas"][str(n)] or "X" for n in range(1, 26))


def test_o_gabarito_e_o_que_foi_baixado_junto(tmp_path):
    pasta = tmp_path / "baixadas" / f"Fiscal - {SEM_ORGAO}"
    baixar(pasta / "prova.pdf", capa("TRIBUNAL REGIONAL DO TRABALHO DA 23a REGIÃO", "Maio/2011") + prova_inventada(), 0)
    baixar(pasta / "gabarito.pdf", gabarito_inventado("Fiscal"), 5)
    baixar(pasta / "prova_nova.pdf", capa("TRIBUNAL REGIONAL DO TRABALHO DA 5a REGIÃO", "Maio/2013") + prova_inventada(assunto="garoa"), 100)
    baixar(pasta / "gabarito_novo.pdf", gabarito_inventado("Fiscal", OUTRAS), 104)
    baixar(pasta / "prova_so.pdf", capa("TRIBUNAL REGIONAL DO TRABALHO DA 9a REGIÃO", "Maio/2015") + prova_inventada(assunto="neblina"), 200)
    lidas = {n.split("/")[1]: l for n, l in ler_tudo(tmp_path / "baixadas", tmp_path / "fontes").items()}
    assert respostas(lidas["prova.pdf"]) == CERTAS and respostas(lidas["prova_nova.pdf"]) == OUTRAS
    assert [(lidas[n]["sigla"], lidas[n]["ano"]) for n in ("prova.pdf", "prova_nova.pdf")] == [("TRT 23", 2011), ("TRT 5", 2013)]
    assert lidas["prova_so.pdf"]["gabarito"] is None  # melhor nenhum do que o de outro concurso


def test_gabarito_do_mesmo_concurso_em_outra_pasta(tmp_path):
    origem = tmp_path / "baixadas"
    baixar(origem / f"Fiscal - {SEM_ORGAO}" / "prova_b02_tipo_001.pdf", capa("TRIBUNAL REGIONAL DO TRABALHO DA 23a REGIÃO", "Maio/2011") + prova_inventada(), 0)
    varios = gabarito_inventado("A01 - ANALISTA DE NUVENS") + gabarito_inventado("B02 - FISCAL", OUTRAS)
    for pagina in varios:
        pagina.insert(2, (43, 94, "Tipo gabarito 1"))
    baixar(origem / "Analista de Nuvens - TRT 23ª - FCC - 2011" / "prova_a01_tipo_001.pdf", prova_inventada(assunto="garoa"), 100)
    baixar(origem / "Analista de Nuvens - TRT 23ª - FCC - 2011" / "gabaritos.pdf", varios, 103)
    lidas = {n.split("/")[1]: l for n, l in ler_tudo(origem, tmp_path / "fontes").items()}
    assert respostas(lidas["prova_b02_tipo_001.pdf"]) == OUTRAS and respostas(lidas["prova_a01_tipo_001.pdf"]) == CERTAS


def test_mudanca_depois_dos_recursos_vale_mais_que_o_gabarito(tmp_path):
    pasta = tmp_path / "baixadas" / "Analista Judiciário - Nuvens - TRT 23ª - FCC - 2011"
    baixar(pasta / "prova_a01_tipo_001.pdf", prova_inventada(), 0)
    baixar(pasta / "gabarito_preliminar.pdf", gabarito_inventado("Analista Judiciário - Nuvens"), 3)
    lida = next(iter(ler_tudo(tmp_path / "baixadas", tmp_path / "fontes").values()))
    assert lida["gabarito"]["tipo"] == "preliminar" and respostas(lida) == CERTAS
    # O documento chega depois: a prova já lida é refeita sem ser lida de novo.
    baixar(pasta / "alteracao.pdf", capa("ALTERAÇÃO DE GABARITO", "Analista Judiciário - Nuvens (A01)", "Questão 2 tipo 1 E", "Questão 3 tipo 1"), 6)
    totais = baixadas.preparar(tmp_path / "fontes", lambda m: None, 1, origem=tmp_path / "baixadas")
    assert (totais["provas"], totais["refeitas"]) == (0, 1)
    lida = json.loads(next(iter(bancas.lidas(tmp_path / "fontes", "fcc"))).read_text())
    assert respostas(lida) == "AEX" + CERTAS[3:] and lida["mudou"] == {"2": "E", "3": None} and lida["gabarito"]["tipo"] == "definitivo"


def test_mudanca_vale_para_a_mesma_questao_em_outro_cargo_do_concurso(tmp_path):
    origem = tmp_path / "baixadas"
    um, outro, depois = (origem / f"Analista Judiciário - {c} - TRT 23ª - FCC - {a}" for c, a in (("Nuvens", 2011), ("Contador de Gotas", 2011), ("Fiscal", 2015)))
    for k, pasta in enumerate((um, outro, depois)):
        baixar(pasta / "prova.pdf", capa(f"Caderno {k}") + prova_inventada(), 100 * k)
        baixar(pasta / "gabarito.pdf", gabarito_inventado("Analista"), 100 * k + 3)
    baixar(um / "alteracao.pdf", capa("ALTERAÇÃO DE GABARITO", "Analista Judiciário - Especialidade Nuvens", "Questão 2 tipo 1 E"), 6)
    lidas = {l["cargo_pagina"].split(" – ")[-1]: l for l in ler_tudo(origem, tmp_path / "fontes").values()}
    assert respostas(lidas["Nuvens"])[1] == respostas(lidas["Contador de Gotas"])[1] == "E"
    assert respostas(lidas["Fiscal"]) == CERTAS  # outro concurso


def test_codigo_impresso_na_pagina_vale_mais_que_o_nome():
    assert baixadas.caderno("rodapé Caderno de Prova ’E05’, Tipo 002") == ("e05", "2")
    assert baixadas.caderno("Verifique se este caderno contém 60 questões") is None
    versoes = [{"nome": f"{c} - ANALISTA DE NUVENS · Tipo {t}", "mapa": {n: "A" for n in range(1, 61)}} for c in ("E05", "F06") for t in "123"]
    certa = baixadas.escolher_respostas(versoes, "analista_de_nuvens.pdf", "", "Analista de Nuvens", 60, ("f06", "3"))
    assert certa["nome"] == "F06 - ANALISTA DE NUVENS · Tipo 3"


def test_codigo_impresso_aceita_o_cargo_abreviado_do_mesmo_concurso():
    versoes = [{"nome": f"{c} · Tipo 1", "mapa": {n: "A" for n in range(1, 81)}} for c in ("B02 - AN DE CONT EXT - ESP GOTAS", "C03 - AN DE CONT EXT - ESP NUBLADA")]
    escolher = lambda codigo, cargo, quantas=80: baixadas.escolher_do_concurso(versoes, "prova.pdf", "", [cargo], quantas, codigo)  # noqa: E731
    assert escolher(("c03", "1"), "Analista de Controle Externo - Nublado") is versoes[1]
    assert escolher(("c03", "2"), "Analista de Controle Externo - Nublado") is None  # outro tipo
    assert escolher(("c03", "1"), "Analista de Controle Externo - Nublado", 60) is None  # outro tamanho
    assert escolher(("c03", "1"), "Analista de Controle Externo - Trovão") is None  # outra área
    assert escolher(None, "Analista de Controle Externo - Nublado") is None  # sem o código impresso, o nome tem de bater


@pytest.mark.parametrize(
    "linha, sigla",
    [("TRT-19R-A.J-A.Jud.-B02", "TRT 19"), ("TRT-5aR-P1", "TRT 5"), ("TRT-2a Região-Conhecimentos Gerais 1", "TRT 2"),
     ("TRF4R-Conhecimentos Gerais1", "TRF 4"), ("TRE-RN-CG2", "TRE/RN"), ("TRESP-Conhecimentos Gerais3", "TRE/SP")],
)  # fmt: skip
def test_orgao_pelo_alto_das_paginas(linha, sigla):
    assert baixadas.orgao_das_paginas(f"2\n{linha}\nCONHECIMENTOS GERAIS")[0] == sigla


def test_orgao_so_no_alto_da_pagina_e_so_dos_conhecidos():
    assert baixadas.orgao_das_paginas("O TRT-19R-julgou o recurso de reclamação da vila.\nTRT-99R-CG") == baixadas.orgao_das_paginas("") is None


def test_tribunal_regional_pela_capa_e_pela_sigla():
    assert baixadas.orgao_da_sigla("TRT 23ª") == ("TRT 23", "Tribunal Regional do Trabalho da 23ª Região")
    assert baixadas.orgao_da_capa("TRIBUNAL REGIONAL FEDERAL DA 3a REGIÃO Concurso Público")[0] == "TRF 3"
    assert baixadas.orgao_da_capa("TRIBUNAL REGIONAL ELEITORAL DO ESTADO DE SÃO PAULO")[0] == "TRE/SP"


def test_prova_refeita_por_inteligencia_artificial_fica_de_fora(tmp_path):
    aviso = capa("PREFEITURA DE VILA INVENTADA", "Esta prova foi reconstruída por inteligência artificial, por meio de leitura", "e não substitui a oficial.")
    folhas(tmp_path / "baixadas/Fiscal - DPE_SP - FCC - 2013/prova.pdf", aviso + prova_inventada())
    folhas(tmp_path / "baixadas/Fiscal - DPE_SP - FCC - 2013/gabarito.pdf", gabarito_inventado("Fiscal"))
    lida = next(iter(ler_tudo(tmp_path / "baixadas", tmp_path / "fontes").values()))
    aceitas, motivo = bancas.conferir(lida)
    assert aceitas == [] and "não é a prova oficial" in motivo[0]


def test_a_repetida_e_a_nova_e_nao_a_que_ja_entrou(tmp_path):
    pasta = tmp_path / "lidas"
    pasta.mkdir()
    questoes = [{"numero": n, "enunciado": f"A nuvem de número {n * 7} passa pela vila", "alternativas": ["um", "dois"]} for n in range(1, 21)]
    for nome, tem_gabarito in (("nova", True), ("velha", False)):
        (pasta / f"{nome}.json").write_text(json.dumps({"externa": f"fcc:{nome}", "arquivo": nome, "slug": "dpe/sp-2013", "cargo_pagina": "Fiscal",
                                                        "gabarito": {"respostas": {}} if tem_gabarito else None, "questoes": questoes}))  # fmt: skip
    baixadas.marcar_repetidas(pasta, {"fcc:velha"})
    assert json.loads((pasta / "nova.json").read_text())["repete"] == "velha" and not json.loads((pasta / "velha.json").read_text()).get("repete")
    baixadas.marcar_repetidas(pasta)  # sem nada no programa, fica a que tem gabarito
    assert json.loads((pasta / "velha.json").read_text())["repete"] == "nova"


def test_pagina_de_gabaritos_do_site_nao_e_prova(tmp_path):
    folhas(tmp_path / "pagina.pdf", capa("Relação dos gabaritos", "Analista de Nuvens") + [[(43, 60, "sem respostas em texto")]])
    assert baixadas.examinar(tmp_path / "pagina.pdf")["papel"] == "gabarito"


# A resposta marcada na própria prova


def test_parentese_branco_a_mais_marca_a_resposta():
    conteudo = folhas(None, prova_inventada(marcar=True))
    lido = leitor.ler(conteudo)
    marcas = baixadas.respostas_impressas(leitor.abrir(conteudo), lido["questoes"])
    assert "".join(marcas[n] for n in range(1, 26)) == CERTAS
    assert lido["questoes"][0]["alternativas"][0]["texto"] == "1 gotas de chuva azul."


def test_sem_gabarito_vale_a_resposta_marcada_na_prova(tmp_path):
    origem = tmp_path / "baixadas"
    folhas(origem / "Fiscal - DPE_SP - FCC - 2005/prova.pdf", prova_inventada(marcar=True))
    baixadas.preparar(tmp_path / "fontes", lambda m: None, 1, origem=origem)
    lida = json.loads(next(iter(bancas.lidas(tmp_path / "fontes", "fcc"))).read_text())
    assert lida["gabarito"]["tipo"] == "preliminar" and lida["gabarito"]["respostas"]["7"] == CERTAS[6]


# Questões que não saem inteiras


@pytest.mark.parametrize("enunciado", ["__3__\n__4__\nA razão entre as nuvens é", "Observe a reta:\nX Y Z 3 2 1 0 1 2 3\nO valor é",
                                       "Os conjuntos\n{ } { } { }\nsão", "**I** . As nuvens são azuis.", "3 do dinheiro da vila é 4 a mais que o da nuvem", "3 4 da água, a menor perdeu",
                                       "2 . O circuito da nuvem", "Considere o circuito:\n[figura 1]\n5 F μ\nO valor é"])
def test_enunciado_embaralhado(enunciado):
    assert baixadas.enunciado_embaralhado({"enunciado": enunciado})


def test_enunciado_comum_nao_e_embaralhado():
    for e in ("Considere:\nI. As nuvens passam.\nII. A chuva cai.\nEstá correto", "Em 2013, a vila tinha 3 nuvens.\n[figura 1]\nO total é", "10 nuvens passaram pela vila", "Em janeiro de\n2013 a vila",
              "O menino __soltou a pipa__ __amarela no quintal__."):
        assert not baixadas.enunciado_embaralhado({"enunciado": e})


def test_questao_com_fracao_vira_recorte_da_pagina():
    paginas = prova_inventada()
    # A questão 2 ganha uma fração no meio da linha: 3 sobre 4.
    linhas = [l for l in paginas[0] if not (l[1] == 230)]
    linhas += [(43, 230, "2.  A nuvem maior perdeu"), (170, 223, "3"), (170, 237, "4"), (180, 230, "da água que tinha, e sobraram")]
    paginas[0] = linhas
    figuras = []
    lida = baixadas.ler_prova(folhas(None, paginas), lambda png: figuras.append(png) or f"f{len(figuras)}")
    q = next(q for q in lida["questoes"] if q["numero"] == 2)
    assert q.get("recorte") and "[figura 1]" in q["enunciado"] and len(q["alternativas"]) == 5 and figuras
    assert [x["numero"] for x in lida["questoes"]] == list(range(1, 26))
    assert not next(q for q in lida["questoes"] if q["numero"] == 3).get("recorte")


# Texto que vale para questões demais


def _questoes_do_texto(citam, quantas):
    return [{"texto": "1", "enunciado": "Segundo o autor, a nuvem é" if n in citam else "A soma das gotas é", "alternativas": ["um", "dois"]} for n in range(quantas)]


def test_texto_sem_fim_marcado_para_na_ultima_questao_que_o_cita():
    qs = _questoes_do_texto({0, 1, 3, 6}, 30)
    baixadas.soltar_textos(qs)
    assert [bool(q["texto"]) for q in qs] == [True] * 7 + [False] * 23


def test_texto_que_nenhuma_questao_cita_vale_para_as_primeiras():
    qs = _questoes_do_texto(set(), 20)
    baixadas.soltar_textos(qs)
    assert sum(bool(q["texto"]) for q in qs) == baixadas.TEXTO_SEM_CITACAO


def test_texto_que_diz_quais_sao_as_questoes_vale_para_todas():
    qs = _questoes_do_texto(set(), 20)
    baixadas.soltar_textos(qs, {"1"})
    assert all(q["texto"] for q in qs)


def test_texto_de_poucas_questoes_fica_como_esta():
    qs = _questoes_do_texto(set(), 10)
    baixadas.soltar_textos(qs)
    assert all(q["texto"] for q in qs)


# Correções no leitor


def test_ponto_dado_a_todos_vira_anulada():
    assert re.search(r"003 - X", gabarito.sem_para_todos("001 - A\n002 - C\n003 - T\n004 - B"))
    assert gabarito.sem_para_todos("001 - A") == "001 - A"


def test_aviso_com_questoes_de_numeros():
    assert leitor._alcance("Atenção: As questões de números 10 a 15 baseiam-se no texto abaixo.", 10) == list(range(10, 16))


def test_aviso_no_alto_da_pagina_nao_e_cabecalho():
    """"As questões de números 1 a 3 baseiam-se no" no alto de várias páginas é o aviso de vários textos."""
    paginas = []
    for k in range(4):
        n = 1 + 3 * k
        linhas = [(43, 40, f"Atenção: As questões de números {n} a {n + 2} baseiam-se no texto abaixo."),
                  (43, 75, f"A nuvem {'azul verde rosa cinza'.split()[k]} passou devagar pela vila e ninguém reparou nela.")]  # fmt: skip
        for j in range(3):
            y = 130 + 110 * j
            linhas.append((43, y, f"{n + j}.  Segundo o texto, a nuvem que passou pela vila era a de número"))
            linhas += [(60, y + 16 + 14 * i, f"({c}) {n * 5 + j + i} do céu inventado.") for i, c in enumerate("ABCDE")]
        paginas.append(linhas)
    lido = leitor.ler(folhas(None, paginas))
    assert len(lido["textos"]) == 4
    assert [q["texto"] for q in lido["questoes"]] == [0] * 3 + [1] * 3 + [2] * 3 + [3] * 3


def test_cabecalho_com_faixa_de_questoes_igual_continua_cabecalho():
    paginas = prova_inventada()
    for p in paginas:
        p.append((43, 55, "Caderno azul - questões 1 a 25"))
    assert all("Caderno azul" not in i.simples for i in pdf.ler(pymupdf.open(stream=folhas(None, paginas))).itens if not i.figura)


def test_fim_da_alternativa_que_parece_aviso_continua_alternativa():
    paginas = prova_inventada(5)
    y = 560
    paginas[0] = [l for l in paginas[0] if l[1] < y]
    paginas[0] += [(43, y, "5.  A bibliotecária da vila anotou no caderno que a nuvem"), (60, y + 16, "(A) foi citada pelo filósofo que escreveu o primeiro"),
                   (77, y + 28, "texto."), (60, y + 44, "(B) dois."), (60, y + 58, "(C) três."), (60, y + 72, "(D) quatro."), (60, y + 86, "(E) cinco.")]  # fmt: skip
    lido = leitor.ler(folhas(None, paginas))
    assert lido["textos"] == [] and lido["questoes"][4]["alternativas"][0]["texto"].endswith("primeiro texto.")


def test_sinal_que_a_fonte_nao_diz_qual_e_nao_muda_a_altura_da_linha(monkeypatch):
    """O sinal de controle vinha com uma caixa muito alta, e a linha ia parar antes da de cima."""
    pagina = pymupdf.open(stream=folhas(None, [[(43, 100, "primeira linha da nuvem"), (43, 130, "segunda linha da nuvem")]]))[0]
    blocos = pagina.get_text("dict")

    def com_sinal(modo, **outros):
        for b in blocos["blocks"]:
            for l in b["lines"]:
                if l["spans"][0]["text"].startswith("segunda"):
                    s = l["spans"][0]
                    l["spans"] = [{**s, "text": "\x02", "bbox": (38, 20, 43, 134)}, s]
                    l["bbox"] = (38, 20, l["bbox"][2], 134)
        return blocos

    class Folha:
        def __getattr__(self, nome):
            return com_sinal if nome == "get_text" else getattr(pagina, nome)

    primeira, segunda = pdf._linhas_da_pagina(Folha(), 0, [], [])
    alturas = [getattr(l, "y0", None) or l.caixa.y0 for l in (primeira, segunda)]
    assert alturas[0] < alturas[1] and alturas[1] > 100


# Hífen de quebra de linha


def _vezes(**palavras):
    return lambda pedidas: {p: palavras.get(p, 0) for p in pedidas}


def test_hifen_de_quebra_some_e_o_da_palavra_fica():
    vezes = _vezes(publica=900, enquanto=500, sextafeira=0)
    assert hifens.juntar(["a pú-blica enquan- to a sexta-feira refere-se"], vezes) == ["a pública enquanto a sexta-feira refere-se"]


def test_palavra_partida_dentro_do_sublinhado():
    assert hifens.juntar(["puxa __a pipa ama-__ __rela__ no quintal"], _vezes(amarela=900)) == ["puxa __a pipa amarela__ no quintal"]


def test_hifen_solto_de_pre_e_pos_fica_como_esta():
    assert hifens.juntar(["pré- e pós-operatório"], _vezes(pree=900)) == ["pré- e pós-operatório"]


def test_traco_depois_do_numero_do_item_fica_como_esta():
    assert hifens.juntar(["I- a nuvem. II- os ventos. III- as chuvas."], _vezes(iios=900)) == ["I- a nuvem. II- os ventos. III- as chuvas."]
    assert hifens.juntar(["I-v; II-f; III-v."], _vezes(iv=900, iif=900)) == ["I-v; II-f; III-v."]  # o item I é verdadeiro


def test_hifen_com_espaco_so_perde_o_espaco_quando_a_palavra_tem_hifen():
    textos = ["refere- se à quinta- feira", "Vilar- terra das nuvens"]
    assert hifens.juntar(textos, _vezes()) == ["refere-se à quinta-feira", "Vilar- terra das nuvens"]
    assert hifens.juntar(textos, _vezes(quin=9)) == ["refere-se à quinta-feira", "Vilar- terra das nuvens"]


def test_palavra_que_o_banco_nao_conhece_fica_com_o_hifen():
    assert hifens.juntar(["o gluma-tral"], _vezes()) == ["o gluma-tral"]
