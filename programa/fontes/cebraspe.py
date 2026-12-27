"""Cebraspe (antigo CESPE/UnB): o índice antigo dos concursos, de 2002 a 2018.

Muitas provas do Cebraspe de 2015 em diante vieram do projeto anterior; as que se repetem ficam de
fora na entrada (bancas.trazer confere se a prova já está no banco). O site guarda um índice dos
concursos antigos (cdn.cebraspe.org.br/concursos/_antigos/), com uma página por concurso. Cada página
tem o "Caderno de questões" e o "Gabarito definitivo" de cada cargo, num PDF próprio
(DPF12_AG_001_01.pdf e Gab_Definitivo_DPF12_AG_001_01.PDF). O site não tem robots.txt (22/12/2026).

A maioria das provas é de certo ou errado; as de múltipla escolha ("QUESTÃO 1", alternativas A a E)
vão para o leitor comum, depois de um ajuste (ver `ler_multipla`). Nos cadernos dessa época, o número do item vem numa fonte que o PDF
não traduz direito: o item 27 sai como "=B". O leitor descobre a troca pela ordem dos itens e pelo
gabarito (ver `decifrar`). O comando ("julgue os itens a seguir") e o texto de apoio viram o texto
associado dos itens, como nas provas do Cebraspe que já estão no programa.

Ficam de fora residências, revalidação de diploma, Exame de Ordem, bolsas, estágios, seleções de
trainees, processos seletivos e temporários: não são concurso. Ver PLANO-MAIS-QUESTOES.md.
"""

import html
import json
import os
import re
import urllib.error
import urllib.parse
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

import pymupdf

from programa.fontes import fgv, rede
from programa.fontes.cebraspe_orgaos import CARGOS, ORGAOS
from programa.regras import bancas, formulas, ilegiveis, pdf
from programa.regras.questoes import LETRAS
from programa.regras.texto import impressao

SITE = "https://cdn.cebraspe.org.br/concursos/"
INDICE = SITE + "_antigos/"
BANCA = "Cebraspe"
PASTA = "cebraspe"
# O índice antigo vai até 2018. De 2015 a 2018, parte das provas já veio do projeto anterior: essas
# ficam de fora na entrada, porque já estão no banco (bancas.trazer confere).
ATE = 2018

_NAO_E_CONCURSO = re.compile(
    r"resid[eê]ncia|multiprofissional|multidisciplinar|revalida|oab|bolsa|estagi|trainee|tempor[aá]rio|simplificado"
    r"|_ps\d|[a-z]{4}ps20\d\d|_ps_|^ps_|vestibular|pas_|hub_?\d|hubmulti|hubres|medica$|_medica|leigo",
    re.I,
)


# O índice e as páginas dos concursos


def ler_indice(texto):
    """[(endereço da página, nome da pasta, ano)] dos concursos do índice antigo, sem os repetidos."""
    vistos, saida = set(), []
    pedacos = re.split(r"id=\"?Tb_(\d{4})", texto)
    for k in range(1, len(pedacos) - 1, 2):
        ano = int(pedacos[k])
        for href in re.findall(r'<a[^>]+href="([^"]+)"', pedacos[k + 1], re.I):
            href = href.strip()
            if href.startswith(("http", "mailto", "#")) or href.lower().endswith((".asp", ".htm", ".html", ".pdf")):
                continue
            if href.startswith("../"):
                endereco = SITE + href[3:].strip("/") + "/"
            else:
                endereco = INDICE + href.strip("/") + "/"
            nome = href.strip("/").rsplit("/", 1)[-1]
            if not nome or nome in ("..", ".") or endereco in vistos:
                continue
            vistos.add(endereco)
            saida.append((endereco, nome, ano))
    return saida


def e_concurso(nome):
    return not _NAO_E_CONCURSO.search(nome)


def _texto_do_link(trecho):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", trecho))).strip()


def ler_pagina(texto, base):
    """[{"cargo", "prova", "gabarito"}] da página de um concurso: cada caderno com o seu gabarito definitivo."""
    cadernos, gabaritos = [], []
    for href, trecho in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', texto, re.S | re.I):
        rotulo = _texto_do_link(trecho)
        href = href.strip()
        if not href.lower().endswith(".pdf"):
            continue
        url = urllib.parse.urljoin(base, href)
        if re.search(r"caderno\s+de\s+(quest|prova)", rotulo, re.I):
            cadernos.append((url, rotulo))
        elif re.search(r"gabarito\s+(oficial\s+)?definitivo", rotulo, re.I):
            gabaritos.append((url, rotulo))
    por_arquivo = {_sem_gab(_arquivo(u)): u for u, _ in gabaritos}
    por_rotulo = {_sem_comeco(r): u for u, r in gabaritos}
    linhas = []
    for url, rotulo in cadernos:
        gabarito = por_arquivo.get(_sem_gab(_arquivo(url))) or por_rotulo.get(_sem_comeco(rotulo))
        if gabarito and not re.search(r"curso\s+de\s+forma[çc][ãa]o", rotulo, re.I):  # prova interna do curso, não do concurso
            linhas.append({"cargo": cargo_do_rotulo(rotulo), "prova": url, "gabarito": gabarito})
    return linhas


def _arquivo(url):
    return urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1])


def _sem_gab(nome):
    """"BB081_Gab_definitivo_001_1.PDF", "TCU_Gab definitivo_010_6.pdf", "Gab_Definitivo_DPF12_AG_001_01.PDF" ->
    o nome do caderno ("bb081_001_1.pdf"...)."""
    return re.sub(r"gab(?:arito)?[\s_]*definitivo[\s_]*", "", nome.strip(), flags=re.I).casefold()


def _sem_comeco(rotulo):
    """O que vem depois de "Caderno de questões" ou "Gabarito definitivo", para casar um com o outro."""
    resto = re.sub(r"^.*?(caderno\s+de\s+(quest\S*|prova\S*)|gabarito\s+(oficial\s+)?definitivo)", "", rotulo, flags=re.I)
    return re.sub(r"[\W_]+", " ", resto).strip().casefold()


def _decodificar(dados):
    """As páginas vêm umas em UTF-8, outras em Windows-1252."""
    try:
        return dados.decode("utf-8")
    except UnicodeDecodeError:
        return dados.decode("cp1252", "replace")


def _consertar(texto):
    """"atribuiÃ§Ã£o" (UTF-8 lido como Windows-1252, nas fichas baixadas antes) -> "atribuição"."""
    if not re.search(r"Ã.|â€", texto):
        return texto
    # Os bytes que o Windows-1252 não tem viraram "�": o mais comum deles, depois de "Ã", é o "Á".
    partes = []
    for parte in texto.split("Ã\ufffd"):
        try:
            partes.append(parte.encode("cp1252").decode("utf-8"))
        except (UnicodeEncodeError, UnicodeDecodeError):
            partes.append(parte)
    return "Á".join(partes)


def cargo_do_rotulo(rotulo):
    """"Caderno de questões - Tipo I - Cargo 4: Técnico Judiciário - Área: Administrativa" -> o cargo."""
    resto = re.sub(r"^.*?caderno\s+de\s+(quest\S*|prova\S*)\s*", "", rotulo, flags=re.I)
    resto = re.sub(r"[-–]?\s*\btipo\s+[IVX\d]+\b\s*", " ", resto, flags=re.I)
    resto = re.sub(r"[-–]?\s*\bcaderno\s+\w+\s*$", "", resto.strip(), flags=re.I)
    resto = re.sub(r"^\W+|\W+$", "", resto)
    return _limpar_cargo(resto)


def _limpar_cargo(resto):
    resto = re.sub(r"^cargos?\s+\d+\s*(?:[:–-]\s*|$)", "", resto, flags=re.I)
    resto = re.sub(r"^(prova\s+de\s+)?(conhecimentos\s+\S+\s*[:–-]\s*)?cargos?\s*:\s*", "", resto, flags=re.I)
    resto = re.sub(r"\s+", " ", resto).strip(" -–:")
    if resto.isupper() and len(resto) > 4:
        resto = _titulo(resto)  # "ASSISTENTE SOCIAL" -> "Assistente Social"
    return resto[:1].upper() + resto[1:]


_PE_DA_PAGINA = re.compile(r"^(.{6,220}?)\s*[–—-]\s*(\d{1,2})\s*[–—-]\s*$")
_ALTO_DA_PAGINA = re.compile(r"^(?:UnB\s*/\s*CESPE|CESPE\s*/\s*UnB)\s*[–—-]\s*(?:Banco\s+do\s+Brasil\s+S\.A\.|\S+)(?:\s+Caderno\s+\S+)?\s*", re.I)
_NAO_E_CARGO = re.compile(r"^(?:conhecimentos|rascunho|quest[ãa]o|quest[õo]es|concurso|processo|caderno|folha|texto|parte|prova|n[íi]vel)\b", re.I)


def cargo_impresso(documento):
    """O cargo que vem no pé das páginas, com o número delas: "Cargo 3: Técnico Judiciário – Área: Apoio Especializado –
    Especialidade: Operação de Computadores – 2 –". É mais completo que o do gabarito, que às vezes nem o diz.
    Na falta dele, o do alto da capa: "CARGO: ANALISTA DE SANEAMENTO FORMAÇÃO: Administração"."""
    vezes = Counter()
    for pagina in documento:
        blocos = {re.sub(r"\s+", " ", b[4]).strip() for b in pagina.get_text("blocks") if b[1] > pagina.rect.height * 0.75 or b[3] < pagina.rect.height * 0.12}
        achados = {_ALTO_DA_PAGINA.sub("", m[1]).strip() for m in map(_PE_DA_PAGINA.match, blocos) if m}
        vezes.update(a for a in achados if len(re.findall(r"[^\W\d_]", a)) >= 5)
    for texto, quantas in vezes.most_common(2):
        if quantas >= min(2, len(documento)) and not _NAO_E_CARGO.match(texto):
            return _so_o_cargo(texto)
    capa = re.search(r"\bCARGO\s*:\s*([^\n]+?)\s*(?:\n\s*|\s)(?:(FORMA[ÇC][ÃA]O|FUN[ÇC][ÃA]O|ESPECIALIDADE|[ÁA]REA)\s*:\s*([^\n]+))?\s*\n", documento[0].get_text() + "\n") if len(documento) else None
    return " – ".join(_limpar_cargo(x) for x in (capa[1], capa[3]) if x) if capa else ""


def _so_o_cargo(texto):
    """Tira do cargo impresso o número dele, o do caderno e o nome da prova: "1 Cargo: Procurador Prova Objetiva (P1)"."""
    texto = re.sub(r"^.{0,60}?\b(?:cargos?|empregos?)\s*[\d.,\s]*(?:\s*e\s*[\d.]+)?\s*[:–—-]\s*|^cargo\s+\d+\s+", "", texto, count=1, flags=re.I)
    texto = re.sub(r"\s*(?:\bcad\w*no\s+[\w-]+|\bprova\s+(?:escrita\s+)?objetiva\b.*)$", "", texto, flags=re.I)
    texto = re.sub(r"\b(?:área\s+de\s+(?:formação|atuação)|especialidade|disciplina|função|formação|atividade)\s+\d+\s*:\s*", "", texto, flags=re.I)
    texto = re.sub(r"^espaço\s+ocupacional\s+[\d.]+\s*:\s*", "", texto, flags=re.I)
    texto = re.sub(r"^(?:função|especialidade|disciplina|qualificação)\s*:\s*", "", texto, flags=re.I)
    return _limpar_cargo(re.sub(r"(\d\.)a\b(?=\s+(?:regi|categ|classe))", r"\1ª", texto, flags=re.I))


# O que a página da banca pôs no lugar do cargo: "Parte II - cargo 87", "Emprego 21", "Manhã", "TS08", "Alfa".
_NAO_DIZ_O_CARGO = re.compile(r"^(?:S\s*-\s*)?(?:parte\b|cargo\b|empregos?\s+\d|especialidade\s+\d|[áa]rea\s+de\s+forma[çc][ãa]o\s+\d|forma[çc][ãa]o\s+[IVX\d]+$|modelo\b"
                              r"|caderno\b|manh[ãa]$|tarde$|\d|P\d|prova\s+P\d|[A-Z]{2}\d{2}$|alfa$|beta$|gama$|conhecimentos\b.*\bcargos?\s+\d+$)", re.I)  # fmt: skip


def melhor_cargo(da_banca, impresso):
    """O impresso, quando diz mais do que o da página da banca ou quando ela não disse o cargo."""
    igual = lambda t: re.sub(r"[\W\d_]", "", t).casefold()  # noqa: E731
    if not impresso or "comum a" in da_banca:
        return da_banca
    if igual(da_banca) == igual(impresso) and len(impresso.split()) > len(da_banca.split()) and " / " not in impresso:
        return da_banca  # as mesmas letras com espaço a mais: "Área: Adm inistrativa"
    return impresso if not da_banca or _NAO_DIZ_O_CARGO.match(da_banca) or igual(da_banca) in igual(impresso) else da_banca


_SO_O_NUMERO = re.compile(r"^(?:prova\s+)?(?:objetiva|conhecimentos\s+\S+)?\W*(?:para\s+)?(?:os?\s+)?(?:cargos?|empregos?)\W*\d+\W*(?:adaptada\W*)?$", re.I)
_PALAVRAS_PARTIDAS = (  # a página da banca perdeu os acentos de alguns concursos: "ï¿½" no lugar de cada um
    ("specï¿½f", "specíf"), ("Bï¿½sic", "Básic"), ("bï¿½sic", "básic"), ("ï¿½ï¿½o", "ção"), ("ï¿½rea", "área"), ("ï¿½reas", "áreas"), ("gestï¿½o", "gestão"),
    ("saï¿½de", "saúde"), ("pï¿½blic", "públic"), ("jurï¿½dic", "jurídic"), ("tï¿½cnic", "técnic"), ("mï¿½dic", "médic"), ("judiciï¿½ri", "judiciári"),
)  # fmt: skip


def arrumar_cargo(cargo, do_gabarito=""):
    """O cargo como se escreve: acentos perdidos, parêntese sem par, traço ou número soltos. Quando ele é só um número
    ("Conhecimentos Específicos - Cargo 4") e o gabarito diz o nome, leva o nome."""
    for errado, certo in _PALAVRAS_PARTIDAS:
        cargo = cargo.replace(errado, certo)
    cargo = re.sub(r"\s*ï¿½(?=\W|$)", " ", cargo).replace("ï¿½", " ")
    cargo = re.sub(r"^de\s+(?=conhecimentos)|^objetiva\s*-\s*|^\d+\s+(?=[A-Z])", "", cargo, flags=re.I)
    cargo = re.sub(r"\s+", " ", cargo).strip(" -–:")
    if _SO_O_NUMERO.match(cargo) and len(re.findall(r"[^\W\d_]", do_gabarito)) >= 8:
        parte = re.match(r"conhecimentos\s+[^\W\d_]+", cargo, re.I)
        nome = re.sub(r"^cargos?\s+\d+\s*[:–-]\s*", "", do_gabarito, flags=re.I)
        cargo = f"{nome} ({parte[0]})" if parte else nome
    if cargo.count("(") > cargo.count(")"):
        cargo += ")"
    return cargo[:1].upper() + cargo[1:]


def cargo_do_concurso(slug, arquivo):
    """O cargo que nenhum arquivo do concurso diz, anotado em cebraspe_orgaos.py."""
    numero = re.search(r"(\d+)$", arquivo)
    return CARGOS.get(slug, "").format(n=int(numero[1]) if numero else "")


def cargo_comum(rotulos):
    """O cargo de um caderno que serve a vários cargos: "Conhecimentos Básicos (comum a 7 cargos)"."""
    comeco = re.match(r"^\s*(.+?)\s*[-–]\s*(?:tipo\s+\S+\s*[-–]\s*)?cargos?\b", _consertar(rotulos[0]), re.I)
    nome = re.sub(r"^caderno\s+de\s+(quest\S*|prova\S*)\s*[-–:]?\s*", "", comeco[1], flags=re.I) if comeco else ""
    return f"{nome or 'Prova'} (comum a {len(set(rotulos))} cargos)"


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa, de cada concurso até 2018, os cadernos e os gabaritos definitivos. Pode parar e retomar."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    indice = ler_indice(_decodificar(rede.baixar(INDICE)))
    # Primeiro 2015 a 2018, do mais velho ao mais novo (2015 é o ano que mais falta no banco); depois
    # 2014 para trás, do mais novo ao mais velho (as provas mais novas servem mais a quem estuda).
    escolhidos = sorted(((u, n, a) for u, n, a in indice if a <= ATE and e_concurso(n)),
                        key=lambda c: (c[2] <= 2014, -c[2] if c[2] <= 2014 else c[2]))
    avisar(f"Cebraspe: {len(indice)} concursos no índice antigo; {len(escolhidos)} até {ATE} e que são concurso")
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "falhas": 0}
    for n, (url, nome, ano) in enumerate(escolhidos[:so] if so else escolhidos, 1):
        ficha = pasta / "concursos" / f"{nome}.json"
        if ficha.is_file():
            dados = json.loads(ficha.read_text(encoding="utf8"))
            if all(l[p].get("baixado") for l in dados["linhas"] for p in ("prova", "gabarito")) or not com_pdf:
                totais["concursos"] += 1
                totais["com_provas"] += bool(dados["linhas"])
                continue
        try:
            texto = _decodificar(rede.baixar(url, tentativas=1))  # muitas páginas dão erro 500 sempre
        except urllib.error.HTTPError as erro:
            avisar(f"[{n}] {nome}: a página não abriu ({erro.code})")
            totais["falhas"] += 1
            continue
        except (urllib.error.URLError, OSError, TimeoutError) as erro:
            avisar(f"[{n}] {nome}: a página não abriu ({type(erro).__name__})")
            totais["falhas"] += 1
            continue
        totais["concursos"] += 1
        linhas = ler_pagina(texto, url)
        dados = {"slug": nome, "url": url, "ano": ano, "banca": BANCA, "linhas": []}
        for linha in linhas:
            item = {"cargo": linha["cargo"]}
            for parte, sub in (("prova", ""), ("gabarito", "gabaritos/")):
                destino = pasta / "pdf" / nome / f"{sub}{_arquivo(linha[parte])}"
                item[parte] = {"url": linha[parte], "arquivo": str(destino.relative_to(pasta))}
                item[parte]["baixado"] = destino.is_file() or (com_pdf and _baixar(linha[parte], destino, avisar))
            totais["provas"] += item["prova"]["baixado"]
            totais["gabaritos"] += item["gabarito"]["baixado"]
            dados["linhas"].append(item)
        ficha.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf8")
        totais["com_provas"] += bool(linhas)
        avisar(f"[{n}] {nome} ({ano}): {len(linhas)} cadernos com gabarito definitivo")
    return totais


