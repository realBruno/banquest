"""COPERVE-UFSC (Comissão Permanente do Vestibular da Universidade Federal de Santa Catarina).

A página "Outros Concursos" (coperve.ufsc.br/outros-concursos/) lista os concursos da UFSC e do
Hospital Universitário, cada um num endereço próprio ("001ddp2026.concursos.ufsc.br",
"062ddp2016.paginas.ufsc.br"). Na página do concurso, ou numa página "Provas e Gabaritos" dela, uma
tabela tem uma linha por cargo (ou campo de conhecimento, nos concursos de professor): o nome, a
prova objetiva e o gabarito.

O gabarito pode já ser o definitivo ("novo_gabarito_76_administrador_ingles.pdf",
"gabarito_79_auditor_ingles_definitivo.pdf", "Historia_gabarito_objetiva_alterado.pdf") ou o
preliminar, acompanhado de um "Comunicado Oficial" com as alterações depois dos recursos ("Anular a
questão 22", "Alterar o gabarito da questão 16, de B para E, da prova para o campo de conhecimento:
Matemática"). O preliminar só vale com o comunicado, e só quando cada alteração do comunicado tem
dona certa; senão, as provas do concurso ficam sem gabarito.

Nas provas dos técnicos, as questões 23 a 25 vêm duas vezes: em espanhol e em inglês (o candidato
escolhe na inscrição), com um gabarito para cada língua. Fica o inglês, com o gabarito do inglês.

Ficam de fora as provas dissertativas e práticas, e as páginas antigas (2003 a 2012 e o servidor
"antiga.coperve") cujo certificado de segurança não se confirma. Não há robots.txt (22/12/2026).
Ver PLANO-MAIS-QUESTOES.md.
"""

import html
from collections import Counter
import json
import re
import unicodedata
import urllib.error
import urllib.parse
from pathlib import Path

from programa.fontes import fgv, nucepe, rede, uece
from programa.regras import pdf

SITE = "https://coperve.ufsc.br/"
LISTA = SITE + "outros-concursos/"
BANCA = "COPERVE-UFSC"
PASTA = "ufsc"

_FORA = re.compile(r"dissert|discurs|pr[áa]tic|resultado|recurso|espelho|padr[ãa]o\s+de\s+resposta|t[íi]tulos|reda[çc][ãa]o", re.I)
_GABARITO = re.compile(r"gabarit|(?:^|[_\-/])gab(?:[_\-.]|$)", re.I)
_DEFINITIVO_NO_NOME = re.compile(r"novo[_\-]gabarito|definitiv|alterad", re.I)
_COMUNICADO = re.compile(r"altera\w*[\s_\-]*(?:de[\s_\-]*|do[\s_\-]*)?gabarit|alteragabarito|comunicado.{0,30}gabarit|gabarit.{0,30}comunicado", re.I)


def _limpo(texto):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", texto or ""))).strip()


def _sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def _chave(texto):
    return re.sub(r"[^a-z0-9]+", " ", _sem_acento(texto or "").lower()).strip()


def e_concurso(nome):
    return bool(re.match(r"\s*concurso\s+p[úu]blico\b", nome or "", re.I))


def ler_lista(texto):
    """[(url, nome)] dos concursos da página "Outros Concursos". Um endereço que serve a mais de um
    concurso é uma lista geral de editais, não a página de um concurso: fica de fora."""
    achados = []
    for url, rotulo in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', texto, re.S | re.I):
        nome = _limpo(rotulo)
        if e_concurso(nome):
            achados.append((html.unescape(url).strip(), nome))
    quantos = {}
    for url, _ in achados:
        quantos[url] = quantos.get(url, 0) + 1
    saida, vistos = [], set()
    for url, nome in achados:
        if quantos[url] == 1 and url not in vistos:
            vistos.add(url)
            saida.append((url, nome))
    return saida


def ano_do_edital(nome):
    achado = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", nome or "")
    return int(achado[1]) if achado else None


def orgao(nome):
    if re.search(r"\bHU\s*/\s*UFSC\b|hospital\s+universit", nome or "", re.I):
        return "Hospital Universitário da UFSC - HU/UFSC"
    return "Universidade Federal de Santa Catarina - UFSC"


def _mesmo_site(url, base):
    """O link fica no site do concurso (o mesmo número de edital em .concursos ou .paginas.ufsc.br)."""
    a, b = urllib.parse.urlsplit(url).hostname or "", urllib.parse.urlsplit(base).hostname or ""
    return a == b or (a.endswith(".ufsc.br") and b.endswith(".ufsc.br") and a.split(".")[0] == b.split(".")[0])


