"""Correção do banco inteiro: hífens de quebra de linha e textos de apoio (só com questões inventadas)."""

import fcntl
import json
import subprocess
import sys
from pathlib import Path

import pytest

from programa.regras import apoio, arvore, correcao, hifens, questoes, textos
from programa.regras.banco import gravacao
from testes import fabrica

PROJETO = Path(__file__).resolve().parent.parent


# Hífens: a regra


@pytest.fixture
def contas():
    c = hifens.Contas()
    vezes = {
        "nuvem": 900, "publica": 60, "pública": 900, "atividade": 900, "curso": 900, "recurso": 5000, "estrutura": 900,
        "infraestrutura": 900, "infra": 60, "avaliação": 900, "autoavaliação": 300, "auto": 60, "conhecimento": 5000,
        "encefálica": 60, "hematoencefálica": 60, "via": 9000, "vi": 60, "preparadas": 180, "paradas": 60, "core": 900,
        "check": 60, "list": 60, "checklist": 90, "tratos": 60, "con": 60, "contratos": 5000, "fi": 60, "lo": 60, "filo": 200,
        "paulo": 5000, "pau": 60, "rms": 60, "vrms": 60,
    }  # fmt: skip
    for palavra, n in vezes.items():
        c.somar(f"{palavra} " * n)
    for ligada, n in {"infra-estrutura": 500, "sexta-feira": 30, "teórico-nuvem": 30, "check-list": 6}.items():
        c.somar(f"{ligada} " * n)
    return c


@pytest.mark.parametrize("quebrada, inteira", [
    ("a pú-blica", "a pública"), ("a-tividade", "atividade"), ("re-curso", "recurso"), ("co-nhecimento", "conhecimento"),
    ("con-tratos", "contratos"), ("Pau-lo", "Paulo"), ("pre-paradas", "preparadas"), ("NU-VEM PÚ-BLICA", "NU-VEM PÚBLICA"),
    ("pú- blica", "pública"), ("pú-\nblica", "pública"), ("pú\u00adblica", "pública"), ("pú‐blica", "pública"),
])  # fmt: skip
def test_hifen_de_quebra_de_linha_sai(contas, quebrada, inteira):
    assert contas.juntar(quebrada) == inteira


@pytest.mark.parametrize("certa", [
    "infra-estrutura", "auto-avaliação", "hemato-encefálica", "check-list", "eu vi-a ontem", "fi-lo", "co-ré", "V-rms",
    "sexta-feira", "refere-se", "gluma-tral", "ca-der-no", "II- os ventos", "pré- e pós-prova", "nuvem- terra", "de-para",
])  # fmt: skip
def test_hifen_da_palavra_fica(contas, certa):
    assert contas.juntar(certa) == certa


def test_hifen_com_espaco_perde_so_o_espaco_quando_a_palavra_tem_hifen(contas):
    assert contas.juntar("a sexta- feira do teórico- nuvem") == "a sexta-feira do teórico-nuvem"


# Textos de apoio: a regra

TEXTO = "A praça de Vila Inventada tem uma bandeira azul. O vento da tarde balança o pano devagar, e o fiscal anota tudo no caderno."


def _q(numero, enunciado, materia="Língua Portuguesa", chance=None, alternativas=("um", "dois")):
    return {"codigo": 100 + numero, "numero": numero, "materia": materia, "chance": chance, "enunciado": enunciado,
            "alternativas": list(alternativas)}  # fmt: skip


def _numeros(fora):
    return [c - 100 for c in fora]


def test_alcance_escrito_no_texto():
    assert apoio.alcance("Leia o texto para responder às questões de **05** a **08**.", 5) == {5, 6, 7, 8}
    assert apoio.alcance("Considere o trecho para responder às questões **26, 27** e **28.**", 26) == {26, 27, 28}
    assert apoio.alcance("Texto para as questões de n^(os) 39 e 40.", 39) == {39, 40}
    assert apoio.alcance("Leia a tira para responder à questão **9**.", 9) == {9}
    assert apoio.alcance("O trecho refere-se às duas próximas questões.", 12) == {12, 13}
    assert apoio.alcance("As fórmulas serão usadas em três das questões a seguir.", 5) is None
    assert apoio.alcance(TEXTO, 1) is None


