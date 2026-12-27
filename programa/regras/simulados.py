"""Simulado com tempo e nota (paginas/simulado-com-tempo.md).

O simulado guarda a lista fixa de questões do momento em que foi criado, as partes (valor por questão e
mínimo), o tempo e a forma de pontuar. Cada vez que é feito é uma tentativa. As marcas da tentativa não
são respostas: nada entra no histórico antes da entrega. Na entrega, cada questão marcada vira uma
resposta comum (origem "simulado", fora de cadernos), com o tempo dela; as em branco não viram nada.

O tempo vale pelo relógio do programa. A tela manda um sinal a cada poucos segundos. Sem sinal por mais
de LIMITE_SEM_SINAL segundos (programa ou janela fechados), a tentativa fica interrompida: o tempo para no
último sinal, e o resultado registra a interrupção.
"""

import json
import random
import time

from programa.regras import cadernos, filtro, questoes, respostas
from programa.regras.banco import gravacao, marcas
from programa.regras.erros import ErroDeUso, NaoEncontrado
from programa.regras.estatisticas import _Arvore
from programa.regras.tempo import carimbo

TEMPO_MINIMO, TEMPO_MAXIMO = 60, 10 * 3600
MINUTOS_POR_QUESTAO = 3
LIMITE_SEM_SINAL = 30
AVISOS = (600, 60)  # últimos 10 minutos e último minuto, uma vez cada
MAXIMO_DO_FILTRO = 300  # PROVISORIO: ver DUVIDAS #45
PADRAO_DO_FILTRO = 60
PONTUACOES = ("normal", "liquida")
_NOME_UNICO = "Questões"


def relogio():
    return time.time()


# Preparação


def _origem(con, origem):
    """Nome sugerido e as questões da origem, na ordem dela: [(codigo, nome da parte, ordem da parte)]."""
    if not isinstance(origem, dict) or origem.get("tipo") not in ("prova", "caderno", "filtro"):
        raise ErroDeUso("A origem do simulado não é válida.", codigo="origem")
    tipo = origem["tipo"]
    if tipo == "prova":
        p = con.execute("SELECT * FROM prova WHERE id = ? AND excluida_em IS NULL", (origem.get("prova"),)).fetchone()
        if not p:
            raise NaoEncontrado("Esta prova")
        linhas = [
            (r["questao"], r["parte"] or _NOME_UNICO, r["ordem"] if r["ordem"] is not None else 10**6)
            for r in con.execute(
                """SELECT qp.questao, pa.nome AS parte, pa.ordem FROM questao_prova qp
                   LEFT JOIN parte pa ON pa.id = qp.parte WHERE qp.prova = ? ORDER BY qp.ordem""",
                (p["id"],),
            )
        ]
        return f"{p['nome']} · {p['banca']} · {p['ano']}", linhas
    if tipo == "caderno":
        c = cadernos.obter(con, origem.get("caderno"))
        linhas = [(r[0], _NOME_UNICO, 0) for r in con.execute(
            "SELECT questao FROM caderno_item WHERE caderno = ? ORDER BY ordem", (c["id"],))]
        return f"Simulado de {c['nome']}", linhas
    codigos = filtro.codigos(con, origem.get("criterios") or {})
    return "Simulado do filtro", [(c, _NOME_UNICO, 0) for c in codigos]


def _separar(con, linhas):
    """Divide em válidas (com gabarito ou anuladas) e as deixadas de fora, com o motivo."""
    if not linhas:
        return [], {"sem_gabarito": 0, "discursivas": 0}
    dados = {}
    codigos = [l[0] for l in linhas]
    for i in range(0, len(codigos), 900):
        lote = codigos[i:i + 900]
        for r in con.execute(f"SELECT codigo, tipo, resposta, situacao FROM questao WHERE codigo IN ({marcas(lote)})", lote):
            dados[r["codigo"]] = r
    validas, fora = [], {"sem_gabarito": 0, "discursivas": 0}
    for linha in linhas:
        q = dados.get(linha[0])
        if q is None:
            continue
        if q["tipo"] == "discursiva":
            fora["discursivas"] += 1
        elif q["resposta"] is None and q["situacao"] != "anulada":
            fora["sem_gabarito"] += 1
        else:
            validas.append(linha)
    return validas, fora