def paginas_de_provas(texto, base):
    """Endereços das páginas "Provas e Gabaritos" (ou "Gabaritos") e "Recursos" (onde às vezes fica o
    comunicado de alteração de gabarito) ligadas à página do concurso."""
    saida = []
    for url, rotulo in re.findall(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', texto, re.S | re.I):
        url = urllib.parse.urljoin(base, html.unescape(url).strip())
        caminho = urllib.parse.urlsplit(url).path.lower()
        if caminho.endswith(".pdf") or not _mesmo_site(url, base):
            continue
        ultimo = caminho.rstrip("/").rsplit("/", 1)[-1]
        # "resultado-prova-objetiva-e-dissertativa" fica: às vezes é ali que está o comunicado de alteração.
        so_de_outra = re.search(r"dissert|discurs|pr[áa]tic|t[íi]tulo", ultimo, re.I) and not re.search(r"objetiv", ultimo, re.I)
        if re.search(r"prova|gabarit|recurso", f"{_limpo(rotulo)} {ultimo}", re.I) and not so_de_outra:
            url = urllib.parse.urlunsplit(urllib.parse.urlsplit(url)._replace(scheme="https"))
            if url.rstrip("/") != base.rstrip("/") and url not in saida:
                saida.append(url)
    return saida[:8]


def _celulas(linha):
    return re.findall(r"<t([dh])\b[^>]*>(.*?)</t[dh]>", linha, re.S | re.I)


def _links(celula):
    saida = []
    for atributos, rotulo in re.findall(r"<a\b([^>]*)>(.*?)</a>", celula, re.S | re.I):
        url = re.search(r'href="([^"]+)"', atributos)
        titulo = re.search(r'title="([^"]*)"', atributos)
        if url:
            saida.append((html.unescape(url[1]).strip(), (_limpo(rotulo) or _limpo(titulo[1] if titulo else "")).strip()))
    return saida


def _lingua(texto):
    t = _chave(texto)
    if re.search(r"\bingl", t):
        return "ingles"
    if re.search(r"\bespanh", t):
        return "espanhol"
    return None


def ler_tabelas(texto, base, definitivo=_DEFINITIVO_NO_NOME, fora=_FORA):
    """Linhas das tabelas de provas: [{"cargo", "provas": [url], "gabaritos": [{"url", "rotulo",
    "lingua", "definitivo"}]}]. Os links da prova e do gabarito objetivos de um cargo ficam na mesma
    linha; o cabeçalho da coluna diz o que é prova, gabarito, dissertativa ou prática (sem cabeçalho,
    o nome do arquivo e o do link). O cargo às vezes vem numa linha própria acima ("Cargo: X").
    `definitivo`: o que, no nome do arquivo, no do link ou no cabeçalho da coluna, diz que o gabarito
    já é o definitivo. `fora`: o que deixa um link de fora (dissertativa, recurso...)."""
    saida = []
    for tabela in re.findall(r"<table\b.*?</table>", texto, re.S | re.I):
        cabecalho, cargo_acima = [], ""
        for linha in re.findall(r"<tr\b.*?</tr>", tabela, re.S | re.I):
            celulas = _celulas(linha)
            if not celulas:
                continue
            if not any(_links(c) for _, c in celulas):
                textos = [_limpo(c) for _, c in celulas]
                sozinho = re.match(r"cargo\s*(?:/\s*especialidade)?\s*:\s*(.+)", " ".join(t for t in textos if t), re.I)
                if sozinho:
                    cargo_acima = sozinho[1].strip()
                elif any(re.search(r"prova|gabarit", t, re.I) for t in textos):
                    cabecalho = textos
                continue
            cargo = next((_limpo(c) for _, c in celulas if not _links(c) and _limpo(c)), "") or cargo_acima
            provas, gabaritos = [], []
            for k, (_, celula) in enumerate(celulas):
                coluna = cabecalho[k] if k < len(cabecalho) else ""
                for url, rotulo in _links(celula):
                    url = urllib.parse.urljoin(base, url)
                    arquivo = urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1])
                    if not arquivo.lower().endswith(".pdf"):
                        continue
                    if fora.search(f"{coluna} {rotulo} {arquivo}"):
                        continue
                    if re.search(r"gabarit", coluna, re.I):
                        e_gabarito = True
                    elif re.search(r"\bprova", coluna, re.I):
                        e_gabarito = False  # mesmo que o título do link diga "gabarito"
                    else:
                        e_gabarito = bool(_GABARITO.search(f"{rotulo} {arquivo}"))
                    if e_gabarito:
                        gabaritos.append({"url": url, "rotulo": rotulo, "lingua": _lingua(f"{rotulo} {arquivo}"),
                                          "definitivo": bool(definitivo.search(f"{arquivo} {rotulo} {coluna}"))})  # fmt: skip
                    elif re.search(r"\bprova", coluna, re.I) or \
                            not re.search(r"edital|portaria|cronograma|homologa|comunicado|retifica", f"{rotulo} {arquivo}", re.I):  # fmt: skip
                        provas.append(url)
            if cargo and provas and gabaritos:
                saida.append({"cargo": cargo, "provas": provas, "gabaritos": gabaritos})
    return saida


