"""Caderno, gabaritos e páginas inventados com a diagramação dos concursos do IFSP. Tudo aqui é inventado.

O caderno, para o leitor aprender a lidar:

- capa com "ORIENTAÇÕES" e tópicos "•", sem alternativas;
- no alto das páginas de questões, "Cargo: Analista de Nuvens – Edital nº 99/2026";
- título de seção em negrito e maiúsculas, em duas linhas, logo antes da questão 1;
- "1" em negrito, grande, e o enunciado na mesma linha; alternativas "(A)" a "(D)" com a letra em negrito;
- uma palavra quebrada no fim da linha com hífen invisível ("inven-" / "tado").

Os gabaritos: por cargo ("Gabarito Definitivo" e "Prova Analista de Nuvens", ou "GABARITO – X"), em
tabela (número numa linha, letra na seguinte; "ANULADA"), e um comunicado com vários cargos ("CARGO: X")
em que "D*" é gabarito alterado.

As páginas do site são HTML pequenos com a mesma forma das do Drupal do instituto.

Usa a fonte DejaVu do sistema.
"""

import pymupdf

from testes.prova_ufsc_em_pdf import NEGRITO, Pagina, disponivel  # noqa: F401

MARGEM = 40
CABECALHO = "MINISTÉRIO DA EDUCAÇÃO\nINSTITUTO FEDERAL DE EDUCAÇÃO, CIÊNCIA E TECNOLOGIA DE NUVENS\nCOMISSÃO ORGANIZADORA DO CONCURSO PÚBLICO EDITAL 99/2026\nRua das Nuvens, 625 – Céu - 01109-010 – Nuvens/SP"


def respostas_certas():
    """A resposta de cada questão do caderno; None é anulada."""
    return {1: "B", 2: "D", 3: None, 4: "A", 5: "C", 6: "B"}


def _questao(p, numero, enunciado, alternativas, espacada=False):
    p.y += 8
    largura = pymupdf.Font(fontfile=str(NEGRITO)).text_length(str(numero), fontsize=14)
    p.texto(MARGEM, str(numero), negrito=True, tamanho=14, avancar=False)
    p.texto(MARGEM + largura + 6, enunciado)
    for letra, alternativa in zip("ABCD", alternativas):
        rotulo = f"( {letra} )" if espacada else f"({letra})"  # "( A )": os cadernos de 2023 em diante
        if isinstance(alternativa, tuple):  # duas linhas
            p.texto(MARGEM, rotulo, negrito=True, avancar=False)
            p.texto(MARGEM + 28, alternativa[0])
            p.texto(MARGEM + 28, alternativa[1])
            continue
        p.texto(MARGEM, rotulo, negrito=True, avancar=False)
        p.texto(MARGEM + 28, alternativa)


def caderno(caminho, cargo="Analista de Nuvens", edital="99/2026", espacada=False):
    """Com `espacada`, as alternativas vêm "( A )", com espaços."""
    doc = pymupdf.open()
    capa = Pagina(doc)
    capa.texto(MARGEM, f"CONCURSO PÚBLICO – EDITAL Nº {edital}", negrito=True)
    capa.texto(MARGEM, f"Cargo: {cargo}", negrito=True)
    capa.texto(MARGEM, "ORIENTAÇÕES", negrito=True)
    for linha in ("• A Prova Objetiva possui 6 (seis) questões inventadas.", "• Não será permitido usar o guarda-chuva na sala."):
        capa.texto(MARGEM, linha)

    p = Pagina(doc)
    p.texto(MARGEM, "2", tamanho=9)
    p.texto(300, f"Cargo: {cargo} – Edital nº {edital}", tamanho=9)
    p.y += 6
    p.texto(MARGEM, "LEGISLAÇÃO DAS NUVENS E", negrito=True)
    p.texto(MARGEM, "CONHECIMENTOS GERAIS", negrito=True)
    _questao(p, 1, "Segundo a lei inventada das nuvens, a chuva cai", ["para cima.", "de lado.", "em espiral.", "para baixo."], espacada)
    _questao(p, 2, "O vento inventado sopra", ["só de dia.", "só à noite.", "nunca.", ("quando a nuvem é inven\xad", "tada pelo céu.")], espacada)
    _questao(p, 3, "Quantas nuvens cabem num céu pequeno?", ["Uma.", "Duas.", "Três.", "Quatro."], espacada)

    p = Pagina(doc)
    p.texto(MARGEM, "3", tamanho=9)
    p.texto(300, f"Cargo: {cargo} – Edital nº {edital}", tamanho=9)
    p.y += 6
    p.texto(MARGEM, "CONHECIMENTOS ESPECÍFICOS", negrito=True)
    _questao(p, 4, "A nuvem que traz granizo inventado é a", ["cúmulo-nimbo.", "cirro.", "névoa.", "estrato."], espacada)
    _questao(p, 5, "Se uma nuvem leva 2 horas por cidade, em 3 cidades leva", ["2 horas.", "5 horas.", "6 horas.", "9 horas."], espacada)
    _questao(p, 6, "Quem mede a chuva inventada?", ["O termômetro.", "O pluviômetro.", "O barômetro.", "A bússola."], espacada)
    doc.save(caminho)
    return caminho


