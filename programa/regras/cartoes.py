"""As questões que estão na revisão espaçada: como entram, como cada resposta muda o prazo e como saem.

Toda resposta conta, em qualquer lugar (caderno, prévia, simulado ou revisão): é o registro de respostas
que chama `anotar`. Errar é "De novo". Acertar é "Bom", até o usuário escolher outra nota nos botões da
revisão (`avaliar`), que refaz a conta a partir da memória de antes.
"""

import json
from datetime import timedelta

from programa.regras import memoria, preferencias
from programa.regras.banco import em_lotes, gravacao, marcas
from programa.regras.erros import ErroDeUso, NaoEncontrado
from programa.regras.tempo import agora as agora_mesmo
from programa.regras.tempo import carimbo
from programa.regras.tempo import ler as ler_data

NOTAS = {memoria.DE_NOVO: "De novo", memoria.DIFICIL: "Difícil", memoria.BOM: "Bom", memoria.FACIL: "Fácil"}
CONTAM = ("certa", "errada")


def opcoes(con):
    p = preferencias.ler(con)
    return memoria.Opcoes(
        retencao=p["espacada.retencao"] / 100, passos=tuple(p["espacada.passos"]),
        passos_de_novo=tuple(p["espacada.passos_de_novo"]), maximo=p["espacada.maximo"],
    )


def _momento(texto):
    momento = ler_data(texto)
    return momento if momento.tzinfo else momento.astimezone()


def _ler_memoria(texto):
    return memoria.ler(json.loads(texto)) if texto else None


def ver(con, questao):
    return con.execute("SELECT * FROM cartao WHERE questao = ?", (questao,)).fetchone()


def _gravar_memoria(con, questao, m):
    con.execute(
        "UPDATE cartao SET memoria = ?, situacao = ?, vence = ?, dia = ? WHERE questao = ?",
        (json.dumps(memoria.guardar(m)) if m else None, m.situacao if m else None,
         m.vence.isoformat(timespec="seconds") if m else None, memoria.dia_de(m.vence).isoformat() if m else None, questao),
    )


def anotar(con, questao, resposta, resultado, data):
    """Uma resposta acabou de entrar. Muda o prazo da questão, se ela está na revisão ou se deve entrar."""
    if resultado not in CONTAM:
        return
    cartao = ver(con, questao)
    entrou_agora = cartao is None
    if entrou_agora:
        entrada = preferencias.ler(con, "espacada.entrada")
        if entrada == "nenhuma" or (entrada == "erradas" and resultado != "errada"):
            return
        con.execute("INSERT INTO cartao (questao, origem, entrou_em) VALUES (?, ?, ?)",
                    (questao, "erro" if resultado == "errada" else "resposta", data))
        cartao = ver(con, questao)
    nota = memoria.BOM if resultado == "certa" else memoria.DE_NOVO
    _aplicar(con, cartao, resposta, nota, _momento(data), estreou=not entrou_agora and cartao["estreia"] is None)


def _aplicar(con, cartao, resposta, nota, momento, estreou, escolhida=False):
    questao, antes = cartao["questao"], _ler_memoria(cartao["memoria"])
    nova = memoria.responder(antes, nota, momento, opcoes(con), questao)
    dia = memoria.dia_de(momento)
    chance = None
    if antes and antes.situacao == memoria.REVISAO:
        chance = memoria.lembranca(antes.estabilidade, max(0, (dia - memoria.dia_de(antes.ultima)).days))
    con.execute(
        "INSERT INTO cartao_resposta (resposta, questao, dia, antes, situacao, estreou, nota, escolhida, chance, prazo)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (resposta, questao, dia.isoformat(), cartao["memoria"], cartao["situacao"], int(estreou), nota, int(escolhida), chance, nova.dias),
    )
    _gravar_memoria(con, questao, nova)
    con.execute("UPDATE cartao SET adiada = NULL WHERE questao = ?", (questao,))
    if estreou:
        con.execute("UPDATE cartao SET estreia = ? WHERE questao = ?", (dia.isoformat(), questao))
    p = preferencias.ler(con)
    if nova.lapsos > (antes.lapsos if antes else 0) and memoria.parou(nova.lapsos, p["espacada.limite_de_erros"]):
        con.execute("UPDATE cartao SET nao_fixa = 1, suspensa = max(suspensa, ?) WHERE questao = ?",
                    (int(p["espacada.ao_passar_do_limite"] == "suspender"), questao))


def _ultima(con, questao):
    return con.execute(
        """SELECT cr.*, r.data, r.resultado FROM cartao_resposta cr JOIN resposta r ON r.id = cr.resposta
           WHERE cr.questao = ? ORDER BY cr.resposta DESC LIMIT 1""", (questao,)).fetchone()


