"""O recorte da prova impressa para as questões que a leitura não conseguiu separar.

Uma alternativa que é uma fórmula, uma nota de partitura ou um trecho de código em imagem não tem texto: a leitura acha
a letra e nada depois dela, e a questão ficaria de fora. Aqui ela entra com a imagem da página no lugar do que falta.

Só vale quando o recorte mostra todas as letras das alternativas e não pega outra questão junto."""

import hashlib
import json
import os
import re
from collections import Counter
from multiprocessing import Pool

import pymupdf

from programa.regras import bancas, formulas, ilegiveis

QUASE_NADA = 0.5  # com menos do que isto da prova lida, o recorte não salva: a leitura é que está errada


def _incompleta(q, quantas):
    textos = q["alternativas"]
    if len(textos) != quantas or any(not a.strip() for a in textos):
        return True
    return not (q["enunciado"].strip() or q["imagens"]) or bancas._ILEGIVEL.search(q["enunciado"] + "".join(textos)) is not None


def _texto_dos_vizinhos(questoes, numero):
    """O texto de apoio da questão que não foi lida: o que as duas vizinhas têm em comum."""
    antes, depois = questoes.get(numero - 1), questoes.get(numero + 1)
    return antes["texto"] if antes and depois and antes["texto"] == depois["texto"] else None


def _linhas(prova, areas, numero):
    """[(página, retângulo, texto)] do que está nos recortes, sem o número da questão e sem os traços que separam as questões.
    Os pedaços de uma mesma linha impressa vêm juntos."""
    saida = []
    for pagina, area in areas:
        pedacos = [(r, t) for r, t, _ in prova.linhas[pagina] if area.contains(pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))]
        juntas = []
        for r, texto in pedacos:
            if juntas and abs(juntas[-1][0][0].y1 - r.y1) < 3 and abs(juntas[-1][0][0].y0 - r.y0) < 3:
                juntas[-1].append((r, texto))
            else:
                juntas.append([(r, texto)])
        for partes in juntas:
            partes.sort(key=lambda p: p[0].x0)
            r = pymupdf.Rect(partes[0][0])
            for outro, _ in partes[1:]:
                r |= outro
            saida.append((pagina, r, " ".join(t.strip() for _, t in partes)))
    vezes = Counter(re.sub(r"\d+", "#", t) for linhas in prova.linhas for t in {t for _, t, _ in linhas})
    limpas = []
    for k, (pagina, r, texto) in enumerate(saida):
        if len(texto) > 5 and vezes[re.sub(r"\d+", "#", texto)] >= 4 and not prova._abre_alternativa(texto):
            continue  # o cabeçalho ou o rodapé, que se repete nas páginas
        if re.fullmatch(r"[–-]?\s*\d{1,3}\s*[–-]?", texto) and k and (k + 1 == len(saida) or saida[k + 1][0] != pagina) and saida[k - 1][0] == pagina \
                and r.y0 - saida[k - 1][1].y1 > r.height:  # fmt: skip
            continue  # o número da página
        achado = prova._padrao.match(texto) if not limpas else None
        if achado and int(achado[1]) == numero:
            texto = texto[achado.end(1):].lstrip(" .)–-")
        texto = re.sub(r"[_▬]{12,}", " ", texto).strip()
        if texto:
            limpas.append((pagina, r, texto))
    return limpas


def _comeco(prova, areas, numero):
    """As linhas do enunciado, até a primeira alternativa, quando dá para lê-las."""
    partes = []
    for _, _, texto in _linhas(prova, areas, numero):
        if prova._abre_alternativa(texto):
            break
        partes.append(texto)
    return ilegiveis._legivel(_paragrafos(partes))


def _paragrafos(linhas):
    """As linhas de um parágrafo juntas; os itens ("I.", "II –") e o que vem depois de um ponto final começam outro."""
    saida = [[]]
    for texto in linhas:
        if saida[-1] and (re.match(r"^(?:[IVX]+\s*[.\-–)]|[−–•-]\s|\(\s*\)|[a-e1-9][.)]\s)", texto) or re.search(r"[.:;?!]$", saida[-1][-1])):
            saida.append([])
        saida[-1].append(texto)
    return "\n".join(re.sub(r"\s+", " ", " ".join(p)) for p in saida if p)


