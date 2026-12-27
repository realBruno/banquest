"""Importação: critérios 4, 5 e 7 a 13 de importar.md, e o critério 2 de decisoes.md."""

import io
import json
import os
import subprocess
import sys
import textwrap

import openpyxl
import pytest

from programa.regras import (arquivos, arvore, banco, cadernos, gabarito, importacao, planilha, provas, questoes,
                             resolucao, respostas)
from programa.regras.erros import ErroDeUso
from testes import fabrica

# Preparação


def rascunho(con, quantas=40, dados=None, mesma=None, lista=None):
    """Importação já na conferência, como se uma planilha tivesse sido lida."""
    imp = importacao.criar(con, "digitacao", dados or fabrica.dados(), mesma)
    for ordem, q in enumerate(lista or [fabrica.questao(n) for n in range(1, quantas + 1)], 1):
        con.execute(
            "INSERT INTO importacao_questao (importacao, ordem, dados) VALUES (?, ?, ?)", (imp, ordem, json.dumps(q))
        )
    return imp


def texto_do_gabarito(quantas, fora=(), trocas=None):
    trocas = trocas or {}
    return "\n".join(f"{n} {trocas.get(n, 'ABCDE'[n % 5])}" for n in range(1, quantas + 1) if n not in fora)


def arquivo_xlsx(linhas, titulos=None):
    livro = openpyxl.Workbook()
    livro.active.title = "Questões"
    livro.active.append(titulos or [t for _, t, _ in planilha.COLUNAS])
    for linha in linhas:
        livro.active.append(linha)
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def linha(n, **mudancas):
    q = fabrica.questao(n)
    campos = {
        "numero": n, "parte": "Gerais", "tipo": "Múltipla escolha", "enunciado": q["enunciado"], "resposta": q["resposta"],
        **{f"alternativa_{letra}": a["texto"] for letra, a in zip("ABCDE", q["alternativas"])}, **mudancas,
    }  # fmt: skip
    return [campos.get(nome) for nome, _, _ in planilha.COLUNAS]


def item(con, imp, numero):
    return next(i for i in importacao.abrir(con, imp)["questoes"] if i["numero"] == numero)


# Gabarito


@pytest.mark.parametrize(
    "texto",
    ["1 A 2 B 3 C", "1-A\n2-b\n3-C", "1) A; 2) B; 3) C", "01. A | 02. B | 03. C", "ABC", "a b c", "1 2 3\nA B C",
     "Gabarito preliminar\nQuestão 1: A\nQuestão 2: B\nQuestão 3: C"],
)  # fmt: skip
def test_formas_de_gabarito(texto):
    itens = [(10, 1, "multipla"), (20, 2, "multipla"), (30, 3, "multipla")]
    cruzado = gabarito.cruzar(texto, itens)
    assert cruzado["ligadas"] == {10: "A", 20: "B", 30: "C"}
    assert not cruzado["faltam"] and not cruzado["sobram"]


def test_gabarito_com_anuladas_e_certo_errado():
    itens = [(n, n, "certo_errado") for n in range(1, 6)]
    cruzado = gabarito.cruzar("1 Certo 2 ERRADO 3 anulada 4 X 5 *", itens)
    assert cruzado["ligadas"] == {1: "C", 2: "E", 3: "X", 4: "X", 5: "X"}


def test_gabarito_com_duas_versoes_nao_escolhe_por_conta_propria():
    cruzado = gabarito.cruzar("1 A 2 B\n1 C 2 B", [(1, 1, "multipla"), (2, 2, "multipla")])
    assert cruzado["conflitos"] == [1] and cruzado["ligadas"] == {2: "B"}


def test_numero_repetido_na_prova_nao_recebe_resposta():
    cruzado = gabarito.cruzar("1 A 2 B", [(1, 1, "multipla"), (2, 1, "multipla"), (3, 2, "multipla")])
    assert cruzado["repetidos"] == [1] and cruzado["ligadas"] == {3: "B"}


@pytest.mark.criterio("importar.md", 4)
def test_gabarito_com_39_de_40_aponta_o_que_falta(con):
    imp = rascunho(con, lista=[fabrica.questao(n, resposta=None) for n in range(1, 41)])
    texto = texto_do_gabarito(40, fora=[17])
    comparado = importacao.comparar_gabarito(con, imp, texto)
    assert (comparado["lidas"], comparado["questoes"], comparado["faltam"]) == (39, 40, [17])
    assert item(con, imp, 1)["resposta"] is None, "comparar não grava"
    importacao.aplicar_gabarito(con, imp, texto, "preliminar")
    sem = [i["numero"] for i in importacao.abrir(con, imp)["questoes"] if i["resposta"] is None]
    assert sem == [17]


@pytest.mark.criterio("importar.md", 4)
def test_gabarito_com_39_de_40_na_tela(tela, no_ar):
    with no_ar.banco() as con:
        imp = rascunho(con, lista=[fabrica.questao(n, resposta=None) for n in range(1, 41)])
    tela.ir(f"importar/{imp}")
    tela.get_by_role("button", name="Gabarito").click()
    tela.get_by_label("Cole ou digite o gabarito").fill(texto_do_gabarito(40, fora=[17]))
    tela.get_by_text("Falta a resposta da questão 17.").wait_for()
    tela.get_by_text("39 respostas lidas para 40 questões.").wait_for()
    tela.get_by_role("button", name="Aplicar gabarito").click()
    tela.get_by_text("Gabarito aplicado a 39 questões").wait_for()
    with no_ar.banco() as con:
        assert item(con, imp, 17)["resposta"] is None and item(con, imp, 18)["resposta"] == "D"


