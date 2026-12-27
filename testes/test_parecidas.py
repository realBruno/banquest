"""A prova que parece já existir. Fora da especificação: pedido do usuário em 22/12/2026, depois da etapa 8
("as provas a serem adicionadas passassem por um check de duplicatas"). Só provas inventadas."""

import json

import pytest

from programa.regras import importacao, lote, parecidas
from programa.regras.erros import ErroDeUso
from testes import pdf_inventado as inventado
from testes.test_lote import CONCURSO, ler_tudo, montar, por_nome, respostas


def par(codigo, quantas, cargo, variante=""):
    capa = ("TRIBUNAL INVENTADO DE VILA NOVA", CONCURSO, cargo, "Março/2024")
    return [
        (f"{codigo}-prova_a01_tipo_001.pdf", inventado.prova(quantas=quantas, capa=capa, variante=variante)),
        (f"{codigo}-gabarito.pdf", inventado.gabarito_pdf([("Tipo 1", respostas(quantas))])),
    ]


def linha(con, codigo):
    return por_nome(lote.vista(con))[f"{codigo}-prova_a01_tipo_001.pdf"]


def gravar_a_primeira(con, pasta):
    montar(con, pasta, par("a1b2c3d4", 12, "Analista Inventado"))
    ler_tudo(con, pasta)
    return lote.gravar(con, linha(con, "a1b2c3d4")["id"], "definitivo")["feito"]["prova"]


def contar(con, tabela):
    return con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0]


def test_a_mesma_prova_com_outros_dados_parece_existir(con, pasta):
    prova = gravar_a_primeira(con, pasta)
    montar(con, pasta, par("e5f6a7b8", 12, "Técnico Inventado"))  # outro cargo: os dados não batem
    ler_tudo(con, pasta)
    repetida = linha(con, "e5f6a7b8")
    assert repetida["situacao"] == "parece_existir"
    assert repetida["parecida"] == {"prova": prova, "nome": "TIVN 2024 – Analista Inventado", "iguais": 12, "total": 12}
    # Não grava direto da lista: seria uma segunda prova com as mesmas questões.
    with pytest.raises(ErroDeUso) as erro:
        lote.gravar(con, repetida["id"])
    assert erro.value.codigo == "nao_pronta"
    # Completar: a que existe já tem todas. Nada entra, e o rascunho vai embora.
    feito = lote.completar(con, repetida["id"])
    assert feito["feito"]["restam"] == 0
    agora = linha(con, "e5f6a7b8")
    assert agora["situacao"] == "nada_falta" and agora["prova"] == prova
    assert contar(con, "importacao") == 0
    assert contar(con, "prova") == 1
    assert con.execute("SELECT count(*) FROM questao_prova WHERE prova = ?", (prova,)).fetchone()[0] == 12


def test_prova_maior_completa_a_que_existe(con, pasta):
    prova = gravar_a_primeira(con, pasta)
    montar(con, pasta, par("e5f6a7b8", 18, "Técnico Inventado"))  # as 12 da primeira e mais 6
    ler_tudo(con, pasta)
    maior = linha(con, "e5f6a7b8")
    assert maior["situacao"] == "parece_existir" and maior["parecida"]["iguais"] == 12 and maior["parecida"]["total"] == 18
    feito = lote.completar(con, maior["id"])["feito"]
    assert (feito["descartadas"], feito["restam"]) == (12, 6)
    agora = linha(con, "e5f6a7b8")
    assert agora["situacao"] == "pronta" and agora["completa"]["prova"] == prova
    assert lote.resumo_para_gravar(con, maior["id"])["resumo"]["total"] == 6
    gravada = lote.gravar(con, maior["id"])["feito"]
    assert gravada["prova"] == prova and gravada["criadas"] == 6
    numeros = [r[0] for r in con.execute("SELECT numero FROM questao_prova WHERE prova = ? ORDER BY numero", (prova,))]
    assert numeros == list(range(1, 19))
    assert contar(con, "prova") == 1
    assert linha(con, "e5f6a7b8")["situacao"] == "gravada"


def test_outra_prova_nao_parece_existir(con, pasta):
    gravar_a_primeira(con, pasta)
    montar(con, pasta, par("e5f6a7b8", 12, "Técnico Inventado", variante="outra"))
    ler_tudo(con, pasta)
    outra = linha(con, "e5f6a7b8")
    assert outra["situacao"] == "pronta"
    assert importacao.parecida(con, outra["importacao"]) is None