def comunicados_de_gabarito(texto, base):
    """Links dos comunicados de alteração de gabarito na página."""
    saida = []
    for url, rotulo in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', texto, re.S | re.I):
        url = urllib.parse.urljoin(base, html.unescape(url).strip())
        arquivo = urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1])
        if arquivo.lower().endswith(".pdf") and _COMUNICADO.search(f"{_limpo(rotulo)} {arquivo}") and \
                not re.search(r"dissert|discurs|pr[áa]tic", f"{_limpo(rotulo)} {arquivo}", re.I) and url not in saida:  # fmt: skip
            saida.append(url)
    return saida


def escolher_gabarito(gabaritos):
    """O gabarito da linha: o do inglês, senão o sem língua, senão o do espanhol; entre dois da mesma
    língua, o definitivo."""
    ordem = {"ingles": 0, None: 1, "espanhol": 2}
    return min(gabaritos, key=lambda g: (ordem[g["lingua"]], not g["definitivo"])) if gabaritos else None


# Gabarito e comunicado em PDF

# A letra da resposta é maiúscula: o "e" de "Questões 28 e 32 – ANULADAS" não é a resposta da 28.
_RESPOSTA = re.compile(r"^(?:([A-E])|((?i:ANULADA|ANULADO|NULA|NULO)|X|\*))$")


