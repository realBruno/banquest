"""Trazer provas lidas dos sites das bancas, com um concurso inventado em PDF.

Critérios de importar.md cobertos aqui, na importação em lote: 3, 4, 5, 6, 9, 10 e 11.
"""

import fcntl
import json
import subprocess
import sys
from pathlib import Path

import pytest

from programa.fontes import fgv
from programa.regras import arvore, bancas, classificador, questoes
from programa.regras.banco import gravacao
from testes import fabrica, prova_em_pdf

PROJETO = Path(__file__).resolve().parent.parent
CARGOS = (("ANALISTA DE NUVENS", "Analista de Nuvens"), ("FISCAL DE VENTOS", "Fiscal de Ventos"))


def montar(destino, escaneada=True, titulo="Concurso Público para a Prefeitura de Vila Inventada", **gabarito):
    """Pasta de fontes com um concurso inventado já baixado: duas provas iguais de cargos diferentes,
    uma escaneada (sem texto) e o gabarito definitivo dos dois cargos. Depois, lê tudo."""
    fontes = destino / "fontes"
    pdfs = fontes / "fgv" / "pdf" / "vila26"
    pdfs.mkdir(parents=True)
    lista = []
    for k, (rodape, cargo) in enumerate(CARGOS, 1):
        nome = f"cns{k:03d}-tipo-1.pdf"
        prova_em_pdf.prova(pdfs / nome, cargo=rodape)
        lista.append({"cargo": cargo, "data": "2026-05-10", "arquivo": f"pdf/vila26/{nome}", "baixado": True})
    if escaneada:
        prova_em_pdf.so_imagem(pdfs / "cns009-tipo-1.pdf")
        lista.append({"cargo": "Guarda de Faróis", "data": "2026-05-10", "arquivo": "pdf/vila26/cns009-tipo-1.pdf", "baixado": True})
    prova_em_pdf.gabarito(pdfs / "gabarito.pdf", cargos=[c for _, c in CARGOS], **gabarito)
    concurso = {
        "slug": "vila26", "titulo": titulo, "banca": "FGV", "provas": lista,
        "gabaritos": [{"tipo": "definitivo", "data": "2026-06-01", "arquivo": "pdf/vila26/gabarito.pdf", "baixado": True}],
    }  # fmt: skip
    (fontes / "fgv" / "concursos").mkdir()
    (fontes / "fgv" / "concursos" / "vila26.json").write_text(json.dumps(concurso), encoding="utf8")
    fgv.preparar(fontes, avisar=lambda m: None, processos=1)
    return fontes


def modelo_inventado(con):
    """Classificador que aprendeu com questões inventadas: português de crônica e matemática de nuvens."""
    with gravacao(con):
        portugues = arvore.garantir(con, None, "Língua Portuguesa")[0]
        interpretacao = arvore.garantir(con, portugues, "Interpretação de texto")[0]
        matematica = arvore.garantir(con, None, "Matemática das Nuvens")[0]
        regra = arvore.garantir(con, matematica, "Regra de três")[0]
    modelo = classificador.Classificador()
    for r in con.execute("SELECT id, pai, nome FROM no"):
        modelo.nome[r["id"]], modelo.pai[r["id"]] = r["nome"], r["pai"]
    for k in range(25):
        modelo.aprender(interpretacao, classificador.palavras(f"Segundo o texto da crônica, a palavra da frase {k} do parágrafo"))
        modelo.aprender(regra, classificador.palavras(f"Uma nuvem despeja litros de chuva em minutos; mantido o ritmo {k}"))
    return modelo, interpretacao, regra


@pytest.fixture(scope="module")
def fontes(tmp_path_factory):
    return montar(tmp_path_factory.mktemp("concurso"), anuladas=(20,))


