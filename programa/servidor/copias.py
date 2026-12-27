"""Cópia, restauração e exportação como trabalhos demorados, e a cópia automática."""

import threading
import traceback
import uuid
from pathlib import Path

from programa.regras import copia, exportacao, preferencias
from programa.regras.erros import ErroDeUso
from programa.regras.tempo import agora

# O mesmo nome para copiar e restaurar, porque só um dos dois roda por vez.
TRABALHO = "copia"


def copiar(programa):
    def trabalho(avisar):
        with programa.conexao() as con:
            return copia.copiar(con, programa.pasta, avisar)

    return programa.tarefas.iniciar(TRABALHO, trabalho)


def _largar_preparada(programa):
    antiga, programa.restauracao = programa.restauracao, None
    if antiga:
        Path(antiga["pronto"]).unlink(missing_ok=True)


def preparar(programa, caminho):
    """Confere a cópia e compara. O resultado fica guardado até a confirmação."""

    def trabalho(avisar):
        _largar_preparada(programa)
        with programa.conexao() as con:
            pronta = copia.preparar_restauracao(con, programa.pasta, caminho, avisar)
        pronta["id"] = uuid.uuid4().hex
        programa.restauracao = pronta
        mostrar = {c: v for c, v in pronta.items() if c not in ("pronto", "assinatura")}
        return {**mostrar, "frase": copia.frase_das_perdas(pronta["perdas"]), "palavra": copia.PALAVRA_RESTAURAR}

    return programa.tarefas.iniciar(TRABALHO, trabalho)


def restaurar(programa, codigo, confirmacao, informado):
    pronta = programa.restauracao
    if not pronta or pronta["id"] != codigo:
        raise ErroDeUso("Esta comparação não vale mais.", fazer="Escolha a cópia de novo.", codigo="mudou")

    def trabalho(avisar):
        with programa.exclusivo():
            feita = copia.restaurar(programa.pasta, pronta, confirmacao, informado, avisar)
            programa.arvore_desfazer.clear()
            programa.avisos.clear()
        _largar_preparada(programa)
        return feita

    return programa.tarefas.iniciar(TRABALHO, trabalho)


def exportar(programa, questoes, respostas):
    def trabalho(avisar):
        destino = programa.pasta / "temporario" / f"exportacao-{uuid.uuid4().hex}.xlsx"
        try:
            with programa.conexao() as con:
                feitas = exportacao.exportar(con, destino, avisar, questoes, respostas)
        except BaseException:
            destino.unlink(missing_ok=True)
            raise
        if programa.exportacao:
            programa.exportacao[0].unlink(missing_ok=True)
        programa.exportacao = (destino, exportacao.nome_do_arquivo(agora()))
        return feitas

    return programa.tarefas.iniciar("exportacao", trabalho)


def olhar(programa):
    """Um passo da cópia automática. Devolve o trabalho que começou, se começou algum."""
    with programa.conexao() as con:
        if not copia.esta_na_hora(con):
            return None
        p = preferencias.ler(con)
        try:
            copia.conferir_disponivel(p)
        except ErroDeUso as erro:
            falha = p["copia.ultima_falha"]
            if not falha or falha["codigo"] != "indisponivel":
                copia.anotar_falha(con, erro)
            return None
    return copiar(programa)


class Agendador(threading.Thread):
    """Olha de tempos em tempos se está na hora da cópia, e se o disco dela voltou."""

    def __init__(self, programa, intervalo=60):
        super().__init__(name="agendador", daemon=True)
        self.programa = programa
        self.intervalo = intervalo
        self._parar = threading.Event()

    def run(self):
        while True:
            try:
                olhar(self.programa)
            except ErroDeUso:
                pass  # já há uma cópia ou uma restauração em andamento
            except Exception:
                self.programa.registrar_erro(traceback.format_exc())
            if self._parar.wait(self.intervalo):
                return

    def parar(self):
        self._parar.set()