def test_titulo_grudado_e_palavra_cortada_nao_escondem_a_repetida(con, pasta):
    prova = gravar_a_primeira(con, pasta)
    montar(con, pasta, par("e5f6a7b8", 12, "Técnico Inventado"))
    ler_tudo(con, pasta)
    imp = linha(con, "e5f6a7b8")["importacao"]
    itens = con.execute("SELECT id, dados FROM importacao_questao WHERE importacao = ? ORDER BY ordem", (imp,)).fetchall()
    for k, (item, dados) in enumerate(itens):
        q = json.loads(dados)
        if k == 0:
            q["enunciado"] = "**Matemática e Raciocínio Lógico**\n" + q["enunciado"]
        else:
            q["enunciado"] = q["enunciado"].replace("regulamento", "regula- mento").replace("praça", "praca")
        con.execute("UPDATE importacao_questao SET dados = ? WHERE id = ?", (json.dumps(q, ensure_ascii=False), item))
    achada = importacao.parecida(con, imp)
    assert achada and achada["prova"] == prova and achada["iguais"] == 12


def test_mesmo_texto_com_outros_numeros_e_outra_questao(con):
    assert parecidas.parecidos("Quanto é 12 mais 30, somados no fim do dia?", "Quanto é 12 mais 30, somados no fim do dia ?")
    assert not parecidas.parecidos("Quanto é 12 mais 30, somados no fim do dia?", "Quanto é 15 mais 30, somados no fim do dia?")


def test_a_lista_confere_de_novo_antes_de_gravar(con, pasta):
    # Duas cópias da mesma prova no lote, lidas antes de qualquer uma ser gravada.
    montar(con, pasta, [*par("a1b2c3d4", 12, "Analista Inventado"), *par("e5f6a7b8", 12, "Técnico Inventado")])
    ler_tudo(con, pasta)
    assert linha(con, "e5f6a7b8")["situacao"] == "pronta"
    # A primeira é gravada pela conferência: a lista ainda não sabe.
    primeira = linha(con, "a1b2c3d4")["importacao"]
    importacao.resumo(con, primeira)
    importacao.gravar(con, primeira, "definitivo")
    with pytest.raises(ErroDeUso) as erro:
        lote.gravar(con, linha(con, "e5f6a7b8")["id"])
    assert erro.value.codigo == "parece_existir"
    assert linha(con, "e5f6a7b8")["situacao"] == "parece_existir"  # e agora a linha mostra
    assert contar(con, "prova") == 1


def test_gravar_pela_lista_avisa_as_outras_copias(con, pasta):
    montar(con, pasta, [*par("a1b2c3d4", 12, "Analista Inventado"), *par("e5f6a7b8", 12, "Técnico Inventado")])
    ler_tudo(con, pasta)
    lote.gravar(con, linha(con, "a1b2c3d4")["id"], "definitivo")
    assert linha(con, "e5f6a7b8")["situacao"] == "parece_existir"


def test_descartar_a_repetida_tira_o_rascunho(con, pasta):
    gravar_a_primeira(con, pasta)
    montar(con, pasta, par("e5f6a7b8", 12, "Técnico Inventado"))
    ler_tudo(con, pasta)
    repetida = linha(con, "e5f6a7b8")
    vista = lote.tirar(con, repetida["id"], descartar=True)
    assert "e5f6a7b8-prova_a01_tipo_001.pdf" not in por_nome(vista)
    assert contar(con, "importacao") == 0


def test_a_conferencia_mostra_e_completa(con, pasta):
    prova = gravar_a_primeira(con, pasta)
    montar(con, pasta, par("e5f6a7b8", 18, "Técnico Inventado"))
    ler_tudo(con, pasta)
    imp = linha(con, "e5f6a7b8")["importacao"]
    assert importacao.resumo(con, imp)["parecida"]["prova"] == prova
    feito = importacao.completar(con, imp, prova)
    assert feito["restam"] == 6
    resumo = importacao.resumo(con, imp)
    assert resumo["parecida"] is None and resumo["total"] == 6 and resumo["descartadas"] == 12
    with pytest.raises(ErroDeUso) as erro:
        importacao.completar(con, imp, "abc")
    assert erro.value.codigo == "prova"