@pytest.fixture
def trazido(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    return bancas.trazer(con, pasta, fontes, "fgv", modelo=modelo)


def _questao(con, numero, cargo="Analista de Nuvens"):
    codigo = con.execute(
        "SELECT qp.questao FROM questao_prova qp JOIN prova p ON p.id = qp.prova WHERE p.cargo = ? AND qp.numero = ?",
        (cargo, numero),
    ).fetchone()[0]
    return questoes.carregar(con, codigo)


def test_provas_entram_sem_conferencia(con, trazido):
    resumo, _ = trazido
    assert resumo["provas"] == 2 and resumo["questoes"] == 40 and resumo["provas_de_fora"] == 1
    linhas = con.execute("SELECT * FROM prova ORDER BY id").fetchall()
    assert [r["cargo"] for r in linhas] == ["Analista de Nuvens", "Fiscal de Ventos"]
    assert all(r["conferida"] == 0 and r["banca"] == "FGV" and r["ano"] == 2026 and r["gabarito"] == "definitivo" for r in linhas)
    assert linhas[0]["orgao"] == "Prefeitura de Vila Inventada"
    assert linhas[0]["nome"] == "VILA 2026 – Analista de Nuvens"
    assert linhas[0]["externa"] == "fgv:pdf/vila26/cns001-tipo-1.pdf"


def test_respostas_vem_do_tipo_1(con, trazido):
    certo = prova_em_pdf.gabarito_certo()
    for n in (1, 6, 25, 40):
        assert _questao(con, n)["resposta"] == certo[n]


def test_questao_igual_em_dois_cargos_e_uma_so(con, trazido):
    """Critério 10: uma questão só, ligada às duas provas."""
    assert trazido[0]["reaproveitadas"] == 40
    assert _questao(con, 7)["codigo"] == _questao(con, 7, "Fiscal de Ventos")["codigo"]
    assert con.execute("SELECT count(*) FROM questao_prova").fetchone()[0] == 80


def test_texto_associado_e_um_so_e_corrigir_muda_nas_cinco(con, trazido):
    """Critério 3."""
    textos = {_questao(con, n)["texto"]["id"] for n in range(1, 6)}
    assert len(textos) == 1 and _questao(con, 6)["texto"] is None
    q = _questao(con, 1)
    corrigido = q["texto"]["conteudo"].replace("nove horas", "dez horas")
    questoes.alterar(con, q["codigo"], {**q, "texto": {**q["texto"], "conteudo": corrigido}})
    assert all("dez horas" in _questao(con, n)["texto"]["conteudo"] for n in range(1, 6))


def test_anulada_entra_sem_resposta(con, trazido):
    """Critério 5: a anulada não tem resposta (e por isso não aceita resposta nem entra nos percentuais)."""
    q = _questao(con, 20)
    assert q["situacao"] == "anulada" and q["resposta"] is None


def test_escaneada_fica_de_fora_e_o_relatorio_diz_por_que(con, trazido):
    """Critério 6, no lote: a prova sem texto não entra e é apontada."""
    _, relatorio = trazido
    assert ("pdf/vila26/cns009-tipo-1.pdf", ["o PDF não tem texto (parece escaneado)"]) in relatorio
    assert not con.execute("SELECT 1 FROM prova WHERE externa LIKE '%cns009%'").fetchone()


def test_figura_vira_imagem_guardada(con, pasta, trazido):
    q = _questao(con, 6)
    assert "[figura 1]" in q["enunciado"] and len(q["imagens"]) == 1
    assert (pasta / "imagens" / q["imagens"][0]["arquivo"]).is_file() or any(pasta.rglob(q["imagens"][0]["arquivo"]))


def test_classifica_por_materia_e_assunto_e_cria_as_partes(con, trazido):
    interpretacao = con.execute("SELECT id FROM no WHERE nome = 'Interpretação de texto'").fetchone()[0]
    regra = con.execute("SELECT id FROM no WHERE nome = 'Regra de três'").fetchone()[0]
    assert _questao(con, 3)["no"] == interpretacao
    assert _questao(con, 30)["no"] == regra
    resumo, _ = trazido
    assert resumo["classificadas"] + resumo["so_materia"] + resumo["na_fila"] == 40
    partes = [r[0] for r in con.execute("SELECT nome FROM parte WHERE prova = 1 ORDER BY ordem")]
    assert partes == ["Língua Portuguesa", "Matemática das Nuvens"]


def test_nao_traz_a_mesma_prova_duas_vezes(con, pasta, fontes, trazido):
    """Critério 9, no lote: a prova que já entrou é reconhecida e fica como está."""
    resumo, _ = bancas.trazer(con, pasta, fontes, "fgv", modelo=modelo_inventado(con)[0])
    assert resumo["ja_estavam"] == 2 and resumo["provas"] == 0
    assert con.execute("SELECT count(*) FROM prova").fetchone()[0] == 2


def test_falha_no_meio_nao_deixa_nada(con, pasta, fontes, monkeypatch):
    """Critério 11."""
    modelo, _, _ = modelo_inventado(con)
    original = bancas.impressao
    vezes = []

    def quebra(*argumentos):
        vezes.append(1)
        if len(vezes) == 30:
            raise RuntimeError("falha inventada no meio da gravação")
        return original(*argumentos)

    monkeypatch.setattr(bancas, "impressao", quebra)
    with pytest.raises(RuntimeError):
        bancas.trazer(con, pasta, fontes, "fgv", modelo=modelo)
    for tabela in ("prova", "questao", "texto_associado", "parte", "questao_prova"):
        assert con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0] == 0, tabela
    monkeypatch.undo()
    assert bancas.trazer(con, pasta, fontes, "fgv", modelo=modelo)[0]["provas"] == 2


