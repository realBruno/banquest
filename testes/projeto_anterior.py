"""Projeto anterior de mentira, no formato do banco de lá, com questões inventadas."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

ESQUEMA = """
CREATE TABLE provas(id INTEGER PRIMARY KEY, banca TEXT, evento TEXT, orgao TEXT, sigla TEXT, cargo TEXT, ano INTEGER,
  nivel TEXT, parte TEXT, tipo TEXT, pdf TEXT, url TEXT, gab_url TEXT, gab_tipo TEXT, n_gab INTEGER, n_ext INTEGER);
CREATE TABLE materias(id INTEGER PRIMARY KEY, nome TEXT UNIQUE);
CREATE TABLE assuntos(id INTEGER PRIMARY KEY, materia_id INTEGER, nome TEXT);
CREATE TABLE textos(id INTEGER PRIMARY KEY, html TEXT, figs TEXT, rec TEXT);
CREATE TABLE questoes(id INTEGER PRIMARY KEY, prova_id INTEGER, numero INTEGER, tipo TEXT, texto_id INTEGER,
  enunciado TEXT, alts TEXT, nalt INTEGER, gabarito TEXT, anulada INTEGER, figs TEXT, alt_figs TEXT, rec TEXT,
  original INTEGER, materia_id INTEGER, assunto_id INTEGER, confianca REAL, comentario TEXT, comentario_url TEXT,
  ano INTEGER, banca TEXT, ordem INTEGER);