# A pergunta sobre a palavra em destaque precisa do negrito, que esta leitura mais simples não traz.
DESTAQUE = re.compile(r"\bdestacad[ao]s?\b|\bem (?:destaque|negrito|it[áa]lico)\b|\b(?:sublinhad|grifad)[ao]s?\b", re.I)


def _so_texto(prova, areas, numero, quantas):
    """(enunciado, alternativas) quando a questão impressa é só texto: a leitura se perdeu por um número trocado ou uma
    alternativa em outra página, e a imagem não faz falta. None quando há desenho, fração ou sinal ilegível."""
    linhas = _linhas(prova, areas, numero)
    if not linhas or any(prova.tem_desenho(pagina, area) for pagina, area in areas):
        return None
    if any(a[0] == b[0] and b[1].y0 - a[1].y0 < 0.6 * min(a[1].height, b[1].height) for a, b in zip(linhas, linhas[1:])):
        return None  # expoente, fração
    partes = [[]]
    for _, _, texto in linhas:
        achado = re.match(r"^\W{0,2}([A-Ea-e])\s*(?:\)|\(\s*\))\s*", texto) if prova._abre_alternativa(texto) else None
        if achado and len(partes) <= quantas and achado[1].upper() == bancas.LETRAS[len(partes) - 1]:
            partes.append([])
            texto = texto[achado.end():]
        if texto.strip():
            partes[-1].append(texto.strip())
    if len(partes) != quantas + 1 or not all(partes):
        return None
    if DESTAQUE.search(" ".join(t for _, _, t in linhas)):
        return None
    enunciado, alternativas = _paragrafos(partes[0]), [re.sub(r"\s+", " ", " ".join(p)) for p in partes[1:]]
    tudo = [enunciado, *alternativas]
    if any(bancas._ILEGIVEL.search(t) or "\ufffc" in t for t in tudo) or formulas.desmontada(*tudo) or formulas.fracoes_desfeitas(alternativas) or any(map(formulas.em_pedacos, alternativas)):
        return None
    if ilegiveis.CITA_FIGURA.search(enunciado) or max(map(len, alternativas)) > 1500 or any(re.search(r"[{};]\s*$|[{}]", a) for a in alternativas):
        return None  # cita uma figura, engoliu a questão seguinte, ou é um programa, em que a quebra das linhas importa
    return enunciado, alternativas


def _letras_no_desenho(prova, areas):
    """As alternativas, com as letras, são uma figura só ("a) ∫..." a "e) ∫..."): no texto não há letra nenhuma, e o desenho começa na margem."""
    if prova.letras(areas):
        return False
    for pagina, area in areas:
        for imagem in prova.documento[pagina].get_image_info():
            r = pymupdf.Rect(imagem["bbox"])
            if area.contains(pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)) and r.height > 50 and r.x0 < area.x0 + 25:
                return True
    return False


def _so_estas(q, impressas, resposta, quantas):
    """A prova deu mesmo uma alternativa a menos nesta questão ("A" a "D", quando as outras vão até "E")?"""
    if q is None or len(q["alternativas"]) != quantas - 1 or _incompleta(q, quantas - 1):
        return False
    letras = bancas.LETRAS[: quantas - 1]
    return impressas == "".join(letras) and (resposta is None or resposta in letras)


def _letra_repetida(q, quantas):
    """As alternativas de uma questão que saiu com a letra errada na prova ("a) b) c) c) d)"), na ordem em que estão impressas."""
    if q is None or not 0 < len(q["alternativas"]) < quantas or q.get("imagens_alternativas"):
        return None
    todas = [p.strip() for a in q["alternativas"] for p in re.split(r"\n\s*\(?[a-eA-E]\)\s+", a)]
    return todas if len(todas) == quantas and all(todas) and not any(bancas._ILEGIVEL.search(a) or "[figura" in a for a in todas) else None


