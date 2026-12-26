import json
from unittest import mock

from scripts.aprender import caderno
from scripts.video.escrita import revisor
from scripts.video.escrita.test_neon import FRASE, ComNeonDeMentira, respostas

NAO = {"resposta": "nao"}
OUTRO = f"I baked two loaves and they came out flat\n\n{FRASE}"
TERCEIRO = f"I baked three loaves and they came out flat\n\n{FRASE}"


class EconomiaDoNeon(ComNeonDeMentira):
    def pedidos(self, *extras, texto=None):
        if texto:
            self.post.write_text(texto, encoding="utf-8")
        visto = self.casa / "bin" / "visto.jsonl"
        visto.unlink(missing_ok=True)
        codigo, saida = self.rodar(*extras)
        lados = [linha.split("## Lado ")[1].split(":")[0].split()[0] for linha in (v["pedido"] for v in self.vistos())] if visto.exists() else []
        return codigo, saida, lados

    def trocar_resposta(self, ditas, achados=()):
        corpo = json.dumps({"respostas": ditas, "achados": list(achados)})
        (self.casa / "bin" / "resposta.json").write_text(json.dumps({"status": "SUCCESS", "response": corpo}), encoding="utf-8")

    def test_mutante_o_mesmo_texto_duas_vezes_nao_faz_pedido_novo(self):
        codigo, primeira, lados = self.pedidos()
        self.assertEqual((codigo, lados), (0, ["copy", "funcao", "volta"]))
        codigo, segunda, lados = self.pedidos()
        self.assertEqual((codigo, lados, segunda.count("resposta guardada, sem pedido novo")), (0, [], 3))
        self.assertNotIn("resposta guardada", primeira)
        self.assertEqual(self.pedidos("--post", "outro")[2], [])

    def test_mutante_rascunho_nao_gasta_nenhum_pedido(self):
        for extras, motivo in ((("--so-codigo",), "pedido só o código"), (("--post", ""), "rascunho: só o código")):
            with self.subTest(motivo):
                codigo, saida, lados = self.pedidos(*extras)
                self.assertEqual((codigo, lados), (0, []))
                self.assertIn(motivo, saida)

    def test_mutante_a_volta_refaz_so_o_lado_que_reprovou_e_depois_vem_o_teto(self):
        self.responder(respostas(p_voz=NAO), [])
        self.pedidos()
        codigo, saida, lados = self.pedidos(texto=OUTRO)
        self.assertEqual((codigo, lados), (0, ["copy"]))
        self.assertIn("lado funcao: não refeito, passou na versão anterior", saida)
        self.assertIn("AVISO: depois da volta ainda reprovam: copy", saida)
        codigo, saida, lados = self.pedidos(texto=TERCEIRO)
        self.assertEqual((codigo, lados), (0, []))
        self.assertIn("Lados que ainda reprovam: copy", saida)

    def test_mutante_sem_primeira_pessoa_a_volta_e_refeita_mas_nao_entra_nos_avisos(self):
        self.responder(respostas(p_agora=NAO, p_espanto=NAO), [])
        self.pedidos(texto=f"Your loaf came out flat\n\n{FRASE}")
        _codigo, saida, lados = self.pedidos(texto=f"Your two loaves came out flat\n\n{FRASE}")
        self.assertEqual((lados, "AVISO" in saida), (["volta"], False))
        self.assertIn("Lados que ainda reprovam: nenhum", self.pedidos(texto=f"Your three loaves came out flat\n\n{FRASE}")[1])

    def test_a_volta_que_passa_nao_traz_aviso(self):
        self.responder(respostas(p_voz=NAO), [])
        self.pedidos()
        self.trocar_resposta(respostas())
        _codigo, saida, lados = self.pedidos(texto=OUTRO)
        self.assertEqual((lados, "AVISO" in saida), (["copy"], False))

    def test_mutante_achado_sem_nenhum_nao_tambem_reprova_o_lado(self):
        self.pedidos()
        self.assertEqual(self.pedidos(texto=OUTRO)[2], [])
        self.responder(respostas(), [{"regra": "unslop", "frase": FRASE, "porque": "soa a manual", "melhor": ""}])
        self.pedidos()
        self.assertEqual(self.pedidos(texto=TERCEIRO)[2], ["copy"])

    def test_mutante_lado_mal_respondido_volta_quando_o_texto_muda(self):
        pulada = [r for r in respostas() if r["pergunta"] != "p-voz"]
        inventada = respostas(p_voz={**NAO, "frase": "The oven sang."})
        for ditas in (pulada, inventada):
            with self.subTest(perguntas=len(ditas)):
                self.responder(ditas, [])
                self.pedidos(texto=TERCEIRO)
                self.trocar_resposta(respostas())
                _codigo, saida, lados = self.pedidos(texto=OUTRO)
                self.assertEqual((lados, "AVISO" in saida), (["copy"], False))

    def test_mutante_so_a_devolucao_do_dono_abre_outra_revisao(self):
        self.pedidos()
        self.assertEqual(self.pedidos(texto=OUTRO)[2], [])
        pasta = self.casa / "dele"
        (pasta / "posts").mkdir(parents=True)
        self.configurar({revisor.CHAVE_DA_PERSONA: "persona.md", revisor.CHAVE_DAS_FALAS: "ditas.md", caderno.CHAVE: str(pasta)})
        for post, decisao, lados in (("pao", "aprovou", []), ("bolo", "mudança", []), ("pao", "mudança", ["copy", "funcao", "volta"])):
            with self.subTest(post=post, decisao=decisao):
                (pasta / caderno.CADERNO).write_text(json.dumps({"quando": "2099-01-01T10:00:00+01:00", "post": post, "decisao": decisao}) + "\n", encoding="utf-8")
                with mock.patch.object(caderno, "conferir_leitura", return_value=""):
                    self.assertEqual(self.pedidos(texto=TERCEIRO)[2], lados)

    def test_mutante_cota_e_resposta_cortada_nao_sao_guardadas_nem_gastam_a_volta(self):
        inteira = json.dumps({"respostas": respostas(), "achados": []})
        for ruim in (json.dumps({"status": "SUCCESS", "response": inteira[:-40]}), json.dumps({"status": "ERROR", "response": ""})):
            with self.subTest(ruim[:30]):
                self.responder([], [])
                (self.casa / "bin" / "resposta.json").write_text(ruim, encoding="utf-8")
                with mock.patch("scripts.video.escrita.neon._ler", return_value=self.crua(ruim)):
                    self.assertEqual(self.pedidos()[0], 2)
                self.assertEqual(list((self.casa / "vagas").rglob("resposta.txt")), [])
                self.trocar_resposta(respostas())
                codigo, _saida, lados = self.pedidos(texto=OUTRO)
                self.assertEqual((codigo, lados), (0, ["copy", "funcao", "volta"]))

    @staticmethod
    def crua(ruim):
        dados = json.loads(ruim)
        return (dados["response"], "") if dados["status"] == "SUCCESS" else (None, "ERROR")

    def test_mutante_pergunta_sem_resposta_nao_e_guardada(self):
        self.responder([r for r in respostas() if r["pergunta"] != "p-voz"], [])
        self.pedidos()
        self.assertEqual(self.pedidos()[2], ["copy"])

    def test_mutante_pergunta_nova_pergunta_de_novo_e_o_selo_do_caderno_nao(self):
        spec = self.casa / "spec.md"
        spec.write_text("Precisa ter: o forno.\nselo 0a1b2c3d\n", encoding="utf-8")
        self.assertEqual(self.pedidos("--spec", str(spec))[2], ["spec", "copy", "funcao", "volta"])
        spec.write_text("Precisa ter: o forno.\nselo ffffffff\n", encoding="utf-8")
        self.assertEqual(self.pedidos("--spec", str(spec))[2], [])
        spec.write_text("Precisa ter: o forno e a hora.\n", encoding="utf-8")
        self.assertEqual(self.pedidos("--spec", str(spec))[2], ["spec"])
        novas = self.casa / "perguntas.md"
        novas.write_text(revisor.PERGUNTAS.read_text(encoding="utf-8").replace("| `p-voz` |", "| `p-voz` | mudou"), encoding="utf-8")
        with mock.patch.object(revisor, "PERGUNTAS", novas):
            self.assertEqual(self.pedidos("--spec", str(spec))[2], ["copy"])

    def test_a_resposta_guardada_so_o_dono_le(self):
        self.pedidos()
        arquivos = [a for a in (self.casa / "vagas").rglob("*") if a.is_file() and a.suffix in (".txt", ".json")]
        self.assertEqual((len(arquivos), {a.stat().st_mode & 0o777 for a in arquivos}), (4, {0o600}))