def _baixar(url, destino, avisar):
    try:
        conteudo = rede.baixar(url)
    except urllib.error.HTTPError as erro:
        avisar(f"   {_arquivo(url)}: não abriu ({erro.code})")
        return False
    except (urllib.error.URLError, OSError, TimeoutError, ValueError) as erro:
        avisar(f"   {_arquivo(url)}: não abriu ({type(erro).__name__})")
        return False
    if not conteudo.startswith(b"%PDF"):
        avisar(f"   {_arquivo(url)}: não é PDF")
        return False
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(".parcial")
    parcial.write_bytes(conteudo)
    parcial.replace(destino)
    return True


# O gabarito

_LETRA = re.compile(r"^[A-EX]$")  # C, E (certo ou errado) ou A a E (múltipla escolha); X: anulado


_RESPOSTA_NO_ITEM = re.compile(r"^[ \t]*(\d{1,3})\s+(?:[A-Z]\d{6,8}\s*[-–]\s*)?(CERTO|CORRETO|ERRADO)(\s*[-–]\s*ANULAD[OA])?\s*\|", re.M)


def _respostas_no_caderno(texto):
    """O caderno que já vem com o gabarito em cada item: "18 B0702606 - ERRADO | A execução do comando..."."""
    achadas = [(int(n), None if anulada else "E" if r == "ERRADO" else "C") for n, r, anulada in _RESPOSTA_NO_ITEM.findall(texto)]
    numeros = [n for n, _ in achadas]
    return dict(achadas) if len(achadas) >= 5 and numeros == sorted(set(numeros)) else {}


def ler_gabarito(documento):
    """{"respostas": {número: "C", "E" ou None (anulado)}, "cargo", "orgaos": [(nome, sigla)], "definitivo"}.

    O gabarito é uma tabela: uma linha com 20 números de item e, embaixo, 20 letras."""
    palavras = []
    texto = []
    for pagina in documento:
        texto.append(pagina.get_text())
        # "*E": a resposta que mudou depois dos recursos vem com um asterisco.
        palavras += [p[4].lstrip("*") or p[4] for p in pagina.get_text("words", sort=False)]
    respostas, outra_lingua = {}, {}

    def guardar(numeros, letras):
        for numero, letra in zip(numeros, letras):
            onde = outra_lingua if numero in respostas else respostas
            onde.setdefault(numero, None if letra == "X" else letra)

    k = 0
    while k < len(palavras):
        # Uma sequência de números seguidos (21, 22, 23...) e, logo depois, letras: as últimas casam com elas.
        inicio = k
        while k < len(palavras) and palavras[k].isdigit() and (k == inicio or int(palavras[k]) == int(palavras[k - 1]) + 1):
            k += 1
        numeros = [int(p) for p in palavras[inicio:k]]
        # A prova com duas línguas repete os números na mesma linha: "41 42 ... 50 43 44 ... 50".
        fim, linha = k, list(numeros)
        while len(numeros) >= 2 and fim < len(palavras) and palavras[fim].isdigit() and int(palavras[fim]) > 0 and len(linha) < 20:
            linha.append(int(palavras[fim]))
            fim += 1
        j = k if fim == k else fim
        while j < len(palavras) and palavras[j] == "0" and numeros:  # as células vazias da última linha saem como "0"
            j += 1
        if fim > k:
            varias = 0
            while j + varias < len(palavras) and _LETRA.match(palavras[j + varias]) and varias < len(linha):
                varias += 1
            if varias == len(linha):
                guardar(linha, palavras[j : j + varias])
                k = j + varias
                continue
            j = k
        letras = 0
        while j + letras < len(palavras) and _LETRA.match(palavras[j + letras]) and letras < len(numeros):
            letras += 1
        if letras >= 2 and numeros[-letras] > 0:
            guardar(numeros[-letras:], palavras[j : j + letras])
            k = j + letras
            continue
        k = max(k, inicio + 1)
    junto = "\n".join(texto)
    respostas = respostas if len(respostas) >= 5 else _respostas_no_caderno(junto) or respostas
    letras = {r for r in respostas.values() if r}
    if letras <= {"C", "E"} and len(letras) > 0 and len(respostas) >= 10:
        tipo = "certo_errado"
    else:
        tipo = "multipla" if letras & set("ABD") else "certo_errado"
    cargo = re.search(r"^\s*(?:cargo|emprego)\s*(?:\d+\s*)?:\s*(.+)$", junto, re.I | re.M)
    orgaos = _orgaos_do_cabecalho(junto)
    return {
        "respostas": respostas,
        "outra_lingua": outra_lingua,  # as da segunda língua, quando os números se repetem
        "cargo": cargo[1].strip() if cargo else "",
        "orgaos": orgaos,
        "definitivo": bool(re.search(r"definitiv", junto, re.I)) and not re.search(r"preliminar", junto, re.I),
        "tipo": tipo,
    }


_NAO_E_ORGAO = re.compile(r"gabarito|^obs|aplica|^cargo|^caderno|concurso|provimento|sele[çc][ãa]o|^tema|^de\s|^no\s|^nos\s|_|^\(?[A-Z]{1,3}\)?$|^\d|^[áa]rea|especialidade|^edital|n[íi]vel|conhecimentos|forma[çc][ãa]o", re.I)
_ORGAO_DE_CIMA = re.compile(r"^(minist[ée]rio|poder|governo|diretoria|coordena[çc][ãa]o|secretaria\s+de\s+estado\s+de\s+(planejamento|administra|gest))", re.I)


def _orgaos_do_cabecalho(texto):
    """[(nome, sigla)] das linhas em maiúsculas do alto do gabarito ("DEPARTAMENTO DE POLÍCIA FEDERAL (DPF)").
    O mais específico vem primeiro: ministério, poder e diretoria ficam para o fim."""
    linhas = [l.strip() for l in texto.splitlines() if l.strip()]
    achados = []
    for k, linha in enumerate(linhas):
        letras = re.findall(r"[^\W\d_]", linha)
        if len(letras) < 6 or sum(c.isupper() for c in letras) < 0.8 * len(letras):
            continue
        sigla = re.search(r"\(([A-Z][A-Za-z/\-]{1,15})\)\s*$", linha)
        nome = linha[: sigla.start()].strip() if sigla else linha
        if not sigla and k + 1 < len(linhas):  # "(IBAMA)" sozinho na linha de baixo
            sozinha = re.fullmatch(r"\(([A-Z][A-Za-z/\-]{1,15})\)", linhas[k + 1])
            sigla = sozinha
        if _NAO_E_ORGAO.search(nome) or len(nome) < 6:
            continue
        achados.append((nome, sigla[1] if sigla else ""))
    return sorted(achados, key=lambda o: bool(_ORGAO_DE_CIMA.match(o[0])))


# Os números dos itens

_ASCII = re.compile(r"^[!-~]{1,3}$")


def decifrar(fichas, numeros):
    """Os números dos itens, na ordem, a partir das fichas lidas do PDF ("6", "=", ">", ..., "=B").

    Cada caractere da fonte quebrada vale sempre o mesmo algarismo. Alinhando as fichas com os números
    do gabarito, pela ordem (pelo começo ou pelo fim), cada caractere ganha votos para um algarismo; vence
    o mais votado. Depois cada ficha é traduzida, e só valem as que continuam a sequência. Fica o
    alinhamento que acha mais itens do gabarito. Devolve {índice da ficha: número}."""
    if not fichas or not numeros:
        return {}
    melhor, contagem = {}, -1
    # Primeiro como estão escritos: na maioria dos PDFs a fonte está boa, e o gabarito pode ter um buraco (1 a 40 e 61 a 100).
    trocas = [{algarismo: algarismo for algarismo in "0123456789"}]
    trocas += [_troca(fichas, numeros, deslocamento) for deslocamento in sorted({0, len(fichas) - len(numeros)})]
    for troca in trocas:
        achados = _traduzir(fichas, numeros, troca)
        no_gabarito = sum(1 for n in achados.values() if n in set(numeros))
        if no_gabarito > contagem:
            melhor, contagem = achados, no_gabarito
    return melhor


def _troca(fichas, numeros, deslocamento):
    votos = defaultdict(Counter)
    for algarismo in "0123456789":  # na dúvida, o algarismo vale ele mesmo
        votos[algarismo][algarismo] += 0.5
    for k, ficha in enumerate(fichas):
        j = k - deslocamento
        if 0 <= j < len(numeros) and len(str(numeros[j])) == len(ficha):
            for letra, algarismo in zip(ficha, str(numeros[j])):
                votos[letra][algarismo] += 1
    usadas = {letra for ficha in fichas for letra in ficha}
    troca = {letra: v.most_common(1)[0][0] for letra, v in votos.items() if letra in usadas}
    donos = Counter(troca.values())
    return {letra: a for letra, a in troca.items() if donos[a] == 1}  # dois caracteres para um algarismo: nenhum vale


def _traduzir(fichas, numeros, troca):
    """Só valem as fichas que continuam a sequência (um item a mais, ou poucos pulados). Um número que
    o gabarito não tem também vale: abre um item que depois fica de fora, para o texto dele não ir
    parar no item anterior."""
    validos, saida, anterior = set(numeros), {}, min(numeros) - 1
    for k, ficha in enumerate(fichas):
        if not all(letra in troca for letra in ficha):
            continue
        numero = int("".join(troca[letra] for letra in ficha))
        if anterior < numero <= anterior + 6 and (numero in validos or numero == anterior + 1):
            saida[k] = numero
            anterior = numero
    return saida


# A leitura do caderno

LEITOR = 15  # sobe quando a leitura muda, para as provas serem lidas de novo
_COMANDO = re.compile(r"\bjulgue\b|\bjulgar\b|\bassinale\b|\bitens?\s+(a\s+seguir|seguintes|subsequentes|abaixo)", re.I)
_DETERMINADO = r"\b(?:[oa]s?|n[oa]s?|d[oa]s?|ao|aos|à|às|pel[oa]s?|(?:d|n)?ess[ea]s?|(?:d|n)?est[ea]s?|ambos|the|del|al|el)\s+(?:refer\w+\s+|cit\w+\s+|mesm\w+\s+|segund\w+\s+|primeir\w+\s+|dois\s+|duas\s+)?"
_SE_REFERE_AO_TEXTO = re.compile(
    rf"{_DETERMINADO}(?:textos?(?!\s+(?:d[ao]s?\s+(?:CF|Constitui|lei|C[óo]digo|projeto|edital|norma)|constituciona|lega[li]|normativ|publicit|jornal[íi]st|voltad))|texts?|fragmentos?|poemas?|trechos?|charges?|tirinhas?|autora?(?!\s+d[aeo])|figuras?(?!\s+d[aeo]s?\b))\b"
    rf"|{_DETERMINADO}(?:tabelas?|gr[áa]ficos?|planilhas?|imagem|imagens|quadros?|esquemas?|diagramas?|mapas?)"
    r"\s+(?:acima|apresentad|anterior|precedente|mostrad|ilustrad|representad|em\s+apre[çc]o|[\dIVX]+\b)"
    rf"|{_DETERMINADO}(?:tabelas?|gr[áa]ficos?|planilhas?|diagramas?)\s*[,.]"
    r"|\btextos?\s+(?:C[BG]\d|\d|[IVX]+\b)|\bacima\b(?!\s+d[eoa]s?\b)"
    r"|\b(?:caso|casos|situa[çc](?:[ãa]o|[õo]es)|paciente|quadro|hip[óo]tese|empresa|sistema|informa[çc][õo]es|dados|c[óo]digo|circuito|programa|item|problema|contexto|assunto|tema|experimento|exemplo|experi[êe]ncia|estudo|enunciado|modelo|cen[áa]rio)\b[^.,]{0,40}"
    r"\b(?:anteriormente|anterior(?:es)?|precedentes?)\b", re.I)  # fmt: skip
# "Julgue os fragmentos de texto apresentados nos itens a seguir": os fragmentos estão nos itens.
_DENTRO_DOS_ITENS = re.compile(
    r"\b(?:fragmentos?|trechos?|textos?|propostas?)\b[^.]{0,70}\b(?:nos|em\s+cada\s+um\s+dos)\s+(?:pr[óo]ximos\s+|seguintes\s+)?itens\b|\bitens\b[^.]{0,60}\b(?:apresentam?|cont[êe]m|trazem?|s[ãa]o)\b[^.]{0,40}\b(?:fragmentos?|trechos?)\b"
    r"|\bfragmentos?\s+de\s+textos?\s+(?:apresentados?\s+(?:a\s+seguir|abaixo|n[oa]s?|em)\b|a\s+seguir|seguintes?)", re.I)  # fmt: skip


def _se_refere_ao_texto(linhas):
    comando = re.sub(r"\s+", " ", " ".join(l.simples.strip() for l in linhas))
    if _DENTRO_DOS_ITENS.search(comando) and not re.search(r"\b(?:acima|anterior(?:es)?|precedentes?|do\s+texto)\b", comando, re.I):
        return False
    return _SE_REFERE_AO_TEXTO.search(comando) is not None
_CAPA = re.compile(r"de\s+acordo\s+com\s+o\s+comando\s+a\s+que\s+cada\s+um\s+dos\s+itens|marque,?\s+na\s+folha\s+de\s+respostas|nos\s+itens\s+que\s+avaliam", re.I)
# A última linha das instruções: dali em diante já é a prova.
_FIM_DA_CAPA = re.compile(r"\brascunhos,?\s+etc\W*$|\brecursos\s+e\s+equipamentos\s+mencionados\W*$|^\W*PROVAS?\s+OBJETIVAS?\W*$|você\s+perderá\s+[\d,.]+\s+pontos?\W*$")
_DISCURSIVA = re.compile(r"\b[Nn]esta prova, faça o que se pede\b|\bimpresso em sua folha de respostas\b")


def _mesmo_paragrafo(apoio, comando):
    """O comando continua o parágrafo que a última linha do texto de apoio começou ("João, aprovado em concurso para" / "auditor, foi...")?"""
    if not apoio or not comando or apoio[-1].figura:
        return False
    ultima, seguinte = apoio[-1], comando[0]
    if re.search(r"[.!?:;…]\W*$", ultima.simples.strip()):
        return False
    minuscula = re.match(r"\W*[a-zà-ú\d]", seguinte.simples) is not None
    if (ultima.pagina, ultima.coluna) != (seguinte.pagina, seguinte.coluna):
        return minuscula
    # O espaço entre as linhas é o do próprio parágrafo (há cadernos com as linhas bem afastadas).
    vaos = [b.y0 - a.y1 for a, b in zip(comando[:4], comando[1:4]) if (a.pagina, a.coluna) == (b.pagina, b.coluna)]
    perto = -4 < seguinte.y0 - ultima.y1 < max((ultima.y1 - ultima.y0) * 0.7, min(vaos) + 1 if len(vaos) >= 2 else 0)
    return perto and (minuscula or ultima.recuo >= 8 and ultima.x1 > max(l.x1 for l in comando) - 25)


_ABREVIADA = re.compile(r"\b(Cia|Ltda|S\.?A|Drª?|Dra|Srª?|Sra|Prof|Profª|Exm[oa]|arts?|[Nn]|inc|Av|St|Mrs?|vs|pp?|ed|fls?|EE|UU)\.")
# No meio do caso contado pelo comando: "Na situação descrita no texto, considere que...", "o paciente citado no texto anterior".
_AINDA_O_TEXTO = re.compile(
    r"\b(?:descrit|citad|referid|mencionad|apresentad|indicad|relatad|dad)[oa]s?\s+(?:acima|anteriormente|n[oa]\s+(?:texto|figura|tabela|gr[áa]fico|quadro|situa[çc][ãa]o|caso)\b)"
    r"|\b(?:n[oa]|d[oa]|ao|à|pel[oa]|[oa])\s+(?:texto|figura|tabela|gr[áa]fico|quadro|situa[çc][ãa]o(?:\s+hipot[ée]tica)?|caso(?:\s+cl[íi]nico)?|paciente)\s+(?:anterior|precedente|acima|apresentad|indicad)"
    r"|\b(?:per[íi]odos?|trechos?|informa[çc][õo]es|sentidos?|ideias?|linhas?|dados)\s+(?:\w+\s+){0,2}do\s+texto\b|\(\s*(?:ℓ+|[RL]|linhas?)\s*\.?\s*\d|\bainda\s+(?:com|em|no|na|sobre|a)\b[^.]{0,40}\b(?:texto|figura|tabela|situa[çc][ãa]o|caso)\b",
    re.I)  # fmt: skip


def _traz_o_proprio_caso(comando):
    """O comando conta a situação antes de mandar julgar os itens (e não só: "Ainda com relação ao texto, julgue...")?"""
    codigo = len(comando) >= 5 and sum(len(re.findall(r"[;{}()=\[\]]", l.simples)) for l in comando) >= 8
    texto = _ABREVIADA.sub(r"\1", " ".join(l.simples.strip() for l in comando))
    caso = re.split(r"(?<=[.!?:])\s+(?=[A-ZÀ-Ü])", texto)[:-1]
    if sum(map(len, caso)) < 100:
        return codigo
    # O caso curto que fala de um texto de antes dele não está completo sem o texto.
    return codigo or sum(map(len, caso)) > 700 or not _AINDA_O_TEXTO.search(" ".join(caso))


