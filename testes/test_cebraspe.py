"""Cebraspe (índice antigo, 2002 a 2018): índice, páginas dos concursos, números de item numa fonte quebrada,
gabarito em tabela, leitura do caderno e entrada nos dados como certo ou errado. Tudo inventado."""

import json

import pymupdf
import pytest

from programa.fontes import cebraspe
from programa.regras import pdf
from programa.regras import bancas, questoes
from testes import prova_cebraspe_em_pdf as inventada
from testes.test_bancas import modelo_inventado

precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")

INDICE = """<html><body>
<span id="2015">2015</span><table id="Tb_2015"><tr><td><a href="../TIN_15">TIN_15</a></td></tr></table>
<span id="2013">2013</span><table id="Tb_2013"><tr>
<td><a href="../TIN_13_ANALISTA">TIN_13_ANALISTA</a></td><td><a href="../SES_13_RESIDENCIA">SES_13_RESIDENCIA</a></td>
<td><a href="../MARES_13_TEMPORARIO">MARES_13_TEMPORARIO</a></td><td><a href="../provas.htm">Provas</a></td></tr></table>
<span id="2008">2008</span><table id="Tb_2008"><tr><td><a href="2008/NUVENS2008">NUVENS2008</a></td>
<td><a href="../OABXX_EXAME135">OAB</a></td><td><a href="../TIN_13_ANALISTA">de novo</a></td></tr></table>
</body></html>"""

PAGINA = """<html><body>
<a href="./arquivos/ED_1_TIN_13_ABERTURA.PDF">Edital nº 1 - Abertura</a>
<a href="./arquivos/Gab_Definitivo_TIN13_001_01.PDF">Gabarito definitivo - Tipo I - Cargo 1: Analista de Nuvens</a>
<a href="./arquivos/TIN13_001_01.pdf               ">Caderno de questões - Tipo I - Cargo 1: Analista de Nuvens</a>
<a href="./arquivos/TIN_Gab definitivo_002_3.pdf ">Gabarito definitivo - caderno BRAVO</a>
<a href="./arquivos/TIN_002_3.pdf">Caderno de questões - Técnico de Nuvens - caderno BRAVO</a>
<a href="./arquivos/TIN13_Gab_Definitivo_003_4.PDF">gabarito definitivo - CADERNO C</a>
<a href="./arquivos/TIN_CARGO_03_CADERNO_C.pdf">caderno de provas - CADERNO C</a>
<a href="./arquivos/TIN13_004_5.pdf">Caderno de questões - Cargo 4 - Tipo I</a>
<a href="./arquivos/Gab_Definitivo_TIN13_CF_01.PDF">Gabarito definitivo - 1ª prova do curso de formação</a>
<a href="./arquivos/TIN13_CF_01.pdf">Caderno de questões - 1ª prova do curso de formação</a>
</body></html>"""


def test_indice_por_ano_sem_repetidos_e_endereco_de_cada_pasta():
    lidos = cebraspe.ler_indice(INDICE)
    assert lidos[0] == (cebraspe.SITE + "TIN_15/", "TIN_15", 2015)
    assert (cebraspe.INDICE + "2008/NUVENS2008/", "NUVENS2008", 2008) in lidos
    assert [n for _, n, _ in lidos].count("TIN_13_ANALISTA") == 1
    assert "provas.htm" not in " ".join(u for u, _, _ in lidos)


@pytest.mark.parametrize("nome, sim", [("TIN_13_ANALISTA", True), ("MPS2009", True), ("SES_13_RESIDENCIA", False),
                                       ("MARES_13_TEMPORARIO", False), ("OABXX_EXAME135", False), ("DNITPS2009", False),
                                       ("INSS_PS2009", False), ("SEBRAETRAINEES2011", False), ("IRBRBOLSA2010", False),
                                       ("REVALIDACAO2008", False), ("DPE_ES_12_ESTAGIARIO", False)])  # fmt: skip
def test_so_concursos(nome, sim):
    assert cebraspe.e_concurso(nome) is sim


def test_pagina_casa_cada_caderno_com_o_seu_gabarito_definitivo():
    base = cebraspe.SITE + "TIN_13_ANALISTA/"
    linhas = cebraspe.ler_pagina(PAGINA, base)
    assert [(l["cargo"], l["prova"].rsplit("/", 1)[1], l["gabarito"].rsplit("/", 1)[1]) for l in linhas] == [
        ("Analista de Nuvens", "TIN13_001_01.pdf", "Gab_Definitivo_TIN13_001_01.PDF"),
        ("Técnico de Nuvens", "TIN_002_3.pdf", "TIN_Gab definitivo_002_3.pdf"),
        ("", "TIN_CARGO_03_CADERNO_C.pdf", "TIN13_Gab_Definitivo_003_4.PDF"),  # pelo rótulo: "CADERNO C"
    ]  # o cargo 4 não tem gabarito; a prova do curso de formação não é do concurso
    assert linhas[0]["prova"] == base + "arquivos/TIN13_001_01.pdf"


def test_numeros_numa_fonte_quebrada_saem_pela_ordem_e_pelo_gabarito():
    fichas = [inventada.numero(n) for n in range(1, 31)]
    fichas.insert(12, "I")  # um "I" de lista não é item
    fichas.insert(20, "Q")
    achados = cebraspe.decifrar(fichas, list(range(1, 31)))
    assert sorted(achados.values()) == list(range(1, 31))
    assert achados[0] == 1 and fichas[12] == "I" and 12 not in achados


def test_numeros_bem_escritos_nao_precisam_de_traducao():
    """O caderno vai de 1 a 60 e o gabarito só tem 1 a 20 e 41 a 60: pela ordem, o 21 viraria 41."""
    fichas = [str(n) for n in range(1, 61)]
    assert cebraspe.decifrar(fichas, [*range(1, 21), *range(41, 61)]) == {n - 1: n for n in range(1, 61)}


def test_numeros_normais_e_gabarito_que_comeca_no_21():
    fichas = [str(n) for n in range(1, 51)]
    achados = cebraspe.decifrar(fichas, list(range(21, 51)))
    assert sorted(achados.values()) == list(range(21, 51))


def test_caderno_com_mais_itens_que_o_gabarito():
    """Os itens que o gabarito não tem também abrem item, para o texto deles não ir para o anterior."""
    fichas = [inventada.numero(n) for n in range(1, 51)]
    achados = cebraspe.decifrar(fichas, list(range(1, 41)))
    assert sorted(achados.values()) == list(range(1, 51))


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("cebraspe")
    return {"prova": inventada.caderno(pasta / "TIN13_001_01.pdf"), "gabarito": inventada.gabarito(pasta / "Gab_Definitivo_TIN13_001_01.PDF")}


@precisa_da_fonte
def test_gabarito_em_tabela_com_anulado_e_celulas_vazias(pdfs):
    with pymupdf.open(pdfs["gabarito"]) as documento:
        lido = cebraspe.ler_gabarito(documento)
    assert lido["respostas"] == inventada.RESPOSTAS
    assert lido["definitivo"] and lido["cargo"] == "Analista de Nuvens"
    assert lido["orgaos"][0] == ("TRIBUNAL INVENTADO DE NUVENS", "TIN")  # o ministério fica para o fim
    nome, sigla = cebraspe.orgao({"slug": "TIN_13_ANALISTA"}, lido, "TIN")
    assert (nome, sigla) == ("Tribunal Inventado de Nuvens - TIN", "TIN")


@precisa_da_fonte
def test_caderno_com_texto_de_apoio_comando_e_itens(pdfs):
    lida = cebraspe.ler_prova(pdfs["prova"], list(inventada.RESPOSTAS))
    assert lida["sigla"] == "TIN"
    itens = {q["numero"]: q for q in lida["questoes"]}
    assert sorted(itens) == list(range(1, 11))
    for n, linhas in inventada.ITENS.items():
        assert itens[n]["enunciado"] == " ".join(linhas), n
        assert itens[n]["tipo"] == "certo_errado" and itens[n]["alternativas"] == []
    texto = lida["textos"][itens[1]["texto"]][0]
    assert texto.startswith("As nuvens inventadas de Vila Serena")  # sem a capa nem o título embaralhado
    assert "folha de" not in texto and "oRpTre_f" not in texto
    assert texto.endswith("Com relação ao texto acima e a seus aspectos linguísticos, julgue os itens.")
    assert "\n1\n" not in texto and "Crônicas das nuvens" in texto  # sem os números das linhas, com a referência
    assert itens[2]["texto"] == itens[1]["texto"]
    assert lida["textos"][itens[4]["texto"]][0] == "Acerca das nuvens inventadas, julgue os itens seguintes."
    volta = lida["textos"][itens[7]["texto"]][0]  # "Ainda com relação ao texto": o texto vale de novo
    assert volta.startswith("As nuvens inventadas") and volta.endswith("Ainda com relação ao texto, julgue os próximos itens.")
    assert itens[8]["texto"] == itens[7]["texto"]  # o item 8 já está na página seguinte


