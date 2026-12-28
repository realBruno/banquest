"""Leitor geral de provas em PDF, para a importação (importar.md, critérios 1 a 3 e 6).

Fica por cima do leitor de baixo (`pdf.py`), que dá as linhas na ordem de leitura, em uma ou duas
colunas, sem cabeçalho e rodapé. Aqui se acha o que é questão, alternativa, texto associado e parte
da prova, sem saber de que banca é. A leitura erra: cada questão sai com os avisos do que pareceu
estranho, e a conferência decide.

- **Número da questão:** "Questão 12", o número em negrito, "12." ou "12)", ou o número sozinho na
  linha. Vale o jeito que forma a sequência mais longa (1, 2, 3...), para a lista numerada das
  instruções da capa não virar questão.
- **Alternativas:** "(A)", "A)", "a)", "A." ou "A -", de A a F, na ordem. Sem alternativas, numa prova
  que manda julgar os itens, a questão é de certo ou errado.
- **Texto associado:** começa no aviso ("Leia o texto para responder às questões de 1 a 5", "Texto
  I") e vale para as questões que o aviso diz, ou para as seguintes, até o próximo aviso ou título.
- **Parte da prova:** os títulos em negrito entre as questões ("CONHECIMENTOS GERAIS").
- **Figuras** entram no campo onde aparecem, marcadas no texto como [figura N].
- **Trecho de origem:** cada questão e cada texto guardam a página e os retângulos de onde vieram.
"""

import math
import re
from collections import Counter

import pymupdf

from programa.regras import letras_trocadas, pdf
from programa.regras.erros import Cancelada, ErroDeUso  # noqa: F401 (Cancelada: quem chama a leitura usa)

LETRAS = "ABCDEF"
LIMITE_DE_PAGINAS = 400
_MARCAS = re.compile(r"\*\*|__|\*")

# Jeitos de numerar a questão. Cada um devolve o número e quantas letras do começo da linha (sem as
# marcas de negrito e itálico) são do número.
_ESTILOS = ("questao", "negrito", "pontuado", "sozinho")
# "Questão 12 (NMCB01_12)": o código interno da banca, entre parênteses, também sai.
_CODIGO = r"(?:\s*\([A-Za-z0-9_.\- ]{2,24}\))?"
_QUESTAO = re.compile(r"^quest[ãa]o\s*(?:n[º°o.]\s*)?0*(\d{1,3})(?!\d)" + _CODIGO + r"\s*[.:)–-]?\s*", re.I)
_PONTUADO = re.compile(r"^0*(\d{1,3})\s*(?:[.)]|\s[–-])\s+(?=\S)")
_SOZINHO = re.compile(r"^0*(\d{1,3})" + _CODIGO + r"\s*[.)]?\s*$")
# "1." sozinho na linha: na mesma prova, o "10. Texto" costuma vir junto do enunciado.
_SO_NUMERO_E_PONTO = re.compile(r"^0*\d{1,3}\s*[.)]\s*$")
_NEGRITO = re.compile(r"^\*\*\s*(?:quest[ãa]o\s*)?0*(\d{1,3})" + _CODIGO + r"\s*[.):–-]?\s*\*\*\s*", re.I)
_NEGRITO_JUNTO = re.compile(r"^\*\*\s*0*(\d{1,3})\s*[.):–-]?\s+(?=\S)")

# Jeitos de marcar a alternativa, do mais seguro para o menos.
# Na versão com respostas de algumas bancas, uma seta marca a alternativa certa: "►a)".
_SETAS = "►▶➤→"
_SETA = rf"(?:[{_SETAS}]\s*)?"
# Nas provas antigas da FCC, a alternativa certa tem um parêntese a mais: "(C)) texto". Ele não é do texto.
_ALTERNATIVAS = {
    "parenteses": re.compile(rf"^{_SETA}\(\s*([A-Fa-f])\s*\)(?:\s?\))?\s*"),
    "fecha": re.compile(rf"^{_SETA}([A-Fa-f])\s*\)\s*"),
    "traco": re.compile(rf"^{_SETA}([A-Fa-f])\s+[–-]\s+"),
    "ponto": re.compile(rf"^{_SETA}([A-F])\s*\.\s+"),
}

_AVISO = re.compile(
    r"^aten[çc][ãa]o\s*[:!–-]"
    r"|^instru[çc](?:[ãa]o|[õo]es)\s*:(?!.*\b(?:caderno|folha de respostas|fiscal)\b)"
    r"|^instru[çc](?:[ãa]o|[õo]es) para (?:as?|responder [àa]s?) quest"
    r"|^para (?:responder|resolver)\b.{0,12}\bquest[õo]es\b.{0,20}\d"
    r"|^(leia|considere|observe|analise|com base n[oa]s?)\b.{0,120}\b(responder|quest[õo]es|quest[ãa]o|itens|item)\b"
    r"|^(o|os|a|as) (texto|fragmento|trecho|charge|tirinha|gr[áa]fico|tabela|quadro|figura|imagem)s? .{0,40}(refere|serve|deve|base)"
    r"|^as quest[õo]es? .{0,40}(refere|baseia)"
    r"|^(texto|fragmento)\s*(\d+|[ivx]+)?\s*[:.–-]?\s*$"
    r"|^(texto|fragmento)\s+(\d+|[ivx]+)\s*[:.–-]\s*\S.{0,100}$"
    r"|^textos? para as quest[õo]es"
    r"|^(texto|fragmento)\s*(\d+|[ivx]+)?\s+(para|que serve para|serve para)\s+(responder|as quest)"
    r"|^(leia|considere|observe|analise)(?: \w+mente)? (o|os|a|as) (texto|fragmento|trecho|poema|cr[ôo]nica)s?\b"
    r"|^(o|os|a|as) [\w ]{1,30} (a seguir|abaixo) (se )?(refere|referem|serve|servem|baseia|baseiam)\b.{0,25}\b(quest[õo]es|pr[óo]xima)"
    r"|^a part\w* d[oa]s? .{0,30}(a seguir|abaixo).{0,15}respond"
    # Em inglês e em espanhol, nas provas de língua estrangeira.
    r"|^read\b.{0,60}\b(text|passage|extract|fragment|excerpt)s?\b.{0,80}\b(answer|questions?)\b"
    r"|^(text|passage)\s+(\d+|[ivx]+)\s*[:.–-]?\s*$"
    r"|^(note\s*:\s*)?the (text|passage|extract|excerpt|cartoon|comic strip)s? (below|above|that follows)\b.{0,60}\b(refers?|questions?)\b"
    r"|^(lea|lee)\b.{0,60}\btexto\b.{0,80}\b(responda|responde|preguntas?|cuestiones)\b",
    re.I,
)
_INSTRUCAO = re.compile(r"^instru[çc]", re.I)
_JULGAR = re.compile(r"\bjulgue\b|\bcerto\b.{0,40}\berrado\b|\bcertos?\s+ou\s+errados?\b", re.I)
_RASCUNHO = re.compile(r"^(folha (de|para) )?rascunho$|^r a s c u n h o$|^espa[çc]o (reservado )?(para|ao) rascunho$", re.I)
_DA_PAGINA = re.compile(
    r"^(?:\d\d/\d\d/\d\d(?:\d\d)?\s*[-–]\s*\d\d:\d\d(?::\d\d)?"
    r"|[A-Z][A-Z0-9/_-]{1,14}\s?-\s?(?:CG|CB|Conhecimentos (?:Gerais|B[áa]sicos|Espec[íi]ficos)|Portugu[êe]s)\s?[\d¹²³⁴⁵]{0,2})$"
)
_NUMEROS = {"duas": 2, "dois": 2, "três": 3, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7,
            "oito": 8, "nove": 9, "dez": 10, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
            "eight": 8, "nine": 9, "ten": 10}  # fmt: skip


