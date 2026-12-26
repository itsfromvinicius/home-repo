import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

from scripts.freios import principal

TIPOS = {
    "tamanho": "regra nossa", "funcoes": "regra nossa", "comentarios": "regra nossa", "sintaxe": "lint",
    "segredo": "segurança", "binario": "segurança", "dados_pessoais": "segurança", "depuracao": "regra nossa",
    "externos": "lint", "pasta_pessoal": "segurança", "skills": "regra nossa", "links": "regra nossa",
    "orcamento": "regra nossa", "autoria": "segurança",
}
CLASSE_DO_PREPARO = re.compile(r"\((.+)\)$")


def resumo(tempos):
    return f"{median(tempos):.2f} | {min(tempos):.2f} | {max(tempos):.2f}"


def lugares(nome):
    momentos = (("commit", principal.NO_COMMIT), ("push", principal.NO_PUSH))
    return ", ".join([lugar for lugar, lista in momentos if nome in {v.ID for v in lista}] + ["PR (2 vezes)", "main"])


def linhas_do_momento(titulo, medida):
    linhas = ["", f"## {titulo}", "", "| Check | Mediana s | Menor | Maior | Saída |", "|---|---|---|---|---|"]
    itens = {**medida["cada"], "**todos juntos**": medida["junto"]}
    return linhas + [f"| {nome} | {resumo(dados['tempos'])} | {max(dados['codigos'])} |" for nome, dados in itens.items()]


def linhas_dos_checks(medida):
    linhas = [f"## Verificações no repositório inteiro ({medida['processadores']} processadores)", "",
              "| Check | Tipo | Onde roda | Mediana s | Menor | Maior | Saída | Carga |", "|---|---|---|---|---|---|---|---|"]
    for nome, dados in sorted(medida["tudo"].items(), key=lambda par: -median(par[1]["tempos"])):
        linhas.append(f"| {nome} | {TIPOS[nome]} | {lugares(nome)} | {resumo(dados['tempos'])} | {max(dados['codigos'])} | {dados['carga']} |")
    for tipo, exemplo in medida["exemplos"].items():
        for momento in ("commit", "push"):
            linhas += linhas_do_momento(f"No {momento}, com um arquivo .{tipo} mudado", exemplo[momento])
    return linhas


def sem_medida(parte):
    rodada = parte["rodadas"][0]
    preparos = {achado[1] for achado in map(CLASSE_DO_PREPARO.search, [*rodada["pulados"], *rodada["falhas"]]) if achado}
    faltam = [teste for teste in rodada["suite"] if teste not in rodada["tempos"]]
    return [teste for teste in faltam if not any(teste.startswith(preparo + ".") for preparo in preparos)]


def tempos_por_teste(partes):
    por_teste = defaultdict(list)
    for rodada in (rodada for parte in partes for rodada in parte["rodadas"]):
        for nome, segundos in rodada["tempos"].items():
            por_teste[nome].append(segundos)
    return {nome: median(tempos) for nome, tempos in por_teste.items()}


def linha_da_parte(parte):
    rodadas = parte["rodadas"]
    falhas = {nome for rodada in rodadas for nome in rodada["falhas"]}
    procurar, rodar = (resumo([r[campo] for r in rodadas]).replace(" | ", ", ") for campo in ("descoberta", "execucao"))
    return f"| {parte['parte']} | {len(rodadas[0]['suite'])} | {len(rodadas[0]['pulados'])} | {len(falhas)} | {procurar} | {rodar} |"


def linhas_dos_testes(partes):
    linhas = ["", "## Testes, por parte", "", "| Parte | Testes | Pulados | Falhas | Procurar s (mediana, menor, maior) | Rodar s (mediana, menor, maior) |", "|---|---|---|---|---|---|"]
    linhas += [linha_da_parte(parte) for parte in partes]
    por_teste = tempos_por_teste(partes)
    por_modulo = defaultdict(float)
    for nome, segundos in por_teste.items():
        por_modulo[".".join(nome.split(".")[:-2])] += segundos
    for titulo, tempos in (("Módulos", por_modulo), ("Testes", por_teste)):
        linhas += ["", f"## {titulo} mais lentos, de {len(tempos)}", "", "| Nome | Mediana s |", "|---|---|"]
        linhas += [f"| `{nome}` | {tempos[nome]:.2f} |" for nome in sorted(tempos, key=lambda n: -tempos[n])[:30]]
    return linhas


def main():
    pasta = Path(sys.argv[1])
    checks = json.loads((pasta / "checks.json").read_text(encoding="utf-8"))
    partes = [json.loads(caminho.read_text(encoding="utf-8")) for caminho in sorted(pasta.glob("testes-*.json"))]
    esperados = {v.ID for v in principal.POR_ARQUIVO + principal.DO_REPOSITORIO} - {"testes"}
    problemas = [f"check sem medida: {nome}" for nome in sorted(esperados - set(checks["tudo"]))]
    problemas += [f"teste sem medida: {nome}" for parte in partes for nome in sem_medida(parte)]
    if len(partes) != 4:
        problemas.append(f"esperava 4 partes, vieram {len(partes)}")
    texto = "\n".join(linhas_dos_checks(checks) + linhas_dos_testes(partes)) + "\n"
    (pasta / "medida.md").write_text(texto, encoding="utf-8")
    if problemas:
        sys.exit("\n".join(problemas[:40]))


if __name__ == "__main__":
    main()