@pytest.mark.parametrize("texto, sim", [("oRpTre_f", True), ("mofsR\ufffdfSaVq`sR", True), ("\ufffd\ufffd=\ufffd", True),
                                        ("=SOMA(B2:B16) e tecle \ufffd.", False), ("Julgue os itens.", False), ("PowerPoint", False)])  # fmt: skip
def test_titulo_embaralhado(texto, sim):
    assert cebraspe.embaralhada(texto) is sim


@pytest.fixture(scope="module")
def fontes(tmp_path_factory, pdfs):
    fontes = tmp_path_factory.mktemp("concurso") / "fontes"
    pasta = fontes / "cebraspe" / "pdf" / "TIN_13_ANALISTA"
    (pasta / "gabaritos").mkdir(parents=True)
    (pasta / "TIN13_001_01.pdf").write_bytes(pdfs["prova"].read_bytes())
    (pasta / "gabaritos" / "Gab_Definitivo_TIN13_001_01.PDF").write_bytes(pdfs["gabarito"].read_bytes())
    concurso = {"slug": "TIN_13_ANALISTA", "url": "", "ano": 2013, "banca": cebraspe.BANCA,
                "linhas": [{"cargo": "Analista de Nuvens",
                            "prova": {"url": "", "arquivo": "pdf/TIN_13_ANALISTA/TIN13_001_01.pdf", "baixado": True},
                            "gabarito": {"url": "", "arquivo": "pdf/TIN_13_ANALISTA/gabaritos/Gab_Definitivo_TIN13_001_01.PDF", "baixado": True}}]}  # fmt: skip
    (fontes / "cebraspe" / "concursos").mkdir()
    (fontes / "cebraspe" / "concursos" / "TIN_13_ANALISTA.json").write_text(json.dumps(concurso), encoding="utf8")
    totais = cebraspe.preparar(fontes, avisar=lambda m: None, processos=1)
    assert totais == {"provas": 1, "questoes": 10, "com_gabarito": 1, "sem_texto": 0, "erros": 0, "no_gabarito": 10, "casaram": 10, "versoes": 0}
    return fontes


@precisa_da_fonte
def test_ler_de_novo_so_le_as_novas(fontes):
    assert cebraspe.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


@precisa_da_fonte
def test_itens_entram_como_certo_ou_errado_com_texto_associado(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "cebraspe", modelo=modelo)
    assert resumo["provas"] == 1 and resumo["questoes"] == 10
    prova = con.execute("SELECT * FROM prova").fetchone()
    assert (prova["banca"], prova["orgao"], prova["cargo"], prova["ano"], prova["gabarito"]) == (
        "Cebraspe", "Tribunal Inventado de Nuvens", "Analista de Nuvens", 2013, "definitivo")
    assert prova["nome"] == "TIN 2013 – Analista de Nuvens"
    for numero, letra in inventada.RESPOSTAS.items():
        codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = ?", (numero,)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["tipo"] == "certo_errado"
        assert q["resposta"] == letra and (q["situacao"] == "anulada") is (letra is None)
    textos = con.execute("SELECT count(DISTINCT texto) FROM questao WHERE texto IS NOT NULL").fetchone()[0]
    assert textos == 3
    # De novo: a prova já está, nada entra.
    resumo, _ = bancas.trazer(con, pasta, fontes, "cebraspe", modelo=modelo)
    assert resumo["provas"] == 0 and resumo["ja_estavam"] == 1


@precisa_da_fonte
def test_vao_estreito_entre_as_colunas(tmp_path):
    """A linha da esquerda e o comando da direita, juntados pelo PDF, se separam; cada item fica com o seu comando."""
    lida = cebraspe.ler_prova(inventada.caderno_de_vao_estreito(tmp_path / "estreito.pdf"), list(range(1, 8)))
    itens = {q["numero"]: q for q in lida["questoes"]}
    assert itens[2]["enunciado"] == " ".join(inventada.ESTREITO_ESQUERDA[2])
    assert itens[3]["enunciado"] == inventada.ESTREITO_DIREITA[3][0]
    assert lida["textos"][itens[1]["texto"]][0] == "Julgue os itens a seguir, sobre as nuvens."
    assert lida["textos"][itens[3]["texto"]][0] == "Acerca da chuva, julgue os itens."


@precisa_da_fonte
def test_coluna_da_direita_que_comeca_antes_do_meio(tmp_path):
    """O número do item da direita não corta o item da esquerda ao lado, e a primeira linha de cada item não se perde."""
    lida = cebraspe.ler_prova(inventada.caderno_com_a_direita_antes_do_meio(tmp_path / "meio.pdf"), list(range(1, 8)))
    itens = {q["numero"]: q["enunciado"] for q in lida["questoes"]}
    assert itens[1] == "A cor das nuvens inventadas muda com o humor dos moradores da vila serena, e o caderno azul registra cada mudança."
    assert itens[2].startswith("Senhor Diretor,") and itens[2].endswith("vistos no último mês.")  # recuada como parágrafo
    assert itens[3] == "x² + x – 6 = 0."  # parecia um título embaralhado
    assert itens[4] == "Se a nuvem é azul, então a torre é velha."  # sem o código da banca nem o título da outra parte
    assert itens[5] == "O relógio da torre atrasa às terças, como consta no caderno inventado."
    assert itens[6] == "A altura da nuvem x é igual a dez metros imaginários."  # o índice "1" não é número de linha
    assert itens[7] == "O granizo inventado é azul. Ele cai somente no inverno da vila."
    assert {lida["textos"][q["texto"]][0] for q in lida["questoes"]} == {"Sobre as nuvens, julgue os itens.", "Sobre a torre, julgue os itens."}


@pytest.mark.parametrize("rotulo, cargo", [
    ("Caderno de questões - cargo: analista legislativo – atribuição: consultor legislativo", "Analista legislativo – atribuição: consultor legislativo"),
    ("Caderno de questões - Tipo I - Cargo 4: Técnico de Nuvens - Área: Administrativa", "Técnico de Nuvens - Área: Administrativa"),
    ("caderno de provas - CADERNO C", ""),
])  # fmt: skip
def test_cargo_pelo_rotulo(rotulo, cargo):
    assert cebraspe.cargo_do_rotulo(rotulo) == cargo


def test_pagina_em_utf8_ou_windows_1252():
    assert cebraspe._decodificar("Técnico – área".encode("utf-8")) == "Técnico – área"
    assert cebraspe._decodificar("Técnico – área".encode("cp1252")) == "Técnico – área"
    assert cebraspe._consertar("atribuiÃ§Ã£o â€“ Ã¡rea") == "atribuição – área"


def test_sobras_da_pagina_e_justificativa():
    assert cebraspe._SOBRA.match("– 10 –") and cebraspe._SOBRA.match("RASCUNHO")
    assert not cebraspe._SOBRA.match("Julgue os itens a seguir.")
    assert cebraspe._JUSTIFICATIVA.split("As nuvens são azuis. JUSTIFICATIVA – O item está certo.")[0] == "As nuvens são azuis."
    assert cebraspe._consertar("TÃ©cnico â€“ Ã\ufffdrea") == "Técnico – Área"
    assert cebraspe.cargo_do_rotulo("Caderno de questões - ENGENHEIRO CIVIL") == "Engenheiro Civil"


@precisa_da_fonte
def test_prova_de_multipla_escolha_da_epoca(tmp_path):
    with pymupdf.open(inventada.gabarito_multipla(tmp_path / "gab.pdf")) as documento:
        gabarito = cebraspe.ler_gabarito(documento)
    assert gabarito["tipo"] == "multipla" and gabarito["respostas"] == inventada.RESPOSTAS_MULTIPLA
    lida = cebraspe.ler_multipla(inventada.caderno_multipla(tmp_path / "caderno.pdf"))
    assert [q["numero"] for q in lida["questoes"]] == [1, 2, 3, 4, 5]
    for q in lida["questoes"]:
        enunciado, alternativas = inventada.MULTIPLA[q["numero"]]
        assert q["tipo"] == "multipla"
        assert q["enunciado"] == enunciado  # "A respeito das nuvens..." fica no enunciado
        assert q["alternativas"] == alternativas
    # O texto vem antes da questão 1, sem os números das linhas, e serve às questões 1 e 2.
    assert [q["texto"] is not None for q in lida["questoes"]] == [True, True, False, False, False]
    conteudo = lida["textos"][lida["questoes"][0]["texto"]][0]
    assert conteudo.split() == " ".join(inventada.TEXTO_MULTIPLA).split()