_PEDACO_DE_PARENTESE = re.compile(r"[\s\u239b-\u23ad\u23b0\u23b1×¢£¤¥¦¨©¬®¯´µ¶·¸»¹¿]+")


def _so_sinais_sem_traducao(texto):
    return "\ufffd" in texto and re.search(r"[^\W_]", texto) is None


def embaralhada(texto):
    """Título numa fonte que o PDF não traduz ("oRpTre_f", "mofsR�fSaVq`sR"), código interno da gráfica ("||004_09||")
    ou só o pedaço de um parêntese grande: sai do texto. "Lei n.º 6.404/1976.", "D x = e²." e "cod_cargo" ficam."""
    t = texto.strip().rstrip("_ ")
    if not t:
        return False
    if _PEDACO_DE_PARENTESE.fullmatch(t) or re.fullmatch(r"\|\|.*\|\|", t) or _so_sinais_sem_traducao(t):
        return True
    if " " in t or len(t) < 4:
        return False
    trocas = sum(len(re.findall(r"[a-zà-ÿ][A-ZÀ-Ý]", p)) for p in re.findall(r"[^\W\d_]+", t))  # "oRpTre": minúscula, maiúscula, de novo
    return trocas >= 1 and re.search(r"[\ufffd`]", t) is not None or trocas >= 2 and "_" in t  # "getElementById" fica


def _corpo(itens):
    tamanhos = Counter(round(i.tamanho) for i in itens if not i.figura and len(i.simples.strip()) > 20)
    return tamanhos.most_common(1)[0][0] if tamanhos else 10


def _e_numero_de_linha(item, corpo):
    return re.fullmatch(r"\s*\d{1,3}\s*", item.simples) is not None and item.tamanho <= corpo * 0.75


_AVISO_DO_GABARITO = re.compile(r"GABARITO\s+(?:DEFINITIVO|PRELIMINAR)")


def _sem_a_capa(itens):
    """O caderno feito com as fichas dos itens começa com "Curso: ...", "<<N. Cargo/>>", "<<Nome do Cargo/>>" e o nome do
    cargo em maiúsculas: nada disso é texto do primeiro item."""
    k = next((k for k, i in enumerate(itens[:15]) if not i.figura and "<<Nome do Cargo/>>" in i.simples), None)
    if k is None:
        return itens
    while k + 1 < len(itens) and not itens[k + 1].figura and not re.search(r"[a-zà-ÿ]{2}", itens[k + 1].simples):
        k += 1
    return itens[k + 1 :]


def _fichas(documento, corpo):
    """Os pedaços de texto que podem ser números de item, por fonte: {(fonte, tamanho): [ficha]}.

    Ficha: (página, coluna, y0, x0, y1, texto). A fonte dos números só tem pedaços curtos."""
    por_fonte = defaultdict(list)
    for n, pagina in enumerate(documento):
        meio = pagina.rect.width / 2
        for bloco in pagina.get_text("dict")["blocks"]:
            for linha in bloco.get("lines", []):
                for span in linha["spans"]:
                    texto = span["text"].strip()
                    if texto and not _AVISO_DO_GABARITO.fullmatch(texto):  # vem no alto das páginas, na letra dos números
                        x0, y0, _, y1 = span["bbox"]
                        por_fonte[(span["font"], round(span["size"], 1))].append((n, 0 if x0 < meio * 0.8 else 1, y0, x0, y1, texto))
    saida = {}
    for chave, lista in por_fonte.items():
        curtas = [f for f in lista if _ASCII.match(f[5])]
        if chave[1] > corpo * 0.6 and len(curtas) >= 3 and len(curtas) >= 0.9 * len(lista):
            saida[chave] = sorted(curtas)
    return saida


def ler_prova(caminho, numeros, recortar=None):
    """Itens e textos do caderno. `numeros`: os números de item do gabarito, para decifrar a fonte.

    Devolve {"questoes": [...], "textos": {id: (conteudo, imagens)}, "com_texto", "sigla"}."""
    documento = pymupdf.open(caminho)
    leitura = pdf.ler(documento)
    saida = {"questoes": [], "textos": {}, "com_texto": leitura.com_texto, "sigla": _sigla(leitura.repetidas)}
    if not leitura.com_texto or not numeros:
        return saida
    # O código interno da banca vem grudado na primeira palavra do item ("<<07MPEAM...>>Se a"): a palavra fica.
    # (Em "<<Dif/>>17 <<07MPEAM...>>A preocupação", o 17 é o número do item: fica, para a linha ser achada por ele.)
    def limpo(texto):
        return sem_codigo_interno(texto.replace("<<Dif/>>", ""))

    itens = [i if i.figura or "<<" not in i.simples else replace(i, texto=limpo(i.texto), simples=limpo(i.simples)) for i in _sem_a_capa(leitura.itens)]
    itens = [i for i in itens if i.figura or i.simples.strip()]
    corpo = _corpo(itens)
    if corpo > 14:  # caderno ampliado: o recuo cresce com a letra, e as medidas aqui são as do caderno comum
        itens = [i if i.figura else replace(i, recuo=i.recuo * 10 / corpo) for i in itens]
    # A fonte dos números é a que decifra mais itens.
    melhor = {}
    candidatas = _fichas(documento, corpo)
    # O PDF às vezes guarda a mesma fonte em pedaços (os itens 51 a 70 numa, 71 a 120 noutra): as do mesmo
    # tamanho também valem juntas.
    por_tamanho = defaultdict(list)
    for (_, tamanho), fichas in candidatas.items():
        por_tamanho[tamanho] += fichas
    juntas = [sorted(f) for f in por_tamanho.values()]
    for fichas in list(candidatas.values()) + juntas:
        achados = decifrar([f[5] for f in fichas], sorted(numeros))
        if len(achados) > len(melhor):
            melhor = {fichas[k]: n for k, n in achados.items()}
    # Ou a segunda metade da prova veio num tamanho um pouco diferente (1 a 70 em 9, 71 a 120 em 10).
    for fichas in candidatas.values():
        if len(fichas) >= 5 and len(melhor) < len(numeros) and not melhor.keys() & set(fichas) and all(f[5].isdigit() for f in fichas):
            somadas = sorted({*melhor, *fichas})
            achados = decifrar([f[5] for f in somadas], sorted(numeros))
            if len(achados) >= len(melhor) + 5:
                melhor = {somadas[k]: n for k, n in achados.items()}
    de_antes = _itens_de_antes(list(candidatas.values()) + juntas, melhor, sorted(int(n) for n in numeros))
    melhor.update(de_antes)
    itens = _partir_as_coladas(documento, itens, melhor)
    melhor.update(_numeros_em_outra_fonte(itens, melhor, numeros))
    itens = _figuras_com_numero(itens, melhor)
    sequencia = _com_os_numeros(itens, melhor)
    montagem = _Montagem(documento, corpo, recortar, saida)
    montagem.montar(sequencia)
    if recortar:
        fichas = {n: f for f, n in melhor.items()}
        _as_que_sumiram(saida["questoes"], montagem.lugares, fichas, sequencia)
        _como_impressas(documento, saida["questoes"], montagem.lugares, sequencia, fichas, recortar, montagem.fora_do_lugar)
    fora = set(de_antes.values())
    saida["questoes"] = [q for q in saida["questoes"] if q["numero"] not in fora]
    usados = {q["texto"] for q in saida["questoes"]}
    saida["textos"] = {k: t for k, t in saida["textos"].items() if k in usados or not fora}
    return saida


def _itens_de_antes(candidatas, achadas, numeros):
    """O gabarito é só da parte específica (51 a 120), mas o caderno traz também os itens 1 a 50: sem contá-los, a parte
    básica inteira virava texto de apoio do item 51. {ficha: número} dos de antes, quando estão quase todos lá."""
    if not achadas or not numeros or numeros[0] <= 5:
        return {}
    primeira, falta = min(achadas), numeros[0] - 1
    for fichas in candidatas:
        antes = [f for f in fichas if f < primeira]
        achados = decifrar([f[5] for f in antes], list(range(1, falta + 1))) if len(antes) >= 0.8 * falta else {}
        achados = {antes[k]: n for k, n in achados.items() if 1 <= n <= falta}
        if len(achados) >= 0.8 * falta:
            return achados
    return {}


def _numeros_em_outra_fonte(itens, fichas, numeros):
    """O item 95 com o número numa fonte diferente da dos outros: a linha "95 De acordo com..." está na margem dos números,
    depois da linha do 94 e antes da do 96."""
    def linha_da(ficha):
        pagina, _, y0, x0, y1, _ = ficha
        return next((k for k, i in enumerate(itens) if not i.figura and i.pagina == pagina and abs(i.x0 - x0) < 3 and i.y0 < y1 and y0 < i.y1), None)

    onde = {n: linha_da(f) for f, n in fichas.items()}
    onde = {n: k for n, k in onde.items() if k is not None}
    margens = {(f[1], round(f[3])) for f in fichas}
    novas = {}
    for n in sorted(int(k) for k in numeros):
        antes, depois = [m for m in onde if m < n], [m for m in onde if m > n]
        if n in fichas.values() or not antes:
            continue
        de, ate = onde[max(antes)], onde[min(depois)] if depois else len(itens)
        for k in range(de + 1, ate):
            i = itens[k]
            if not i.figura and re.match(rf"{n}(\s+\S|\s*$)", i.simples) and any((i.coluna, round(i.x0) + d) in margens for d in (-2, -1, 0, 1, 2)):
                novas[(i.pagina, i.coluna, i.y0, i.x0, i.y1, str(n))] = n
                onde[n] = k
                break
    return novas


def _figuras_com_numero(itens, numeros):
    """Uma figura (quase sempre uma fórmula) que cobriu o número de um item: a parte dela a partir do número é do item,
    e a de cima fica com o item de antes. Sem isto, o item sumia e a fórmula dele ia parar no anterior."""
    saida = []
    for i in itens:
        dentro = sorted({(f[2], f[3]) for f in numeros if i.figura and f[0] == i.pagina and i.x0 - 3 <= f[3] <= i.x0 + 20
                         and i.y0 - 3 < (f[2] + f[4]) / 2 < i.y1 + 3})  # fmt: skip
        if not dentro:
            saida.append(i)
            continue
        cortes = [y - 2 for y, _ in dentro] + [i.y1]
        if cortes[0] - i.y0 >= 14:
            saida.append(replace(i, y1=cortes[0] - 1))
        saida += [replace(i, y0=de, y1=max(ate - 1, de + 8), x0=x0 + 10) for (_, x0), de, ate in zip(dentro, cortes, cortes[1:])]
    return saida


def _as_que_sumiram(questoes, lugares, fichas, sequencia):
    """O item cujo número está na página, mas de que não saiu texto nenhum: entra vazio, para levar a imagem impressa."""
    lidos = {q["numero"]: q for q in questoes}
    modelo = next((l for l, _ in sequencia if not l.figura), None)
    if len(lidos) < 5 or modelo is None:
        return
    for n, (pagina, coluna, y0, x0, y1, texto) in fichas.items():
        if n in lidos:
            continue
        vizinhas = [lidos[k] for k in (n - 1, n + 1) if k in lidos]
        if not vizinhas:
            continue
        iguais = len(vizinhas) == 1 or vizinhas[0]["texto"] == vizinhas[1]["texto"]
        questoes.append({**vizinhas[0], "numero": n, "enunciado": "", "imagens": [], "texto": vizinhas[0]["texto"] if iguais else None})
        lugares[n] = [replace(modelo, pagina=pagina, coluna=coluna, texto=texto, simples=texto, x0=x0, x1=x0 + 9, y0=y0, y1=y1)]
    questoes.sort(key=lambda q: q["numero"])


def _como_impressas(documento, questoes, lugares, sequencia, fichas, recortar, comecos):
    """O item que é só uma fórmula, ou que tem sinais que o PDF não diz quais são ("�"), leva a imagem de como está impresso.
    Também o que ficou com a fórmula (ou o botão) fora do lugar, ou parou no meio da frase."""
    for q in questoes:
        letras = re.sub(r"\[figura \d+\]|[\W_]", "", q["enunciado"])
        fora_do_lugar = q["numero"] in comecos or formulas.quebrado(q["enunciado"]) or formulas.cortada(q["enunciado"])
        if not bancas._ILEGIVEL.search(q["enunciado"]) and len(letras) >= 3 and not fora_do_lugar:
            continue
        linhas = lugares.get(q["numero"]) or []
        imagens = []
        for pagina, coluna in dict.fromkeys((l.pagina, l.coluna) for l in linhas):
            daqui = [l for l in linhas if (l.pagina, l.coluna) == (pagina, coluna)]
            de, ate = min(l.y0 for l in daqui) - 3, max(l.y1 for l in daqui)
            # A fórmula às vezes tem linhas que a leitura jogou fora: o recorte vai até o que vem depois do item.
            fora = [l.y0 for l, _ in sequencia if l.pagina == pagina and l.coluna in (coluna, -1) and l.y0 >= ate - 3 and not any(l is o for o in daqui)]
            fora += [f[2] for n, f in fichas.items() if n != q["numero"] and f[:2] == (pagina, coluna) and f[2] >= ate - 3]
            folha = documento[pagina].rect
            limite = min([y - 1 for y in fora] + [ate + 30, max(ate, folha.height * 0.945)])
            meio = min([l.x0 - 4 for l, _ in sequencia if l.pagina == pagina and l.coluna == 1] + [folha.width / 2 + 4])
            x0, x1 = {0: (0, meio), 1: (meio, folha.width)}.get(coluna, (0, folha.width))
            area = pymupdf.Rect(min(l.x0 for l in daqui), de, max(l.x1 for l in daqui), ate)
            impressos = [pymupdf.Rect(w[:4]) for w in documento[pagina].get_text("words")] + [d["rect"] for d in documento[pagina].get_drawings()]
            for r in impressos + [pymupdf.Rect(i["bbox"]) for i in documento[pagina].get_image_info()]:
                if r.x0 >= x0 and r.x1 <= x1 and r.y0 >= de - 6 and (r.y0 + r.y1) / 2 < limite and r.height < 200 and r.width < x1 - x0 - 20:
                    area |= r
            imagens.append(recortar(documento, pdf.Figura(pagina, area.x0 - 2, area.y0 - 1, area.x1 + 2, area.y1 + 1, coluna)))
        if imagens:
            q["enunciado"], _ = ilegiveis.com_a_imagem(comecos.get(q["numero"], q["enunciado"]), [], len(imagens))
            q["imagens"] = imagens
            q["recorte"] = True


def _continua(linha, itens):
    """O pedaço é a continuação de uma linha partida por um ícone ("...o botão [ícone], será exibido"): encosta nele."""
    return any(i is not linha and i.pagina == linha.pagina and -2 <= linha.x0 - i.x1 < 6 and i.y0 < linha.y1 and linha.y0 < i.y1 for i in itens)


def _partir_as_coladas(documento, itens, numeros):
    """Com o vão entre as colunas estreito, o PDF às vezes junta a linha da esquerda com a da direita numa
    linha só, que parece ocupar a página toda e bagunça a ordem de leitura. A coluna da direita começa
    onde ficam os números dos itens de lá: a linha se parte ali, se o PDF mostra um vão ali. E a linha que
    começa ali mesmo (a coluna da direita um pouco antes do meio da página) é da coluna da direita."""
    inicios = Counter(round(f[3]) for f in numeros if f[1] == 1)
    if not inicios:
        return itens
    por_pagina, esquerda = defaultdict(Counter), defaultdict(Counter)
    for f in numeros:
        (por_pagina if f[1] == 1 else esquerda)[f[0]][round(f[3])] += 1
    todas_da_esquerda = sum(esquerda.values(), Counter())
    # Sem número na coluna da direita desta página (um texto comprido), a margem é a das linhas de lá.
    da_direita_na_pagina = defaultdict(Counter)
    for i in itens:
        if not i.figura and i.coluna == 1 and i.pagina not in por_pagina:
            da_direita_na_pagina[i.pagina][round(i.x0)] += 1

    def margem_da_direita(pagina):
        # (O texto numerado de 3 em 3 linhas fica um pouco para dentro: o título e o que vem depois dele marcam o começo.)
        linhas = da_direita_na_pagina.get(pagina, Counter())
        if linhas and linhas.most_common(1)[0][1] >= 4:
            return min(x for x, quantas in linhas.items() if quantas >= 2)
        return (por_pagina.get(pagina) or inicios).most_common(1)[0][0]

    pedacos_da_pagina = {}
    saida, paginas = [], set()
    for i in itens:
        margem = margem_da_direita(i.pagina)
        da_direita = i.coluna == -1 or i.coluna == 0 and i.pagina in por_pagina and not _continua(i, itens)
        if not i.figura and da_direita and margem - 12 <= i.x0 <= margem + 30:
            # A coluna da direita que começa um pouco antes do meio da página parece ocupar as duas; e o número do
            # item de lá, sozinho na linha, acaba antes do meio e parece da esquerda (cortava o item ao lado).
            saida.append(replace(i, coluna=1, recuo=max(0.0, i.x0 - margem)))
            paginas.add(i.pagina)
            continue
        # (Na linha que já é da esquerda: só a letra da alternativa ao lado, grudada no fim; ou tudo, se a página tem mesmo
        # números à direita e o leitor de PDF a tomou por uma coluna só.)
        da_esquerda_tambem = i.coluna == 0 and i.pagina in por_pagina and i.x1 > margem + 3 and (
            por_pagina[i.pagina].most_common(1)[0][1] >= 3 or i.x1 < margem + 14 and re.search(r"\s[A-E]$", i.simples))  # fmt: skip
        if i.figura or not (i.coluna == -1 or da_esquerda_tambem) or not (i.x0 < margem - 40 and i.x1 > margem + 3):
            saida.append(i)
            continue
        if i.pagina not in pedacos_da_pagina:
            pedacos_da_pagina[i.pagina] = [(s["bbox"], s["text"]) for b in documento[i.pagina].get_text("dict")["blocks"]
                                           for l in b.get("lines", []) for s in l["spans"] if s["text"].strip()]  # fmt: skip
        pedacos = sorted((p for p in pedacos_da_pagina[i.pagina] if i.y0 < (p[0][1] + p[0][3]) / 2 < i.y1), key=lambda p: p[0][0])
        corte = next((b[0][0] for a, b in zip(pedacos, pedacos[1:]) if margem - 2 <= b[0][0] <= margem + 30 and b[0][0] - a[0][2] >= 2), None)
        # Só os pedaços dentro da linha: às vezes ela pegou só a letra da direita, e o resto é outra linha.
        direita = re.sub(r"\s+", " ", " ".join(t for (x0, _, x1, _), t in pedacos if corte is not None and x0 >= corte - 0.5 and x1 <= i.x1 + 1)).strip()
        comeco = direita[:12]
        k = i.simples.rfind(comeco) if comeco else -1
        if k <= 0:
            saida.append(i)
            continue
        j = i.texto.rfind(comeco)
        texto_esq, texto_dir = (i.texto[:j], i.texto[j:]) if j > 0 else (i.simples[:k], i.simples[k:])
        fim_esq = max(a[0][2] for a in pedacos if a[0][0] < corte - 0.5)
        da_esquerda = esquerda.get(i.pagina) or todas_da_esquerda
        recuo = max(0.0, i.x0 - da_esquerda.most_common(1)[0][0]) if da_esquerda else i.recuo
        saida.append(replace(i, texto=texto_esq.rstrip(), simples=i.simples[:k].rstrip(), x1=fim_esq, coluna=0, recuo=recuo))
        saida.append(replace(i, texto=texto_dir.strip(), simples=i.simples[k:].strip(), x0=corte, coluna=1, recuo=max(0.0, corte - margem)))
        paginas.add(i.pagina)
    for pagina in paginas:
        saida = _na_ordem_das_colunas(saida, pagina)
        margem = margem_da_direita(pagina)
        # Sem os números, a margem da coluna da direita tinha saído do texto dos itens: o recuo dele era zero.
        saida = [replace(i, recuo=max(0.0, i.x0 - margem)) if i.pagina == pagina and not i.figura and i.coluna == 1 else i for i in saida]
    return saida