def test_gabarito_sem_a_17_deixa_ela_de_fora_e_aponta(con, pasta, tmp_path):
    """Critério 4, no lote: a 17 não entra sem resposta, e o relatório diz qual é."""
    fontes = montar(tmp_path, escaneada=False, faltando=(17,))
    resumo, relatorio = bancas.trazer(con, pasta, fontes, "fgv", modelo=modelo_inventado(con)[0])
    assert resumo["provas"] == 2 and resumo["questoes"] == 39
    assert "questão 17: o gabarito não tem resposta para ela" in dict(relatorio)["pdf/vila26/cns001-tipo-1.pdf"]
    numeros = {r[0] for r in con.execute("SELECT numero FROM questao_prova")}
    assert 17 not in numeros and len(numeros) == 39


EXAME = "Conselho Federal de Nuvens (CFN) - Exame de Suficiência nº 1/2026"


def test_questao_com_formula_ilegivel_fica_de_fora_e_aponta():
    """Fração ou fórmula que o PDF não deixa ler ("Metade de � é igual a..." ou "8𝑎ଷ−27"): a questão
    não entra, e o relatório diz por quê. As outras da prova entram."""
    questoes = [{"numero": n, "secao": "", "enunciado": f"Quanto é {n} mais {n}?", "alternativas": ["1", "2", "3", "4", "5"],
                 "imagens": [], "imagens_alternativas": {}, "texto": None} for n in range(1, 21)]  # fmt: skip
    questoes[3]["enunciado"] = "Metade de \ufffd é igual a \ufffd de outra fração. O valor dessa outra fração é"
    questoes[7]["alternativas"][2] = "8𝑎ଷ−27"
    lida = {"com_texto": True, "ano": 2026, "questoes": questoes,
            "gabarito": {"tipo": None, "respostas": {str(n): "A" for n in range(1, 21)}}}  # fmt: skip
    aceitas, problemas = bancas.conferir(lida)
    assert sorted(q["numero"] for q in aceitas) == [n for n in range(1, 21) if n not in (4, 8)]
    assert problemas == ["questão 4: tem fórmula ou símbolo que o PDF não deixa ler",
                         "questão 8: tem fórmula ou símbolo que o PDF não deixa ler"]  # fmt: skip


