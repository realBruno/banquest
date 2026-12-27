# Banquest em contêiner. Para instalar e abrir, veja INSTALAR.md.
FROM python:3.12-slim

WORKDIR /banquest
COPY requisitos.txt .
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore -r requisitos.txt

COPY programa ./programa
RUN chmod -R a+rX programa

# /dados guarda as questões, as respostas e as figuras; /copias, as cópias de segurança. Os dois ficam fora do contêiner.
RUN mkdir /dados /copias && chown 1000:1000 /dados /copias
ENV PLATAFORMA_ESTUDO_DADOS=/dados HOME=/copias PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 1000:1000

# 8641: este computador. 8642: o celular, quando ligado em Preferências.
EXPOSE 8641 8642
HEALTHCHECK --interval=1m --timeout=10s --start-period=1m \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8641/').close()"]
CMD ["python", "-m", "programa", "--no-conteiner", "--sem-navegador"]