def _linhas_de_palavras(pagina):
    palavras = sorted(pagina.get_text("words"), key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    linhas = []
    for w in palavras:
        meio = (w[1] + w[3]) / 2
        if linhas and abs(linhas[-1][0] - meio) < 3:
            linhas[-1][1].append(w)
        else:
            linhas.append([meio, [w]])
    return [[w[4] for w in sorted(ws, key=lambda w: w[0])] for _, ws in linhas]


_NOTA_ANULADAS = re.compile(r"quest(?:[õo]es|[ãa]o)\s+((?:\d{1,3}\s*(?:,|\be\b)?\s*)+)\W*anulad[ao]s?\b", re.I)
_NOTA_ALTERADA = re.compile(r"quest[ãa]o\s+(\d{1,3})\W*alterad[ao]\s+de\s+[A-E]\s+para\s+([A-E])\b", re.I)


def ler_gabarito(documento):
    """{"respostas": {n: letra ou None (anulada)}, "texto", "definitivo"} ou None quando não se lê
    (fonte embaralhada, números faltando)."""
    respostas, repetidas = {}, False
    soltos, linhas = set(), []  # números sem resposta ao lado; as linhas de todas as páginas
    for pagina in documento:
        for palavras in _linhas_de_palavras(pagina):
            linhas.append(palavras)
            if re.match(r"quest[õo]?", palavras[0], re.I):
                # Nota embaixo da tabela ("Questão 60 – Alterada de D para B"), vista adiante. O que
                # vem depois dela na mesma linha ainda é tabela.
                nota = _NOTA_ANULADAS.match(" ".join(palavras)) or _NOTA_ALTERADA.match(" ".join(palavras))
                palavras = palavras[len(nota[0].split()):] if nota else []
            k = 0
            while k < len(palavras):
                numero = re.fullmatch(r"0*(\d{1,3})", palavras[k])
                if numero and k + 1 < len(palavras):
                    resto = palavras[k + 1 :]
                    junto = " ".join(resto[:5])
                    alterada = re.match(r"alterad[ao]\s+de\s+[A-E]\s+para\s+([A-E])\b", junto, re.I)
                    simples = _RESPOSTA.match(resto[0])
                    if alterada or simples:
                        n = int(numero[1])
                        repetidas |= n in respostas
                        respostas[n] = alterada[1].upper() if alterada else (simples[1].upper() if simples[1] else None)
                        k += 6 if alterada else 2
                        continue
                if numero and (k + 1 == len(palavras) or re.fullmatch(r"\d{1,3}", palavras[k + 1])):
                    soltos.add(int(numero[1]))
                k += 1
    # As notas embaixo da tabela valem mais que a tabela: "Questões 18, 19 e 24 - ANULADAS",
    # "Questão 60 – Alterada de D para B".
    for palavras in linhas:
        nota = " ".join(palavras)
        anuladas, alterada = _NOTA_ANULADAS.match(nota), _NOTA_ALTERADA.match(nota)
        if anuladas:
            for n in re.findall(r"\d{1,3}", anuladas[1]):
                respostas[int(n)] = None
        elif alterada:
            respostas[int(alterada[1])] = alterada[2].upper()
    # "ANULADAS" sozinho no meio de um bloco de números sem resposta: o bloco todo foi anulado.
    if any(" ".join(p).upper() in ("ANULADAS", "ANULADOS") for p in linhas):
        for n in soltos - set(respostas):
            respostas[n] = None
    if repetidas or len(respostas) < 5 or sorted(respostas) != list(range(1, max(respostas) + 1)):
        return None
    texto = " ".join(p.get_text() for p in documento)
    definitivo = bool(re.search(r"definitiv|ap[óo]s\s+(?:a\s+)?(?:an[áa]lise\s+d[oe]s?\s+)?recursos|alterad", texto, re.I))
    return {"respostas": respostas, "texto": re.sub(r"\s+", " ", texto)[:600], "definitivo": definitivo}


_NUMEROS = r"((?:\d{1,3}\s*(?:,|\be\b)\s*)*\d{1,3})"


def ler_comunicado(documento):
    """Alterações do comunicado oficial: [{"mudancas": {n: letra ou None}, "alvo": texto ou "",
    "comum": bool}]. Uma parte que não se entende vira {"duvida": texto}."""
    texto = re.sub(r"\s+", " ", " ".join(p.get_text() for p in documento))
    achado = re.search(r"\bresolve\s*:?", texto, re.I)
    texto = texto[achado.end():] if achado else texto
    texto = re.split(r"\bFlorian[óo]polis\s*,", texto)[0]
    partes = [p.strip(" ;.") for p in re.split(r"(?=\b(?:Anular|Alterar|Manter|Retificar|Atribuir|Considerar|Substituir)\b)", texto)]
    saida = []
    for parte in partes:
        parte = re.sub(r"\s*\b\d{1,2}\s*\.?\s*$", "", parte).strip(" ;.")  # o número do item seguinte
        if not re.search(r"[A-Za-z]{3}", parte) or re.match(r"Manter\b", parte):
            continue
        if re.search(r"dissert|discurs", parte, re.I):
            continue
        alvo = re.search(r"(?:campo\s+de\s+conhecimento|\bcargo(?:/especialidade)?\b|\b[áa]rea\b)\s*(?:de\s+|:\s*(?:de\s+)?)?(.+?)\s*"
                         r"(?:[,;]\s*mant|,\s*de\s+[A-E]\s+para\s+[A-E]\b|[;]|$)", parte, re.I)
        alvo = alvo[1].strip(" .,:;") if alvo else ""
        comum = bool(re.search(r"todos\s+os\s+cargos|todas\s+as\s+(?:provas|[áa]reas)|n[íi]vel\s+(?:superior|m[ée]dio|fundamental)", parte, re.I))
        if re.match(r"Anular\b", parte):
            numeros = re.search(r"quest(?:[õo]es|[ãa]o)\s+(?:de\s+n[úu]meros?\s+)?" + _NUMEROS, parte, re.I)
            if not numeros:
                saida.append({"duvida": parte})
                continue
            mudancas = {int(n): None for n in re.findall(r"\d{1,3}", numeros[1])}
        elif re.match(r"Alterar\b", parte):
            pares = re.findall(r"quest[ãa]o\s+(\d{1,3})\b(?:(?!quest[ãa]o\s+\d).)*?\bde\s+([A-E])\s+para\s+([A-E])\b", parte, re.I)
            if not pares:
                saida.append({"duvida": parte})
                continue
            mudancas = {int(n): para.upper() for n, _, para in pares}
        else:
            saida.append({"duvida": parte})
            continue
        saida.append({"mudancas": mudancas, "alvo": alvo, "comum": comum})
    return saida


def _semelhanca(a, b):
    return uece._semelhanca(a, b)


def dono_da_alteracao(alvo, cargos):
    """O índice do cargo de que a alteração fala, ou None se não dá para saber com certeza."""
    if len(cargos) == 1:
        return 0
    if not alvo:
        return None
    notas = sorted(((_semelhanca(alvo, c), k) for k, c in enumerate(cargos)), reverse=True)
    (melhor, k), *resto = notas
    if melhor[0] < 0.8 or (resto and resto[0][0] == melhor):
        return None
    return k


def gabaritos_do_concurso(linhas, lidos, alteracoes):
    """Respostas definitivas de cada linha (None quando não dá para ter certeza).

    linhas: as linhas da tabela; lidos: o gabarito lido de cada linha (ou None); alteracoes: as
    partes dos comunicados (None quando o concurso não tem comunicado baixado)."""
    saida = [None] * len(linhas)
    preliminares = []
    for k, lido in enumerate(lidos):
        if not lido:
            continue
        if lido.get("definitivo") or (linhas[k].get("gabarito") or {}).get("definitivo"):
            saida[k] = dict(lido["respostas"])
        else:
            preliminares.append(k)
    if not preliminares or alteracoes is None:
        return saida  # preliminar sem comunicado: não se sabe se mudou
    cargos = [l["cargo"] for l in linhas]
    mudancas = {k: {} for k in preliminares}
    for parte in alteracoes:
        if "duvida" in parte or (parte["comum"] and len(cargos) > 1):
            return saida
        dono = dono_da_alteracao(parte["alvo"], cargos)
        if dono is None:
            return saida
        if dono in mudancas:
            mudancas[dono].update(parte["mudancas"])
    for k in preliminares:
        respostas = dict(lidos[k]["respostas"])
        if any(n not in respostas for n in mudancas[k]):
            continue  # alteração de uma questão que a prova não tem: o comunicado é de outra
        respostas.update(mudancas[k])
        saida[k] = respostas
    return saida


# Leitura da prova

_INSTRUCOES = re.compile(r"I\s*N\s*S\s*T\s*R\s*U\s*[ÇC]\s*[ÕO]\s*E\s*S", re.I)
_ALTERNATIVA = re.compile(r"^(\s*(?:\*\*|__|\*)*)([A-E])((?:\*\*|__|\*)*)\s*\(\s*(?:\*\*|__|\*)*\s*\)\s?")
_LINGUA = re.compile(r"^(?:l[íi]ngua\s+)?(espanhol|espanhola|ingl[êe]s|inglesa)$", re.I)
_GRADE = re.compile(r"grade\s+de\s+respostas|^quest[õo]es$", re.I)


_SECAO = re.compile(r"^(?:l[íi]ngua|conhecimentos?|legisla|no[çc][õo]es|inform[áa]tica|racioc[íi]nio|matem[áa]tica|atualidades|"
                    r"fundamentos|realidade|[ée]tica|direito|sa[úu]de|did[áa]tica|educa[çc][ãa]o|pol[íi]tica|espanhol|ingl[êe]s)", re.I)


def _e_titulo(item):
    """Título de seção ("CONHECIMENTOS ESPECÍFICOS"): linha sozinha, em negrito e maiúsculas."""
    t = item.simples.strip()
    return item.negrito and t == t.upper() and len(t) >= 6 and len(t.split()) <= 6 and not re.search(r"\d", t) and bool(_SECAO.match(t))


def _como_titulo(item, corpo):
    """O mesmo item com letra maior: o leitor genérico só toma como seção o título maior que o texto."""
    titulo = fgv._Resto(item, item.texto)
    titulo.tamanho = max(item.tamanho, corpo + 2)
    return titulo


_NUMERO_DE_LINHA = re.compile(r"^(\d{1,3})(?:\s+(?![–\-).:])|$)")


def _numeros_de_linha(itens, negrito=False, sem_zero=False):
    """{posição: texto sem o número} dos itens que começam com o número de linha de um texto ("01",
    "02"... na margem, sozinhos ou grudados no começo da linha): números na margem da coluna, que
    andam de 1 em 1 (com algum "0" na frente, como "01") ou de 5 em 5. Com negrito=False, um número
    em negrito não é número de linha (é o da questão); com negrito=True, só valem os de 5 em 5 e que
    ficam para fora da margem do texto da coluna (o número da questão começa na margem). Com
    sem_zero=True, também vale uma sequência longa (8 ou mais) de 1 em 1 sem nenhum "0" na frente,
    para as provas em que o número da questão nunca fica sozinho na margem ("QUESTÃO 01")."""
    margem, comeco = {}, {}
    for item in itens:
        if not item.figura:
            chave = item.pagina, getattr(item, "coluna", 0)
            margem[chave] = min(margem.get(chave, item.x0), item.x0)
            comeco.setdefault(chave, Counter())[round(item.x0)] += 1
    candidatos = []
    for k, item in enumerate(itens):
        if item.figura or (item.negrito and not negrito) or item.x0 > margem[item.pagina, getattr(item, "coluna", 0)] + 20:
            continue
        if negrito and item.x0 > comeco[item.pagina, getattr(item, "coluna", 0)].most_common(1)[0][0] - 3:
            continue
        texto = re.sub(r"^\*\*(\d{1,3})\*\*", r"\1", item.texto.strip()) if negrito else item.texto.strip()
        achado = _NUMERO_DE_LINHA.match(texto)
        if achado:
            candidatos.append((k, int(achado[1]), item.pagina, achado[1].startswith("0")))
    escolhidos = set()
    for passo in ((5,) if negrito else (1, 5)):  # em negrito, de 1 em 1 seriam os números das questões
        sequencia = []

        def fechar():
            if len(sequencia) >= 3 and (passo == 5 or any(s[3] for s in sequencia) or (sem_zero and len(sequencia) >= 8)):
                escolhidos.update(s[0] for s in sequencia)

        for candidato in candidatos:
            if sequencia and (candidato[1] != sequencia[-1][1] + passo or candidato[2] - sequencia[-1][2] > 1):
                fechar()
                sequencia = []
            sequencia.append(candidato)
        fechar()
    tirar = (lambda t: _NUMERO_DE_LINHA.sub("", re.sub(r"^\*\*(\d{1,3})\*\*", r"\1", t), count=1)) if negrito else \
        (lambda t: _NUMERO_DE_LINHA.sub("", t, count=1))  # fmt: skip
    return {k: tirar(itens[k].texto.strip()) for k in escolhidos}


def _ajustar(lingua):
    """Arruma as linhas: tira a capa, os números de linha dos textos, a língua que não é a do gabarito
    e a grade de respostas do fim; "A (   ) texto" vira "(A) texto"."""
    querida = "espanhol" if lingua == "espanhol" else "ingles"

    def ajustar(itens, corpo, leitura):
        capa = {i.pagina for i in itens if not i.figura and _INSTRUCOES.search(i.simples) and i.pagina <= 1}
        linhas = _numeros_de_linha(itens)
        saida, pulando, fim = [], False, False
        for k, item in enumerate(itens):
            if item.pagina in capa or (k in linhas and not linhas[k].strip()):
                continue
            if k in linhas:
                item = fgv._Resto(item, linhas[k])
            if fim:
                continue
            if item.figura:
                if not pulando:
                    saida.append(item)
                continue
            t = item.simples.strip()
            if _GRADE.search(t) and item.negrito:
                fim = True
                continue
            achado = _LINGUA.match(t)
            if achado and item.negrito:
                esta = "ingles" if _chave(achado[1]).startswith("ingl") else "espanhol"
                if not saida or not pulando:  # o aviso "ATENÇÃO, responda conforme a língua..." antes da primeira
                    for j in range(len(saida) - 1, max(-1, len(saida) - 12), -1):
                        if not saida[j].figura and saida[j].pagina == item.pagina and re.match(r"aten[çc][ãa]o\b", saida[j].simples.strip(), re.I):
                            anterior = saida[j - 1] if j else None
                            corte = j - 1 if anterior is not None and not anterior.figura and anterior.pagina == item.pagina and \
                                re.search(r"l[íi]ngua\s+estrangeira", anterior.simples, re.I) else j  # fmt: skip
                            del saida[corte:]
                            break
                pulando = esta != querida
                if not pulando:
                    saida.append(_como_titulo(item, corpo))
                continue
            if pulando:
                if _e_titulo(item):
                    pulando = False  # a seção seguinte ("CONHECIMENTOS ESPECÍFICOS")
                else:
                    continue
            if _e_titulo(item):
                saida.append(_como_titulo(item, corpo))
                continue
            letra = _ALTERNATIVA.match(item.texto)
            if letra:
                item = fgv._Resto(item, f"({letra[2]}) {item.texto[letra.end():]}")
            saida.append(item)
        return saida

    return ajustar


def ler_prova(caminho, recortar=None, lingua=None):
    return fgv.ler_prova(caminho, recortar, _ajustar(lingua))


def e_objetiva(caminho):
    """A capa diz que é prova dissertativa ou prática (às vezes o link não diz)?"""
    import pymupdf

    with pymupdf.open(caminho) as documento:
        capa = " ".join(documento[k].get_text() for k in range(min(2, documento.page_count)))
    return not (re.search(r"prova\s+(?:dissertativa|discursiva|pr[áa]tica)", capa, re.I) and not re.search(r"prova\s+objetiva", capa, re.I))


# Coleta

def _slug(url):
    host = urllib.parse.urlsplit(url).hostname or url
    return re.sub(r"[^a-z0-9]+", "-", host.split(".")[0].lower()).strip("-") or "concurso"


def _nome_local(url, ocupados):
    nome = re.sub(r"[^\w.-]+", "_", _sem_acento(urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1])))
    base, k = nome, 2
    while nome in ocupados:
        nome = f"{Path(base).stem}-{k}{Path(base).suffix}"
        k += 1
    ocupados.add(nome)
    return nome