def test_exame_que_nao_e_concurso_nao_e_lido(tmp_path):
    fontes = montar(tmp_path, escaneada=False, titulo=EXAME)
    assert not bancas.lidas(fontes, "fgv")


def test_exame_que_nao_e_concurso_nao_entra_nos_dados(con, pasta, tmp_path):
    """Uma prova lida antes da regra (como as do CFC) também fica de fora, e o relatório diz por quê."""
    fontes = montar(tmp_path, escaneada=False)
    for caminho in bancas.lidas(fontes, "fgv"):
        lida = json.loads(caminho.read_text(encoding="utf8"))
        caminho.write_text(json.dumps({**lida, "concurso": EXAME}), encoding="utf8")
    resumo, relatorio = bancas.trazer(con, pasta, fontes, "fgv", modelo=modelo_inventado(con)[0])
    assert resumo["provas"] == 0 and resumo["provas_de_fora"] == 2
    assert dict(relatorio)["pdf/vila26/cns001-tipo-1.pdf"] == ["não é concurso (exame de suficiência ou da OAB)"]
    assert con.execute("SELECT count(*) FROM prova").fetchone()[0] == 0


def test_gabarito_do_cargo_vale_pelo_nome_da_pagina_quando_o_do_pdf_engana(tmp_path):
    """O rodapé do PDF ("Oficial da Nuvem – Meteorologista") lembra mais o cabeçalho de outro cargo
    ("Aluno Oficial Nuvem"); o nome da página é o do seu cabeçalho. A prova fica com o do seu cargo."""
    fontes = tmp_path / "fontes"
    pdfs = fontes / "fgv" / "pdf" / "nuvem26"
    pdfs.mkdir(parents=True)
    prova_em_pdf.prova(pdfs / "cns401-tipo-1.pdf", cargo="Oficial da Nuvem – Meteorologista")
    prova_em_pdf.prova(pdfs / "ns101-tipo-1.pdf", cargo="Aluno Oficial Nuvem")
    pagina = "Aluno Oficial De Saúde Nuvem - Oficiais Meteorologistas - Meteorologia"
    prova_em_pdf.gabarito(pdfs / "gabarito.pdf", cargos=["Aluno Oficial Nuvem", "Aluno Oficial De Saúde Nuvem- Oficiais Meteorologistas - Meteorologia"],
                          deslocar_cargo={"Aluno Oficial Nuvem": 2})  # fmt: skip
    concurso = {"slug": "nuvem26", "titulo": "Concurso Público para a Polícia das Nuvens", "banca": "FGV",
                "provas": [{"cargo": pagina, "data": "2026-05-10", "arquivo": "pdf/nuvem26/cns401-tipo-1.pdf", "baixado": True},
                           {"cargo": "Aluno Oficial Nuvem", "data": "2026-05-10", "arquivo": "pdf/nuvem26/ns101-tipo-1.pdf", "baixado": True}],
                "gabaritos": [{"tipo": "definitivo", "data": "2026-06-01", "arquivo": "pdf/nuvem26/gabarito.pdf", "baixado": True}]}  # fmt: skip
    (fontes / "fgv" / "concursos").mkdir()
    (fontes / "fgv" / "concursos" / "nuvem26.json").write_text(json.dumps(concurso), encoding="utf8")
    fgv.preparar(fontes, avisar=lambda m: None, processos=1)
    lida = json.loads(fgv._destino_da_lida(fontes / "fgv", "pdf/nuvem26/cns401-tipo-1.pdf").read_text(encoding="utf8"))
    certo = prova_em_pdf.gabarito_certo()
    assert {n: lida["gabarito"]["respostas"][str(n)] for n in (1, 2, 3)} == {n: certo[n] for n in (1, 2, 3)}
    outra = json.loads(fgv._destino_da_lida(fontes / "fgv", "pdf/nuvem26/ns101-tipo-1.pdf").read_text(encoding="utf8"))
    assert outra["gabarito"]["respostas"]["1"] == "ABCDE"[("ABCDE".index(certo[1]) + 2) % 5]  # o "Aluno Oficial Nuvem" fica com o seu