# O arquivo


def abrir(conteudo, como_veio=False):
    """O PDF aberto, ou o motivo de não abrir: danificado, protegido por senha, grande demais. `como_veio`: sem devolver as letras às
    fontes que as perderam."""
    try:
        documento = pymupdf.open(stream=conteudo, filetype="pdf")
    except Exception:
        raise ErroDeUso(
            "O arquivo não abre: parece danificado ou não é um PDF.",
            preservado="Os dados da prova continuam preenchidos.",
            fazer="Baixe o arquivo de novo e escolha outra vez.",
            codigo="pdf_danificado",
        ) from None
    if documento.needs_pass:
        raise ErroDeUso(
            "O arquivo está protegido por senha.",
            preservado="Os dados da prova continuam preenchidos.",
            fazer="Abra o PDF num leitor, salve uma cópia sem senha e escolha a cópia.",
            codigo="pdf_protegido",
        )
    if len(documento) == 0:
        raise ErroDeUso("O arquivo não tem nenhuma página.", preservado="Os dados da prova continuam preenchidos.", codigo="pdf_vazio")
    if len(documento) > LIMITE_DE_PAGINAS:
        raise ErroDeUso(
            f"O arquivo tem {len(documento)} páginas, e o limite é {LIMITE_DE_PAGINAS}.",
            preservado="Os dados da prova continuam preenchidos.",
            fazer="Separe só as páginas da prova num arquivo menor.",
            codigo="pdf_grande",
        )
    return desdobrar(documento, como_veio)


def _numeros_das_questoes(palavras, ate):
    """Os números que começam uma linha perto da margem ("39." ou "39 ."), em ordem. Um só já serve: há página com uma questão."""
    primeiras = {}
    for p in palavras:
        if p[0] < primeiras.get(p[5:7], (math.inf,))[0]:
            primeiras[p[5:7]] = p
    pontos = [p for p in palavras if p[4].startswith(".")]
    return sorted(int(p[4].rstrip(".")) for p in primeiras.values() if p[0] < ate and re.fullmatch(r"\d{1,3}\.?", p[4])
                  and (p[4].endswith(".") or any(abs(q[1] - p[1]) < 3 and 0 <= q[0] - p[2] < 4 for q in pontos)))  # fmt: skip


def desdobrar(documento, como_veio=False):
    """O caderno impresso com duas páginas em cada folha deitada, na ordem de dobrar ao meio (16 e 1, 2 e 15, 14 e 3...), volta a ter
    uma página por folha, na ordem de ler. Antes, as fontes que perderam a tabela de letras a recebem de volta."""
    if not como_veio:
        documento = letras_trocadas.consertar(documento)
    if len(documento) < 2 or any(p.rect.width < 1000 or p.rect.width < 1.25 * p.rect.height for p in documento):
        return documento
    n, numeros = len(documento), {}
    for i, pagina in enumerate(documento):
        meio = pagina.rect.width / 2
        palavras = pagina.get_text("words")
        for lado in (0, 1):
            achados = _numeros_das_questoes([p for p in palavras if (p[0] >= meio) == bool(lado)], meio * (lado + 0.2))
            numeros[i, lado] = achados[len(achados) // 2] if achados else None

    def voltas(ordem):
        vistos = [numeros[m] for m in ordem if numeros[m] is not None]
        return sum(b < a for a, b in zip(vistos, vistos[1:]))

    seguida = [(i, lado) for i in range(n) for lado in (0, 1)]
    de_dobrar = [(i, 1 - i % 2) for i in range(n)] + [(i, i % 2) for i in reversed(range(n))]
    ordem = min((seguida, de_dobrar), key=voltas)
    novo = pymupdf.open()
    for i, lado in ordem:
        folha = documento[i].rect
        parte = pymupdf.Rect(folha.width / 2 * lado, 0, folha.width / 2 * (lado + 1), folha.height)
        novo.new_page(width=parte.width, height=parte.height).show_pdf_page(pymupdf.Rect(0, 0, parte.width, parte.height), documento, i, clip=parte)
    return novo


def sem_marca_do_site(texto):
    """Tira as linhas que o site de onde a prova foi baixada põe em toda página: a marca escondida
    ("pcimarkpci ...", com o endereço de rede de quem baixou) e o endereço do site no rodapé. Sem isso, um
    PDF só de imagem parecia ter texto."""
    return "\n".join(l for l in texto.splitlines() if not l.strip().startswith("pcimarkpci") and "pciconcursos.com.br" not in l)


def examinar(conteudo):
    """Páginas e se o texto é legível. PDF só de imagem (prova escaneada) não tem texto para ler."""
    documento = abrir(conteudo)
    letras = sum(len(re.findall(r"[^\W\d_]", sem_marca_do_site(pagina.get_text()))) for pagina in documento)
    paginas = len(documento)
    tamanhos = [[round(p.rect.width, 1), round(p.rect.height, 1)] for p in documento]
    return {"paginas": paginas, "legivel": letras >= max(100, 30 * paginas), "tamanhos": tamanhos}


def pagina_png(conteudo, numero, largura=900):
    """A página (contando de 1) como imagem, com a escala usada, para mostrar ao lado da conferência."""
    documento = abrir(conteudo)
    if not 1 <= numero <= len(documento):
        raise ErroDeUso("Esta página não existe no arquivo.", codigo="pagina")
    pagina = documento[numero - 1]
    escala = largura / pagina.rect.width
    imagem = pagina.get_pixmap(matrix=pymupdf.Matrix(escala, escala))
    return imagem.tobytes("png"), {"largura": pagina.rect.width, "altura": pagina.rect.height}


def recortar(conteudo, numero, retangulo, resolucao=150):
    """PNG de um pedaço da página, em pontos do PDF: o "recortar da página" da conferência."""
    documento = abrir(conteudo)
    if not 1 <= numero <= len(documento):
        raise ErroDeUso("Esta página não existe no arquivo.", codigo="pagina")
    pagina = documento[numero - 1]
    x0, y0, x1, y1 = (float(v) for v in retangulo)
    area = pymupdf.Rect(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)) & pagina.rect
    if area.width < 4 or area.height < 4:
        raise ErroDeUso("O recorte ficou pequeno demais.", fazer="Arraste sobre uma área maior.", codigo="recorte")
    return pagina.get_pixmap(clip=area, dpi=resolucao).tobytes("png")


# A leitura


