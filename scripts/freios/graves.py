import re

from scripts.freios.registro_texto import igual, linhas_que_valem, valores_de

GRAVES = (
    ".github/workflows/",
    ".github/actions/",
    ".githooks/",
    ".sandcastle/",
    "scripts/freios/",
    "scripts/fabrica/",
    ".pi/extensions/lib/chief-trava",
    ".pi/extensions/crew-trava",
    ".pi/extensions/crew-aprovacao",
    "scripts/crew_mesclar",
    "scripts/crew_ciclo_recursos",
    "scripts/crew_cota",
    "scripts/crew_porta",
    ".agents/skills/buy-domain/",
    ".agents/skills/aapanel/",
    "config/logins.json",
    "model_routing.json",
    "repos.json",
    "scripts/agy_",
    "scripts/apagar",
    "scripts/chave_pagina",
    "scripts/coletor/pessoa",
    "scripts/coletor/segredo",
    "scripts/coletor/filtro",
    "scripts/coletor/vps_trava",
    "scripts/crew_filtro",
    "scripts/coletor/x_conta",
    "scripts/coletor/x_entrada",
    "scripts/linkedin_direto",
    "scripts/logins",
    "scripts/pagina_skills/",
    "scripts/pessoal",
    "scripts/pods/",
    "scripts/posts_x/",
    "scripts/robo_facebook/",
    "scripts/vps-",
    "scripts/video/observa/precos",
    "scripts/video/observa/cota",
    "scripts/video/publicar/",
)


def grave(arquivos):
    return not arquivos or any(
        nome.lower().startswith(GRAVES) or re.search(r"(^|/)\.env(\.|$)", nome.lower()) for nome in arquivos
    )


def sim_registrado(registro, head):
    if getattr(registro, "revisao_do_dono", None) != head:
        return False
    linhas = [linha.texto for linha in linhas_que_valem(registro)]
    return (
        registro.startswith("Registro de revisão independente\n\n")
        and valores_de(linhas, "Head") == [head]
        and valores_de(linhas, "Veredito") == ["CLEAN"]
        and len(valores_de(linhas, "Sim do dono")) == 1
        and bool(re.search(r"(?m)^Exige pessoa: sim\nSim do dono: .*\w.*\nAchados:", registro))
    )


def veto(pr, pareceres):
    if paradas := pr.etiquetas & {"agent:blocked", "needs-a-human"}:
        return f"PR bloqueada por {sorted(paradas)[0]}"
    corpo = [linha.texto for linha in linhas_que_valem(pr.corpo)]
    if valores_de(corpo, "Door") != ["two-way"]:
        return "Door precisa ser two-way, uma única vez"
    if any(igual(v, "sim") for linhas in [corpo, *pareceres] for v in valores_de(linhas, "Exige pessoa")):
        if not any(sim_registrado(r, pr.head) for r in pr.registros):
            return "Exige pessoa: sim; falta Sim do dono no registro oficial deste head"
    return None