def _partes(validas):
    nomes = {}
    for _, nome, ordem in validas:
        if nome not in nomes:
            nomes[nome] = {"nome": nome, "ordem": ordem, "questoes": 0}
        nomes[nome]["questoes"] += 1
    return sorted(nomes.values(), key=lambda p: (p["ordem"], p["nome"]))


def _quantidade(origem, total):
    if origem.get("tipo") != "filtro":
        return total
    pedida = origem.get("quantidade")
    if pedida is None:
        return min(total, PADRAO_DO_FILTRO)
    if type(pedida) is not int or not 1 <= pedida <= MAXIMO_DO_FILTRO:
        raise ErroDeUso(f"O simulado do filtro vai de 1 a {MAXIMO_DO_FILTRO} questões.", codigo="quantidade", campos=["quantidade"])
    return min(total, pedida)


def preparacao(con, origem):
    """O que a tela de preparação mostra antes de criar: nome, partes, quantas ficam de fora e o tempo sugerido."""
    nome, linhas = _origem(con, origem)
    validas, fora = _separar(con, linhas)
    n = _quantidade(origem, len(validas))
    partes = _partes(validas) if origem["tipo"] != "filtro" else [{"nome": _NOME_UNICO, "ordem": 0, "questoes": n}]
    return {
        "nome": nome, "questoes": n, "disponiveis": len(validas), "fora": fora, "partes": partes,
        "tempo_sugerido": max(TEMPO_MINIMO, min(TEMPO_MAXIMO, n * MINUTOS_POR_QUESTAO * 60)),
        "maximo_do_filtro": MAXIMO_DO_FILTRO if origem["tipo"] == "filtro" else None,
        "em_andamento": _aberta_agora(con),
    }


def _aberta_agora(con):
    """A tentativa em andamento (para a preparação avisar antes de criar outro), com o tempo em dia."""
    aberta = em_andamento(con)
    if aberta:
        _atualizar(con, aberta)
        aberta = em_andamento(con)
    if not aberta:
        return None
    r = con.execute("SELECT t.id, s.nome FROM tentativa t JOIN simulado s ON s.id = t.simulado WHERE t.id = ?", (aberta,)).fetchone()
    return {"tentativa": r["id"], "nome": r["nome"]}