def test_ler_de_novo_so_le_as_novas(fontes):
    assert fgv.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


def test_classificador_incerto_manda_para_a_fila():
    modelo = classificador.Classificador()
    modelo.nome, modelo.pai = {1: "Céu", 2: "Mar"}, {1: None, 2: None}
    for k in range(25):
        modelo.aprender(1, classificador.palavras(f"nuvem estrela lua {k}"))
        modelo.aprender(2, classificador.palavras(f"onda peixe sal {k}"))
    certas = [{"enunciado": "A nuvem cobre a lua e a estrela.", "alternativas": ["sim", "não"], "secao": ""}]
    duvida = [{"enunciado": "Qual é a cor do farol inventado?", "alternativas": ["azul", "verde"], "secao": ""}]
    assert bancas.classificar_prova(modelo, certas)[0][0] == 1
    no, materia, chance = bancas.classificar_prova(modelo, duvida)[0]
    assert no is None and chance < bancas.LIMIAR_MATERIA


def _tres_materias():
    modelo = classificador.Classificador()
    modelo.nome = {1: "Direito Processual Civil", 2: "Direito Processual do Trabalho", 3: "Informática", 4: "Recursos"}
    modelo.pai = {1: None, 2: None, 3: None, 4: 2}
    for k in range(400):
        modelo.aprender(1, classificador.palavras(f"recurso prazo juiz sentença réu {k}"))
        modelo.aprender(3, classificador.palavras(f"planilha teclado arquivo célula {k}"))
    for k in range(25):
        modelo.aprender(4, classificador.palavras(f"recurso prazo juiz vara trabalhista {k}"))
    return modelo


def _da_secao(secao, *enunciados):
    return [{"enunciado": e, "alternativas": ["sim", "não"], "secao": secao} for e in enunciados]


def test_o_titulo_impresso_na_prova_vale_mais_que_as_palavras():
    modelo = _tres_materias()
    enunciados = ["O recurso tem prazo.", "O juiz lê a sentença.", "O réu perde o prazo.", "O juiz ouve o réu."]
    assert [m for _, m, _ in bancas.classificar_prova(modelo, _da_secao("CONHECIMENTOS ESPECÍFICOS", *enunciados))] == [1] * 4
    saida = bancas.classificar_prova(modelo, _da_secao("Noções de Direito Processual do Trabalho", *enunciados))
    assert [(m, chance) for _, m, chance in saida] == [(2, 1.0)] * 4
    assert {no for no, _, _ in saida} <= {2, 4}


def test_a_pergunta_da_lingua_nao_vai_pelo_assunto_do_texto():
    modelo = _tres_materias()
    modelo.nome[5], modelo.pai[5] = "Língua Portuguesa", None
    questoes = _da_secao("CONHECIMENTOS BÁSICOS", "O recurso tem prazo.", "O juiz lê a sentença.", "Na sentença do juiz, a palavra “réu” (R.4) está empregada como adjetivo.")
    assert [m for _, m, _ in bancas.classificar_prova(modelo, questoes)] == [1, 1, 5]


def test_o_titulo_nao_vale_para_a_parte_seguinte_que_ficou_sem_titulo():
    modelo = _tres_materias()
    outras = ["O teclado e a planilha.", "A célula da planilha.", "O arquivo da planilha."]
    questoes = _da_secao("Direito Processual do Trabalho", "O recurso tem prazo.", "O juiz lê a sentença.", *outras)
    assert [m for _, m, _ in bancas.classificar_prova(modelo, questoes)] == [2, 2, 3, 3, 3]
    assert [m for _, m, _ in bancas.classificar_prova(modelo, questoes[:4])] == [2] * 4  # duas só não provam nada
    assert questoes[-1]["secao"] == "Direito Processual do Trabalho"  # o título continua na prova


