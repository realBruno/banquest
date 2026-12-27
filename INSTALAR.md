# Como instalar e abrir o Banquest

O Banquest é usado no navegador. O endereço é sempre o mesmo, então dá para guardar nos favoritos:

**http://localhost:8641**

Há dois jeitos de instalar. Os dois usam os mesmos dados, mas só um pode estar ligado de cada vez.

## Com o Docker

Precisa do Docker com o Compose. Dentro da pasta do programa:

```bash
docker compose up -d
```

Na primeira vez, ele baixa o que falta e demora alguns minutos. Depois, o Banquest liga sozinho junto com o computador.

- **Desligar:** `docker compose stop`
- **Ligar de novo:** `docker compose start`
- **Atualizar** depois de mudar o programa: `docker compose up -d --build`

As questões, as respostas e as figuras ficam fora do contêiner. Atualizar ou apagar o contêiner não apaga nada.

**Quem já usa o Banquest sem o Docker** aponta para a pasta que já tem. Copie `exemplo.env` com o nome `.env` e
preencha a linha `BANQUEST_DADOS`. Antes de ligar o contêiner, desligue o programa em Preferências, Desligar o programa.

**Cópias de segurança:** preencha `BANQUEST_COPIAS` no `.env` com uma pasta sua, de preferência num disco externo. No
Banquest, em Preferências, Cópia de segurança, escolha a pasta `/copias`.

**Windows e Mac:** use `docker compose -f compose.portas.yaml up -d`. Para o celular, preencha `BANQUEST_NA_REDE` no
`.env` com o número do computador na rede de casa.

## Sem o Docker

Precisa do Python 3.12, no Linux. Dentro da pasta do programa:

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requisitos.txt
```

```bash
.venv/bin/python instalar_icone.py
```

O último comando põe o ícone na área de trabalho. Clicar nele liga o programa e abre uma aba no navegador. Fechar a aba
não desliga o programa: para isso, use Preferências, Desligar o programa.
