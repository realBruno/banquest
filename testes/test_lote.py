"""Várias provas de uma vez (PLANO.md, etapa 8, parte 2): critérios 4 a 6, só com PDFs inventados."""

import pymupdf
import pytest

from programa.regras import arquivos, importacao, leitor, lote
from programa.regras.erros import ErroDeUso
from testes import pdf_inventado as inventado

CONCURSO = "Concurso Público para provimento de cargos de"


def respostas(quantas):
    return {n: inventado.gabarito(n) for n in range(1, quantas + 1)}


def prova(quantas, orgao, cargo, data, **mais):
    return inventado.prova(quantas=quantas, capa=(orgao, CONCURSO, cargo, data), **mais)


def seis_arquivos():
    """Três provas e três gabaritos, com os três jeitos de nome: código, endereço até o ano e resto do nome."""
    return [
        ("a1b2c3d4-prova_a01_tipo_001.pdf", prova(12, "TRIBUNAL INVENTADO DE VILA NOVA", "Analista Inventado", "Março/2024")),
        ("a1b2c3d4-gabarito.pdf", inventado.gabarito_pdf([("Tipo 1", respostas(12))])),
        ("tecnico-prefeitura-monte-claro-bi-2023-prova_01.pdf", prova(15, "PREFEITURA INVENTADA DE MONTE CLARO", "Técnico Inventado", "Junho/2023", colunas=2)),
        ("tecnico-prefeitura-monte-claro-bi-2023-gab_01.pdf", inventado.gabarito_pdf([("Tipo 1", respostas(15))])),
        ("prova3.pdf", prova(18, "COMPANHIA INVENTADA DE ÁGUAS", "Agente Inventado", "Maio/2022")),
        ("gab3.pdf", inventado.gabarito_pdf([("Tipo 1", respostas(18))])),
    ]


def montar(con, pasta, lista, origem="Banca Inventada"):
    for nome, conteudo in lista:
        lote.acrescentar(con, pasta, conteudo, nome, origem)
    return lote.vista(con)


def ler_tudo(con, pasta):
    numeros = lote.comecar_leitura(con)
    return lote.ler(con, pasta, numeros)


def por_nome(vista):
    return {l["nome"]: l for l in vista["provas"]}


# Critério 4


@pytest.mark.criterio("PLANO.md#etapa-8", 4)
def test_seis_pdfs_formam_os_tres_pares_e_as_tres_provas_sao_lidas(con, pasta):
    lista = seis_arquivos()
    vista = montar(con, pasta, [lista[k] for k in (5, 0, 3, 2, 1, 4)])  # fora de ordem
    linhas = por_nome(vista)
    assert set(linhas) == {"a1b2c3d4-prova_a01_tipo_001.pdf", "tecnico-prefeitura-monte-claro-bi-2023-prova_01.pdf", "prova3.pdf"}
    assert {n: l["gabarito"]["nome"] for n, l in linhas.items()} == {
        "a1b2c3d4-prova_a01_tipo_001.pdf": "a1b2c3d4-gabarito.pdf",
        "tecnico-prefeitura-monte-claro-bi-2023-prova_01.pdf": "tecnico-prefeitura-monte-claro-bi-2023-gab_01.pdf",
        "prova3.pdf": "gab3.pdf",
    }
    assert all(g["usado"] for g in vista["gabaritos"])
    # Os dados vêm da capa (órgão, cargo, ano) e da pasta (banca); o nome é sugerido.
    assert linhas["a1b2c3d4-prova_a01_tipo_001.pdf"]["dados"] == {
        "nome": "TIVN 2024 – Analista Inventado", "orgao": "Tribunal Inventado de Vila Nova", "cargo": "Analista Inventado",
        "banca": "Banca Inventada", "ano": "2024",
    }  # fmt: skip
    assert [l["situacao"] for l in vista["provas"]] == ["pronta_para_ler"] * 3
    assert ler_tudo(con, pasta) == {"lidas": 3, "total": 3}
    depois = por_nome(lote.vista(con))
    for nome, quantas in (("a1b2c3d4-prova_a01_tipo_001.pdf", 12), ("tecnico-prefeitura-monte-claro-bi-2023-prova_01.pdf", 15), ("prova3.pdf", 18)):
        linha = depois[nome]
        aberta = importacao.abrir(con, linha["importacao"])
        assert [q["numero"] for q in aberta["questoes"]] == list(range(1, quantas + 1))
        assert [q["resposta"] for q in aberta["questoes"]] == [inventado.gabarito(n) for n in range(1, quantas + 1)]
        assert linha["situacao"] in ("pronta", "com_duvida") and linha["leitura"]["total"] == quantas


