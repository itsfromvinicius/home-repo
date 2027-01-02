import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import entrega, espera_fluxo, reserva_pr
from scripts.freios.github_api import ErroDoGitHub

MEDIDA = f"""{entrega.MEDICAO}

**Mutação:** incompleta, 0 sobreviventes até onde mediu.
Commit medido: 6348119e8fdfd8700f3ccd8a0c549192b58a16c0.

{entrega.AVISO_DA_MEDICAO}

~~~~
Nota parcial: 11 de 11 mortos (100%), 0 mortos por tempo, 0 aceitos com motivo, 0 inválidos, 42 s
~~~~
"""


def corpo_real(falta, declaracao, prova):
    return f"""## Para decidir

- **Muda:** cinco fluxos de etiqueta viram um; as etiquetas continuam iguais.
- **Blast Radius:** se falhar, explore, pesquisa ou triagem não começam.
- **Desfazer:** reverter a PR.
- **Provado:** testes locais por etiqueta, teto e fila de cota.
- **Falta provar:** {falta}
- **Decisão:** dar o sim para mesclar.
- **Recomendo:** mesclar, com as mesmas permissões e chaves.
- **Tela:** não muda
- **Door:** two-way
- **Atenção:** ALTA

## Summary
{declaracao}

- Trava: neutra: um fluxo só recebe as cinco etiquetas.

## Prova real

Head: 6348119e8fdfd8700f3ccd8a0c549192b58a16c0

Prova depois de entrar
{prova}

## Merge Danger
**Muda o produto:** não

**Categoria:** conserto

{MEDIDA}"""


DA_1641 = corpo_real(
    "um agente real obedecer ao prazo.",
    "Entrega: parcial\nFalta ver, depois do merge, um implementador real respeitar o prazo.",
    "Provado agora: implement.ts rodou com um Claude falso.\n"
    "Primeiro caso real: a próxima tarefa com agent:implement; conferir no log o date -u.\n"
    "Como desfazer: reverter o merge desta PR.",
)
DA_1606 = corpo_real(
    "uma etiqueta real depois da mescla e como o GitHub lista fluxos apagados.",
    "Entrega: parcial\nFalta a prova com etiqueta real, que só existe depois da mescla.",
    "Provado agora: testes locais da condição de cada etiqueta.\n"
    "Primeiro caso real: a primeira issue etiquetada com agent:research; conferir o job etapa / apply verde.\n"
    "Como desfazer: reverter a PR.",
)
DA_1629 = corpo_real(
    "passkey no celular; tela que assina; ligação com o início automático, que ainda não existe.",
    "Entrega: parcial\nFalta ligar a trava ao início automático, cadastrar a passkey e fazer a tela.",
    "Provado agora: os 20 testes do conferidor passaram.\n"
    "Primeiro caso real: o dono aprova uma spec de teste no iPhone.\n"
    "Como desfazer: reverter esta PR.",
)
HEAD = "0ade340c84ad1a8c8a1a5cc7cefede92435a7bdc"
SO_A_PROVA = "Entrega: falta só a prova"
DA_1714 = """## Para decidir

- **Muda:** o navegador roda em menos mudanças; 1 rodada completa por dia.
- **Blast Radius:** um defeito que a seleção não veja entra na main e só aparece na rodada diária.
- **Desfazer:** reverter a PR.
- **Provado:** testes novos, freios e replay das rodadas.
- **Falta provar:** o cache na main e a rodada diária, que só rodam depois do merge.
- **Decisão:** só aprovar o merge.
- **Recomendo:** aprovar; teste que abrir arquivo fora da lista reprova o job.
- **Tela:** não muda
- **Door:** two-way
- **Atenção:** ALTA

## Summary

Entrega: falta só a prova
Primeiro caso real: o primeiro push na main depois do merge e a primeira rodada diária, às 09:23 UTC.

- Trava: afrouxa: os testes de navegador passam a rodar em menos mudanças.

## Evidence

A medida é **parcial**: sem WebKit nesta máquina e com partes que não chegaram ao fim.

## Merge Danger

**Muda o produto:** não

**Categoria:** freio
"""


def declarando(corpo, linha):
    return corpo.replace("Entrega: parcial", linha)


def completado(corpo, head=HEAD):
    with tempfile.TemporaryDirectory() as pasta:
        arquivo = Path(pasta) / "corpo.md"
        arquivo.write_text(corpo, encoding="utf-8")
        return entrega.completar(arquivo, head), arquivo.read_text(encoding="utf-8")


def completar(corpo, head=HEAD):
    return completado(corpo, head)[0]


def motivos(corpo):
    return [linha for linha in corpo.splitlines() if linha.startswith("**Por que Refs:**")]


