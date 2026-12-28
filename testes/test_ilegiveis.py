"""Sinais ilegíveis: a questão ganha a imagem da prova impressa. Provas inventadas, desenhadas aqui."""

import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest

from programa.regras import formulas, ilegiveis
from programa.regras.banco import gravacao
from programa.regras.tempo import carimbo

LETRAS = "abcde"


def _questao(pagina, y, numero, enunciado, certa=None, titulo=None):
    """Uma questão no jeito da UFPR; a seta marca a certa e empurra a letra dela para a direita."""
    pagina.insert_text((30, y), f"{numero:02d} - {enunciado}", fontsize=9, fontname="hebo")
    for k, letra in enumerate(LETRAS):
        linha, x = y + 14 * (k + 1), 45
        if letra == certa:
            pagina.insert_text((x, linha), "\u00e4", fontsize=9, fontname="zadb")  # a seta "➤"
            x += 8
        pagina.insert_text((x, linha), f"{letra})", fontsize=9)
        pagina.insert_text((66, linha), f"{numero * 10 + k} pipas", fontsize=9)
    if titulo:
        pagina.insert_text((30, y + 95), titulo, fontsize=11, fontname="hebo")


def _pdf(destino, certa=None):
    documento = pymupdf.open()
    for n in range(1, 13):
        if n % 4 == 1:
            pagina = documento.new_page(width=595, height=842)
            pagina.insert_text((30, 30), f"Prova da Vila Inventada - folha {len(documento)}", fontsize=8)
            pagina.insert_text((250, 825), f"Caderno da Vila - {len(documento)}", fontsize=8)
        _questao(pagina, 80 + 180 * ((n - 1) % 4), n, f"Quantas pipas a oficina {n} faz?", certa, "CONTAS DA OFICINA" if n == 2 else None)
    destino.parent.mkdir(parents=True, exist_ok=True)
    documento.save(destino)
    return destino


@pytest.fixture
def prova(tmp_path):
    return _pdf(tmp_path / "fontes" / "ufpr" / "pdf" / "vila" / "101.pdf")


def _guardar(con, numero, enunciado, alternativas, mudada=False):
    agora = carimbo()
    with gravacao(con):
        codigo = con.execute(
            "INSERT INTO questao (tipo, origem, enunciado, resposta, situacao, impressao, externa, criada_em, alterada_em)"
            " VALUES ('multipla', 'prova', ?, 'B', 'valida', ?, ?, ?, ?)",
            (enunciado, f"x{numero}", f"ufpr:pdf/vila/101.pdf#{numero}", agora, "2027-01-01T00:00:00" if mudada else agora)).lastrowid  # fmt: skip
        con.executemany("INSERT INTO alternativa (questao, letra, texto) VALUES (?, ?, ?)", [(codigo, l.upper(), t) for l, t in zip(LETRAS, alternativas)])
    return codigo


def test_acha_cada_questao_sem_cabecalho_nem_titulo_da_seguinte(prova):
    achada = ilegiveis.Prova(pymupdf.open(prova), "ufpr")
    assert sorted(achada.numeros) == list(range(1, 13)) and not achada.duas_colunas
    [(pagina, area)] = achada.regioes(2)
    texto = achada.documento[pagina].get_text(clip=area)
    assert pagina == 0 and "oficina 2" in texto and "24 pipas" in texto
    assert "CONTAS" not in texto and "oficina 3" not in texto and "oficina 1" not in texto
    [(pagina, area)] = achada.regioes(8)
    texto = achada.documento[pagina].get_text(clip=area)
    assert pagina == 1 and "folha" not in texto and "Caderno" not in texto and achada.letras([(pagina, area)]) == "ABCDE"
    assert achada.regioes(13) == []


