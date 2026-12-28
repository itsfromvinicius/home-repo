import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from scripts.coletor import guarda

from . import conta, notificacoes, site
from .test_site import navegador_existe
from .x_falso_sininho import SininhoFalso, _Sininho

DONO = "ficticio_dono"
DATA = "2026-03-24T11:35:12-03:00"
UTC = "2026-03-24T14:35:12+00:00"


def seguidor(**mais):
    return {
        "tipo": "notification",
        "titulo": "Conta de teste followed you",
        "atores": [("/argila_teste", "Conta de teste")],
        "relogios": [("", DATA)],
        "respostas": [],
    } | mais


def resposta(**mais):
    return seguidor(
        tipo="tweet",
        atores=[("/argila_teste", "Argila"), (f"/{DONO}", f"@{DONO}")],
        respostas=[(f"/{DONO}", f"Replying to @{DONO}")],
        relogios=[("/argila_teste/status/204", DATA)],
        **mais,
    )


class Contrato(unittest.TestCase):
    def test_tres_tipos_sem_duplicar_resposta_api(self):
        curtida = seguidor(
            titulo="Conta de teste liked your post", atores=[*seguidor()["atores"], (f"/{DONO}/status/408", "")]
        )
        itens = notificacoes.interpretar([seguidor(), resposta(), curtida, resposta()], DONO.upper())
        self.assertEqual(
            itens,
            [
                {
                    "id": f"seguidor:argila_teste:{UTC}",
                    "tipo": "seguidor",
                    "data": UTC,
                    "autor": "argila_teste",
                    "link": "https://x.com/argila_teste",
                },
                {
                    "id": "204",
                    "tipo": "resposta",
                    "data": UTC,
                    "autor": "argila_teste",
                    "link": "https://x.com/argila_teste/status/204",
                },
                {
                    "id": f"curtida:argila_teste:408:{UTC}",
                    "tipo": "curtida",
                    "data": UTC,
                    "autor": "argila_teste",
                    "link": f"https://x.com/{DONO}/status/408",
                },
            ],
        )
        self.assertEqual({"204"} & {evento["id"] for evento in itens}, {"204"})

    def test_sem_elemento_individual_confiavel_nao_completa_por_inferencia(self):
        for mais in (
            {"titulo": "Conta de teste and 2 others followed you"},
            {
                "titulo": "Conta de teste liked your post",
                "atores": [("/argila_teste", "Conta de teste"), ("/terceiro_teste/status/10", "")],
            },
            {"atores": seguidor()["atores"] + [("/esmalte_teste", "Esmalte")]},
            {"atores": [*seguidor()["atores"], ("/outra_teste/status/1", "Post")]},
            {"relogios": []},
            {"relogios": [("", DATA), ("", DATA)]},
            {"relogios": [("/argila_teste/status/3", DATA)]},
            {"relogios": [("", "2026-03-24T12:00:00")]},
            {"relogios": [("", "2026-02-31T12:00:00Z")]},
            {"relogios": [("", "0001-01-01T00:00:00+02:00")]},
        ):
            with self.subTest(mais=mais):
                self.assertEqual(notificacoes.interpretar([seguidor(**mais)], DONO), [])

    def test_curtida_exige_um_unico_alvo_do_dono(self):
        base = seguidor()
        for alvos in ([], ["/alfabeto_teste/status/408"], [f"/{DONO}/status/408", f"/{DONO}/status/409"]):
            with self.subTest(alvos=alvos):
                aviso = base | {
                    "titulo": "Conta de teste liked your post",
                    "atores": base["atores"] + [(p, "") for p in alvos],
                }
                self.assertEqual(notificacoes.interpretar([aviso], DONO), [])
        com_alvo = seguidor(atores=base["atores"] + [(f"/{DONO}/status/408", "")])
        self.assertEqual(notificacoes.interpretar([com_alvo], DONO), [])

    def test_nao_troca_pessoa_pelo_rotulo_de_outro_link(self):
        casos = [
            seguidor(atores=[]),
            seguidor(titulo="Esmalte followed you", atores=[("/argila_teste", "Argila"), ("/busca/index", "Esmalte")]),
        ]
        self.assertEqual(notificacoes.interpretar(casos, DONO), [])
        mesmo_ator = seguidor(
            titulo="Vaso Cobalto followed you", atores=[("/vaso_teste", "Vaso"), ("/vaso_teste", "Vaso Cobalto")]
        )
        [evento] = notificacoes.interpretar([mesmo_ator], DONO)
        self.assertEqual(evento["autor"], "vaso_teste")

    def test_nome_partido_por_emoji_ainda_e_a_mesma_pessoa(self):
        aviso = seguidor(titulo="Ana  Silva followed you", atores=[("/argila_teste", "AnaSilva")])
        [evento] = notificacoes.interpretar([aviso], DONO)
        self.assertEqual((evento["tipo"], evento["autor"]), ("seguidor", "argila_teste"))

    def test_titulo_individual_nao_desambigua_dois_perfis_com_o_mesmo_nome(self):
        aviso = seguidor(atores=[("/argila_teste", "Conta de teste"), ("/esmalte_teste", "Conta de teste")])
        self.assertEqual(notificacoes.interpretar([aviso], DONO), [])

    def test_segundo_ator_no_mesmo_alvo_nao_duplica_o_primeiro(self):
        alvo = f"/{DONO}/status/408"
        um = seguidor(titulo="Argila liked your post", atores=[("/argila_teste", "Argila"), (alvo, "")])
        mesmo = um | {"relogios": [("", UTC)]}
        outro = seguidor(titulo="Vidro liked your post", atores=[("/vidro_teste", "Vidro"), (alvo, "")])
        eventos = notificacoes.interpretar([um, outro, mesmo], DONO)
        self.assertEqual(
            [e["id"] for e in eventos], [f"curtida:argila_teste:408:{UTC}", f"curtida:vidro_teste:408:{UTC}"]
        )

    def test_resposta_precisa_de_marcador_vinculado_e_hora_do_proprio_post(self):
        original = resposta()
        for caso in (
            {"respostas": []},
            {"respostas": [("https://fora.invalid/conta", f"Replying to @{DONO}")]},
            {"respostas": [(f"/{DONO}", "Replying to @outra_conta")]},
            {"respostas": [(f"/{DONO}", "Replying to @alfabeto_teste")]},
            {"relogios": [("/argila_teste/status/204/photo/1", DATA)]},
            {"relogios": [("/argila_teste/status/204", DATA), ("/argila_teste/status/205", DATA)]},
            {"relogios": [(f"/{DONO}/status/204", DATA)]},
            {"atores": [("/outra_conta", "Outra")]},
        ):
            with self.subTest(caso=caso):
                self.assertEqual(notificacoes.interpretar([original | caso], DONO), [])
        posterior = original | {
            "relogios": [("/zulu_teste/status/204", DATA)],
            "atores": original["atores"] + [("/zulu_teste", "Z")],
        }
        [evento] = notificacoes.interpretar([posterior], DONO)
        self.assertEqual(evento["autor"], "zulu_teste")
        with self.assertRaises(site.TelaDiferente):
            notificacoes.interpretar([original | {"tipo": "novo"}], DONO)