def criar(con, origem, nome, tempo, pontuacao="normal", anuladas_pontuam=True, pausa=False, partes=None):
    """Cria o simulado com a lista fixa de questões. `tempo` em segundos. `partes`: [{valor, minimo}] na
    ordem das partes da preparação."""
    nome = nome.strip() if isinstance(nome, str) else ""
    if not nome:
        raise ErroDeUso("Dê um nome ao simulado.", codigo="nome", campos=["nome"])
    if len(nome) > 120:
        raise ErroDeUso("O nome vai até 120 letras.", codigo="nome", campos=["nome"])
    if type(tempo) is not int or not TEMPO_MINIMO <= tempo <= TEMPO_MAXIMO:
        raise ErroDeUso("O tempo vai de 1 minuto a 10 horas.", codigo="tempo", campos=["tempo"])
    if pontuacao not in PONTUACOES:
        raise ErroDeUso("Esta forma de pontuar não existe.", codigo="pontuacao")
    _, linhas = _origem(con, origem)
    validas, fora = _separar(con, linhas)
    if not validas:
        raise ErroDeUso("Não há questão que possa entrar no simulado.",
                        fazer="Questões sem gabarito e discursivas ficam de fora. Escolha outra origem.", codigo="vazio")
    n = _quantidade(origem, len(validas))
    if n < len(validas):
        validas = [validas[i] for i in sorted(random.sample(range(len(validas)), n))]
    if origem["tipo"] == "filtro":
        validas = [(c, _NOME_UNICO, 0) for c, _, _ in validas]
    lista_de_partes = _partes(validas)
    partes = partes or []
    if not isinstance(partes, list) or len(partes) > len(lista_de_partes):
        raise ErroDeUso("As regras das partes não são válidas.", codigo="partes")
    with gravacao(con):
        simulado = con.execute(
            "INSERT INTO simulado (nome, origem, tempo, pontuacao, anuladas_pontuam, pausa, fora, criado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (nome, json.dumps(origem, ensure_ascii=False), tempo, pontuacao, int(bool(anuladas_pontuam)), int(bool(pausa)),
             json.dumps(fora), carimbo()),
        ).lastrowid
        ids = {}
        for i, parte in enumerate(lista_de_partes):
            regra = partes[i] if i < len(partes) and isinstance(partes[i], dict) else {}
            valor, minimo = regra.get("valor", 1), regra.get("minimo")
            if type(valor) not in (int, float) or not 0 < valor <= 100:
                raise ErroDeUso(f"O valor por questão da parte “{parte['nome']}” vai de 0,1 a 100.", codigo="valor")
            if minimo is not None and (type(minimo) not in (int, float) or not 0 <= minimo <= 100):
                raise ErroDeUso(f"O mínimo da parte “{parte['nome']}” vai de 0% a 100%.", codigo="minimo")
            ids[parte["nome"]] = con.execute(
                "INSERT INTO simulado_parte (simulado, ordem, nome, valor, minimo) VALUES (?, ?, ?, ?, ?)",
                (simulado, i, parte["nome"], valor, minimo),
            ).lastrowid
        con.executemany(
            "INSERT INTO simulado_questao (simulado, posicao, questao, parte) VALUES (?, ?, ?, ?)",
            [(simulado, i, c, ids[nome_da_parte]) for i, (c, nome_da_parte, _) in enumerate(validas)],
        )
    return simulado


def obter(con, simulado):
    s = con.execute("SELECT * FROM simulado WHERE id = ?", (simulado,)).fetchone()
    if not s:
        raise NaoEncontrado("Este simulado")
    return s


def _tentativa(con, tentativa):
    t = con.execute("SELECT * FROM tentativa WHERE id = ?", (tentativa,)).fetchone()
    if not t:
        raise NaoEncontrado("Esta tentativa")
    return t


def em_andamento(con):
    """A tentativa não entregue, se houver (só uma por vez)."""
    linha = con.execute("SELECT id FROM tentativa WHERE entregue_em IS NULL").fetchone()
    return linha[0] if linha else None


# Tempo


def _andar(con, t, agora):
    """Leva o tempo da tentativa até agora: desconta do restante e soma na questão aberta. Sem sinal há mais
    de LIMITE_SEM_SINAL segundos, a tentativa fica interrompida e o tempo para no último sinal."""
    if t["entregue_em"] or not t["correndo"]:
        return t
    passou = max(0.0, agora - t["sinal_em"])
    if passou > LIMITE_SEM_SINAL:
        con.execute("UPDATE tentativa SET correndo = 0, interrompida = interrompida + 1, sinal_em = NULL WHERE id = ?", (t["id"],))
    else:
        passou = min(passou, t["restante"])
        codigo = _codigo_na(con, t["simulado"], t["posicao"])
        if codigo is not None and passou:
            con.execute(
                """INSERT INTO tentativa_marca (tentativa, questao, tempo) VALUES (?, ?, ?)
                   ON CONFLICT (tentativa, questao) DO UPDATE SET tempo = tempo + excluded.tempo""",
                (t["id"], codigo, passou),
            )
        con.execute("UPDATE tentativa SET restante = max(0, restante - ?), sinal_em = ? WHERE id = ?", (passou, agora, t["id"]))
    return _tentativa(con, t["id"])


def _codigo_na(con, simulado, posicao):
    # Pela ordem, e não pelo número gravado: uma questão apagada de vez no meio não deixa buraco.
    if type(posicao) is not int or posicao < 0:
        return None
    linha = con.execute("SELECT questao FROM simulado_questao WHERE simulado = ? ORDER BY posicao LIMIT 1 OFFSET ?", (simulado, posicao)).fetchone()
    return linha[0] if linha else None


