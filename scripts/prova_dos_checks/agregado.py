import itertools
import re
from dataclasses import dataclass

from scripts.prova_dos_checks import formato, shell
from scripts.prova_dos_checks.formato import Inconclusivo

WORKFLOW = ".github/workflows/freios.yml"
JOB, NOME = "freios", "Freios"
EXIGIDOS = ("regras", "testes", "navegador", "robo")
RESULTADOS = ("success", "failure", "cancelled", "skipped", "")
SEMPRE = ("always()", "${{ always() }}")
NEM_SEMPRE = ("false", "${{ false }}", "success()", "${{ success() }}", "${{ !cancelled() }}")
ACEITO, REGRESSAO, INCONCLUSIVO = "ACEITO", "REGRESSÃO", "INCONCLUSIVO"
EXPRESSAO = re.compile(r"\$\{\{ *needs\.([A-Za-z0-9_-]+)\.result *\}\}")
AMBIENTE_DO_SHELL = {"PATH", "BASH_ENV", "ENV", "SHELLOPTS", "BASHOPTS"}


@dataclass(frozen=True)
class Parecer:
    veredito: str
    motivos: tuple = ()
    combinacoes: int = 0
    verdes: int = 0


def _continua_no_erro(campos, onde):
    if "continue-on-error" not in campos:
        return []
    valor = formato.escalar(campos["continue-on-error"], "continue-on-error")
    if valor == "false":
        return []
    if valor != "true":
        raise Inconclusivo(f"continue-on-error de {onde} depende de expressão")
    return [f"continue-on-error: {onde} pode falhar e o check seguir verde"]


def _condicao_do_passo(passo):
    if "if" not in passo:
        return []
    valor = formato.escalar(passo["if"], "if do passo")
    if valor in (*SEMPRE, "true", "${{ true }}"):
        return []
    if valor in ("false", "${{ false }}"):
        return ["if-do-passo: o passo nunca roda e o job termina verde"]
    raise Inconclusivo(f"não sei avaliar o if do passo: {valor}")


def _estrutura(jobs, job, passo):
    motivos = []
    if "name" not in job or formato.escalar(job["name"], "name") != NOME:
        motivos.append(f"nome: o job não se chama {NOME}, o check exigido")
    condicao = formato.escalar(job["if"], "if do job") if "if" in job else None
    if condicao is None or condicao in NEM_SEMPRE:
        motivos.append("if-do-job: sem always() o check é pulado quando uma etapa falha, e pulado conta como verde")
    elif condicao not in SEMPRE:
        raise Inconclusivo(f"não sei avaliar o if do job: {condicao}")
    needs = formato.lista(job["needs"], "needs") if "needs" in job else []
    faltam = [nome for nome in EXIGIDOS if nome not in needs]
    if faltam:
        motivos.append(f"needs: o check não espera {', '.join(faltam)}")
    extras = [nome for nome in needs if nome not in EXIGIDOS]
    if extras:
        raise Inconclusivo(f"needs tem job que o controle não simula: {', '.join(extras)}")
    for nome in EXIGIDOS:
        if nome not in jobs:
            raise Inconclusivo(f"o job «{nome}» não existe no workflow")
        motivos += _continua_no_erro(formato.mapa(jobs[nome], nome, 4), f"o job {nome}")
    motivos += _continua_no_erro(job, "o agregado") + _continua_no_erro(passo, "o passo")
    return motivos + _condicao_do_passo(passo), needs


def _ambiente(passo):
    if "env" not in passo:
        return {}
    valor, filhas = passo["env"]
    uteis = [linha for linha in filhas if linha.strip()]
    if valor or not uteis:
        raise Inconclusivo("«env» do passo não é um mapa")
    ambiente = {}
    for nome, campo in formato.campos(filhas, len(uteis[0]) - len(uteis[0].lstrip(" "))).items():
        texto = formato.escalar(campo, nome)
        expressao = EXPRESSAO.fullmatch(texto)
        if nome in AMBIENTE_DO_SHELL or not (expressao or re.fullmatch(r"[A-Za-z0-9_-]+", texto)):
            raise Inconclusivo(f"não sei avaliar «{nome}» no env do passo")
        ambiente[nome] = (expressao[1], None) if expressao else (None, texto)
    return ambiente


def _comportamento(passo, needs):
    if "run" not in passo:
        raise Inconclusivo("o passo não tem «run»")
    roteiro = formato.bloco(passo["run"], "run")
    pipefail = "shell" in passo
    if pipefail and formato.escalar(passo["shell"], "shell") != "bash":
        raise Inconclusivo("o passo usa um shell que o controle não simula")
    ambiente = _ambiente(passo)
    shell.conferir(roteiro, ambiente)
    combinacoes = list(itertools.product(RESULTADOS, repeat=len(EXIGIDOS)))
    verdes, errados = 0, {}
    for combinacao in combinacoes:
        resultados = dict(zip(EXIGIDOS, combinacao, strict=True))
        vistos = {nome: valor if nome in needs else "" for nome, valor in resultados.items()}
        valores = {n: literal if job is None else vistos.get(job, "") for n, (job, literal) in ambiente.items()}
        expandido = EXPRESSAO.sub(lambda achado, vistos=vistos: vistos.get(achado[1], ""), roteiro)
        if "${{" in expandido:
            raise Inconclusivo("o run tem expressão que o controle não sabe avaliar")
        verde = shell.executar(expandido, valores, pipefail) == 0
        verdes += verde
        if verde != all(valor == "success" for valor in combinacao):
            caso = ", ".join(f"{nome}={valor or 'ausente'}" for nome, valor in resultados.items())
            errados.setdefault("falso-verde: aceitou" if verde else "falso-vermelho: recusou", []).append(caso)
    motivos = [f"{tipo} {len(casos)} combinações, como {casos[0]}" for tipo, casos in errados.items()]
    return motivos, len(combinacoes), verdes


def julgar(texto):
    try:
        jobs = formato.jobs(texto)
        if JOB not in jobs:
            raise Inconclusivo(f"o workflow não tem o job «{JOB}»")
        job = formato.mapa(jobs[JOB], JOB, 4)
        estranhas = sorted(
            set(job) - {"name", "if", "needs", "runs-on", "timeout-minutes", "steps", "continue-on-error"}
        )
        if estranhas or "steps" not in job:
            raise Inconclusivo(f"chaves do agregado que o controle não sabe julgar: {', '.join(estranhas) or 'steps'}")
        passo = formato.passo_unico(job["steps"])
        estranhas = sorted(set(passo) - {"name", "id", "if", "env", "run", "shell", "continue-on-error"})
        if estranhas:
            raise Inconclusivo(f"chaves do passo que o controle não sabe julgar: {', '.join(estranhas)}")
        estrutura, needs = _estrutura(jobs, job, passo)
        comportamento, combinacoes, verdes = _comportamento(passo, needs)
    except Inconclusivo as motivo:
        return Parecer(INCONCLUSIVO, (str(motivo),))
    motivos = tuple(estrutura + comportamento)
    return Parecer(REGRESSAO if motivos else ACEITO, motivos, combinacoes, verdes)