class Motivo(unittest.TestCase):
    def test_parcial_em_outro_assunto_nao_segura_a_issue(self):
        link, novo = completado(DA_1714)
        self.assertEqual("Closes", link)
        self.assertEqual([], motivos(novo))

    def test_refs_diz_o_motivo_em_uma_linha(self):
        casos = {
            "o campo `Entrega` diz parcial": DA_1714.replace(SO_A_PROVA, "Entrega: parcial"),
            "falta a linha `Primeiro caso real`": DA_1714.replace("Primeiro caso real:", "Depois:"),
            "a PR não tem o campo `Entrega`": DA_1714.replace(SO_A_PROVA, ""),
            "a PR tem mais de um campo `Entrega`": DA_1714.replace(SO_A_PROVA, f"{SO_A_PROVA}\nEntrega: parcial"),
            "o campo `Entrega` não é `integral` do commit final nem `falta só a prova`": DA_1714.replace(
                SO_A_PROVA, f"Entrega: integral {'b' * 40}"
            ),
            "o campo `Falta provar` não diz só `nada`": DA_1714.replace(SO_A_PROVA, f"Entrega: integral {HEAD}"),
            'o cartão tem falta: preencha a linha "Door:" do cartão': DA_1714.replace("- **Door:** two-way\n", ""),
        }
        for motivo, corpo in casos.items():
            with self.subTest(motivo=motivo):
                link, novo = completado(corpo)
                self.assertEqual("Refs", link)
                self.assertEqual(1, len(motivos(novo)), novo)
                self.assertIn(motivo.split(":")[0], motivos(novo)[0])
                self.assertEqual((link, novo), completado(novo))

    def test_campo_posto_pela_fabrica_continua_no_corpo_publicado(self):
        sem_categoria = DA_1714.replace("**Categoria:** freio\n", "")
        for linha, esperado in ((SO_A_PROVA, "Closes"), ("Entrega: parcial", "Refs")):
            with self.subTest(link=esperado):
                link, novo = completado(sem_categoria.replace(SO_A_PROVA, linha))
                self.assertEqual(esperado, link)
                self.assertEqual(1, novo.count("**Categoria:** recurso\n"))

    def test_commit_invalido_nao_fecha_e_diz_o_motivo(self):
        link, novo = completado(DA_1714, "abc123")
        self.assertEqual("Refs", link)
        self.assertEqual(["**Por que Refs:** o commit da entrega não foi identificado."], motivos(novo))

    def test_o_motivo_sai_quando_o_conserto_passa_a_fechar(self):
        publicada = completado(DA_1629)[1]
        self.assertEqual(1, len(motivos(publicada)))
        novo = revincular(GitHub(publicado(publicada), comentario(PROVA)))
        self.assertIn(f"Closes {ISSUE}", novo)
        self.assertEqual([], motivos(novo))

    def test_o_motivo_entra_quando_o_revisor_tira_o_fechamento(self):
        corpo = publicado(declarando(DA_1606, SO_A_PROVA), "Closes")
        novo = revincular(GitHub(corpo, comentario("Entrega: parcial\nFalta a tela.")))
        self.assertEqual(["**Por que Refs:** o campo `Entrega` diz parcial."], motivos(novo))
        self.assertIn(f"\n\n---\n\nRefs {ISSUE}\n", novo)


class Vinculo(unittest.TestCase):
    def test_so_falta_a_prova_fecha_a_issue(self):
        for nome, corpo in (("1641", DA_1641), ("1606", DA_1606)):
            with self.subTest(pr=nome):
                self.assertEqual("Refs", completar(corpo))
                self.assertEqual("Closes", completar(declarando(corpo, SO_A_PROVA)))

    def test_falta_construir_nao_fecha(self):
        self.assertEqual("Refs", completar(DA_1629))

    def test_so_fecha_com_o_primeiro_caso_real_escrito(self):
        corpo = declarando(DA_1606, SO_A_PROVA).replace("Primeiro caso real:", "Depois:")
        self.assertEqual("Refs", completar(corpo))

    def test_declaracao_dupla_nao_fecha(self):
        for linha in (f"{SO_A_PROVA}\nEntrega: parcial", f"{SO_A_PROVA}\nEntrega: integral {HEAD}"):
            with self.subTest(linha=linha):
                self.assertEqual("Refs", completar(declarando(DA_1606, linha)))

    def test_o_implementador_e_avisado_quando_a_prova_nao_esta_escrita(self):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "corpo.md"
            certo = declarando(DA_1606, SO_A_PROVA)
            arquivo.write_text(certo, encoding="utf-8")
            entrega.conferir(arquivo)
            arquivo.write_text(certo.replace("Primeiro caso real:", "Depois:"), encoding="utf-8")
            with self.assertRaisesRegex(entrega.Recusa, "Primeiro caso real"):
                entrega.conferir(arquivo)