def test_texto_que_diz_as_suas_questoes_sai_das_outras():
    qs = [_q(1, "Segundo o texto, a bandeira é"), _q(2, "A soma é"), _q(3, "A soma de duas nuvens é", "Matemática"),
          _q(4, "O termo de “O vento da tarde balança o pano” é")]  # fmt: skip
    assert _numeros(apoio.de_fora(qs, "Leia o texto para responder às questões 1 e 2. " + TEXTO)) == [3]  # a 4 copia o texto


def test_texto_de_poucas_questoes_sem_alcance_fica_como_esta():
    qs = [_q(n, "A soma das nuvens é", "Matemática") for n in range(1, 6)]
    assert apoio.de_fora(qs, TEXTO) == []


def test_texto_de_portugues_nao_passa_para_as_outras_materias():
    qs = [_q(n, "Segundo o texto, a bandeira é") for n in range(1, 7)] + [_q(7, "A frase com a vírgula certa é")]
    qs += [_q(n, "A soma das nuvens é", "Matemática") for n in range(8, 31)]
    assert _numeros(apoio.de_fora(qs, TEXTO)) == list(range(8, 31))


def test_texto_do_caso_nao_passa_para_a_questao_que_nao_fala_dele():
    qs = [_q(n, "Em relação ao caso do texto 1, é correto afirmar que", "Direito Civil") for n in (1, 2)]
    qs += [_q(3, "Considerando o mesmo contrato, a multa é", "Direito Civil")]
    qs += [_q(n, "O prazo da lei das nuvens é", "Direito Civil") for n in range(4, 20)]
    assert _numeros(apoio.de_fora(qs, TEXTO)) == list(range(4, 20))


def test_trecho_do_texto_com_hifen_quebrado_conta_como_copia():
    qs = [_q(n, "Segundo o texto, a bandeira é") for n in range(1, 4)] + [_q(n, "A soma das nuvens é", "Matemática") for n in range(4, 20)]
    qs[10]["enunciado"] = "Considere a passagem a seguir: “O vento da tar-de balança o pano de-vagar”."
    assert 11 not in _numeros(apoio.de_fora(qs, TEXTO))


def test_texto_da_constituicao_nao_e_o_texto_de_apoio():
    qs = [_q(n, "Segundo o texto, a bandeira é") for n in range(1, 4)]
    qs += [_q(n, "Com base no texto da Constituição de Vila Inventada, é certo que", "Direito Constitucional") for n in range(4, 20)]
    assert _numeros(apoio.de_fora(qs, TEXTO)) == list(range(4, 20))


def test_questao_colada_na_fila_que_cita_o_texto_fica_mesmo_classificada_em_outra_materia():
    qs = [_q(n, "Segundo o texto, a bandeira é") for n in range(1, 7)]
    qs += [_q(7, "A estruturação do texto 1 pode ser definida como:", "Jornalismo"), _q(8, "Fazem o plural como bandeira, § 4, as palavras")]
    qs += [_q(n, "A soma das nuvens é", "Matemática") for n in range(9, 21)] + [_q(21, "Conforme o texto, a multa é", "Direito Civil")]
    assert _numeros(apoio.de_fora(qs, TEXTO)) == list(range(9, 22))