def _tabela(p, respostas, alteradas=()):
    for numero, letra in sorted(respostas.items()):
        p.texto(MARGEM, str(numero))
        p.texto(MARGEM, ("ANULADA" if letra is None else letra) + ("*" if numero in alteradas else ""))


def caderno_antigo(caminho, cargo="Analista de Garoas", edital="233/2015"):
    """Como os de 2015: "1. enunciado" todo em negrito e alternativas "a)" a "e)", algumas continuando
    na linha de baixo sem recuo; na questão 2, uma linha "c)" do enunciado antes das alternativas (fora
    de ordem: não é alternativa)."""
    doc = pymupdf.open()
    capa = Pagina(doc)
    capa.texto(MARGEM, f"CONCURSO PÚBLICO – EDITAL Nº {edital}", negrito=True)
    capa.texto(MARGEM, "Leia: a) as instruções; b) o caderno.")
    p = Pagina(doc)
    p.texto(200, f"Área: {cargo} - Edital nº {edital}", tamanho=9)
    p.texto(MARGEM, "LÍNGUA PORTUGUESA", negrito=True)
    questoes = [("A garoa inventada cai", [("de cima.", "Às vezes, de lado."), ("de baixo, quando o vento", "sopra do norte."), "de lado.", "em roda.", ("nunca, e a", "frase acaba aqui.")], ()),
                ("Sobre as garoas, considere:", ["só I.", "só II.", "I e II.", "nenhuma.", "todas"], ("c) uma linha do enunciado",)),
                ("Quantas garoas cabem num dia?", ["Uma.", "Duas.", "Três.", "Quatro.", "Cinco."], ())]
    for numero, (enunciado, alternativas, antes) in enumerate(questoes, start=1):
        p.y += 8
        p.texto(MARGEM, f"{numero}. {enunciado}", negrito=True)
        for linha in antes:
            p.texto(MARGEM, linha)
        for letra, alternativa in zip("abcde", alternativas):
            linhas = alternativa if isinstance(alternativa, tuple) else (alternativa,)
            p.texto(MARGEM, f"{letra}) {linhas[0]}")
            for continuacao in linhas[1:]:  # na linha de baixo, sem recuo
                p.texto(MARGEM, continuacao)
        if numero == 1:
            p.texto(MARGEM, "Considere o boletim da garoa para a questão 2.")  # depois do "e)" que termina em ponto: não é dele
        if numero == 2:
            p.texto(MARGEM, "CONHECIMENTOS ESPECÍFICOS", negrito=True)  # título em negrito: não continua o "e)" sem ponto
    doc.save(caminho)
    return caminho


def gabarito_por_cargo(caminho, rotulo, respostas, titulo="Gabarito Definitivo"):
    """`rotulo`: "Prova Analista de Nuvens" ou "GABARITO – ANALISTA DE NUVENS"."""
    doc = pymupdf.open()
    p = Pagina(doc)
    for linha in CABECALHO.splitlines():
        p.texto(MARGEM, linha, tamanho=9)
    if titulo:
        p.texto(MARGEM, titulo, negrito=True)
    p.texto(MARGEM, rotulo, negrito=True)
    p.texto(MARGEM, "Questão")
    p.texto(MARGEM, "Resposta")
    _tabela(p, respostas)
    doc.save(caminho)
    return caminho


