"""Segunda passada no projeto anterior, com o leitor de PDF novo (PLANO-MAIS-QUESTOES.md, item 3).

1. As questões que a leitura antiga estragou (`original <> 0` lá: fórmulas, símbolos, alternativas
   em figura) entram com o recorte da prova original no alto do enunciado. Embaixo vem o texto
   antigo, com o que não deu para ler trocado por "[…]", para a busca e a classificação.
2. Questões e textos que citam uma figura que o projeto anterior não recortou (circuitos, plantas,
   esquemas feitos de linhas) ganham a figura, achada na página pelo leitor novo.

O projeto anterior só é lido. Cada parte grava de uma vez: ou entra tudo, ou nada.
"""

import json
import re
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from pathlib import Path

from programa.regras import anterior, arvore, provas, referencias
from programa.regras.banco import em_lotes, gravacao, marcas
from programa.regras.erros import ErroDeUso
from programa.regras.questoes import LETRAS
from programa.regras.tempo import carimbo
from programa.regras.texto import impressao

PREFIXO = anterior.PREFIXO
DESCRICAO_DO_RECORTE = "Recorte da prova original"
NO_RECORTE = "[veja no recorte]"
_ILEGIVEL = re.compile(r"[\ufffd\ue000-\uf8ff]+")  # letras que a fonte da fórmula não diz quais são
_MARCA_DE_FIGURA = re.compile(r"^\[figura \d+\]\n?", re.M)

# A questão ou o texto citam uma figura que está na página ("na figura", "o circuito abaixo").
CITA_FIGURA = re.compile(
    r"\b(figuras?|gr[áa]ficos?|esquemas?|diagramas?|imagem|ilustra[çc][ãa]o|desenhos?|mapas?|circuitos?|"
    r"fluxogramas?|planta)\s+(acima|precedentes?|anteriores?|a seguir|abaixo|apresentad[oa]s?|mostrad[oa]s?|"
    r"ilustrad[oa]s?|seguintes?)\b"
    r"|\b(na|da|pela|à|a) (figura|imagem)\b(?!\s+(de|da|do)\s+(linguagem|estilo|pensamento|sintaxe|palavras?|constru|autor))"
    r"|\bno (gr[áa]fico|esquema|diagrama|circuito|mapa|desenho)\b",
    re.I,
)
MENOR_FIGURA = (40, 30)  # largura e altura mínimas, em pontos: menor que isso é enfeite ou rótulo


def _calado(parte, mensagem=""):
    pass


def limpo(texto):
    """Texto antigo sem as marcas de figura (o recorte mostra tudo) e com "[…]" no que não se lê."""
    texto = _MARCA_DE_FIGURA.sub("", texto)
    texto = _ILEGIVEL.sub("[…]", texto)
    texto = re.sub(r"\[…\](\s*\[…\])+", "[…]", texto)
    return texto.strip()


def _regioes(valor):
    try:
        lista = json.loads(valor or "[]")
    except ValueError:
        return []
    return [json.dumps(r) for r in lista if isinstance(r, list) and len(r) == 5]


def _provas_daqui(con):
    """Prova antiga -> prova daqui, pela marca `anterior:<id>`."""
    return {
        int(externa[len(PREFIXO):]): pid
        for pid, externa in con.execute("SELECT id, externa FROM prova WHERE externa LIKE ?", (PREFIXO + "%",))
    }


def _questoes_daqui(con, antigas):
    """Questão antiga -> (código, texto) daqui."""
    saida = {}
    for lote in em_lotes([f"{PREFIXO}{q}" for q in antigas]):
        for codigo, texto, externa in con.execute(
            f"SELECT codigo, texto, externa FROM questao WHERE externa IN ({marcas(lote)})", lote
        ):
            saida[int(externa[len(PREFIXO):])] = (codigo, texto)
    return saida