def ler(conteudo, andamento=None):
    """Questões e textos do PDF. `andamento(pagina, total)` pode levantar Cancelada para parar.

    Devolve {"paginas", "com_texto", "questoes", "textos"}. Cada questão: numero, parte, tipo,
    enunciado, imagens (PNG), alternativas [{texto, imagens}], texto (índice em textos ou None),
    resposta (a alternativa marcada com seta, ou None), origem [{pagina, x0, y0, x1, y1}] e avisos. Cada texto: conteudo, imagens, origem e com_numeros
    (se o aviso disse quais são as questões dele).
    """
    documento = abrir(conteudo)
    leitura = pdf.ler(documento, andamento)
    saida = {"paginas": leitura.paginas, "com_texto": leitura.com_texto, "questoes": [], "textos": []}
    if not leitura.com_texto:
        return saida
    itens = _numero_antes_da_linha(_separar_numero_colado(_sem_numeros_de_linha(_sem_rascunho(_sem_marcas_da_pagina(leitura.itens)))))
    tamanhos = Counter(round(i.tamanho) for i in itens if not i.figura)
    corpo = tamanhos.most_common(1)[0][0] if tamanhos else 10
    inicios = _inicios(itens)
    estilo_alt = _estilo_das_alternativas(itens, inicios)
    julgar = any(_JULGAR.search(i.simples) for i in itens if not i.figura)
    primeira = min((itens[k].pagina for k in inicios), default=0)
    montagem = _Montagem(documento, corpo, estilo_alt, primeira)
    for k, item in enumerate(itens):
        montagem.receber(item, inicios.get(k))
    montagem.fechar()
    vazios = set()
    for indice, t in enumerate(montagem.textos):
        conteudo_t, imagens = _montar(documento, t["itens"])
        de_fora = saida["textos"][t["dentro_de"]] if t["dentro_de"] is not None else None
        if de_fora and (de_fora["conteudo"] or de_fora["imagens"]):
            conteudo_t, imagens = _juntar_textos(de_fora, _com_o_aviso(t["aviso_itens"], conteudo_t), imagens)
        elif conteudo_t or imagens:
            conteudo_t = _com_o_aviso(t["aviso_itens"], conteudo_t)
        else:
            conteudo_t = _so_o_aviso(t["aviso_itens"])
            if not conteudo_t:
                vazios.add(indice)
        saida["textos"].append({"conteudo": conteudo_t, "imagens": imagens, "origem": _origem(t["itens"]), "com_numeros": t["com_numeros"]})
    for q in montagem.questoes:
        enunciado, imagens = _montar(documento, q["enunciado"])
        alternativas = []
        for letra in LETRAS[: len(q["alternativas"])]:
            texto, figuras = _montar(documento, q["alternativas"][letra])
            alternativas.append({"texto": texto, "imagens": figuras})
        if not enunciado and not imagens and q["texto"] is not None:
            # "Nas questões de números 24 e 25, assinale a alternativa que completa a lacuna numerada no texto.": é o que cada uma pede.
            aviso = _corrido(montagem.textos[q["texto"]]["aviso_itens"])
            enunciado = aviso if _MANDA.search(aviso) else ""
        tipo = "multipla" if alternativas or not julgar else "certo_errado"
        avisos = list(q["avisos"])
        saida["questoes"].append({
            "numero": q["numero"], "parte": q["parte"], "tipo": tipo, "enunciado": enunciado, "imagens": imagens,
            "alternativas": alternativas, "texto": None if q["texto"] in vazios else q["texto"], "avisos": avisos, "resposta": q.get("marcada"),
            "origem": _origem(q["todos"]),
        })  # fmt: skip
    return saida