def test_trecho_e_achado_no_texto_com_linhas_numeradas_e_com_cortes():
    numerado = "01 A praça de Vila Inventada tem uma bandeira 02 azul. O vento da tarde balança o pano 03 devagar, e o fiscal anota tudo."
    qs = [_q(n, "Segundo o texto, a bandeira é") for n in range(1, 4)] + [_q(n, "A soma das nuvens é", "Matemática") for n in range(4, 20)]
    qs[8]["enunciado"] = "Leia o trecho a seguir: “tem uma bandeira azul”."
    qs[9]["enunciado"] = "Leia o trecho a seguir: “O vento da tarde balança o pano devagar, [...] tudo se perde”."
    fora = _numeros(apoio.de_fora(qs, numerado))
    assert 9 not in fora and 10 not in fora and 11 in fora


def test_trecho_copiado_sem_aspas_conta_mas_o_rodape_da_prova_nao():
    texto = TEXTO + " As respostas certas poderão sofrer alteração depois dos recursos."
    qs = [_q(n, "Segundo o texto, a bandeira é") for n in range(1, 4)]
    qs += [_q(4, "O verbo está certo em:", "História", alternativas=("O vento da tarde balança o pano devagar e forte.", "Outra."))]
    qs += [_q(5, "O conector pode ser trocado por")]
    rodape = "As respostas certas poderão sofrer alteração depois dos recursos."
    qs += [_q(n, f"{rodape} A soma das nuvens é", "Matemática") for n in range(6, 20)]
    assert _numeros(apoio.de_fora(qs, texto)) == list(range(6, 20))


def test_aviso_que_errou_a_conta_ganha_a_questao_seguinte_que_copia_o_texto():
    qs = [_q(1, "Uma marca do texto é"), _q(2, "O texto é uma narrativa porque"),
          _q(3, "Nos segmentos retirados da crônica, a troca certa é", alternativas=("O vento da tarde balança o pano devagar.", "Outra.")),
          _q(4, "A soma das nuvens é", "Matemática")]  # fmt: skip
    assert _numeros(apoio.de_fora(qs, "Use o texto para responder às duas próximas questões. " + TEXTO)) == [4]


def test_classificacao_incerta_nao_serve_de_prova():
    qs = [_q(n, "Segundo o texto, a bandeira é") for n in range(1, 7)] + [_q(7, "O sentido da palavra é", "História", chance=0.4)]
    assert apoio.de_fora(qs, TEXTO) == []


def test_dono_e_o_texto_de_onde_vem_o_trecho():
    outros = {7: TEXTO, 8: "Outro texto inventado, sobre chuvas."}
    assert apoio.dono("Em “O vento da tarde balança o pano devagar”, o sujeito é", ["um"], outros) == 7
    assert apoio.dono("Em “O vento”, o sujeito é", ["um"], outros) is None
    assert apoio.dono("Em “O vento da tarde balança o pano devagar”, o sujeito é", ["um"], {**outros, 9: TEXTO}) is None


def _colado(comando, figuras=""):
    basica = "A praça inventada\n[figura 1]\n" + "Uma frase da parte básica, com muitas nuvens. " * 300 + "50 A bandeira da praça é azul e branca, conforme o edital de Vila Inventada."
    return basica + figuras + "\n\n" + comando


def test_parte_basica_colada_sai_e_as_figuras_sao_renumeradas():
    novos = apoio.cortar_colados({
        1: _colado("Acerca das nuvens, julgue os itens a seguir."),
        2: _colado("Considerando a figura, julgue os itens a seguir.", "\n[figura 2]"),
        3: _colado("Acerca dos ventos, julgue os itens a seguir."),
        4: "Um texto curto, que ninguém colou.",
    })  # fmt: skip
    assert novos == {
        1: ("Acerca das nuvens, julgue os itens a seguir.", []),
        2: ("[figura 1]\n\nConsiderando a figura, julgue os itens a seguir.", [1]),
        3: ("Acerca dos ventos, julgue os itens a seguir.", []),
    }  # fmt: skip


# No banco


def _com_vezes(con, *palavras, vezes=100):
    """Uma prova em que as palavras aparecem bastante, para o banco as conhecer."""
    enunciado = "As palavras do banco: " + " ".join(p for p in palavras for _ in range(vezes))
    return fabrica.prova(con, lista=[fabrica.questao(1, enunciado=enunciado)], cargo="Dicionário")