def test_so_letras_com_falta_avisa_do_deslocamento(tela, no_ar):
    with no_ar.banco() as con:
        imp = rascunho(con, 5)
    tela.ir(f"importar/{imp}")
    tela.get_by_role("button", name="Gabarito").click()
    tela.get_by_label("Cole ou digite o gabarito").fill("ABCD")
    tela.get_by_text("todas as seguintes ficam deslocadas").wait_for()


@pytest.mark.criterio("importar.md", 5)
def test_anulada_no_gabarito_nao_aceita_resposta_nem_conta(con):
    imp = rascunho(con, 3)
    importacao.aplicar_gabarito(con, imp, "1 A 2 anulada 3 C", "definitivo")
    feito = importacao.gravar(con, imp)
    um, dois, tres = feito["codigos"]
    assert questoes.carregar(con, dois)["situacao"] == "anulada"
    with pytest.raises(ErroDeUso, match="anulada"):
        respostas.registrar(con, dois, "A")
    respostas.registrar(con, um, "A")
    respostas.registrar(con, tres, "A")
    contas = respostas.totais(con)
    assert (contas["certa"], contas["errada"], contas["anulada"]) == (1, 1, 0)
    # No caderno da prova, a anulada fica fora do percentual: 1 acerto em 2.
    (caderno,) = cadernos.criar(con, "Da prova", [{"tipo": "prova", "prova": feito["prova"]}])
    with pytest.raises(ErroDeUso, match="anulada"):
        resolucao.responder(con, dois, "A", caderno=caderno)
    resolucao.responder(con, um, "A", caderno=caderno)
    resolucao.responder(con, tres, "A", caderno=caderno)
    e = resolucao.estatisticas(con, caderno)
    assert (e["percentual"], e["placar"]["anuladas"], e["placar"]["base_todas"]) == (50, 1, 2)


@pytest.mark.criterio("importar.md", 12)
def test_gabarito_definitivo_que_muda_duas(con):
    imp = rascunho(con, 10)
    prova = importacao.gravar(con, imp)["prova"]
    codigos = [q["codigo"] for q in provas.pagina(con, prova)["questoes"]]
    for codigo in codigos[:4]:
        respostas.registrar(con, codigo, "A")
        respostas.registrar(con, codigo, "B")
    # A questão 2 vale C e passa a A; a 3 vale D e passa a B.
    novo = texto_do_gabarito(10, trocas={2: "A", 3: "B"})
    previa = gabarito.comparar(con, prova, novo)
    assert provas.obter(con, prova)["gabarito"] == "preliminar"
    aplicado = gabarito.aplicar(con, prova, novo, "definitivo")
    for r in (previa, aplicado):
        assert [(m["numero"], m["antes"], m["depois"], m["respostas_alteradas"]) for m in r["mudancas"]] == [
            (2, "C", "A", 1), (3, "D", "B", 1),
        ]  # fmt: skip
        assert r["respostas_alteradas"] == 2
    assert provas.obter(con, prova)["gabarito"] == "definitivo"
    feitas = con.execute("SELECT alternativa, resultado FROM resposta WHERE questao = ?", (codigos[1],)).fetchall()
    assert [tuple(r) for r in feitas] == [("A", "certa"), ("B", "errada")]


@pytest.mark.criterio("importar.md", 12)
def test_gabarito_definitivo_na_tela(tela, no_ar):
    with no_ar.banco() as con:
        prova, codigos = fabrica.prova(con, 10)
        con.execute("UPDATE prova SET gabarito = 'preliminar'")
        for codigo in codigos[:4]:
            respostas.registrar(con, codigo, "A")
    tela.ir(f"provas/{prova}")
    tela.get_by_role("button", name="Gabarito").click()
    tela.get_by_label("Cole ou digite o gabarito").fill(texto_do_gabarito(10, trocas={2: "A", 3: "B"}))
    tela.get_by_text("2 questões mudam, e 1 resposta antiga muda de resultado").wait_for()
    tela.get_by_role("button", name="Aplicar gabarito").click()
    tela.get_by_role("heading", name="Gabarito aplicado").wait_for()
    texto = tela.get_by_role("dialog").inner_text()
    assert "Questão 2: C → A, 1 resposta antiga" in texto and "Questão 3: D → B" in texto


def test_anular_depois_guarda_a_resposta_no_historico_e_tira_dos_totais(con):
    prova, (codigo, _) = fabrica.prova(con, 2)
    respostas.registrar(con, codigo, "B")
    assert respostas.totais(con)["certa"] == 1
    gabarito.aplicar(con, prova, "1 X", "definitivo")
    assert respostas.totais(con) == {"certa": 0, "errada": 0, "anulada": 1, "sem_gabarito": 0, "feita": 0}
    gabarito.aplicar(con, prova, "1 B", "definitivo")
    assert respostas.totais(con)["certa"] == 1


# Edição de questão gravada


@pytest.mark.criterio("decisoes.md", 2)
def test_corrigir_gabarito_muda_a_resposta_antiga(con):
    _, (codigo,) = fabrica.prova(con, lista=[fabrica.questao(1, resposta="A")])
    respostas.registrar(con, codigo, "B")
    q = questoes.carregar(con, codigo)
    feito = questoes.alterar(con, codigo, {**q, "resposta": "B"})
    assert feito["respostas_alteradas"] == 1
    assert respostas.totais(con)["certa"] == 1
    assert con.execute("SELECT alternativa FROM resposta").fetchone()[0] == "B", "a resposta dada não é editada"