def _exigir_o_projeto_ja_trazido(con):
    if not anterior.ja_trazido(con):
        raise ErroDeUso(
            "As questões do projeto anterior ainda não foram trazidas para estes dados.",
            preservado="Nada mudou.",
            fazer="Rode antes programa.trazer_anterior.",
            codigo="anterior",
        )


# 1. As questões que ficaram de fora


def trazer_as_que_ficaram(con, pasta, projeto, avisar=_calado):
    """Traz as questões que a leitura antiga estragou, cada uma com o recorte da prova original."""
    _exigir_o_projeto_ja_trazido(con)
    with closing(anterior.abrir_antigo(projeto)) as antigo:
        materias = {r["id"]: r["nome"] for r in antigo.execute("SELECT id, nome FROM materias")}
        assuntos = {r["id"]: r["nome"] for r in antigo.execute("SELECT id, nome FROM assuntos")}
        provas_antigas = {r["id"]: dict(r) for r in antigo.execute("SELECT * FROM provas")}
        ficaram = [dict(r) for r in antigo.execute("SELECT * FROM questoes WHERE original <> 0 ORDER BY ordem, id")]
        ids = {q["id"] for q in ficaram}
        usados = {q["texto_id"] for q in ficaram if q["texto_id"]}
        textos = {r["id"]: dict(r) for r in antigo.execute("SELECT id, html, figs, rec FROM textos") if r["id"] in usados}
        irmas = defaultdict(list)  # texto antigo -> questões dele que já entraram
        for r in antigo.execute("SELECT id, texto_id FROM questoes WHERE original = 0 AND texto_id IS NOT NULL"):
            if r["texto_id"] in usados:
                irmas[r["texto_id"]].append(r["id"])
        aparicoes = [tuple(r) for r in antigo.execute("SELECT questao_id, prova_id, numero FROM aparicoes") if r[0] in ids]
        com_outras = {r[0] for r in antigo.execute(
            "SELECT DISTINCT a.prova_id FROM aparicoes a JOIN questoes q ON q.id = a.questao_id WHERE q.original = 0")}  # fmt: skip

    if _questoes_daqui(con, ids):
        raise ErroDeUso(
            "As questões que tinham ficado de fora já foram trazidas para estes dados.",
            preservado="Nada mudou.",
            fazer="Não é preciso trazer de novo.",
            codigo="anterior",
        )
    prova_de = _provas_daqui(con)
    # Prova antiga que falta aqui: se ela tinha outras questões, quem a tirou foi você, e ela continua
    # de fora. Se não tinha (todas estragadas), ela é criada agora.
    apagadas = {pid for _, pid, _ in aparicoes if pid not in prova_de and pid in com_outras}
    criar = sorted({pid for _, pid, _ in aparicoes if pid not in prova_de and pid not in com_outras})
    onde = defaultdict(list)
    for qid, pid, numero in aparicoes:
        if pid not in apagadas:
            onde[qid].append((pid, numero))
    ficaram = [q for q in ficaram if onde[q["id"]]]

    pdf_de = {pid: p["pdf"] for pid, p in provas_antigas.items()}
    texto_irma = {}
    for tid, lista in irmas.items():
        for codigo, texto in _questoes_daqui(con, lista).values():
            if texto:
                texto_irma[tid] = texto
                break
    novos_textos = {tid: t for tid, t in textos.items() if tid not in texto_irma}
    pdf_do_texto = {q["texto_id"]: pdf_de[q["prova_id"]] for q in ficaram if q["texto_id"]}

    pedidos = set()
    for q in ficaram:
        pedidos.update((pdf_de[q["prova_id"]], r) for r in _regioes(q["rec"]))
    for tid, t in novos_textos.items():
        if tid in pdf_do_texto:
            regioes = _regioes(t["rec"]) if _ILEGIVEL.search(t["html"] or "") else []
            pedidos.update((pdf_do_texto[tid], r) for r in regioes + _regioes(t["figs"]))
    recortes = anterior.recortar_todas(pasta, projeto, pedidos, lambda p, m: avisar(0.05 + 0.6 * p, m))

    def imagens_de(pdf, regioes):
        nomes = [recortes.get((pdf, r)) for r in regioes]
        return None if not nomes or None in nomes else nomes

    avisar(0.66, "Gravando")
    resumo = {"questoes": 0, "provas_criadas": 0, "classificadas": 0, "na_fila": 0, "comentarios": 0,
              "imagens": len({n for n in recortes.values() if n}), "sem_recorte": 0,
              "de_provas_que_voce_tirou": len(ids) - len(ficaram)}  # fmt: skip
    momento = carimbo()
    novas = []
    with gravacao(con):
        parte_de = {}
        for pid in criar:
            p = provas_antigas[pid]
            prova_de[pid] = provas.criar(con, anterior.dados_da_prova(p),
                                         p["gab_tipo"] if p["gab_tipo"] in ("preliminar", "definitivo") else "sem",
                                         conferida=False, externa=f"{PREFIXO}{pid}")  # fmt: skip
            resumo["provas_criadas"] += 1

        def parte(pid):
            if pid not in parte_de:
                nome = anterior.PARTES.get(provas_antigas[pid]["parte"])
                achada = nome and con.execute("SELECT id FROM parte WHERE prova = ? AND nome = ?", (prova_de[pid], nome)).fetchone()
                if nome and not achada:
                    achada = [con.execute("INSERT INTO parte (prova, nome, ordem) VALUES (?, ?, 1)", (prova_de[pid], nome)).lastrowid]
                parte_de[pid] = achada[0] if achada else None
            return parte_de[pid]

        def no_de(q):
            materia = materias.get(q["materia_id"])
            if not materia or materia == anterior.SEM_MATERIA or (q["confianca"] or 0) < anterior.LIMIAR:
                return None
            no = arvore.garantir(con, None, materia)[0]
            assunto = assuntos.get(q["assunto_id"])
            return arvore.garantir(con, no, assunto)[0] if assunto else no

        # Textos que só as questões estragadas usavam
        texto_de = dict(texto_irma)
        for tid, t in novos_textos.items():
            if tid not in pdf_do_texto:
                continue
            pdf = pdf_do_texto[tid]
            if _ILEGIVEL.search(t["html"] or "") and _regioes(t["rec"]):
                imagens = imagens_de(pdf, _regioes(t["rec"]))
                conteudo = None if imagens is None else _com_recorte(limpo(anterior.texto_de_html(t["html"])), len(imagens))
                descricao = DESCRICAO_DO_RECORTE
            else:
                imagens = imagens_de(pdf, _regioes(t["figs"])) if _regioes(t["figs"]) else []
                conteudo = None if imagens is None else anterior._figuras_usadas(anterior.texto_de_html(t["html"]), len(imagens))
                descricao = anterior.DESCRICAO_DA_IMAGEM
            if imagens is None:
                continue
            novo = con.execute("INSERT INTO texto_associado (conteudo) VALUES (?)", (conteudo,)).lastrowid
            con.executemany(
                "INSERT INTO imagem (arquivo, descricao, lugar, texto, ordem) VALUES (?, ?, 'texto', ?, ?)",
                [(nome, descricao, novo, n) for n, nome in enumerate(imagens)],
            )
            texto_de[tid] = novo

        for n, q in enumerate(ficaram, 1):
            if n % 500 == 0:
                avisar(0.66 + 0.3 * n / len(ficaram), f"Gravando as questões: {n} de {len(ficaram)}")
            imagens = imagens_de(pdf_de[q["prova_id"]], _regioes(q["rec"]))
            if imagens is None or (q["texto_id"] and q["texto_id"] not in texto_de):
                resumo["sem_recorte"] += 1
                continue
            tipo = anterior.TIPOS[q["tipo"]]
            anulada = q["gabarito"] == "X" or bool(q["anulada"])
            resposta = None if anulada else (q["gabarito"] or None)
            enunciado = _com_recorte(limpo(anterior.texto_de_html(q["enunciado"])), len(imagens))
            alternativas = []
            if tipo == "multipla":
                alternativas = [limpo(anterior.texto_de_html(a)) or NO_RECORTE for a in json.loads(q["alts"] or "[]")]
                quantas = max(len(alternativas), q["nalt"] or 0, LETRAS.index(resposta) + 1 if resposta and resposta in LETRAS else 0) or 5
                alternativas = (alternativas + [NO_RECORTE] * len(LETRAS))[: min(quantas, len(LETRAS))]
            no = no_de(q)
            codigo = con.execute(
                "INSERT INTO questao (tipo, origem, enunciado, resposta, situacao, no, texto, impressao,"
                " criada_em, alterada_em, externa) VALUES (?, 'prova', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (tipo, enunciado, resposta, "anulada" if anulada else "valida", no, texto_de.get(q["texto_id"]),
                 impressao(tipo, enunciado, alternativas), momento, momento, f"{PREFIXO}{q['id']}"),
            ).lastrowid  # fmt: skip
            novas.append(codigo)
            resumo["questoes"] += 1
            resumo["classificadas" if no else "na_fila"] += 1
            con.executemany(
                "INSERT INTO alternativa (questao, letra, texto) VALUES (?, ?, ?)",
                [(codigo, letra, a) for letra, a in zip(LETRAS, alternativas)],
            )
            con.executemany(
                "INSERT INTO imagem (arquivo, descricao, lugar, questao, ordem) VALUES (?, ?, 'enunciado', ?, ?)",
                [(nome, DESCRICAO_DO_RECORTE, codigo, k) for k, nome in enumerate(imagens)],
            )
            comentario = anterior.texto_de_html(q["comentario"])
            if comentario:
                con.execute(
                    "INSERT INTO comentario (questao, texto, alterada_em) VALUES (?, ?, ?)",
                    (codigo, "**Justificativa oficial da banca**\n" + comentario, momento),
                )
                resumo["comentarios"] += 1
            con.executemany(
                "INSERT OR IGNORE INTO questao_prova (prova, questao, parte, numero, ordem) VALUES (?, ?, ?, ?, ?)",
                [(prova_de[pid], codigo, parte(pid), numero, numero) for pid, numero in onde[q["id"]]],
            )
        # Prova criada que acabou sem nenhuma questão (recorte falhou) não fica.
        for pid in criar:
            if not con.execute("SELECT 1 FROM questao_prova WHERE prova = ? LIMIT 1", (prova_de[pid],)).fetchone():
                con.execute("DELETE FROM prova WHERE id = ?", (prova_de[pid],))
                resumo["provas_criadas"] -= 1
        avisar(0.97, "Arrumando a fila")
        referencias.refazer(con, novas)
    avisar(1, "Pronto")
    return resumo