def test_gabarito_de_certo_ou_errado_nao_vira_multipla_escolha():
    class Pagina:
        def get_text(self, tipo="text", sort=False):
            palavras = [str(n) for n in range(1, 13)] + list("CECEECCEXCEE")
            return [(0, 0, 0, 0, p) for p in palavras] if tipo == "words" else "GABARITOS OFICIAIS DEFINITIVOS"

    assert cebraspe.ler_gabarito([Pagina()])["tipo"] == "certo_errado"


@pytest.mark.parametrize("texto, esperado", [
    ("Um compressor de duplo estágio pode alcançar\numa pressão final de 1.000 bars.", "Um compressor de duplo estágio pode alcançar uma pressão final de 1.000 bars."),
    ("Considere a situação a seguir.\nJoão comprou nuvens.", "Considere a situação a seguir.\nJoão comprou nuvens."),
    ("Julgue as opções:\na) a primeira\nb) a segunda", "Julgue as opções:\na) a primeira\nb) a segunda"),
    ("Veja a figura\n[figura 1]\nque mostra a torre.", "Veja a figura\n[figura 1]\nque mostra a torre."),  # a figura fica sozinha
    ("possui visão negativa da justiça, uma vez\nque considera a situação longe do ideal.", "possui visão negativa da justiça, uma vez que considera a situação longe do ideal."),
])
def test_linhas_que_continuam_a_frase_se_juntam(texto, esperado):
    assert cebraspe.sem_quebras_no_meio(texto) == esperado


@precisa_da_fonte
def test_rotulo_da_questao_na_fonte_quebrada(tmp_path):
    caminho = inventada.caderno_multipla(tmp_path / "caderno.pdf", embaralhado=True)
    assert cebraspe.ler_multipla(caminho)["questoes"] == []  # sem o gabarito, não dá para decifrar
    lida = cebraspe.ler_multipla(caminho, numeros=list(inventada.RESPOSTAS_MULTIPLA))
    assert [q["numero"] for q in lida["questoes"]] == [1, 2, 3, 4, 5]
    assert [q["alternativas"] for q in lida["questoes"]] == [a for _, a in inventada.MULTIPLA.values()]


def test_prova_que_ja_veio_de_outra_fonte_fica_de_fora(con, pasta, fontes):
    """A mesma prova já no banco por outra fonte (como o projeto anterior): não entra de novo."""
    modelo, _, _ = modelo_inventado(con)
    bancas.trazer(con, pasta, fontes, "cebraspe", modelo=modelo)
    con.execute("UPDATE prova SET externa = 'anterior:123'")  # agora ela parece vir de outra fonte
    resumo, relatorio = bancas.trazer(con, pasta, fontes, "cebraspe", modelo=modelo)
    assert resumo["provas"] == 0 and resumo["provas_de_fora"] == 1
    assert "já está no banco, por outra fonte: TIN 2013 – Analista de Nuvens" in relatorio[-1][1][0]
    assert con.execute("SELECT count(*) FROM prova").fetchone()[0] == 1


@pytest.mark.parametrize("rotulos, cargo", [
    (["Conhecimentos Básicos - cargo 8: especialista", "Conhecimentos Básicos - cargo 6: analista"], "Conhecimentos Básicos (comum a 2 cargos)"),
    (["Caderno de questões - cargo 1: técnico", "Caderno de questões - cargo 2: auxiliar", "Caderno de questões - cargo 3: agente"], "Prova (comum a 3 cargos)"),
])  # fmt: skip
def test_caderno_comum_a_varios_cargos(rotulos, cargo):
    assert cebraspe.cargo_comum(rotulos) == cargo


def test_versoes_do_mesmo_caderno(tmp_path):
    """O mesmo caderno em duas versões (questões em outra ordem): a menor ou a segunda fica marcada."""
    import json

    pasta = tmp_path / "lidas" / "TIN2009"
    pasta.mkdir(parents=True)
    itens = [{"numero": n, "tipo": "certo_errado", "enunciado": f"As nuvens inventadas número {n} são azuis.", "alternativas": []}
             for n in range(1, 11)]  # fmt: skip
    outra = [dict(q, numero=11 - q["numero"]) for q in reversed(itens)]
    diferente = [dict(q, enunciado=q["enunciado"].replace("azuis", "verdes")) for q in itens]
    for nome, questoes, cargo in (("TIN09_001_1", itens, "Analista"), ("TIN09_001_2", outra, "Analista"),
                                  ("TIN09_002_3", diferente, "Analista"), ("TIN09_003_4", itens, "Técnico")):
        (pasta / f"{nome}.json").write_text(json.dumps({"arquivo": f"pdf/TIN2009/{nome}.pdf", "questoes": questoes,
                                                        "cargo_pagina": cargo}), encoding="utf8")  # fmt: skip
    assert cebraspe.marcar_versoes(tmp_path) == 1
    lidas = {c.stem: json.loads(c.read_text(encoding="utf8")) for c in pasta.glob("*.json")}
    assert lidas["TIN09_001_2"]["repete"] == "pdf/TIN2009/TIN09_001_1.pdf"
    assert "repete" not in lidas["TIN09_001_1"] and "repete" not in lidas["TIN09_002_3"]
    assert "repete" not in lidas["TIN09_003_4"]  # o mesmo caderno para outro cargo fica: é a prova desse cargo
    questoes, problemas = bancas.conferir(dict(lidas["TIN09_001_2"], com_texto=True, gabarito={"respostas": {}}, ano=2009))
    assert questoes == [] and "outra versão do caderno pdf/TIN2009/TIN09_001_1.pdf" in problemas[0]


def test_caderno_feito_com_as_fichas_dos_itens(tmp_path):
    """Três páginas com "GABARITO DEFINITIVO" no alto, na mesma letra dos números, e o comando repetido antes de cada item."""
    d, n = pymupdf.open(), 0
    for folha in range(3):
        p = d.new_page()
        p.insert_text((247, 40), "GABARITO DEFINITIVO", fontname="hebo", fontsize=9)
        y = 60
        if not folha:
            for linha in ("Curso: Prefeitura de Lagoa Inventada", "<<N. Cargo/>>", "<<Nome do Cargo/>>", "CARGO 8: PINTOR INVENTADO"):
                p.insert_text((150, y), linha, fontname="hebo", fontsize=10)
                y += 13
        for _ in range(3):
            n += 1
            p.insert_text((28, y + 12), f"Acerca do caderno inventado da cor {'azul' if n < 5 else 'verde'}, julgue o item a seguir.", fontname="tiro", fontsize=10)
            p.insert_text((28, y + 26), str(n), fontname="hebo", fontsize=9)
            p.insert_text((46, y + 26), f"B070260{n} - {'ERRADO' if n % 2 else 'CORRETO'} | O prefeito inventado guardou o caderno na gaveta de número", fontname="tiro", fontsize=10)
            p.insert_text((46, y + 38), f"{n * 7} da torre, que fica perto da praça.", fontname="tiro", fontsize=10)
            y += 60
    d.save(tmp_path / "prova.pdf")
    respostas = cebraspe.ler_gabarito(d)["respostas"]
    assert respostas == {n: "E" if n % 2 else "C" for n in range(1, 10)}
    lida = cebraspe.ler_prova(tmp_path / "prova.pdf", list(respostas))
    assert [q["numero"] for q in lida["questoes"]] == list(range(1, 10))
    textos = [lida["textos"][q["texto"]][0] for q in lida["questoes"]]
    assert textos[0] == "Acerca do caderno inventado da cor azul, julgue o item a seguir."
    assert textos[8] == "Acerca do caderno inventado da cor verde, julgue o item a seguir."
    assert cebraspe.sem_codigo_interno(lida["questoes"][3]["enunciado"]) == "O prefeito inventado guardou o caderno na gaveta de número 28 da torre, que fica perto da praça."


def test_gabarito_impresso_em_cada_item_do_caderno():
    class Pagina:
        def get_text(self, tipo="text", **_):
            linhas = [f"{n} B070260{n} - {'ERRADO' if n % 2 else 'CORRETO'} | O caderno inventado número {n} é azul." for n in range(1, 6)]
            texto = "GABARITO DEFINITIVO\nCARGO 8: PINTOR INVENTADO\n" + "\nJulgue o item a seguir.\n".join([*linhas, "6 ERRADO - ANULADO | O 7 é azul."])
            return texto if tipo == "text" else [(0, 0, 0, 0, p, 0, 0, 0) for p in texto.split()]

    lido = cebraspe.ler_gabarito([Pagina()])
    assert lido["respostas"] == {1: "E", 2: "C", 3: "E", 4: "C", 5: "E", 6: None}
    assert (lido["tipo"], lido["definitivo"]) == ("certo_errado", True)