@pytest.mark.criterio("decisoes.md", 2)
def test_corrigir_gabarito_na_tela_informa_uma_mudanca(tela, no_ar):
    with no_ar.banco() as con:
        prova, (codigo,) = fabrica.prova(con, lista=[fabrica.questao(1, resposta="A")])
        respostas.registrar(con, codigo, "B")
    tela.ir(f"questao/{codigo}?prova={prova}")
    tela.get_by_role("radio", name="B é a resposta certa").check()
    tela.keyboard.press("Control+Enter")
    tela.get_by_text("1 resposta antiga mudou de resultado").wait_for()


def test_corrigir_o_texto_associado_vale_para_todas(con):
    imp = rascunho(con, 6)
    importacao.ligar_texto(con, imp, None, "Texto com ero.", [], 1, 5)
    feito = importacao.gravar(con, imp)
    primeira = questoes.carregar(con, feito["codigos"][0])
    assert primeira["texto"]["questoes"] == 5
    primeira["texto"]["conteudo"] = "Texto sem erro."
    questoes.alterar(con, feito["codigos"][0], {**primeira, "prova": feito["prova"], "numero": 1})
    lidos = [(questoes.carregar(con, c)["texto"] or {}).get("conteudo") for c in feito["codigos"]]
    assert lidos == ["Texto sem erro."] * 5 + [None]


def test_tipo_nao_muda_com_respostas_no_historico(con):
    _, (codigo,) = fabrica.prova(con, 1)
    respostas.registrar(con, codigo, "A")
    with pytest.raises(ErroDeUso, match="tipo não pode mudar"):
        questoes.alterar(con, codigo, {**questoes.carregar(con, codigo), "tipo": "certo_errado", "resposta": "C"})


def test_sair_da_edicao_sem_salvar_pergunta(tela, no_ar):
    with no_ar.banco() as con:
        prova, (codigo,) = fabrica.prova(con, 1)
    tela.ir(f"questao/{codigo}?prova={prova}")
    tela.get_by_label("Enunciado", exact=True).fill("Enunciado corrigido?")
    tela.get_by_role("link", name="Lixeira").click()
    tela.get_by_role("dialog").get_by_role("button", name="Salvar", exact=True).click()
    tela.get_by_role("heading", name="Lixeira", exact=True).wait_for()
    with no_ar.banco() as con:
        assert questoes.carregar(con, codigo)["enunciado"] == "Enunciado corrigido?"


# Planilha


@pytest.mark.criterio("importar.md", 13)
def test_planilha_com_erro_em_uma_linha(con, pasta):
    """São 10 linhas de questões, a partir da linha 2. A linha 4 da planilha tem um erro."""
    linhas = [linha(n) for n in range(1, 11)]
    linhas[2] = linha(3, resposta="K")
    imp = importacao.criar(con, "planilha", fabrica.dados())
    importacao.ler_planilha(con, pasta, imp, arquivo_xlsx(linhas), "prova.xlsx")
    aberta = importacao.abrir(con, imp)
    assert [q["numero"] for q in aberta["questoes"]] == [1, 2, 4, 5, 6, 7, 8, 9, 10]
    assert [e["linha"] for e in aberta["erros"]] == [4] and "K" in aberta["erros"][0]["motivo"]
    assert aberta["faltando"] == [3]


@pytest.mark.criterio("importar.md", 13)
def test_planilha_com_erro_na_tela(tela, no_ar, tmp_path):
    linhas = [linha(n) for n in range(1, 11)]
    linhas[2] = linha(3, tipo="Palavra cruzada")
    (tmp_path / "prova.xlsx").write_bytes(arquivo_xlsx(linhas))
    preencher_dados(tela, "planilha")
    tela.get_by_label("Escolha a planilha").set_input_files(tmp_path / "prova.xlsx")
    tela.get_by_role("button", name="Ler a planilha").click()
    tela.get_by_text("Linha 4:").wait_for()
    assert "Palavra cruzada" in tela.locator(".erros-da-planilha").inner_text()
    assert tela.locator(".questao-lida").count() == 9


def test_o_modelo_baixado_pode_ser_preenchido_e_lido(tela, tmp_path):
    tela.ir("importar")
    with tela.expect_download() as baixado:
        tela.get_by_role("link", name="Baixar planilha-modelo").click()
    baixado.value.save_as(tmp_path / "modelo.xlsx")
    livro = openpyxl.load_workbook(tmp_path / "modelo.xlsx")
    assert livro.sheetnames == ["Questões", "Exemplo", "Instruções"]
    with pytest.raises(ErroDeUso, match="sem questões"):
        planilha.ler((tmp_path / "modelo.xlsx").read_bytes(), "modelo.xlsx")
    # As linhas do exemplo, copiadas para a aba de questões, são todas aceitas.
    for valores in livro["Exemplo"].iter_rows(min_row=2, values_only=True):
        livro["Questões"].append(valores)
    livro.save(tmp_path / "cheio.xlsx")
    lidas, erros = planilha.ler((tmp_path / "cheio.xlsx").read_bytes(), "cheio.xlsx")
    assert [q["tipo"] for q in lidas] == ["multipla", "certo_errado", "discursiva"] and erros == []


@pytest.mark.parametrize("separador,codificacao", [(";", "utf-8-sig"), (",", "utf-8"), (";", "cp1252"), ("\t", "utf-8")])
def test_planilha_csv(separador, codificacao):
    texto = separador.join(["Número", "Enunciado", "Alternativa A", "Alternativa B", "Resposta"]) + "\r\n"
    texto += separador.join(["1", '"Qual é a opção,\ncom vírgula e ponto; e vírgula?"', "Não", "Sim", "b"]) + "\r\n"
    lidas, erros = planilha.ler(texto.encode(codificacao), "prova.csv")
    assert erros == [] and lidas[0]["resposta"] == "B" and lidas[0]["tipo"] == "multipla"
    assert lidas[0]["enunciado"] == "Qual é a opção,\ncom vírgula e ponto; e vírgula?"