class Persistencia(unittest.TestCase):
    def test_repeticao_preserva_o_arquivo_unico_privado(self):
        with tempfile.TemporaryDirectory() as temporaria:
            pasta = Path(temporaria)
            with mock.patch.object(
                notificacoes.sininho_pagina, "capturar", side_effect=[[seguidor()], [seguidor(), seguidor()]]
            ):
                primeiro = notificacoes.rodada(pasta, pasta / "perfil")
                segundo = notificacoes.rodada(pasta, pasta / "perfil")
            arquivo = pasta / "bruto" / notificacoes.ARQUIVO
            self.assertEqual(
                (primeiro, segundo),
                ({"cartoes": 1, "eventos_unicos": 1, "novos": 1}, {"cartoes": 2, "eventos_unicos": 1, "novos": 0}),
            )
            self.assertEqual(stat.S_IMODE(arquivo.stat().st_mode), 0o600)
            self.assertEqual(json.loads(arquivo.read_text(encoding="utf-8"))["id"], f"seguidor:argila_teste:{UTC}")

    def test_git_arquivo_redirecionado_e_rodada_ocupada_nao_abrem_a_pagina(self):
        with (
            tempfile.TemporaryDirectory() as temporaria,
            mock.patch.object(notificacoes.sininho_pagina, "capturar") as ler,
        ):
            pasta = Path(temporaria)
            git = pasta / ".git"
            git.touch()
            with self.assertRaises(ValueError):
                notificacoes.rodada(pasta, pasta / "perfil")
            git.unlink()
            with guarda.tranca(pasta / "bruto" / ".x-notificacoes"):
                with self.assertRaises(BlockingIOError):
                    notificacoes.rodada(pasta, pasta / "perfil")
            arquivo = pasta / "bruto" / notificacoes.ARQUIVO
            arquivo.symlink_to(pasta / "outro")
            with self.assertRaises(ValueError):
                notificacoes.rodada(pasta, pasta / "perfil")
            ler.assert_not_called()

    def test_arquivo_ilegivel_para_antes_de_abrir_a_pagina_e_fica_intacto(self):
        with (
            tempfile.TemporaryDirectory() as temporaria,
            mock.patch.object(notificacoes.sininho_pagina, "capturar", return_value=[]) as ler,
        ):
            pasta = Path(temporaria)
            arquivo = pasta / "bruto" / notificacoes.ARQUIVO
            arquivo.parent.mkdir()
            arquivo.write_text('{"id": "1"}\n{"id"', encoding="utf-8")
            with self.assertRaises(ValueError):
                notificacoes.rodada(pasta, pasta / "perfil")
            self.assertEqual(arquivo.read_text(encoding="utf-8"), '{"id": "1"}\n{"id"')
            ler.assert_not_called()

    def test_captura_nova_acrescenta_sem_perder_a_anterior(self):
        outro = seguidor(titulo="Vidro followed you", atores=[("/vidro_teste", "Vidro")])
        with (
            tempfile.TemporaryDirectory() as temporaria,
            mock.patch.object(notificacoes.sininho_pagina, "capturar", side_effect=[[seguidor()], [outro]]),
        ):
            pasta = Path(temporaria)
            for _ in range(2):
                notificacoes.rodada(pasta, pasta / "perfil")
            linhas = (pasta / "bruto" / notificacoes.ARQUIVO).read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(linha)["autor"] for linha in linhas], ["argila_teste", "vidro_teste"])

    def test_captura_nova_mantem_linhas_antigas_com_o_mesmo_id(self):
        antigas = '{"id": "1", "autor": "a"}\n{"id": "1", "autor": "b"}\n'
        with (
            tempfile.TemporaryDirectory() as temporaria,
            mock.patch.object(notificacoes.sininho_pagina, "capturar", return_value=[seguidor()]),
        ):
            pasta = Path(temporaria)
            arquivo = pasta / "bruto" / notificacoes.ARQUIVO
            arquivo.parent.mkdir()
            arquivo.write_text(antigas, encoding="utf-8")
            self.assertEqual(notificacoes.rodada(pasta, pasta / "perfil")["novos"], 1)
            self.assertTrue(arquivo.read_text(encoding="utf-8").startswith(antigas))