@pytest.mark.parametrize("texto, esperado", [
    ("<<07MPEAM000004I4778F_C\\C1\\_4>>As expressões inventadas", "As expressões inventadas"),
    ("Store OrderEntry <<delegate>> Person", "Store OrderEntry <<delegate>> Person"),
    ("<<Dif/>>5 Na frase inventada", "Na frase inventada"),
    ("<<07MPEAMADM008005I9778D_E\\C14\\X_59\n>>O caderno azul", "O caderno azul"),
    ("B0702897 - ERRADO | O caderno inventado é azul.", "O caderno inventado é azul."),
    ("O caderno inventado é azul.\nGABARITO DEFINITIVO", "O caderno inventado é azul."),
    ("CORRETO | O caderno inventado é azul.", "O caderno inventado é azul."),
    ("B0702603 – CORRETO - **ANULADO** | A fim de pintar o caderno", "A fim de pintar o caderno"),
    ("B0702604 - ERRADO | “Azul” é o nome do caderno.", "“Azul” é o nome do caderno."),
    ("CORRETO | *Azul* é o nome do caderno.", "*Azul* é o nome do caderno."),
    ("A | B é uma expressão inventada.", "A | B é uma expressão inventada."),
    ("O recurso contra o gabarito definitivo cabe em dois dias.", "O recurso contra o gabarito definitivo cabe em dois dias."),
])
def test_codigo_interno_da_banca_sai(texto, esperado):
    assert cebraspe.sem_codigo_interno(texto) == esperado


@pytest.mark.parametrize("frase, completo", [
    # O caso conta tudo o que é preciso para julgar os itens.
    ("A prefeitura de Lagoa Inventada comprou da empresa Nuvem & Cia. Ltda. cem cadernos azuis, por dois mil reais, e pagou a compra em três parcelas iguais.", True),
    # O caso ainda fala do texto de antes: sem ele, não se entende.
    ("Ao examinar a paciente citada no texto anterior, a médica inventada anotou febre, tosse e cansaço, e pediu dois exames de sangue para o dia seguinte.", False),
    ("Considere a compra descrita no texto e suponha que a prefeitura inventada tenha pagado os cem cadernos em três parcelas iguais, sem nenhum juro.", False),
])
def test_o_caso_que_fala_do_texto_de_antes_nao_o_dispensa(frase, completo):
    comando = [_linha(47, 500, 500, frase), _linha(47, 400, 511, "Com base nessa situação, julgue os itens a seguir.")]
    assert cebraspe._traz_o_proprio_caso(comando) is completo


def test_a_abreviatura_nao_acaba_a_frase():
    """"Cia." no meio da frase não é o fim dela: o comando curto não vira um caso contado."""
    comando = [_linha(47, 500, 500, "Acerca da empresa inventada Nuvem Azul & Cia. Ltda. e dos cadernos que ela vendeu à prefeitura de Lagoa Inventada no ano passado, julgue os itens.")]
    assert not cebraspe._traz_o_proprio_caso(comando)


@pytest.mark.parametrize("comando, dentro", [
    ("Julgue os fragmentos de texto apresentados nos itens a seguir quanto à grafia.", True),
    ("Os fragmentos de texto apresentados tratam da cidade inventada. Julgue os itens.", False),
])
def test_fragmentos_dentro_dos_itens(comando, dentro):
    assert bool(cebraspe._DENTRO_DOS_ITENS.search(comando)) is dentro


def _linha(x0, x1, y0, texto, coluna=0, recuo=19.0, pagina=2):
    return pdf.Linha(pagina, x0, y0, x1, y0 + 10, texto, texto, 10, False, coluna, recuo)


def test_linha_partida_por_um_icone_nao_vai_para_a_outra_coluna():
    """Numa página de uma coluna só, o pedaço depois do ícone começa perto do meio e não é da coluna da direita."""
    icone = pdf.Figura(2, 285, 498, 299, 512, 0)
    itens = [_linha(28, 284, 500, "9 A nuvem do caderno, marcada com o símbolo", recuo=0), icone,
             _linha(300, 567, 500, ", muda de cor quando o prefeito inventado", recuo=272), _linha(47, 400, 511, "abre a janela da torre.")]  # fmt: skip
    numeros = [(2, 0, 500, 28, 508, "9"), (1, 1, 100, 304, 108, "4")]  # os itens da direita são de outra página
    assert cebraspe._partir_as_coladas(None, itens, numeros) == itens
    # Mesmo que a página tenha itens à direita, o pedaço encostado no ícone é da linha dele.
    assert cebraspe._partir_as_coladas(None, itens, [*numeros, (2, 1, 700, 304, 708, "12")]) == itens
    # Sem o ícone ao lado, é uma linha da coluna da direita.
    solta = [i for i in itens if not i.figura and i.x1 != 284]
    saida = cebraspe._partir_as_coladas(None, solta, [*numeros, (2, 1, 700, 304, 708, "12")])
    assert next(i for i in saida if i.x0 == 300).coluna == 1


def test_formula_no_fim_do_item_nao_e_do_comando_seguinte():
    """"...somente se [fórmula]." e, depois, um comando: a fórmula, desenhada, termina o item."""
    montagem = cebraspe._Montagem(None, 10, None, {"questoes": [], "textos": {}})
    primeira, formula = _linha(47, 291, 700, "então haverá uma nuvem que permitirá que o"), pdf.Figura(2, 199, 715, 233, 732, 0)
    ultima, comando = _linha(47, 197, 717, "relógio fique em repouso somente se "), _linha(28, 291, 760, "Sobre a chuva inventada, julgue o próximo item.", recuo=0)
    montagem.item = {"numero": 7, "ficha": _linha(28, 45, 687, "7"), "linhas": [primeira], "texto": None}
    assert not montagem._figura_do_comando([(formula, None), (ultima, None), (comando, None)], 0)
    assert montagem._figura_do_comando([(formula, None), (comando, None)], 0)


def _titulos(itens):
    return [i.simples for i in itens if not i.figura and i.simples.startswith("QUESTÃO")]


@pytest.mark.parametrize("texto", ["Lei n.º 6.404/1976.", "Leis n.º 8.112/1990 e n.º 11.416/2006.", "D x = e².", "de 1.000 m².", "B 2 ÷ 3.",
                                   "cod_cargo", "}", "}else{", "getElementById", "a tecla \ufffd.", "43 Se \ufffd\ufffd, então \ufffd0."])  # fmt: skip
def test_linha_com_sinais_comuns_nao_e_titulo_embaralhado(texto):
    assert not cebraspe.embaralhada(texto)


def test_caixinha_e_risco_do_titulo_da_questao_nao_sao_lacuna_nem_figura():
    """"QUESTÃO 19" vem numa caixinha, com um risco dela até o fim da coluna. No alto da página, isso virava uma
    figura que engolia a coluna; no resto, o título virava "QUESTÃO 19 _____" e a questão sumia."""
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    for y, n in ((58, 19), (400, 20)):
        pagina.insert_text((42, y), f"QUESTÃO {n}", fontsize=8)
        pagina.draw_rect((37, y - 10, 93, y + 4), color=(0, 0, 0), width=0.8)
        pagina.draw_line((93, y - 2), (290, y - 2), color=(0, 0, 0), width=0.8)
        for k in range(12):
            pagina.insert_text((37, y + 20 + 12 * k), f"linha inventada número {k} da questão do prefeito azul", fontsize=10)
    leitura = pdf.ler(documento)
    assert [i.simples.strip() for i in leitura.itens if not i.figura and "QUEST" in i.simples] == ["QUESTÃO 19", "QUESTÃO 20"]
    assert not any(i.figura for i in leitura.itens) and not any("_____" in i.simples for i in leitura.itens if not i.figura)
    # Se o risco ainda vier junto do título, a questão é achada do mesmo jeito.
    assert cebraspe._QUESTAO.match("QUESTÃO 21 _____")[1] == "21"


def test_coluna_da_esquerda_mais_larga_nao_bagunca_a_ordem_das_questoes():
    itens = [_linha(37, 88, 50, "QUESTÃO 17"), _linha(333, 384, 52, "QUESTÃO 19", 1),
             _linha(37, 324, 68, "Considerando a janela inventada do navegador que ocupa a coluna", -1),
             _linha(333, 558, 69, "O caderno verde do prefeito", 1), _linha(37, 88, 240, "QUESTÃO 18")]  # fmt: skip
    assert _titulos(cebraspe._colunas_desiguais(itens)) == ["QUESTÃO 17", "QUESTÃO 18", "QUESTÃO 19"]