@pytest.mark.parametrize(
    "conteudo,nome,motivo",
    [(b"PK\x03\x04 cortado", "a.xlsx", "danificado"), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 99, "a.xlsx", "senha"),
     (b"qualquer", "a.pdf", "não é uma planilha"), (b"Coluna;Outra\n1;2", "a.csv", "Enunciado")],
)  # fmt: skip
def test_planilha_danificada_mantem_os_dados_da_prova(con, pasta, conteudo, nome, motivo):
    imp = importacao.criar(con, "planilha", fabrica.dados())
    with pytest.raises(ErroDeUso, match=motivo):
        importacao.ler_planilha(con, pasta, imp, conteudo, nome)
    aberta = importacao.abrir(con, imp)
    assert aberta["dados"]["orgao"] == fabrica.DADOS["orgao"] and not aberta["lida"]


def test_linhas_com_o_mesmo_texto_dividem_um_registro(con, pasta):
    linhas = [linha(1, texto="Um texto\ncomum."), linha(2, texto="Um texto comum. "), linha(3, texto="Outro."), linha(4)]
    imp = importacao.criar(con, "planilha", fabrica.dados())
    importacao.ler_planilha(con, pasta, imp, arquivo_xlsx(linhas), "p.xlsx")
    aberta = importacao.abrir(con, imp)
    usados = [q["texto"] for q in aberta["questoes"]]
    assert len(aberta["textos"]) == 2 and usados[0] == usados[1] != usados[2] and usados[3] is None


def test_materia_nova_aparece_no_resumo_e_so_nasce_na_gravacao(con, pasta):
    arvore.colar(con, "Direito")
    linhas = [linha(1, materia="direito", assunto="Atos > Anulação"), linha(2, materia="Direito", assunto="Atos"), linha(3, materia="Música")]
    imp = importacao.criar(con, "planilha", fabrica.dados())
    importacao.ler_planilha(con, pasta, imp, arquivo_xlsx(linhas), "p.xlsx")
    assert importacao.resumo(con, imp)["nos_novos"] == ["direito › Atos", "direito › Atos › Anulação", "Música"]
    assert len(arvore.ler(con)) == 1
    feito = importacao.gravar(con, imp)
    caminhos = [arvore.caminho(con, questoes.carregar(con, c)["no"]) for c in feito["codigos"]]
    assert caminhos == [["Direito", "Atos", "Anulação"], ["Direito", "Atos"], ["Música"]]


def test_arquivo_original_fica_com_a_prova(tela, no_ar, tmp_path):
    conteudo = arquivo_xlsx([linha(1), linha(2)])
    with no_ar.banco() as con:
        imp = importacao.criar(con, "planilha", fabrica.dados())
        importacao.ler_planilha(con, no_ar.pasta, imp, conteudo, "Prova de março.xlsx")
        prova = importacao.gravar(con, imp)["prova"]
    tela.ir(f"provas/{prova}")
    with tela.expect_download() as baixado:
        tela.get_by_role("link", name="Prova de março.xlsx").click()
    baixado.value.save_as(tmp_path / "original")
    assert (tmp_path / "original").read_bytes() == conteudo


# Situação das questões


def situacoes(con, imp):
    aberta = importacao.abrir(con, imp)
    return [aberta["situacoes"][q["id"]]["situacao"] for q in aberta["questoes"]]


def motivos(con, imp, posicao):
    aberta = importacao.abrir(con, imp)
    return " ".join(aberta["situacoes"][aberta["questoes"][posicao]["id"]]["motivos"])


def test_situacoes_da_conferencia(con):
    q = fabrica.questao
    lista = [
        q(1), q(2, enunciado=""), q(3, alternativas=[{"texto": "só uma"}]), q(4), q(4), q(6),
        q(7, alternativas=[{"texto": c} for c in "abcd"], resposta="E"), q(8, enunciado="Veja: [figura 1]"),
        q(9, tipo="certo_errado"), q(10, tipo="discursiva"),
    ]  # fmt: skip
    imp = rascunho(con, lista=lista)
    assert situacoes(con, imp) == [
        "pronta", "incompleta", "incompleta", "duvida", "duvida", "duvida", "duvida", "duvida", "pronta", "pronta",
    ]  # fmt: skip
    assert "repetido" in motivos(con, imp, 3) and "Fora de sequência" in motivos(con, imp, 5)
    assert "a maioria tem 5" in motivos(con, imp, 6) and "não há essa alternativa" in motivos(con, imp, 6)
    assert "figura 1" in motivos(con, imp, 7)
    assert importacao.abrir(con, imp)["faltando"] == [5]


def test_confirmar_tira_a_duvida_mas_nao_o_que_falta(con):
    imp = rascunho(con, lista=[fabrica.questao(1), fabrica.questao(3), fabrica.questao(4, enunciado="")])
    _, duvida, vazia = importacao.abrir(con, imp)["questoes"]
    importacao.guardar_questao(con, imp, duvida["id"], None, confirmada=True)
    assert situacoes(con, imp)[1] == "pronta"
    with pytest.raises(ErroDeUso, match="enunciado"):
        importacao.guardar_questao(con, imp, vazia["id"], None, confirmada=True)