def _com_recorte(texto, quantos):
    """O recorte (ou os recortes, quando a questão passa de uma coluna para outra) vem primeiro."""
    marcas_ = "\n".join(f"[figura {n}]" for n in range(1, quantos + 1))
    return f"{marcas_}\n{texto}".strip()


# 2. As figuras que faltaram


def _figuras_da_prova(caminho):
    """Figuras da prova achadas pelo leitor novo, sem rótulos ("Questão 12") e sem enfeites pequenos."""
    import pymupdf

    from programa.regras import pdf

    documento = pymupdf.open(caminho)
    leitura = pdf.ler(documento)
    palavras = {n: pagina.get_text("words") for n, pagina in enumerate(documento)}
    largura = {n: pagina.rect.width for n, pagina in enumerate(documento)}

    def rotulo(f):
        return any(re.match(r"(?i)quest[ãa]o", w[4]) and pymupdf.Rect(w[:4]).intersects(f.retangulo) for w in palavras[f.pagina])

    figuras = [f for f in leitura.itens
               if f.figura and f.x1 - f.x0 >= MENOR_FIGURA[0] and f.y1 - f.y0 >= MENOR_FIGURA[1] and not rotulo(f)]  # fmt: skip
    return figuras, largura


PERTO_DO_TEXTO = 40  # pontos entre o fim da figura e o começo da região do texto que ela abre