def _partir_no_numero(itens, ficha):
    """(índice da linha, os pedaços dela), quando o número do item ficou no meio de uma linha: "julgue os itens 99 Se Z for...",
    com a linha da outra coluna grudada antes, ou uma sobra ("õ69 Identificar..."). None quando não é o caso."""
    pagina, coluna, y0, x0, y1, texto = ficha
    for k, i in enumerate(itens):
        if i.figura or i.pagina != pagina or not (i.y0 < y1 and y0 < i.y1) or not i.x0 < x0 < i.x1 - 12:
            continue
        esperado = len(i.texto) * (x0 - i.x0) / (i.x1 - i.x0)
        lugares = [m.start() for m in re.finditer(r"(?<!\d)" + re.escape(texto) + r"(?=\s)", i.texto)]
        if not lugares:
            continue
        corte = min(lugares, key=lambda j: abs(j - esperado))
        antes, depois = i.texto[:corte].rstrip(), i.texto[corte:]
        if abs(corte - esperado) > 0.25 * len(i.texto) and re.search(r"\w", antes):
            continue
        if any(t.count(m) % 2 for t in (antes, depois) for m in ("**", "__")):
            antes, depois = re.sub(r"\*\*|__", "", antes), re.sub(r"\*\*|__", "", depois)
        limpo = [re.sub(r"\*\*|__|\*", "", t) for t in (antes, depois)]
        pedacos = [replace(i, texto=depois, simples=limpo[1], x0=x0, coluna=coluna, recuo=0.0)]
        if len(re.findall(r"\w", antes)) >= 2 or re.search(r"[.;:?!]", antes):
            pedacos.insert(0, replace(i, texto=antes, simples=limpo[0], x1=x0 - 1, coluna=0 if i.coluna == -1 else i.coluna))
        return k, pedacos
    return None


def _com_os_numeros(itens, numeros):
    """[(linha, número ou None)] na ordem de leitura, com cada número antes da primeira linha do item.

    O número às vezes é uma linha só dele, às vezes vem grudado no começo da primeira linha do item."""
    itens = list(itens)

    def perto(pagina, y0, x0, y1):
        return [k for k, i in enumerate(itens) if not i.figura and i.pagina == pagina and abs(i.x0 - x0) < 3 and i.y0 < y1 and y0 < i.y1]

    # O número da coluna da direita às vezes gruda no fim da linha da esquerda (e a linha parece ocupar
    # a página toda, o que bagunça a ordem de leitura): sai de lá, e a página volta para a ordem das colunas.
    coladas, paginas = set(), set()
    for ficha in numeros:
        pagina, _, y0, x0, y1, texto = ficha
        if perto(pagina, y0, x0, y1):
            continue
        fim = re.compile(r"\s+" + re.escape(texto) + r"([*_]*)\s*$")
        for k, i in enumerate(itens):
            if not i.figura and i.pagina == pagina and i.y0 < y1 and y0 < i.y1 and i.x0 < x0 < i.x1 and fim.search(i.texto):
                sem = fim.sub(r"\1", i.texto)
                itens[k] = replace(i, texto=sem, simples=re.sub(r"\*\*|__|\*", "", sem), x1=x0 - 1, coluna=0 if i.coluna == -1 else i.coluna)
                coladas.add(ficha)
                paginas.add(pagina)
                break
        else:
            partida = _partir_no_numero(itens, ficha)
            if partida:
                k, pedacos = partida
                itens[k : k + 1] = pedacos
                paginas.add(pagina)
    for pagina in paginas:
        itens = _na_ordem_das_colunas(itens, pagina)
    marcas = defaultdict(list)  # índice da linha -> [(número, tirar do começo)]
    for ficha, numero in numeros.items():
        pagina, _, y0, x0, y1, texto = ficha
        achadas = perto(pagina, y0, x0, y1)
        if achadas:
            # Com as linhas bem juntas, a de cima (o comando) também encosta no número: vale a que começa por ele.
            dele = next((k for k in achadas if itens[k].simples.strip().startswith(texto)), achadas[0])
            marcas[dele].append((numero, texto))
        else:
            # O item começa na linha logo à direita do número: ele saiu do fim da linha da outra coluna, ou estava sozinho
            # na última (ou na primeira) linha da coluna e pareceu o número da página.
            direita = [k for k, i in enumerate(itens) if not i.figura and i.pagina == pagina and x0 < i.x0 < x0 + 40
                       and i.y0 < y1 and y0 < i.y1]  # fmt: skip
            # Ou ao lado dele só há a figura (uma fórmula desenhada, um ícone no começo da frase), e o número saiu com os
            # rótulos dela.
            direita = direita or [k for k, i in enumerate(itens) if i.figura and i.pagina == pagina and x0 - 3 < i.x0 < x0 + 60
                                  and i.y0 < y1 and y0 < i.y1]  # fmt: skip
            if direita:
                marcas[direita[0]].append((numero, "", ficha))
    sequencia = []
    for k, item in enumerate(itens):
        if k not in marcas:
            sequencia.append((item, None))
            continue
        numero, texto, *onde = marcas[k][0]
        if item.figura:
            modelo = next(i for i in itens if not i.figura)
            ficha = replace(modelo, pagina=item.pagina, coluna=item.coluna, texto=str(numero), simples=str(numero), y0=onde[0][2], x0=onde[0][3],
                            x1=onde[0][3] + 9, y1=onde[0][4], recuo=0.0)  # fmt: skip
            sequencia += [(ficha, numero), (item, None)]
            continue
        resto = re.sub(r"^[*_\s]*" + re.escape(texto) + r"[*_]*\s*", "", item.texto, count=1) if texto else item.texto
        # O que está na mesma altura do número (a primeira linha do item, o resto dela depois de um ícone)
        # pode ter vindo antes dele na leitura: vai para depois.
        mesma_linha = []
        while sequencia and sequencia[-1][1] is None and (_mesma_altura(sequencia[-1][0], item) or _logo_depois(item, sequencia[-1][0])):
            mesma_linha.insert(0, sequencia.pop()[0])
        sequencia.append((item, numero))
        depois = mesma_linha
        if resto.strip():
            simples = re.sub(r"\*\*|__|\*", "", resto)
            depois = [replace(item, texto=resto, simples=simples, x0=item.x0 + 1, recuo=max(item.recuo, 18))] + mesma_linha
        sequencia += [(l, None) for l in sorted(depois, key=lambda l: l.x0)]
    return sequencia


_JUSTIFICATIVA = re.compile(r"\s*\bJUSTIFICATIVA\s*[–—-]")
# O título da próxima parte da prova, que ficou no fim do último item da parte de antes.
_TITULO_NO_FIM = re.compile(r"(?:\n|(?<=[.!?])\s)[*_]*(CONHECIMENTOS|RASCUNHO|GRUPO [IVX]+|DIREITO|NOÇÕES|LÍNGUA)\b[^a-zà-ü\n]*$")
# O número da página, a área de rascunho, o código do caderno no alto da folha ("002_04").
_SOBRA = re.compile(r"^\s*([–—-]\s*\d{1,3}\s*[–—-]|RASCUNHO|\(RASCUNHO\)|espaço livre|\d{3}_\d{2})[\s_]*$", re.I)


def _na_ordem_das_colunas(itens, pagina, cortes=(), faixas=True):
    """A página em faixas (cada linha da largura toda abre uma) e, em cada faixa, a coluna da esquerda e depois a da
    direita. `cortes`: outras alturas que abrem faixa. Com `faixas=False`, a página é uma faixa só."""
    da_pagina = [i for i in itens if i.pagina == pagina]
    largas = [i.y0 for i in da_pagina if not i.figura and i.coluna == -1 and faixas] + list(cortes)
    meio = (min(i.x0 for i in da_pagina) + max(i.x1 for i in da_pagina)) / 2

    def chave(i):
        faixa = sum(1 for y in largas if y <= i.y0 + 0.5)
        if i.coluna == -1 and not i.figura and faixas:
            return (faixa, 0, 0, i.y0, i.x0)
        coluna = i.coluna if i.coluna in (0, 1) else (0 if (i.x0 + i.x1) / 2 < meio else 1)
        return (faixa, 1, coluna, i.y0, i.x0)

    ordenada = iter(sorted(da_pagina, key=chave))
    return [next(ordenada) if i.pagina == pagina else i for i in itens]


def _mesma_altura(antes, item):
    """Na mesma coluna e na mesma altura. Duas linhas de texto só estão na mesma altura se uma cobre boa parte da outra:
    com as linhas muito juntas, a de cima encosta na de baixo (e o fim de um item ia parar no meio do seguinte)."""
    if antes.pagina != item.pagina or getattr(antes, "coluna", -1) != item.coluna:
        return False
    junto = min(antes.y1, item.y1) - max(antes.y0, item.y0)
    if getattr(antes, "figura", None) or getattr(item, "figura", None):
        return junto > 1
    return junto > max(1, 0.3 * min(antes.y1 - antes.y0, item.y1 - item.y0))


def _logo_depois(numero, linha):
    """A linha começa logo à direita do número, na altura dele: é a primeira do item (mesmo na largura toda, quando
    o número, sozinho, parece ser da coluna da esquerda)."""
    junto = min(linha.y1, numero.y1) - max(linha.y0, numero.y0)
    return (not linha.figura and linha.pagina == numero.pagina and 5 < linha.x0 - numero.x0 < 40
            and junto > max(1, 0.3 * min(linha.y1 - linha.y0, numero.y1 - numero.y0)))  # fmt: skip


def _sigla(repetidas):
    """"CESPE/UnB – DPF" no alto das páginas -> "DPF"."""
    for texto, onde in repetidas:
        achado = re.match(r"\s*CESPE\s*/\s*UnB\s*[–-]\s*(.{2,30})$", texto)
        if achado and onde == "topo":
            return achado[1].strip()
    return ""


_SEM_PONTO = re.compile(r"[^\W\d_][*_]*\s*$|,\s*$")  # a linha acaba numa palavra ou numa vírgula: a frase continua
_TEM_COMANDO = re.compile(r"\b(?:julg\w+|judge|juzg\w+|acerca|responda|hipotétic\w+|respeito|text|textos?|referentes?)\b", re.I)
_COMANDO_OU_TITULO = re.compile(r"\bjulgue\b|\bjulgar\b|\bite(?:m|ns)\s+(?:a\s+seguir|que\s+se|subsequentes?|seguintes?|abaixo|de\s+\d)|\b(?:seguintes?|próximos?)\s+ite(?:m|ns)\b"
                                r"|^\s*(?:texto\b|acerca\s+d|a\s+respeito\s+d|com\s+(?:base|relação|referência)|no\s+que\s+(?:se|concerne|diz)|em\s+relação|considerando\b|considere\b|tendo\b)", re.I)  # fmt: skip


_FIGURA_ABAIXO = re.compile(
    r"\b(?:figuras?|tabelas?|gr[áa]ficos?|imagem|imagens|diagramas?|esquemas?|mapas?|quadros?|ilustra[çc]\w+|circuitos?|fotografias?|fotos?|tel[ae]s?|desenhos?|croquis?|planilhas?)\b"
    r"(?:[ ,]+(?!julgue|itens|item|quest)\w+){0,3}?[ ,]+(?:abaixo|a seguir|ao lado|seguintes?)\b", re.I)  # fmt: skip

# "...apresentará o seguinte resultado.", "...é dada pela expressão a seguir:": o item ainda mostra alguma coisa embaixo.
_PROMETE = re.compile(r"\b(?:a seguir|abaixo|(?:seguintes?|abaixo)(?: (?!ite)[\w-]+){0,4})\s*[.:]\s*$", re.I)

# "a figura acima", "o circuito ilustrado", "o gráfico mostrado": o texto conta com um desenho.
_FALA_DE_FIGURA = re.compile(
    r"\b(?:figuras?|tabelas?|gr[áa]ficos?|diagramas?|esquemas?|mapas?|ilustra[çc][ãõ]\w+|circuitos?|fotografias?|fotos?|desenhos?|croquis?|planilhas?|fluxogramas?|quadros?(?! cl[íi]nico))\b"
    r"(?:[ ,]+(?!julgue|itens|item|quest)\w+){0,3}?[ ,]+(?:abaixo|a seguir|ao lado|acima|mostrad\w+|ilustrad\w+|apresentad\w+|representad\w+|precedentes?|anterior(?:es)?|seguintes?)\b"
    r"|\b(?:ilustrad[ao]s?|mostrad[ao]s?|apresentad[ao]s?|representad[ao]s?|esquematizad[ao]s?) (?:n[ao]s? )?(?:figuras?|tabelas?|gr[áa]ficos?|diagramas?|esquemas?|mapas?|quadros?)\b", re.I)  # fmt: skip

_CODIGO_SOZINHO = re.compile(r"^\s*(?:›+)?(?:\d{3}C[A-Z]\d{6,}|\d{6}_\d\d?N\d+|[A-Z]\d{7}|\d{3}CG\d_\d+N\d+)\s*$")

TOPO = 34  # o cabeçalho das provas fica acima disto