def test_numeracao_que_recomeca_em_outra_parte(con):
    lista = [fabrica.questao(n, parte="Gerais") for n in (1, 2)] + [fabrica.questao(n, parte="Específicos") for n in (3, 4)]
    imp = rascunho(con, lista=lista)
    assert situacoes(con, imp) == ["pronta"] * 4


def test_juntar_e_desfazer(con):
    inteira = fabrica.questao(1)
    comeco = {**inteira, "enunciado": "Começo", "alternativas": [], "resposta": None}
    fim = {**inteira, "numero": 2, "enunciado": "e fim."}
    imp = rascunho(con, lista=[comeco, fim, fabrica.questao(3)])
    antes = importacao.abrir(con, imp)["questoes"]
    junta = importacao.juntar(con, imp, antes[1]["id"])
    assert [q["numero"] for q in junta["questoes"]] == [1, 3]
    assert junta["questoes"][0]["enunciado"] == "Começo\ne fim." and len(junta["questoes"][0]["alternativas"]) == 5
    assert importacao.desfazer(con, imp)["questoes"] == antes


def test_dividir_no_meio_de_uma_alternativa(con):
    """Duas questões coladas: a segunda começa dentro da alternativa B da primeira."""
    q = fabrica.questao(1, alternativas=[{"texto": "um"}, {"texto": "dois\nQual é a outra cor?"}, {"texto": "azul"}, {"texto": "verde"}], resposta="B")
    imp = rascunho(con, lista=[q, fabrica.questao(3)])
    primeiro = importacao.abrir(con, imp)["questoes"][0]
    textos = [t for _, t in importacao.linhas_para_dividir(primeiro)]
    feita = importacao.dividir(con, imp, primeiro["id"], textos.index("Qual é a outra cor?"))
    a, b, c = feita["questoes"]
    assert [x["texto"] for x in a["alternativas"]] == ["um", "dois"] and a["resposta"] == "B"
    assert (b["numero"], b["enunciado"]) == (2, "Qual é a outra cor?")
    assert [x["texto"] for x in b["alternativas"]] == ["azul", "verde"]
    assert c["numero"] == 3


def test_incluir_entra_no_lugar_do_numero(con):
    imp = rascunho(con, lista=[fabrica.questao(1), fabrica.questao(2), fabrica.questao(4)])
    assert [q["numero"] for q in importacao.incluir(con, imp, 3)["questoes"]] == [1, 2, 3, 4]
    assert [q["numero"] for q in importacao.incluir(con, imp)["questoes"]] == [1, 2, 3, 4, 5]


def test_texto_por_intervalo(con):
    imp = rascunho(con, 8)
    r = importacao.ligar_texto(con, imp, None, "Texto comum", [], 1, 5)
    assert [bool(q["texto"]) for q in r["questoes"]] == [True] * 5 + [False] * 3
    r = importacao.ligar_texto(con, imp, r["texto"], "Texto comum", [], 2, 3)
    assert [q["numero"] for q in r["questoes"] if q["texto"]] == [2, 3] and len(r["textos"]) == 1


# Gravação


@pytest.mark.criterio("importar.md", 7)
def test_incompleta_impede_gravar(con):
    imp = rascunho(con, lista=[fabrica.questao(1), fabrica.questao(2, enunciado="")])
    assert [i["numero"] for i in importacao.resumo(con, imp)["incompletas"]] == [2]
    with pytest.raises(ErroDeUso, match="incompleta"):
        importacao.gravar(con, imp)
    ruim = item(con, imp, 2)
    importacao.guardar_questao(con, imp, ruim["id"], None, descartada=True)
    assert importacao.gravar(con, imp)["criadas"] == 1


@pytest.mark.criterio("importar.md", 7)
def test_incompleta_desabilita_e_leva_ate_ela(tela, no_ar):
    with no_ar.banco() as con:
        imp = rascunho(con, lista=[fabrica.questao(n, **({"enunciado": ""} if n == 7 else {})) for n in range(1, 11)])
    tela.ir(f"importar/{imp}/resumo")
    assert tela.get_by_role("button", name="Gravar 10 questões").is_disabled()
    tela.get_by_role("link", name="Ir para a questão 7").click()
    tela.get_by_role("heading", name="Questão 7", exact=True).wait_for()
    assert tela.evaluate("document.activeElement.tagName") == "TEXTAREA"


@pytest.mark.criterio("importar.md", 8)
def test_rascunho_continua_com_12_confirmadas(tela, no_ar):
    """Confirma 12 pela tela, encerra à força e reabre com os mesmos dados."""
    with no_ar.banco() as con:
        imp = rascunho(con)
    tela.ir(f"importar/{imp}")
    for feitas in range(1, 13):
        tela.keyboard.press("Control+Enter")
        tela.locator("#progresso", has_text=f"{feitas} de 40").wait_for()
    codigo = textwrap.dedent(f"""
        import sys, json
        from programa.regras import banco, importacao
        con = banco.abrir({str(no_ar.pasta)!r})
        print(json.dumps([con.execute("SELECT count(*) FROM importacao_questao WHERE confirmada = 1").fetchone()[0],
                          importacao.listar(con)[0]["confirmadas"]]))
    """)
    assert json.loads(subprocess.check_output([sys.executable, "-c", codigo], cwd=os.getcwd())) == [12, 12]
    tela.goto("about:blank")
    tela.ir("importar")
    assert "12 de 40 questões confirmadas" in tela.locator("main").inner_text()
    tela.get_by_role("link", name="Continuar").click()
    tela.get_by_text("12 de 40 questões confirmadas").wait_for()