def test_imagem_nao_entrega_a_resposta(tmp_path, monkeypatch):
    monkeypatch.setattr(ilegiveis, "_SETAS", "ä")  # é como a seta da fonte de enfeites da prova inventada é lida
    imagens = []
    for certa in (None, "c"):
        achada = ilegiveis.Prova(pymupdf.open(_pdf(tmp_path / f"{certa}.pdf", certa)), "ufpr")
        [(pagina, area)] = achada.regioes(3)
        if certa:
            assert "äc)" in achada.documento[pagina].get_text(clip=area)
        imagens.append(achada.imagem(pagina, area))
    assert imagens[0] == imagens[1]  # sem a seta, e com a letra alinhada: ponto por ponto igual à prova sem a marca


def test_troca_pela_imagem_e_guarda_o_que_se_le(con, pasta, prova):
    fontes = prova.parents[3]
    clara = _guardar(con, 1, "Quantas pipas a oficina 1 faz?", ["10 pipas", "11 pipas", "12 pipas", "13 pipas", "14 pipas"])
    iguais = _guardar(con, 2, "Quantas pipas a oficina 2 faz?", ["20 pipas", "20 pipas", "22 pipas", "23 pipas", "24 pipas"])
    formula = _guardar(con, 3, "Considere a oficina de pipas. O valor de \ufffd\ufffd é", ["30", "31", "32", "33", "34"])
    alternativas = _guardar(con, 4, "Quantas pipas a oficina 4 faz?", ["\ufffd", "\ufffd2", "3", "4", "5"])
    minha = _guardar(con, 5, "Quantas \ufffd?", ["1", "2", "3", "4", "5"], mudada=True)
    longe = _guardar(con, 40, "Onde está \ufffd?", ["1", "2", "3", "4", "5"])
    resumo, relatorio = ilegiveis.trocar(con, pasta, fontes, "ufpr")
    assert resumo == {"ilegiveis": 5, "trocadas": 3, "provas": 1, "mudadas_por_voce": 1, "nao_achadas": 1, "sem_desenho": 0, "so_alternativas": 0}
    textos = dict(con.execute("SELECT codigo, enunciado FROM questao").fetchall())
    assert textos[clara] == "Quantas pipas a oficina 1 faz?" and textos[minha] == "Quantas \ufffd?" and textos[longe] == "Onde está \ufffd?"
    assert textos[formula] == f"Considere a oficina de pipas.\n{ilegiveis.IMPRESSA}\n[figura 1]"
    assert textos[alternativas] == f"Quantas pipas a oficina 4 faz?\n{ilegiveis.IMPRESSA}\n[figura 1]"

    def letras(codigo):
        return [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigo,))]

    assert letras(formula) == ["30", "31", "32", "33", "34"] and letras(alternativas) == [f"Alternativa {l} da figura" for l in "ABCDE"]
    imagens = con.execute("SELECT questao, arquivo, lugar FROM imagem ORDER BY questao").fetchall()
    assert [(r["questao"], r["lugar"]) for r in imagens] == [(iguais, "enunciado"), (formula, "enunciado"), (alternativas, "enunciado")]
    assert "questão 3: agora com a imagem da prova impressa" in relatorio[0][1]
    assert ilegiveis.trocar(con, pasta, fontes, "ufpr")[0]["trocadas"] == 0
    q = con.execute("SELECT alterada_em = criada_em, resposta FROM questao WHERE codigo = ?", (formula,)).fetchone()
    assert tuple(q) == (1, "B")


def test_recorte_sem_todas_as_alternativas_nao_serve(con, pasta, prova):
    codigo = _guardar(con, 3, "O valor de \ufffd é", ["30", "31", "32", "33", "34"])
    with gravacao(con):
        con.execute("INSERT INTO alternativa (questao, letra, texto) VALUES (?, 'F', '35')", (codigo,))
    resumo, _ = ilegiveis.trocar(con, pasta, prova.parents[3], "ufpr")
    assert (resumo["trocadas"], resumo["nao_achadas"]) == (0, 1)


