

def test_aviso_com_advérbio_abre_texto():
    """ "Leia atentamente o texto a seguir, para responder às questões de 1 a 4." abre um texto, como
    "Leia o texto a seguir..."."""
    from programa.fontes import fgv

    assert fgv._AVISO.search("Leia atentamente o texto a seguir, para responder às questões de 1 a 4.")
    assert fgv._AVISO.search("Leia atentamente os textos a seguir, para responder às questões de 5 a 7.")
    assert not fgv._AVISO.search("Leia atentamente as alternativas e marque a correta.")