def _atualizar(con, tentativa, agora=None):
    """Tentativa com o tempo em dia. Tempo zerado entrega sozinha (critério 3)."""
    agora = relogio() if agora is None else agora
    with gravacao(con):
        t = _andar(con, _tentativa(con, tentativa), agora)
        if not t["entregue_em"] and t["restante"] <= 0:
            _entregar(con, t, automatica=True)
            t = _tentativa(con, tentativa)
    return t


def comecar(con, simulado, agora=None):
    """Começa uma tentativa nova, em branco (também para refazer). Só uma por vez."""
    s = obter(con, simulado)
    agora = relogio() if agora is None else agora
    aberta = em_andamento(con)
    if aberta:
        _atualizar(con, aberta, agora)
        aberta = em_andamento(con)
    if aberta:
        outro = con.execute("SELECT s.id, s.nome FROM tentativa t JOIN simulado s ON s.id = t.simulado WHERE t.id = ?", (aberta,)).fetchone()
        raise ErroDeUso(f"O simulado “{outro['nome']}” ainda está em andamento.",
                        fazer="Retome e entregue esse simulado, ou abandone-o, antes de começar outro.",
                        codigo="simulado_em_andamento", campos=[str(aberta)])
    if not con.execute("SELECT 1 FROM simulado_questao WHERE simulado = ?", (simulado,)).fetchone():
        raise ErroDeUso("Este simulado não tem questões.", codigo="vazio")
    with gravacao(con):
        numero = con.execute("SELECT COALESCE(max(numero), 0) + 1 FROM tentativa WHERE simulado = ?", (simulado,)).fetchone()[0]
        return con.execute(
            "INSERT INTO tentativa (simulado, numero, comecada_em, restante, sinal_em, correndo) VALUES (?, ?, ?, ?, ?, 1)",
            (simulado, numero, carimbo(), float(s["tempo"]), agora),
        ).lastrowid


def sinal(con, tentativa, posicao=None, agora=None):
    """A tela avisa que continua aberta (e em que questão está). Devolve o estado, com os avisos de tempo
    que ainda não foram dados."""
    agora = relogio() if agora is None else agora
    t = _atualizar(con, tentativa, agora)
    if posicao is not None and not t["entregue_em"]:
        total = con.execute("SELECT count(*) FROM simulado_questao WHERE simulado = ?", (t["simulado"],)).fetchone()[0]
        if type(posicao) is not int or not 0 <= posicao < total:
            raise ErroDeUso("Esta questão não existe no simulado.", codigo="posicao")
        with gravacao(con):
            con.execute("UPDATE tentativa SET posicao = ? WHERE id = ?", (posicao, tentativa))
    return estado(con, tentativa, agora, avisar=True)


def retomar(con, tentativa, agora=None):
    """Volta a correr o tempo depois de pausa ou interrupção."""
    agora = relogio() if agora is None else agora
    t = _atualizar(con, tentativa, agora)
    if t["entregue_em"]:
        raise ErroDeUso("Este simulado já foi entregue.", codigo="entregue")
    with gravacao(con):
        con.execute("UPDATE tentativa SET correndo = 1, pausada = 0, sinal_em = ? WHERE id = ?", (agora, tentativa))
    return estado(con, tentativa, agora)


def pausar(con, tentativa, agora=None):
    agora = relogio() if agora is None else agora
    t = _atualizar(con, tentativa, agora)
    if t["entregue_em"]:
        raise ErroDeUso("Este simulado já foi entregue.", codigo="entregue")
    if not obter(con, t["simulado"])["pausa"]:
        raise ErroDeUso("Este simulado não permite pausa.", fazer="A pausa é escolhida na preparação.", codigo="sem_pausa")
    with gravacao(con):
        con.execute("UPDATE tentativa SET correndo = 0, pausada = 1, sinal_em = NULL WHERE id = ?", (tentativa,))
    return estado(con, tentativa, agora)