def _baixar(url, destino, fora, totais):
    try:
        if fgv._baixar_arquivo(url, destino):
            return True
        fora.append({"url": url, "motivo": "o arquivo não abriu ou não é PDF"})
    except (urllib.error.URLError, OSError, TimeoutError) as erro:
        fora.append({"url": url, "motivo": f"o arquivo não abriu ({type(erro).__name__})"})
    totais["falhas"] += 1
    return False


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa, de cada concurso, as provas objetivas, o gabarito de cada uma e os comunicados de
    alteração de gabarito. Pode ser interrompido e retomado: o que já foi baixado fica."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    concursos = ler_lista(rede.baixar(LISTA).decode("utf8", "replace"))
    avisar(f"COPERVE-UFSC: {len(concursos)} concursos na lista")
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "comunicados": 0, "falhas": 0}
    for n, (url, nome) in enumerate(concursos[:so] if so else concursos, 1):
        totais["concursos"] += 1
        fora, linhas, comunicados, vistas = [], [], [], set()
        try:
            inicio = rede.baixar(url).decode("utf8", "replace")
        except (urllib.error.URLError, OSError, TimeoutError) as erro:
            avisar(f"[{n}] {nome}: a página não abriu ({type(erro).__name__})")
            totais["falhas"] += 1
            continue
        paginas = [(url, inicio)]
        for outra in paginas_de_provas(inicio, url):
            try:
                paginas.append((outra, rede.baixar(outra).decode("utf8", "replace")))
            except (urllib.error.URLError, OSError, TimeoutError) as erro:
                fora.append({"url": outra, "motivo": f"a página não abriu ({type(erro).__name__})"})
        for endereco, texto in paginas:
            for linha in ler_tabelas(texto, endereco):
                provas = [p for p in linha["provas"] if p not in vistas]
                if len(provas) != 1:
                    if provas:
                        fora.append({"url": provas[0], "motivo": f"mais de uma prova na linha de {linha['cargo']}"})
                    continue
                vistas.add(provas[0])
                linhas.append({"cargo": linha["cargo"], "prova": {"url": provas[0]}, "gabarito": escolher_gabarito(linha["gabaritos"])})
            comunicados += [c for c in comunicados_de_gabarito(texto, endereco) if c not in comunicados]
        if not linhas:
            avisar(f"[{n}] {nome}: sem tabela de provas")
            continue
        slug = _slug(url)
        dados = {"slug": slug, "nome": nome, "url": url, "banca": BANCA, "linhas": linhas, "comunicados": [], "fora": fora}
        ocupados = set()
        for linha in linhas:
            for parte, sub in (("prova", ""), ("gabarito", "gabaritos/")):
                item = linha[parte]
                destino = pasta / "pdf" / slug / f"{sub}{_nome_local(item['url'], ocupados)}"
                item["arquivo"] = str(destino.relative_to(pasta))
                item["baixado"] = destino.is_file() or (com_pdf and _baixar(item["url"], destino, fora, totais))
            totais["provas"] += linha["prova"]["baixado"]
            totais["gabaritos"] += linha["gabarito"]["baixado"]
        for endereco in comunicados:
            destino = pasta / "pdf" / slug / "comunicados" / _nome_local(endereco, ocupados)
            item = {"url": endereco, "arquivo": str(destino.relative_to(pasta))}
            item["baixado"] = destino.is_file() or (com_pdf and _baixar(endereco, destino, fora, totais))
            totais["comunicados"] += item["baixado"]
            dados["comunicados"].append(item)
        (pasta / "concursos" / f"{slug}.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf8")
        totais["com_provas"] += 1
        avisar(f"[{n}] {nome}: {len(linhas)} provas, {len(dados['comunicados'])} comunicados")
    return totais