def _sem_numeros_de_linha(itens):
    """Tira a numeração das linhas do texto ("5", "10" na margem, em letra menor). O número da questão
    sozinho na linha tem a letra do texto ou maior."""
    tamanhos = sorted(i.tamanho for i in itens if not i.figura and len(i.simples.strip()) > 20)
    if not tamanhos:
        return itens
    corpo = tamanhos[len(tamanhos) // 2]
    return [i for i in itens if i.figura or not (re.fullmatch(r"\s*\d{1,3}\s*", i.simples) and i.tamanho <= corpo * 0.8)]


def _sem_rascunho(itens):
    """Tira as folhas de rascunho: a página que tem "rascunho" e quase nenhum outro texto."""
    letras, rascunho = Counter(), set()
    for i in itens:
        if not i.figura:
            letras[i.pagina] += len(re.findall(r"[^\W\d_]", i.simples))
            if _RASCUNHO.match(i.simples.strip()):
                rascunho.add(i.pagina)
    fora = {p for p in rascunho if letras[p] < 120}
    return [i for i in itens if i.pagina not in fora and (i.figura or not _RASCUNHO.match(i.simples.strip()))]


def _sem_marcas_da_pagina(itens):
    """Tira o que é da página e não da prova: a data em que o caderno foi impresso ("18/05/04 - 13:26") e o
    código dele ("TRT5R-Conhecimentos Gerais³"), quando escaparam do rodapé."""
    return [i for i in itens if i.figura or not _DA_PAGINA.match(i.simples.strip())]


_COLADO = re.compile(r"^(.*?[.!?:;)])\s*(\*\*\s*\d{1,3}\s*[.)]?\s*\*\*)\s*$")


def _separar_numero_colado(itens):
    """"(D) … réus.**8**": o leitor de baixo às vezes junta o número em negrito da questão seguinte ao
    fim da última linha. Ele volta a ser uma linha só dele."""
    saida = []
    for item in itens:
        m = None if item.figura else _COLADO.match(item.texto.strip())
        if m and m[1].strip():
            saida += [_Pedaco(item, m[1].strip()), _Pedaco(item, m[2])]
        else:
            saida.append(item)
    return saida


def _numero_antes_da_linha(itens):
    """"4." na margem, um ou dois pontos mais baixo que a primeira linha do enunciado: na ordem de leitura
    ele sai depois dela, e a linha ia parar na questão anterior. O número volta para antes."""
    saida = []
    for item in itens:
        lugar = len(saida)
        if not item.figura and _SO_NUMERO_E_PONTO.match(item.simples.strip()):
            while lugar:
                antes = saida[lugar - 1]
                if (antes.pagina != item.pagina or antes.coluna != item.coluna or antes.x0 < item.x0 + 5
                        or antes.y0 < item.y0 - 7 or antes.y1 <= item.y0 + 1):  # fmt: skip
                    break
                lugar -= 1
        saida.insert(lugar, item)
    return saida


def _numero_e_resto(item):
    """Os jeitos de numerar que a linha pode ser: {estilo: (número, resto do texto, com as marcas)}."""
    if item.figura:
        return {}
    achados = {}
    texto = item.texto.strip()
    simples = _MARCAS.sub("", texto).strip()  # pelas mesmas marcas que _depois conta
    if item.recuo > 40:
        return achados
    m = _QUESTAO.match(simples)
    if m:
        achados["questao"] = (int(m[1]), _depois(texto, m.end()))
    m = _NEGRITO.match(texto) or _NEGRITO_JUNTO.match(texto)
    if m:
        resto = texto[m.end():]
        if not _NEGRITO.match(texto):  # "**12. O texto em negrito**": o negrito continua no resto
            resto = "**" + resto
        achados["negrito"] = (int(m[1]), _limpar_marcas(resto))
    m = _PONTUADO.match(simples)
    if m:
        achados["pontuado"] = (int(m[1]), _depois(texto, m.end()))
    m = _SOZINHO.match(simples)
    if m:
        achados["sozinho"] = (int(m[1]), "")
        if _SO_NUMERO_E_PONTO.match(simples):
            achados.setdefault("pontuado", (int(m[1]), ""))
    return {e: v for e, v in achados.items() if v[0] > 0}


def _depois(texto, letras):
    """O texto com marcas, sem as primeiras `letras` letras do texto sem marcas. Reabre o negrito e o
    itálico que ficaram abertos no pedaço tirado."""
    k = contadas = 0
    abertas = Counter()
    while k < len(texto) and contadas < letras:
        m = _MARCAS.match(texto, k)
        if m:
            abertas[m[0]] += 1
            k = m.end()
            continue
        k += 1
        contadas += 1
    while k < len(texto) and _MARCAS.match(texto, k):
        m = _MARCAS.match(texto, k)
        abertas[m[0]] += 1
        k = m.end()
    resto = texto[k:].lstrip()
    reabrir = "".join(marca for marca in ("**", "__", "*") if abertas[marca] % 2)
    return _limpar_marcas(reabrir + resto)


def _limpar_marcas(texto):
    if re.fullmatch(r"[_*\s]*", texto):
        return ""  # só sobrou o fim do negrito ou a linha de "QUESTÃO 1 ______"
    texto = re.sub(r"^(?!_{5})(\*\*|__|\*)\s*\1", "", texto)  # marca aberta e fechada sem nada no meio; "_____" é uma lacuna
    return texto.strip()


def _inicios(itens):
    """{posição da linha: (número, resto)} das linhas que abrem questão.

    Vale o jeito de numerar cuja sequência (1, 2, 3...) pesa mais. Número seguido de alternativas pesa
    muito mais que número sozinho: assim a lista numerada das instruções da capa não ganha de uma prova
    curta. Sem alternativas na prova (certo ou errado), ganha a sequência mais longa."""
    candidatos = {e: [] for e in _ESTILOS}
    for k, item in enumerate(itens):
        for estilo, (numero, resto) in _numero_e_resto(item).items():
            candidatos[estilo].append((k, numero, resto))
    melhor, melhor_peso, melhor_estilo = [], 0, None
    for estilo in _ESTILOS:
        lista = candidatos[estilo]
        pesos = [1 + 10 * _tem_alternativa(itens, k, lista[i + 1][0] if i + 1 < len(lista) else len(itens))
                 for i, (k, _, _) in enumerate(lista)]  # fmt: skip
        cadeia, peso = _mais_pesada(lista, pesos)
        if (peso, len(cadeia)) > (melhor_peso, len(melhor)):
            melhor, melhor_peso, melhor_estilo = cadeia, peso, estilo
    if len(melhor) < 2 and melhor_estilo != "questao":
        return {}
    return {k: (numero, resto) for k, numero, resto in melhor}


def _tem_alternativa(itens, de, ate):
    """Se entre as linhas `de` e `ate` (no máximo 80 linhas) há uma alternativa A, de qualquer jeito."""
    for item in itens[de + 1:min(ate, de + 80)]:
        if not item.figura:
            texto = item.simples.strip()
            if any((m := padrao.match(texto)) and m[1] in "Aa" for padrao in _ALTERNATIVAS.values()):
                return True
    return False


_SALTO, _MAIOR_SALTO = 60, 10


def _mais_pesada(candidatos, pesos, pulo=3):
    """A sequência de números seguidos (n, n+1, n+2...), na ordem de leitura, de maior peso somado.

    Aceita faltar até dois números no meio (custa `pulo` cada um): uma questão que o leitor de baixo não
    separou não derruba as outras, e a conferência aponta o número que falta. Um salto maior (o caderno saiu
    sem uma página) custa mais `_SALTO`: só compensa com várias questões dos dois lados."""
    total, anterior = {}, {}
    ultimo_com = {}  # número -> (peso da melhor sequência que acaba nele, posição na lista)
    for idx, (_, numero, _) in enumerate(candidatos):
        opcoes = [(ultimo_com[numero - 1 - falta][0] - pulo * falta - (_SALTO if falta > 2 else 0), ultimo_com[numero - 1 - falta][1])
                  for falta in range(_MAIOR_SALTO + 1) if numero - 1 - falta in ultimo_com]  # fmt: skip
        antes = max(opcoes, default=None)
        if antes and antes[0] <= 0:
            antes = None
        total[idx] = pesos[idx] + (antes[0] if antes else 0)
        anterior[idx] = antes[1] if antes else None
        if numero not in ultimo_com or total[idx] >= ultimo_com[numero][0]:  # no empate, o mais recente
            ultimo_com[numero] = (total[idx], idx)
    if not total:
        return [], 0
    fim = max(total, key=lambda i: (total[i], -i))
    peso, cadeia = total[fim], []
    while fim is not None:
        cadeia.append(candidatos[fim])
        fim = anterior[fim]
    return cadeia[::-1], peso


def _estilo_das_alternativas(itens, inicios):
    """O jeito de marcar alternativa mais comum logo depois dos números das questões."""
    votos = Counter()
    posicoes = sorted(inicios)
    for a, b in zip(posicoes, posicoes[1:] + [len(itens)]):
        for estilo, padrao in _ALTERNATIVAS.items():
            letras = [m[1].upper() for i in itens[a + 1:b] if not i.figura for m in [padrao.match(i.simples.strip())] if m]
            if letras[:2] == ["A", "B"]:
                votos[estilo] += 1
    return votos.most_common(1)[0][0] if votos else "parenteses"


class _Montagem:
    """Vai juntando as linhas em questões, alternativas e textos, na ordem de leitura."""

    def __init__(self, documento, corpo, estilo_alt, primeira_pagina=0):
        self.documento, self.corpo, self.primeira_pagina = documento, corpo, primeira_pagina
        self.padrao = _ALTERNATIVAS[estilo_alt]
        self.questoes, self.textos = [], []
        self.atual = None  # a questão em construção
        self.parte_atual = None  # a lista que recebe as linhas (enunciado, alternativa ou texto)
        self.texto_aberto = None  # {"indice", "alcance", "desde"}
        self.pendente = []  # o que veio depois da última alternativa e antes do próximo número
        self.secao = ""
        self.anterior = None
        self.aviso_aberto = None  # o texto aberto cujo aviso ainda continua na linha de baixo

    def receber(self, item, inicio):
        if inicio is not None:
            self._nova_questao(item, *inicio)
        elif not item.figura and self._titulo(item):
            if self.questoes or item.pagina >= self.primeira_pagina:  # título da capa não é parte da prova
                self.secao = re.sub(r"\s+", " ", item.simples).strip().strip(":").strip()
            self.texto_aberto = None
            self.atual = self.parte_atual = None
            self.pendente = []
        elif not item.figura and self._aviso(item):
            pass
        elif self.atual is not None and not item.figura and self._alternativa(item):
            pass
        elif self.atual is not None and self.atual["alternativas"] and self._fim_das_alternativas(item):
            self.parte_atual = None
            self.pendente.append(item)
        elif self.parte_atual is not None:
            self.parte_atual.append(item)
            if self.atual is not None:
                self.atual["todos"].append(item)
        else:
            self.pendente.append(item)
        if not item.figura:
            self.anterior = item

    def _chamada_na_sobra(self, numero):
        """"Considere o modelo a seguir para / responder às questões de números 44 e 45.": o aviso de começo incomum ficou no
        trecho sem dono. Se ele diz que vale para esta questão e as seguintes, o trecho é o texto delas."""
        sobra = [i for i in self.pendente if i.figura or i.simples.strip()]
        if not self.questoes:
            sobra = [i for i in sobra if i.pagina == self.pagina_da_questao]
        for k in range(len(sobra)):
            aviso = _corrido(sobra[k : k + 3])
            alcance = _alcance(aviso, numero)
            if sobra[k].figura or not alcance or alcance[0] != numero or not 2 <= len(alcance) <= 30:
                continue
            # O aviso vai da primeira linha do trecho até a que acaba a frase com os números.
            ate = next((n for n in range(k, min(k + 6, len(sobra))) if sobra[n].figura or _alcance(_corrido(sobra[k : n + 1]), numero) == alcance
                        and sobra[n].simples.strip()[-1:] in ".:"), None)  # fmt: skip
            antes = [i for i in sobra[:k] if i.figura or i.simples.strip()]
            if antes and self._titulo_da_materia(antes[:2]):
                antes = antes[2:]
            do_aviso = sobra[k : ate + 1] if ate is not None and not antes and not sobra[ate].figura else []
            itens = antes + [i for i in sobra[k:] if i not in do_aviso]
            self._fechar_texto()
            de_fora = self.texto_aberto
            if de_fora is not None and de_fora["alcance"] is None:
                de_fora = de_fora["de_fora"]
            self.textos.append({"itens": itens, "aviso": aviso, "aviso_ultima": sobra[k], "aviso_itens": do_aviso, "com_numeros": True, "dentro_de": None})
            self.texto_aberto = {"indice": len(self.textos) - 1, "alcance": alcance, "desde": numero, "instrucao": False, "de_fora": de_fora}
            self.pendente = []
            return

    def _nova_questao(self, item, numero, resto):
        self.aviso_aberto = None
        self.pagina_da_questao = item.pagina
        self._chamada_na_sobra(numero)
        q = {"numero": numero, "parte": self.secao, "enunciado": [], "alternativas": {}, "texto": None,
             "avisos": [], "todos": [item]}  # fmt: skip
        if self.texto_aberto is not None:
            alcance = self.texto_aberto["alcance"]
            if alcance is None and self.texto_aberto["instrucao"]:
                # O aviso não disse as questões: pode ter dito depois. Senão, é só a que vem em seguida.
                corrido = " ".join(i.simples for i in self.textos[self.texto_aberto["indice"]]["itens"] if not i.figura)
                alcance = _alcance(corrido, numero) or [numero]
                self.texto_aberto["alcance"] = alcance
            de_fora = self.texto_aberto["de_fora"]
            if alcance is None or de_fora is None or max(de_fora["alcance"]) < max(alcance) or numero not in de_fora["alcance"]:
                de_fora = None
            if alcance is None or numero in alcance:
                q["texto"] = self.texto_aberto["indice"]
                if de_fora is not None:  # "as questões 51 a 53" dentro de "as questões 51 a 57": valem os dois
                    self.textos[q["texto"]]["dentro_de"] = de_fora["indice"]
                self.textos[q["texto"]]["com_numeros"] = alcance is not None and len(alcance) <= 30
            if alcance is not None and numero >= max(alcance):
                self.texto_aberto = de_fora if de_fora is not None and numero < max(de_fora["alcance"]) else None
        sobra = [i for i in self.pendente if i.figura or i.simples.strip()]
        if not self.questoes:
            # Antes da primeira questão, só conta o que está na mesma página dela: o resto é a capa.
            sobra = [i for i in sobra if i.pagina == item.pagina]
        if self._titulo_da_materia(sobra):
            q["parte"], sobra = self.secao, []
        if sobra:
            # Trecho sem dono entre as questões: abre o enunciado desta, e a conferência avisa.
            q["enunciado"] += sobra
            q["todos"] += sobra
            q["avisos"].append("Havia um trecho sem dono antes do número; ele foi posto no começo do enunciado."
                               if any(not i.figura for i in sobra) else "Havia uma imagem solta antes do número; ela foi posta no enunciado.")
        self.pendente = []
        if resto:
            q["enunciado"].append(_Pedaco(item, resto, len(item.simples.strip()) - len(_MARCAS.sub("", resto).strip())))
        self.questoes.append(q)
        self.atual, self.parte_atual = q, q["enunciado"]

    def _titulo(self, item):
        letras = re.findall(r"[^\W\d_]", item.simples)
        if not item.negrito or len(letras) < 4 or self.padrao.match(item.simples.strip()) or _AVISO.search(item.simples.strip()):
            return False  # "TEXTO 1" em negrito abre um texto, não uma parte da prova
        maior = item.tamanho >= self.corpo + 1.5
        maiusculas = sum(c.isupper() for c in letras) >= 0.8 * len(letras)
        entre_questoes = self.atual is None or len(self.atual["alternativas"]) >= 2 or self.parte_atual is None
        # Logo depois do aviso, o negrito é o título do texto, não uma parte da prova.
        no_texto = self.texto_aberto is not None and self.parte_atual is self.textos[self.texto_aberto["indice"]]["itens"]
        return (maior or maiusculas) and entre_questoes and not no_texto and len(item.simples.strip()) <= 80

    def _titulo_da_materia(self, itens):
        """"**Direito Constitucional**", sozinho entre as questões e do tamanho do texto: é o nome da parte da
        prova, não o começo do enunciado."""
        titulo = re.sub(r"\s+", " ", " ".join(i.simples for i in itens if not i.figura)).strip()
        if (not itens or len(itens) > 2 or any(i.figura or not i.negrito for i in itens) or not 4 <= len(titulo) <= 90
                or not titulo[0].isupper() or titulo[-1] in ".:;,?!" or re.search(r"\d{2}", titulo)):  # fmt: skip
            return False
        self.secao = titulo
        return True

    def _aviso(self, item):
        if self.aviso_aberto is not None:
            # O aviso que continua na linha de baixo ("Leia o texto a seguir para responder / às questões 1 a 5.")
            t = self.textos[self.aviso_aberto]
            ultima = t["aviso_ultima"]
            junto = (item.pagina == ultima.pagina and item.coluna == ultima.coluna
                     and item.y0 - ultima.y1 < (ultima.y1 - ultima.y0) * 0.8 and t["aviso"][-1:] not in ".:!")  # fmt: skip
            if junto:
                t["aviso"] += " " + item.simples.strip()
                t["aviso_ultima"] = item
                t["aviso_itens"].append(item)
                self.texto_aberto["alcance"] = _alcance(t["aviso"], self.texto_aberto["desde"])
                return True
            self.aviso_aberto = None
        entre = self.atual is None or len(self.atual["alternativas"]) >= 2 or self.parte_atual is None
        if not entre or not _AVISO.search(item.simples.strip()) or self._continua_a_alternativa(item):
            return False
        instrucao = _INSTRUCAO.match(item.simples.strip()) is not None
        if instrucao and not self.questoes and not re.search(r"quest|respond|resolv|texto", item.simples, re.I):
            return False  # "Instruções:" da capa
        proximo = (self.questoes[-1]["numero"] + 1) if self.questoes else 1
        self._titulo_da_materia([i for i in self.pendente if i.figura or i.simples.strip()])
        self._fechar_texto()
        de_fora = self.texto_aberto
        if de_fora is not None and de_fora["alcance"] is None:
            de_fora = de_fora["de_fora"]
        self.textos.append({"itens": [], "aviso": item.simples.strip(), "aviso_ultima": item, "aviso_itens": [item], "com_numeros": False,
                            "dentro_de": None})  # fmt: skip
        indice = len(self.textos) - 1
        self.texto_aberto = {"indice": indice, "alcance": _alcance(item.simples, proximo), "desde": proximo, "instrucao": instrucao, "de_fora": de_fora}
        self.aviso_aberto = indice
        self.atual, self.parte_atual, self.pendente = None, self.textos[indice]["itens"], []
        return True

    def _continua_a_alternativa(self, item):
        """"(C) ... do filósofo citado no / texto.": a palavra sozinha na linha é o fim da alternativa, não o
        aviso de um texto novo. A linha de cima não acabou a frase, está encostada e a de baixo vem recuada."""
        if self.atual is None or not self.atual["alternativas"] or not self.parte_atual:
            return False
        ultimo = self.parte_atual[-1]
        return (not ultimo.figura and item.pagina == ultimo.pagina and item.coluna == ultimo.coluna and item.recuo > 6
                and item.y0 - ultimo.y1 < (ultimo.y1 - ultimo.y0) * 0.6
                and re.search(r"[.;:!?]\s*$", ultimo.simples.strip()) is None)  # fmt: skip

    def _fechar_texto(self):
        if self.texto_aberto is not None and not self.textos[self.texto_aberto["indice"]]["itens"]:
            self.texto_aberto = None

    def _alternativa(self, item):
        m = self.padrao.match(item.simples.strip())
        if not m:
            return False
        letra = m[1].upper()
        feitas = self.atual["alternativas"]
        esperada = LETRAS[len(feitas)] if len(feitas) < len(LETRAS) else None
        if letra != esperada:
            return False
        if item.simples.strip()[:1] in _SETAS:
            self.atual["marcada"] = letra
        partes = _dividir_na_linha(item, self.padrao, letra)
        for letra_da_parte, pedaco in partes:
            feitas[letra_da_parte] = [pedaco]
            self.atual["todos"].append(item)
        self.parte_atual = feitas[partes[-1][0]]
        return True

    def _fim_das_alternativas(self, item):
        """Depois da última alternativa, o que acaba a questão: mais de meia linha em branco, ou, no alto
        da coluna seguinte, uma linha que começa com maiúscula (ou uma figura) depois de uma frase
        terminada. Sem isso, a alternativa continua."""
        if self.parte_atual is None:
            return True
        ultimo = next((i for i in reversed(self.parte_atual) if not i.figura), None)
        if ultimo is None:
            return False  # a alternativa até aqui é só figura
        fechou = re.search(r"[.;!?]\s*$", ultimo.simples.strip()) is not None
        if item.pagina != ultimo.pagina or item.coluna != ultimo.coluna:
            if not fechou:
                return False
            if item.figura:
                return True
            comeco = item.simples.strip()[:1]
            return comeco.isupper() or comeco.isdigit() or item.texto.strip().startswith(("**", "“", '"'))
        altura = max(1.0, ultimo.y1 - ultimo.y0)
        espaco = item.y0 - ultimo.y1
        if item.figura:
            return fechou and espaco > altura * 0.6
        return espaco > altura * 0.6  # mais de meia linha em branco

    def fechar(self):
        if self.pendente and self.questoes:
            sobra = [i for i in self.pendente if i.figura or len(re.findall(r"[^\W\d_]", i.simples)) >= 3]
            if sobra:
                self.questoes[-1]["avisos"].append("Sobrou um trecho depois da última questão, que ficou de fora.")


class _Pedaco:
    """A mesma linha, sem o começo (número da questão ou letra da alternativa)."""

    figura = False

    def __init__(self, item, texto, corte=0):
        for k in ("pagina", "x0", "y0", "x1", "y1", "tamanho", "negrito", "coluna", "recuo"):
            setattr(self, k, getattr(item, k))
        self.texto = texto
        self.simples = _MARCAS.sub("", texto)
        self.vao = 0 if corte > 0 else getattr(item, "vao", 0)  # os espaços do começo eram os de antes da marca
        if corte > 0:
            # O texto começa depois da marca ("(A) ", "12. "). A linha de baixo, recuada até ali, continua
            # a mesma frase, e não é parágrafo novo. A posição é estimada pela proporção de letras.
            largura = max(1, len(item.simples.strip()))
            self.recuo = item.recuo + (item.x1 - item.x0) * min(corte, largura) / largura


def _dividir_na_linha(item, padrao, letra):
    """"(A) um (B) dois" numa linha só vira uma alternativa para cada letra."""
    texto = _depois(item.texto.strip(), padrao.match(item.simples.strip()).end())
    pedacos, atual = [], letra
    inicio = padrao.match(item.simples.strip()).end()
    while True:
        proxima = LETRAS[LETRAS.index(atual) + 1] if atual != LETRAS[-1] else None
        corte = None
        if proxima:
            marca = {"parenteses": rf"\s\(\s*{proxima}\s*\)(?:\s?\))?\s*", "fecha": rf"\s{proxima}\s*\)\s+"}
            for p in marca.values():
                m = re.search(p, texto, re.I if padrao is _ALTERNATIVAS["fecha"] else 0)
                if m and padrao in (_ALTERNATIVAS["parenteses"], _ALTERNATIVAS["fecha"]):
                    corte = m
                    break
        if corte is None:
            pedacos.append((atual, _Pedaco(item, texto, inicio)))
            return pedacos
        pedacos.append((atual, _Pedaco(item, texto[: corte.start()].strip(), inicio)))
        inicio = 0
        texto, atual = texto[corte.end():], proxima


def _corrido(itens):
    """As linhas em uma só, sem o hífen da quebra ("questões de nú-" / "meros 21 e 22")."""
    return re.sub(r"(?<=[^\W\d_])-\n(?=[a-zà-ú])", "", "\n".join(i.simples.strip() for i in itens if not i.figura)).replace("\n", " ")


def _alcance(aviso, seguinte):
    """Números das questões a que o texto serve, pelo aviso. None quando o aviso não diz."""
    t = aviso.lower()
    faixa = re.search(r"(?:quest[õo]es|itens|questions|preguntas)\s*(?:(?:de\s*|from\s*)?(?:n[úu]meros?\s*|n[ºo°]s?\.?\s*)?){1,2}(\d+)(?:,\s*\d+)*\s*(?:a|à|até|ao|e|-|–|to|and)\s*(\d+)", t)
    if faixa and int(faixa[1]) <= int(faixa[2]):
        return list(range(int(faixa[1]), int(faixa[2]) + 1))
    numero = r"(\d+|" + "|".join(_NUMEROS) + r")"
    quantas = (
        re.search(numero + r"\s+(?:próximas|proximas|questões seguintes|questoes seguintes)", t)
        or re.search(r"(?:próximas|proximas|next|following)\s+" + numero + r"\s+(?:quest|item)", t)
        or re.search(r"\b" + numero + r"\s+questions\s+(?:that\s+)?follow", t)
    )
    if quantas:
        n = int(quantas[1]) if quantas[1].isdigit() else _NUMEROS[quantas[1]]
        return list(range(seguinte, seguinte + n))
    if re.search(r"(a|à) (próxima|proxima) quest|(a|à) quest[ãa]o seguinte", t):
        return [seguinte]
    return None


_NUMERADAS = r"quest[õo]es\s+(?:de\s+)?(?:n[úu]meros?\s*|n[ºo°]s?\.?\s*)?\d+\s*(?:a|à|até|ao|e|-|–)\s*\d+"
_ROTULO = re.compile(r"^[\W_]*(?:aten[çc][ãa]o|instru[çc](?:[ãa]o|[õo]es))(?![^\W_])[\W_]*", re.I)
# O pedaço que só diz para quais questões é: "para responder às questões de números 46 a 49,".
_PARA_QUAIS = re.compile(
    rf"\s*\b(?:(?:para|a fim de)\s+(?:responder|resolver)\s+(?:às|as|à|a)\s+|responda\s+(?:às|as)\s+|para\s+(?:a\s+)?resolu[çc][ãa]o\s+das\s+|para\s+as\s+|nas\s+){_NUMERADAS}[\s_*]*[,.:]?", re.I
)
# O que sobra e só aponta para baixo: "considere os dados apresentados abaixo."
_SO_APONTA = re.compile(
    r"(?:considere|utilize|use|leia|observe|analise|atente|com base|baseie-se|tendo|de acordo|a partir|o|os|a|as)\b[^.;,]{0,110}"
    r"\b(?:abaixo|a seguir|seguintes?|segue[m]?|apresentad[oa]s?|dad[oa]s|acima|ao lado)\b(?!.*\be (?:indique|assinale|marque|escolha|calcule|responda))[^.;,]{0,40}[.:]?",
    re.I,
)


_MANDA = re.compile(r"\b(?:assinale|indique|marque|escolha|identifique|calcule|preench\w+)\b", re.I)


def _juntar_textos(de_fora, conteudo, imagens):
    """O texto de um grupo maior de questões e, embaixo, o do grupo menor que está dentro dele."""
    antes = len(de_fora["imagens"])
    conteudo = re.sub(r"\[figura (\d+)\]", lambda m: f"[figura {int(m[1]) + antes}]", conteudo)
    return "\n".join(c for c in (de_fora["conteudo"], conteudo) if c), [*de_fora["imagens"], *imagens]


def _com_o_aviso(itens, conteudo):
    """O texto com o que o aviso diz além de mandar ler: "Para responder às questões de números 46 a 49, considere
    que a empresa vendeu 10 bandeiras." guarda "Considere que a empresa vendeu 10 bandeiras."."""
    aviso = re.sub(r"(?<=[^\W\d_])-\s+(?=[^\W\d_])", "-", re.sub(r"\s+", " ", pdf.juntar_linhas(itens)).strip())
    aviso = _ROTULO.sub("", aviso, count=1)
    aviso = _PARA_QUAIS.sub("", aviso, count=1).strip(" ,_")
    for marca in ("**", "__", "*"):
        if aviso.count(marca) % 2:
            aviso = aviso.replace(marca, "")
    aviso = aviso.strip()
    simples = _MARCAS.sub("", aviso).strip()
    corrido = re.sub(r"(?<=[^\W\d_])-(?=[^\W\d_])", "", simples)  # "ao tex-to seguinte": o hífen da quebra de linha
    so_manda_ler = (
        len(re.findall(r"[^\W\d_]", simples)) < 12
        or _SO_APONTA.fullmatch(corrido)
        or re.match(r"as quest[õo]es\b.*\b(?:[nd]?[oa]s?|aos?|às?|em|de|que)$", corrido, re.I)
        or (len(corrido) < 170 and not _MANDA.search(corrido) and re.search(r"\b(textos?|poema|cr[ôo]nica|fragmentos?|trechos?|text|passage)\b", corrido, re.I)
            and not re.match(r"textos?\s+(?:\d+|[ivx]+)\b.{12}", corrido, re.I))
    )  # fmt: skip
    if so_manda_ler:
        return conteudo[:1].upper() + conteudo[1:]
    aviso = aviso[:1].upper() + aviso[1:]
    return (aviso + ("\n" if simples[-1:] in ".:;!?" else " ") + conteudo).strip()


def _so_o_aviso(itens):
    """O aviso que não abre texto nenhum, mas diz do que as questões tratam ("As questões de números 26 a 29
    referem-se à Lei Complementar no 80/94."): ele é o texto delas. O que manda ler um texto não serve."""
    aviso = re.sub(r"^[\W_]*aten[çc][ãa]o[\W_]*", "", pdf.juntar_linhas(itens), flags=re.I).strip()
    aviso = re.sub(r"\s+", " ", aviso)
    if len(aviso) < 30 or aviso.endswith(":") or not _MANDA.search(aviso) and re.search(r"\b(textos?|abaixo|a seguir|seguintes?|text|passage)\b", aviso, re.I):
        return ""
    return aviso[:1].upper() + aviso[1:]


def _montar(documento, itens):
    """Texto com [figura N] no lugar de cada figura, e as imagens (PNG)."""
    blocos, linhas, imagens = [], [], []
    for item in itens:
        if item.figura:
            if linhas:
                blocos.append(pdf.juntar_linhas(linhas))
                linhas = []
            imagens.append(pdf.recortar(documento, item))
            blocos.append(f"[figura {len(imagens)}]")
        else:
            linhas.append(item)
    if linhas:
        blocos.append(pdf.juntar_linhas(linhas))
    return "\n".join(b for b in blocos if b.strip()).strip(), imagens


def _origem(itens):
    """Um retângulo por página e coluna, cobrindo as linhas e figuras de onde veio a questão."""
    caixas = {}
    for i in itens:
        chave = (i.pagina, getattr(i, "coluna", -1))
        if chave in caixas:
            c = caixas[chave]
            caixas[chave] = (min(c[0], i.x0), min(c[1], i.y0), max(c[2], i.x1), max(c[3], i.y1))
        else:
            caixas[chave] = (i.x0, i.y0, i.x1, i.y1)
    return [{"pagina": p + 1, "x0": round(c[0], 1), "y0": round(c[1], 1), "x1": round(c[2], 1), "y1": round(c[3], 1)}
            for (p, _), c in sorted(caixas.items())]  # fmt: skip


# Gabarito em PDF

_GENERICO = re.compile(
    r"^((gabaritos?|respostas?|quest[õo]es?|oficial|oficiais|preliminar(es)?|definitivos?|finais|final|da|das|de|provas?"
    r"|objetivas?)\s*)+[\s:.–-]*$|^p[áa]gina \d+",
    re.I,
)


_CABECA_DO_CARGO = re.compile(r"^(cargo ou op[çc][ãa]o|cargo|op[çc][ãa]o|emprego|especialidade)\b\s*:?\s*", re.I)
_TIPO = re.compile(r"^tipo\b", re.I)


def _primeiro_numero(linha):
    m = re.match(r"\s*(\d{1,3})", linha)
    return int(m[1]) if m else None


def _cargos_do_titulo(titulo):
    """Os cargos que o título da versão cita ("Cargo ou opção A01 - AGENTE ... -" e a continuação em
    maiúsculas na linha de baixo), e o tipo do gabarito ("Tipo gabarito 1"), se houver."""
    cargos, tipo, continua = [], "", False
    for t in titulo:
        if _CABECA_DO_CARGO.match(t):
            cargos.append(_CABECA_DO_CARGO.sub("", t).strip())
            continua = True
        elif continua and t.upper() == t:
            cargos[-1] += " " + t  # o nome do cargo continua na linha de baixo
        else:
            continua = False
            if _TIPO.match(t):
                tipo = re.sub(r"^tipo\s*(de\s*)?(gabarito)?\s*:?\s*", "Tipo ", t, flags=re.I).strip()
    return [re.sub(r"\s+", " ", c).strip(" -") for c in cargos], tipo


def _so_respostas(linha):
    from programa.regras import gabarito

    partes = gabarito.sem_para_todos(linha).split()
    return all(re.fullmatch(r"\d{1,3}[.)–-]?|[–—-]|[–—-]?[A-Fa-f]|[CEX*#]|anulada|anulado|nula", p, re.I) for p in partes)


def _linhas_do_gabarito(pagina):
    """As linhas da página na ordem do arquivo, mas com os blocos que ficam acima de todas as respostas
    primeiro: em gabarito impresso de página da internet, o título do cargo vem no fim do arquivo, embora
    apareça em cima."""
    blocos = [b for b in pagina.get_text("blocks") if b[6] == 0]
    com_respostas = [b for b in blocos if any(_so_respostas(re.sub(r"\s+", " ", l).strip()) for l in b[4].splitlines() if l.strip())]
    if com_respostas:
        topo = min(b[1] for b in com_respostas)
        acima = [b for b in blocos if b[3] <= topo + 1 and b not in com_respostas]
        blocos = acima + [b for b in blocos if b not in acima]
    linhas = [linha for b in blocos for linha in b[4].splitlines()]
    if _recomeca(linhas) and not _recomeca(arrumadas := _por_titulo(pagina)):
        return arrumadas
    return linhas


def _e_titulo(linha):
    return len(re.findall(r"[^\W\d_]", linha)) >= 3 and not _so_respostas(linha) and not linha.startswith("pcimarkpci")


def _recomeca(linhas):
    """A numeração volta ao começo sem um título no meio: as respostas de duas versões estão juntas."""
    antes = None
    for linha in linhas:
        t = re.sub(r"\s+", " ", linha).strip()
        if t and _e_titulo(t):
            antes = None
        elif (numero := _primeiro_numero(t)) is not None and _so_respostas(t):
            if antes is not None and numero < antes and numero == 1:
                return True
            antes = numero
    return False


def _por_titulo(pagina):
    """As linhas com cada resposta depois do título impresso logo acima dela. Há PDF que traz primeiro as
    respostas de todas as versões da página, e só depois os títulos."""
    linhas = [(l["bbox"][1], "".join(s["text"] for s in l["spans"])) for b in pagina.get_text("dict")["blocks"] for l in b.get("lines", [])]
    titulos = sorted((y, t) for y, t in linhas if _e_titulo(re.sub(r"\s+", " ", t).strip()))
    embaixo = [[] for _ in range(len(titulos) + 1)]
    for y, t in linhas:
        if not _e_titulo(re.sub(r"\s+", " ", t).strip()):
            embaixo[sum(alto <= y + 1 for alto, _ in titulos)].append(t)
    return embaixo[0] + [x for (_, titulo), dele in zip(titulos, embaixo[1:]) for x in (titulo, *dele)]


def _continua(antes, agora):
    """A folha virou no meio das respostas, e o cabeçalho da outra página ficou entre as duas metades: sozinha,
    cada uma pula números; juntas, vão de 1 até a última sem faltar nem repetir."""
    inteira = lambda numeros: numeros == set(range(1, len(numeros) + 1))  # noqa: E731
    return bool(antes and agora) and not antes & agora and not inteira(antes) and not inteira(agora) and inteira(antes | agora)


def ler_gabarito(conteudo):
    """As versões do gabarito que o PDF traz: [{"nome", "texto", "respostas"}].

    Cada versão começa num título (como "Tipo 1" ou "Cargo 102"); o texto dela, só com números e
    respostas, vai para a mesma comparação do gabarito colado. Versão com menos de 3 respostas não conta.
    Quando o título cita o cargo, ele entra no nome. Vários cargos no mesmo título, com as respostas
    lado a lado, viram uma versão para cada um: a numeração recomeça a cada cargo.
    """
    from programa.regras import gabarito

    documento = abrir(conteudo)
    secoes, nome, linhas = [], [], []

    def guardar(titulo, pedaco, com_cargo=True):
        texto = "\n".join(pedaco)
        lido = gabarito.entender(texto)
        quantas = len(lido["respostas"]) or len(lido["em_ordem"] or [])
        numeros = set(lido["respostas"])
        if not com_cargo and secoes and _continua(anteriores := set(gabarito.entender(secoes[-1]["texto"])["respostas"]), numeros):
            secoes[-1]["texto"] += "\n" + texto
            secoes[-1]["respostas"] = len(anteriores | numeros)
        elif quantas >= 3:
            secoes.append({"nome": titulo.strip() or "Gabarito", "texto": texto, "respostas": quantas})

    def fechar():
        cargos, tipo = _cargos_do_titulo(nome)
        juntar = lambda cargo: " · ".join(c for c in (cargo, tipo) if c)  # noqa: E731
        trechos = [[]]
        for linha in linhas:
            numero, antes = _primeiro_numero(linha), next((_primeiro_numero(x) for x in reversed(trechos[-1]) if _primeiro_numero(x) is not None), None)
            if numero is not None and antes is not None and numero < antes and len(trechos[-1]) >= 3:
                trechos.append([])
            trechos[-1].append(linha)
        if len(cargos) >= 2 and len(trechos) == len(cargos):
            for cargo, pedaco in zip(cargos, trechos):
                guardar(juntar(cargo), pedaco)
        else:
            guardar(juntar(cargos[-1]) if cargos else (nome[-1] if nome else ""), linhas, bool(cargos or tipo))
        linhas.clear()

    for pagina in documento:
        for linha in _linhas_do_gabarito(pagina):
            t = re.sub(r"\s+", " ", linha).strip()
            if not t or t.startswith("pcimarkpci"):
                continue
            if _so_respostas(t):
                linhas.append(t)
            elif len(re.findall(r"[^\W\d_]", t)) >= 3 and not _GENERICO.match(t):
                if linhas:
                    fechar()
                    nome = []
                nome.append(t)
    if linhas:
        fechar()
    return secoes