class _Montagem:
    def __init__(self, documento, corpo, recortar, saida):
        self.documento, self.corpo, self.recortar, self.saida = documento, corpo, recortar, saida
        self.bloco = []  # linhas fora dos itens: texto de apoio e comando
        self.base = []  # o último texto de apoio (sem o comando)
        self.texto = None  # o texto associado dos itens atuais
        self.item = None
        self.lugares = {}  # {número: o que está impresso no item}
        self.fora_do_lugar = {}  # {número: o que se lê antes dos pedaços de fórmula no meio da frase}
        self.comecou = False
        self.tracos, self.tarjas = {}, {}  # {página: os traços que separam os itens}; {página: as tarjas com o título da parte}

    def montar(self, sequencia):
        sequencia = [(sequencia[k][0], sequencia[k][1]) for k in range(len(sequencia)) if self._fica(sequencia, k)]
        usadas = 0  # até aqui a sequência já foi aproveitada numa figura do item
        for k, (linha, numero) in enumerate(sequencia):
            if k < usadas:
                continue
            if numero is not None:
                self._abrir(numero, linha)
            elif not linha.figura and _CODIGO_SOZINHO.match(linha.simples):
                self._fechar_item()  # o código que a banca imprimiu em cima de um texto novo
            elif not self.comecou:
                self.bloco.append(linha)
            elif self.item is not None and (achada := self._figura_embaixo_do_item(sequencia, k)):
                figura, usadas, tambem_do_texto = achada
                self.item["linhas"].append(figura)
                seguinte = sequencia[usadas][0] if usadas < len(sequencia) and sequencia[usadas][1] is None else None
                if tambem_do_texto or seguinte is None or seguinte.figura or not 10 <= seguinte.recuo <= 30 or self._comeca_outro_texto(sequencia, usadas):
                    self._fechar_item()  # senão, o item continua embaixo da figura
                if tambem_do_texto:
                    self.bloco.append(figura)
            elif self.item is not None and (ate := self._prometido_pelo_item(sequencia, k)):
                self.item["linhas"] += [l for l, _ in sequencia[k:ate]]
                usadas = ate
            elif linha.figura and self.item is not None and self._figura_do_comando(sequencia, k):
                self._fechar_item()
                self.bloco.append(linha)
            elif self.item is not None and self._sobra_do_item(sequencia, k):
                if not self._continua_sem_tropeco(linha) and (re.search(r"(?<!\()__[^_\s]{1,3}__", linha.texto) or not self._do_item(linha)):
                    self.fora_do_lugar.setdefault(self.item["numero"], self._montar_linhas([l for l in self.item["linhas"] if not l.figura])[0] + " […]")
                self.item["linhas"].append(linha)
            elif self.item is not None and self._comeca_outro_texto(sequencia, k):
                self._fechar_item()
                self.bloco.append(linha)
            else:
                self._receber(linha)
        self._fechar_item()

    def _prometido_pelo_item(self, sequencia, k):
        """"...apresentará o resultado a seguir.": o resultado, o código ou a equação impressos embaixo são do item, mesmo encostados na
        margem ou no meio da coluna. Vão até o traço que separa os itens ou até o próximo número. Devolve onde o item acaba."""
        linha, do_item = sequencia[k][0], self.item["linhas"]
        ultima = do_item[-1] if do_item else None
        if ultima is None or ultima.figura or not _PROMETE.search(re.sub(r"[*_]", "", " ".join(l.simples.strip() for l in do_item if not l.figura))):
            return None
        junto = (linha.pagina, linha.coluna) == (ultima.pagina, ultima.coluna) and -3 < linha.y0 - ultima.y1 < 45
        if not junto or linha.figura:
            return None
        reguas = [y for y, x0, x1 in self._tracos(linha.pagina) if y > ultima.y1 - 2 and x0 < linha.x1 and linha.x0 < x1]
        ate, n = min(reguas, default=1e9), k
        while n < len(sequencia) and sequencia[n][1] is None and (sequencia[n][0].pagina, sequencia[n][0].coluna) == (linha.pagina, linha.coluna) and sequencia[n][0].y1 < ate + 3:
            n += 1
        linhas = [l for l, _ in sequencia[k:n]]
        if not linhas or len(linhas) > 24 or any(_COMANDO_OU_TITULO.search(l.simples) for l in linhas if not l.figura):
            return None
        # Sem o traço, só se logo depois vem outro item: senão, pode ser o começo do texto seguinte.
        return n if ate < 1e9 and not (n < len(sequencia) and sequencia[n][1] is None and sequencia[n][0].y0 < ate) or n < len(sequencia) and sequencia[n][1] is not None else None

    def _figura_embaixo_do_item(self, sequencia, k):
        """"A figura a seguir mostra...": o desenho impresso depois do item é dele, e não do texto que vem depois. Vai inteiro,
        com as legendas, até o traço que separa os itens. Devolve (figura, onde continua, se o texto seguinte também a usa)."""
        do_item = self.item["linhas"]
        if not do_item or any(l.figura for l in do_item):
            return None
        ultima, enunciado = do_item[-1], re.sub(r"[*_]", "", " ".join(l.simples.strip() for l in do_item))
        citada = ilegiveis.CITA_FIGURA.search(enunciado) or _FIGURA_ABAIXO.search(enunciado)
        linha = sequencia[k][0]
        if not citada or not re.search(r"[.?!:;)”\"’]$", enunciado) or not linha.figura and self._do_item(linha):
            return None
        junto = (linha.pagina, linha.coluna) == (ultima.pagina, ultima.coluna)
        de = ultima.y1 if junto or linha.pagina == ultima.pagina and linha.coluna == -1 else min(linha.y0, 60) - 2
        reguas = [y for y, x0, x1 in self._tracos(linha.pagina) if y > de and x0 < linha.x1 and linha.x0 < x1]
        ate, do_texto, n = min(reguas, default=1e9), "", k
        while n < len(sequencia):
            l, numero = sequencia[n]
            alinhada = not l.figura and (l.recuo < 8 or l.coluna == ultima.coluna and l.recuo <= 30 and abs(l.recuo - do_item[-1].recuo) < 4 and len(re.findall(r"[a-zà-ÿ]{3,}", l.simples)) >= 3)
            do_corpo = not l.figura and abs(l.tamanho - self.corpo) <= 1.5 and len(l.simples.split()) > 3 and alinhada
            if numero is not None or l.pagina != linha.pagina or l.y0 > ate - 1 or l.y0 < de - 3 or do_corpo:
                break
            n += 1
        tem_traco = ate < 1e9 and (n == len(sequencia) or sequencia[n][0].pagina != linha.pagina or sequencia[n][0].y0 > ate - 1 or sequencia[n][0].y0 < de)
        if n == k:
            return None
        if not tem_traco:
            if not _FIGURA_ABAIXO.search(enunciado):
                return None  # sem o traço, só com "a seguir" ou "abaixo" se sabe que a figura é do item
            if n < len(sequencia) and sequencia[n][0].pagina == linha.pagina and sequencia[n][0].y0 > linha.y0:
                ate = sequencia[n][0].y0 - 1
        figuras = [l for l, _ in sequencia[k:n] if l.figura]
        ainda_do_item = True
        for l, numero in sequencia[n : n + 12]:
            if numero is not None:
                break
            ainda_do_item = ainda_do_item and not l.figura and l.recuo >= 10 and abs(l.recuo - do_item[-1].recuo) < 4
            if ainda_do_item:
                continue  # "...nesse quadro", ainda no item, embaixo da figura
            do_texto += " " + l.simples if not l.figura else ""
        cita_a_de_cima = not tem_traco and re.search(r"\b(?:figuras?|gr[áa]ficos?|tabelas?|esquemas?|diagramas?|circuitos?|imagem|imagens|mapas?|quadros?)\b(?! (?:abaixo|a seguir))", do_texto, re.I)
        if cita_a_de_cima and len(figuras) > 1:  # a primeira é do item; as outras, do texto
            n = next(m for m in range(k, n) if sequencia[m][0].figura) + 1
            ate, cita_a_de_cima = sequencia[n - 1][0].y1 + 1, None
        folha = self.documento[linha.pagina]
        meio = folha.rect.width / 2
        x0, x1 = {0: (0, meio + 4), 1: (meio - 4, folha.rect.width)}.get(linha.coluna, (0, folha.rect.width))
        area, desenhos = None, 0
        for l, _ in sequencia[k:n]:
            r = pymupdf.Rect(l.x0, l.y0, l.x1, l.y1)
            area = r if area is None else area | r
        for r in [d["rect"] for d in folha.get_drawings()] + [pymupdf.Rect(i["bbox"]) for i in folha.get_image_info()]:
            if r.x0 >= x0 and r.x1 <= x1 and r.y0 >= de - 1 and r.y1 <= min(ate - 1, folha.rect.height * 0.95) and r.height < 0.6 * folha.rect.height and r.width + r.height > 3:
                area, desenhos = area | r, desenhos + 1
        if not figuras and desenhos < 3 or area.height < 12:
            return None
        return pdf.Figura(linha.pagina, area.x0, area.y0, area.x1, area.y1, linha.coluna), n, bool(cita_a_de_cima)

    def _devolver_ao_item(self, bloco):
        """O item parou no meio da frase por causa de uma fórmula ("...é dada pela equação"), e o resto dele veio parar no texto
        seguinte: volta para ele o que está acima do traço que separa os itens ou, sem traço, até o fim da frase."""
        anterior = self.saida["questoes"][-1] if self.saida["questoes"] else None
        if not bloco or not anterior or anterior["tipo"] != "certo_errado":
            return bloco
        linhas = self.lugares[anterior["numero"]]
        ultima = next((l for l in reversed(linhas) if not l.figura), None)
        parou = ultima is not None and (_SEM_PONTO.search(ultima.simples) or not bloco[0].figura and re.match(r"[a-zà-ÿ]{2}", bloco[0].simples.strip()) and not re.search(r"[.?!]\W*$", ultima.simples))
        # A legenda de um desenho ("S", "tempo") depois do ponto final não é a frase pela metade.
        frase = next((l for l in reversed(linhas[1:]) if not l.figura and len(l.simples.split()) >= 3), None)
        if len(linhas) < 2 or not parou or frase is not None and frase is not ultima and re.search(r"[.?!]\W*$", frase.simples) or len(re.findall(r"[a-zà-ÿ]{3,}", anterior["enunciado"])) < 4:
            return bloco
        lugar, de = (ultima.pagina, ultima.coluna), ultima.y1
        if bloco[0].pagina != lugar[0] or bloco[0].coluna not in (lugar[1], -1) or bloco[0].y0 < ultima.y0 - 12:
            if bloco[0].figura or not re.match(r"[a-zà-ÿ]{2}", bloco[0].simples.strip()):
                return bloco  # noutra coluna, só o que continua a frase com minúscula
            lugar, de = (bloco[0].pagina, bloco[0].coluna), bloco[0].y1
        abaixo = [y for y, x0, x1 in self._tracos(lugar[0]) if y > de and x0 < bloco[0].x1 and bloco[0].x0 < x1]
        n = 0
        while n < len(bloco) and bloco[n].pagina == lugar[0] and bloco[n].coluna in (lugar[1], -1) and (not abaixo or bloco[n].y1 < min(abaixo) + 2):
            n += 1
        if not abaixo or n == len(bloco):
            n = next((k + 1 for k, l in enumerate(bloco[: min(n, 12)]) if not l.figura and re.search(r"[a-zà-ÿ0-9)][.?!]\W*$", l.simples)
                      and (k + 1 == len(bloco) or not bloco[k + 1].figura and re.match(r"\W*[A-ZÀ-Ý]", bloco[k + 1].simples))), 0)  # fmt: skip
            # Um programa partido no meio vai até o "END;", na linha de cima do comando.
            comando = next((k for k, l in enumerate(bloco[:16]) if k and not l.figura and _COMANDO_OU_TITULO.search(l.simples)), 0)
            if comando and sum(bool(re.search(r"[;{}]\s*$|\b(?:END|WHEN|THEN|BEGIN|SELECT|FROM|WHERE)\b", l.simples)) for l in bloco[:comando] if not l.figura) >= 0.5 * comando:
                n = comando
        do_item = bloco[:n]
        if not do_item or n > 14 or any(_COMANDO_OU_TITULO.search(l.simples) for l in do_item if not l.figura):
            return bloco
        self.fora_do_lugar.setdefault(anterior["numero"], anterior["enunciado"] + " […]")
        self.lugares[anterior["numero"]] = linhas = linhas + do_item
        anterior["enunciado"], anterior["imagens"] = self._montar_linhas(linhas[1:])
        return bloco[n:]

    def _sem_a_sobra(self, bloco, ficha=None):
        """Sem comando nem título, e com cara de pedaço ("superior a 3.000 m .", "4", "Nova York, 10 de novembro de 1975." depois de um
        item sem ponto final): não é um texto novo, é o resto do item anterior. Volta para ele, com a imagem de como está impresso."""
        anterior = self.saida["questoes"][-1] if self.saida["questoes"] else None
        juntas = " ".join(l.simples.strip() for l in bloco if not l.figura)
        if not anterior or anterior["tipo"] != "certo_errado" or not juntas or len(juntas) > 400 or _COMANDO_OU_TITULO.search(juntas) or _TEM_COMANDO.search(juntas):
            return bloco
        ultima = next((l for l in reversed(self.lugares[anterior["numero"]]) if not l.figura), None)
        limpo = re.sub(r"[“\"(\s]", "", juntas)
        acabou = re.search(r"[.?!:;”\"’)\]][*_\s]*$", ultima.simples) is not None
        pedaco = re.match(r"[^A-ZÀ-Ý]", limpo) and (re.search(r"[.?!]\W*$", juntas) or len(juntas) <= 40)
        if not (pedaco and (ultima.pagina == next(l for l in bloco if not l.figura).pagina or not acabou) or not acabou and re.search(r"[.?!]\W*$", juntas) and len(juntas) < 200):
            return bloco
        baixo = bloco[-1]
        if acabou and ficha is not None and (baixo.pagina, baixo.coluna) == (ficha.pagina, ficha.coluna) == (ultima.pagina, ultima.coluna) \
                and ficha.y0 - baixo.y1 < min(14, bloco[0].y0 - ultima.y1 + 2) and len(juntas) <= 40:  # fmt: skip
            self.pedacos = bloco  # o alto de uma matriz, na altura do número do item seguinte: é dele
            return []
        self.fora_do_lugar.setdefault(anterior["numero"], anterior["enunciado"] + ("" if acabou else " […]"))
        self.lugares[anterior["numero"]] = linhas = self.lugares[anterior["numero"]] + bloco
        anterior["enunciado"], anterior["imagens"] = self._montar_linhas(linhas[1:])
        return []

    def _com_a_figura_citada(self, bloco):
        """"Considerando a figura acima, julgue...", e nenhuma figura no texto: ou ela ficou no fim do item anterior, ou é um
        desenho feito de traços soltos, de que a leitura só aproveitou as legendas ("+ / v t i( ) R v")."""
        if not bloco or any(l.figura for l in bloco) or not _FALA_DE_FIGURA.search(re.sub(r"[*_]", "", " ".join(l.simples.strip() for l in bloco))):
            return bloco
        anterior = self.saida["questoes"][-1] if self.saida["questoes"] else None
        if anterior and anterior["tipo"] == "certo_errado" and anterior["imagens"] and (len(anterior["imagens"]) > 1 or not _FIGURA_ABAIXO.search(anterior["enunciado"])):
            linhas = self.lugares[anterior["numero"]]
            fim = len(linhas)
            while fim > 1 and (linhas[fim - 1].figura or not re.search(r"[.?!][)”\"’\s*_]*$", linhas[fim - 1].simples)):
                fim -= 1
            comeco = next((l for l in linhas[fim:] if l.figura), None)
            while fim < len(linhas) and comeco is not None and (linhas[fim].pagina, linhas[fim].coluna) != (comeco.pagina, comeco.coluna) and linhas[fim].recuo >= 10:
                fim += 1  # a equação embaixo da frase, na coluna de antes, continua no item
            levadas = linhas[fim:]
            figuras = [l for l in levadas if l.figura]
            if fim > 1 and figuras and all(l.figura or len(l.simples.split()) <= 7 for l in levadas):
                de_uma_vez = len(figuras) == 1 and all((l.pagina, l.coluna) == (figuras[0].pagina, figuras[0].coluna) for l in levadas)
                if de_uma_vez and len(levadas) > 1:  # com as legendas em volta
                    area = pymupdf.Rect(figuras[0].retangulo)
                    for l in levadas:
                        area |= pymupdf.Rect(l.x0, l.y0, l.x1, l.y1)
                    levadas = [pdf.Figura(figuras[0].pagina, area.x0, area.y0, area.x1, area.y1, figuras[0].coluna)]
                self.lugares[anterior["numero"]] = linhas[:fim]
                anterior["enunciado"], anterior["imagens"] = self._montar_linhas(linhas[1:fim])
                return levadas + bloco
        return self._desenhos_soltos(bloco, anterior if anterior and anterior["tipo"] == "certo_errado" else None)

    def _desenhos_soltos(self, bloco, anterior):
        def numerica(l):
            palavras = l.simples.split()
            return sum(bool(re.search(r"\d", p)) or len(p) <= 2 for p in palavras) > 0.7 * len(palavras)

        firmes = []  # as linhas de texto corrido; as outras são legendas do desenho, ou a tabela
        for l in bloco:
            antes = firmes[-1] if firmes else None
            fim_de_frase = antes is not None and (l.pagina, l.coluna) == (antes.pagina, antes.coluna) and 0 <= l.y0 - antes.y1 + 3 < 0.9 * (l.y1 - l.y0) and l.recuo < 8
            if abs(l.tamanho - self.corpo) <= 1.5 and (len(l.simples.split()) >= 5 and not numerica(l) or fim_de_frase):
                firmes.append(l)
        if not firmes:
            return bloco
        # As legendas do desenho às vezes entraram no item de cima, depois do ponto final dele ("...da impressão. reservatório A").
        item = self.lugares[anterior["numero"]] if anterior else []
        fim = len(item)
        while fim > 1 and (item[fim - 1].figura or not re.search(r"[.?!][)”\"’\s*_]*$", item[fim - 1].simples)):
            fim -= 1
        sobras = item[fim:] if fim > 1 or item and re.search(r"[.?!]\W*$", item[0].simples) else []
        sobras = [] if any(l.figura or len(l.simples.split()) > 7 for l in sobras) else sobras
        item = item[: len(item) - len(sobras)]
        vaos, antes = [], next((l for l in reversed(item) if not l.figura), None)  # (antes de que linha firme, página, coluna, de, até)
        for k, l in enumerate([*firmes, None]):
            if l is not None and antes is not None and (l.pagina, l.coluna) == (antes.pagina, antes.coluna):
                vaos.append((k, l.pagina, l.coluna, antes.y1, l.y0))
            else:
                if antes is not None and k:
                    vaos.append((k, antes.pagina, antes.coluna, antes.y1, self.documento[antes.pagina].rect.height * 0.94))
                if l is not None:
                    vaos.append((k, l.pagina, l.coluna, TOPO, l.y0))
            antes = l
        for k, pagina, coluna, de, ate in vaos:
            folha = self.documento[pagina]
            meio = folha.rect.width / 2
            x0, x1 = {0: (0, meio + 4), 1: (meio - 4, folha.rect.width)}.get(coluna, (0, folha.rect.width))
            limites = [y for y, a, b in self._tracos(pagina) if a < x1 - 20 and b > x0 + 20 and de - 2 < y < ate + 2]
            tentar = [(x0, x1, de, min(limites, default=ate + 1) - 1)]
            if k == 0:
                # Antes do texto: depois do último traço; ou o traço está entre a figura e o texto, e ela pode ocupar a largura toda.
                ocupado = [l.y1 for linhas in self.lugares.values() for l in linhas if l.pagina == pagina and not any(l is o for o in sobras)]
                tentar = [(x0, x1, max(limites, default=de - 1) + 1, ate)]
                for fim_dela in [ate] + ([max(limites) - 1] if limites and max(limites) not in self.tarjas[pagina] else []):
                    livre = max([TOPO] + [y + 1 for y in limites if y < fim_dela - 5] + [y for y in ocupado if y < fim_dela])
                    tentar += [(x0, x1, livre, fim_dela), (0, folha.rect.width, livre, fim_dela)]
            for x0, x1, de, ate in tentar:
                area, quantos = None, 0
                for r in self._desenhos(pagina) if ate - de >= 20 else ():
                    if r.x0 >= x0 and r.x1 <= x1 and r.y0 >= de - 1 and r.y1 <= ate + 1 and r.width + r.height > 3:
                        area, quantos = r if area is None else area | r, quantos + (5 if r.width > 25 and r.height > 15 else 1)
                if quantos >= 3 and area.height >= 15 and area.width >= 25:
                    break
            else:
                continue
            legendas = [l for l in [*bloco, *sobras] if not any(l is f for f in firmes) and l.pagina == pagina and l.x0 >= x0 and l.x1 <= x1 + 4 and l.y0 >= de - 2 and l.y1 <= ate + 2]
            for l in legendas:
                area |= pymupdf.Rect(l.x0, l.y0, l.x1, l.y1)
            figura = pdf.Figura(pagina, area.x0, area.y0, area.x1, area.y1, coluna)
            if any(l is o for l in sobras for o in legendas):
                anterior["enunciado"], anterior["imagens"] = self._montar_linhas([l for l in item[1:]])
                self.lugares[anterior["numero"]] = item
            resto = [l for l in bloco if not any(l is o for o in legendas)]
            onde = next((n for n, l in enumerate(resto) if k < len(firmes) and l is firmes[k]), len(resto))
            return resto[:onde] + [figura] + resto[onde:]
        return self._em_volta_das_legendas(bloco, firmes)

    def _em_volta_das_legendas(self, bloco, firmes):
        """Um desenho grande, que passa do meio da página: o recorte vai em volta das legendas soltas e dos traços que as tocam."""
        soltas = [l for l in bloco if not any(l is f for f in firmes)]
        pagina = next((l.pagina for l in soltas), None)
        soltas = [l for l in soltas if l.pagina == pagina]
        if len(soltas) < 2:
            return bloco
        area = pymupdf.Rect(soltas[0].x0, soltas[0].y0, soltas[0].x1, soltas[0].y1)
        for l in soltas:
            area |= pymupdf.Rect(l.x0, l.y0, l.x1, l.y1)
        folha, tracos = self.documento[pagina].rect, {round(y) for y, _, _ in self._tracos(pagina)}
        desenhos = [r for r in self._desenhos(pagina) if r.height < 0.6 * folha.height and r.width + r.height > 3 and round((r.y0 + r.y1) / 2) not in tracos]
        quantos = 0
        for _ in range(3):
            perto = [r for r in desenhos if (r + (-1, -1, 1, 1)).intersects(area + (-8, -8, 8, 8))]
            quantos = sum(5 if r.width > 25 and r.height > 15 else 1 for r in perto)
            for r in perto:
                area |= r
        textos = [l for l in firmes + [l for linhas in self.lugares.values() for l in linhas] if l.pagina == pagina and not l.figura]
        if quantos < 3 or area.width < 40 or area.height < 25 or any(area.contains(pymupdf.Point((l.x0 + l.x1) / 2, (l.y0 + l.y1) / 2)) for l in textos):
            return bloco
        onde = next(n for n, l in enumerate(bloco) if l is soltas[0])
        coluna = soltas[0].coluna if all(l.coluna == soltas[0].coluna for l in soltas) else -1
        dentro = lambda l: any(l is o for o in soltas)
        return [l for l in bloco[:onde] if not dentro(l)] + [pdf.Figura(pagina, area.x0, area.y0, area.x1, area.y1, coluna)] + [l for l in bloco[onde:] if not dentro(l)]

    def _desenhos(self, pagina):
        folha = self.documento[pagina]
        return [d["rect"] for d in folha.get_drawings()] + [pymupdf.Rect(i["bbox"]) for i in folha.get_image_info()]

    def _tracos(self, pagina):
        """Os traços da largura da coluna, que separam um grupo de itens do outro: [(y, x0, x1)]."""
        if self.documento is None:
            return []
        if pagina not in self.tracos:
            folha = self.documento[pagina]
            imagens = [pymupdf.Rect(i["bbox"]) for i in folha.get_image_info()]
            dentro = lambda r: any(i.y0 + 3 < (r.y0 + r.y1) / 2 < i.y1 - 3 and i.x0 < r.x1 and r.x0 < i.x1 for i in imagens)  # um eixo do gráfico
            self.tracos[pagina] = [((d["rect"].y0 + d["rect"].y1) / 2, d["rect"].x0, d["rect"].x1) for d in folha.get_drawings()
                                   if d["rect"].height < 2.5 and d["rect"].width >= 0.39 * folha.rect.width and not dentro(d["rect"])]  # fmt: skip
            # A caixa do rascunho, no pé da página, também acaba com tudo.
            # (No alto da página, só com a coluna dela.)
            largura, altura = folha.rect.width, folha.rect.height
            for w in folha.get_text("words"):
                if w[4].strip(" –-") == "RASCUNHO":
                    x0, x1 = (0, largura) if w[1] > altura * 0.6 else (largura / 2 - 9, largura) if w[0] > largura / 2 - 9 else (0, largura / 2) if w[2] < largura / 2 else (0, largura)
                    self.tracos[pagina].append((w[1] - 6, x0, x1))
            # A tarja "CONHECIMENTOS ESPECÍFICOS" separa como um traço.
            self.tarjas[pagina] = [w[3] + 4 for w in folha.get_text("words") if w[4] in ("CONHECIMENTOS", "OBJETIVA", "OBJETIVAS")]
            self.tracos[pagina] += [(y, 0, folha.rect.width) for y in self.tarjas[pagina]]
        return self.tracos[pagina]

    def _comeca_outro_texto(self, sequencia, k):
        """Depois do item, a primeira linha de um texto recuada como parágrafo ("     Durante a madrugada, Rogério..."):
        parece continuar o item, mas a linha de baixo volta para a margem, e o vão de cima é maior."""
        linha, ultima = sequencia[k][0], self.item["linhas"][-1] if self.item["linhas"] else None
        if linha.figura or not 10 <= linha.recuo <= 40 or ultima is None:
            return False
        ao_lado = lambda f: f.figura and f.x0 >= linha.x1 - 2  # um desenho da outra coluna não separa as duas linhas
        seguinte, numero = next((s for s in sequencia[k + 1 : k + 4] if not ao_lado(s[0])), (None, None))
        if seguinte is None or numero is not None or seguinte.figura or seguinte.pagina != linha.pagina or seguinte.coluna != linha.coluna or seguinte.recuo >= 8:
            return False
        if _e_numero_de_linha(seguinte, self.corpo) or not re.search(r"[.!?;:”\")\]]$", ultima.simples.strip() if not ultima.figura else "."):
            return False
        de_baixo = seguinte.y0 - linha.y1
        mesma_coluna = ultima.pagina == linha.pagina and ultima.coluna == linha.coluna
        folga = (0.6 if mesma_coluna else 1.1) * (linha.y1 - linha.y0)
        if not (0 < seguinte.y0 - linha.y0 and de_baixo < folga) or not re.match(r"[\W_]*[A-ZÀ-Ý0-9]", linha.simples):
            return False
        if not mesma_coluna:
            return True
        return linha.y0 - ultima.y1 > de_baixo + 2 or not ultima.figura and linha.y0 > ultima.y1 - 2 and abs(linha.recuo - ultima.recuo) >= 4

    @staticmethod
    def _fica(sequencia, k):
        """Saem o título numa fonte sem tradução e as sobras da página. A linha do próprio número fica: "42 x² + x – 6 = 0"."""
        linha, numero = sequencia[k]
        if numero is not None or linha.figura:
            return True
        antes, n = sequencia[k - 1] if k else (None, None)
        if n is not None and linha.pagina == antes.pagina and linha.y0 < antes.y1 - 1 and antes.y0 < linha.y1 - 1:
            return True
        if _so_sinais_sem_traducao(linha.simples) and 10 <= linha.recuo <= 30:
            return True  # uma fórmula do item: ela fica, para se ver que ali falta algo
        return not (embaralhada(linha.simples) or _SOBRA.match(linha.simples))

    def _figura_do_comando(self, sequencia, k):
        """A figura logo antes de um comando ("Considerando a figura acima, julgue...") é do comando, não do item.
        Uma figura pequena no meio da linha do item (um botão, um ícone) é do item."""
        figura = sequencia[k][0]
        ultima = next((l for l in reversed(self.item["linhas"]) if not l.figura), None)
        if ultima is not None and _mesma_altura(ultima, figura):
            return False
        for linha, numero in sequencia[k + 1 :]:
            if numero is not None:
                return False
            if not linha.figura and linha.x0 < figura.x0 and linha.recuo >= 10 and _mesma_altura(linha, figura):
                return False  # a figura termina a última linha do item ("...somente se [fórmula]")
            if linha.figura or _e_numero_de_linha(linha, self.corpo) or abs(linha.tamanho - self.corpo) > 1.5 \
                    or len(linha.simples.split()) <= 3 or _mesma_altura(linha, figura):  # fmt: skip
                continue  # outra figura, a legenda ("Figura 1"), a fonte em letra miúda, o resto da linha do ícone
            return linha.recuo < 8
        return False

    def _do_item(self, linha):
        """A linha continua o item: recuada como o texto do item, na letra do corpo."""
        if self._passou_do_traco(linha):
            return False
        ultima = next((l for l in reversed(self.item["linhas"]) if not l.figura), None)
        if linha.figura:
            citada = ultima is not None and _FALA_DE_FIGURA.search(re.sub(r"[*_]", "", " ".join(l.simples.strip() for l in self.item["linhas"] if not l.figura)))
            return bool(citada) or not self._noutro_lugar(ultima, linha)  # a figura do alto da outra coluna é do texto de lá
        if ultima is not None and re.search(r"(?:[a-zà-ÿ]{4}|\d\d)[.?!][*_\s]*$", ultima.simples) and re.match(r"[a-zà-ÿ]{2}", linha.simples.strip()):
            # A frase acabou, e longe dela (noutra página ou coluna, ou bem mais embaixo) começa a tabela do próximo texto ("saldo").
            if (ultima.pagina, ultima.coluna) != (linha.pagina, linha.coluna) or linha.y0 - ultima.y1 > 0.7 * (ultima.y1 - ultima.y0):
                return False
        if self._noutro_lugar(ultima, linha) and abs(linha.recuo - ultima.recuo) >= 4 <= ultima.recuo:
            return False  # a frase acabou, e na coluna ou na página de lá começa um parágrafo, com outro recuo
        if _e_numero_de_linha(linha, self.corpo):
            # O número da linha de um texto fica à esquerda dela. No meio da linha do item, é um índice ("x1").
            return ultima is not None and _mesma_altura(ultima, linha) and linha.x0 > ultima.x0 + 20
        numero = self.item["ficha"]
        if numero.pagina == linha.pagina and abs(linha.tamanho - self.corpo) <= 1.5:
            if ultima is None and linha.y0 < numero.y1 and numero.y0 < linha.y1 and linha.x0 >= numero.x0:
                return True  # a linha do número, mesmo recuada como parágrafo ("     Senhor Diretor,")
            if self.item["linhas"] and self.item["linhas"][-1].figura and ultima is not None and linha.coluna == numero.coluna:
                figura = self.item["linhas"][-1]  # o item continua embaixo da figura dele
                if 0 <= linha.y0 - figura.y1 < 2.5 * (linha.y1 - linha.y0) and abs(linha.recuo - ultima.recuo) < 4 and linha.recuo >= 10:
                    return True
            logo_abaixo = ultima is not None and linha.y0 > ultima.y0 and linha.y0 - ultima.y1 < 1.5 * (linha.y1 - linha.y0)
            if logo_abaixo and 10 <= linha.x0 - numero.x0 <= 30:
                return True  # a coluna dos itens começa depois da margem da página (um texto largo em cima)
            if logo_abaixo and linha.x0 - numero.x0 > 30 and self.item["linhas"][0].x0 - numero.x0 > 30 and not linha.simples.isupper():
                return True  # um trecho de carta ou ofício, com parágrafos
        if ultima is not None and ultima.pagina == linha.pagina and ultima.coluna == linha.coluna \
                and ultima.y0 < linha.y1 - 2 and linha.y0 < ultima.y1 - 2:  # fmt: skip
            return True  # o resto da mesma linha, depois de uma figura pequena (um botão, um ícone)
        if 10 <= linha.recuo <= 30 and linha.tamanho >= self.corpo * 0.75:  # uma fórmula em letra menor também
            return True
        if self._frase_pela_metade(ultima, linha):
            return True
        if abs(linha.tamanho - self.corpo) > 1.5:
            return False
        return linha.recuo > 30 and re.match(r"[,;.:)a-zà-ü]", linha.simples.strip()) is not None

    @staticmethod
    def _noutro_lugar(ultima, linha):
        """O item acabou com ponto, e a linha está noutra coluna ou noutra página."""
        return ultima is not None and (ultima.pagina, ultima.coluna) != (linha.pagina, linha.coluna) and re.search(r"[a-zà-ÿ0-9)”\"][.?!][*_”\"’)\s]*$", ultima.simples) is not None

    def _passou_do_traco(self, linha):
        """O item acabou com ponto, e entre ele e esta linha há o traço que separa os itens: daqui em diante é outro texto."""
        ultima, numero = next((l for l in reversed(self.item["linhas"]) if not l.figura), None), self.item["ficha"]
        if ultima is None or (ultima.pagina, ultima.coluna) != (linha.pagina, linha.coluna) or numero.pagina != linha.pagina or not re.search(r"[.?!][*_”\"’)\s]*$", ultima.simples):
            return False
        # (A tabela do item também tem traços, mas recuados como o texto dele.)
        return any(ultima.y1 - 3 < y < linha.y0 + 4 and x0 < numero.x0 + 4 and x1 > linha.x0 for y, x0, x1 in self._tracos(linha.pagina))

    def _frase_pela_metade(self, ultima, linha):
        """O item parou no meio da frase ("...a função de") e a linha a continua com minúscula: um texto novo nunca começa
        assim, mesmo encostado na margem."""
        if ultima is None or not _SEM_PONTO.search(ultima.simples) or ultima.tamanho < self.corpo - 1.5:
            return False
        if (linha.pagina, linha.coluna) == (ultima.pagina, ultima.coluna) and not -2 < linha.y0 - ultima.y1 < 6 * (linha.y1 - linha.y0):
            return False
        return re.match(r"[a-zà-ü]{2}|[aeoéà]\s+[a-zà-ü]|[,;)]", linha.simples.strip()) is not None

    def _sobra_do_item(self, sequencia, k):
        """O item parou no meio da frase ("...segue uma distribuição assintótica") e daqui até o próximo número só há poucas
        linhas, sem comando nem título: são o resto dele, mesmo fora do lugar por causa de uma fórmula ou da outra coluna."""
        linha = sequencia[k][0]
        do_item = [l for l in self.item["linhas"] if not l.figura]
        if linha.figura or not do_item or not _SEM_PONTO.search(do_item[-1].simples) or not any(re.search(r"[a-zà-ÿ]{3}", l.simples) for l in do_item):
            return False
        resto = []
        for seguinte, numero in sequencia[k:]:
            if numero is not None:
                break
            resto.append(seguinte)
            if len(resto) > 9:
                return False
        else:
            return False  # o último item da prova: o que vem depois é o fim do caderno
        letras = [l for l in resto if not l.figura]
        juntas = " ".join(l.simples.strip() for l in letras)
        if _COMANDO_OU_TITULO.search(juntas) or any(l.simples.isupper() and len(l.simples) > 12 for l in letras) or any(_e_numero_de_linha(l, self.corpo) and l.x0 < do_item[-1].x0 - 8 for l in letras):
            return False
        return re.search(r"[a-zà-ÿ]{3}", juntas) is not None and re.search(r"[.?!:;”\"’)\]][*_\s]*(?:\d{1,3}\s*)?$", juntas) is not None

    def _continua_sem_tropeco(self, linha):
        """A linha continua mesmo a frase, sem um pedaço de fórmula, um índice ou a fonte de um texto no meio."""
        ultima = next(l for l in reversed(self.item["linhas"]) if not l.figura)
        if re.search(r"__[^_\s]{1,3}__|Internet|\badaptações\b|^\W*\S{1,2}\W*$|\s,|[=∑√π]", linha.texto) or (ultima.pagina, ultima.coluna) == (linha.pagina, linha.coluna) and linha.y0 < ultima.y0:
            return False
        return abs(linha.tamanho - ultima.tamanho) < 1 and re.match(r"[“\"‘'(\[—–-]*\s?[^\W_]", linha.simples.strip()) is not None

    def _receber(self, linha):
        if self.item is not None and self._do_item(linha):
            self.item["linhas"].append(linha)
            return
        if self.item is not None and not linha.figura and _e_numero_de_linha(linha, self.corpo) and linha.simples.strip() == "1":
            # Começo de um texto numerado logo depois do item: a última linha do item, na mesma altura, é dele.
            ultima = self.item["linhas"][-1] if self.item["linhas"] else None
            if ultima is not None and not ultima.figura and ultima.y0 < linha.y1 and linha.y0 < ultima.y1:
                self.bloco.append(self.item["linhas"].pop())
        self._fechar_item()
        self.bloco.append(linha)

    def _abrir(self, numero, ficha):
        if not self.comecou:
            self.comecou = True
            # Antes do primeiro item: a capa (instruções) e o primeiro texto. Fica só o que vem depois da capa.
            capa = max((k for k, l in enumerate(self.bloco) if not l.figura and _CAPA.search(l.simples)), default=None)
            ultima = max((k for k, l in enumerate(self.bloco) if not l.figura and _FIM_DA_CAPA.search(l.simples)), default=None)
            if ultima is not None and ultima >= (capa or 0):
                self.bloco = self.bloco[ultima + 1 :]
            elif capa is not None:
                fim = capa
                while fim + 1 < len(self.bloco) and not self.bloco[fim + 1].figura and self._ainda_capa(self.bloco[fim], self.bloco[fim + 1]):
                    fim += 1
                self.bloco = [l for l in self.bloco[fim + 1 :] if l.figura or l.simples.strip() not in ("•", "▪")]
        self._fechar_item()
        self.pedacos = []
        self._novo_texto(ficha)
        self.item = {"numero": numero, "ficha": ficha, "linhas": [], "texto": self.texto, "pedacos": self.pedacos}

    @staticmethod
    def _ainda_capa(linha, seguinte):
        """As instruções da capa vão na largura toda, ou em linhas coladas umas nas outras."""
        if seguinte.coluna == -1 or seguinte.simples.strip() in ("•", "▪", "-", "–"):
            return True
        altura = linha.y1 - linha.y0
        return (seguinte.pagina == linha.pagina and seguinte.y0 - linha.y1 < max(4, 0.8 * altura) and seguinte.coluna == linha.coluna
                and abs(seguinte.tamanho - linha.tamanho) < 0.5 and abs(seguinte.x0 - linha.x0) < 25)  # fmt: skip

    def _fechar_item(self):
        if self.item is None:
            return
        self.lugares[self.item["numero"]] = [self.item["ficha"], *self.item["linhas"], *self.item["pedacos"]]
        enunciado, imagens = self._montar_linhas(self.item["linhas"])
        if self.item["pedacos"]:
            self.fora_do_lugar.setdefault(self.item["numero"], enunciado)
        enunciado = _JUSTIFICATIVA.split(enunciado)[0].strip()  # caderno com a justificativa da banca embaixo do item
        enunciado = _TITULO_NO_FIM.sub("", re.sub(r"^<*\d{2}[A-Z][A-Z0-9_\\]{4,}[^<>a-z]{0,60}>>\s*", "", enunciado))  # o fim de um código interno partido em duas linhas
        texto = self.item["texto"]
        comando = self.saida["textos"][texto][0][-300:] if texto else ""
        self.saida["questoes"].append({
            "numero": self.item["numero"], "tipo": "certo_errado", "enunciado": enunciado, "imagens": imagens,
            "alternativas": [], "imagens_alternativas": {}, "texto": texto, "secao": "",
            "grupo": f"texto {texto}" if texto else "", "pista": comando,  # para a matéria: o comando diz o assunto
        })  # fmt: skip
        self.item = None

    def _poema_em_duas_colunas(self, bloco):
        """O poema impresso em duas colunas dentro da coluna da folha: cada uma tem os seus números de linha (1, 4, 7... e, ao lado,
        22, 25, 28...). Primeiro os versos da esquerda, depois os da direita."""
        numeros = defaultdict(list)
        for l in bloco:
            if not l.figura and l.simples.strip().isdecimal() and _e_numero_de_linha(l, self.corpo):
                numeros[l.pagina, l.coluna, round(l.x0 / 4)].append(l)
        colunas = sorted((c for c in numeros.items() if len(c[1]) >= 3), key=lambda c: c[1][0].x0)
        for (chave, esquerda), (outra, direita) in zip(colunas, colunas[1:]):
            meio = direita[0].x0
            lado_a_lado = chave[:2] == outra[:2] and meio - esquerda[0].x0 > 60 and direita[0].y0 < esquerda[-1].y0 and esquerda[0].y0 < direita[-1].y0
            if not lado_a_lado or int(direita[0].simples) <= int(esquerda[-1].simples):
                continue
            de, ate = min(esquerda[0].y0, direita[0].y0) - 20, max(esquerda[-1].y1, direita[-1].y1) + 40
            la = [l for l in bloco if not l.figura and (l.pagina, l.coluna) == chave[:2] and l.x0 >= meio - 1 and de < l.y0 < ate and l is not direita[0]]
            versos = [l for l in la if not _e_numero_de_linha(l, self.corpo)]
            ca = [l for l in bloco if not l.figura and (l.pagina, l.coluna) == chave[:2] and l.x1 <= meio and de < l.y0 < ate]
            if len(versos) < 4 or not ca:
                continue
            fica = [l for l in bloco if not any(l is v for v in versos)]
            onde = next(k for k, l in enumerate(fica) if l is ca[-1]) + 1
            margem = min(l.recuo for l in ca if not _e_numero_de_linha(l, self.corpo))
            direita_x = min(l.x0 for l in versos)
            anda, desce = min(l.x0 for l in ca if not _e_numero_de_linha(l, self.corpo)) - direita_x, max(l.y1 for l in ca) - min(l.y0 for l in versos) + 2
            versos = [replace(l, recuo=margem + l.x0 - direita_x, x0=l.x0 + anda, x1=l.x1 + anda, y0=l.y0 + desce, y1=l.y1 + desce) for l in versos]
            return fica[:onde] + versos + fica[onde:]
        return bloco

    def _novo_texto(self, ficha=None):
        """O que ficou fora dos itens vira o texto associado dos próximos."""
        self.bloco = self._poema_em_duas_colunas(self.bloco)
        bloco = [l for l in self.bloco if l.figura or (not _e_numero_de_linha(l, self.corpo) and l.tamanho < self.corpo * 1.3)]
        bloco = self._sem_a_sobra(self._com_a_figura_citada(self._devolver_ao_item(bloco)), ficha)
        self.bloco = []
        if not bloco:
            return
        normais = [l for l in bloco if not l.figura and abs(l.tamanho - self.corpo) <= 1.5]
        if not normais and self.saida["questoes"]:
            # Só legenda ou figura (fonte de uma figura do item anterior): fica com o item anterior.
            anterior = self.saida["questoes"][-1]
            texto, imagens = self._montar_linhas(bloco)
            anterior["enunciado"] = (anterior["enunciado"] + "\n" + texto).strip()
            anterior["imagens"] += imagens
            return
        # O comando: as últimas linhas na margem, na letra do corpo.
        k = len(bloco)
        while k > 0 and not bloco[k - 1].figura and bloco[k - 1].recuo < 8 and abs(bloco[k - 1].tamanho - self.corpo) <= 1.5:
            k -= 1
        apoio, comando = bloco[:k], bloco[k:]
        seguido = _mesmo_paragrafo(apoio, comando)  # só a primeira linha do parágrafo tem recuo: o resto dele parece comando
        if seguido or not apoio and _traz_o_proprio_caso(comando):
            self.base = bloco
        elif apoio:
            self.base = apoio
        elif comando and self.base and _se_refere_ao_texto(comando):
            apoio = self.base  # "Ainda com relação ao texto, julgue...": o último texto de apoio vale de novo
        partes, imagens = [], []
        for pedaco in (apoio, comando):
            if pedaco:
                texto, figuras = ilegiveis.texto_como_impresso(self.documento, pedaco, *self._montar_linhas(pedaco), self.recortar)
                texto = re.sub(r"\[figura (\d+)\]", lambda m, ja=len(imagens): f"[figura {int(m[1]) + ja}]", texto)
                partes.append(texto)
                imagens += figuras
        partes = [p.strip() for p in partes if p.strip()]
        conteudo = ("\n\n" if not seguido else "\n" if partes[0].endswith("]") else " ").join(partes)
        if _DISCURSIVA.search(conteudo) and "\n\n" in conteudo:
            conteudo = conteudo.rsplit("\n\n", 1)[1]  # fica só o comando dos itens
            imagens = [] if "[figura" not in conteudo else imagens
        if not conteudo and not imagens:
            return
        chave = str(len(self.saida["textos"]) + 1)
        self.saida["textos"][chave] = (conteudo, imagens)
        self.texto = chave

    def _montar_linhas(self, linhas):
        blocos, juntas, imagens = [], [], []
        for item in linhas:
            if item.figura:
                if juntas:
                    blocos.append(pdf.juntar_linhas(juntas))
                    juntas = []
                if self.recortar:
                    imagens.append(self.recortar(self.documento, item))
                    blocos.append(f"[figura {len(imagens)}]")
            elif not _e_numero_de_linha(item, self.corpo):
                juntas.append(item)
        if juntas:
            blocos.append(pdf.juntar_linhas(juntas))
        return "\n".join(b for b in blocos if b.strip()).strip(), imagens


