import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta

from scripts.robo_facebook import pedido, postar


def _unidade(nome):
    pedido.conferir_nome(nome)
    return f"robo-facebook-post-{nome}"


def _chamar(comando):
    try:
        return subprocess.run(comando, capture_output=True, text=True, timeout=120, check=False)
    except (subprocess.TimeoutExpired, OSError) as erro:
        return subprocess.CompletedProcess(comando, 1, "", str(erro))


def _arquivos(robo, nome):
    timer = f"{_unidade(nome)}.timer"
    return [
        robo.unidades / timer,
        robo.unidades / f"{_unidade(nome)}.service",
        robo.unidades / "timers.target.wants" / timer,
    ]


def _citado(argumento):
    escapado = str(argumento).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return f'"{escapado}"'


def unidades(nome, selo, quando):
    comando = [sys.executable, "-m", "scripts.robo_facebook", "marcado", nome, selo, quando.isoformat()]
    servico = f"""[Unit]
Description=Post marcado do Facebook: {nome}
CollectMode=inactive-or-failed

[Service]
WorkingDirectory={str(postar.RAIZ).replace("%", "%%")}
ExecStart={" ".join(_citado(a) for a in comando)}
KillMode=mixed
TimeoutStopSec=90
"""
    timer = f"""[Unit]
Description=Hora do post do Facebook: {nome}

[Timer]
OnCalendar=@{int(quando.timestamp())}
OnStartupSec=2min
AccuracySec=1s

[Install]
WantedBy=timers.target
"""
    return timer, servico


def _tem_linger():
    feito = _chamar(["loginctl", "show-user", str(os.getuid()), "-p", "Linger", "--value"])
    return feito.stdout.strip() == "yes"


def _apagar(robo, nome):
    _chamar(["systemctl", "--user", "stop", f"{_unidade(nome)}.timer"])
    for arquivo in _arquivos(robo, nome):
        arquivo.unlink(missing_ok=True)
    _chamar(["systemctl", "--user", "daemon-reload"])


def _gravar(robo, nome, selo, quando):
    robo.unidades.mkdir(parents=True, exist_ok=True)
    timer, servico, link = _arquivos(robo, nome)
    if os.path.lexists(link):
        raise pedido.Recusado("este post já está marcado: desmarque antes")
    criados = []
    try:
        for arquivo, texto in zip((timer, servico), unidades(nome, selo, quando), strict=True):
            with arquivo.open("x", encoding="utf-8") as novo:
                criados.append(arquivo)
                novo.write(texto)
    except OSError as erro:
        for arquivo in criados:
            arquivo.unlink(missing_ok=True)
        raise pedido.Recusado("não consegui gravar as unidades; confira antes de marcar") from erro
    for passo in (["daemon-reload"], ["enable", "--now", f"{_unidade(nome)}.timer"]):
        feito = _chamar(["systemctl", "--user", *passo])
        if feito.returncode:
            _apagar(robo, nome)
            raise pedido.Recusado(f"não consegui marcar: {feito.stderr.strip()}")


def marcar(robo, nome, selo, hora):
    quando = datetime.fromisoformat(hora)
    if quando.tzinfo is None:
        raise pedido.Recusado("diga o fuso na hora, como 2026-12-27T10:00-03:00")
    if quando <= datetime.now().astimezone():
        raise pedido.Recusado("essa hora já passou")
    if pedido.selo(pedido.ler(robo.casa, nome)) != selo:
        raise pedido.Recusado("o selo não é o deste texto, público e anexos")
    if os.path.lexists(_arquivos(robo, nome)[0]):
        raise pedido.Recusado("este post já está marcado: desmarque antes")
    _gravar(robo, nome, selo, quando)
    dito = f"MARCADO: {nome} sai em {quando.isoformat()}"
    if _tem_linger():
        return dito
    return f"{dito}. ATENÇÃO: sem linger, depois de reiniciar só sai com login; rode `loginctl enable-linger`"


def _limite(quando):
    return quando + timedelta(seconds=postar.PRAZO_DA_ESPERA_S)


def _perdido(robo, nome, quando):
    tentativa = robo.casa / "tentativas" / f"{nome}.json"
    if tentativa.exists():
        if json.loads(tentativa.read_text(encoding="utf-8")).get("estado") == "SAIU":
            return f"JÁ SAIU: {nome}"
        return "PODE TER SAÍDO: já houve uma tentativa; olhar o perfil, não repetir"
    if datetime.now().astimezone() > _limite(quando):
        return f"NÃO SAIU: a máquina não rodou na hora marcada ({quando.isoformat()}); marcar de novo"
    return ""


def disparar(robo, nome, selo, hora):
    timer, servico, _ = _arquivos(robo, nome)
    quando = datetime.fromisoformat(hora)
    falta = (quando - datetime.now().astimezone()).total_seconds()
    if falta > 60:
        return f"AINDA NÃO: {nome} sai em {quando.isoformat()}"
    time.sleep(max(falta, 0))
    for arquivo, texto in zip((timer, servico), unidades(nome, selo, quando), strict=True):
        if not arquivo.is_file() or arquivo.read_text(encoding="utf-8") != texto:
            return "RECUSADO: agendamento cancelado ou alterado"
    dito = _perdido(robo, nome, quando)
    if not dito:
        dito = postar.enviar(robo, nome, selo, (_limite(quando) - datetime.now().astimezone()).total_seconds())
    elif not dito.startswith("JÁ SAIU:"):
        robo.avisar(f"Robô do Facebook, post {nome}: {dito}")
    _apagar(robo, nome)
    return dito


def _de_pe(unidade):
    feito = _chamar(["systemctl", "--user", "show", "-p", "ActiveState", "--value", unidade])
    return feito.stdout.strip() not in {"inactive", "failed"}


def desmarcar(robo, nome):
    unidades_do_post = [f"{_unidade(nome)}.{tipo}" for tipo in ("timer", "service")]
    gravado = any(a.exists() for a in _arquivos(robo, nome))
    havia = [u for u in unidades_do_post if _de_pe(u)]
    _apagar(robo, nome)
    _chamar(["systemctl", "--user", "stop", unidades_do_post[1]])
    ficou = [u for u in unidades_do_post if _de_pe(u)]
    if ficou:
        return f"NÃO DESMARQUEI: ainda de pé: {', '.join(ficou)}"
    if (robo.casa / "tentativas" / f"{nome}.json").exists():
        return f"PAREI, MAS PODE TER SAÍDO: {nome} já tinha começado; olhar o perfil, não repetir"
    return f"DESMARCADO: {nome}" if havia or gravado else f"NADA MARCADO: {nome}"