def _alterada(con, codigo):
    return con.execute("SELECT enunciado, texto, impressao, criada_em, alterada_em FROM questao WHERE codigo = ?", (codigo,)).fetchone()


@pytest.fixture
def provado(con):
    _com_vezes(con, "bandeira", "colorida", "praça")
    lista = [
        fabrica.questao(1, enunciado="Qual é a cor da ban-deira da pra- ça, na sexta-feira?",
                        alternativas=[{"texto": f"A ban-deira colo-rida {c}."} for c in fabrica.CORES]),
        fabrica.questao(2, enunciado="A separação silábica certa é ban-deira ou bandei-ra?"),
        fabrica.questao(3, enunciado="Qual é o tamanho da ban-deira?"),
    ]  # fmt: skip
    _, codigos = fabrica.prova(con, lista=lista)
    with gravacao(con):
        con.execute("INSERT INTO comentario (questao, texto, alterada_em) VALUES (?, 'A ban-deira é azul.', '2026-12-01T10:00:00')", (codigos[0],))
        con.execute("UPDATE questao SET alterada_em = '2027-01-01T10:00:00' WHERE codigo = ?", (codigos[2],))  # você mudou
    return codigos


def test_hifens_saem_da_questao_e_a_marca_dela_acompanha(con, provado):
    antes = _alterada(con, provado[0])
    resumo, relatorio = correcao.corrigir(con)
    q = questoes.carregar(con, provado[0])
    assert q["enunciado"] == "Qual é a cor da bandeira da praça, na sexta-feira?"
    assert [a["texto"] for a in q["alternativas"]] == [f"A bandeira colorida {c}." for c in fabrica.CORES]
    depois = _alterada(con, provado[0])
    assert depois["impressao"] == questoes.impressao_de(q) != antes["impressao"]
    assert depois["alterada_em"] == antes["alterada_em"]
    assert resumo["questoes_com_hifen"] == 1 and resumo["hifens"] == 12
    assert any("ban-deira > bandeira" in linha and "pra- ça, > praça," in linha for linha in relatorio)
    assert con.execute("SELECT count(*) FROM questao_busca WHERE questao_busca MATCH 'colorida'").fetchone()[0] == 2


def test_questao_sobre_a_escrita_a_que_voce_mudou_e_o_comentario_ficam(con, provado):
    antes = [tuple(_alterada(con, c)) for c in provado[1:]]
    resumo, _ = correcao.corrigir(con)
    assert [tuple(_alterada(con, c)) for c in provado[1:]] == antes
    assert resumo["sobre_a_escrita"] == 1
    assert con.execute("SELECT texto FROM comentario").fetchone()[0] == "A ban-deira é azul."


def test_na_questao_de_portugues_sai_o_hifen_da_frase_e_fica_o_do_exemplo(con, provado):
    lista = [
        fabrica.questao(1, enunciado="A respeito da ortografia da ban-deira inventada, a “colo-rida” é a que tem o prefixo", alternativas=[
            {"texto": t} for t in ("ban-deira.", "a palavra mais longa da ban-deira escrita.", "colorida.", "“ban-deira” e “praça”, na mesma frase.", "ban-deira azul.")]),
        fabrica.questao(2, enunciado="Na divisão da palavra, a ortografia pede ban-deira em duas partes."),
    ]  # fmt: skip
    fabrica.prova(con, 30, nome="Outra prova inventada")  # onde a palavra aparece inteira
    _, codigos = fabrica.prova(con, lista=lista, nome="Prova de português inventada")
    correcao.corrigir(con)
    q = questoes.carregar(con, codigos[0])
    assert q["enunciado"] == "A respeito da ortografia da bandeira inventada, a “colo-rida” é a que tem o prefixo"
    assert [a["texto"] for a in q["alternativas"]] == [
        "ban-deira.", "a palavra mais longa da bandeira escrita.", "colorida.", "“ban-deira” e “praça”, na mesma frase.", "ban-deira azul."]  # fmt: skip
    assert "ban-deira" in questoes.carregar(con, codigos[1])["enunciado"]