def test_par_pelo_nome():
    assert lote.chaves_do_nome("0a1b2c3d-gabarito_todos_cargos.pdf")["codigo"] == "0a1b2c3d"
    assert lote.chaves_do_nome("advogado-ceal-xyz-2005-prova.pdf")["endereco"] == "advogado-ceal-xyz-2005"
    assert lote.chaves_do_nome("prova1.pdf")["resto"] == lote.chaves_do_nome("gab1.pdf")["resto"] == "1"
    assert lote.papel_pelo_nome("0a1b2c3d-gab_tipo1.pdf") == "gabarito"
    assert lote.papel_pelo_nome("0a1b2c3d-prova_a07_tipo_001.pdf") == "prova"


def test_endereco_que_comeca_com_oito_letras_nao_vira_codigo(con, pasta):
    """"advogado-" tem oito letras e um traço, como o código; prova sem gabarito próprio não pega o de outra."""
    vista = montar(con, pasta, [
        ("advogado-ceal-xyz-2005-prova.pdf", prova(10, "COMPANHIA INVENTADA DE LUZ", "Advogado", "Abril/2005")),
        ("advogado-junior-metro-xyz-2012-gabarito.pdf", inventado.gabarito_pdf([("Tipo 1", respostas(10))])),
    ])
    assert vista["provas"][0]["gabarito"] is None


def test_versao_do_gabarito_pelo_codigo_do_caderno():
    versoes = ["A01 - ANALISTA INVENTADO · Tipo 1", "A02 - TÉCNICO INVENTADO · Tipo 1", "B - AGENTE INVENTADO · Tipo 1"]
    assert lote.escolher_versao(versoes, lote.codigos_do_caderno("x1y2z3w4-prova_a02_tipo_001.pdf"), "1") == 1
    assert lote.escolher_versao(versoes, lote.codigos_do_caderno("x1y2z3w4-cp_modelo_prova_b_tipo_001.pdf"), "1") == 2
    assert lote.escolher_versao(versoes, [], "", lote.palavras_do_nome("x1y2z3w4-tecnico_inventado.pdf")) == 1
    assert lote.escolher_versao(versoes, ["a09"], "1") is None  # sem certeza: o usuário escolhe
    assert lote.escolher_versao(["CARGO M - TIPO 1", "CARGO M - TIPO 2"], [], "2") == 1
    assert lote.escolher_versao(["01 - ADVOGADO", "02 - CONTADOR", "10 - ARQUITETO"], ["01"]) == 0


def _gabarito_de_cargos(cargos, lado_a_lado=True):
    """Gabarito como os de "todos os cargos": três títulos lado a lado e as respostas em colunas embaixo; ou
    uma página por cargo, com o título gravado depois das respostas (aparece em cima)."""
    doc = pymupdf.open()
    if lado_a_lado:
        pagina = doc.new_page(width=595, height=842)
        for k, (nome, _) in enumerate(cargos):
            pagina.insert_text((40 + 180 * k, 60), f"Cargo ou opção {nome}", fontsize=8)
            pagina.insert_text((40 + 180 * k, 72), "Tipo gabarito 1", fontsize=8)
        for k, (_, letras) in enumerate(cargos):
            for n, letra in enumerate(letras, 1):
                pagina.insert_text((40 + 180 * k, 100 + 12 * n), f"{n:03d} - {letra}", fontsize=8)
    else:
        for nome, letras in cargos:
            pagina = doc.new_page(width=595, height=842)
            for n, letra in enumerate(letras, 1):
                pagina.insert_text((60, 100 + 12 * n), f"{n:03d} - {letra}", fontsize=8)
            pagina.insert_text((40, 60), f"Cargo ou opção {nome}", fontsize=8)
            pagina.insert_text((40, 72), "Tipo gabarito 1", fontsize=8)
    return doc.tobytes()