def interromper(con, tentativa, agora=None):
    """O usuário saiu da tela do simulado: conta como fechar o programa (PROVISORIO: ver DUVIDAS #47). O tempo
    para agora, e não depois de LIMITE_SEM_SINAL segundos."""
    agora = relogio() if agora is None else agora
    t = _atualizar(con, tentativa, agora)
    if not t["entregue_em"] and t["correndo"]:
        with gravacao(con):
            con.execute("UPDATE tentativa SET correndo = 0, interrompida = interrompida + 1, sinal_em = NULL WHERE id = ?", (tentativa,))
    return estado(con, tentativa, agora)


def interromper_todas(con):
    """Ao abrir o programa: a tentativa que estava correndo foi interrompida. O tempo para no último sinal."""
    with gravacao(con):
        con.execute("UPDATE tentativa SET correndo = 0, interrompida = interrompida + 1, sinal_em = NULL"
                    " WHERE entregue_em IS NULL AND correndo = 1")


# Execução


def _aberta(con, tentativa, agora=None):
    t = _atualizar(con, tentativa, agora)
    if t["entregue_em"]:
        raise ErroDeUso("Este simulado já foi entregue. As respostas não mudam mais.", codigo="entregue")
    return t


def estado(con, tentativa, agora=None, avisar=False):
    """Para a tela de execução: tempo, situação e o mapa. Nada aqui diz se uma marca está certa."""
    agora = relogio() if agora is None else agora
    t = _atualizar(con, tentativa, agora)
    s = obter(con, t["simulado"])
    marcas_ = {r["questao"]: r for r in con.execute("SELECT * FROM tentativa_marca WHERE tentativa = ?", (tentativa,))}
    mapa = []
    for r in con.execute(
        "SELECT sq.posicao, sq.questao, p.nome AS parte FROM simulado_questao sq JOIN simulado_parte p ON p.id = sq.parte"
        " WHERE sq.simulado = ? ORDER BY sq.posicao", (s["id"],)
    ):
        m = marcas_.get(r["questao"])
        mapa.append({"posicao": len(mapa), "codigo": r["questao"], "parte": r["parte"],
                     "marcada": bool(m and m["alternativa"]), "rever": bool(m and m["rever"])})
    novos = []
    if avisar and not t["entregue_em"]:
        dados = json.loads(t["avisos"])
        for limite in AVISOS:
            if t["restante"] <= limite and limite not in dados and t["restante"] > 0:
                novos.append(limite)
                dados.append(limite)
        if novos:
            with gravacao(con):
                con.execute("UPDATE tentativa SET avisos = ? WHERE id = ?", (json.dumps(dados), tentativa))
    return {
        "tentativa": t["id"], "numero": t["numero"], "simulado": s["id"], "nome": s["nome"], "tempo": s["tempo"],
        "pausa_permitida": bool(s["pausa"]), "restante": round(t["restante"], 1), "correndo": bool(t["correndo"]),
        "pausada": bool(t["pausada"]), "interrompida": t["interrompida"] > 0, "posicao": max(0, min(t["posicao"], len(mapa) - 1)),
        "entregue": bool(t["entregue_em"]), "total": len(mapa), "mapa": mapa,
        "em_branco": sum(not m["marcada"] for m in mapa), "para_rever": sum(m["rever"] for m in mapa),
        "avisos": novos,
    }


def questao(con, tentativa, posicao):
    """A questão da posição, sem gabarito, comentário, desempenho nem situação de anulada."""
    t = _tentativa(con, tentativa)
    codigo = _codigo_na(con, t["simulado"], posicao)
    if codigo is None:
        raise NaoEncontrado("Esta questão do simulado")
    q = questoes.carregar(con, codigo)
    for chave in ("resposta", "situacao", "dificuldade", "desatualizada", "criada_em", "alterada_em", "respostas"):
        q.pop(chave, None)
    m = con.execute("SELECT alternativa, rever FROM tentativa_marca WHERE tentativa = ? AND questao = ?", (tentativa, codigo)).fetchone()
    q["marca"] = {"alternativa": m["alternativa"] if m else None, "rever": bool(m and m["rever"])}
    q["posicao"] = posicao
    return q