def preencher_dados(tela, caminho, **mudancas):
    tela.ir(f"importar?caminho={caminho}")
    d = fabrica.dados(**mudancas)
    for rotulo, campo in (("Nome da prova", "nome"), ("Órgão", "orgao"), ("Cargo", "cargo"), ("Banca", "banca"), ("Ano", "ano")):
        tela.get_by_label(rotulo, exact=True).fill(str(d[campo]))
    tela.get_by_role("button", name="Continuar").click()


@pytest.mark.criterio("importar.md", 9)
def test_mesma_prova_avisa_antes_da_leitura(tela, no_ar):
    with no_ar.banco() as con:
        prova, _ = fabrica.prova(con, 3)
    preencher_dados(tela, "planilha", orgao="prefeitura de vila  inventada")
    caixa = tela.get_by_role("dialog")
    caixa.get_by_role("heading", name="Você já tem esta prova").wait_for()
    assert tela.get_by_label("Escolha a planilha").count() == 0, "o aviso vem antes da leitura"
    assert caixa.get_by_role("button").all_inner_texts() == [
        "Cancelar", "Seguir como outra", "Completar o que falta", "Abrir a que existe",
    ]  # fmt: skip
    caixa.get_by_role("button", name="Abrir a que existe").click()
    tela.get_by_role("heading", name=fabrica.DADOS["nome"]).wait_for()
    assert tela.url.endswith(f"#/provas/{prova}")


def test_completar_o_que_falta_na_prova(con, pasta):
    prova, _ = fabrica.prova(con, lista=[fabrica.questao(n) for n in (1, 2, 5)])
    imp = importacao.criar(con, "planilha", {}, prova)
    importacao.ler_planilha(con, pasta, imp, arquivo_xlsx([linha(n, parte=None) for n in range(1, 7)]), "p.xlsx")
    aberta = importacao.abrir(con, imp)
    assert [q["numero"] for q in aberta["questoes"] if not q["descartada"]] == [3, 4, 6]
    assert situacoes(con, imp) == ["descartada", "descartada", "pronta", "pronta", "descartada", "pronta"]
    assert importacao.gravar(con, imp)["prova"] == prova
    assert [q["numero"] for q in provas.pagina(con, prova)["questoes"]] == [1, 2, 3, 4, 5, 6]


@pytest.mark.criterio("importar.md", 10)
def test_reaproveitar_mantem_uma_questao_so(con):
    primeira, codigos = fabrica.prova(con, 5)
    respostas.registrar(con, codigos[1], "C")
    materia, _ = arvore.criar(con, "Cores")
    con.execute("UPDATE questao SET no = ? WHERE codigo = ?", (materia, codigos[1]))
    igual = fabrica.questao(2)
    igual["numero"] = 8
    igual["enunciado"] = igual["enunciado"].upper().replace(" ", "  ")
    imp = rascunho(con, lista=[igual, fabrica.questao(9)], dados=fabrica.dados(nome="Outra prova"))
    (achada,) = importacao.procurar_repetidas(con, imp)
    assert achada["codigo"] == codigos[1] and achada["diferencas"] == [] and achada["decisao"] == "usar"
    feito = importacao.gravar(con, imp)
    assert (feito["criadas"], feito["reaproveitadas"]) == (1, 1)
    q = questoes.carregar(con, codigos[1])
    assert [(p["prova"], p["numero"]) for p in q["provas"]] == [(primeira, 2), (feito["prova"], 8)]
    assert q["respostas"] == 1 and q["no"] == materia
    assert con.execute("SELECT count(*) FROM questao").fetchone()[0] == 6


@pytest.mark.criterio("importar.md", 10)
def test_reaproveitar_pela_tela(tela, no_ar):
    with no_ar.banco() as con:
        fabrica.prova(con, 5)
        imp = rascunho(con, 5, dados=fabrica.dados(nome="Outra prova"))
    tela.ir(f"importar/{imp}/resumo")
    assert tela.get_by_role("radio", name="Usar a que já existe").first.is_checked()
    tela.get_by_role("radio", name="Gravar como outra questão").first.check()
    tela.locator("dt", has_text="Reaproveitadas").locator("xpath=following-sibling::dd", has_text="4").wait_for()
    tela.get_by_role("button", name="Gravar 5 questões").click()
    tela.get_by_text("1 nova e 4 reaproveitadas.").wait_for()
    with no_ar.banco() as con:
        assert con.execute("SELECT count(*) FROM questao").fetchone()[0] == 6


def test_resposta_diferente_nunca_e_juntada_sem_decisao(con):
    _, (codigo,) = fabrica.prova(con, lista=[fabrica.questao(1, resposta="A")])
    respostas.registrar(con, codigo, "B")
    nova = lambda nome: rascunho(con, lista=[fabrica.questao(1, resposta="B")], dados=fabrica.dados(nome=nome))  # noqa: E731
    imp = nova("Segunda")
    (achada,) = importacao.procurar_repetidas(con, imp)
    assert achada["diferencas"] == ["resposta"] and achada["decisao"] == "separada"
    assert importacao.gravar(con, imp)["reaproveitadas"] == 0
    # Agora o usuário decide juntar e ficar com a resposta nova.
    imp = nova("Terceira")
    i = importacao.abrir(con, imp)["questoes"][0]
    con.execute("DELETE FROM questao WHERE codigo <> ?", (codigo,))
    importacao.decidir_repetida(con, imp, i["id"], codigo, "usar_resposta_nova")
    feito = importacao.gravar(con, imp)
    assert feito["reaproveitadas"] == 1 and feito["respostas_alteradas"] == 1
    assert questoes.carregar(con, codigo)["resposta"] == "B"