def test_comando(con, pasta, prova):
    _guardar(con, 3, "O valor de \ufffd é", ["30", "31", "32", "33", "34"])
    con.close()

    def rodar(banca):
        return subprocess.run([sys.executable, "-m", "programa.atualizar_provas", banca, "--ilegiveis", "--dados", str(pasta), "--fontes", str(prova.parents[3])],
                              cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True, timeout=120)  # fmt: skip

    saida = rodar("ufpr")
    assert saida.returncode == 0, saida.stderr
    assert "ufpr: 1 questão com sinal ilegível; 1 ganhou a imagem da prova impressa, em 1 prova." in saida.stdout


def test_alternativas_vazias_da_que_ja_mostra_a_prova(con):
    vazias = _guardar(con, 1, f"Que parte voou?\n{ilegiveis.IMPRESSA}\n[figura 1]", [".", ".", "3", "4", "5"])
    inteira = _guardar(con, 2, f"Que parte caiu?\n{ilegiveis.IMPRESSA}\n[figura 1]", ["1", "2", "3", "4", "5"])
    chave = _guardar(con, 3, f"A função das pipas é esta. Seja f = \uf8f1 3 x.\n{ilegiveis.IMPRESSA}\n[figura 1]", ["1", "2", "3", "4", "5"])
    assert ilegiveis.alternativas_da_figura(con, "ufpr") == 2
    enunciado = con.execute("SELECT enunciado FROM questao WHERE codigo = ?", (chave,)).fetchone()[0]
    assert enunciado == f"A função das pipas é esta.\n{ilegiveis.IMPRESSA}\n[figura 1]"
    textos = [[r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (q,))] for q in (vazias, inteira)]
    assert textos == [[f"Alternativa {letra} da figura" for letra in "ABCDE"], ["1", "2", "3", "4", "5"]]


def test_quais_precisam_da_imagem():
    cinco = ["1", "2", "3", "4", "5"]
    assert not ilegiveis.precisa_da_imagem("Quantas pipas a oficina faz?", cinco)
    assert ilegiveis.precisa_da_imagem("Quantas pipas são \ufffd?", cinco)
    assert ilegiveis.precisa_da_imagem("Quantas pipas são \uf8f1 2 x?", cinco)  # um pedaço de chave grande
    assert ilegiveis.precisa_da_imagem("Quantas pipas a oficina faz?", ["√ .", "√ .", "2", "3", "4"])  # a diferença sumiu na leitura
    assert not ilegiveis.precisa_da_imagem("Qual é a pipa?", ["[figura 1]"] * 5)
    assert ilegiveis.precisa_da_imagem("Que parte das pipas voou?", ["1 5", "2 3", "1", "2", "3"])  # 1/5 e 2/3 perderam a barra
    assert ilegiveis.com_a_imagem("Que parte das pipas voou?", ["1 5", "2 3", "1", "2", "3"], 1)[1][0] == "Alternativa A da figura"
    assert ilegiveis.precisa_da_imagem("Que parte das pipas voou?", ["[figura 1]", "[figura 1]", ".", ".", "[figura 1]"])  # duas eram desenhos perdidos
    assert ilegiveis.com_a_imagem("Que parte das pipas voou?", ["."] * 5, 1)[1] == [f"Alternativa {letra} da figura" for letra in "ABCDE"]
    assert ilegiveis.com_a_imagem("Quantas?", ["√2", "√2", "3", "4", "5"], 1)[1][0] == "Alternativa A da figura"
    impressas = ["I e III, apenas.", "V – F.", "V – F.", "I e III, apenas.", "II."]  # a prova imprimiu duas vezes a mesma
    assert ilegiveis.com_a_imagem("Quais?", impressas, 1)[1] == impressas
    assert not ilegiveis.precisa_da_imagem("Que sinal junta dois textos na língua das pipas?", ["+", ".", "*", "&", "#"])  # o ponto é a resposta
    assert not ilegiveis.precisa_da_imagem(f"Quantas são?\n{ilegiveis.IMPRESSA}\n[figura 1]", ["√", "√", "2", "3", "4"])