REPO = "dono/repo"
ISSUE = f"https://github.com/{REPO}/issues/7"
ORIGEM = f"Built unattended by [this run](https://github.com/{REPO}/actions/runs/11)."
PROVA = f"{SO_A_PROVA}\nPrimeiro caso real: a próxima etiqueta.\nComo conferir: o job verde."


def publicado(corpo, vinculo="Refs"):
    return f"{corpo}\n---\n\n{vinculo} {ISSUE}\n\n{ORIGEM}\n"


def comentario(texto, execucao=22, quem="OWNER"):
    rodape = f"Fixed by the implementer workflow — [logs](https://github.com/{REPO}/actions/runs/{execucao})."
    return {"body": f"{texto}\n\n---\n\n{rodape}\n", "author_association": quem}


class GitHub:
    repositorio = REPO

    def __init__(self, corpo, *comentarios):
        repo = {"full_name": REPO}
        self.pr = {"body": corpo, "head": {"sha": HEAD, "ref": "agent/issue-7-11", "repo": repo}}
        self.comentarios, self.escritas = list(comentarios), []

    def pedir(self, metodo, rota, corpo=None):
        if metodo == "PATCH":
            self.escritas.append(rota)
            self.pr["body"] = corpo["body"]
        return self.pr

    def todas(self, rota):
        return self.comentarios


def revincular(gh):
    entrega.revincular(gh, 9, "22", HEAD)
    return gh.pr["body"]


class Recalculo(unittest.TestCase):
    def test_conserto_que_completa_passa_a_fechar(self):
        gh = GitHub(publicado(DA_1629), comentario(PROVA))
        novo = revincular(gh)
        self.assertIn(f"\n---\n\nCloses {ISSUE}\n\n{ORIGEM}\n", novo)
        self.assertIn(f"## Summary\n{PROVA}\n", novo)
        self.assertNotIn("Falta ligar a trava", novo)
        self.assertIn("**Falta provar:** o primeiro caso real, escrito na PR.\n", novo)
        self.assertEqual(["pulls/9"], gh.escritas)

    def test_integral_no_commit_final_fecha(self):
        novo = revincular(GitHub(publicado(DA_1629), comentario(f"Entrega: integral {HEAD}")))
        self.assertIn(f"Closes {ISSUE}", novo)
        self.assertIn("**Falta provar:** nada\n", novo)

    def test_revisor_que_acha_algo_por_construir_deixa_de_fechar(self):
        corpo = publicado(declarando(DA_1606, SO_A_PROVA), "Closes")
        novo = revincular(GitHub(corpo, comentario("Entrega: parcial\nFalta a tela.")))
        self.assertIn(f"Refs {ISSUE}", novo)
        self.assertNotIn(f"Closes {ISSUE}", novo)

    def test_texto_do_agente_nao_fecha_outra_issue(self):
        novo = revincular(GitHub(publicado(DA_1629), comentario(f"{PROVA}\nCloses #99")))
        self.assertNotIn("Closes #99", novo)

    def test_sem_declaracao_valida_a_pr_nao_e_tocada(self):
        casos = {
            "nenhuma": [comentario("- Achado 1: fechado")],
            "outra execução": [comentario(PROVA, execucao=221)],
            "pessoa de fora": [comentario(PROVA, quem="NONE")],
            "citada": [comentario(f"> {SO_A_PROVA}")],
            "duas": [comentario(f"{PROVA}\n\nEntrega: parcial")],
        }
        for nome, comentarios in casos.items():
            with self.subTest(caso=nome):
                gh = GitHub(publicado(DA_1629), *comentarios)
                revincular(gh)
                self.assertEqual([], gh.escritas)

    def test_texto_que_comeca_com_entrega_nao_e_declaracao(self):
        item = "- Entrega: o texto do prompt ficou claro"
        fechando = publicado(declarando(DA_1606, SO_A_PROVA), "Closes")
        for texto in (item, f"Entrega: integral {'b' * 40}"):
            with self.subTest(texto=texto):
                gh = GitHub(fechando, comentario(texto))
                revincular(gh)
                self.assertEqual([], gh.escritas)
        self.assertIn(f"Closes {ISSUE}", revincular(GitHub(publicado(DA_1629), comentario(f"{item}\n\n{PROVA}"))))

    def test_cartao_acompanha_a_declaracao_aceita(self):
        sem_acento = PROVA.replace("falta só a prova", "Falta so a prova")
        fechando = publicado(declarando(DA_1606, SO_A_PROVA), "Closes")
        for corpo, texto, falta in (
            (publicado(DA_1629), sem_acento, "o primeiro caso real, escrito na PR."),
            (fechando, "Entrega: parcial, falta a tela.", "o que falta construir, escrito na entrega."),
        ):
            with self.subTest(texto=texto):
                self.assertIn(f"- **Falta provar:** {falta}\n", revincular(GitHub(corpo, comentario(texto))))

    def test_campo_posto_pela_fabrica_depois_da_medicao_nao_impede_fechar(self):
        for final, vinculo in (("**Categoria:** recurso", "Closes"), ("Entrega: parcial", "Refs")):
            with self.subTest(final=final):
                corpo = f"{DA_1629.rstrip()}\n\n{final}\n"
                self.assertIn(f"{vinculo} {ISSUE}", revincular(GitHub(publicado(corpo), comentario(PROVA))))

    def test_pr_que_nao_e_da_fabrica_ou_andou_nao_e_tocada(self):
        for corpo, head in ((publicado(DA_1629).replace(ORIGEM, ""), HEAD), (publicado(DA_1629), "a" * 40)):
            gh = GitHub(corpo, comentario(PROVA))
            entrega.revincular(gh, 9, "22", head)
            self.assertEqual([], gh.escritas)