# Preparar as provas lidas

_ORGAO_POR_SIGLA = {
    "DPF": "Departamento de Polícia Federal", "PF": "Polícia Federal", "DPRF": "Polícia Rodoviária Federal",
    "PRF": "Polícia Rodoviária Federal", "ABIN": "Agência Brasileira de Inteligência", "TCU": "Tribunal de Contas da União",
    "STF": "Supremo Tribunal Federal", "STJ": "Superior Tribunal de Justiça", "STM": "Superior Tribunal Militar",
    "MPU": "Ministério Público da União", "TJDFT": "Tribunal de Justiça do Distrito Federal e dos Territórios",
    "INSS": "Instituto Nacional do Seguro Social", "BACEN": "Banco Central do Brasil", "CAIXA": "Caixa Econômica Federal",
    "BB": "Banco do Brasil", "AGU": "Advocacia-Geral da União", "DPU": "Defensoria Pública da União",
    "SERPRO": "Serviço Federal de Processamento de Dados", "IBAMA": "Instituto Brasileiro do Meio Ambiente e dos Recursos Naturais Renováveis",
    "ANATEL": "Agência Nacional de Telecomunicações", "ANAC": "Agência Nacional de Aviação Civil", "CNJ": "Conselho Nacional de Justiça",
}  # fmt: skip