def test_pagina_em_duas_faixas_fica_na_ordem_dos_numeros():
    """A 33 começa no alto da coluna da direita, e a 34, com uma figura larga, embaixo das duas colunas."""
    itens = [_linha(37, 88, 50, "QUESTÃO 32"), _linha(37, 88, 432, "QUESTÃO 34"), _linha(309, 360, 59, "QUESTÃO 33", 1),
             _linha(309, 550, 80, "A torre inventada", 1), pdf.Figura(2, 58, 455, 538, 599, -1), _linha(309, 550, 640, "B depois da figura", 1)]  # fmt: skip
    saida = cebraspe._titulos_em_ordem(itens)
    assert _titulos(saida) == ["QUESTÃO 32", "QUESTÃO 33", "QUESTÃO 34"]
    assert saida[-1].simples == "B depois da figura" and saida[2].simples == "A torre inventada"


def test_paragrafo_recuado_depois_do_item_comeca_outro_texto():
    """O texto seguinte começa com um parágrafo recuado como a continuação do item: não é do item."""
    montagem = cebraspe._Montagem(None, 10, None, {"questoes": [], "textos": {}})
    ultima = _linha(46, 200, 323, "edição de nuvens inventadas.", recuo=18)
    montagem.item = {"numero": 24, "ficha": _linha(28, 294, 310, "24 O caderno", recuo=0), "linhas": [ultima], "texto": None}
    paragrafo, margem = _linha(46, 294, 350, "Durante a madrugada, o prefeito azul abriu", recuo=18), _linha(28, 294, 363, "a janela da torre.", recuo=0)
    assert montagem._comeca_outro_texto([(paragrafo, None), (margem, None)], 0)
    # Sem vão maior, mas com outro recuo.
    outro = _linha(56, 294, 336, "Durante a madrugada, o prefeito azul abriu", recuo=28)
    assert montagem._comeca_outro_texto([(outro, None), (_linha(28, 294, 349, "a janela da torre.", recuo=0), None)], 0)
    # A continuação do item, seguida de um comando com um vão, fica no item.
    continua = _linha(46, 200, 336, "A nuvem é azul.", recuo=18)
    assert not montagem._comeca_outro_texto([(continua, None), (_linha(28, 294, 370, "Acerca da nuvem, julgue os itens.", recuo=0), None)], 0)


def test_gabarito_com_duas_linguas_guarda_a_primeira_e_nao_desloca_as_outras():
    """Na mesma linha, os itens 3 a 5 aparecem duas vezes (inglês e espanhol), e o 6 vem logo depois do segundo 5."""
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    linhas = (
        ("Item", [1, 2, 3, 4, 5, 3, 4, 5, 6, 7]),
        ("Gabarito", "ECCECEXECC"),
        ("Item", [8, 9, 10, 11, 12, 13, 0, 0, 0, 0]),
        ("Gabarito", "CEECCE0000"),
    )
    for y, (nome, _) in enumerate(linhas):  # no PDF, os títulos das linhas vêm antes das células
        pagina.insert_text((40, 100 + 20 * y), nome, fontsize=9)
    for y, (_, celulas) in enumerate(linhas):
        for k, celula in enumerate(celulas):
            pagina.insert_text((100 + 25 * k, 100 + 20 * y), str(celula), fontsize=9)
    pagina.insert_text((40, 300), "Língua Inglesa", fontsize=9)
    lido = cebraspe.ler_gabarito(documento)
    assert "".join(lido["respostas"][n] or "X" for n in range(1, 14)) == "ECCECCCCEECCE"
    assert lido["outra_lingua"] == {3: "E", 4: None, 5: "E"}


def test_moldura_em_volta_da_coluna_nao_vira_figura():
    """A moldura em volta da coluna toda encostava na tabelinha de dentro, e as questões viravam uma figura só."""
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    for r in ((36, 40, 37, 780), (290, 40, 291, 780), (36, 40, 291, 41), (36, 779, 291, 780)):
        pagina.draw_rect(r, color=None, fill=(0, 0, 0))
    for k in range(3):  # a tabelinha, encostada na moldura
        pagina.draw_rect((37, 50 + 14 * k, 120, 64 + 14 * k), color=(0, 0, 0), width=0.8)
        pagina.draw_line((37, 50 + 14 * k), (120, 64 + 14 * k), color=(0, 0, 0), width=0.8)
    for k in range(20):
        pagina.insert_text((45, 140 + 14 * k), f"linha inventada número {k} do item sobre a torre azul", fontsize=10)
    leitura = pdf.ler(documento)
    assert sum("linha inventada" in i.simples for i in leitura.itens if not i.figura) == 20
    assert [i.y1 < 110 for i in leitura.itens if i.figura] == [True]  # só a tabelinha


def test_ultima_alternativa_no_pe_das_paginas_nao_e_rodape():
    documento = pymupdf.open()
    for n in range(4):
        pagina = documento.new_page(width=595, height=842)
        for k in range(30):
            pagina.insert_text((40, 60 + 12 * k), f"linha {n}{k} do enunciado inventado sobre as nuvens da vila", fontsize=10)
        for k, letra in enumerate("ABCDE"):
            pagina.insert_text((40, 735 + 15 * k), f"{letra} Todos os itens da letra estão certos.", fontsize=10)
        pagina.insert_text((40, 815), "Prefeitura da Vila Azul", fontsize=8)
    linhas = [i.simples.strip() for i in pdf.ler(documento).itens if not i.figura]
    assert linhas.count("E Todos os itens da letra estão certos.") == 4
    assert "Prefeitura da Vila Azul" not in linhas


def test_numero_do_item_no_meio_de_uma_linha():
    """A linha do comando, à esquerda, veio grudada na do item da direita; ou há uma sobra antes do número."""
    junta = _linha(28, 567, 53, "No que toca às nuvens, julgue os itens 99 Se a nuvem for azul, então", -1)
    k, (esquerda, direita) = cebraspe._partir_no_numero([junta], (2, 1, 53, 304, 61, "99"))
    assert (k, esquerda.simples, esquerda.coluna) == (0, "No que toca às nuvens, julgue os itens", 0)
    assert (direita.simples, direita.coluna, direita.x0) == ("99 Se a nuvem for azul, então", 1, 304)
    sobra = _linha(304, 567, 100, "õ69 Identificar as nuvens da vila.", 1)
    assert [p.simples for p in cebraspe._partir_no_numero([sobra], (2, 1, 100, 309, 108, "69"))[1]] == ["69 Identificar as nuvens da vila."]
    assert cebraspe._partir_no_numero([_linha(28, 290, 53, "Em 1999, a nuvem 99 era azul.")], (2, 0, 200, 28, 208, "99")) is None


def test_item_na_ultima_linha_da_coluna_cujo_numero_parecia_o_da_pagina():
    itens = [_linha(47, 280, 740, "A torre é velha."), _linha(47, 280, 771, "O relógio atrasa às terças."), _linha(323, 560, 60, "A nuvem é azul.", 1)]
    numeros = {(2, 0, 740, 28, 748, "6"): 6, (2, 0, 771, 28, 779, "7"): 7, (2, 1, 60, 304, 68, "8"): 8}
    sequencia = cebraspe._com_os_numeros(itens, numeros)
    assert [n for _, n in sequencia if n] == [6, 7, 8]


def test_numero_em_outra_fonte_e_achado_pela_margem():
    itens = [_linha(28, 280, 60, "94 A nuvem é azul.", recuo=0), _linha(28, 280, 90, "95 A torre é velha.", recuo=0), _linha(47, 280, 102, "95 vezes por dia o sino toca."),
             _linha(28, 280, 120, "96 O relógio atrasa.", recuo=0)]  # fmt: skip
    fichas = {(2, 0, 60, 28, 68, "94"): 94, (2, 0, 120, 28, 128, "96"): 96}
    assert cebraspe._numeros_em_outra_fonte(itens, fichas, [94, 95, 96]) == {(2, 0, 90, 28, itens[1].y1, "95"): 95}


def test_figura_que_cobriu_o_numero_do_item_se_divide():
    """A fórmula do item 82 vinha emendada na figura do 81, e o 82 sumia."""
    figura = pdf.Figura(2, 30, 100, 250, 200, 0)
    antes, depois = cebraspe._figuras_com_numero([figura], {(2, 0, 160, 28, 168, "82"): 82})
    assert (antes.y0, antes.y1) == (100, 157) and (depois.y0, depois.y1, depois.x0) == (158, 199, 38)
    assert cebraspe._figuras_com_numero([figura], {(2, 0, 300, 28, 308, "83"): 83}) == [figura]