@pytest.mark.parametrize("lado_a_lado", [True, False])
def test_gabarito_de_todos_os_cargos_vira_uma_versao_por_cargo(lado_a_lado):
    cargos = [("A01 - ANALISTA INVENTADO", "ABCDEABCDEAB"), ("A02 - TÉCNICO INVENTADO", "EDCBAEDCBAED"), ("A03 - AGENTE INVENTADO", "CCCCCDDDDDEE")]
    versoes = leitor.ler_gabarito(_gabarito_de_cargos(cargos, lado_a_lado))
    assert [v["nome"] for v in versoes] == [f"{nome} · Tipo 1" for nome, _ in cargos]
    from programa.regras import gabarito

    for v, (_, letras) in zip(versoes, cargos):
        assert gabarito.entender(v["texto"])["respostas"] == {n: letra for n, letra in enumerate(letras, 1)}


def test_cargo_e_versao_vem_do_gabarito_de_todos_os_cargos(con, pasta):
    cargos = [("A01 - ANALISTA INVENTADO", "ABCDEABCDEAB"), ("A02 - TÉCNICO INVENTADO", "EDCBAEDCBAED")]
    vista = montar(con, pasta, [
        ("q1w2e3r4-prova_a02_tipo_001.pdf", prova(12, "TRIBUNAL INVENTADO DE VILA NOVA", "Caderno de questões", "Março/2024")),
        ("q1w2e3r4-gabarito_todos_cargos.pdf", _gabarito_de_cargos(cargos)),
    ])
    linha = vista["provas"][0]
    assert linha["versao"] == 1 and linha["dados"]["cargo"] == "Técnico Inventado"


def test_prova_baixada_duas_vezes_entra_uma_vez_so(con, pasta):
    """O site põe uma marca diferente em cada download; o texto da prova é o mesmo."""
    conteudo = prova(10, "TRIBUNAL INVENTADO DE VILA NOVA", "Analista Inventado", "Março/2024")

    def com_marca(texto):
        doc = pymupdf.open(stream=conteudo, filetype="pdf")
        for pagina in doc:
            pagina.insert_text((30, 8), f"pcimarkpci {texto}", fontsize=5)
        return doc.tobytes()

    assert lote.acrescentar(con, pasta, com_marca("UM"), "aaaa1111-prova.pdf")["repetido"] is False
    assert lote.acrescentar(con, pasta, com_marca("DOIS"), "bbbb2222-prova.pdf") == {"repetido": True, "igual_a": "aaaa1111-prova.pdf"}
    assert len(lote.vista(con)["provas"]) == 1


def test_mesmo_cargo_em_dois_cadernos_ganha_o_codigo(con, pasta):
    vista = montar(con, pasta, [
        ("z1z1z1z1-prova_r02_tipo_001.pdf", prova(10, "TRIBUNAL INVENTADO DE VILA NOVA", "Psicólogo Inventado", "Março/2024")),
        ("z2z2z2z2-prova_r03_tipo_001.pdf", prova(11, "TRIBUNAL INVENTADO DE VILA NOVA", "Psicólogo Inventado", "Março/2024")),
    ])
    assert sorted(l["dados"]["cargo"] for l in vista["provas"]) == ["Psicólogo Inventado (R02)", "Psicólogo Inventado (R03)"]
    assert {l["situacao"] for l in vista["provas"]} == {"pronta_para_ler"}


def test_completar_os_dados_na_tabela(con, pasta):
    vista = montar(con, pasta, [("prova9.pdf", inventado.prova(quantas=10)), ("gab9.pdf", inventado.gabarito_pdf([("Tipo 1", respostas(10))]))], origem="")
    linha = vista["provas"][0]
    assert linha["situacao"] == "falta" and set(linha["faltam"]) >= {"orgao", "cargo", "banca", "ano"}
    vista = lote.preencher(con, "banca", "Banca Inventada")
    assert vista["preenchidas"] == 1
    vista = lote.editar(con, linha["id"], {"dados": {"orgao": "Tribunal Inventado", "cargo": "Analista", "ano": "2021"}})
    linha = vista["provas"][0]
    assert linha["dados"]["nome"] == "TI 2021 – Analista" and linha["situacao"] == "pronta_para_ler"
    # O usuário pode tirar o gabarito, ou trocar o papel do arquivo.
    vista = lote.editar(con, linha["id"], {"gabarito": None})
    assert vista["provas"][0]["gabarito"] is None and not vista["gabaritos"][0]["usado"]
    vista = lote.mudar_papel(con, pasta, vista["gabaritos"][0]["id"], "prova")
    assert len(vista["provas"]) == 2 and vista["gabaritos"] == []


