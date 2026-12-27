"""O caminho inteiro da etapa 1, com uma prova inventada de 40 questões e só com o teclado.

Com FOTOS=pasta, guarda uma foto de cada passo, para conferir a aparência.
"""

import os
from pathlib import Path

import pytest

from programa.regras import respostas
from testes import prova_de_quarenta as quarenta
from testes.conftest import abrir_tela

NOME_EM_FOCO = """() => {
  const e = document.activeElement;
  const rotulo = e.labels?.[0]?.innerText ?? '';
  return (e.getAttribute('aria-label') || rotulo || e.innerText || '').replace(/\\s+/g, ' ').trim();
}"""


class SoTeclado:
    """Usa a página sem nenhum clique: Tab até o controle e as teclas dele."""

    def __init__(self, tela, fotos):
        self.tela = tela
        self.fotos = fotos
        self.passo = 0

    def tecla(self, *teclas):
        for t in teclas:
            self.tela.keyboard.press(t)

    def escrever(self, texto):
        self.tela.keyboard.type(texto)

    def ir_ate(self, nome, voltar=False):
        """Tab até o controle cujo nome começa assim. Falha se o Tab nunca chegar nele."""
        for _ in range(150):
            if self.tela.evaluate(NOME_EM_FOCO).startswith(nome):
                assert self.foco_visivel(), f"o foco em “{nome}” não aparece"
                return
            self.tecla("Shift+Tab" if voltar else "Tab")
        raise AssertionError(f"o Tab não chegou em “{nome}”")

    def acionar(self, nome, voltar=False):
        self.ir_ate(nome, voltar)
        self.tecla("Enter")

    def foco_visivel(self):
        return self.tela.evaluate("""() => {
          const e = document.activeElement, r = e.getBoundingClientRect(), s = getComputedStyle(e);
          return s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2 && r.bottom > 0 && r.top < innerHeight;
        }""")

    def esperar(self, texto):
        self.tela.get_by_text(texto).first.wait_for()

    def titulo(self, nome):
        self.tela.get_by_role("heading", name=nome, exact=True).first.wait_for()

    def foto(self, nome):
        self.passo += 1
        if self.fotos:
            self.tela.screenshot(path=self.fotos / f"{self.passo:02}-{nome}.png")