def orgao(concurso, gabarito, sigla):
    """(nome do órgão com a sigla, sigla). Vem do alto do gabarito; sem ele, da sigla do alto das páginas
    ou do nome da pasta do concurso ("MPU2010" -> MPU)."""
    if concurso["slug"] in ORGAOS:
        certo = ORGAOS[concurso["slug"]]
        return certo, certo.rsplit(" - ", 1)[1] if " - " in certo else ""
    sigla = (re.match(r"[A-ZÀ-Ý][A-ZÀ-Ý0-9]{1,14}", sigla or "") or [""])[0]
    nomes = gabarito.get("orgaos") or []
    for nome, s in nomes:
        if sigla and s.upper() == sigla:
            return f"{_titulo(nome)} - {s}", s
    if nomes:
        nome, s = nomes[0]
        return (f"{_titulo(nome)} - {s or sigla}" if (s or sigla) else _titulo(nome)), (s or sigla)
    sigla = sigla or (re.match(r"[A-Za-z]+", concurso["slug"]) or [""])[0].upper()
    if sigla in _ORGAO_POR_SIGLA:
        return f"{_ORGAO_POR_SIGLA[sigla]} - {sigla}", sigla
    return sigla or concurso["slug"], sigla


_PEQUENAS = {"de", "da", "do", "das", "dos", "e", "em", "na", "no", "nas", "nos", "a", "o", "para"}


def _titulo(texto):
    """"TRIBUNAL DE CONTAS DA UNIÃO" -> "Tribunal de Contas da União"."""
    palavras = texto.casefold().split()
    return " ".join(p if (k and p in _PEQUENAS) else p[:1].upper() + p[1:] for k, p in enumerate(palavras))


def preparar_uma(pasta_banca, concurso, linha):
    """Lê uma prova e grava lidas/<concurso>/<arquivo>.json (figuras em lidas/imagens)."""
    with pymupdf.open(pasta_banca / linha["gabarito"]["arquivo"]) as documento:
        gabarito = ler_gabarito(documento)
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    caminho = pasta_banca / linha["prova"]["arquivo"]
    respostas = gabarito["respostas"] if gabarito["definitivo"] and gabarito["respostas"] else None
    recortar = lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura))  # noqa: E731
    if gabarito.get("tipo") == "multipla":
        lida = ler_multipla(caminho, recortar=recortar, numeros=list(respostas or {}))
    else:
        lida = ler_prova(caminho, list(respostas or {}), recortar=recortar)
    for q in lida["questoes"]:
        q["enunciado"] = sem_quebras_no_meio(sem_codigo_interno(q["enunciado"]))
        q["alternativas"] = [sem_quebras_no_meio(sem_codigo_interno(a)) for a in q.get("alternativas") or []]
    lida["textos"] = {k: (sem_codigo_interno(c), i) for k, (c, i) in lida["textos"].items()}
    nome_do_orgao, sigla = orgao(concurso, gabarito, lida["sigla"])
    cargo = _limpar_cargo(_consertar(linha["cargo"]))
    cargo = cargo if cargo and not re.fullmatch(r"\d+", cargo) else ""
    cargo = cargo or _titulo(gabarito["cargo"])
    with pymupdf.open(caminho) as documento:
        cargo = arrumar_cargo(melhor_cargo(cargo, cargo_impresso(documento)), _titulo(gabarito["cargo"])) or cargo_do_concurso(concurso["slug"], caminho.stem)
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{linha['prova']['arquivo']}", "arquivo": linha["prova"]["arquivo"],
        "slug": concurso["slug"], "concurso": nome_do_orgao, "sigla": sigla, "cargo_pagina": cargo,
        "orgao_pdf": "", "cargo_pdf": "", "com_texto": lida["com_texto"], "ano": concurso["ano"],
        "codigo": None, "tipo_da_prova": "1",
        "gabarito": {"tipo": "definitivo", "respostas": {str(n): r for n, r in respostas.items()}} if respostas else None,
        "questoes": lida["questoes"],
        "textos": {str(k): {"conteudo": c, "imagens": i} for k, (c, i) in lida["textos"].items()},
    }  # fmt: skip
    destino = fgv._destino_da_lida(pasta_banca, linha["prova"]["arquivo"])
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(".parcial")
    parcial.write_text(json.dumps(saida, ensure_ascii=False), encoding="utf8")
    parcial.replace(destino)
    achados = {str(q["numero"]) for q in lida["questoes"]}
    return {"questoes": len(lida["questoes"]), "com_gabarito": bool(respostas), "com_texto": lida["com_texto"],
            "no_gabarito": len(respostas or {}), "casaram": len(achados & set(saida["gabarito"]["respostas"]) if respostas else set())}  # fmt: skip


_QUESTAO = re.compile(r"^[\W_]*quest[ãa]o\s+0*(\d{1,3})[\W_]*$", re.I)  # o risco ao lado do título vem como "_____"
_TEXTO_PARA = re.compile(
    r"^\W*(?:(?:figuras?|gr[áa]ficos?|tabelas?)\s+e\s+)?textos?(?:\s+(?P<nome>(?:[IVX]+|\d+)(?:\s*(?:,|e)\s*(?:[IVX]+|\d+))*))?\s*[–—-]?\s*(?:para|referentes?\s+[àa]s?)\s+(?:l?as\s+|a\s+)?(?:quest|cuesti)\S*\s*(?P<quais>.*)$"
    r"|^\W*(?:this|the\s+following)\s+texts?\s+refers?\s+to\s+(?:the\s+)?questions?\s+(?:from\s+)?(?P<which>.*)$", re.I)  # fmt: skip
_TITULO_DO_TEXTO = re.compile(r"^\W*texto\s+(?=\w*\d)[A-Z\d]{4,}(?:\s*[–—-]\s*[IVX]+)?\W*$", re.I)  # "Texto CG1A1AAA", "Texto 1A2-II"
_ALTERNATIVA_SOLTA = re.compile(r"^\s*(\*\*|__)?([A-E])(\*\*|__)?(?:\s+(.*))?$")


def ler_multipla(caminho, recortar=None, numeros=()):
    """Caderno de múltipla escolha da época (procuradorias, Ministério Público, Instituto Rio Branco):
    "QUESTÃO 1" e alternativas "A texto" a "E texto". Lido pelo leitor comum (o da FGV), depois de
    pôr as linhas no formato que ele espera. Mesmo formato de saída de `ler_prova`."""
    with pymupdf.open(caminho) as documento:
        leitura = pdf.ler(documento)
        sigla = _sigla(leitura.repetidas)
        # As letras das alternativas vêm numa fonte só delas: onde estão, é começo de alternativa (e o
        # "A respeito de..." do enunciado, na fonte do texto, não é).
        lugares, letras = None, []
        for fichas in _fichas(documento, _corpo(list(leitura.itens))).values():
            letras = [f for f in fichas if f[5] in ("A", "B", "C", "D", "E")]
            if len(letras) >= 10 and len(letras) >= 0.9 * len(fichas):
                lugares = [(f[0], f[2], f[3]) for f in letras]
                # A letra da coluna da direita acaba antes do meio da página quando o texto dela é recuado: parecia da
                # esquerda. A direita começa onde há um "A" (de "A 1.  B 2.  C 3." numa linha só, passa do meio só o fim).
                da_direita = {}
                for f in letras:
                    if f[5] == "A" and f[3] > documento[f[0]].rect.width * 0.42:
                        da_direita[f[0]] = min(f[3], da_direita.get(f[0], f[3]))
                letras = [(f[0], 1 if f[3] >= da_direita.get(f[0], documento[f[0]].rect.width * 0.47) - 2 else 0, *f[2:]) for f in letras]
                break

        def ajustar(itens, corpo, leitura):
            if lugares is not None:  # as linhas que o PDF juntou por cima do vão entre as colunas se separam
                itens = _partir_as_coladas(documento, list(itens), dict.fromkeys(letras))
            return _ajustar_multipla(_colunas_desiguais(list(itens)), corpo, leitura, lugares, numeros)

        lida = fgv.ler_prova(caminho, recortar=recortar, ajustar=ajustar)
        if recortar:
            _multiplas_como_impressas(documento, lida["questoes"], numeros, recortar)
    for q in lida["questoes"]:
        q["tipo"] = "multipla"
    return {"questoes": lida["questoes"], "textos": lida["textos"], "com_texto": lida["com_texto"], "sigla": sigla}