def test_prova_que_ja_existe_pede_decisao(con, pasta):
    from testes import fabrica

    dados = {"nome": "TIVN 2024 – Analista Inventado", "orgao": "Tribunal Inventado de Vila Nova", "cargo": "Analista Inventado", "banca": "Banca Inventada", "ano": "2024"}
    fabrica.prova(con, 2, **dados)
    vista = montar(con, pasta, seis_arquivos()[:2])
    linha = vista["provas"][0]
    assert linha["situacao"] == "ja_existe" and linha["existentes"][0]["nome"] == dados["nome"]
    assert lote.para_ler(con) == []
    vista = lote.editar(con, linha["id"], {"outra": True})
    assert vista["provas"][0]["situacao"] == "pronta_para_ler"


# Critério 5


@pytest.mark.criterio("PLANO.md#etapa-8", 5)
def test_pdf_so_de_imagem_fica_sem_texto_e_nao_segura_as_outras(con, pasta):
    escaneada = inventado.so_imagem(inventado.prova(quantas=10))
    vista = montar(con, pasta, [("zzzz9999-prova_escaneada.pdf", escaneada), *seis_arquivos()])
    linhas = por_nome(vista)
    assert linhas["zzzz9999-prova_escaneada.pdf"]["legivel"] is False
    lote.editar(con, linhas["zzzz9999-prova_escaneada.pdf"]["id"],
                {"dados": {"orgao": "Tribunal Inventado", "cargo": "Escaneado", "ano": "2020"}})  # fmt: skip
    assert ler_tudo(con, pasta)["lidas"] == 4
    depois = por_nome(lote.vista(con))
    assert depois["zzzz9999-prova_escaneada.pdf"]["situacao"] == "sem_texto"
    imp = depois["zzzz9999-prova_escaneada.pdf"]["importacao"]
    assert imp and importacao.abrir(con, imp)["arquivos"][0]["papel"] == "prova"  # o rascunho fica para digitar
    assert all(depois[n]["situacao"] in ("pronta", "com_duvida") for n in depois if n != "zzzz9999-prova_escaneada.pdf")


def test_marca_escondida_do_site_nao_faz_imagem_parecer_texto():
    doc = pymupdf.open(stream=inventado.so_imagem(inventado.prova(quantas=10)), filetype="pdf")
    for pagina in doc:
        pagina.insert_text((30, 8), "pcimarkpci " + "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo" * 3, fontsize=4)
        pagina.insert_text((300, 830), "www.pciconcursos.com.br www.pciconcursos.com.br", fontsize=6)
    assert leitor.examinar(doc.tobytes())["legivel"] is False


def test_arquivo_que_nao_abre_fica_na_lista_com_o_motivo(con, pasta):
    vista = montar(con, pasta, [("quebrado.pdf", b"isto nao e um pdf"), *seis_arquivos()[:2]])
    assert [d["nome"] for d in vista["defeituosos"]] == ["quebrado.pdf"]
    assert "danificado" in vista["defeituosos"][0]["motivo"]
    assert ler_tudo(con, pasta)["lidas"] == 1