def test_classificador_aprende_com_o_banco_e_usa_o_titulo_da_secao(con):
    with gravacao(con):
        ceu = arvore.garantir(con, None, "Céu")[0]
        mar = arvore.garantir(con, None, "Mar")[0]
    fabrica.prova(con, lista=[fabrica.questao(n, enunciado=f"A nuvem {n} cobre a lua e a estrela.") for n in range(1, 26)], no=ceu)
    fabrica.prova(con, lista=[fabrica.questao(n, enunciado=f"A onda {n} leva o peixe e o sal.") for n in range(1, 26)], no=mar)
    modelo = classificador.Classificador.do_banco(con)
    assert modelo.sugerir("A estrela some atrás da nuvem.")[0] == ceu
    assert modelo.sugerir("Qual é a cor do farol inventado?", secao="Conhecimentos do Mar")[0] == mar


def test_comando_recusa_com_o_programa_aberto(tmp_path):
    pasta = tmp_path / "dados"
    pasta.mkdir()
    with open(pasta / "programa.trava", "a+") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
        saida = subprocess.run([sys.executable, "-m", "programa.trazer_provas", "fgv", "--dados", str(pasta), "--fontes", str(tmp_path)],
                               cwd=PROJETO, capture_output=True, text=True, timeout=60)  # fmt: skip
    assert saida.returncode == 1 and "O programa está aberto" in saida.stderr


# Atualizar as provas que já estão nos dados


def _como_a_leitura_antiga(con, numero=6, **mudar):
    """A questão como uma leitura antiga a teria trazido: sem a figura (e com o que mais mudar)."""
    q = _questao(con, numero)
    enunciado = "\n".join(x for x in q["enunciado"].split("\n") if x != "[figura 1]")
    with gravacao(con):
        con.execute("DELETE FROM imagem WHERE questao = ?", (q["codigo"],))
        con.execute("UPDATE questao SET enunciado = ? WHERE codigo = ?", (enunciado, q["codigo"]))
        for campo, valor in mudar.items():
            con.execute(f"UPDATE questao SET {campo} = ? WHERE codigo = ?", (valor, q["codigo"]))
    return q


def test_atualizar_poe_a_figura_que_faltava(con, pasta, fontes, trazido):
    completa = _como_a_leitura_antiga(con)
    with gravacao(con):
        con.execute("INSERT INTO comentario (questao, texto, alterada_em) VALUES (?, 'Meu comentário.', '2026-12-01T10:00:00')",
                    (completa["codigo"],))  # fmt: skip
    assert _questao(con, 6)["imagens"] == []
    resumo, relatorio = bancas.atualizar_figuras(con, pasta, fontes, "fgv")
    assert resumo == {"provas": 1, "questoes": 1, "imagens": 1, "mudadas_por_voce": 0, "diferentes": 0} and relatorio == []
    q = _questao(con, 6)
    assert q["enunciado"] == completa["enunciado"] and len(q["imagens"]) == 1
    assert (q["resposta"], q["no"], q["alterada_em"]) == (completa["resposta"], completa["no"], completa["criada_em"])
    assert con.execute("SELECT texto FROM comentario WHERE questao = ?", (q["codigo"],)).fetchone()[0] == "Meu comentário."
    # A mesma questão vale para os dois cargos: o outro também vê a figura.
    assert len(_questao(con, 6, "Fiscal de Ventos")["imagens"]) == 1
    marca = con.execute("SELECT impressao FROM questao WHERE codigo = ?", (q["codigo"],)).fetchone()[0]
    assert marca == bancas.impressao("multipla", q["enunciado"], [a["texto"] for a in q["alternativas"]])