def _validas(con, codigo):
    q = con.execute("SELECT tipo FROM questao WHERE codigo = ?", (codigo,)).fetchone()
    if q["tipo"] == "certo_errado":
        return ("C", "E")
    return tuple(r[0] for r in con.execute("SELECT letra FROM alternativa WHERE questao = ?", (codigo,)))


def marcar(con, tentativa, posicao, alternativa, agora=None):
    """Marca, troca ou limpa (None) a alternativa. Não corrige e não grava resposta (critério 2)."""
    t = _aberta(con, tentativa, agora)
    codigo = _codigo_na(con, t["simulado"], posicao)
    if codigo is None:
        raise NaoEncontrado("Esta questão do simulado")
    if alternativa is not None and alternativa not in _validas(con, codigo):
        raise ErroDeUso("Esta alternativa não existe na questão.", codigo="alternativa")
    with gravacao(con):
        con.execute(
            """INSERT INTO tentativa_marca (tentativa, questao, alternativa) VALUES (?, ?, ?)
               ON CONFLICT (tentativa, questao) DO UPDATE SET alternativa = excluded.alternativa""",
            (tentativa, codigo, alternativa),
        )
    return {"alternativa": alternativa}


def rever(con, tentativa, posicao, ligado, agora=None):
    t = _aberta(con, tentativa, agora)
    codigo = _codigo_na(con, t["simulado"], posicao)
    if codigo is None:
        raise NaoEncontrado("Esta questão do simulado")
    with gravacao(con):
        con.execute(
            """INSERT INTO tentativa_marca (tentativa, questao, rever) VALUES (?, ?, ?)
               ON CONFLICT (tentativa, questao) DO UPDATE SET rever = excluded.rever""",
            (tentativa, codigo, int(bool(ligado))),
        )
    return {"rever": bool(ligado)}


def abandonar(con, tentativa):
    """Descarta a tentativa inteira. Nenhuma resposta fica (critério 6). O simulado sem tentativa feita sai também."""
    t = _tentativa(con, tentativa)
    if t["entregue_em"]:
        raise ErroDeUso("Este simulado já foi entregue e não pode ser abandonado.", codigo="entregue")
    with gravacao(con):
        con.execute("DELETE FROM tentativa WHERE id = ?", (tentativa,))
        if not con.execute("SELECT 1 FROM tentativa WHERE simulado = ?", (t["simulado"],)).fetchone():
            con.execute("DELETE FROM simulado WHERE id = ?", (t["simulado"],))
    return {"simulado": t["simulado"]}


# Entrega e resultado


def entregar(con, tentativa, agora=None):
    t = _aberta(con, tentativa, agora)
    with gravacao(con):
        _entregar(con, t)
    return resultado(con, tentativa)


def _entregar(con, t, automatica=False):
    """Cada questão marcada vira uma resposta comum, fora de cadernos. As em branco e as anuladas não viram."""
    for m in con.execute(
        """SELECT m.questao, m.alternativa, m.tempo, q.situacao, q.resposta FROM tentativa_marca m
           JOIN questao q ON q.codigo = m.questao WHERE m.tentativa = ? AND m.alternativa IS NOT NULL""",
        (t["id"],),
    ).fetchall():
        if m["situacao"] == "anulada" or m["resposta"] is None:
            continue
        try:
            novo = respostas.registrar(con, m["questao"], m["alternativa"], round(m["tempo"]), origem="simulado")
        except ErroDeUso:  # a questão foi editada no meio e a alternativa marcada não existe mais: fica em branco
            con.execute("UPDATE tentativa_marca SET alternativa = NULL WHERE tentativa = ? AND questao = ?", (t["id"], m["questao"]))
            continue
        con.execute("UPDATE tentativa_marca SET resposta = ? WHERE tentativa = ? AND questao = ?", (novo, t["id"], m["questao"]))
    con.execute("UPDATE tentativa SET entregue_em = ?, correndo = 0, pausada = 0, sinal_em = NULL, automatica = ? WHERE id = ?",
                (carimbo(), int(automatica), t["id"]))
    con.execute("UPDATE tentativa SET nota_da_entrega = ? WHERE id = ?", (_contas(con, _tentativa(con, t["id"]))["nota"], t["id"]))


