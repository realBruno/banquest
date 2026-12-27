"""Trabalhos demorados, com andamento que a tela acompanha."""

import threading
import traceback

from programa.regras.erros import Cancelada, ErroDeUso


class Tarefas:
    def __init__(self, registrar_erro):
        self._trava = threading.Lock()
        self._tarefas = {}
        self._paradas = {}  # número -> threading.Event, ligado quando o usuário pede para cancelar
        self._proxima = 1
        self._registrar_erro = registrar_erro

    def iniciar(self, nome, funcao):
        """`funcao` recebe avisar(parte, mensagem), com parte de 0 a 1. Depois de pedido o cancelamento,
        avisar levanta Cancelada, e o trabalho termina como "cancelada"."""
        with self._trava:
            if any(t["nome"] == nome and t["situacao"] == "andando" for t in self._tarefas.values()):
                raise ErroDeUso(
                    "Este trabalho já está em andamento.",
                    fazer="Espere terminar para pedir de novo.",
                    codigo="em_andamento",
                )
            numero = self._proxima
            self._proxima += 1
            tarefa = {
                "id": numero,
                "nome": nome,
                "situacao": "andando",
                "parte": 0.0,
                "mensagem": "Começando",
                "resultado": None,
                "erro": None,
            }
            self._tarefas[numero] = tarefa
            parar = self._paradas[numero] = threading.Event()

        def avisar(parte, mensagem):
            if parar.is_set():
                raise Cancelada()
            tarefa["parte"] = round(min(max(parte, 0.0), 1.0), 3)
            tarefa["mensagem"] = mensagem

        def rodar():
            try:
                tarefa["resultado"] = funcao(avisar)
                tarefa["parte"] = 1.0
                tarefa["situacao"] = "pronta"
            except Cancelada:
                tarefa["situacao"] = "cancelada"
                tarefa["mensagem"] = "Cancelado"
            except ErroDeUso as erro:
                tarefa["erro"] = erro.como_dict()
                tarefa["situacao"] = "falhou"
            except Exception:
                self._registrar_erro(traceback.format_exc())
                tarefa["erro"] = {
                    "houve": "O trabalho parou por um erro inesperado.",
                    "preservado": "Seus dados continuam como estavam.",
                    "fazer": "Tente de novo. Se repetir, o detalhe está em registro.log, na pasta dos dados.",
                    "codigo": "inesperado",
                }
                tarefa["situacao"] = "falhou"

        threading.Thread(target=rodar, name=f"tarefa-{nome}", daemon=True).start()
        return numero

    def cancelar(self, numero):
        """Pede para parar. O trabalho para no próximo aviso de andamento."""
        tarefa = self._tarefas.get(numero)
        if tarefa and tarefa["situacao"] == "andando":
            self._paradas[numero].set()
        return tarefa

    def ver(self, numero):
        return self._tarefas.get(numero)

    def andando(self):
        return [t for t in self._tarefas.values() if t["situacao"] == "andando"]