def completar(lida, caminho, banca, guardar):
    """Troca pela imagem impressa as questões incompletas da leitura e põe as que ela não achou. Devolve quantas mudaram.
    `guardar(png)` grava a figura e devolve o nome dela."""
    respostas = {int(n): r for n, r in ((lida.get("gabarito") or {}).get("respostas") or {}).items() if str(n).isdigit()}
    questoes = {q["numero"]: q for q in lida.get("questoes") or [] if isinstance(q["numero"], int)}
    if not respostas or not questoes or lida.get("fora") or all(q.get("tipo") == "certo_errado" for q in questoes.values()):
        return 0
    quantas = Counter(len(q["alternativas"]) for q in questoes.values()).most_common(1)[0][0]
    if quantas not in (4, 5):
        return 0
    faltam = sorted(n for n in respostas if n not in questoes or _incompleta(questoes[n], quantas))
    if not faltam or len(respostas) - len(faltam) < QUASE_NADA * len(respostas):
        return 0
    letras, mudaram = set(bancas.LETRAS[:quantas]), 0
    with pymupdf.open(caminho) as documento:
        prova = ilegiveis.Prova(documento, banca, sorted(respostas))
        for n in faltam:
            certas = _letra_repetida(questoes.get(n), quantas)
            if certas and questoes[n]["enunciado"].strip() and not bancas._ILEGIVEL.search(questoes[n]["enunciado"]):
                questoes[n]["alternativas"] = certas
                mudaram += 1
                continue
            areas = prova.regioes(n)
            if areas and _so_estas(questoes.get(n), prova.letras(areas), respostas[n], quantas):
                questoes[n]["so_estas"] = True
                mudaram += 1
                continue
            if not areas or prova.tem_outra(n, areas):
                continue
            if not set(prova.letras(areas)) >= letras and not _letras_no_desenho(prova, areas):
                continue
            q, imagens = questoes.get(n), []
            texto = _so_texto(prova, areas, n, quantas)
            if texto is None:
                imagens = [guardar(prova.imagem(pagina, area)) for pagina, area in areas]
            inteira = q is not None and len(q["alternativas"]) == quantas
            enunciado, alternativas = texto or ilegiveis.com_a_imagem(
                q["enunciado"] if q and q["alternativas"] else _comeco(prova, areas, n), q["alternativas"] if inteira else [""] * quantas, len(imagens))  # fmt: skip
            nova = {"numero": n, "secao": q["secao"] if q else (questoes.get(n - 1) or questoes.get(n + 1) or {}).get("secao") or "",
                    "texto": q["texto"] if q else _texto_dos_vizinhos(questoes, n)}  # fmt: skip
            nova = {**(q or nova), **nova, "enunciado": enunciado, "alternativas": alternativas, "imagens": imagens, "imagens_alternativas": {}, "recorte": texto is None}
            if q:
                lida["questoes"][next(k for k, x in enumerate(lida["questoes"]) if x is q)] = nova
            else:
                depois = next((k for k, x in enumerate(lida["questoes"]) if isinstance(x["numero"], int) and x["numero"] > n), len(lida["questoes"]))
                lida["questoes"].insert(depois, nova)
            questoes[n] = nova
            mudaram += 1
    return mudaram


def _completar_arquivo(argumentos):
    pasta_banca, banca, caminho = argumentos
    lida = json.loads(caminho.read_text(encoding="utf8"))
    if lida.get("com_recortes") or lida.get("questoes") is None:
        return 0
    pdf, mudaram = pasta_banca / lida.get("arquivo", ""), 0
    if lida["questoes"] and pdf.is_file():
        mudaram = completar(lida, pdf, banca, lambda png: _guardar(pasta_banca / "lidas" / "imagens", png))
    lida["com_recortes"] = True  # na próxima vez, esta já foi vista
    parcial = caminho.with_suffix(".parcial")
    parcial.write_text(json.dumps(lida, ensure_ascii=False), encoding="utf8")
    parcial.replace(caminho)
    return mudaram


def _guardar(pasta, png):
    nome = hashlib.sha256(png).hexdigest() + ".png"
    if not (pasta / nome).exists():
        parcial = pasta / f"{nome}.{os.getpid()}.parcial"  # outro processo pode gravar a mesma figura
        parcial.write_bytes(png)
        parcial.replace(pasta / nome)
    return nome


def completar_banca(pasta_banca, banca, processos=4):
    """Passa por todas as leituras da banca. Devolve quantas questões ganharam o recorte."""
    leituras = sorted((pasta_banca / "lidas").glob("**/*.json"))
    with Pool(processos) as fila:
        return sum(fila.imap_unordered(_completar_arquivo, [(pasta_banca, banca, c) for c in leituras], chunksize=4))