def test_item_ilegivel_leva_a_imagem_da_prova_impressa():
    documento = pymupdf.open()
    documento.new_page(width=595, height=842).insert_text((47, 108), "A nuvem mede x metros.", fontsize=10)
    questoes_lidas = [{"numero": 7, "enunciado": "A nuvem é azul. Ela mede \ufffd\ufffd metros.", "imagens": []},
                      {"numero": 8, "enunciado": "A torre é velha.", "imagens": []}, {"numero": 9, "enunciado": "[figura 1]", "imagens": ["antiga"]}]  # fmt: skip
    lugares = {7: [_linha(28, 40, 100, "7", pagina=0), _linha(47, 200, 100, "A nuvem é azul.", pagina=0)], 9: [_linha(28, 40, 300, "9", pagina=0)]}
    recortes = []

    def recortar(_, figura):
        recortes.append(figura)
        return f"imagem {len(recortes)}"

    cebraspe._como_impressas(documento, questoes_lidas, lugares, [], {}, recortar, {})
    assert questoes_lidas[0]["enunciado"] == "A nuvem é azul.\nA questão, como está na prova impressa:\n[figura 1]"
    assert questoes_lidas[0]["imagens"] == ["imagem 1"] and questoes_lidas[1]["imagens"] == [] and questoes_lidas[2]["imagens"] == ["imagem 2"]
    assert recortes[0].x0 < 28 and recortes[0].y0 < 100


def _multipla_com_sinais(destino):
    """Cinco questões de múltipla escolha; na 3, as alternativas são desenhos, e só a letra é texto."""
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    for n in range(1, 7):
        x, y = (42, 60 + 240 * (n - 1)) if n <= 3 else (309, 60 + 240 * (n - 4))
        pagina.insert_text((x, y), f"QUESTÃO {n}", fontsize=8)
        pagina.insert_text((x - 5, y + 20), f"Assinale a opção certa sobre a nuvem {n}.", fontsize=10)
        for k, letra in enumerate("ABCDE"):
            pagina.insert_text((x - 5, y + 50 + 25 * k), letra, fontsize=10, fontname="hebo")
            if n == 3:
                pagina.draw_circle((x + 40, y + 47 + 25 * k), 4 + k)
            else:
                pagina.insert_text((x + 9, y + 50 + 25 * k), f"a nuvem {n} tem a cor inventada {k}.", fontsize=10)
    documento.save(destino)
    return destino


def test_questao_com_alternativas_desenhadas_leva_a_imagem(tmp_path):
    recortes = []

    def recortar(documento, figura):
        recortes.append(figura)
        return len(recortes)

    lida = cebraspe.ler_multipla(_multipla_com_sinais(tmp_path / "desenhos.pdf"), recortar=recortar, numeros=range(1, 7))
    por_numero = {q["numero"]: q for q in lida["questoes"]}
    assert sorted(por_numero) == [1, 2, 3, 4, 5, 6]
    assert por_numero[2]["alternativas"][4] == "a nuvem 2 tem a cor inventada 4."
    assert por_numero[3]["enunciado"].endswith("A questão, como está na prova impressa:\n[figura 1]")
    assert por_numero[3]["alternativas"] == [f"Alternativa {letra} da figura" for letra in "ABCDE"]
    figura = recortes[por_numero[3]["imagens"][0] - 1]
    assert figura.y0 > 540 and figura.y1 > 690 and figura.x1 < 310


def test_alternativas_numa_linha_so_e_texto_no_meio_da_frase(tmp_path):
    """"A 1.   B 2.   C 3." na mesma linha; e "...tópico 1 do / texto I, é possível..." não abre um texto novo."""
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    for n in range(1, 7):
        x, y = (42, 60 + 240 * (n - 1)) if n <= 3 else (309, 60 + 240 * (n - 4))
        pagina.insert_text((x, y), f"QUESTÃO {n}", fontsize=8)
        pagina.insert_text((x - 5, y + 20), f"A quantidade de nuvens da vila {n} é igual a", fontsize=10)
        for k, letra in enumerate("ABCDE"):
            lugar = (x - 5 + 45 * k, y + 50) if n % 2 else (x - 5, y + 50 + 30 * k)
            pagina.insert_text(lugar, letra, fontsize=10, fontname="hebo")
            pagina.insert_text((lugar[0] + 14, lugar[1]), f"{k + 1}." if n % 2 else "a que está no tópico 1 do", fontsize=10)
            if not n % 2:
                pagina.insert_text((lugar[0] + 14, lugar[1] + 12), "texto I, é possível ver.", fontsize=10)
    documento.save(tmp_path / "juntas.pdf")
    lida = {q["numero"]: q["alternativas"] for q in cebraspe.ler_multipla(tmp_path / "juntas.pdf", numeros=range(1, 7))["questoes"]}
    assert lida[1] == ["1.", "2.", "3.", "4.", "5."] and lida[5] == lida[1]
    assert [a.replace("\n", " ") for a in lida[4]] == ["a que está no tópico 1 do texto I, é possível ver."] * 5


def test_letra_com_asterisco_no_gabarito_nao_desloca_as_outras():
    class Pagina:
        def get_text(self, tipo="text", sort=False):
            palavras = [str(n) for n in range(51, 71)] + "C E C C E E C C E E *E C C E E C C E C E".split() + "*Gabarito oficial preliminar alterado.".split()
            return [(0, 0, 0, 0, p) for p in palavras] if tipo == "words" else "GABARITOS OFICIAIS DEFINITIVOS"

    respostas = cebraspe.ler_gabarito([Pagina()])["respostas"]
    assert len(respostas) == 20 and (respostas[51], respostas[60], respostas[61], respostas[62], respostas[70]) == ("C", "E", "E", "C", "E")


def _com_pe(tmp_path, *paginas):
    """Um PDF de páginas inventadas: (texto do alto, texto do pé)."""
    caminho = tmp_path / "pe.pdf"
    with pymupdf.open() as doc:
        for alto, pe in paginas:
            pagina = doc.new_page(width=595, height=842)
            pagina.insert_text((60, 40), alto, fontname="helv", fontsize=8)
            pagina.insert_text((60, 400), "1 Um item inventado no meio da folha.", fontname="helv", fontsize=10)
            pagina.insert_text((60, 815), pe, fontname="helv", fontsize=8)
        doc.save(caminho)
    return pymupdf.open(caminho)


@pytest.mark.parametrize(
    "pe, certo",
    [
        ("Cargo 3: Técnico Judiciário - Área: Apoio Inventado - Especialidade: Redes - {n} -", "Técnico Judiciário - Área: Apoio Inventado - Especialidade: Redes"),
        ("Cargo: Técnico Municipal de Teste - Área de Formação 2: Enfermagem - {n} -", "Técnico Municipal de Teste - Enfermagem"),
        ("Disciplina 2: Biologia - {n} -", "Biologia"),
        ("Cargo 7: Técnico Bancário Inventado Caderno GOLF - {n} -", "Técnico Bancário Inventado"),
        ("Cargo: Juiz Inventado da 5.a Região Prova Objetiva (P1) - {n} -", "Juiz Inventado da 5.ª Região"),
        ("Conhecimentos Básicos - {n} -", ""),
        ("Rascunho", ""),
    ],
)
def test_o_cargo_vem_do_pe_das_paginas(tmp_path, pe, certo):
    with _com_pe(tmp_path, *[("UnB/CESPE - TESTE", pe.format(n=n)) for n in (1, 2, 3)]) as doc:
        assert cebraspe.cargo_impresso(doc) == certo


@pytest.mark.parametrize(
    "banca, impresso, certo",
    [
        ("", "Analista Inventado", "Analista Inventado"),
        ("Parte II - cargo 87", "Enfermeiro Inventado", "Enfermeiro Inventado"),
        ("Analista - Área: Apoio", "Analista – Área: Apoio – Especialidade: Redes", "Analista – Área: Apoio – Especialidade: Redes"),
        ("Analista - Área: Administrativa", "Analista – Área: Adm inistrativa", "Analista - Área: Administrativa"),
        ("Conhecimentos Básicos (comum a 7 cargos)", "Analista", "Conhecimentos Básicos (comum a 7 cargos)"),
        ("Médico", "Enfermeiro", "Médico"),
        ("Médico", "", "Médico"),
    ],
)
def test_fica_o_cargo_que_diz_mais(banca, impresso, certo):
    assert cebraspe.melhor_cargo(banca, impresso) == certo