# Preparar: ler cada prova baixada uma vez e guardar o resultado ao lado dos PDFs

LEITOR = 4  # sobe quando a leitura muda, para as provas serem lidas de novo


def respostas_do_concurso(pasta_banca, concurso, avisar=print):
    """As respostas definitivas e a língua de cada linha do concurso."""
    import pymupdf

    lidos = []
    for linha in concurso["linhas"]:
        g = linha.get("gabarito") or {}
        lido = None
        if g.get("baixado"):
            try:
                with pymupdf.open(pasta_banca / g["arquivo"]) as documento:
                    lido = ler_gabarito(documento)
            except Exception as erro:  # gabarito estragado: a prova fica sem resposta
                avisar(f"   não deu para ler o gabarito {g['arquivo']}: {type(erro).__name__}")
        lidos.append(lido)
    alteracoes = None
    baixados = [c for c in concurso.get("comunicados", []) if c.get("baixado")]
    if baixados:
        alteracoes = []
        for c in baixados:
            try:
                with pymupdf.open(pasta_banca / c["arquivo"]) as documento:
                    alteracoes += ler_comunicado(documento)
            except Exception as erro:
                avisar(f"   não deu para ler o comunicado {c['arquivo']}: {type(erro).__name__}")
                alteracoes.append({"duvida": c["arquivo"]})
    return gabaritos_do_concurso(concurso["linhas"], lidos, alteracoes)