def test_erro_numa_prova_fica_na_linha_e_a_leitura_segue(con, pasta, monkeypatch):
    montar(con, pasta, seis_arquivos())
    original = importacao.ler_pdf
    chamadas = []

    def ler_com_falha(con_, pasta_, imp, andamento=None):
        chamadas.append(imp)
        if len(chamadas) == 1:
            raise RuntimeError("falha inventada")
        return original(con_, pasta_, imp, andamento)

    monkeypatch.setattr(importacao, "ler_pdf", ler_com_falha)
    assert ler_tudo(con, pasta)["lidas"] == 3
    situacoes = sorted(l["situacao"] for l in lote.vista(con)["provas"])
    assert situacoes.count("erro") == 1 and len([s for s in situacoes if s in ("pronta", "com_duvida")]) == 2
    assert con.execute("SELECT count(*) FROM importacao").fetchone()[0] == 2  # a que falhou não deixa rascunho


# Critério 6


@pytest.mark.criterio("PLANO.md#etapa-8", 6)
def test_nada_e_gravado_sem_a_confirmacao_do_usuario(con, pasta):
    antes = (con.execute("SELECT count(*) FROM prova").fetchone()[0], con.execute("SELECT count(*) FROM questao").fetchone()[0])
    montar(con, pasta, seis_arquivos())
    ler_tudo(con, pasta)
    depois = (con.execute("SELECT count(*) FROM prova").fetchone()[0], con.execute("SELECT count(*) FROM questao").fetchone()[0])
    assert depois == antes  # só rascunhos
    assert con.execute("SELECT count(*) FROM importacao").fetchone()[0] == 3
    # Gravar é na conferência de cada prova, como sempre.
    linha = next(l for l in lote.vista(con)["provas"] if l["nome"] == "a1b2c3d4-prova_a01_tipo_001.pdf")
    imp = linha["importacao"]
    importacao.resumo(con, imp)
    gravada = importacao.gravar(con, imp, "definitivo")
    assert gravada["criadas"] == 12
    assert next(l for l in lote.vista(con)["provas"] if l["id"] == linha["id"])["situacao"] == "gravada"
    assert con.execute("SELECT count(*) FROM prova").fetchone()[0] == antes[0] + 1


# Gravar direto da lista (decisão do usuário em 22/12/2026): só a prova lida sem dúvidas, depois do resumo.


@pytest.mark.criterio("PLANO.md#etapa-8", 6)
def test_gravar_da_lista_a_prova_sem_duvidas_depois_do_resumo(con, pasta):
    montar(con, pasta, seis_arquivos())
    ler_tudo(con, pasta)
    linha = por_nome(lote.vista(con))["a1b2c3d4-prova_a01_tipo_001.pdf"]
    assert linha["situacao"] == "pronta"
    pedido = lote.resumo_para_gravar(con, linha["id"])
    assert pedido["resumo"]["total"] == 12 and pedido["resumo"]["novas"] == 12
    assert pedido["dados"]["orgao"] == "Tribunal Inventado de Vila Nova"
    assert con.execute("SELECT count(*) FROM prova").fetchone()[0] == 0  # ver o resumo não grava nada
    feito = lote.gravar(con, linha["id"], "definitivo")
    assert feito["feito"]["criadas"] == 12
    prova = feito["feito"]["prova"]
    assert con.execute("SELECT count(*) FROM questao_prova WHERE prova = ?", (prova,)).fetchone()[0] == 12
    assert con.execute("SELECT gabarito FROM prova WHERE id = ?", (prova,)).fetchone()[0] == "definitivo"
    agora = por_nome(feito["vista"])["a1b2c3d4-prova_a01_tipo_001.pdf"]
    assert agora["situacao"] == "gravada" and agora["prova"] == prova
    # As outras continuam rascunhos, esperando.
    assert con.execute("SELECT count(*) FROM importacao").fetchone()[0] == 2
    # Mudar o nome da prova depois não faz a linha esquecer que ela foi gravada.
    con.execute("UPDATE prova SET nome = 'Outro nome' WHERE id = ?", (prova,))
    assert por_nome(lote.vista(con))["a1b2c3d4-prova_a01_tipo_001.pdf"]["situacao"] == "gravada"
    with pytest.raises(ErroDeUso) as erro:
        lote.gravar(con, linha["id"])
    assert erro.value.codigo == "gravada"


