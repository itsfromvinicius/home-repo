import re
import unittest
from datetime import datetime, timezone
from unittest import mock

from scripts.fabrica import atualiza_pr, entrada, estado, paradas, passo
from scripts.fabrica.test_passo import HEAD, VELHO
from scripts.fabrica.test_rigor import ARMA, Protegida, oficial


def parecer(head, dito, revisor):
    dados = oficial(revisor, head=head, pessoa=dito)
    corpo = re.sub(r"Muda o produto: .*\n", "", dados["body"])
    return dict(dados, body=corpo.replace("Exige pessoa:", f"Muda o produto: {dito}\nExige pessoa:"))


class PerguntaAoDono(unittest.TestCase):
    def test_conflito_nao_apaga_a_pergunta_de_produto(self):
        api = Protegida("scripts/x.py")
        api.pr["head"]["sha"] = VELHO
        api.revisoes = [parecer(VELHO, "sim", 1)]

        def editar(*args):
            if "--add-label" in args:
                api.pr["labels"] = [*api.pr["labels"], {"name": args[-1]}]
                agora = datetime.now(timezone.utc).isoformat()
                api.eventos.append({"event": "labeled", "label": {"name": args[-1]}, "created_at": agora})
            if "--remove-label" in args:
                api.pr["labels"] = [um for um in api.pr["labels"] if um["name"] != args[-1]]

        def paginas(*args):
            return [api.comentarios if "/comments" in args[-1] else api.eventos]

        with (
            mock.patch.object(passo, "exigir", side_effect=editar) as gh,
            mock.patch.object(entrada, "permissao_por_id", return_value="write"),
            mock.patch.object(atualiza_pr, "api", side_effect=paginas),
            mock.patch.object(paradas, "explicar"),
        ):
            passo.automatico(api, 12, "agenda", VELHO)
            self.assertEqual([{"name": estado.PESSOA}], api.pr["labels"])
            github = atualiza_pr.GitHub.__new__(atualiza_pr.GitHub)
            github.raiz = "repos/o/r"
            espera = bool(github.espera(api.pr)) if hasattr(github, "espera") else False
            detalhe = {"headRefOid": VELHO, "mergeStateStatus": "DIRTY", "espera_sim": espera}
            if not atualiza_pr.impedimento(api.pr, detalhe, "main", api.repositorio):
                estado.reservar_conflito(gh, api.pr, espera)
                editar("--remove-label", estado.ATIVA)
            api.pr["head"]["sha"] = HEAD
            api.revisoes.append(parecer(HEAD, "não", 2))
            gh.reset_mock()
            passo.automatico(api, 12, "agenda", HEAD)
            self.assertNotIn(ARMA, [chamada.args for chamada in gh.call_args_list])


if __name__ == "__main__":
    unittest.main()
