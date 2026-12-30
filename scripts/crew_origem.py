import io
import os
import re
import shlex
import subprocess
import tarfile

Fail = None
crew = None

PASSO = "passar"
MAQUINAS = {"mac": "fm-mac", "pc": "windows-pc"}
DO_SISTEMA = (".DS_Store", "Thumbs.db", "desktop.ini")
TETO_DE_ARQUIVOS = 60
TETO_DE_BYTES = 5_000_000
SEGUNDOS = 90
CASA_DO_MAC = re.compile(r"^/Users/[^/]+(?=/)")
CASA_DO_PC = re.compile(r"^[A-Za-z]:/Users/[^/]+(?=/)", re.I)


def separar(origem):
    maquina, sinal, caminho = origem.partition(":")
    if sinal and maquina in MAQUINAS:
        return maquina, caminho.replace("\\", "/") if maquina == "pc" else caminho
    return None, origem


def da_maquina_dele(origem):
    return separar(origem)[0] is not None


def publica(origem):
    maquina, caminho = separar(origem)
    casa = CASA_DO_PC if maquina == "pc" else CASA_DO_MAC
    return "%s:%s" % (maquina, casa.sub("~", caminho).replace("`", "").replace("<", ""))


def pasta_e_nome(maquina, caminho):
    limpo = caminho.rstrip("/")
    pasta, nome = os.path.split(limpo)
    absoluto = limpo.startswith(("/", "~/")) if maquina == "mac" else limpo.startswith("~/") or re.match(r"[A-Za-z]:/", limpo)
    if not absoluto or nome in ("", ".", "..", "~") or re.search(r"[\x00-\x1f]", limpo):
        raise Fail(PASSO, "dê o caminho inteiro na máquina dele, como %s:~/Downloads/pasta" % maquina)
    return pasta, nome


def comando_do_tar(maquina, caminho):
    pasta, nome = pasta_e_nome(maquina, caminho)
    if maquina == "mac":
        onde = '"$HOME"' + shlex.quote(pasta[1:]) if pasta.startswith("~") else shlex.quote(pasta)
        return "COPYFILE_DISABLE=1 tar -cf - -C %s %s" % (onde, shlex.quote("./" + nome))
    if re.search(r'["%&|<>^!]', caminho):
        raise Fail(PASSO, "o caminho no PC tem um sinal que não sei passar com segurança: %s" % caminho)
    onde = "%USERPROFILE%" + pasta[1:] if pasta.startswith("~") else pasta + "/." if pasta.endswith(":") else pasta
    return 'tar -cf - -C "%s" "./%s"' % (onde, nome)


def pacote(maquina, comando):
    argv = ["timeout", str(SEGUNDOS), "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", MAQUINAS[maquina], comando]
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as ssh:
        conteudo = ssh.stdout.read(TETO_DE_BYTES + 1)
        if len(conteudo) > TETO_DE_BYTES:
            ssh.kill()
            raise Fail(PASSO, "a entrega passa de %d MB: confira se é mesmo essa a pasta" % (TETO_DE_BYTES // 1_000_000))
    if ssh.returncode:
        raise Fail(PASSO, "não peguei o original na máquina dele (%s): caminho errado ou máquina desligada" % maquina)
    return conteudo


def abrir_pacote(conteudo, nome):
    achados = {}
    with tarfile.open(fileobj=io.BytesIO(conteudo)) as tar:
        for membro in tar:
            relativo = os.path.relpath(os.path.normpath(membro.name), nome)
            if membro.isdir() or os.path.basename(relativo) in DO_SISTEMA:
                continue
            if not membro.isreg() or relativo.startswith("..") or os.path.isabs(relativo):
                raise Fail(PASSO, "%s não é arquivo comum; atalho não entra" % membro.name)
            guardar(achados, "" if relativo == "." else relativo, tar.extractfile(membro).read())
    return achados


def guardar(achados, relativo, conteudo):
    achados[relativo] = conteudo
    if len(achados) > TETO_DE_ARQUIVOS:
        raise Fail(PASSO, "mais de %d arquivos: confira se é mesmo essa a pasta" % TETO_DE_ARQUIVOS)


def desta_maquina(origem):
    if os.path.islink(origem) or not os.path.exists(origem):
        raise Fail(PASSO, "a origem %s não existe ou é um atalho" % origem)
    memoria = io.BytesIO()
    nome = os.path.basename(os.path.abspath(origem))
    with tarfile.open(fileobj=memoria, mode="w") as tar:
        tar.add(origem, arcname=nome)
    return nome, memoria.getvalue()


def trazer(origem):
    maquina, caminho = separar(origem)
    if maquina:
        nome, conteudo = pasta_e_nome(maquina, caminho)[1], pacote(maquina, comando_do_tar(maquina, caminho))
    else:
        nome, conteudo = desta_maquina(origem)
    achados = abrir_pacote(conteudo, nome)
    if not achados:
        raise Fail(PASSO, "a origem %s está vazia" % origem)
    return nome, achados