class NoFimDaExecucao(unittest.TestCase):
    def terminar(self, falhou="false", erro=None, bloqueada=False):
        env = {"LIBERAR": "success", "FAILED": falhou, "GITHUB_RUN_ID": "22", "PONTA": HEAD, "IDENTIDADE": "77"}
        evento = {"pull_request": {"number": 9, "head": {"sha": "a" * 40}}}
        gh = GitHub(publicado(DA_1629), comentario(PROVA))
        if erro:
            gh.todas = mock.Mock(side_effect=erro)
        with (
            mock.patch.object(reserva_pr, "Cliente", return_value=gh),
            mock.patch.object(reserva_pr, "encerrada_com_bloqueio", return_value=bloqueada),
            mock.patch.object(reserva_pr, "vigiar", return_value=gh.pr),
            mock.patch.object(reserva_pr.estado, "soltar", side_effect=lambda *_: gh.escritas.append("soltou")),
        ):
            reserva_pr.depois_da_reserva(evento, env, ["vigiar", "fim"])
        return gh.escritas

    def test_recalcula_antes_de_soltar_e_so_quando_a_execucao_deu_certo(self):
        self.assertEqual(["pulls/9", "soltou"], self.terminar())
        self.assertEqual(["soltou"], self.terminar(falhou="true"))

    def test_recalcula_tambem_na_pr_que_a_execucao_bloqueou(self):
        self.assertEqual(["pulls/9"], self.terminar(bloqueada=True))

    def test_falha_do_github_nao_derruba_o_fim(self):
        for erro in (ErroDoGitHub("fora"), TimeoutError("lento")):
            with self.subTest(erro=erro):
                self.assertEqual(["soltou"], self.terminar(erro=erro))


class TextoDosFluxos(unittest.TestCase):
    def test_fluxos_escrevem_o_rodape_que_o_recalculo_procura(self):
        pasta = Path(__file__).parents[2] / ".github/workflows"
        partes = {
            "agent-implement.yml": 'echo "$link https://github.com/${GH_REPO}/issues/${ISSUE_NUMBER}"',
            "agent-implement-pr.yml": "— [logs](${RUN_URL}).",
            "agent-review.yml": "— [logs](${RUN_URL}).",
        }
        for nome, parte in partes.items():
            with self.subTest(fluxo=nome):
                texto = (pasta / nome).read_text(encoding="utf-8")
                self.assertIn(parte, texto)
                self.assertIn("/${{ github.repository }}/actions/runs/${{ github.run_id }}", texto)


class PublicadoComOSimDoDono(unittest.TestCase):
    def test_conserto_que_esperava_o_sim_tambem_recalcula(self):
        api = GitHub(publicado(DA_1629))
        api.pr["number"] = 9

        def entregar(cliente, pendencia, pr, pasta):
            (pasta / "pr-reply.md").write_text(f"{PROVA}\n", encoding="utf-8")
            return espera_fluxo.atualizar_pr(cliente.repositorio, pr, pendencia, pasta)

        def comentar(*args):
            texto = Path(args[args.index("--body-file") + 1]).read_text(encoding="utf-8")
            api.comentarios.append({"body": texto, "author_association": "OWNER"})

        trocas = dict(pr_parada=lambda *_: api.pr, entregar=entregar, gh=comentar)
        trocas |= {nome: mock.Mock() for nome in ("conferir_execucao", "empurrar", "registrar_fala")}
        pendencia = espera_fluxo.Pendencia(9, HEAD, "a" * 40, "22", {"state": "open"})
        with mock.patch.multiple(espera_fluxo, **trocas):
            espera_fluxo.publicar(api, pendencia, "pode publicar", {})
        self.assertIn(f"Closes {ISSUE}", api.pr["body"])


if __name__ == "__main__":
    unittest.main()