@pytest.mark.criterio("PLANO.md#etapa-8", 6)
def test_a_lista_nao_grava_prova_com_duvida_nem_sem_gabarito(con, pasta):
    montar(con, pasta, [*seis_arquivos()[:2], seis_arquivos()[4]])  # prova3.pdf fica sem gabarito
    ler_tudo(con, pasta)
    linhas = por_nome(lote.vista(con))
    assert linhas["prova3.pdf"]["situacao"] == "sem_gabarito"
    with pytest.raises(ErroDeUso) as erro:
        lote.resumo_para_gravar(con, linhas["prova3.pdf"]["id"])
    assert erro.value.codigo == "nao_pronta"
    # A pronta ganha uma dúvida na conferência depois que a lista foi desenhada: nada é gravado.
    linha = linhas["a1b2c3d4-prova_a01_tipo_001.pdf"]
    assert linha["situacao"] == "pronta"
    item = con.execute("SELECT id FROM importacao_questao WHERE importacao = ? ORDER BY ordem LIMIT 1", (linha["importacao"],)).fetchone()[0]
    con.execute("UPDATE importacao_questao SET dados = json_set(dados, '$.enunciado', '') WHERE id = ?", (item,))
    with pytest.raises(ErroDeUso) as erro:
        lote.gravar(con, linha["id"])
    assert erro.value.codigo == "nao_pronta"
    assert con.execute("SELECT count(*) FROM prova").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM importacao").fetchone()[0] == 2


def test_lote_sem_nada_pronto_nao_comeca(con, pasta):
    with pytest.raises(ErroDeUso) as erro:
        lote.comecar_leitura(con)
    assert erro.value.codigo == "nada_para_ler"


def test_esvaziar_tira_os_arquivos_e_mantem_os_rascunhos(con, pasta):
    montar(con, pasta, seis_arquivos()[:2])
    ler_tudo(con, pasta)
    vista = lote.esvaziar(con)
    assert vista["arquivos"] == 0 and con.execute("SELECT count(*) FROM importacao").fetchone()[0] == 1


def test_arquivos_do_lote_nao_saem_na_limpeza(con, pasta):
    montar(con, pasta, seis_arquivos()[:2])
    guardados = lote.em_uso(con)
    assert len(guardados) == 2
    arquivos.limpar_sobras(pasta, con)
    assert all(arquivos.caminho(pasta, nome).is_file() for nome in guardados)


def test_mudar_durante_a_leitura_e_recusado(con, pasta):
    vista = montar(con, pasta, seis_arquivos()[:2])
    lote.comecar_leitura(con)
    with pytest.raises(ErroDeUso) as erro:
        lote.editar(con, vista["provas"][0]["id"], {"dados": {"cargo": "Outro"}})
    assert erro.value.codigo == "lendo"
    lote.terminar_leitura(con)
    assert lote.vista(con)["lendo"] is False


def test_traco_entre_as_questoes_que_passa_do_meio_nao_baguna_as_colunas():
    """Na prova em duas colunas, a linha "_____" entre as questões da direita começa um pouco antes do meio
    da página; antes, ela cortava a página em faixas e as questões saíam fora de ordem."""
    doc = pymupdf.open()
    pagina = doc.new_page(width=595, height=842)
    pagina.insert_text((30, 8), "pcimarkpci QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo=", fontsize=5)
    y = {0: 80, 1: 80}
    for n in range(1, 9):
        coluna = 0 if n <= 4 else 1
        x = 40 if coluna == 0 else 310
        pagina.insert_text((x, y[coluna]), f"{n}. Na cidade inventada número {n}, qual é a cor", fontsize=9)
        pagina.insert_text((x, y[coluna] + 12), "da bandeira nos dias de festa?", fontsize=9)
        for k, letra in enumerate("ABCDE"):
            pagina.insert_text((x + 10, y[coluna] + 26 + 12 * k), f"({letra}) Cor inventada {letra} {n}", fontsize=9)
        y[coluna] += 26 + 12 * 5 + 10
        traco_x = 35 if coluna == 0 else 290  # o da direita começa antes do meio (297,5)
        pagina.insert_text((traco_x, y[coluna]), "_" * 57, fontsize=9)
        y[coluna] += 22
    lida = leitor.ler(doc.tobytes())
    assert [q["numero"] for q in lida["questoes"]] == list(range(1, 9))
    assert not any("pcimarkpci" in q["enunciado"] for q in lida["questoes"])