def botoes(con, resposta):
    """As notas que a resposta aceita e quando a questão volta com cada uma. A errada só aceita "De novo"."""
    linha = con.execute(
        "SELECT cr.*, r.data, r.resultado FROM cartao_resposta cr JOIN resposta r ON r.id = cr.resposta WHERE cr.resposta = ?",
        (resposta,)).fetchone()
    if not linha:
        return []
    momento = _momento(linha["data"])
    futuras = memoria.proximas(_ler_memoria(linha["antes"]), momento, opcoes(con), linha["questao"])
    aceitas = memoria.NOTAS if linha["resultado"] == "certa" else (memoria.DE_NOVO,)
    return [{"nota": n, "nome": NOTAS[n], "volta": memoria.por_extenso(futuras[n], momento), "escolhida": n == linha["nota"]}
            for n in aceitas]


def avaliar(con, resposta, nota):
    """Troca a nota da última resposta da questão. O prazo sai da memória de antes dela."""
    if type(nota) is not int or nota not in memoria.NOTAS:
        raise ErroDeUso("Esta nota não existe.", codigo="nota")
    achada = con.execute("SELECT questao FROM cartao_resposta WHERE resposta = ?", (resposta,)).fetchone()
    if not achada:
        raise NaoEncontrado("Esta resposta na revisão espaçada")
    ultima = _ultima(con, achada["questao"])
    if ultima["resposta"] != resposta:
        raise ErroDeUso("Esta questão já foi respondida de novo depois.", codigo="nota_antiga",
                        fazer="A nota vale só para a última resposta.")
    if ultima["resultado"] == "errada" and nota != memoria.DE_NOVO:
        raise ErroDeUso("A resposta errada volta sempre como “De novo”.", codigo="nota")
    questao = ultima["questao"]
    with gravacao(con):
        cartao = ver(con, questao)
        con.execute("DELETE FROM cartao_resposta WHERE resposta = ?", (resposta,))
        _voltar(con, questao, ultima)
        depois_de = _ler_memoria(cartao["memoria"])
        _tirar_marca(con, questao, _ler_memoria(ultima["antes"]), depois_de)
        _aplicar(con, ver(con, questao), resposta, nota, _momento(ultima["data"]), bool(ultima["estreou"]), escolhida=True)
    return ver(con, questao)


def _voltar(con, questao, linha):
    """Deixa a questão como estava antes de uma resposta."""
    _gravar_memoria(con, questao, _ler_memoria(linha["antes"]))
    if linha["estreou"]:
        con.execute("UPDATE cartao SET estreia = NULL WHERE questao = ?", (questao,))


def _tirar_marca(con, questao, antes, depois):
    """A nota vai mudar: se foi esta resposta que marcou (ou suspendeu) a questão que não fixa, desfaz."""
    p = preferencias.ler(con)
    limite, lapsos = p["espacada.limite_de_erros"], antes.lapsos if antes else 0
    if depois.lapsos > lapsos and memoria.parou(depois.lapsos, limite):
        con.execute("UPDATE cartao SET nao_fixa = ?, suspensa = CASE WHEN ? THEN 0 ELSE suspensa END WHERE questao = ?",
                    (int(lapsos >= limite), int(p["espacada.ao_passar_do_limite"] == "suspender"), questao))


def refazer(con, questoes):
    """O gabarito mudou ou respostas foram apagadas: refaz a memória dessas questões, resposta por resposta.
    A que entrou por erro e não tem mais nenhum erro sai da revisão; a que passou a ter erro entra."""
    with gravacao(con):
        for questao in questoes:
            cartao = ver(con, questao)
            if cartao:
                _refazer_uma(con, cartao)
            else:
                for r in con.execute("SELECT id, resultado, data FROM resposta WHERE questao = ? ORDER BY id", (questao,)).fetchall():
                    anotar(con, questao, r["id"], r["resultado"], r["data"])


