import subprocess
from pathlib import Path

from scripts.posts_x import fila, vps_video

PARADO = "PARADO-vps"
SIMULADO = "robo-simulado"
CODIGO = Path(__file__).resolve().parent / "robo_vps"
CASA = Path.home() / "video-dados" / "robo-vps"
SESSAO_CAIU = "a sessão do X na VPS caiu: é preciso entrar de novo"
ROBO_PARADO = "o robô da VPS está parado"
ONDE = "vps"
PROVA_DE_THREAD = "PROVADA-thread-vps"
THREAD_SEM_PROVA = "o Robô ainda não posta thread: o teste de 26/12 parou antes de enviar e o conserto não foi provado"
SEM_THREAD = f"{THREAD_SEM_PROVA}. Nada foi marcado nem enviado. Escolha outro caminho"
LIMITE_DA_CHAMADA = 900
FRASES = {
    "reservado": "Sai pela VPS, sem precisar do seu PC",
    "largue": "O robô da VPS está começando",
    "fazendo": "Montando na VPS, costuma levar 1 min",
    "esperando": "Esperando a VPS",
    "desistiu_marcado": "a VPS não ficou pronta em 20 minutos",
    "desistiu": "a VPS não ficou pronta em 10 minutos",
    "caiu": "o robô caiu antes de abrir o X",
    "robo": "ROBÔ da VPS",
    "nao_pronto": "a VPS não está pronta",
}


def pede_alguem(motivo):
    return motivo == SESSAO_CAIU or motivo.startswith(ROBO_PARADO)


def entrada(motivo):
    if motivo.startswith(ROBO_PARADO):
        return f". Depois de olhar o X, apague {fila.PASTA / PARADO} para ele voltar"
    if SESSAO_CAIU not in motivo:
        return ""
    arquivo = CASA / "entrada.txt"
    link = arquivo.read_text(encoding="utf-8").strip() if arquivo.exists() else "o link da página de entrada"
    return f". Ligue a página com {CASA / 'login.sh'} ligar e mande a ele: {link}"


def robo(pasta):
    return CODIGO if pasta.resolve() == fila.PASTA.resolve() else pasta / SIMULADO


def casa(pasta):
    return CASA if pasta.resolve() == fila.PASTA.resolve() else pasta / "casa-vps"


def aceita_video(pasta):
    return vps_video.aceito(casa(pasta))


def estado_do_chrome():
    try:
        feito = subprocess.run(
            [str(CASA / "login.sh"), "estado"], capture_output=True, text=True, timeout=30, check=True
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    return dict(linha.split(": ", 1) for linha in feito.stdout.splitlines() if ": " in linha)


def motivo(pasta):
    if (pasta / PARADO).exists():
        return f"{ROBO_PARADO}: {(pasta / PARADO).read_text(encoding='utf-8').strip()}"
    estado = estado_do_chrome()
    if estado.get("chrome") != "active":
        return "o Chrome da VPS está desligado"
    if estado.get("página") == "active":
        return "a página de login da VPS está ligada"
    return "" if estado.get("logado no X") == "sim" else SESSAO_CAIU