def test_corrigir_duas_vezes_nao_muda_mais_nada(con, provado):
    correcao.corrigir(con)
    resumo, relatorio = correcao.corrigir(con)
    assert resumo.pop("sobre_a_escrita") == 1 and not any(resumo.values()) and relatorio == []


def _ligar_texto(con, codigos, conteudo, imagens=()):
    with gravacao(con):
        texto = questoes.criar_texto(con, conteudo, list(imagens))
        con.executemany("UPDATE questao SET texto = ? WHERE codigo = ?", [(texto, c) for c in codigos])
    return texto


def _prova_com_texto_demais(con, banca="Banca Fictícia"):
    with gravacao(con):
        portugues = arvore.garantir(con, None, "Língua Portuguesa")[0]
        nuvens = arvore.garantir(con, None, "Matemática das Nuvens")[0]
    lista = [fabrica.questao(n, enunciado=f"Segundo o texto, a bandeira número {n} é") for n in range(1, 4)]
    lista += [fabrica.questao(n, enunciado=f"A soma das nuvens de número {n} é") for n in range(4, 20)]
    _, codigos = fabrica.prova(con, lista=lista, banca=banca)
    with gravacao(con):
        con.executemany("UPDATE questao SET no = ? WHERE codigo = ?", [(portugues if k < 3 else nuvens, c) for k, c in enumerate(codigos)])
    return codigos


def test_texto_sai_das_questoes_que_nao_sao_dele(con):
    codigos = _prova_com_texto_demais(con)
    texto = _ligar_texto(con, codigos, TEXTO)
    resumo, _ = correcao.corrigir(con)
    assert [r[0] for r in con.execute("SELECT texto FROM questao ORDER BY codigo")] == [texto] * 3 + [None] * 16
    assert (resumo["textos_soltos"], resumo["soltas"], resumo["religadas"]) == (1, 16, 0)


def test_so_os_hifens_nao_mexe_nos_textos_de_apoio(con):
    codigos = _prova_com_texto_demais(con)
    texto = _ligar_texto(con, codigos, TEXTO)
    _com_vezes(con, "bandeira")
    lista = [fabrica.questao(1, enunciado="Qual é a cor da ban-deira da torre?")]
    _, (outra,) = fabrica.prova(con, lista=lista)
    resumo, _ = correcao.corrigir(con, so_hifens=True)
    assert {r[0] for r in con.execute("SELECT texto FROM questao WHERE codigo <= ?", (codigos[-1],))} == {texto}
    assert questoes.carregar(con, outra)["enunciado"] == "Qual é a cor da bandeira da torre?"
    assert resumo["hifens"] == 1 and resumo["soltas"] == 0


def test_no_cebraspe_o_texto_fica_com_o_alcance_que_veio(con):
    codigos = _prova_com_texto_demais(con, banca="Cebraspe")
    texto = _ligar_texto(con, codigos, TEXTO)
    correcao.corrigir(con)
    assert {r[0] for r in con.execute("SELECT texto FROM questao")} == {texto}


def test_questao_solta_vai_para_o_texto_de_onde_copia_um_trecho(con):
    enunciados = {1: "Segundo o texto, a praça é", 2: "Segundo o trecho, o fiscal é", 3: "Em “O vento da tarde balança o pano devagar”, o sujeito é"}
    _, codigos = fabrica.prova(con, lista=[fabrica.questao(n, enunciado=e) for n, e in enunciados.items()])
    certo = _ligar_texto(con, codigos[:1], TEXTO)
    outro = _ligar_texto(con, codigos[1:], "Leia o trecho para responder à questão 2: “O fiscal dorme cedo.”")
    resumo, _ = correcao.corrigir(con)
    assert [r[0] for r in con.execute("SELECT texto FROM questao ORDER BY codigo")] == [certo, outro, certo]
    assert resumo["religadas"] == 1


