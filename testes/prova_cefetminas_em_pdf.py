"""Páginas e PDFs inventados no jeito da Fundação CEFETMINAS, para os testes. Nada aqui vem de prova de
verdade: o instituto, os cargos, os textos e as questões são inventados."""

import html

from testes.prova_ufsc_em_pdf import Pagina, disponivel  # noqa: F401 (usado pelos testes)


def _escapar(texto):
    return html.escape(texto, quote=True)


def lista(processos, pagina=1, total=1):
    """A página da lista: cartões com o nome do processo, o formulário ASP.NET e o botão "»"."""
    cartoes = "".join(
        f'<div class="card"><a id="lnkImagem_{k}" href="processo_seletivo_detalhes.aspx?id={codigo}"><img src="x.png" /></a>'
        f'<a id="lnkTitulo_{k}" href="processo_seletivo_detalhes.aspx?id={codigo}">{_escapar(nome)}</a></div>'
        for k, (codigo, nome) in enumerate(processos)
    )
    desligado = ' disabled="disabled"' if pagina >= total else ""
    return (
        '<html><body><form method="post" action="./processo_seletivo.aspx" id="form1">'
        f'<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="estado-{pagina}" />'
        '<input type="hidden" name="__EVENTVALIDATION" id="__EVENTVALIDATION" value="valida&amp;cao" />'
        '<input name="ctl00$txtLogin" type="text" id="txtLogin" />'
        '<input type="submit" name="ctl00$cmdEntrar" value="Entrar" id="cmdEntrar" />'
        f"{cartoes}"
        f'Página <span id="ContentPlaceHolder1_lblPaginaAtual">{pagina}</span> de <span id="ContentPlaceHolder1_lblTotalPaginas">{total}</span>'
        f'<input type="submit" name="ctl00$ContentPlaceHolder1$btnProximo" value="»" id="ContentPlaceHolder1_btnProximo"{desligado} class="btn" />'
        "</form></body></html>"
    ).encode()


def concurso(nome, documentos, texto=""):
    """A página de um processo: [(título, endereço relativo, "dd/mm/aaaa hh:mm:ss")], em duas grades (a de
    todos e a da categoria), como no site."""
    linhas = []
    for grade in ("gridDocumentosTodos", "gridDocumentosResultados"):
        for k, (titulo, href, quando) in enumerate(documentos):
            linhas.append(
                f'<tr><td><a id="ContentPlaceHolder1_{grade}_hypDocumento_{k}" class="fake-link-display" href="{href}" target="_blank">'
                f'{_escapar(titulo)}</a></td><td><div class="linha-publicacao">'
                f'<span id="ContentPlaceHolder1_{grade}_lblData_{k}">{quando}</span>'
                f'<a id="ContentPlaceHolder1_{grade}_hypDocumentoPDF_{k}" href="{href}"><img src="../imagens/pdf.gif" /></a></div></td></tr>'
            )
    return (f"<html><body><script>var x = 'concurso público';</script><h1>{_escapar(nome)}</h1><p>{_escapar(texto)}</p>"
            f"<table>{''.join(linhas)}</table></body></html>").encode()  # fmt: skip


# Os PDFs (fonte DejaVu do sistema)

import pymupdf  # noqa: E402

MARGEM = 40


def respostas_certas():
    """A resposta de cada questão do caderno; None é anulada."""
    return {1: "B", 2: "D", 3: None, 4: "A", 5: "C", 6: "E"}


def _questao(p, numero, enunciado, alternativas, antes=()):
    p.y += 8
    p.texto(MARGEM, f"QUESTÃO {numero:02d}", negrito=True, tamanho=14)
    p.y += 4
    for linha in (enunciado, *antes):
        p.texto(MARGEM, linha)
    for letra, alternativa in zip("abcde", alternativas):
        linhas = alternativa if isinstance(alternativa, tuple) else (alternativa,)
        p.texto(MARGEM, f"{letra}) {linhas[0]}")
        for continuacao in linhas[1:]:  # a alternativa continua na linha de baixo, sem recuo
            p.texto(MARGEM, continuacao)