@pytest.mark.parametrize(
    "cargo, gabarito, certo",
    [
        ("Conhecimentos Especï¿½ficos - cargo 4: analista de gestï¿½o ï¿½ ï¿½rea: administraï¿½ï¿½o", "", "Conhecimentos Específicos - cargo 4: analista de gestão área: administração"),
        ("Conhecimentos Básicos (exceto para o cargo 14", "", "Conhecimentos Básicos (exceto para o cargo 14)"),
        ("Conhecimentos específicos - Cargo 4", "Cargo 4: Técnico em Comunicação Inventada", "Técnico em Comunicação Inventada (Conhecimentos específicos)"),
        ("Conhecimentos específicos - Cargo 4", "", "Conhecimentos específicos - Cargo 4"),
        ("Hemoderivados e Biotecnologia –", "", "Hemoderivados e Biotecnologia"),
    ],
)
def test_o_cargo_e_arrumado(cargo, gabarito, certo):
    assert cebraspe.arrumar_cargo(cargo, gabarito) == certo


def test_orgao_e_cargo_anotados_por_concurso():
    assert cebraspe.orgao({"slug": "TJCE2008"}, {"orgaos": [("ESTADO DO CEARÁ", "")]}, "") == ("Tribunal de Justiça do Estado do Ceará - TJ/CE", "TJ/CE")
    assert cebraspe.cargo_do_concurso("MC_13", "MC13_025_30") == "Técnico de Nível Superior – Cargo 30"
    assert cebraspe.cargo_do_concurso("OUTRO", "OUTRO_1") == ""


def _montar(*partes):
    montagem = cebraspe._Montagem(None, 10, lambda *x: "imagem", {"questoes": [], "textos": {}})
    montagem.montar(list(partes))
    return montagem, {q["numero"]: q["enunciado"] for q in montagem.saida["questoes"]}


def test_o_icone_fica_no_lugar_dele_na_frase():
    """A linha partida pelo desenho do botão vem fora de ordem: o pedaço da direita, o desenho e o da esquerda."""
    linhas = [_linha(47, 290, 100, "Para fechar a janela da torre azul, é"), _linha(47, 128, 112, "suficiente clicar"), _linha(143, 290, 111, ", localizado no alto da nuvem."),
              _linha(28, 200, 140, "A pipa é azul.")]  # fmt: skip
    botao, retrato = pdf.Figura(2, 130, 110, 142, 123, 0), pdf.Figura(2, 210, 135, 290, 220, 0)
    assert pdf._ordem([*linhas, botao, retrato], 297.5) == [linhas[0], linhas[1], botao, linhas[2], retrato, linhas[3]]


def test_item_que_para_no_meio_da_frase_continua():
    _, itens = _montar(
        (_linha(28, 34, 100, "7", recuo=0), 7), (_linha(47, 290, 100, "A torre inventada fica no alto do morro e tem a função de"), None),
        (_linha(28, 200, 115, "guardar as pipas da cidade.", recuo=0), None), (_linha(28, 34, 140, "8", recuo=0), 8), (_linha(47, 290, 140, "Compete ao prefeito inventado guardar a pipa do"), None),
        (_linha(28, 200, 152, "Tribunal das Nuvens.", recuo=0), None), (_linha(28, 34, 180, "9", recuo=0), 9), (_linha(47, 290, 180, "A pipa é azul e a nuvem inventada é da cor do"), None),
        (_linha(28, 290, 200, "Com base no texto, julgue os itens a seguir.", recuo=0), None), (_linha(28, 34, 220, "10", recuo=0), 10), (_linha(47, 200, 220, "A nuvem é branca."), None),
    )  # fmt: skip
    assert itens[7].endswith("a função de guardar as pipas da cidade.") and itens[8].endswith("a pipa do Tribunal das Nuvens.")
    assert itens[9].endswith("da cor do"), "um comando não é o resto do item"


def test_item_com_pedaco_de_formula_no_meio_e_marcado():
    montagem, _ = _montar(
        (_linha(28, 34, 100, "7", recuo=0), 7), (_linha(47, 290, 100, "A altura da pipa inventada, em metros, é dada pela"), None),
        (pdf.Linha(2, 120, 95, 126, 105, "__3__", "3", 10, False, 0, 92), None), (_linha(28, 200, 115, "razão entre as duas nuvens.", recuo=0), None), (_linha(28, 34, 140, "8", recuo=0), 8),
        (_linha(47, 200, 140, "A pipa é azul."), None),
    )  # fmt: skip
    assert montagem.fora_do_lugar == {7: "A altura da pipa inventada, em metros, é dada pela […]"}


def test_fundo_da_pagina_em_faixas_nao_e_figura():
    faixas = [pymupdf.Rect(12, 40 + 25 * n, 583, 65 + 25 * n) for n in range(30)]
    linhas = [pymupdf.Rect(28, 60 + 20 * n, 290, 70 + 20 * n) for n in range(20)]
    folha = pymupdf.Rect(0, 0, 595, 842)
    assert pdf._sem_o_fundo_em_faixas(faixas, linhas, folha) == ([], pymupdf.Rect(12, 40, 583, 790))
    assert pdf._sem_o_fundo_em_faixas(faixas[:3], linhas, folha) == (faixas[:3], None), "uma figura cortada em três faixas continua"


def test_grafico_que_faz_parte_do_fundo_continua_figura():
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    linhas = [pymupdf.Rect(28, y, 290, y + 10) for y in (60, 75, 90, 300, 315, 600, 615)]
    pagina.draw_circle((150, 200), 60, color=(0, 0, 0), width=4)
    assert pdf._desenhos_do_fundo(pagina, pymupdf.Rect(12, 40, 583, 790), linhas) == [pymupdf.Rect(28, 101, 290, 299)], "o vão em branco não é figura"


def test_a_linha_do_meio_e_a_faixa_do_titulo_nao_juntam_as_colunas_numa_figura():
    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.draw_rect((28, 48, 567, 72), color=(0, 0, 0), fill=(0.3, 0.3, 0.3))
    pagina.insert_text((200, 64), "CONHECIMENTOS ESPECÍFICOS", fontsize=10, color=(1, 1, 1))
    pagina.draw_rect((297, 74, 298, 400), color=None, fill=(0, 0, 0))
    for n in range(4):
        pagina.draw_line((310, 75 + 20 * n), (560, 75 + 20 * n))
        pagina.draw_line((310 + 80 * n, 75), (310 + 80 * n, 135))
    tracos, desenhos = pdf._tracos_e_desenhos(pagina, 842)
    (tabela,) = pdf._figuras(pagina, desenhos, tracos, 842)
    assert tabela.x0 > 300 and tabela.y0 > 72 and tabela.y1 < 140


_POEMA = ["A nuvem inventada subiu a torre e viu a praça inteira, com os seus cadernos azuis e as suas",
          "gavetas verdes, enquanto o prefeito contava as caixas uma por uma, sem nunca chegar ao fim da conta,",
          "porque a cada noite a chuva inventada trazia mais uma caixa, e a cada manhã alguém a levava embora,",
          "e assim a cidade nunca soube quantos cadernos havia, nem quantos ainda haveria de guardar um dia."]


def _prova_de_multipla(destino, blocos):
    """Uma página por bloco: ("texto", título, linhas) ou ("questão", número, enunciado)."""
    d = pymupdf.open()
    p, y = d.new_page(), 60
    for linha in ("Marque, para cada questão, a única opção correta, e use a folha de respostas.", "PROVA OBJETIVA"):
        p.insert_text((60, y), linha, fontname="tiro", fontsize=10)
        y += 16
    for tipo, nome, resto in blocos:
        if y > 560:
            p, y = d.new_page(), 60
        y += 12
        if tipo == "texto":
            p.insert_text((40, y), nome, fontname="tibo", fontsize=10)
            for linha in resto:
                y += 13
                p.insert_text((40, y), linha, fontname="tiro", fontsize=10)
        else:
            p.insert_text((46, y), f"QUESTÃO {nome}", fontname="hebo", fontsize=7)
            y += 14
            p.insert_text((40, y), resto, fontname="tiro", fontsize=10)
            for letra in "ABCDE":
                y += 13
                p.insert_text((40, y), letra, fontname="hebo", fontsize=9)
                p.insert_text((58, y), f"a resposta {letra} da questão {nome}.", fontname="tiro", fontsize=10)
        y += 14
    d.save(destino)
    return destino


def _textos_de(lida):
    return {q["numero"]: lida["textos"][q["texto"]][0] if q["texto"] else None for q in lida["questoes"]}


@pytest.mark.parametrize("titulo", ["Texto CG1A1AAA", "Texto I - para as questões 1 e 2", "This text refers to questions from 1 through 2."])
def test_o_texto_de_antes_da_primeira_questao_nao_se_perde(tmp_path, titulo):
    blocos = [("texto", titulo, _POEMA), ("questão", 1, "De acordo com o texto, a nuvem inventada"), ("questão", 2, "No texto, a palavra “torre” indica"),
              ("questão", 3, "A soma de dois cadernos com três cadernos é igual a"), ("questão", 4, "O triplo de sete caixas é igual a")]  # fmt: skip
    lida = cebraspe.ler_multipla(_prova_de_multipla(tmp_path / "prova.pdf", blocos), numeros=[1, 2, 3, 4])
    textos = _textos_de(lida)
    assert "A nuvem inventada subiu a torre" in textos[1] and textos[2] == textos[1]
    assert textos[4] is None
    assert "nuvem inventada subiu" not in lida["questoes"][0]["enunciado"]


