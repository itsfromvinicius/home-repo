import json
import os
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.test_crew_metricas import Base


@unittest.skipUnless(hasattr(os, "O_NOFOLLOW"), "armazenamento privado local")
class Vinculo(Base):
    def setUp(self):
        super().setUp()
        self.base = Path(self.state, "_observabilidade")
        self.base.mkdir(mode=0o700, parents=True)
        self.pasta = self.base / "vinculos"
        self.chave = os.urandom(32)
        for nome, dados in [("chave", self.chave), ("vinculos.ativo", b"")]:
            caminho = self.base / nome
            caminho.write_bytes(dados)
            caminho.chmod(0o600)
        self.meta = self.worker("privado")
        self.rel = Path(self.meta["report"])
        self.h = self.crew.module("historico_recursos")
        self.v = self.crew.module("crew_vinculo")
        self.inicio = datetime.now(timezone.utc) - timedelta(minutes=30)

    def gravar(self, arquivo, quando, texto="conteudo-reservado"):
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(texto, encoding="utf-8")
        os.utime(arquivo, (quando.timestamp(), quando.timestamp()))

    def produzir(self, quando):
        self.gravar(self.rel, quando, "Resultado: feito. `saida/final.md` e `saida/final.md`")
        self.gravar(self.rel.parent / "saida/final.md", quando)

    def fechar_primeira(self):
        fim = self.inicio - timedelta(seconds=10)
        with patch.object(self.crew, "now", return_value=fim.isoformat(timespec="seconds")):
            self.close("privado")

    def abrir_outra(self):
        outra = dict(self.meta, started=self.inicio.isoformat())
        self.crew.write_meta(outra)
        return outra

    def conferir(self, meta, com_artefato):
        utc = self.h.utc(datetime.fromisoformat(meta["started"]))
        ident = self.h.opaco(self.chave, "tentativa", meta["name"], utc)
        f = self.pasta / (ident + ".json")
        texto = f.read_text()
        self.assertNotRegex(texto, "privado|reservado|final|saida|feito|report")
        self.assertEqual(f.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.pasta.stat().st_mode & 0o777, 0o700)
        r = json.loads(texto)
        self.assertEqual(set(r), {"schema", "tentativa", "utc", "estado", "artefatos"})
        self.assertEqual((r["schema"], r["tentativa"]), (1, ident))
        esperado = [self.h.opaco(self.chave, "artefato", ident, "saida/final.md")] if com_artefato else None
        self.assertEqual(r["artefatos"], esperado)
        self.assertEqual(r["estado"], "parcial" if com_artefato else "ausente")
        return r

    def test_duas_aberturas_com_mesmo_nome_e_arquivo_nao_cruzam(self):
        self.produzir(self.inicio - timedelta(minutes=1))
        self.fechar_primeira()
        outra = self.abrir_outra()
        self.produzir(self.inicio + timedelta(minutes=1))
        self.close("privado")
        a = self.conferir(self.meta, True)
        b = self.conferir(outra, True)
        self.assertNotEqual(a["tentativa"], b["tentativa"])
        self.assertNotEqual(a["artefatos"], b["artefatos"])

    def test_aberturas_no_mesmo_segundo_e_fim_exclusivo(self):
        segundo = self.inicio.replace(microsecond=0)
        for i in (1, 4):
            abertura = segundo + timedelta(milliseconds=i * 100)
            fim = abertura + timedelta(milliseconds=200)
            meta = dict(self.meta, started=abertura.isoformat())
            self.crew.write_meta(meta)
            self.produzir(abertura + timedelta(milliseconds=50))
            if i == 4:
                self.gravar(self.rel.parent / "saida/final.md", fim)
            with patch.object(self.crew, "now", return_value=fim.isoformat()):
                self.close("privado")
            self.conferir(meta, i == 1)
        self.assertEqual(len(list(self.pasta.glob("*.json"))), 2)

    def test_gravacao_tardia_nao_le_artefato_da_proxima(self):
        self.gravar(self.rel, self.inicio - timedelta(minutes=1), "`saida/final.md`")
        with patch.object(self.v, "salvar") as gravar:
            self.fechar_primeira()
        outra = self.abrir_outra()
        self.produzir(self.inicio + timedelta(minutes=1))
        self.close("privado")
        self.v.salvar(*gravar.call_args.args)
        self.conferir(self.meta, False)
        self.conferir(outra, True)

    def test_fechamento_que_perdeu_a_vez_nao_derruba_a_nova(self):
        def trocar(*args):
            self.abrir_outra()
            return dict(merged=False)

        with patch.object(self.crew, "snapshot", trocar), patch.object(self.crew, "take_down") as derrubar:
            with self.assertRaises(self.crew.Fail):
                self.close("privado")
        derrubar.assert_not_called()
        self.assertNotIn("closed", self.crew.read_meta("privado"))
        self.assertFalse(self.pasta.exists())

    def pergunta(self, ident, **campos):
        self.crew.log_decision(dict(id=ident, status="open", worker="privado", para="chief", question=ident, **campos))

    def test_fechamento_tardio_e_repetido_separa_perguntas_das_aberturas(self):
        salvar = self.v.salvar
        self.pergunta("P1", abertura=self.meta["started"])
        self.pergunta("P2")
        self.pergunta("P3", abertura=self.inicio.isoformat())

        def reabrir(*args):
            self.assertTrue(self.crew.read_meta("privado")["closed"])
            self.abrir_outra()
            self.pergunta("P4")
            self.pergunta("P5", abertura=self.inicio.isoformat())
            salvar(*args)

        with (
            patch.object(self.v, "salvar", reabrir),
            patch.object(self.crew, "snapshot", return_value=dict(merged=True)),
        ):
            self.close("privado")
            with self.assertRaises(self.crew.Fail):
                self.crew.cmd_close(types.SimpleNamespace(name="privado", force=True, abertura=self.meta["started"]))
        self.assertNotIn("closed", self.crew.read_meta("privado"))
        ds = self.crew.decisions()
        self.assertEqual([ds[f"P{i}"]["status"] for i in range(1, 6)], ["closed", "closed", "open", "open", "open"])
        self.assertEqual(len(list(self.pasta.glob("*.json"))), 1)

    def test_pergunta_grava_abertura_e_recusa_pedido_da_anterior(self):
        conversa = self.crew.module("crew_conversa")
        args = types.SimpleNamespace(worker="privado", para="chief", question="teste", recommend=None)
        with patch.object(self.crew.module("crew_visto"), "avisar_do_pedido"):
            ident = conversa.ask(args)["id"]
            self.assertEqual(self.crew.decisions()[ident]["abertura"], self.meta["started"])
            self.fechar_primeira()
            self.abrir_outra()
            with self.assertRaises(self.crew.Fail):
                conversa.register("privado", "Test", dict(question="teste", abertura=self.meta["started"]), "chief")
            outra = conversa.ask(args)["id"]
        with patch.object(self.crew, "snapshot", return_value=dict(merged=True)):
            self.close("privado")
        ds = self.crew.decisions()
        self.assertEqual((ds[ident]["status"], ds[outra]["status"]), ("open", "closed"))

    def test_repasse_tardio_nao_fecha_pergunta_nova(self):
        frota = self.crew.module("crew_frota")
        self.pergunta("P1")

        def repassar(*args):
            self.pergunta("P2")
            return dict(merged=True)

        with patch.object(frota, "repassar", repassar):
            frota.com_repasse(types.SimpleNamespace(cmd="close", name="privado", force=True, herdeira=None), "pc")
        ds = self.crew.decisions()
        self.assertEqual((ds["P1"]["status"], ds["P2"]["status"]), ("closed", "open"))

    def test_trava_de_decisoes_indisponivel_falha_antes_de_derrubar_e_permite_repetir(self):
        fila = self.crew.module("crew_fila")
        decisoes = self.crew.module("crew_decisoes")
        self.pergunta("P1", abertura=self.meta["started"])
        with (
            patch.object(fila, "ESPERA_DA_TRAVA_SEGUNDOS", 0),
            patch.object(self.crew, "snapshot", return_value=dict(merged=True)),
            patch.object(self.crew, "take_down", wraps=self.crew.take_down) as derruba,
        ):
            with decisoes.trancado():
                with self.assertRaisesRegex(self.crew.Fail, "lista de perguntas está trancada"):
                    self.close("privado")
                derruba.assert_not_called()
                self.assertNotIn("closed", self.crew.read_meta("privado"))
                self.assertEqual(self.crew.decisions()["P1"]["status"], "open")
                self.assertFalse(self.pasta.exists())
            self.assertTrue(self.close("privado")["ok"])
            self.assertTrue(self.crew.read_meta("privado")["closed"])
            self.assertEqual(self.crew.decisions()["P1"]["status"], "closed")
            with self.assertRaises(self.crew.Fail):
                self.close("privado")
            derruba.assert_called_once()
            self.assertEqual(len(list(self.pasta.glob("*.json"))), 1)

    def test_fechamento_repetido_nao_altera_perguntas(self):
        with patch.object(self.crew, "snapshot", return_value=dict(merged=True)):
            self.close("privado")
            self.pergunta("P1")
            with self.assertRaises(self.crew.Fail):
                self.close("privado")
        self.assertEqual(self.crew.decisions()["P1"]["status"], "open")

    def test_troca_durante_a_captura_recusa_gravar_meta_e_perguntas(self):
        self.pergunta("P1")
        with (
            patch.object(self.v, "capturar", side_effect=lambda *_: self.abrir_outra()),
            patch.object(self.crew, "snapshot", return_value=dict(merged=True)),
        ):
            with self.assertRaises(self.crew.Fail):
                self.close("privado")
        self.assertNotIn("closed", self.crew.read_meta("privado"))
        self.assertEqual(self.crew.decisions()["P1"]["status"], "open")
        self.assertFalse(self.pasta.exists())

    def test_pedido_automatico_atrasado(self):
        self.abrir_outra()
        a = types.SimpleNamespace(name="privado", force=True, abertura=self.meta["started"])
        with self.assertRaises(self.crew.Fail):
            self.crew.cmd_close(a)
        self.assertFalse(self.pasta.exists())

    def test_relatorio_ausente_e_arquivo_herdado_nao_provam_entrega(self):
        self.fechar_primeira()
        self.conferir(self.meta, False)
        outra = self.abrir_outra()
        self.produzir(self.inicio - timedelta(minutes=1))
        self.gravar(self.rel, self.inicio + timedelta(minutes=1), "`saida/final.md`")
        self.close("privado")
        self.conferir(outra, False)

    def test_nao_segue_atalho_ou_travessia(self):
        d = self.rel.parent
        self.gravar(d.parent / "fora.md", self.inicio)
        (d / "link.md").symlink_to(d.parent / "fora.md")
        self.gravar(self.rel, self.inicio, "`../fora.md` `link.md`")
        self.close("privado")
        self.conferir(self.meta, False)

    def test_vazio_link_de_pasta_e_link_fisico_nao_sao_artefatos(self):
        d = self.rel.parent
        self.gravar(self.rel, self.inicio, "vazio.md dupla.md pasta/final.md")
        self.gravar(d / "vazio.md", self.inicio, "")
        self.gravar(d / "dupla.md", self.inicio)
        os.link(d / "dupla.md", d / "extra.md")
        (d / "pasta").symlink_to(d)
        self.gravar(d / "final.md", self.inicio)
        self.close("privado")
        self.conferir(self.meta, False)

    def test_indice_publico_recusado_sem_impedir_close(self):
        self.produzir(self.inicio)
        self.pasta.mkdir(mode=0o700)
        self.pasta.chmod(0o755)
        self.assertTrue(self.close("privado")["ok"])
        self.assertFalse(list(self.pasta.iterdir()))

    def test_sem_adesao_ou_recolha_nao_cria_indice(self):
        (self.base / "vinculos.ativo").unlink()
        self.produzir(self.inicio)
        self.close("privado")
        (self.base / "vinculos.ativo").touch(mode=0o600)
        self.metricas.recolher()
        self.assertFalse(self.pasta.exists())

    def test_relatorio_ilegivel_nao_e_ausencia(self):
        self.rel.write_bytes(b"\xff")
        self.assertTrue(self.close("privado")["ok"])
        [f] = self.pasta.glob("*.json")
        registro = json.loads(f.read_bytes())
        self.assertEqual(registro["estado"], "erro")
        self.assertIsNone(registro["artefatos"])

    def test_repeticao_nao_substitui_prova(self):
        self.produzir(self.inicio)
        self.close("privado")
        self.rel.unlink()
        meta = self.crew.read_meta("privado")
        notas = []
        self.v.salvar(self.v.capturar(meta, notas), notas)
        self.assertTrue(notas)
        self.conferir(self.meta, True)

    def test_chave_insegura_nao_impede_fechamento(self):
        (self.base / "chave").chmod(0o644)
        resultado = self.close("privado")
        self.assertTrue(resultado["ok"])
        self.assertIn("vínculo de artefato indisponível", resultado["notes"])
        self.assertFalse(self.pasta.exists())