def _situacao(q, alternativa):
    if q["situacao"] == "anulada":
        return "anulada"
    if q["resposta"] is None:
        return "sem_gabarito"
    if alternativa is None:
        return "branco"
    return "certa" if alternativa == q["resposta"] else "errada"


def _nota(pontos, possiveis):
    return round(100 * pontos / possiveis, 2) if possiveis else None


def _contas(con, t):
    """Nota geral e por parte, com o gabarito de agora (se ele mudar, a nota muda)."""
    s = obter(con, t["simulado"])
    liquida = s["pontuacao"] == "liquida"
    partes = {r["id"]: {**dict(r), "pontos": 0.0, "possiveis": 0.0, "certas": 0, "erradas": 0, "em_branco": 0, "anuladas": 0}
              for r in con.execute("SELECT * FROM simulado_parte WHERE simulado = ? ORDER BY ordem", (s["id"],))}
    linhas = []
    for r in con.execute(
        """SELECT sq.posicao, sq.questao, sq.parte, q.tipo, q.resposta, q.situacao, q.no, m.alternativa, m.tempo, m.rever
           FROM simulado_questao sq JOIN questao q ON q.codigo = sq.questao
           LEFT JOIN tentativa_marca m ON m.tentativa = ? AND m.questao = sq.questao
           WHERE sq.simulado = ? ORDER BY sq.posicao""",
        (t["id"], s["id"]),
    ):
        p = partes[r["parte"]]
        situacao = _situacao(r, r["alternativa"])
        valor = p["valor"]
        if situacao == "anulada":
            p["anuladas"] += 1
            if s["anuladas_pontuam"]:
                p["pontos"] += valor
                p["possiveis"] += valor
        elif situacao == "certa":
            p["certas"] += 1
            p["pontos"] += valor
            p["possiveis"] += valor
        elif situacao == "errada":
            p["erradas"] += 1
            p["pontos"] -= valor if liquida else 0
            p["possiveis"] += valor
        elif situacao == "branco":
            p["em_branco"] += 1
            p["possiveis"] += valor
        linhas.append({**dict(r), "posicao": len(linhas), "situacao": situacao, "tempo": round(r["tempo"] or 0)})
    pontos = sum(p["pontos"] for p in partes.values())
    possiveis = sum(p["possiveis"] for p in partes.values())
    lista_de_partes = []
    for p in partes.values():
        nota = _nota(p["pontos"], p["possiveis"])
        lista_de_partes.append({
            "nome": p["nome"], "valor": p["valor"], "minimo": p["minimo"], "nota": nota,
            "pontos": round(p["pontos"], 2), "possiveis": round(p["possiveis"], 2),
            "certas": p["certas"], "erradas": p["erradas"], "em_branco": p["em_branco"], "anuladas": p["anuladas"],
            "abaixo": p["minimo"] is not None and nota is not None and nota < p["minimo"],
        })
    return {"nota": _nota(pontos, possiveis), "pontos": round(pontos, 2), "possiveis": round(possiveis, 2),
            "partes": lista_de_partes, "linhas": linhas}