@pytest.mark.parametrize("numero, letra", [("{}.", "{})"), ("QUESTÃO {}", "({})"), ("{} -", "( {} )"), ("{}   ", "{} (   )")])
def test_banca_sem_jeito_certo_de_numerar(tmp_path, numero, letra):
    """O número das questões é o que faz a fila mais comprida, e o das linhas do texto, colado, não se confunde com ele."""
    documento, n = pymupdf.open(), 0
    for _ in range(3):
        folha = documento.new_page()
        for k in range(1, 9):
            folha.insert_text((40, 40 + 12 * k), str(k), fontsize=9)  # as linhas de um texto, numeradas na margem
            folha.insert_text((70, 40 + 12 * k), "O menino empina a pipa na laje da oficina.", fontsize=9)
        for _ in range(4):
            n, y = n + 1, 170 + 150 * ((n) % 4)
            folha.insert_text((40, y), f"{numero.format(n)} Quantas pipas a oficina {n} faz por dia?", fontsize=9)
            for j, l in enumerate("ABCDE"):
                folha.insert_text((40, y + 14 * (j + 1)), f"{letra.format(l)} {n * 10 + j}", fontsize=9)
    documento.save(tmp_path / "prova.pdf")
    achada = ilegiveis.Prova(pymupdf.open(tmp_path / "prova.pdf"), "outra", range(1, 13))
    assert sorted(achada.numeros) == list(range(1, 13))
    [(pagina, area)] = achada.regioes(6)
    texto = achada.documento[pagina].get_text(clip=area)
    assert "oficina 6 faz" in texto and "oficina 5 faz" not in texto and "oficina 7 faz" not in texto
    assert achada.letras([(pagina, area)]) == "ABCDE" and not achada.tem_outra(6, [(pagina, area)])
    assert ilegiveis.Prova(pymupdf.open(tmp_path / "prova.pdf"), "outra", range(41, 90)).numeros == {}


def test_comeco_embaralhado_nao_aparece_antes_da_imagem():
    partido = "Con\nnsidere a pipa a azul e desen nhada no\no quintal da a escola do o bairro, com m linha a de seda e rabiola a.\nA área é \ue001"
    novo, _ = ilegiveis.com_a_imagem(partido, ["1", "2"], 1)
    assert novo.startswith(ilegiveis.IMPRESSA)
    inteiro = "Considere a pipa azul desenhada no quintal da escola.\nA área é \ue001"
    assert ilegiveis.com_a_imagem(inteiro, ["1", "2"], 1)[0].startswith("Considere a pipa azul desenhada no quintal da escola.")


def test_a_figura_citada_que_falta_vem_da_prova_impressa(con, pasta, prova):
    documento = pymupdf.open(prova)
    [(pagina, area)] = ilegiveis.Prova(documento, "ufpr").regioes(6)
    folha = documento[pagina]
    for k in range(4):
        folha.draw_line((area.x0 + 60 + 9 * k, area.y0 + 6), (area.x0 + 60 + 9 * k, area.y0 + 30), width=0.5)
    documento.save(prova.with_suffix(".novo"))
    prova.with_suffix(".novo").replace(prova)
    alternativas = ["1", "2", "3", "4", "5"]
    falta = _guardar(con, 6, "Quantas pipas mostra o gráfico abaixo?", alternativas)
    sem_desenho = _guardar(con, 7, "Quantas pipas mostra a **figura** acima?", alternativas)
    outra = _guardar(con, 8, "Quantas pipas a tabela de preços lista?", alternativas)
    ja_tem = _guardar(con, 9, "Quantas pipas mostra a figura a seguir?", alternativas)
    with gravacao(con):
        con.execute("INSERT INTO imagem (arquivo, descricao, lugar, questao, ordem) VALUES ('x.png', '', 'enunciado', ?, 0)", (ja_tem,))
    resumo, relatorio = ilegiveis.trocar(con, pasta, prova.parents[3], "ufpr")
    assert (resumo["ilegiveis"], resumo["trocadas"], resumo["sem_desenho"]) == (2, 1, 1)
    textos = dict(con.execute("SELECT codigo, enunciado FROM questao").fetchall())
    assert textos[falta] == f"Quantas pipas mostra o gráfico abaixo?\n{ilegiveis.IMPRESSA}\n[figura 1]"
    assert ilegiveis.IMPRESSA not in textos[sem_desenho] + textos[outra] + textos[ja_tem]
    assert [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (falta,))] == alternativas