CREATE TABLE aparicoes(questao_id INTEGER, prova_id INTEGER, numero INTEGER);
"""


def pdf_inventado(caminho, paginas=2):
    """PDF A4 mínimo: em cada página, um quadrado escuro entre (100, 100) e (200, 200), a partir do topo."""
    objetos = ["<< /Type /Catalog /Pages 2 0 R >>", None]
    filhos = []
    for _ in range(paginas):
        desenho = b"0.2 0.3 0.7 rg 100 642 100 100 re f"
        objetos.append(f"<< /Length {len(desenho)} >>\nstream\n{desenho.decode()}\nendstream")
        objetos.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {len(objetos)} 0 R >>")
        filhos.append(f"{len(objetos)} 0 R")
    objetos[1] = f"<< /Type /Pages /Kids [{' '.join(filhos)}] /Count {paginas} >>"
    saida, lugares = b"%PDF-1.4\n", []
    for n, corpo in enumerate(objetos, 1):
        lugares.append(len(saida))
        saida += f"{n} 0 obj\n{corpo}\nendobj\n".encode()
    xref = len(saida)
    saida += f"xref\n0 {len(objetos) + 1}\n0000000000 65535 f \n".encode()
    saida += "".join(f"{lugar:010d} 00000 n \n" for lugar in lugares).encode()
    saida += f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    Path(caminho).write_bytes(saida)


FIGURA = [0, 90, 90, 210, 210]  # página 1, em volta do quadrado


def criar(pasta):
    """Duas provas do mesmo concurso inventado e uma da outra banca.

    Prova 10 (básicos, CE): 1 a 4 dependem do texto 500 (com figura); 2 é anulada; 3 tem matéria
    incerta; 4 também está na prova 11; 5 perdeu uma fórmula (fica para a etapa 3).
    Prova 11 (específicos, ME): 1 tem figura e justificativa da banca; 2 é "Não classificada".
    Prova 12 (Cesgranrio, ME): 1 aponta para um PDF que não existe.
    """
    projeto = Path(pasta)
    pdf_inventado(projeto / "dados" / "pdf" / "vila" / "prova.pdf")
    banco = projeto / "dados" / "questoes.db"
    banco.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(banco)) as con, con:
        con.executescript(ESQUEMA)
        con.executemany("INSERT INTO provas VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
            (10, "Cebraspe", "VILA_25", "Prefeitura de Vila Inventada", "PVI", "Analista de Nuvens", 2025, "Superior",
             "basicos", "CE", "pdf/vila/prova.pdf", "", "", "definitivo", 5, 5),
            (11, "Cebraspe", "VILA_25", "Prefeitura de Vila Inventada", "PVI", "Analista de Nuvens", 2025, "Superior",
             "especificos", "ME", "pdf/vila/prova.pdf", "", "", "preliminar", 2, 2),
            (12, "Cesgranrio", "PORTO_24", "Porto Fictício S.A.", "", "Técnico de Marés", 2024, "Médio",
             "especificos", "ME", "pdf/porto/sumiu.pdf", "", "", "definitivo", 1, 1),
        ])  # fmt: skip
        con.executemany("INSERT INTO materias VALUES (?, ?)", [(1, "Língua Portuguesa"), (2, "Administração de Vila"), (3, "Não classificada")])
        con.executemany("INSERT INTO assuntos VALUES (?, ?, ?)", [(1, 1, "Interpretação de textos"), (2, 2, "Prazos")])
        con.execute("INSERT INTO textos VALUES (500, ?, ?, '[]')", (
            "<p>A torre do relógio de Vila Inventada tem 3<sup>2</sup> degraus &amp; uma bandeira.</p>[[fig0]]<p>Fonte: inventada.</p>",
            json.dumps([FIGURA])))  # fmt: skip
        alts = lambda *a: json.dumps(list(a), ensure_ascii=False)  # noqa: E731
        q = [
            # id, prova, numero, tipo, texto, enunciado, alts, gabarito, anulada, figs, original, materia, assunto, confianca, comentario
            (1001, 10, 1, "CE", 500, "<p>A torre tem nove degraus.</p>", "[]", "C", 0, "[]", 0, 1, 1, 1.0, None),
            (1002, 10, 2, "CE", 500, "<p>A bandeira é azul.</p>", "[]", "X", 1, "[]", 0, 1, 1, 0.9, None),
            (1003, 10, 3, "CE", 500, "<p>O 1<sup>o</sup> degrau é de nuvem.</p>", "[]", "E", 0, "[]", 0, 1, None, 0.3, None),
            (1004, 10, 4, "CE", 500, "<p>O relógio não tem ponteiros.</p>", "[]", "E", 0, "[]", 0, 2, 2, 1.0, None),
            (1005, 10, 5, "CE", None, "<p>Calcule ∫ x dx.</p>", "[]", "C", 0, "[]", 1, 2, None, 1.0, None),
            (2001, 11, 1, "ME", None, "[[fig0]]<p>Conforme a figura, a cor do quadrado é</p>",
             alts("azul.", "verde.", "amarela.", "vermelha.", "branca."), "A", 0, json.dumps([FIGURA]), 0, 2, 2, 0.95,
             '<p class="aviso"><b>A banca mudou o gabarito de B para A depois dos recursos.</b></p><p>O quadrado é azul.</p>'),
            (2002, 11, 2, "ME", None, "<p>Qual é o prazo inventado?</p>",
             alts("1 dia.", "2 dias.", "3 dias.", "4 dias."), "D", 0, "[]", 0, 3, None, 0.0, None),
            (3001, 12, 1, "ME", None, "[[fig0]]<p>Na figura, a maré está</p>",
             alts("alta.", "baixa.", "parada.", "subindo."), "B", 0, json.dumps([FIGURA]), 0, 2, None, 1.0, None),
        ]  # fmt: skip
        con.executemany(
            "INSERT INTO questoes (id, prova_id, numero, tipo, texto_id, enunciado, alts, gabarito, anulada, figs, original,"
            " materia_id, assunto_id, confianca, comentario, nalt, alt_figs, rec, comentario_url, ano, banca, ordem)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 5, '[]', '[]', NULL, 2025, 'Cebraspe', ?)",
            [(*linha, n) for n, linha in enumerate(q)],
        )
        con.executemany("INSERT INTO aparicoes VALUES (?, ?, ?)",
                        [(linha[0], linha[1], linha[2]) for linha in q] + [(1004, 11, 9)])  # fmt: skip
    return projeto


# Para a segunda passada (programa/regras/recuperar.py): uma prova com texto e figuras de linhas.


def _circuito(pagina, x0, y0, x1, y1):
    """Um "circuito" inventado: contorno, dois fios e uma lâmpada, só de linhas (sem texto)."""
    import pymupdf

    pagina.draw_rect(pymupdf.Rect(x0, y0, x1, y1), color=(0, 0, 0), width=1)
    meio = (y0 + y1) / 2
    pagina.draw_line((x0, meio), (x0 + (x1 - x0) / 3, meio), width=1)
    pagina.draw_line((x1 - (x1 - x0) / 3, meio), (x1, meio), width=1)
    pagina.draw_circle(((x0 + x1) / 2, meio), min(x1 - x0, y1 - y0) / 6, width=1)


def pdf_com_figuras(caminho):
    import pymupdf

    documento = pymupdf.open()
    um = documento.new_page(width=595, height=842)
    _circuito(um, 60, 100, 250, 220)
    um.insert_text((40, 250), "1 Conforme a figura acima, a lâmpada acende.", fontname="helv", fontsize=9)
    _circuito(um, 330, 100, 450, 190)
    um.insert_text((322, 230), "3 A figura de linguagem do verso é a metáfora.", fontname="helv", fontsize=9)
    um.insert_text((322, 280), "2 O valor de x² é igual a 2.", fontname="helv", fontsize=9)
    dois = documento.new_page(width=595, height=842)
    dois.insert_text((40, 95), "Considere o esquema a seguir.", fontname="helv", fontsize=9)
    _circuito(dois, 60, 120, 250, 300)
    dois.insert_text((40, 365), "4 O esquema tem três resistores.", fontname="helv", fontsize=9)
    dois.insert_text((40, 395), "5 No circuito abaixo, a corrente é contínua.", fontname="helv", fontsize=9)
    _circuito(dois, 60, 405, 200, 455)
    dois.insert_text((40, 480), "6 A tensão vale 12 V.", fontname="helv", fontsize=9)
    dois.insert_text((40, 500), "7 A chave está aberta.", fontname="helv", fontsize=9)
    _circuito(dois, 60, 505, 200, 555)
    dois.insert_text((322, 100), "1 Quantas lâmpadas há no desenho?", fontname="helv", fontsize=9)
    tres = documento.new_page(width=595, height=842)
    _circuito(tres, 60, 60, 250, 200)
    tres.insert_text((40, 225), "Considerando a figura precedente, julgue os itens.", fontname="helv", fontsize=9)
    tres.insert_text((40, 255), "8 O circuito tem uma lâmpada.", fontname="helv", fontsize=9)
    tres.insert_text((40, 285), "9 A lâmpada está acesa.", fontname="helv", fontsize=9)
    tres.insert_text((322, 100), "10 Considere a figura a seguir.", fontname="helv", fontsize=9)
    tres.insert_text((322, 130), "11 Os cartões somam 21.", fontname="helv", fontsize=9)
    tres.insert_text((322, 160), "12 Há três cartões.", fontname="helv", fontsize=9)
    _circuito(tres, 330, 400, 520, 500)
    _circuito(tres, 60, 322, 250, 420)
    tres.insert_text((40, 440), "Com base na figura precedente, julgue o item.", fontname="helv", fontsize=9)
    tres.insert_text((40, 490), "13 O circuito é simples.", fontname="helv", fontsize=9)
    quatro = documento.new_page(width=595, height=842)
    quatro.insert_text((322, 40), "Julgue o item sobre obras.", fontname="helv", fontsize=9)
    quatro.insert_text((322, 62), "14 A obra terminou.", fontname="helv", fontsize=9)
    _circuito(quatro, 330, 90, 520, 250)
    quatro.insert_text((322, 282), "Considerando a figura precedente, julgue o item.", fontname="helv", fontsize=9)
    quatro.insert_text((322, 310), "15 Há um resistor.", fontname="helv", fontsize=9)
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    documento.save(caminho)


def criar_para_recuperar(pasta):
    """Prova 20 (CE): 4000 cita "a figura acima", que o projeto anterior não recortou; 4004 fala de
    figura de linguagem; 4001 e 4002 usam o texto 600, que cita "o esquema a seguir": a figura fica
    entre o texto e a questão 4001. 4002 tem um circuito próprio, dentro da região dela. 4005, também
    do texto 600, tem uma figura que o projeto anterior já recortou: ela não pode repetir no texto.
    4006 e 4007 usam o texto 700, que cita "a figura precedente"; o projeto anterior prendeu essa
    figura, que fica acima do texto, só à questão 4007. Texto 800 (cita "a figura a seguir"): a
    região da questão 4008 continua mais abaixo, e a figura recortada dela abre essa continuação.
    A figura é da questão: não passa para o texto. Texto 900: a região dele começa pela figura
    (precedente), que o projeto anterior não recortou. Texto 1100 (cita "a figura precedente"): a
    figura dele, logo acima, o projeto anterior prendeu à questão 4011, do grupo anterior (texto 1000).
    5001 e 5003 (do texto 600) perderam fórmulas e ficaram de fora.
    Prova 21 (ME): só 5002 e 5005, que ficaram de fora (5002: alternativas em figura e região em duas
    partes; 5005: anulada e sem nenhuma alternativa lida).
    Prova 22 (CE): 4003 entrou; 5004 ficou de fora. O teste tira a prova 22 daqui, como se fosse você.
    """
    projeto = Path(pasta)
    pdf_com_figuras(projeto / "dados" / "pdf" / "rio" / "prova.pdf")
    banco = projeto / "dados" / "questoes.db"
    with closing(sqlite3.connect(banco)) as con, con:
        con.executescript(ESQUEMA)
        con.executemany("INSERT INTO provas VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
            (pid, "Cebraspe", "RIO_25", "Companhia do Rio Inventado", "CRI", "Técnico de Luz", 2025, "Médio",
             "especificos", tipo, "pdf/rio/prova.pdf", "", "", "definitivo", 1, 1)
            for pid, tipo in ((20, "CE"), (21, "ME"), (22, "CE"))
        ])  # fmt: skip
        con.executemany("INSERT INTO materias VALUES (?, ?)", [(1, "Física"), (2, "Língua Portuguesa")])
        con.executemany("INSERT INTO assuntos VALUES (?, ?, ?)", [(1, 1, "Circuitos")])
        con.execute("INSERT INTO textos VALUES (700, '<p>Considerando a figura precedente, julgue os itens.</p>', '[]', ?)",
                    (json.dumps([[2, 35, 212, 290, 232]]),))
        con.execute("INSERT INTO textos VALUES (800, '<p>Considere a figura a seguir.</p>', '[]', ?)",
                    (json.dumps([[2, 318, 90, 560, 106]]),))
        con.execute("INSERT INTO textos VALUES (900, '<p>Com base na figura precedente, julgue o item.</p>', '[]', ?)",
                    (json.dumps([[2, 35, 320, 290, 450]]),))
        con.executemany("INSERT INTO textos VALUES (?, ?, '[]', ?)", [
            (1000, "<p>Julgue o item sobre obras.</p>", json.dumps([[3, 318, 30, 560, 46]])),
            (1100, "<p>Considerando a figura precedente, julgue o item.</p>", json.dumps([[3, 318, 272, 560, 288]]))])
        con.execute("INSERT INTO textos VALUES (600, '<p>Considere o esquema a seguir.</p>', '[]', ?)", (json.dumps([[1, 35, 80, 290, 105]]),))
        alts = lambda *a: json.dumps(list(a), ensure_ascii=False)  # noqa: E731
        rec = lambda *r: json.dumps(list(r))  # noqa: E731
        q = [
            # id, prova, numero, tipo, texto, enunciado, alts, gabarito, rec, original, materia, assunto, confianca, comentario
            (4000, 20, 1, "CE", None, "<p>Conforme a figura acima, a lâmpada acende.</p>", "[]", "C", rec([0, 35, 238, 290, 256]), 0, 1, 1, 1.0, None),
            (4004, 20, 3, "CE", None, "<p>A figura de linguagem do verso é a metáfora.</p>", "[]", "C", rec([0, 318, 220, 560, 236]), 0, 2, None, 1.0, None),
            (5001, 20, 2, "CE", None, "<p>O valor de \ufffd\ufffd\ufffd é igual a 2.</p>", "[]", "E", rec([0, 318, 268, 560, 286]), 1, 1, 1, 1.0, None),
            (4001, 20, 4, "CE", 600, "<p>O esquema tem três resistores.</p>", "[]", "E", rec([1, 35, 352, 290, 370]), 0, 1, 1, 1.0, None),
            (4002, 20, 5, "CE", 600, "<p>No circuito abaixo, a corrente é contínua.</p>", "[]", "C", rec([1, 35, 382, 290, 460]), 0, 1, 1, 1.0, None),
            (5003, 20, 6, "CE", 600, "<p>A tensão vale \uf031\uf032 V.</p>", "[]", "C", rec([1, 35, 468, 290, 486]), 1, 1, 1, 1.0, None),
            (4005, 20, 7, "CE", 600, "<p>A chave está aberta.</p>", "[]", "E", rec([1, 35, 492, 290, 560]), 0, 1, 1, 1.0, None),
            (4006, 20, 8, "CE", 700, "<p>O circuito tem uma lâmpada.</p>", "[]", "C", rec([2, 35, 245, 290, 262]), 0, 1, 1, 1.0, None),
            (4007, 20, 9, "CE", 700, "<p>A lâmpada está acesa.</p>", "[]", "E", rec([2, 35, 275, 290, 292]), 0, 1, 1, 1.0, None),
            (4008, 20, 11, "CE", 800, "<p>Os cartões somam 21.</p>", "[]", "C", rec([2, 318, 120, 560, 136], [2, 318, 400, 560, 500]), 0, 1, 1, 1.0, None),
            (4009, 20, 12, "CE", 800, "<p>Há três cartões.</p>", "[]", "C", rec([2, 318, 150, 560, 166]), 0, 1, 1, 1.0, None),
            (4010, 20, 13, "CE", 900, "<p>O circuito é simples.</p>", "[]", "C", rec([2, 35, 480, 290, 497]), 0, 1, 1, 1.0, None),
            (4011, 20, 14, "CE", 1000, "<p>A obra terminou.</p>", "[]", "C", rec([3, 318, 52, 560, 262]), 0, 1, 1, 1.0, None),
            (4012, 20, 15, "CE", 1100, "<p>Há um resistor.</p>", "[]", "C", rec([3, 318, 300, 560, 316]), 0, 1, 1, 1.0, None),
            (5002, 21, 1, "ME", None, "<p>Quantas lâmpadas há no desenho?</p>",
             alts("[[fig0]]", "[[fig1]]", "<p>três</p>", "<p>quatro</p>", "<p>cinco</p>"), "B",
             rec([1, 318, 85, 560, 200], [1, 318, 205, 560, 260]), 1, 2, None, 0.2, "<p>Gabarito mantido.</p>"),
            (5005, 21, 2, "ME", None, "<p>A soma \ufffd vale</p>", "[]", "X", rec([1, 318, 270, 560, 300]), 1, 2, None, 1.0, None),
            (4003, 22, 1, "CE", None, "<p>A lâmpada é de nuvem.</p>", "[]", "E", rec([1, 35, 510, 290, 528]), 0, 1, 1, 1.0, None),
            (5004, 22, 2, "CE", None, "<p>A conta dá \ufffd.</p>", "[]", "C", rec([1, 35, 540, 290, 558]), 1, 1, 1, 1.0, None),
        ]  # fmt: skip
        con.executemany(
            "INSERT INTO questoes (id, prova_id, numero, tipo, texto_id, enunciado, alts, gabarito, rec, original,"
            " materia_id, assunto_id, confianca, comentario, anulada, nalt, figs, alt_figs, comentario_url, ano, banca, ordem)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?, 0, 5, '[]', '[]', NULL, 2025, 'Cebraspe', ?)",
            [(*linha, n) for n, linha in enumerate(q)],
        )
        con.executemany("INSERT INTO aparicoes VALUES (?, ?, ?)", [(linha[0], linha[1], linha[2]) for linha in q])
        con.execute("UPDATE questoes SET figs = ? WHERE id = 4005", (rec([1, 60, 505, 200, 555]),))
        con.execute("UPDATE questoes SET figs = ? WHERE id = 4007", (rec([2, 60, 60, 250, 200]),))
        con.execute("UPDATE questoes SET figs = ? WHERE id = 4008", (rec([2, 330, 400, 520, 500]),))
        con.execute("UPDATE questoes SET figs = ? WHERE id = 4011", (rec([3, 330, 90, 520, 250]),))
    return projeto