def grade_por_area(caminho, areas):
    """Uma página só: cabeçalho, a legenda "* (Questão anulada)" e, para cada área, o nome numa linha (ou
    em duas, se tiver "/") e a grade "1 B  5 A" (duas colunas). `areas`: [(nome, {n: letra ou None})]."""
    doc = pymupdf.open()
    p = Pagina(doc)
    for linha in CABECALHO.splitlines():
        p.texto(MARGEM, linha, tamanho=9)
    p.texto(MARGEM, "Gabaritos definitivos – Retificação em razão do Comunicado 9/2027", tamanho=9)
    p.texto(MARGEM, "* (Questão anulada)", tamanho=9)
    for nome, respostas in areas:
        for parte in nome.split("/"):
            p.texto(MARGEM, parte.strip(), tamanho=9)
        metade = (len(respostas) + 1) // 2
        numeros = sorted(respostas)
        for a, b in zip(numeros[:metade], numeros[metade:] + [None]):
            celulas = [f"{n} {respostas[n] or '*'}" for n in (a, b) if n is not None]
            p.texto(MARGEM, "  ".join(celulas), tamanho=9)
    doc.save(caminho)
    return caminho


def area_de_atuacao(caminho, areas):
    """Uma área por página: "Gabarito", o edital, "1. ÁREA DE ATUAÇÃO: NUVENS" (na segunda, o "2." numa linha
    e o resto na outra), "Número da questão / Alternativa", e cada número e letra numa linha; "ANULADA"."""
    doc = pymupdf.open()
    for k, (nome, respostas) in enumerate(areas, start=1):
        p = Pagina(doc)
        p.texto(MARGEM, "Gabarito")
        p.texto(MARGEM, "Concurso Público Edital Nº 99/2026")
        if k == 1:
            p.texto(MARGEM, f"{k}. ÁREA DE ATUAÇÃO: {nome}", negrito=True)
        else:
            p.texto(MARGEM, f"{k}.", negrito=True)
            p.texto(MARGEM, f"ÁREA DE ATUAÇÃO: {nome}", negrito=True)
        for linha in ("Número da", "questão", "Alternativa"):
            p.texto(MARGEM, linha)
        for numero, letra in sorted(respostas.items()):
            p.texto(MARGEM, str(numero))
            p.texto(MARGEM, letra or "ANULADA")
    doc.save(caminho)
    return caminho


def comunicado(caminho, cargos):
    """`cargos`: [(nome, {n: letra}, alteradas)], um por página."""
    doc = pymupdf.open()
    for nome, respostas, alteradas in cargos:
        p = Pagina(doc)
        for linha in CABECALHO.splitlines():
            p.texto(MARGEM, linha, tamanho=9)
        p.texto(MARGEM, "COMUNICADO N.º 1/2027 – torna público o GABARITO DEFINITIVO das provas", tamanho=9)
        p.texto(MARGEM, f"CARGO: {nome}", negrito=True)
        for _ in range(2):
            p.texto(MARGEM, "QUESTÃO")
            p.texto(MARGEM, "GABARITO")
        _tabela(p, respostas, alteradas)
        if alteradas:
            p.texto(MARGEM, "* Gabarito alterado")
    doc.save(caminho)
    return caminho


def lista(editais, seguinte=None):
    """A página /editais: `editais` [(caminho, título)]."""
    itens = "".join(f'<li><a href="{c}">{t}</a></li>' for c, t in editais)
    pager = f'<li class="pager-next"><a title="Ir para a próxima página" href="{seguinte}">próximo ›</a></li>' if seguinte else ""
    return f'<html><body><a href="/">Início</a><ul>{itens}</ul><ul class="pager">{pager}</ul></body></html>'.encode()


def edital(publicacoes):
    """A página do edital: `publicacoes` [(data dd/mm/aaaa, título, caminho)]."""
    itens = "".join(f'<li><a href="{c}">{d} - {t}</a></li>' for d, t, c in publicacoes)
    return f'<html><body><a href="/editais">Editais</a><ul>{itens}</ul></body></html>'.encode()


def publicacao(arquivos):
    """A página de uma publicação: `arquivos` [caminho]."""
    itens = "".join(f'<span class="file"><a href="{c}" type="application/pdf">{c.rsplit("/", 1)[-1]}</a></span>' for c in arquivos)
    return f'<html><head><link href="/sites/default/files/css/css_x.css"></head><body>{itens}<a href="/editais">Editais</a></body></html>'.encode()
