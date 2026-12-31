import base64
import unittest
from unittest.mock import Mock

from scripts.fabrica import documentos_rodada as docs
from scripts.fabrica.entrega import Recusa
from scripts.fabrica.test_ciclo_rodada import Github


def decisao():
    return dict(slug="prazo", criterios=["Difícil reverter", "Surpreendente", "Alternativas"], texto="# Prazo")


class Documentos(unittest.TestCase):
    def test_le_base_e_numera_apos_maior_adr(self):
        for caminhos, proximo in [([], "0001"), (["docs/adr/0012-x.md", "docs/adr/0003-y.md"], "0013")]:
            with self.subTest(proximo=proximo):
                git = Github()
                itens = [dict(path=p) for p in ["AGENTS.md", *caminhos, "README.md"]]
                itens.append(dict(path="GLOSSARY.md", sha="loja"))
                ler = git.ler
                arquivos = {
                    "git/trees/tree?recursive=1": dict(truncated=False, tree=itens),
                    "git/blobs/loja": dict(content=base64.b64encode("# Glossário".encode())),
                }
                git.ler = lambda rota, arquivos=arquivos, ler=ler: arquivos[rota] if rota in arquivos else ler(rota)
                base = docs.contexto(git, 7, "base")
                self.assertEqual(base["glossario"], "# Glossário")
                self.assertEqual(
                    docs.mudancas(base, dict(termos=[], adr=decisao())), {f"docs/adr/{proximo}-prazo.md": "# Prazo\n"}
                )

    def test_corrige_termo_unico_sem_regravar_inalterado(self):
        base = dict(glossario="# Loja\n\n**Prazo**: dias\n")
        for novo in ("**Entrega**", "**Tempo**", "**Prazo**"):
            with self.subTest(novo=novo):
                dados = dict(termos=[], correcoes=[("**Prazo**", novo)], adr=None)
                esperado = {} if novo == "**Prazo**" else {"GLOSSARY.md": f"# Loja\n\n{novo}: dias\n"}
                self.assertEqual(docs.mudancas(base, dados), esperado)

    def test_nao_substitui_prosa_ou_termo_ausente_ou_ambiguo(self):
        for trecho in ("dias", "**Entrega**", "**Prazo**"):
            with self.subTest(trecho=trecho), self.assertRaises(Recusa):
                docs.mudancas(
                    dict(glossario="**Prazo**: dias\nVer **Prazo**"),
                    dict(termos=[], correcoes=[(trecho, "**Novo**")], adr=None),
                )

    def test_teto_em_bytes_inclui_quebra_final(self):
        base = dict(glossario="# Loja")
        dados = dict(termos=["á" * 9995 + "a"], adr=None)
        self.assertEqual(len(docs.mudancas(base, dados)["GLOSSARY.md"].encode()), 20000)
        dados["termos"][0] += "b"
        with self.assertRaises(Recusa):
            docs.mudancas(base, dados)

    def test_adr_exige_tres_criterios_publicos(self):
        for criterios in (["a", "b"], ["a", "b", "c", "d"], ["a", "b", "/session/privada"]):
            with self.subTest(criterios=criterios), self.assertRaises(Recusa):
                docs.mudancas(dict(glossario="", ultimo=3), dict(termos=[], adr=dict(decisao(), criterios=criterios)))

    def test_atualiza_apenas_o_ramo_da_entrevista(self):
        git = Mock()
        git.pedir.side_effect = [{"sha": "tree"}, {"sha": "novo"}, {}]
        docs.salvar(git, dict(numero=7, arvore="antiga", base="pai", ramo="pai"), {"GLOSSARY.md": "# Loja"}, "Correção")
        git.pedir.assert_called_with("PATCH", "git/refs/heads/entrevista/7", {"sha": "novo"})

    def abrir(self, arquivos):
        git = Mock(repositorio="a/b")
        git.pedir.side_effect = [{"object": {"sha": "abc"}}, [], {"files": arquivos}, {}]
        docs.abrir_pr(git, 7)
        git.pedir.assert_called_with(
            "POST", "pulls", dict(head="entrevista/7", base="main", title="Documentar a entrevista #7", body="Refs #7")
        )

    def test_pr_apenas_com_diff_documental_completo(self):
        arquivos = [dict(filename=f"docs/adr/{n:04}-prazo.md", status="added") for n in range(1, 302)]
        self.abrir(arquivos[:299])
        for diff in (
            [],
            arquivos[:300],
            arquivos,
            [dict(filename="GLOSSARY.md", status="removed")],
            [dict(filename="app.py", status="modified")],
        ):
            with self.subTest(tamanho=len(diff)), self.assertRaises(Recusa):
                self.abrir(diff)