def test_atualizar_duas_vezes_nao_muda_mais_nada(con, pasta, fontes, trazido):
    _como_a_leitura_antiga(con)
    bancas.atualizar_figuras(con, pasta, fontes, "fgv")
    resumo, _ = bancas.atualizar_figuras(con, pasta, fontes, "fgv")
    assert resumo["questoes"] == 0 and len(_questao(con, 6)["imagens"]) == 1


def test_atualizar_nao_mexe_na_questao_que_voce_mudou(con, pasta, fontes, trazido):
    _como_a_leitura_antiga(con, alterada_em="2026-12-22T09:00:00")
    resumo, relatorio = bancas.atualizar_figuras(con, pasta, fontes, "fgv")
    assert (resumo["questoes"], resumo["mudadas_por_voce"]) == (0, 1)
    assert "você mudou a questão" in relatorio[0][1][0]
    assert _questao(con, 6)["imagens"] == []


def test_atualizar_nao_mexe_se_a_leitura_nova_nao_parece_a_mesma_questao(con, pasta, fontes, trazido):
    _como_a_leitura_antiga(con, enunciado="Quantas nuvens cabem num balde inventado?")
    resumo, relatorio = bancas.atualizar_figuras(con, pasta, fontes, "fgv")
    assert (resumo["questoes"], resumo["diferentes"]) == (0, 1)
    assert "não parece a mesma questão" in relatorio[0][1][0]
    assert _questao(con, 6)["enunciado"] == "Quantas nuvens cabem num balde inventado?"


def test_atualizar_nao_mexe_se_a_resposta_mudou(con, pasta, fontes, trazido):
    outra = next(letra for letra in "ABCDE" if letra != _questao(con, 6)["resposta"])
    _como_a_leitura_antiga(con, resposta=outra)
    resumo, _ = bancas.atualizar_figuras(con, pasta, fontes, "fgv")
    assert (resumo["questoes"], resumo["diferentes"]) == (0, 1)


def test_comando_atualiza_e_conta(con, pasta, fontes, trazido):
    _como_a_leitura_antiga(con)
    con.close()
    saida = subprocess.run([sys.executable, "-m", "programa.atualizar_provas", "fgv", "--dados", str(pasta), "--fontes", str(fontes)],
                           cwd=PROJETO, capture_output=True, text=True, timeout=120)  # fmt: skip
    assert saida.returncode == 0, saida.stderr
    assert "1 questão ganhou a leitura nova (1 imagem), em 1 prova" in saida.stdout


def test_comando_de_atualizar_recusa_com_o_programa_aberto(tmp_path):
    pasta = tmp_path / "dados"
    pasta.mkdir()
    with open(pasta / "programa.trava", "a+") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
        saida = subprocess.run([sys.executable, "-m", "programa.atualizar_provas", "fgv", "--dados", str(pasta), "--fontes", str(tmp_path)],
                               cwd=PROJETO, capture_output=True, text=True, timeout=60)  # fmt: skip
    assert saida.returncode == 1 and "O programa está aberto" in saida.stderr


# Telas


def test_telas_dizem_que_a_prova_foi_lida_do_pdf_da_banca(tela, no_ar, fontes):
    with no_ar.banco() as con:
        bancas.trazer(con, no_ar.pasta, fontes, "fgv", modelo=modelo_inventado(con)[0])
        prova = con.execute("SELECT id FROM prova WHERE cargo = 'Analista de Nuvens'").fetchone()[0]
        codigo = _questao(con, 6)["codigo"]
    tela.ir(f"provas/{prova}")
    tela.locator("[data-sem-conferencia]").get_by_text("Lida por um programa do PDF oficial da banca").wait_for()
    assert tela.get_by_text("Trazida do projeto anterior").count() == 0
    tela.ir(f"questao/{codigo}?prova={prova}")
    tela.get_by_role("heading", name="Questão 6", exact=True).wait_for()
    tela.get_by_text("Lida por um programa do PDF oficial da banca, sem conferência.").wait_for()
    tela.get_by_role("img", name="Figura recortada da prova original").wait_for()