def achar_figuras(trabalho):
    """Para uma prova: {chave: [(região da figura, dentro, antes, dona)]}.

    Cada busca tem as regiões próprias (da questão, ou do texto) e, para um texto, o começo das
    questões dele. A figura nova vale se está dentro de uma dessas regiões ou logo acima dela, entre
    ela e a região anterior da mesma coluna. A continuação de uma questão (outra coluna ou página)
    não entra: ali costuma estar a figura do grupo seguinte.

    A figura que o projeto anterior já recortou (`dona`: quem a mostra) só vale para um texto, e só
    se fica logo acima de uma região do texto: o projeto anterior costumava prender a figura de um
    texto à última questão do grupo anterior.

    `dentro`: dentro da própria região (não só acima). `antes`: antes do texto, ou abrindo a região dele.
    """
    import pymupdf

    caminho, regioes_da_prova, procurar, mostradas = trabalho
    try:
        figuras, largura = _figuras_da_prova(caminho)
    except Exception:  # PDF estragado: a prova fica como está
        return {}
    if not figuras:
        return {}
    mostradas = [(r[0], pymupdf.Rect(r[1:]), dona) for r, dona in mostradas]

    def dona_de(f):
        for pagina, r, dona in mostradas:
            if pagina == f.pagina and (f.retangulo & r).get_area() > 0.5 * f.retangulo.get_area():
                return dona
        return None

    def coluna(pagina, x0, x1):
        meio = largura.get(pagina, 595) / 2
        return 0 if x1 <= meio + 6 else 1 if x0 >= meio - 6 else -1

    def ordem(pagina, x0, x1, y):
        return (pagina, max(coluna(pagina, x0, x1), 0), y)

    def maior_parte(f, retangulo, parte=0.6):
        return (f.retangulo & retangulo).get_area() > parte * f.retangulo.get_area()

    def logo_acima(f, regiao):
        pagina, x0, y0, x1, y1 = regiao
        return (f.pagina == pagina and f.x0 < x1 and x0 < f.x1 and coluna(pagina, f.x0, f.x1) in (coluna(pagina, x0, x1), -1)
                and f.y1 <= y0 + 4 and y0 - f.y1 <= PERTO_DO_TEXTO)  # fmt: skip

    def abre(f, regiao):
        pagina, x0, y0, x1, y1 = regiao
        return f.pagina == pagina and f.y0 <= y0 + 8 and maior_parte(f, pymupdf.Rect(x0 - 10, y0 - 2, x1 + 10, y1 + 2))

    achadas = {}
    for chave, proprias, das_questoes in procurar:
        primeira = ordem(proprias[0][0], proprias[0][1], proprias[0][3], proprias[0][2] + 4)
        for f in figuras:
            regiao_da_figura = [f.pagina, round(f.x0, 1), round(f.y0, 1), round(f.x1, 1), round(f.y1, 1)]
            dona = dona_de(f)
            if dona is not None:
                if chave[0] == "texto" and dona[0] == "questao" and any(logo_acima(f, r) for r in proprias):
                    achadas.setdefault(chave, []).append((regiao_da_figura, False, True, dona))
                continue
            for k, regiao in enumerate(proprias + das_questoes):
                pagina, x0, y0, x1, y1 = regiao
                if f.pagina != pagina:
                    continue
                lado = coluna(pagina, x0, x1)
                acima = [r[4] for r in regioes_da_prova
                         if r[0] == pagina and coluna(pagina, r[1], r[3]) == lado and r[4] <= y0 + 2 and list(r) != list(regiao)]  # fmt: skip
                if maior_parte(f, pymupdf.Rect(x0 - 10, (max(acima) if acima else 0) - 2, x1 + 10, y1 + 2)):
                    dentro = maior_parte(f, pymupdf.Rect(x0 - 10, y0 - 2, x1 + 10, y1 + 2))
                    antes = k < len(proprias) and (ordem(f.pagina, f.x0, f.x1, f.y1) <= primeira or abre(f, regiao))
                    achadas.setdefault(chave, []).append((regiao_da_figura, dentro, antes, None))
                    break
    for chave in achadas:
        achadas[chave].sort(key=lambda a: (not a[2], ordem(a[0][0], a[0][1], a[0][3], a[0][2])))
    return achadas