def test_texto_associado_diferente_tambem_separa(con):
    fabrica.prova(con, lista=[fabrica.questao(1)])
    imp = rascunho(con, 1, dados=fabrica.dados(nome="Outra"))
    importacao.ligar_texto(con, imp, None, "Outro texto", [], 1, 1)
    (achada,) = importacao.procurar_repetidas(con, imp)
    assert achada["diferencas"] == ["texto"] and achada["decisao"] == "separada"


@pytest.mark.criterio("importar.md", 11)
def test_falha_no_meio_nao_deixa_prova(con, monkeypatch):
    imp = rascunho(con)
    antes = importacao.abrir(con, imp)
    criar, vezes = questoes.criar, []

    def falhar_na_vigesima(*a, **k):
        vezes.append(1)
        if len(vezes) == 20:
            raise OSError("disco cheio")
        return criar(*a, **k)

    monkeypatch.setattr(questoes, "criar", falhar_na_vigesima)
    with pytest.raises(OSError):
        importacao.gravar(con, imp)
    for tabela in ("prova", "questao", "questao_prova", "alternativa"):
        assert con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0] == 0, tabela
    assert importacao.abrir(con, imp) == antes


@pytest.mark.criterio("importar.md", 11)
def test_queda_do_programa_no_meio_da_gravacao(con, pasta):
    """Encerra o processo de verdade, no meio da gravação, e reabre os dados."""
    imp = rascunho(con)
    antes = importacao.abrir(con, imp)
    codigo = textwrap.dedent(f"""
        import os
        from programa.regras import banco, importacao, questoes
        criar, vezes = questoes.criar, []
        def cair(*a, **k):
            vezes.append(1)
            if len(vezes) == 20:
                os._exit(9)
            return criar(*a, **k)
        questoes.criar = cair
        importacao.gravar(banco.abrir({str(pasta)!r}), {imp})
    """)
    assert subprocess.run([sys.executable, "-c", codigo]).returncode == 9
    reaberta = banco.abrir(banco.preparar(pasta))
    assert reaberta.execute("SELECT count(*) FROM prova").fetchone()[0] == 0
    assert importacao.abrir(reaberta, imp) == antes


def test_gravar_de_ponta_a_ponta_guarda_tudo(con, pasta):
    imagem = arquivos.guardar_imagem(pasta, fabrica.imagem_png())
    lista = [
        fabrica.questao(1, parte="Gerais", enunciado="Com **negrito**\n[figura 1]", imagens=[{"arquivo": imagem, "descricao": "bandeira"}]),
        fabrica.questao(2, parte="Gerais", tipo="certo_errado", resposta="E"),
        fabrica.questao(3, parte="Específicos", tipo="discursiva"),
        fabrica.questao(4, parte="Específicos", alternativas=[{"texto": "", "imagens": [{"arquivo": imagem}]}, {"texto": "b"}], resposta="A"),
    ]  # fmt: skip
    imp = rascunho(con, lista=lista)
    importacao.ligar_texto(con, imp, None, "Texto comum", [{"arquivo": imagem}], 1, 2)
    feito = importacao.gravar(con, imp, "definitivo")
    pagina = provas.pagina(con, feito["prova"])
    assert [p["nome"] for p in pagina["partes"]] == ["Gerais", "Específicos"]
    assert pagina["gabarito"] == "definitivo" and pagina["sem_resposta"] == 0
    um, dois, tres, quatro = questoes.carregar_varias(con, feito["codigos"])
    assert um["imagens"] == [{"arquivo": imagem, "descricao": "bandeira"}] and um["texto"]["id"] == dois["texto"]["id"]
    assert um["texto"]["imagens"][0]["arquivo"] == imagem
    assert (dois["tipo"], dois["resposta"], tres["tipo"], tres["resposta"]) == ("certo_errado", "E", "discursiva", None)
    assert quatro["alternativas"][0]["imagens"][0]["arquivo"] == imagem
    assert importacao.listar(con) == []


# Telas


def test_digitar_uma_prova_so_com_o_teclado(tela, no_ar):
    tela.ir("importar?caminho=digitacao")
    tecla = tela.keyboard
    for valor in ("Prova digitada", "Órgão Inventado", "Cargo", "Banca", "2024"):
        tecla.type(valor)
        tecla.press("Tab")
    tecla.press("Enter") if tela.evaluate("document.activeElement.type") == "submit" else tela.get_by_role("button", name="Continuar").press("Enter")
    tela.get_by_role("heading", name="Questão 1", exact=True).wait_for()
    for n in (1, 2):
        tecla.type(f"Pergunta inventada {n}?")
        tela.get_by_label("Alternativa A", exact=True).focus()
        tecla.type("sim")
        tela.get_by_label("Alternativa B", exact=True).focus()
        tecla.type("não")
        tecla.press("Control+Enter")
        tela.get_by_role("heading", name=f"Questão {n + 1}", exact=True).wait_for()
    # Fora dos campos, a letra marca a resposta.
    tela.get_by_role("listbox").focus()
    tecla.press("ArrowUp")
    tecla.press("b")
    tela.get_by_role("button", name="Revisar e gravar").press("Enter")
    tela.get_by_role("button", name="Gravar 2 questões").press("Enter")
    tela.get_by_role("heading", name="2 questões gravadas").wait_for()
    with no_ar.banco() as con:
        assert [r[0] for r in con.execute("SELECT resposta FROM questao ORDER BY codigo")] == [None, "B"]


