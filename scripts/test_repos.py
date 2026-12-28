import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from scripts.test_logins import LoginsCase

RAIZ = Path(__file__).resolve().parent.parent
REPOS = json.loads((RAIZ / "repos.json").read_text(encoding="utf-8"))
CASCA = 'set -euo pipefail\nHOME=/casa\nGH_OWNER=dono\nstep() { :; }\ngit() { echo "git $*" >&2; }\n'


def clones_da_vps():
    texto = (RAIZ / "scripts" / "vps-setup.sh").read_text(encoding="utf-8")
    trecho = texto.split('step "repos from repos.json"\n')[1].split("\nstep ")[0]
    feito = subprocess.run(
        ["bash", "-c", CASCA + trecho], capture_output=True, text=True, check=True, env={"PATH": "/usr/bin:/bin"}
    )
    return {
        linha.split()[-1]: linha.split()[-2] for linha in feito.stderr.splitlines() if linha.startswith("git clone")
    }


class Repos(LoginsCase):
    def test_o_nova_ai_aponta_para_o_nome_novo_no_github_e_guarda_o_apelido_e_a_pasta(self):
        self.assertEqual(REPOS["Nova-AI"]["remote"], "https://github.com/{dono}/encenario")
        self.assertEqual(REPOS["Nova-AI"]["path"], "~/Nova-AI")

    def test_a_vps_clona_cada_repo_do_endereco_que_o_repos_json_diz(self):
        clones = clones_da_vps()
        self.assertIn("/casa/Nova-AI", clones)
        esperados = {r["path"].replace("~", "/casa"): r["remote"].replace("{dono}", "dono") for r in REPOS.values()}
        self.assertEqual(clones, {pasta: esperados[pasta] for pasta in clones})

    def test_o_segredo_do_nova_ai_e_conferido_no_repo_com_o_nome_novo(self):
        logins, pedidos = self.cru(), []
        logins.gh = lambda argv: pedidos.append(argv[0]) or (0, "CHAVE_PRIVADA_DE_ATUALIZACAO\n", "")
        item = next(i for i in self.crew.load("config/logins.json")["itens"] if i["servico"] == "Nova-AI")
        with mock.patch.dict(os.environ, CREW_REPOS=str(RAIZ / "repos.json")):
            self.assertEqual(logins.nomes_dos_segredos(item["repo"], item["environment"]), [item["nome"]])
        self.assertRegex(pedidos[0], r"^repos/[^/]+/encenario/environments/release/secrets$")


if __name__ == "__main__":
    unittest.main()