@pytest.mark.parametrize("enunciado, cita", [
    ("Observe a figura a seguir.", True), ("De acordo com o gráfico apresentado,", True), ("Os dados da **tabela**\nabaixo mostram", True),
    ("O paciente tem o quadro clínico apresentado.", False), ("A tabela verdade tem quatro linhas.", False), ("Julgue os itens a seguir.", False),
])  # fmt: skip
def test_quando_a_questao_fala_de_uma_figura(enunciado, cita):
    assert ilegiveis.falta_a_figura(enunciado, False) is cita
    assert not ilegiveis.falta_a_figura(enunciado, True)


@pytest.mark.parametrize("titulo", ["QUESTÃO {}", "Questão {}"])
def test_cebraspe_com_o_titulo_em_minusculas(titulo):
    documento = pymupdf.open()
    folha, y = documento.new_page(), 60
    for n in range(1, 5):
        for k, linha in enumerate([titulo.format(n), "Quantas pipas inventadas voaram?", *(f"{letra} {n + k} pipas" for k, letra in enumerate("ABCDE"))]):
            folha.insert_text((40, y + 14 * k), linha, fontsize=10)
        y += 130
    prova = ilegiveis.Prova(documento, "cebraspe", [1, 2, 3, 4])
    assert sorted(prova.numeros) == [1, 2, 3, 4] and set(prova.letras(prova.regioes(2))) == set("ABCDE")


def test_barra_da_fracao_longe_do_numero_pede_a_imagem():
    assert ilegiveis.precisa_da_imagem("A parte das corujas brancas é de:", ["² 3 ⁄", "³ 4 ⁄", "¹ 5 ⁄", "³ 8 ⁄"])
    assert not ilegiveis.precisa_da_imagem("A parte das corujas brancas é de 1⁄2, e a das pardas é de:", ["²⁄3", "3⁄4", "1⁄5", "3⁄8"])
    assert ilegiveis.com_a_imagem("A parte é de:", ["² 3 ⁄", "³ 4 ⁄", "¹ 5 ⁄", "³ 8 ⁄"], 1)[1][0] == "Alternativa A da figura"


@pytest.mark.parametrize("texto, perdeu", [
    ("35 __11__", True), ("8 .\n__3__", True), ("*x* = −\n__√5__ 2", True), ("As corujas brancas são\n__1__\ndo total. 4", True), ("𝜃 = 3𝑡 − __𝜋__\n2", True),
    ("__256__", False), ("Em qual frase __a__ coruja pousou?", False), ("As corujas dormem (SILVA, __2018, p.107).__ Certo.", False), ("O sinal **__1__** indica a coruja.", False),
    ("São 3 as __corujas brancas__ do bosque.", False), ("A coruja voou ____ vezes e pousou 2.", False), ("São **11⁄35** das corujas.", False),
])  # fmt: skip
def test_traco_da_fracao_lido_como_sublinhado(texto, perdeu):
    assert (formulas.fracao_sublinhada(texto) is not None) is perdeu