def test_parte_basica_colada_sai_do_texto_e_leva_as_figuras_dela(con):
    _, codigos = fabrica.prova(con, quantas=3, banca="Cebraspe")
    a = _ligar_texto(con, codigos[:1], _colado("Considerando a figura, julgue os itens a seguir.", "\n[figura 2]"))
    b = _ligar_texto(con, codigos[1:2], _colado("Acerca dos ventos, julgue os itens a seguir."))
    _ligar_texto(con, codigos[2:], _colado("Acerca das chuvas, julgue os itens a seguir."))
    with gravacao(con):
        con.executemany("INSERT INTO imagem (arquivo, descricao, lugar, texto, ordem) VALUES (?, '', 'texto', ?, ?)",
                        [("praca.png", a, 0), ("circuito.png", a, 1), ("praca.png", b, 0)])  # fmt: skip
    assert correcao.corrigir(con)[0]["colados"] == 3
    texto = questoes.carregar_texto(con, a)
    assert texto["conteudo"] == "[figura 1]\n\nConsiderando a figura, julgue os itens a seguir."
    assert [i["arquivo"] for i in texto["imagens"]] == ["circuito.png"]
    assert questoes.carregar_texto(con, b)["imagens"] == []


def test_texto_vazio_ganha_o_da_leitura_nova_ou_sai(con, tmp_path):
    prova, codigos = fabrica.prova(con, quantas=3)
    _ligar_texto(con, codigos, "")
    with gravacao(con):
        con.execute("UPDATE prova SET externa = 'fcc:abc123' WHERE id = ?", (prova,))
    aviso = "As questões de números 1 e 2 referem-se à Lei Municipal nº 12."
    lida = {"questoes": [{"numero": 1, "texto": 1}, {"numero": 2, "texto": 1}, {"numero": 3, "texto": None}],
            "textos": {"1": {"conteudo": aviso, "imagens": []}}}  # fmt: skip
    (tmp_path / "fcc" / "lidas").mkdir(parents=True)
    (tmp_path / "fcc" / "lidas" / "abc123.json").write_text(json.dumps(lida), encoding="utf8")
    resumo, _ = correcao.corrigir(con, tmp_path)
    assert resumo["vazios"] == 2
    assert [(questoes.carregar(con, c)["texto"] or {}).get("conteudo") for c in codigos] == [aviso, aviso, None]
    assert con.execute("SELECT count(*) FROM texto_associado").fetchone()[0] == 1


# O comando


def _comando(pasta, fontes):
    return subprocess.run([sys.executable, "-m", "programa.corrigir_textos", "--dados", str(pasta), "--fontes", str(fontes)],
                          cwd=PROJETO, capture_output=True, text=True, timeout=120)  # fmt: skip


def test_comando_corrige_conta_e_guarda_o_relatorio(con, pasta, provado, tmp_path):
    con.close()
    saida = _comando(pasta, tmp_path / "fontes")
    assert saida.returncode == 0, saida.stderr
    assert "12 hífens corrigidos, em 1 questão e 0 textos de apoio" in saida.stdout
    relatorio = next((tmp_path / "fontes").glob("correcao-de-textos-*.txt")).read_text(encoding="utf8")
    assert "ban-deira > bandeira" in relatorio


def test_comando_recusa_com_o_programa_aberto(tmp_path):
    pasta = tmp_path / "dados"
    pasta.mkdir()
    with open(pasta / "programa.trava", "a+") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
        saida = _comando(pasta, tmp_path)
    assert saida.returncode != 0 and "O programa está aberto" in saida.stderr


def test_resumo_do_texto_continua_em_uma_linha():
    assert "\n" not in textos.resumo(TEXTO + "\n\n" + TEXTO)