class Comando(unittest.TestCase):
    def test_entrada_do_modulo_nao_finge_sucesso_sem_perfil(self):
        with tempfile.TemporaryDirectory() as casa:
            pasta = Path(casa) / "persona"
            saida = subprocess.run(
                [sys.executable, "-m", notificacoes.__name__, "--pasta", str(pasta)],
                env=os.environ | {"HOME": casa},
                capture_output=True,
                check=False,
                timeout=5,
            )
            self.assertEqual(saida.returncode, 2)
            self.assertFalse(saida.stdout)
            self.assertFalse(pasta.exists())

    def test_falha_da_captura_ou_do_navegador_nao_parece_captura_vazia(self):
        class ErroDoNavegador(Exception):
            pass

        for falha in (site.TelaDiferente, BlockingIOError, ErroDoNavegador):
            with (
                self.subTest(falha=falha),
                mock.patch("sys.argv", ["notificacoes", "--pasta", "/exemplo"]),
                mock.patch.object(site, "com_sessao", return_value=True),
                mock.patch.object(notificacoes, "rodada", side_effect=falha) as ler,
                redirect_stdout(io.StringIO()) as resumo,
                redirect_stderr(io.StringIO()) as alerta,
                self.assertRaises(SystemExit) as saiu,
            ):
                notificacoes.main()
            self.assertEqual(saiu.exception.code, 2)
            self.assertIn(falha.__name__, alerta.getvalue())
            self.assertEqual(resumo.getvalue(), "")
            ler.assert_called_once()

    def test_sem_destino_explicito_nao_tenta_ler(self):
        with (
            mock.patch("sys.argv", ["notificacoes"]),
            mock.patch.object(site, "com_sessao", return_value=True),
            mock.patch.object(notificacoes, "rodada") as ler,
            redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as saiu,
        ):
            notificacoes.main()
        self.assertEqual(saiu.exception.code, 2)
        ler.assert_not_called()