def test_letra_digitada_no_campo_nao_marca_resposta(tela, no_ar):
    with no_ar.banco() as con:
        imp = rascunho(con, lista=[fabrica.questao(1, resposta=None)])
    tela.ir(f"importar/{imp}")
    tela.get_by_label("Enunciado", exact=True).press("End")
    tela.keyboard.type(" abc x n j")
    tela.wait_for_timeout(700)
    with no_ar.banco() as con:
        q = item(con, imp, 1)
        assert q["resposta"] is None and q["situacao"] == "valida" and q["enunciado"].endswith("abc x n j")


def test_imagem_no_enunciado_com_descricao(tela, no_ar, tmp_path):
    (tmp_path / "bandeira.png").write_bytes(fabrica.imagem_png(60, 40))
    with no_ar.banco() as con:
        imp = rascunho(con, 1)
    tela.ir(f"importar/{imp}")
    with tela.expect_file_chooser() as escolha:
        tela.get_by_role("button", name="Inserir imagem em Enunciado").click()
    escolha.value.set_files(tmp_path / "bandeira.png")
    tela.get_by_label("Descrição da figura 1 (opcional)").fill("Bandeira azul")
    tela.locator(".previa-da-questao img").wait_for()
    assert tela.evaluate("document.querySelector('.previa-da-questao img').naturalWidth") == 60
    tela.wait_for_timeout(700)
    with no_ar.banco() as con:
        q = item(con, imp, 1)
        assert "[figura 1]" in q["enunciado"] and q["imagens"][0]["descricao"] == "Bandeira azul"
    tela.get_by_role("button", name="Tirar a figura 1").click()
    assert "[figura" not in tela.get_by_label("Enunciado", exact=True).input_value()


def test_texto_associado_pela_tela(tela, no_ar):
    with no_ar.banco() as con:
        imp = rascunho(con, 6)
    tela.ir(f"importar/{imp}")
    tela.get_by_role("button", name="Ligar um texto associado").click()
    caixa = tela.get_by_role("dialog")
    caixa.get_by_label("Texto", exact=True).fill("Leia com ero.")
    caixa.get_by_label("Até").fill("5")
    caixa.get_by_role("button", name="Ligar", exact=True).click()
    tela.get_by_text("Vale para as questões 1, 2, 3, 4, 5.").wait_for()
    tela.locator(".questao-lida").nth(3).click()
    tela.get_by_role("heading", name="Questão 4", exact=True).wait_for()
    tela.get_by_role("textbox", name="Texto associado", exact=True).fill("Leia sem erro.")
    tela.locator(".questao-lida").nth(0).click()
    tela.get_by_role("heading", name="Questão 1", exact=True).wait_for()
    assert tela.get_by_role("textbox", name="Texto associado", exact=True).input_value() == "Leia sem erro."


def test_filtro_proxima_juntar_e_dividir_pela_tela(tela, no_ar):
    q = fabrica.questao
    with no_ar.banco() as con:
        imp = rascunho(con, lista=[q(1), q(2, enunciado="Linha um\nLinha dois\nLinha três"), q(3), q(5), q(6)])
    tela.ir(f"importar/{imp}")
    tela.get_by_role("heading", name="Questão 5", exact=True).wait_for()  # abre na primeira com dúvida
    tela.get_by_label("Só com dúvida ou incompletas").check()
    assert tela.locator(".questao-lida").count() == 1
    tela.get_by_label("Só com dúvida ou incompletas").uncheck()
    tela.locator(".questao-lida").nth(1).click()
    tela.get_by_role("listbox").focus()
    tela.keyboard.press("v")
    tela.get_by_role("radio", name="Linha três").check()
    tela.get_by_role("button", name="Dividir", exact=True).click()
    tela.get_by_text("A questão foi dividida").wait_for()
    assert tela.locator(".questao-lida").count() == 6
    tela.get_by_role("listbox").focus()
    tela.keyboard.press("j")
    tela.get_by_text("As duas foram juntadas").wait_for()
    assert tela.locator(".questao-lida").count() == 5


def test_questao_propria(tela, no_ar):
    tela.ir("importar")
    tela.get_by_role("button", name="Nova questão própria").click()
    tela.get_by_label("Tipo").select_option("certo_errado")
    tela.get_by_label("Enunciado", exact=True).fill("O céu de Vila Inventada é verde.")
    tela.get_by_role("radio", name="Errado").check()
    tela.get_by_role("button", name="Revisar e gravar").click()
    tela.get_by_role("button", name="Gravar 1 questão").click()
    tela.get_by_role("link", name="Ver as questões próprias").click()
    tela.get_by_role("link", name="O céu de Vila Inventada é verde.").click()
    tela.get_by_role("button", name="Apagar questão").click()
    tela.get_by_role("dialog").get_by_role("button", name="Apagar").click()
    tela.get_by_text("Questão apagada.").wait_for()
    with no_ar.banco() as con:
        assert con.execute("SELECT count(*) FROM questao").fetchone()[0] == 0


@pytest.mark.parametrize("largura", [360, 800, 1100])
def test_telas_de_importacao_sem_rolagem_horizontal(tela, no_ar, largura):
    with no_ar.banco() as con:
        prova, codigos = fabrica.prova(con, 5)
        imp = rascunho(con, 12, dados=fabrica.dados(nome="Outra"))
    tela.set_viewport_size({"width": largura, "height": 760})
    for caminho in ("importar", "importar?caminho=planilha", f"importar/{imp}", f"importar/{imp}/resumo", f"provas/{prova}", f"questao/{codigos[0]}?prova={prova}"):
        tela.ir(caminho)
        tela.wait_for_timeout(100)
        assert tela.evaluate("document.documentElement.scrollWidth <= innerWidth"), caminho