@pytest.mark.parametrize("tema", ["light", "dark"])
def test_importar_conferir_gravar_classificar_copiar_e_restaurar(chrome, no_ar, tmp_path, monkeypatch, tema):
    casa = tmp_path / "casa"
    (casa / "Documentos").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(casa))
    (tmp_path / "prova.xlsx").write_bytes(quarenta.arquivo())
    fotos = Path(os.environ["FOTOS"]) / tema if os.environ.get("FOTOS") else None
    if fotos:
        fotos.mkdir(parents=True, exist_ok=True)

    with abrir_tela(chrome, no_ar, color_scheme=tema, permissions=["clipboard-read", "clipboard-write"]) as tela:
        tela.mouse.move(0, 0)
        t = SoTeclado(tela, fotos)
        colar = lambda texto: (tela.evaluate("t => navigator.clipboard.writeText(t)", texto), t.tecla("Control+v"))  # noqa: E731

        # Início vazio
        tela.goto(no_ar.endereco)
        t.titulo("Comece trazendo uma prova")
        t.foto("inicio-vazio")
        t.acionar("Importar")

        # Importar a planilha
        t.titulo("Importar")
        t.acionar("Usar planilha")
        t.titulo("Dados da prova")
        for campo in ("nome", "orgao", "cargo", "banca", "ano"):
            t.escrever(quarenta.DADOS[campo])
            t.tecla("Tab")
        t.foto("dados-da-prova")
        t.acionar("Continuar")
        t.titulo(quarenta.DADOS["nome"])
        t.ir_ate("Escolha a planilha")
        with tela.expect_file_chooser() as escolha:
            t.tecla("Enter")
        escolha.value.set_files(tmp_path / "prova.xlsx")
        t.acionar("Ler a planilha")

        # Conferir
        t.esperar("0 de 40 questões confirmadas")
        t.foto("conferencia")
        t.ir_ate("Gabarito", voltar=True)
        t.tecla("Enter")
        tela.get_by_label("Cole ou digite o gabarito").wait_for()
        colar(quarenta.gabarito())
        t.esperar("39 respostas lidas para 39 questões.")  # a discursiva não entra na conta
        t.foto("gabarito")
        t.ir_ate("Preliminar")
        t.tecla("ArrowRight")  # Definitivo
        t.acionar("Aplicar gabarito")
        t.esperar("Gabarito aplicado a 39 questões")

        t.acionar("Revisar e gravar")
        t.titulo("Revisar e gravar")
        t.esperar("1 questão está incompleta")
        assert tela.get_by_text("Gabarito aplicado").count() == 0  # o Desfazer só vale na conferência
        t.foto("gravacao-impedida")
        t.acionar("Ir para a questão 15")
        t.titulo("Questão 15")
        t.escrever("Conforme o artigo 15 do regulamento inventado, o servidor que perde o prazo de resposta deve:")
        t.tecla("Control+Enter")
        t.esperar("1 de 40 questões confirmada")
        t.acionar("Revisar e gravar", voltar=True)
        t.titulo("Revisar e gravar")
        t.foto("resumo")
        t.acionar("Gravar 40 questões")
        t.titulo("40 questões gravadas")
        t.foto("gravadas")

        # Montar a árvore
        t.acionar("Matérias e assuntos", voltar=True)
        t.titulo("A árvore está vazia")
        t.acionar("Colar árvore")
        tela.get_by_label("Texto").wait_for()
        colar(quarenta.ARVORE)
        t.esperar("10 matérias e assuntos novos")
        t.foto("colar-arvore")
        t.acionar("Criar")
        t.esperar("10 matérias e assuntos criados.")
        t.foto("arvore")

        # Classificar as 40
        t.acionar("Classificar")
        t.esperar("Restam 40 questões.")
        t.foto("fila")
        restam = 40
        for assunto, ate in (("interpretacao", 4), ("prazos", 10), ("deveres", 20), ("regra de tres", 39)):
            t.escrever(assunto)
            if fotos and restam == 40:
                t.foto("fila-buscando")
            t.tecla("Enter")
            restam -= 1
            t.esperar(f"Restam {restam} questões.")
            while restam > 40 - ate:
                t.tecla("Alt+r")
                restam -= 1
                t.esperar(f"Resta{'m' if restam > 1 else ''} {restam} {'questões' if restam > 1 else 'questão'}.")
        t.tecla("Alt+p")
        t.titulo("Você chegou ao fim da fila")
        t.tecla("Enter")
        t.titulo("Questão 40")
        t.escrever("Redação")
        t.esperar("Nada com “Redação”.")
        t.tecla("Enter")
        tela.get_by_role("dialog").wait_for()
        t.escrever("lingua")
        t.tecla("Enter")
        t.titulo("Tudo classificado")
        t.foto("tudo-classificado")

        # Copiar
        t.acionar("Início", voltar=True)
        t.titulo("40 questões para estudar")
        t.acionar("Escolher a pasta")
        t.titulo("Cópia de segurança")
        t.acionar("Escolher a pasta")
        tela.get_by_role("button", name="Abrir a pasta Documentos").wait_for()
        t.acionar("Abrir a pasta Documentos")
        t.esperar(str(casa / "Documentos"))
        t.foto("escolher-pasta")
        t.acionar("Usar esta pasta")
        tela.locator("[data-estado=em_dia]").wait_for()
        t.foto("copia-em-dia")
        assert len(list((casa / "Documentos").glob("copia-de-estudo-*.zip"))) == 1

        # Dez respostas depois da cópia. Resolver pela tela chega na etapa 2.
        with no_ar.banco() as con:
            for codigo in range(1, 11):
                respostas.registrar(con, codigo, "C", origem="caderno")

        # Restaurar
        t.acionar("Restaurar a cópia de")
        tela.get_by_role("dialog", name="Restaurar esta cópia?").wait_for()
        t.esperar("10 respostas serão perdidas")
        t.foto("comparacao")
        t.escrever("restaurar")
        t.tecla("Enter")
        tela.get_by_role("dialog", name="Cópia restaurada").wait_for()
        t.foto("restaurada")
        with tela.expect_navigation():
            t.acionar("Continuar")
        t.esperar("Guardadas antes de uma restauração")

        # Tudo no lugar
        with no_ar.banco() as con:
            um = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
            assert um("SELECT count(*) FROM questao") == 40
            assert um("SELECT count(*) FROM resposta") == 0
            assert um("SELECT count(*) FROM questao WHERE no IS NULL") == 0
            assert um("SELECT count(*) FROM texto_associado") == 1
            assert um("SELECT count(*) FROM questao WHERE texto IS NOT NULL") == 4
            assert um("SELECT situacao FROM questao WHERE codigo = 20") == "anulada"
            assert um("SELECT count(*) FROM questao WHERE resposta IS NULL") == 2  # a anulada e a discursiva
            assert um("SELECT gabarito FROM prova") == "definitivo"
            assert um("SELECT count(*) FROM no") == 11