def test_marca_sem_par_sai_da_questao_da_alternativa_e_do_texto(con):
    prova = fabrica.prova(con, lista=[fabrica.questao(1, enunciado="as atividades de ** ensino usam jogos"), fabrica.questao(2, enunciado="um **par** certo")])
    codigos = prova[1]
    a = _ligar_texto(con, codigos[:1], "**Um negrito que passa\nde uma linha** para a outra.")
    with gravacao(con):
        con.execute("UPDATE alternativa SET texto = 'estão inclusos** no projeto.' WHERE questao = ? AND letra = 'B'", (codigos[0],))
    antes = tuple(_alterada(con, codigos[1]))
    assert correcao.corrigir(con, so_hifens=True)[0]["marcas"] == 2
    q = _alterada(con, codigos[0])
    alternativas = [t for (t,) in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigos[0],))]
    assert q["enunciado"] == "as atividades de ensino usam jogos" and alternativas[1] == "**estão inclusos** no projeto."
    assert q["impressao"] == questoes.impressao_de(questoes.carregar(con, codigos[0])) and q["alterada_em"] == q["criada_em"]
    assert questoes.carregar_texto(con, a)["conteudo"] == "**Um negrito que passa**\n**de uma linha** para a outra."
    assert tuple(_alterada(con, codigos[1])) == antes
    assert correcao.corrigir(con, so_hifens=True)[0]["marcas"] == 0


@pytest.mark.parametrize("como_veio, certo", [
    ("a infl uência obti da", "a influência obtida"), ("A relaçã o e as funçõ es", "A relação e as funções"), ("Afi rmar", "Afirmar"),
    ("a anfitriã o recebeu", "a anfitriã o recebeu"), ("para ti mesmo", "para ti mesmo"), ("a manhã o vento", "a manhã o vento"),
    ("um fi o e um ti po", "um fio e um tipo"), ("a TI de hoje", "a TI de hoje"), ("a FI x", "a FI x"), ("golfi stas", "golfistas"),
])  # fmt: skip
def test_palavra_partida_por_um_espaco_se_junta(como_veio, certo):
    c = hifens.Contas()
    for palavra, n in {"influência": 90, "obtida": 90, "relação": 900, "funções": 900, "afirmar": 900, "anfitriã": 30, "anfitrião": 90, "o": 9000,
                       "manhã": 900, "manhão": 0, "ti": 90, "mesmo": 900, "fio": 90, "fix": 90, "fi": 80, "tipo": 900, "tide": 30, "de": 900, "golfistas": 6}.items():  # fmt: skip
        c.somar(f"{palavra} " * n)
    assert c.ligar(como_veio) == certo == c.juntar(como_veio)


def test_palavra_partida_com_pronome():
    """"tor-nando-se": só o primeiro hífen é da quebra de linha."""
    c = hifens.Contas()
    for _ in range(30):
        c.somar("o sineiro vai tornando a torre mais alta e verificou o sino")
    c.somar("a clero escola")
    assert c.juntar("O sino foi tor-nando-se rouco, e veri-ficou-se a corda.") == "O sino foi tornando-se rouco, e verificou-se a corda."
    for fica in ("dar-se-lhe um sino", "SI-NEI-RO", "o es-cle-ro-se", "clero-esco-la", "tor-nando-Se", "ver-se-ia"):
        assert c.juntar(fica) == fica
    # A leitura de uma prova nova usa a mesma regra, com as palavras do banco.
    vezes = {"tornando": 900, "tor": 3, "nando": 1}
    assert hifens.juntar(["foi tor-nando-se rouco"], lambda palavras: {p: vezes.get(p, 0) for p in palavras}) == ["foi tornando-se rouco"]
    assert hifens.juntar(["foi tor-nando-se rouco"], lambda palavras: dict.fromkeys(palavras, 0)) == ["foi tor-nando-se rouco"]
