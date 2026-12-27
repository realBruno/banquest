"""Erro que o usuário entende: o que houve, o que foi preservado e o que fazer."""


class ErroDeUso(Exception):
    def __init__(self, houve, preservado="Nada foi alterado.", fazer="", codigo="uso", **extra):
        super().__init__(houve)
        self.houve = houve
        self.preservado = preservado
        self.fazer = fazer
        self.codigo = codigo
        self.extra = extra

    def como_dict(self):
        return {
            "houve": self.houve,
            "preservado": self.preservado,
            "fazer": self.fazer,
            "codigo": self.codigo,
            **self.extra,
        }


class Cancelada(Exception):
    """O usuário pediu para parar um trabalho demorado. Nada do que ele fazia fica gravado."""


class NaoEncontrado(ErroDeUso):
    def __init__(self, o_que):
        super().__init__(
            f"{o_que} não existe mais.",
            fazer="Volte à lista e atualize a página.",
            codigo="nao_encontrado",
        )


def exigir_confirmacao(digitado, palavra):
    """Confere a palavra digitada nas ações que apagam dados de vez."""
    if (digitado or "").strip().upper() != palavra:
        raise ErroDeUso(
            "A confirmação não foi digitada como pedido.",
            fazer=f"Digite {palavra} para continuar.",
            codigo="confirmacao",
        )