def _multiplas_como_impressas(documento, questoes, numeros, recortar):
    """A questão que faltou, ou que saiu sem alguma alternativa (elas são figuras, ou têm sinais ilegíveis), leva a
    imagem de como está impressa."""
    lidas = {q["numero"]: q for q in questoes}
    quantas = Counter(len(q["alternativas"]) for q in questoes).most_common(1)[0][0] if questoes else 0
    if quantas not in (4, 5) or len(questoes) < 5:
        return
    prova = None
    for n in sorted({int(k) for k in numeros}):
        q = lidas.get(n)
        if q and len(q["alternativas"]) == quantas and all(a.strip() or q["imagens_alternativas"].get(LETRAS[k]) for k, a in enumerate(q["alternativas"])) \
                and not bancas._ILEGIVEL.search(q["enunciado"] + "".join(q["alternativas"])) and q["enunciado"].strip() \
                and not formulas.desmontada(q["enunciado"], *q["alternativas"]):  # fmt: skip
            continue
        prova = prova or ilegiveis.Prova(documento, "cebraspe")
        areas = prova.regioes(n)
        while len(areas) > 1 and set(prova.letras(areas[:-1])) >= set(LETRAS[:quantas]) and not re.match(r"[a-zà-ü,;.)]", prova.comeco(areas[-1])):
            areas = areas[:-1]  # o título da parte seguinte da prova, ou o texto da questão seguinte, no alto da outra coluna
        if not areas or not set(prova.letras(areas)) >= set(LETRAS[:quantas]) or prova.tem_outra(n, areas):
            continue  # um recorte sem todas as alternativas, ou com um pedaço de outra questão, não serve
        if q is None:
            vizinhas = [lidas[k] for k in (n - 1, n + 1) if k in lidas]
            iguais = len(vizinhas) == 2 and vizinhas[0].get("texto") == vizinhas[1].get("texto")
            q = {**(vizinhas[0] if vizinhas else questoes[0]), "numero": n, "enunciado": "", "alternativas": []}
            q["texto"] = vizinhas[0].get("texto") if iguais else None
            questoes.append(q)
        limpas = q["alternativas"] if len(q["alternativas"]) == quantas else [""] * quantas
        imagens = [recortar(documento, pdf.Figura(pagina, a.x0 + 2, a.y0 + 2, a.x1 - 2, a.y1 - 2, 0)) for pagina, a in areas]
        q["enunciado"], q["alternativas"] = ilegiveis.com_a_imagem(q["enunciado"] if q["alternativas"] else "", limpas, len(imagens))
        q["imagens"], q["imagens_alternativas"], q["recorte"] = imagens, {}, True
    questoes.sort(key=lambda q: q["numero"])


def _colunas_desiguais(itens):
    """Na página em que a coluna da esquerda é mais larga, as linhas dela passam do meio e parecem ocupar a página
    toda, o que bagunça a ordem das questões. A da direita começa onde ficam os títulos "QUESTÃO n" de lá."""
    margens = {}
    for i in itens:
        if not i.figura and i.coluna == 1 and _QUESTAO.match(i.simples):
            margens[i.pagina] = min(margens.get(i.pagina, i.x0), i.x0)
    mudou = set()
    for k, i in enumerate(itens):
        if not i.figura and i.coluna == -1 and i.pagina in margens and i.x1 < margens[i.pagina] - 2:
            itens[k] = replace(i, coluna=0)
            mudou.add(i.pagina)
    for pagina in mudou:
        itens = _na_ordem_das_colunas(itens, pagina)
    return _titulos_em_ordem(itens)


def _titulos_em_ordem(itens):
    """A questão 33 lida depois da 34: a página tem duas faixas (uma questão com figura larga embaixo), ou uma linha
    comprida que não abre faixa nenhuma. Vale a ordem que deixa os números em sequência."""
    def titulos(lista, pagina):
        return [(int(_QUESTAO.match(i.simples)[1]), i.y0) for i in lista if i.pagina == pagina and not i.figura and _QUESTAO.match(i.simples)]

    for pagina in sorted({i.pagina for i in itens}):
        da_pagina = titulos(itens, pagina)
        numeros = [n for n, _ in da_pagina]
        if numeros == sorted(numeros):
            continue
        tentativas = [_na_ordem_das_colunas(itens, pagina, [y - 0.5]) for _, y in sorted(da_pagina, key=lambda t: t[1])]
        tentativas.append(_na_ordem_das_colunas(itens, pagina, faixas=False))
        itens = next((t for t in tentativas if [n for n, _ in titulos(t, pagina)] == sorted(numeros)), itens)
    return itens


def _rotulos_embaralhados(itens, numeros):
    """Nos cadernos em que até o "QUESTÃO 1" vem na fonte quebrada ("nrVpq�f�6"): {índice da linha:
    número}. As linhas curtas com o mesmo começo são os rótulos; o fim de cada uma é o número, decifrado
    pelo gabarito como os números dos itens."""
    limpas = [(k, i.simples.strip(" _")) for k, i in enumerate(itens) if not i.figura]  # o risco ao lado do título vem como "_____"
    curtas = [(k, t) for k, t in limpas if 7 <= len(t) <= 16 and " " not in t]
    comecos = Counter(t[:6] for _, t in curtas)
    if not comecos or not numeros:
        return {}
    comeco, vezes = comecos.most_common(1)[0]
    if vezes < 5:
        return {}
    rotulos = [(k, t) for k, t in curtas if t.startswith(comeco)]
    prefixo = os.path.commonprefix([t for _, t in rotulos])
    while prefixo and any(len(t) - len(prefixo) > 3 for _, t in rotulos):
        prefixo = prefixo[:-1]
    while prefixo and any(t == prefixo for _, t in rotulos):
        prefixo = prefixo[:-1]
    achados = decifrar([t[len(prefixo):] for _, t in rotulos], sorted(numeros))
    return {rotulos[j][0]: n for j, n in achados.items()}


def _ate_quem_o_cita(itens, k, nome, quais):
    """"Texto II – para as questões 3 e 4", e a 5, logo depois, também pergunta do "texto II": o texto vale até ela."""
    ditas = [int(n) for n in re.findall(r"\d+", quais)]
    if not nome or not ditas or re.search(r"\W", nome):
        return quais
    ultima, numero = max(ditas), None
    for item in itens[k + 1 :]:
        if item.figura:
            continue
        if _TEXTO_PARA.match(item.simples) and numero is not None and numero > ultima:
            break
        achado = _QUESTAO.match(item.simples)
        if achado:
            if numero is not None and numero > ultima:
                break  # a questão de depois não o citou
            numero = int(achado[1])
        elif numero == ultima + 1 and re.search(rf"\btexto\s+{nome}\b", item.simples):
            ultima = numero
    return quais if ultima == max(ditas) else f"{min(ditas)} a {ultima}"


def _ajustar_multipla(itens, corpo, leitura, lugares=None, numeros=()):
    """"QUESTÃO 1" vira o número em negrito; "A texto" vira "(A) texto", na ordem, depois de cada número.
    A letra sozinha na linha leva o texto que está na mesma altura, à direita. A capa e os números das
    linhas dos textos saem; "Texto para as questões 4 e 5" liga o texto a essas questões."""
    if not any(not i.figura and _QUESTAO.match(i.simples) for i in itens):
        rotulos = _rotulos_embaralhados(itens, numeros)
        itens = [fgv._Resto(i, f"QUESTÃO {rotulos[k]}") if k in rotulos else i for k, i in enumerate(itens)]
    itens = [i for i in itens if i.figura or not (embaralhada(i.simples) or _SOBRA.match(i.simples) or _e_numero_de_linha(i, corpo))]
    primeira = next((k for k, i in enumerate(itens) if not i.figura and _QUESTAO.match(i.simples)), None)
    if primeira is None:
        return fgv.Itens()
    numero = int(_QUESTAO.match(itens[primeira].simples)[1])
    texto_antes = next((k for k, i in enumerate(itens[:primeira]) if not i.figura and (_TEXTO_PARA.match(i.simples) or _TITULO_DO_TEXTO.match(i.simples))), None)
    itens = itens[primeira if texto_antes is None else texto_antes:]  # o texto da questão 1 vem antes dela
    saida = fgv.Itens()
    saida.primeiro = numero
    esperada, usadas = None, set()
    for k, item in enumerate(itens):
        if k in usadas:
            continue
        if item.figura:
            saida.append(item)
            continue
        rotulo = _TEXTO_PARA.match(item.simples)
        if rotulo and item.recuo <= 4:
            # "Texto para as questões 4 e 5": o leitor comum abre o texto e o liga às questões que ele diz.
            quais = re.sub(r"\s+(?:through|to|and)\s+", " a ", (rotulo["quais"] or rotulo["which"] or "").strip().rstrip(".:"))
            novo = fgv._Resto(item, f"ATENÇÃO: texto para as questões {_ate_quem_o_cita(itens, k, rotulo['nome'], quais)}.")
            novo.negrito = novo.abre_texto = True
            saida.append(novo)
            esperada = None
            continue
        numero = _QUESTAO.match(item.simples)
        logo_depois = bool(saida) and getattr(saida[-1], "negrito", False) and re.fullmatch(r"\*\*\d+\.\*\*", getattr(saida[-1], "texto", ""))
        if numero:
            esperada = 0
            novo = fgv._Resto(item, f"**{numero[1]}.**")
            novo.negrito = True
            saida.append(novo)
            continue
        letra = _ALTERNATIVA_SOLTA.match(item.texto.strip())
        if letra and lugares is not None:
            # Fora da fonte das alternativas é texto ("A respeito de..."). Na fonte delas, vale mesmo longe da margem:
            # "A 1.  B 2.  C 3." numa linha só, ou a margem puxada para a esquerda pelo rótulo de uma figura.
            folga = 8 if item.simples[:1].isspace() else 3  # a linha que começa com um espaço começa antes da letra
            if not any(p == item.pagina and abs(y - item.y0) < 3 and -3 < x - item.x0 < folga for p, y, x in lugares):
                letra = None
        elif item.recuo > 4:
            letra = None
        if letra and lugares is None and logo_depois and letra[4]:
            letra = None  # sem saber a fonte: a primeira linha depois do número é o enunciado
        if letra and esperada is not None and esperada < 5 and "ABCDE".index(letra[2]) == esperada:
            resto = letra[4] or ""
            anterior = saida[-1] if saida else None
            if not resto and anterior is not None and not anterior.figura and anterior.pagina == item.pagina \
                    and abs(anterior.y0 - item.y0) < 3 and anterior.x0 > item.x0:  # fmt: skip
                resto = saida.pop().texto  # o texto da mesma altura veio antes da letra
            if not resto:  # "E" sozinho: o texto está na linha da mesma altura, logo à direita
                for j in range(k + 1, min(k + 4, len(itens))):
                    vizinha = itens[j]
                    if not vizinha.figura and vizinha.pagina == item.pagina and abs(vizinha.y0 - item.y0) < 3 and vizinha.x0 > item.x0:
                        resto = vizinha.texto
                        usadas.add(j)
                        break
            saida.append(fgv._Resto(item, f"({letra[2]}) {resto}".rstrip()))
            esperada += 1
            continue
        saida.append(item)
    return saida


_CODIGO_INTERNO = re.compile(
    r"<<Dif/>>[ \t]*\d*[ \t]*|<<\d{2}[A-Za-z0-9]+[^<>]*?>>[ \t]*"
    r"|\A\s*(\*\*)?(?:[A-Z]\d{6,8}\s*[-–]\s*(?:CERTO|CORRETO|ERRADO|[A-E])|CERTO|CORRETO|ERRADO)(?:\W{1,7}ANULAD[OA])?(?:\s|\*\*)*\|\s*(?(1)(?:\*\*\s*)?)"
    r"|\s*\bGABARITO\s+(?:DEFINITIVO|PRELIMINAR)\W*\Z")


def sem_codigo_interno(texto):
    """Alguns cadernos de 2007 trazem, antes de cada item, o código interno da banca
    ("<<07MPEAM000004I4778F_C\\C1\\_4>>"): sai. "<<component>>" (de UML) fica."""
    return _CODIGO_INTERNO.sub("", texto)


def sem_quebras_no_meio(texto):
    """Nos cadernos de entrelinha larga, cada linha do PDF vira uma linha do enunciado ("pode alcançar /
    uma pressão"). A linha que continua a frase (começa com minúscula, e a de cima não acaba em ponto)
    volta para a de cima. Item de lista ("a) ...") e figura ficam na linha deles. Só para enunciado e
    alternativa: no texto associado, a quebra pode ser de verso."""
    linhas = texto.split("\n")
    saida = linhas[:1]
    for linha in linhas[1:]:
        anterior = saida[-1].rstrip()
        if anterior and anterior[-1] not in ".:;!?" and not re.fullmatch(r"\s*\[figura \d+\]\s*", anterior, re.I) \
                and re.match(r"[a-zà-ÿ]", linha.lstrip()) and not re.match(r"\s*[a-z]\)", linha):  # fmt: skip
            saida[-1] = f"{anterior} {linha.lstrip()}"
        else:
            saida.append(linha)
    return "\n".join(saida)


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
    pasta_banca, concurso, linha = argumentos
    try:
        return linha["prova"]["arquivo"], preparar_uma(pasta_banca, concurso, linha), None
    except Exception as erro:  # um PDF estragado não para as outras provas
        return linha["prova"]["arquivo"], None, f"{type(erro).__name__}: {erro}"


def preparar(pasta, avisar=print, processos=4):
    """Lê todas as provas baixadas que ainda não foram lidas por esta versão do leitor."""
    from concurrent.futures import ProcessPoolExecutor

    pasta_banca = Path(pasta) / PASTA
    trabalhos = []
    for ficha in sorted((pasta_banca / "concursos").glob("*.json")):
        concurso = json.loads(ficha.read_text(encoding="utf8"))
        # O caderno de conhecimentos básicos comum a vários cargos aparece uma vez por cargo: lido uma vez só.
        por_arquivo = defaultdict(list)
        for l in concurso["linhas"]:
            por_arquivo[l["prova"]["arquivo"]].append(l)
        for arquivo, linhas in por_arquivo.items():
            l = linhas[0]
            if len({x["cargo"] for x in linhas}) > 1:
                l = dict(l, cargo=cargo_comum([x["cargo"] for x in linhas]))
            if l["prova"].get("baixado") and l["gabarito"].get("baixado") and not _ja_lida(pasta_banca, arquivo):
                trabalhos.append((pasta_banca, concurso, l))
    totais = {"provas": 0, "questoes": 0, "com_gabarito": 0, "sem_texto": 0, "erros": 0, "no_gabarito": 0, "casaram": 0}
    if not trabalhos:
        totais["versoes"] = marcar_versoes(pasta_banca) if (pasta_banca / "lidas").is_dir() else 0
        return totais
    with ProcessPoolExecutor(processos) as grupo_de_processos:
        for n, (arquivo, resultado, erro) in enumerate(grupo_de_processos.map(_trabalho, trabalhos, chunksize=2), 1):
            if erro:
                totais["erros"] += 1
                avisar(f"   não deu para ler {arquivo}: {erro}")
                continue
            totais["provas"] += 1
            for chave in ("questoes", "com_gabarito", "no_gabarito", "casaram"):
                totais[chave] += resultado[chave]
            totais["sem_texto"] += not resultado["com_texto"]
            if n % 20 == 0 or n == len(trabalhos):
                avisar(f"[{n}/{len(trabalhos)}] lidas; {totais['questoes']} itens até aqui")
    totais["versoes"] = marcar_versoes(pasta_banca)
    return totais


_VERSAO_ADAPTADA = re.compile(r"ledor|_(ADA|SUP|LED)\b|_(ADA|SUP|LED)_|amplia|braile|braille", re.I)


def _mesmo_cargo(lida, outra):
    """Versões do mesmo caderno: o mesmo cargo, a versão para ledor ou ampliada, ou o cargo que é só o
    nome da versão ("Caderno Darcy Ribeiro"). O mesmo caderno para cargos diferentes não é versão: cada
    cargo fica com a sua prova (as questões são as mesmas, ligadas)."""
    if _VERSAO_ADAPTADA.search(lida["arquivo"]) or _VERSAO_ADAPTADA.search(lida.get("cargo_pagina") or ""):
        return True
    um, outro = ((x.get("cargo_pagina") or "").strip().casefold() for x in (lida, outra))
    return um == outro or um.startswith("caderno ") or not um


def marcar_versoes(pasta_banca):
    """Até 2011, o mesmo caderno saía em várias versões, com as mesmas questões em outra ordem (ANTAQ
    2009 "caderno 2" e "caderno 3"; MEC 2009 "Anísio Teixeira" e "Darcy Ribeiro"). Em cada concurso,
    o caderno do mesmo cargo cujas questões (90% ou mais) já estão num caderno maior ganha "repete": o
    arquivo do maior, e fica de fora na entrada (ver `_mesmo_cargo`). Devolve quantos estão marcados."""
    marcados = 0
    for pasta in sorted(p for p in (pasta_banca / "lidas").iterdir() if p.is_dir() and p.name != "imagens"):
        lidas = []
        for caminho in sorted(pasta.glob("*.json")):
            lida = json.loads(caminho.read_text(encoding="utf8"))
            marcas = {impressao(q.get("tipo") or "multipla", q["enunciado"], q.get("alternativas") or []) for q in lida.get("questoes") or []}
            lidas.append((caminho, lida, marcas))
        ficam = []
        for caminho, lida, marcas in sorted(lidas, key=lambda t: (-len(t[2]), t[1]["arquivo"])):
            repete = next((outra["arquivo"] for outra, deles in ficam
                           if marcas and len(marcas & deles) >= 0.9 * len(marcas) and _mesmo_cargo(lida, outra)), None)  # fmt: skip
            if repete is None:
                ficam.append((lida, marcas))
            marcados += repete is not None
            if lida.get("repete") != repete:
                if repete:
                    lida["repete"] = repete
                else:
                    lida.pop("repete", None)
                parcial = caminho.with_suffix(".parcial")
                parcial.write_text(json.dumps(lida, ensure_ascii=False), encoding="utf8")
                parcial.replace(caminho)
    return marcados