class _Pagina(_Sininho):
    def do_GET(self):
        if self.path != "/notifications":
            return super().do_GET()
        self.server.pedidos.append(("GET", self.path))
        pagina = f'''<!doctype html><meta charset="utf-8">
<button data-testid="SideNav_AccountSwitcher_Button">@{conta.ARROBA}</button>
<main data-testid="primaryColumn">
<article data-testid="tweet">
  <a href="/argila_teste">Argila</a>
  <a href="/argila_teste/status/204"><time datetime="{DATA}">agora</time></a>
  <div>Replying to <a href="/{conta.ARROBA}">@{conta.ARROBA}</a></div>
  <article data-testid="quoteTweet"><a href="/citada/status/555"><time datetime="{DATA}">antes</time></a></article>
</article>
<article data-testid="notification"><a href="/argila_teste"><span>Arg</span><img alt="emoji"><span>ila</span></a> followed you <time datetime="{DATA}">agora</time></article>
<article data-testid="notification"><a href="/argila_teste">Argila</a> and 2 others followed you <time datetime="{DATA}">agora</time></article>
<article data-testid="notification"><a href="/argila_teste">Argila</a> liked your post <a href="/{conta.ARROBA}/status/408"></a> <time datetime="{DATA}">agora</time></article>
</main>
<script>
fetch('/escrita', {{method: 'POST', body: '1'}}).catch(() => {{}})
addEventListener('click', () => fetch('/clique'))
</script>'''
        return self._responder("text/html; charset=utf-8", pagina)


@unittest.skipUnless(navegador_existe(), "sem Chromium nem Playwright neste ambiente")
class Navegador(unittest.TestCase):
    def test_uma_navegacao_grava_os_tres_tipos_sem_acao(self):
        falso = SininhoFalso()
        self.addCleanup(falso.fechar)
        falso.RequestHandlerClass = _Pagina
        with tempfile.TemporaryDirectory() as temporaria:
            pasta = Path(temporaria)
            resumo = notificacoes.rodada(pasta, pasta / "perfil", base=falso.base)
            linhas = (pasta / "bruto" / notificacoes.ARQUIVO).read_text(encoding="utf-8").splitlines()
        self.assertEqual(resumo, {"cartoes": 4, "eventos_unicos": 3, "novos": 3})
        self.assertEqual([json.loads(linha)["tipo"] for linha in linhas], ["resposta", "seguidor", "curtida"])
        self.assertEqual(falso.pedidos, [("GET", "/notifications")])
