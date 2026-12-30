import json
from typing import NamedTuple

from scripts.freios.instalar import APP_DO_ACTIONS, Falha, chamar, descrever, protecao_atual, rodar

REGRA = "Main: só o app da versão pula os checks"
EXIGE_CHECKS = "required_status_checks"
LEVADOS = {"url", EXIGE_CHECKS, "enforce_admins", "allow_force_pushes", "allow_deletions"}


class Troca(NamedTuple):
    slug: str
    app: int


def alvo_da_principal():
    return {"target": "branch", "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}}


def regra_da_main(app, checks, em_dia_com_a_main):
    exigidos = [
        {"context": nome} if quem is None else {"context": nome, "integration_id": quem} for nome, quem in checks
    ]
    parametros = {"strict_required_status_checks_policy": em_dia_com_a_main, EXIGE_CHECKS: exigidos}
    return {
        "name": REGRA,
        **alvo_da_principal(),
        "enforcement": "active",
        "bypass_actors": [{"actor_id": app, "actor_type": "Integration", "bypass_mode": "always"}],
        "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}, {"type": EXIGE_CHECKS, "parameters": parametros}],
    }


def ler_regra(slug, rodar_=rodar):
    regras = json.loads(rodar_(["gh", "api", f"repos/{slug}/rulesets?per_page=100"]))
    numero = next((regra["id"] for regra in regras if regra["name"] == REGRA), None)
    return None if numero is None else json.loads(rodar_(["gh", "api", f"repos/{slug}/rulesets/{numero}"]))


def checks_da_regra(regra):
    parametros = next((r["parameters"] for r in (regra or {}).get("rules", []) if r["type"] == EXIGE_CHECKS), {})
    checks = [(c["context"], c.get("integration_id")) for c in parametros.get(EXIGE_CHECKS, [])]
    return checks, parametros.get("strict_required_status_checks_policy", False)


def checks_da_protecao(protecao):
    exigidos = (protecao or {}).get(EXIGE_CHECKS) or {}
    checks = [(c["context"], c.get("app_id")) for c in exigidos.get("checks", [])]
    return checks, exigidos.get("strict", False)


def igual(atual, certa):
    def essencial(regra):
        checks, em_dia_com_a_main = checks_da_regra(regra)
        return set(checks), em_dia_com_a_main, {r["type"] for r in regra.get("rules", [])}

    campos = ("target", "enforcement", "bypass_actors", "conditions")
    return all(atual.get(campo) == certa[campo] for campo in campos) and essencial(atual) == essencial(certa)


def exigir_que_nada_se_perca(protecao):
    def ligado(valor):
        return valor.get("enabled", True) if isinstance(valor, dict) else bool(valor)

    sobram = sorted(nome for nome, valor in (protecao or {}).items() if nome not in LEVADOS and ligado(valor))
    if sobram:
        raise Falha(
            f"a proteção antiga também tem {', '.join(sobram)}, que o ruleset não leva: nada mudou, decida isso antes"
        )


def regra_certa(slug, app, protecao, atual):
    if app <= 0 or app == APP_DO_ACTIONS:
        raise Falha(
            f"o app {app} não serve: use o App ID do GitHub App da versão, nunca o do GitHub Actions, que todo workflow usa"
        )
    exigir_que_nada_se_perca(protecao)
    antigos, estrita = checks_da_protecao(protecao)
    novos, estrito = checks_da_regra(atual)
    checks = list(dict.fromkeys([*antigos, *novos]))
    if not checks:
        raise Falha(f"a main de {slug} não exige nenhum check hoje: não há o que levar para o ruleset")
    return regra_da_main(app, checks, estrita or estrito)


def ramo_padrao(slug, rodar_):
    return rodar_(["gh", "repo", "view", slug, "--json", "defaultBranchRef", "-q", ".defaultBranchRef.name"]).strip()


def trocar_protecao(troca, aplicar, saida, rodar_=rodar):
    slug, app = troca
    ramo = ramo_padrao(slug, rodar_)
    protecao, atual = protecao_atual(slug, ramo, rodar_), ler_regra(slug, rodar_)
    certa = regra_certa(slug, app, protecao, atual)

    def fazer(chamada):
        if aplicar:
            chamar(chamada, rodar_)
        saida.write(("feito: " if aplicar else "faria: ") + descrever(chamada) + "\n")

    if atual is None:
        fazer(("POST", f"repos/{slug}/rulesets", certa))
    elif not igual(atual, certa):
        fazer(("PUT", f"repos/{slug}/rulesets/{atual['id']}", certa))
    elif protecao is None:
        saida.write(f"em dia: a {ramo} de {slug} já está no ruleset, nada mudou\n")
        return
    if aplicar and not igual(ler_regra(slug, rodar_) or {}, certa):
        raise Falha(f"o ruleset de {slug} não ficou como o pedido: não toquei na proteção antiga da {ramo}")
    if protecao is not None:
        fazer(("DELETE", f"repos/{slug}/branches/{ramo}/protection", None))


def protecao_pela_regra(slug, ramo, checks, rodar_=rodar):
    regra = ler_regra(slug, rodar_)
    if regra is None or regra.get("enforcement") == "disabled":
        return None
    alvo_certo = all(regra.get(campo) == valor for campo, valor in alvo_da_principal().items())
    if regra.get("enforcement") != "active" or not alvo_certo or not ramo or ramo_padrao(slug, rodar_) != ramo:
        raise Falha(f"não foi possível confirmar que o ruleset de {slug} protege a principal {ramo}")
    exigidos = [{"context": nome, "app_id": quem} for nome, quem in checks_da_regra(regra)[0]]
    faltam = [nome for nome in checks if nome not in {c["context"] for c in exigidos}]
    if faltam:
        raise Falha(
            f"o ruleset da main de {slug} não exige {', '.join(faltam)}: ponha-os nele; a proteção antiga barraria o app da versão"
        )
    return {EXIGE_CHECKS: {"checks": exigidos}, "enforce_admins": {"enabled": True}}