def _refazer_uma(con, cartao):
    questao = cartao["questao"]
    # As que já contavam e as que vieram depois da entrada (a que estava sem gabarito passa a contar).
    contam = con.execute(
        """SELECT r.id, r.data, r.resultado, cr.nota, cr.escolhida, cr.estreou
           FROM resposta r LEFT JOIN cartao_resposta cr ON cr.resposta = r.id
           WHERE r.questao = ? AND r.resultado IN ('certa', 'errada') AND (cr.resposta IS NOT NULL OR r.data > ?) ORDER BY r.id""",
        (questao, cartao["entrou_em"])).fetchall()
    if cartao["origem"] == "erro" and not any(l["resultado"] == "errada" for l in contam):
        con.execute("DELETE FROM cartao WHERE questao = ?", (questao,))
        return
    if cartao["origem"] == "resposta" and not contam:
        con.execute("DELETE FROM cartao WHERE questao = ?", (questao,))
        return
    con.execute("DELETE FROM cartao_resposta WHERE questao = ?", (questao,))
    con.execute("UPDATE cartao SET memoria = NULL, situacao = NULL, vence = NULL, dia = NULL, estreia = NULL WHERE questao = ?", (questao,))
    for n, r in enumerate(contam):
        if r["resultado"] == "errada":
            nota = memoria.DE_NOVO
        else:
            nota = r["nota"] if r["escolhida"] else memoria.BOM
        agora = ver(con, questao)
        estreou = agora["estreia"] is None and (n > 0 or cartao["origem"] == "escolha" and r["data"] >= cartao["entrou_em"])
        _aplicar(con, agora, r["id"], nota, _momento(r["data"]), estreou, bool(r["escolhida"]))


# O que o usuário faz com as questões da revisão


def _conferir(con, codigos):
    if not isinstance(codigos, list) or not codigos or not all(type(c) is int for c in codigos):
        raise ErroDeUso("Escolha ao menos uma questão.", codigo="vazio")
    return list(dict.fromkeys(codigos))


def por(con, codigos):
    """Põe questões na revisão por escolha, sem esperar um erro. As que já têm resposta entram com a memória
    da última; as nunca respondidas entram como novas. Devolve quantas entraram."""
    codigos = _conferir(con, codigos)
    entraram = 0
    with gravacao(con):
        for lote in em_lotes(codigos):
            for (codigo,) in con.execute(
                f"""SELECT codigo FROM questao WHERE codigo IN ({marcas(lote)}) AND tipo <> 'discursiva' AND situacao <> 'anulada'
                    AND resposta IS NOT NULL AND codigo NOT IN (SELECT questao FROM cartao)""", lote).fetchall():
                ultima = con.execute(
                    "SELECT id, resultado, data FROM resposta WHERE questao = ? AND resultado IN ('certa', 'errada') ORDER BY data DESC, id DESC LIMIT 1",
                    (codigo,)).fetchone()
                con.execute("INSERT INTO cartao (questao, origem, entrou_em) VALUES (?, 'escolha', ?)", (codigo, carimbo()))
                if ultima:
                    nota = memoria.BOM if ultima["resultado"] == "certa" else memoria.DE_NOVO
                    _aplicar(con, ver(con, codigo), ultima["id"], nota, _momento(ultima["data"]), estreou=False)
                entraram += 1
    return {"entraram": entraram, "de_fora": len(codigos) - entraram}


def tirar(con, codigos):
    """Tira da revisão. As respostas continuam no histórico; a memória da questão se perde."""
    codigos, saiu = _conferir(con, codigos), 0
    with gravacao(con):
        for lote in em_lotes(codigos):
            saiu += con.execute(f"DELETE FROM cartao WHERE questao IN ({marcas(lote)})", lote).rowcount
    return {"sairam": saiu}


def suspender(con, codigos, sim=True):
    codigos, mudaram = _conferir(con, codigos), 0
    with gravacao(con):
        for lote in em_lotes(codigos):
            mudaram += con.execute(
                f"UPDATE cartao SET suspensa = ?, nao_fixa = CASE WHEN ? THEN nao_fixa ELSE 0 END WHERE suspensa <> ? AND questao IN ({marcas(lote)})",
                [int(sim), int(sim), int(sim), *lote]).rowcount
    return {"mudaram": mudaram}


def adiar(con, codigos):
    """Deixa para amanhã, sem mexer na memória."""
    codigos, mudaram = _conferir(con, codigos), 0
    amanha = (memoria.dia_de(agora_mesmo()) + timedelta(days=1)).isoformat()
    with gravacao(con):
        for lote in em_lotes(codigos):
            mudaram += con.execute(f"UPDATE cartao SET adiada = ? WHERE questao IN ({marcas(lote)})", [amanha, *lote]).rowcount
    return {"mudaram": mudaram}


def recomecar(con, codigos):
    """Esquece o que o programa sabia: a questão volta a ser nova."""
    codigos, mudaram = _conferir(con, codigos), 0
    with gravacao(con):
        for lote in em_lotes(codigos):
            con.execute(f"DELETE FROM cartao_resposta WHERE questao IN ({marcas(lote)})", lote)
            mudaram += con.execute(
                f"""UPDATE cartao SET memoria = NULL, situacao = NULL, vence = NULL, dia = NULL, estreia = NULL, adiada = NULL,
                    nao_fixa = 0, suspensa = 0, origem = 'escolha', entrou_em = ? WHERE questao IN ({marcas(lote)})""",
                [carimbo(), *lote]).rowcount
    return {"mudaram": mudaram}