def trazer_figuras_que_faltaram(con, pasta, projeto, avisar=_calado, processos=4):
    """Põe nas questões e textos já trazidos as figuras que o projeto anterior não recortou.

    A figura que fica dentro da região da questão que a cita é dela. As outras figuras perto de um
    texto, ou das questões dele, vão para o texto, que aparece com todas as questões dele.

    Muitas figuras de um texto o projeto anterior prendeu a uma questão só (em geral a última do
    grupo anterior): as questões do texto ficavam sem ela. Quando a figura fica logo acima do texto
    e o próprio texto cita uma figura (ou duas ou mais questões dele citam), ela entra no texto.
    Se estava presa a uma questão do mesmo texto, sai dela, a não ser que você tenha mudado a
    questão: aí tudo fica como está. A questão de outro grupo não muda.
    """
    _exigir_o_projeto_ja_trazido(con)
    with closing(anterior.abrir_antigo(projeto)) as antigo:
        pdf_de = {r["id"]: r["pdf"] for r in antigo.execute("SELECT id, pdf FROM provas")}
        questoes_ = [dict(r) for r in antigo.execute(
            """SELECT q.id, q.prova_id, q.texto_id, q.rec, q.figs, q.alt_figs, q.enunciado, q.alts, q.original,
                      t.html AS t_html, t.figs AS t_figs, t.rec AS t_rec
               FROM questoes q LEFT JOIN textos t ON t.id = q.texto_id ORDER BY q.prova_id, q.numero""")]  # fmt: skip
    por_prova = defaultdict(lambda: {"regioes": [], "procurar": {}, "mostradas": []})
    citam = defaultdict(int)  # texto -> quantas questões dele citam uma figura (o próprio texto conta 2)
    for q in questoes_:
        dados = por_prova[q["prova_id"]]
        dados["regioes"] += [json.loads(r) for r in _regioes(q["rec"]) + _regioes(q["t_rec"])]
        figs = _regioes(q["figs"])
        dados["mostradas"] += [(json.loads(r), ("questao", q["id"], k, len(figs))) for k, r in enumerate(figs)]
        outras = _regioes(q["alt_figs"]) + _regioes(q["t_figs"]) + (_regioes(q["rec"]) if q["original"] else [])
        dados["mostradas"] += [(json.loads(r), ("outra",)) for r in outras]
        if q["texto_id"]:
            citam[q["texto_id"]] += bool(CITA_FIGURA.search(anterior.texto_de_html(q["enunciado"])))
    for q in questoes_:
        if q["texto_id"] and CITA_FIGURA.search(anterior.texto_de_html(q["t_html"])):
            citam[q["texto_id"]] = max(citam[q["texto_id"]], 2)
    for q in questoes_:
        dados = por_prova[q["prova_id"]]
        if q["original"] or _regioes(q["figs"]) or _regioes(q["alt_figs"]) or _regioes(q["t_figs"]):
            continue
        cita_a_questao = CITA_FIGURA.search(anterior.texto_de_html(q["enunciado"]))
        if q["texto_id"] and _regioes(q["t_rec"]) and (citam[q["texto_id"]] or cita_a_questao):
            dados["procurar"].setdefault(("texto", q["texto_id"]), ([json.loads(r) for r in _regioes(q["t_rec"])], []))
        if cita_a_questao and _regioes(q["rec"]):
            dados["procurar"][("questao", q["id"])] = ([json.loads(r) for r in _regioes(q["rec"])], [])
    for q in questoes_:  # o texto também é procurado no começo das questões dele
        chave = ("texto", q["texto_id"])
        procurar = por_prova[q["prova_id"]]["procurar"]
        if chave in procurar and not q["original"] and _regioes(q["rec"]):
            procurar[chave][1].append(json.loads(_regioes(q["rec"])[0]))
    trabalhos = [(pid, (Path(projeto) / "dados" / pdf_de[pid], d["regioes"],
                        [(chave, *regioes) for chave, regioes in d["procurar"].items()], d["mostradas"]))
                 for pid, d in por_prova.items() if d["procurar"] and pid in pdf_de]  # fmt: skip

    achadas, pdf_da_chave = {}, {}
    avisar(0, f"Procurando figuras em {len(trabalhos)} provas")
    with ProcessPoolExecutor(processos) as grupo:
        for n, ((pid, _), resultado) in enumerate(zip(trabalhos, grupo.map(achar_figuras, [t for _, t in trabalhos])), 1):
            for chave, figuras in resultado.items():
                if chave not in achadas:
                    achadas[chave] = figuras
                    pdf_da_chave[chave] = pdf_de[pid]
            if n % 20 == 0 or n == len(trabalhos):
                avisar(0.6 * n / len(trabalhos), f"Procurando figuras: {n} de {len(trabalhos)} provas")

    # Quem fica com cada figura: a questão, se a figura está dentro dela e é nova; senão, o texto.
    texto_da_questao = {q["id"]: q["texto_id"] for q in questoes_}
    da_questao = set()
    for chave in [c for c in achadas if c[0] == "questao"]:
        tem_texto = ("texto", texto_da_questao.get(chave[1])) in achadas
        achadas[chave] = [f for f in achadas[chave] if f[3] is None and (f[1] or not tem_texto)]
        da_questao.update(tuple(f[0]) for f in achadas[chave])
    for chave in list(achadas):
        if chave[0] == "texto":
            achadas[chave] = [f for f in achadas[chave] if tuple(f[0]) not in da_questao and (
                f[3] is None or (citam[chave[1]] >= 2 and (texto_da_questao.get(f[3][1]) != chave[1] or f[3][3] == 1)))]  # fmt: skip
        if not achadas[chave]:
            del achadas[chave]

    pedidos = {(pdf_da_chave[c], json.dumps(_folga(f[0]))) for c, figuras in achadas.items() for f in figuras}
    recortes = anterior.recortar_todas(pasta, projeto, pedidos, lambda p, m: avisar(0.6 + 0.3 * p, m))
    resumo = {"questoes": 0, "textos": 0, "imagens": 0, "passaram_para_o_texto": 0}
    avisar(0.92, "Gravando")
    with gravacao(con):
        donas = {f[3][1] for figuras in achadas.values() for f in figuras if f[3] and texto_da_questao.get(f[3][1]) is not None}
        questao_daqui = _questoes_daqui(con, {c[1] for c in achadas if c[0] == "questao"} | donas | set(
            q for q, t in texto_da_questao.items() if (("texto", t) in achadas)))  # fmt: skip
        texto_daqui = {}
        for qid, (codigo, texto) in questao_daqui.items():
            if texto and texto_da_questao.get(qid):
                texto_daqui.setdefault(texto_da_questao[qid], texto)

        def tirar_da_questao(qid):
            """A figura sai da questão do texto que a prendia. Só se a questão está como veio."""
            achado = questao_daqui.get(qid)
            if achado is None:
                return None
            q = con.execute("SELECT tipo, enunciado, criada_em, alterada_em FROM questao WHERE codigo = ?", (achado[0],)).fetchone()
            imagens = con.execute("SELECT id, lugar FROM imagem WHERE questao = ?", (achado[0],)).fetchall()
            linhas = q["enunciado"].split("\n")
            if q["alterada_em"] != q["criada_em"] or [i["lugar"] for i in imagens] != ["enunciado"] or linhas.count("[figura 1]") != 1:
                return None
            return achado[0], imagens[0]["id"], q["tipo"], "\n".join(x for x in linhas if x != "[figura 1]").strip()

        for chave, figuras in sorted(achadas.items(), key=lambda c: (c[0][0], c[0][1])):
            mudancas = []
            if chave[0] == "texto":
                alvo = texto_daqui.get(chave[1])
                if alvo is None or con.execute("SELECT 1 FROM imagem WHERE texto = ?", (alvo,)).fetchone():
                    continue
                mantidas = []
                for f in figuras:
                    if f[3] and texto_da_questao.get(f[3][1]) == chave[1]:
                        mudanca = tirar_da_questao(f[3][1])
                        if mudanca is None:
                            continue
                        if mudanca[0] not in [m[0] for m in mudancas]:
                            mudancas.append(mudanca)
                    mantidas.append(f)
                figuras = mantidas
            nomes = [recortes.get((pdf_da_chave[chave], json.dumps(_folga(f[0])))) for f in figuras]
            if not figuras or None in nomes:
                continue
            antes = sum(1 for f in figuras if f[2])  # as que vêm antes do texto ganham a marca no alto
            if chave[0] == "texto":
                for codigo, imagem, tipo, enunciado in mudancas:
                    con.execute("DELETE FROM imagem WHERE id = ?", (imagem,))
                    alternativas = [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigo,))]
                    con.execute("UPDATE questao SET enunciado = ?, impressao = ? WHERE codigo = ?",
                                (enunciado, impressao(tipo, enunciado, alternativas), codigo))  # fmt: skip
                    resumo["passaram_para_o_texto"] += 1
                if antes:
                    conteudo = con.execute("SELECT conteudo FROM texto_associado WHERE id = ?", (alvo,)).fetchone()[0]
                    con.execute("UPDATE texto_associado SET conteudo = ? WHERE id = ?", (_com_recorte(conteudo, antes), alvo))
                con.executemany(
                    "INSERT INTO imagem (arquivo, descricao, lugar, texto, ordem) VALUES (?, ?, 'texto', ?, ?)",
                    [(nome, anterior.DESCRICAO_DA_IMAGEM, alvo, k) for k, nome in enumerate(nomes)],
                )
                resumo["textos"] += 1
            else:
                achado = questao_daqui.get(chave[1])
                if achado is None or con.execute("SELECT 1 FROM imagem WHERE questao = ?", (achado[0],)).fetchone():
                    continue
                codigo = achado[0]
                if antes:
                    q = con.execute("SELECT tipo, enunciado FROM questao WHERE codigo = ?", (codigo,)).fetchone()
                    alternativas = [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigo,))]
                    enunciado = _com_recorte(q["enunciado"], antes)
                    con.execute("UPDATE questao SET enunciado = ?, impressao = ? WHERE codigo = ?",
                                (enunciado, impressao(q["tipo"], enunciado, alternativas), codigo))  # fmt: skip
                con.executemany(
                    "INSERT INTO imagem (arquivo, descricao, lugar, questao, ordem) VALUES (?, ?, 'enunciado', ?, ?)",
                    [(nome, anterior.DESCRICAO_DA_IMAGEM, codigo, k) for k, nome in enumerate(nomes)],
                )
                resumo["questoes"] += 1
            resumo["imagens"] += len(nomes)
    avisar(1, "Pronto")
    return resumo


def _folga(regiao, pontos=3):
    pagina, x0, y0, x1, y1 = regiao
    return [pagina, round(max(0, x0 - pontos), 1), round(max(0, y0 - pontos), 1), round(x1 + pontos, 1), round(y1 + pontos, 1)]