def caderno(caminho, cargo="nuvens"):
    """Capa com instruções (e um "a)" que não é alternativa), cabeçalho "IFX - PEBTT - nuvens" nas
    páginas, "QUESTÃO 01" em negrito, alternativas "a)" a "e)"; no fim, a folha de rascunho."""
    doc = pymupdf.open()
    capa = Pagina(doc)
    capa.texto(MARGEM, "INSTRUÇÕES GERAIS", negrito=True)
    for linha in ("ATENÇÃO: FOLHA DE RESPOSTAS SEM ASSINATURA NÃO TEM VALIDADE", "a) A prova inventada terá 4 horas de duração.",
                  "b) Não haverá substituição da Folha de Respostas."):  # fmt: skip
        capa.texto(MARGEM, linha)

    p = Pagina(doc)
    p.texto(400, f"IFX - PEBTT - {cargo}", tamanho=9)
    p.y += 6
    p.texto(MARGEM, "LÍNGUA PORTUGUESA", negrito=True, tamanho=12)
    _questao(p, 1, "Segundo a lei inventada das nuvens, a chuva cai", ["para cima.", "para baixo.", "de lado.", "em espiral.", "nunca."])
    _questao(p, 2, "Sobre o vento inventado, considere:", ["só I.", "só II.", "I e II.", "II e III.", "I, II e III."],
             antes=("c) uma frase do enunciado que começa como alternativa.",))  # fmt: skip
    _questao(p, 3, "Quantas nuvens cabem num céu pequeno?", ["Uma.", "Duas.", "Três.", "Quatro.", "Cinco."])
    p.y = 800
    p.texto(300, "4", negrito=True)  # o número da página, em negrito, como a questão seguinte

    p = Pagina(doc)
    p.texto(400, f"IFX - PEBTT - {cargo}", tamanho=9)
    p.y += 6
    p.texto(MARGEM, "CONHECIMENTOS ESPECÍFICOS", negrito=True, tamanho=12)
    _questao(p, 4, "A nuvem que traz granizo inventado é a", ["cúmulo-nimbo.", "cirro.", "névoa.", "estrato.", "garoa."])
    _questao(p, 5, "Se uma nuvem leva 2 horas por cidade, em 3 cidades leva", ["2 horas.", "5 horas.", "6 horas.", "9 horas.", "12 horas."])
    _questao(p, 6, "Quem mede a chuva inventada?", ["O termômetro.", "O barômetro.", "A bússola.", "O relógio.", ("O pluviômetro,", "que mede", "a chuva.")])

    p = Pagina(doc)  # a folha de rascunho do gabarito, com as bolinhas em duas colunas
    for numero in range(1, 10):  # 07 em diante seriam questões falsas, a continuação da prova
        p.texto(60, f"{numero:02d}", negrito=True, avancar=False)
        p.texto(90, "A B C D E", negrito=True)
    p.texto(300, "GABARITO (RASCUNHO)", negrito=True)

    p = Pagina(doc)
    p.texto(MARGEM, "RASCUNHO", negrito=True, tamanho=14)
    p.texto(MARGEM, "QUESTÃO 07", negrito=True, tamanho=14)
    p.texto(MARGEM, "a) linha do rascunho")
    doc.save(caminho)
    return caminho


def gabarito_do_sistema(caminho, cargos, concurso="IFX - Instituto Federal Inventado - Concurso Público para Docentes (PEBTT)", selo=True, dobradas=()):
    """A tabela que o sistema da fundação gera: cabeçalho em toda página, o cargo, "GABARITO CADERNO TIPO
    1", e as linhas "Disciplina Questão Resposta Peso". `cargos`: [(nome, respostas, trocadas)]. Anulada:
    "1" com o selo vermelho "ANULADA" por cima; trocada depois dos recursos: letra minúscula. Cada cargo
    numa página nova; o primeiro passa de uma página (a continuação vem sem o cargo). Sem `selo`, a
    anulada é só o "1" (há gabaritos assim). Nas questões de `dobradas`, a letra vem escrita duas vezes,
    quase por cima (há PDFs assim)."""
    doc = pymupdf.open()
    copias = []

    def pagina():
        p = Pagina(doc)
        p.y = 30
        p.texto(491, "GABARITOS", tamanho=9)
        p.texto(477, "7/2/2027 9:37 am", tamanho=9)
        p.texto(24, concurso, tamanho=9)
        return p

    for k, (nome, respostas, trocadas, *tipo) in enumerate(cargos):  # com um quarto item: o tipo da prova
        p = pagina()
        if nome:  # sem nome: o bloco começa sem a linha do cargo
            p.texto(35, nome, negrito=True, tamanho=9)
        p.y += 6
        p.texto(28, "GABARITO CADERNO TIPO", negrito=True, tamanho=9, avancar=False)
        p.texto(168, str(tipo[0]) if tipo else "1", negrito=True, tamanho=9)
        p.texto(28, "Disciplina", tamanho=9, avancar=False)
        for x, palavra in ((292, "Questão"), (346, "Resposta")):
            p.texto(x, palavra, tamanho=9, avancar=False)
        p.texto(400, "Peso", tamanho=9)
        for numero, letra in sorted(respostas.items()):
            if k == 0 and numero == 4:
                p = pagina()
            disciplina = "Língua Portuguesa" if numero <= 3 else "Conhecimento Específico"
            p.texto(28, disciplina, tamanho=9, avancar=False)
            p.texto(295, str(numero), tamanho=9, avancar=False)
            if letra is None:
                p.texto(346, "1", tamanho=9, avancar=False)
                if selo:
                    p.p.insert_text((332, p.y), "ANULADA", fontname="dvb", fontsize=7, color=(0.96, 0.26, 0.21))
            else:
                p.texto(346, letra.lower() if numero in trocadas else letra, tamanho=9, avancar=False)
                if numero in dobradas:  # a cópia vem depois, no fim da página, como nos PDFs reais
                    copias.append((len(doc) - 1, p.y, letra))
            p.texto(403, "2,00" if numero > 3 else "1,00", tamanho=9)
    for numero_da_pagina, y, letra in copias:
        pagina_da_copia = doc[numero_da_pagina]
        pagina_da_copia.insert_text((500, 820), "fim", fontname="dvs", fontsize=9)  # outra coisa escrita antes, longe dali
        pagina_da_copia.insert_text((346.4, y - 2), letra, fontname="dvs", fontsize=9)
    doc.save(caminho)
    return caminho


