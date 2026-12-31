import json
import sys
from pathlib import Path

from scripts.fabrica import porteiro
from scripts.freios.registro_da_pr import com_veredito, do_head_de, sim_registrado
from scripts.freios.registro_texto import igual, valores_de
from scripts.mutar import relatorio

APROVADA = "Mutação aprovada"
SEM_MEDIDA = "Linguagem sem medição"
REVISORES = 2


def da_fabrica(nomes):
    return any(porteiro.reservado(nome, conserto=True) for nome in nomes)


def falta_da_segunda(registros, nomes, head):
    if not da_fabrica(nomes):
        return False
    oficiais = [r for r in registros if getattr(r, "revisao_do_dono", None) == head]
    revisores = {
        revisor.lower()
        for textos in do_head_de(com_veredito(oficiais), head)
        if "CLEAN" in valores_de(textos, "Veredito")
        for revisor in valores_de(textos, "Revisor")
    }
    return len(revisores) < REVISORES


def pede_pessoa(registros, head):
    ditos = [
        valor
        for textos in do_head_de(com_veredito(registros), head)
        for valor in valores_de(textos, "Exige pessoa")
        if igual(valor, "sim") or igual(valor, "dúvida")
    ]
    if not ditos or any(sim_registrado(r, head) for r in registros):
        return None
    return f"o registro de revisão diz Exige pessoa: {ditos[-1]}"


def medicao(pedir, head):
    rota = f"actions/workflows/agent-review.yml/runs?head_sha={head}&event=pull_request&per_page=100"
    for run in sorted(pedir(rota)["workflow_runs"], key=lambda um: um["id"], reverse=True):
        for job in pedir(f"actions/runs/{run['id']}/jobs?per_page=100")["jobs"]:
            if job["name"].split(" / ")[0] == "mutacao" and job["conclusion"] != "skipped":
                feitos = {passo["name"] for passo in job["steps"] if passo["conclusion"] == "success"}
                return {
                    "url": job["html_url"],
                    "aprovada": job["conclusion"] == "success" and APROVADA in feitos,
                    "sem_medida": SEM_MEDIDA in feitos,
                }
    return None


def main(argv):
    medida, saida, resumo = argv
    dados = json.loads(Path(medida).read_text(encoding="utf-8"))
    aprovada = "nao" if relatorio.codigo_de_saida(dados) else "sim"
    sem_medida = "sim" if dados["nao_conferidos"] else "nao"
    with open(saida, "a", encoding="utf-8") as arquivo:
        arquivo.write(f"aprovada={aprovada}\nsem_medida={sem_medida}\n")
    with open(resumo, "a", encoding="utf-8") as arquivo:
        arquivo.write(f"~~~~\n{relatorio.texto(dados)}\n~~~~\n")


if __name__ == "__main__":
    main(sys.argv[1:])