def _ano(concurso, prova):
    edital = ano_do_edital(concurso["nome"])
    no_caminho = re.search(r"/files/((?:19|20)\d{2})/", prova.get("url", ""))
    caminho = int(no_caminho[1]) if no_caminho else None
    if edital and caminho and edital <= caminho <= edital + 1:
        return caminho
    return edital or caminho


def preparar_uma(pasta_banca, concurso, linha, respostas):
    """Lê uma prova e grava lidas/<concurso>/<arquivo>.json (figuras em lidas/imagens)."""
    prova = linha["prova"]
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    caminho = pasta_banca / prova["arquivo"]
    if not e_objetiva(caminho):
        lida = {"questoes": [], "textos": {}, "com_texto": True}
    else:
        lida = ler_prova(caminho, recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)),
                         lingua=(linha.get("gabarito") or {}).get("lingua"))  # fmt: skip
    titulo, sigla = nucepe.titulo_e_sigla(orgao(concurso["nome"]))
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": titulo, "sigla": sigla, "cargo_pagina": nucepe._nome_do_cargo(linha["cargo"]),
        "orgao_pdf": "", "cargo_pdf": "", "com_texto": lida["com_texto"], "ano": _ano(concurso, prova),
        "codigo": None, "tipo_da_prova": "1",
        "gabarito": {"tipo": "1", "respostas": {str(n): r for n, r in respostas.items()}} if respostas else None,
        "questoes": lida["questoes"],
        "textos": {str(k): {"conteudo": c, "imagens": i} for k, (c, i) in lida["textos"].items()},
    }  # fmt: skip
    destino = fgv._destino_da_lida(pasta_banca, prova["arquivo"])
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(".parcial")
    parcial.write_text(json.dumps(saida, ensure_ascii=False), encoding="utf8")
    parcial.replace(destino)
    return {"questoes": len(lida["questoes"]), "com_gabarito": bool(respostas), "com_texto": lida["com_texto"]}