def test_fracao_sem_o_traco_pede_a_imagem():
    enunciado = "Sorteia-se uma coruja. A chance de ela ser branca é igual a\n__2__\n5"
    assert ilegiveis.precisa_da_imagem(enunciado, ["1", "2"])
    novo, letras = ilegiveis.com_a_imagem("Sorteia-se uma coruja. A chance de ela ser branca é:", ["35 __11__", "35 __12__"], 1)
    assert novo.startswith("Sorteia-se uma coruja. A chance de ela ser branca é:\n") and letras == ["Alternativa A da figura", "Alternativa B da figura"]
    novo, letras = ilegiveis.com_a_imagem(enunciado, ["Certo", "Errado"], 1)
    assert "__2__" not in novo and novo.startswith("Sorteia-se uma coruja.") and letras == ["Certo", "Errado"]


def test_a_prova_baixada_a_mao_e_achada_pela_leitura(tmp_path):
    (tmp_path / "fontes/fcc/lidas").mkdir(parents=True)
    (tmp_path / "baixadas/FCC/Coruja").mkdir(parents=True)
    (tmp_path / "baixadas/FCC/Coruja/prova.pdf").write_bytes(b"%PDF inventado")
    (tmp_path / "fontes/fcc/lidas/abc.json").write_text('{"banca": "FCC", "arquivo": "Coruja/prova.pdf"}', encoding="utf8")
    assert ilegiveis._impressa(tmp_path / "fontes", "fcc", "abc", tmp_path / "baixadas").is_file()
    assert not ilegiveis._impressa(tmp_path / "fontes", "fcc", "outra", tmp_path / "baixadas").is_file()


def test_a_figura_da_ultima_alternativa_que_desce_ate_o_numero_da_folha(tmp_path):
    documento = pymupdf.open()
    for folha in range(4):
        pagina = documento.new_page(width=595, height=842)
        for k in range(2):
            numero, y = 2 * folha + k + 1, 60 + 408 * k
            pagina.insert_text((43, y), f"{numero:02}.", fontsize=10, fontname="hebo")
            pagina.insert_text((66, y), f"Qual sino da torre {numero} toca ao meio-dia na vila?", fontsize=10)
            for j in range(5):
                pagina.insert_text((66, y + 30 + 66 * j), f"({'ABCDE'[j]})", fontsize=10)
                pagina.draw_rect(pymupdf.Rect(90, y + 30 + 66 * j, 130, y + 70 + 66 * j), color=(0, 0, 0), fill=(0.5, 0.5, 0.5))
        pagina.insert_text((290, 808), str(folha + 2), fontsize=9)
        pagina.insert_text((420, 812), "VILA2001/01-Sineiro", fontsize=6)
    prova = ilegiveis.Prova(documento, "vunesp", range(1, 9))
    _, area = prova.regioes(4)[-1]
    assert area.y1 >= 468 + 70 + 66 * 4  # a caixa da (E) inteira, e não até a linha do número da folha
    assert area.y1 < 808


def test_letras_trocadas_por_sinais():
    """A fonte da prova dá a cada letra o código de outra: "§êí¶£Üü#Ü". O que está impresso com sinais ou com a letra repetida fica."""
    assert ilegiveis.precisa_da_imagem("Calcule o peso do sino com §êí¶£Üü#Ü ¶ûÜ rotação.", list("12345"))
    assert ilegiveis.precisa_da_imagem("O relé é ligado por", ["qÄîÇ0", "um", "dois", "três", "quatro"])
    assert ilegiveis._legivel("O sino pesa 30 kg. Calcule o som do §êí¶£Ü dele.\nEle toca.") == "O sino pesa 30 kg."
    for impresso in ("O filme do Sineiro...¶ foi visto", "— NÃÃÃO, disse o sineiro", "custa £20 ou ¥300", "A Ação–Éter fica à é í de 2 ± 0,3 °C", "o § único do art. 5º"):
        assert ilegiveis._sem_leitura(impresso) is None