def resultado(con, tentativa):
    t = _atualizar(con, tentativa)
    if not t["entregue_em"]:
        raise ErroDeUso("Este simulado ainda não foi entregue.", codigo="nao_entregue")
    s = obter(con, t["simulado"])
    contas = _contas(con, t)
    arvore = _Arvore(con)
    nomes = {r[0]: r[1] for r in con.execute("SELECT id, nome FROM no")}
    materias = {}
    lista = []
    for l in contas["linhas"]:
        materia = arvore.materia(l["no"]) if l["no"] else None
        nome_da_materia = nomes.get(materia, "Sem matéria")
        m = materias.setdefault(nome_da_materia, {"materia": nome_da_materia, "ordem": arvore.posicao.get(materia, 10**9) if materia else 10**10,
                                                  "certas": 0, "erradas": 0, "em_branco": 0, "anuladas": 0, "tempo": 0})
        chave = {"certa": "certas", "errada": "erradas", "branco": "em_branco", "anulada": "anuladas"}.get(l["situacao"])
        if chave:
            m[chave] += 1
        m["tempo"] += l["tempo"]
        lista.append({"posicao": l["posicao"], "codigo": l["questao"], "materia": nome_da_materia, "marcada": l["alternativa"],
                      "correta": l["resposta"] if l["situacao"] != "anulada" else None, "situacao": l["situacao"],
                      "tempo": l["tempo"], "rever": bool(l["rever"])})
    contagem = lambda nome: sum(1 for l in lista if l["situacao"] == nome)
    tentativas = [
        {"tentativa": r["id"], "numero": r["numero"], "entregue_em": r["entregue_em"], "nota": _contas(con, r)["nota"],
         "tempo_usado": round(s["tempo"] - r["restante"]), "interrompida": r["interrompida"] > 0, "esta": r["id"] == t["id"]}
        for r in con.execute("SELECT * FROM tentativa WHERE simulado = ? AND entregue_em IS NOT NULL ORDER BY numero", (s["id"],)).fetchall()
    ]
    nota_anterior = t["nota_da_entrega"] if t["nota_da_entrega"] is not None and t["nota_da_entrega"] != contas["nota"] else None
    return {
        "tentativa": t["id"], "numero": t["numero"], "simulado": s["id"], "nome": s["nome"], "pontuacao": s["pontuacao"],
        "anuladas_pontuam": bool(s["anuladas_pontuam"]), "nota": contas["nota"], "nota_anterior": nota_anterior,
        "pontos": contas["pontos"], "possiveis": contas["possiveis"], "total": len(lista),
        "certas": contagem("certa"), "erradas": contagem("errada"), "em_branco": contagem("branco"), "anuladas": contagem("anulada"),
        "tempo": s["tempo"], "tempo_usado": round(s["tempo"] - t["restante"]), "interrompida": t["interrompida"] > 0,
        "automatica": bool(t["automatica"]), "entregue_em": t["entregue_em"], "comecada_em": t["comecada_em"],
        "partes": contas["partes"], "materias": sorted(materias.values(), key=lambda m: m["ordem"]),
        "questoes": lista, "tentativas": tentativas,
    }


def caderno_das_erradas(con, tentativa, nome, pasta=None):
    r = resultado(con, tentativa)
    erradas = [q["codigo"] for q in r["questoes"] if q["situacao"] == "errada"]
    if not erradas:
        raise ErroDeUso("Nenhuma questão errada neste simulado.", codigo="sem_erradas")
    return cadernos.de_codigos(con, nome, erradas, pasta)


# Histórico


def listar(con):
    """Os simulados, com as tentativas: em andamento, pausadas, interrompidas e entregues."""
    aberta = em_andamento(con)
    if aberta:
        _atualizar(con, aberta)
    saida = []
    for s in con.execute("SELECT * FROM simulado ORDER BY criado_em DESC, id DESC").fetchall():
        questoes_ = con.execute("SELECT count(*) FROM simulado_questao WHERE simulado = ?", (s["id"],)).fetchone()[0]
        tentativas = []
        for t in con.execute("SELECT * FROM tentativa WHERE simulado = ? ORDER BY numero", (s["id"],)).fetchall():
            if t["entregue_em"]:
                situacao = "entregue"
            elif t["correndo"]:
                situacao = "em_andamento"
            elif t["pausada"]:
                situacao = "pausada"
            else:
                situacao = "interrompida"
            tentativas.append({
                "tentativa": t["id"], "numero": t["numero"], "comecada_em": t["comecada_em"], "entregue_em": t["entregue_em"],
                "situacao": situacao, "nota": _contas(con, t)["nota"] if t["entregue_em"] else None,
                "tempo_usado": round(s["tempo"] - t["restante"]), "restante": round(t["restante"]),
                "interrompida": t["interrompida"] > 0,
            })
        saida.append({"simulado": s["id"], "nome": s["nome"], "criado_em": s["criado_em"], "questoes": questoes_,
                      "tempo": s["tempo"], "pontuacao": s["pontuacao"], "tentativas": tentativas})
    return {"simulados": saida, "em_andamento": aberta and em_andamento(con)}