def test_o_texto_vale_ate_a_questao_de_logo_depois_que_o_cita_pelo_nome(tmp_path):
    outro = [linha.replace("nuvem", "pipa") for linha in _POEMA]
    blocos = [("texto", "Texto I - para a questão 1", _POEMA), ("questão", 1, "Com relação ao texto I, a nuvem inventada"), ("texto", "Texto II - para a questão 2", outro),
              ("questão", 2, "Com relação ao texto II, a pipa inventada"), ("questão", 3, "Assinale a opção com um trecho do texto II."), ("questão", 4, "O triplo de sete caixas é igual a")]  # fmt: skip
    textos = _textos_de(cebraspe.ler_multipla(_prova_de_multipla(tmp_path / "prova.pdf", blocos), numeros=[1, 2, 3, 4]))
    assert "A nuvem inventada" in textos[1] and "A pipa inventada" in textos[2]
    assert textos[3] == textos[2] and textos[4] is None


def test_textos_de_nomes_romanos_no_mesmo_titulo():
    achado = cebraspe._TEXTO_PARA.match("Textos V e VI – para as questões de 10 a 15")
    assert (achado["nome"], achado["quais"]) == ("V e VI", "de 10 a 15")
    assert cebraspe._TEXTO_PARA.match("Figura e texto para as questões 31 e 32")["quais"] == "31 e 32"
    assert cebraspe._TEXTO_PARA.match("Texto para las cuestiones 61 e 62")["quais"] == "61 e 62"
    assert not cebraspe._TEXTO_PARA.match("O texto serve para as questões de saúde da cidade inventada.")


def _caderno_de_itens(destino, capa=(), itens=range(1, 31), comando=lambda n: None):
    """Caderno simples de certo ou errado: `comando(n)` é o que vem antes do item n (linhas), ou None."""
    d = pymupdf.open()
    p, y = d.new_page(), 90
    for linha in capa:
        p.insert_text((40, y), linha, fontname="tiro", fontsize=10)
        y += 12
    y += 14
    for n in itens:
        y += 14 if comando(n) else 0
        for linha in comando(n) or ():
            p.insert_text((40, y), linha, fontname="tiro", fontsize=10)
            y += 12
        p.insert_text((40, y), str(n), fontname="hebo", fontsize=9)
        p.insert_text((58, y), f"O caderno inventado de número {n} ficou guardado na gaveta azul da torre.", fontname="tiro", fontsize=10)
        y += 24
        if y > 720:
            p, y = d.new_page(), 90
    d.save(destino)
    return destino


def test_gabarito_so_da_parte_especifica_e_caderno_com_as_duas(tmp_path):
    """Os itens 1 a 20 não estão no gabarito: eles não viram texto de apoio do item 21."""
    comando = {1: ["Acerca da parte básica inventada, julgue os itens a seguir."], 21: ["Acerca da parte específica inventada, julgue os itens seguintes."]}
    caderno = _caderno_de_itens(tmp_path / "prova.pdf", comando=comando.get)
    lida = cebraspe.ler_prova(caderno, list(range(21, 31)))
    assert [q["numero"] for q in lida["questoes"]] == list(range(21, 31))
    assert [t for t, _ in lida["textos"].values()] == ["Acerca da parte específica inventada, julgue os itens seguintes."]


def test_caderno_que_comeca_mesmo_no_21(tmp_path):
    comando = {21: ["Acerca da parte específica inventada, julgue os itens seguintes."]}
    lida = cebraspe.ler_prova(_caderno_de_itens(tmp_path / "prova.pdf", itens=range(21, 41), comando=comando.get), list(range(21, 41)))
    assert [q["numero"] for q in lida["questoes"]] == list(range(21, 41)) and len(lida["textos"]) == 1


def test_a_capa_vai_ate_a_ultima_linha_dela(tmp_path):
    capa = ["Para as devidas marcações, use a folha de respostas, único documento válido para a correção da sua prova.",
            "Eventuais espaços livres que constarem deste caderno poderão ser utilizados para rascunhos etc.",
            "Texto 1A1AAA", "A nuvem inventada subiu a torre e viu a praça inteira, com os seus cadernos azuis."]  # fmt: skip
    caderno = _caderno_de_itens(tmp_path / "prova.pdf", capa=capa, comando={1: ["Com base no texto 1A1AAA, julgue os itens a seguir."]}.get)
    conteudo = next(iter(cebraspe.ler_prova(caderno, list(range(1, 31)))["textos"].values()))[0]
    assert "rascunhos" not in conteudo and "folha de respostas" not in conteudo
    assert "Texto 1A1AAA" in conteudo and "A nuvem inventada subiu a torre" in conteudo


def test_colunas_separadas_fora_do_centro_da_folha(tmp_path):
    """A coluna da esquerda passa um pouco do meio da folha, e a da direita começa logo depois: as linhas dos dois lados não se
    misturam, e cada item fica com o texto dele."""
    d = pymupdf.open()
    p = d.new_page()  # 595 de largura: o meio é 297
    y = 60
    p.insert_text((37, y), "Acerca do texto inventado da esquerda, com a coruja da torre e", fontname="tiro", fontsize=10)
    p.insert_text((37, y + 12), "os cadernos azuis, julgue os itens.", fontname="tiro", fontsize=10)
    p.insert_text((325, y), "Acerca do texto inventado da direita, julgue os itens.", fontname="tiro", fontsize=10)
    for k in range(12):
        y = 100 + 50 * k
        for x, n in ((37, k + 1), (325, k + 13)):
            p.insert_text((x, y), str(n), fontname="hebo", fontsize=9)
            p.insert_text((x + 18, y), f"A coruja de número {n} guardou os cadernos azuis na gaveta" + (" da torre" if x == 37 else ""), fontname="tiro", fontsize=10)
            p.insert_text((x + 18, y + 12), "e ficou olhando a praça vazia.", fontname="tiro", fontsize=10)
    d.save(tmp_path / "prova.pdf")
    lida = cebraspe.ler_prova(tmp_path / "prova.pdf", list(range(1, 25)))
    textos = {q["numero"]: lida["textos"][q["texto"]][0] for q in lida["questoes"]}
    assert len(textos) == 24
    assert all(("da esquerda" if n <= 12 else "da direita") in t for n, t in textos.items())
    assert all(q["enunciado"].count("coruja") == 1 for q in lida["questoes"])


def _verso(texto, x, y, tamanho=10.0):
    return pdf.Linha(0, x, y, x + 5 * len(texto), y + tamanho, texto, texto, tamanho, False, coluna=0, recuo=x - 60)


def test_poema_em_duas_colunas_le_primeiro_os_versos_da_esquerda():
    """Os números das linhas (1, 4, 7 e, ao lado, 13, 16, 19) dizem onde começa cada coluna do poema."""
    esquerda = [_verso(f"verso azul {n}", 60, 100 + 12 * n) for n in range(9)]
    direita = [_verso(f"verso verde {n}", 190, 100 + 12 * n) for n in range(9)]
    numeros = [_verso(str(1 + 3 * n), 45, 100 + 36 * n, 6.0) for n in range(3)] + [_verso(str(13 + 3 * n), 175, 100 + 36 * n, 6.0) for n in range(3)]
    fila = sorted([*esquerda, *direita, *numeros], key=lambda l: (l.y0, l.x0))
    montagem = type("Montagem", (), {"corpo": 10})()
    lidas = [l.simples for l in cebraspe._Montagem._poema_em_duas_colunas(montagem, fila) if l.simples.startswith("verso")]
    assert lidas == [f"verso azul {n}" for n in range(9)] + [f"verso verde {n}" for n in range(9)]


@pytest.mark.parametrize("texto, sobra", [("002_04", True), ("Espaço livre", True), ("– 12 –", True), ("RASCUNHO", True),
                                          ("O espaço livre da praça", False), ("2004", False)])  # fmt: skip
def test_sobras_da_folha_nao_entram_nos_itens(texto, sobra):
    assert (cebraspe._SOBRA.match(texto) is not None) is sobra


def test_instrucao_da_prova_discursiva_e_reconhecida():
    assert cebraspe._DISCURSIVA.search("Nesta prova, faça o que se pede, usando o espaço para rascunho.")
    assert not cebraspe._DISCURSIVA.search("Julgue os itens a seguir, relativos à prova inventada.")