def gabarito_com_cargo(caminho, cargos):
    """A tabela com o nível e o cargo em cada linha (com as linhas da grade desenhadas). `cargos`: [(nível,
    cargo, respostas)] ou [(nível, cargo, respostas, tipo)], e aí com a coluna "Tipo de Prova"; "Anulada"
    escrito por extenso."""
    doc = pymupdf.open()
    p = Pagina(doc)
    com_tipo = any(len(c) == 4 for c in cargos)
    larguras = [70, 150, 110, 50, 60, 30] + ([50] if com_tipo else [])
    linhas = [["NÍVEL", "CARGO", "DISCIPLINA", "QUESTÕES", "RESPOSTAS", "PESO"] + (["Tipo de Prova"] if com_tipo else [])]
    for nivel, cargo, respostas, *tipo in cargos:
        for numero, letra in sorted(respostas.items()):
            linhas.append([nivel, cargo, "Língua Portuguesa", str(numero), letra or "Anulada", "2"] + [str(t) for t in tipo])
    y = 60
    for linha in linhas:
        x = 30
        for largura, celula in zip(larguras, linha):
            p.p.draw_rect(pymupdf.Rect(x, y, x + largura, y + 14), color=(0, 0, 0), width=0.5)
            p.p.insert_text((x + 2, y + 10), celula, fontname="dvs", fontsize=7)
            x += largura
        y += 14
    doc.save(caminho)
    return caminho


def folha_de_respostas(caminho, cargo, respostas, duas=()):
    """A folha desenhada: capa, e numa página "GABARITO DEFINITIVO", o cargo, e linhas "01. A B C D E" com
    as letras dentro de bolinhas; a da resposta pintada. Anulada: "ANULADA" no lugar das letras. Nas
    questões de `duas`, a bolinha "A" também vem pintada (erro de quem fez a folha)."""
    doc = pymupdf.open()
    capa = Pagina(doc)
    capa.texto(MARGEM, "GABARITO", negrito=True, tamanho=20)
    capa.texto(MARGEM, cargo)
    p = Pagina(doc)
    p.texto(MARGEM, "Centro Federal Inventado")
    p.texto(MARGEM, "GABARITO DEFINITIVO", negrito=True)
    p.texto(MARGEM, cargo.upper(), negrito=True)
    p.y += 10
    escuro = (0.14, 0.12, 0.13)
    for numero, letra in sorted(respostas.items()):
        p.texto(300, f"{numero:02d}.", tamanho=9, avancar=False)
        if letra is None:
            p.texto(330, "ANULADA", negrito=True, tamanho=9)
            continue
        for k, opcao in enumerate("ABCDE"):
            x = 322 + 15 * k
            centro = pymupdf.Point(x + 2.5, p.y - 3)
            if opcao == letra or (opcao == "A" and numero in duas):
                p.p.draw_circle(centro, 5.5, color=escuro, fill=escuro)
            else:
                p.p.draw_circle(centro, 5.5, color=escuro)
            p.texto(x, opcao, tamanho=7, avancar=False)
        p.y += 16
    doc.save(caminho)
    return caminho


def gabarito_sem_grade(caminho, areas):
    """Tabela sem linhas e sem peso: no alto "Todos Cargos | Todos Campus  Disciplina Questão Resposta";
    em cada linha a área (no meio da coluna), a disciplina, o número e a letra ("Anulada" por extenso).
    `areas`: [(área, respostas)], cada área numa página."""
    doc = pymupdf.open()
    for area, respostas in areas:
        p = Pagina(doc)
        p.texto(75, "IFX - Instituto Federal Inventado - Concurso Público para Docentes", tamanho=9)
        p.texto(144, "Todos Cargos | Todos Campus", tamanho=9, avancar=False)
        for x, palavra in ((403, "Disciplina"), (483, "Questão")):
            p.texto(x, palavra, tamanho=9, avancar=False)
        p.texto(523, "Resposta", tamanho=9)
        for numero, letra in sorted(respostas.items()):
            if area:  # área "" é a tabela sem a coluna da área
                p.texto(150, area, tamanho=9, avancar=False)
            p.texto(389, "Português" if numero < 3 else "Específicos", tamanho=9, avancar=False)
            p.texto(496, str(numero), tamanho=9, avancar=False)
            p.texto(536 if letra else 526, letra or "Anulada", tamanho=9)
    doc.save(caminho)
    return caminho