def _ja_lida(pasta_banca, arquivo):
    destino = fgv._destino_da_lida(pasta_banca, arquivo)
    if not destino.is_file():
        return False
    try:
        with destino.open(encoding="utf8") as f:
            return json.loads(f.read(200).split(', "banca"')[0] + "}").get("versao") == LEITOR
    except ValueError:
        return False


def _trabalho(argumentos):
    pasta_banca, concurso, linha, respostas = argumentos
    try:
        return linha["prova"]["arquivo"], preparar_uma(pasta_banca, concurso, linha, respostas), None
    except Exception as erro:  # um PDF estragado não para as outras provas
        return linha["prova"]["arquivo"], None, f"{type(erro).__name__}: {erro}"


def preparar(pasta, avisar=print, processos=4):
    """Lê todas as provas baixadas que ainda não foram lidas por esta versão do leitor."""
    from concurrent.futures import ProcessPoolExecutor

    pasta_banca = Path(pasta) / PASTA
    trabalhos = []
    for ficha in sorted((pasta_banca / "concursos").glob("*.json")):
        concurso = json.loads(ficha.read_text(encoding="utf8"))
        pendentes = [k for k, l in enumerate(concurso["linhas"]) if l["prova"].get("baixado") and not _ja_lida(pasta_banca, l["prova"]["arquivo"])]
        if not pendentes:
            continue
        respostas = respostas_do_concurso(pasta_banca, concurso, avisar)
        trabalhos += [(pasta_banca, concurso, concurso["linhas"][k], respostas[k]) for k in pendentes]
    totais = {"provas": 0, "questoes": 0, "com_gabarito": 0, "sem_texto": 0, "erros": 0}
    if not trabalhos:
        return totais
    with ProcessPoolExecutor(processos) as grupo_de_processos:
        for n, (arquivo, resultado, erro) in enumerate(grupo_de_processos.map(_trabalho, trabalhos, chunksize=2), 1):
            if erro:
                totais["erros"] += 1
                avisar(f"   não deu para ler {arquivo}: {erro}")
                continue
            totais["provas"] += 1
            totais["questoes"] += resultado["questoes"]
            totais["com_gabarito"] += resultado["com_gabarito"]
            totais["sem_texto"] += not resultado["com_texto"]
            if n % 20 == 0 or n == len(trabalhos):
                avisar(f"[{n}/{len(trabalhos)}] lidas; {totais['questoes']} questões até aqui")
    return totais
