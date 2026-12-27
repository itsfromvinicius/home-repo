import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.video.revisar_roteiro import entregue, escrita, gerar, guarda, ler, uso

TEXTO = """# Tea
## Start
### Hot
**Tela**
Não é legenda.
**Fala**
- Ready?
  *Pronto?*
**Legenda**
Dois minutos.
**Ponte**
- Here is why.
### Cold
**Fala**
- Here is why.
- The story was written by my brother.
"""


def conferir_na_pagina(caso, telas):
    dados = gerar.montar(caso.roteiro)
    with mock.patch.dict(os.environ, ROTEIRO_GUARDA_PASTA=str(caso.pasta / "guarda")):
        dados["escrita"] = escrita.relatorio(caso.roteiro, dados, "Look at this kettle.", None)
    gerar.escrever(caso.html.parent, dados)
    for i, tela in enumerate(telas):
        pagina, quadro = caso.abrir(tela)
        detalhes = quadro.locator('[data-peca="the-kettle/2"]')
        detalhes.locator("summary").click()
        caso.assertIn("Áudio não ouvido", detalhes.inner_text())
        caso.assertIn("repetição", detalhes.inner_text())
        caso.assertFalse(quadro.evaluate("document.body.scrollWidth > innerWidth"))
        nota = detalhes.locator("select")
        if i:
            quadro.wait_for_function("""document.querySelector('[data-peca="the-kettle/2"] select')?.value === '0'""")
            nota.select_option("4")
        nota.select_option("0")
        caso.salvo(quadro)
        caso.assertEqual(quadro.inner_text("#abrir-painel"), "1 nota")
        caso.assertEqual(quadro.inner_text("#cena-the-kettle .aprovar"), "Aprovar")
        if not i:
            pagina.close()
    pagina.close()
    original = caso.roteiro.read_text(encoding="utf-8")
    caso.roteiro.write_text(original.replace("Look at this kettle.", "Watch this kettle."), encoding="utf-8")
    dados = gerar.montar(caso.roteiro)
    with mock.patch.dict(os.environ, ROTEIRO_GUARDA_PASTA=str(caso.pasta / "guarda")):
        dados["escrita"] = escrita.relatorio(caso.roteiro, dados, "", None)
    gerar.escrever(caso.html.parent, dados)
    _, quadro = caso.abrir(telas[0])
    quadro.wait_for_function("Object.keys(R.notas.estado().notas).length === 1")
    caso.assertEqual(quadro.inner_text("#abrir-painel"), "0 notas")
    item = quadro.locator('[data-peca="the-kettle/2"]')
    item.locator("summary").click()
    caso.assertEqual(item.locator("select").input_value(), "")
    item.locator("select").select_option("5")
    caso.salvo(quadro)
    quadro.click("#enviar")
    texto = caso.esperar_no_lavish()
    caso.assertEqual(entregue.pacote_do_texto(texto)["total"], 1)
    alvo = entregue.guardar(caso.roteiro, [texto], {})[0]
    pacote = json.loads(alvo.read_text(encoding="utf-8"))
    caso.assertEqual(pacote["total"], 1)
    caso.assertEqual(pacote["notas"][0]["texto"], "Escrita · the-kettle/2 · 5")
    caso.assertEqual(pacote["notas"][0]["trecho"], "Watch this kettle.")
    caso.salvo(quadro)
    caso.roteiro.write_text(original, encoding="utf-8")
    dados = gerar.montar(caso.roteiro)
    with mock.patch.dict(os.environ, ROTEIRO_GUARDA_PASTA=str(caso.pasta / "guarda")):
        dados["escrita"] = escrita.relatorio(caso.roteiro, dados, "Look at this kettle.", None)
    gerar.escrever(caso.html.parent, dados)
    _, volta = caso.abrir(telas[0])
    volta.wait_for_function("R.notas.estado().enviado > 0 && R.notas.todas().length === 1")
    caso.assertEqual(volta.inner_text("#enviar"), "Enviar")
    caso.assertEqual(volta.evaluate("R.notas.todas()[0].texto"), "Escrita · the-kettle/2 · 0")


class Confirmacao(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "precisa de Node para o estado da página")
    def test_confirmar_b_nao_confirma_a_nem_edicao_durante_envio(self):
        programa = """
        const assert = require('node:assert/strict');
        const js = require('node:fs').readFileSync('notas.js', 'utf8');
        function abrir(versao, estado) {
          const R = {escrita:{vigentes:new Set(['escrita-'+versao+'-p'])}, cena:()=>({en:'Hot'}),
            guarda:{salvar(){}}, avisar(){}, ancorar:()=>[], dados:{cenas:[{id:'hot'}]}};
          require('node:vm').runInNewContext(js, {R});
          R.notas.juntar(estado);
          return R.notas;
        }
        const a = abrir('a');
        a.avaliar('escrita-a-p','hot','0');
        const b = abrir('b',a.estado());
        assert(!b.pendente());
        b.avaliar('escrita-b-p','hot','5');
        const foto = b.oQueVai();
        assert.deepEqual(Object.keys(foto.notas), ['escrita-b-p']);
        b.marcarEnviado(foto);
        assert(!b.pendente());
        const volta = abrir('a', JSON.parse(JSON.stringify(b.estado())));
        assert.equal(volta.todas()[0].texto,'0');
        assert(volta.pendente());
        const envio = volta.oQueVai();
        volta.avaliar('escrita-a-p','hot','1');
        volta.marcarEnviado(envio);
        assert(volta.pendente());
        volta.marcarEnviado(volta.oQueVai());
        assert(!volta.pendente());
        assert(!abrir('b',volta.estado()).pendente());
        """
        subprocess.run(["node", "-e", programa], cwd=Path(__file__).parent / "pagina", check=True, timeout=10)

    def test_guarda_preserva_confirmacao_mesmo_com_sincronizacao_atrasada(self):
        a = dict(id="escrita-a-p", em=1)
        b = dict(id="escrita-b-p", em=2)
        antes = {"notas": {"a": a, "b": b}}
        depois = {"notas": {"b": dict(b, confirmadaEm=2)}, "enviado": 3}
        junto = guarda.juntar(antes, depois)
        self.assertEqual(guarda.pendentes(junto), [a])
        self.assertEqual(guarda.juntar(junto, antes), junto)
        edicao = dict(b, em=4)
        self.assertEqual(guarda.mais_novo(edicao, depois["notas"]["b"]), edicao)


class Escrita(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.enterContext(mock.patch.dict(os.environ, ROTEIRO_GUARDA_PASTA=tmp.name))
        self.roteiro = self.pasta / "v1.md"
        self.roteiro.write_text(TEXTO, encoding="utf-8")
        self.saida = self.pasta / "revisao.json"
        self.guarda = self.pasta / "notas.json"
        self.guarda.write_text("[]", encoding="utf-8")

    def rodar(self, *args, codigo=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = uso.main([str(self.roteiro), "--pasta", str(self.pasta), "--sem-abrir", *map(str, args)])
        self.assertEqual(rc, codigo, out.getvalue())
        self.assertNotIn("Ready?", out.getvalue())
        self.assertEqual(self.guarda.read_text(), "[]")
        self.assertEqual(self.roteiro.read_text(), TEXTO)
        return out.getvalue()

    def test_pecas_na_ordem_sem_confundir_tela_ou_traducao_com_legenda(self):
        dados, juntas = escrita.entrada(ler.ler(self.roteiro), "a", "Ready?")
        self.assertEqual(
            [p["tipo"] for p in dados["pecas"]],
            [
                "conjunto",
                "titulo",
                "titulo",
                "cena",
                "narracao",
                "legenda",
                "narracao",
                "titulo",
                "cena",
                "narracao",
                "narracao",
            ],
        )
        self.assertEqual(dados["pecas"][5]["texto"], "Dois minutos.")
        self.assertEqual(dados["pecas"][3]["texto"], "Ready?\nHere is why.")
        self.assertEqual(juntas["hot/2"]["anterior"], "Ready?")
        self.assertTrue(juntas["hot/2"]["gravada"])
        self.assertFalse(juntas["cold/1"]["gravada"])
        self.assertEqual(juntas["cold/1"]["anterior"], "Here is why.")
        self.assertIn("repetição", juntas["cena/hot"]["saida"])
        self.assertEqual(juntas["cena/hot"]["saida"], juntas["cena/cold"]["entrada"])
        self.assertIsNone(juntas["cold/2"]["proxima"])
        self.assertIsNone(juntas["cold/2"]["entrada"])
        escrita.conferir(dados)
        self.assertEqual([a["peca"] for a in dados["avaliacoes"] if a["criterio"] == "ativa"], ["cold/2"])
        self.assertFalse(any(a["peca"].startswith("cena/") for a in dados["avaliacoes"]))

    def test_modo_antigo_e_argumentos_invalidos(self):
        self.rodar()
        self.assertNotIn('"escrita":', (self.pasta / "index.html").read_text())
        self.assertIn("--escrita", self.rodar("--parecer", self.guarda, codigo=2))
        self.assertIn("--escrita", self.rodar("--gravado", self.guarda, codigo=2))
        self.assertIn("--guardar", self.rodar("--escrita", self.saida, "--guardar", codigo=2))
        self.assertFalse(self.saida.exists())

    def novo(self, n, *args):
        destino = self.pasta / f"{n}.json"
        self.rodar("--escrita", destino, *args)
        return json.loads(destino.read_text())

    def test_gosto_zero_nao_barra_nem_troca_e_nota_vencida_nao_volta(self):
        rel = self.novo(1)
        p = rel["pecas"][4]
        nota = dict(
            peca=p["id"],
            chave=p["chave"],
            criterio="gancho",
            nota=0,
            origem="modelo",
            trecho=p["texto"],
            justificativa="Não abre a pergunta.",
            alternativa="Why tea?",
        )
        rel["avaliacoes"] = [nota, dict(nota, chave="velha")]
        self.saida.write_text(json.dumps(rel))
        visto = self.novo(2, "--parecer", self.saida)
        self.assertEqual(visto["pecas"][4]["avaliacoes"], [nota])
        self.assertEqual(visto["vencidas"], [dict(nota, chave="velha")])
        self.assertEqual([x["texto"] for x in visto["pecas"]], [x["texto"] for x in rel["pecas"]])
        self.assertEqual(self.novo(3, "--parecer", self.pasta / "2.json")["pecas"], visto["pecas"])
        outro = self.novo(4, "--parecer", self.saida, "--gravado", self.guarda)
        self.assertFalse(outro["pecas"][4]["avaliacoes"])
        self.assertIn("vencido", outro["historico"])
        self.assertNotEqual(outro["pecas"][4]["chave"], p["chave"])
        self.assertIn("incompleto", escrita.aplicar_parecer(rel, {}))

    def test_reutiliza_parecer_da_peca_sem_atribuir_audio_nem_outra_frase(self):
        rel = self.novo(1)
        motivo = {
            "peca": "cold/1",
            "criterio": "junção",
            "trecho": "Here is why.",
            "porque": "Repete.",
            "troca": "Explain.",
        }
        rel["papel"] = {"chave": rel["chave"], "decisao": "refaz", "motivos": [motivo]}
        self.saida.write_text(json.dumps(rel))
        visto = self.novo(2, "--parecer", self.saida)
        self.assertEqual(visto["estado_papel"], "atual")
        self.assertFalse(visto["audio_ouvido"])
        self.assertEqual(
            [p["id"] for p in visto["pecas"] if any(a["origem"] == "modelo" for a in p["avaliacoes"])], ["cold/1"]
        )
        rel["papel"]["chave"] = "anterior"
        self.saida.write_text(json.dumps(rel))
        vencido = self.novo(3, "--parecer", self.saida)
        self.assertEqual(vencido["estado_papel"], "vencido")
        self.assertFalse(any(a["origem"] == "modelo" for p in vencido["pecas"] for a in p["avaliacoes"]))

    def test_nota_do_dono_retorna_no_relatorio_da_mesma_versao(self):
        rel = self.novo(1)
        id_ = "escrita-" + rel["chave"] + "-hot/2"
        arq = self.pasta / (gerar.chave(self.roteiro) + ".json")
        n = dict(id=id_, tipo="nota", texto="Escrita · hot/2 · 0", pedacos=[], cena="hot", titulo="Hot", em=1)
        arq.write_text(json.dumps({"notas": {id_: n}}))
        nova = self.novo(2)
        self.assertEqual(nova["pecas"][4]["notas"][0]["nota"], 0)
        self.assertEqual(nova["pecas"][4]["notas"][0]["origem"], "dono")
        self.assertFalse(nova["pecas"][4]["avaliacoes"])
        arq.write_text(json.dumps({"notas": {id_: dict(n, apagada=True)}}))
        self.assertFalse(self.novo(3, "--parecer", self.pasta / "2.json")["pecas"][4]["notas"])

    def test_guardar_reabre_so_a_nota_da_versao_mesmo_com_envio_antigo(self):
        arquivo = self.pasta / (gerar.chave(self.roteiro) + ".json")
        notas = {}
        envio = self.pasta / "envio.txt"
        alvo = self.pasta / "notas-v1.json"
        novo = TEXTO.replace("Ready?", "Boiling?")

        def conferir(texto, valor):
            self.roteiro.write_text(texto, encoding="utf-8")
            r = escrita.relatorio(self.roteiro, gerar.montar(self.roteiro), "", None)
            self.assertEqual([n["nota"] for n in r["pecas"][4]["notas"]], [] if valor is None else [valor])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(uso.main([str(self.roteiro), "--guardar-de", str(envio)]), 0)
            pacote = json.loads(alvo.read_text())
            self.assertFalse(pacote["aprovadas"])
            self.assertEqual(
                [n["texto"] for n in pacote["notas"]], [] if valor is None else [f"Escrita · hot/2 · {valor}"]
            )
            if valor is not None:
                self.assertEqual(pacote["notas"][0]["trecho"], "Ready?" if texto == TEXTO else "Boiling?")
            return r

        def avaliar(rel, valor):
            id_ = "escrita-" + rel["chave"] + "-hot/2"
            notas[id_] = dict(
                id=id_,
                tipo="nota",
                texto=f"Escrita · hot/2 · {valor}",
                pedacos=[],
                cena="hot",
                titulo="Hot",
                em=valor + 1,
            )
            arquivo.write_text(json.dumps({"notas": notas}))

        avaliar(self.novo(1), 0)
        pacote = dict(roteiro=self.roteiro.name, total=1, notas=list(notas.values()), aprovadas=[])
        envio.write_text("```json\n" + json.dumps(pacote) + "\n```\n")
        original = conferir(TEXTO, 0)
        editada = conferir(novo, None)
        self.assertNotEqual(original["chave"], editada["chave"])
        avaliar(editada, 5)
        conferir(novo, 5)
        conferir(TEXTO, 0)
        conferir(novo, 5)
        bruto = json.loads((self.pasta / "notas-v1-bruto.json").read_text())
        self.assertEqual(bruto["disco"]["notas"], notas)
        self.assertEqual(len(bruto["envios"]), 1)

    def test_vizinha_mudou_refaz_contexto_e_recupera_versao(self):
        antes = self.pasta / "antes.md"
        antes.write_text(TEXTO.replace("Ready?", "Boiling?"))
        velho = gerar.montar(antes)
        rel = escrita.relatorio(antes, velho, "", None)
        atual = self.novo(1, "--antes", antes)
        self.assertNotEqual(rel["pecas"][6]["chave"], atual["pecas"][6]["chave"])
        self.assertEqual(rel["pecas"][6]["juncao"]["anterior"], "Boiling?")
        self.assertEqual(atual["pecas"][6]["juncao"]["anterior"], "Ready?")
        self.assertEqual(atual["comparacao"]["cenas"][0]["estado"], "mudou")
        self.assertEqual(atual["comparacao"]["cenas"][1]["estado"], "igual")
        self.assertEqual(antes.read_text(), TEXTO.replace("Ready?", "Boiling?"))
        self.assertFalse(rel["comparacao"]["tem_anterior"])

    def test_mesmo_relatorio_na_pagina_e_na_cli_sem_sobrescrever(self):
        fim = self.pasta / "fala.txt"
        fim.write_text("Ready?", encoding="utf-8")
        saida = self.rodar("--gravado", fim, "--escrita", self.saida)
        self.assertIn("áudio não ouvido", saida)
        rel = json.loads(self.saida.read_text())
        self.assertEqual(self.saida.stat().st_mode & 0o077, 0)
        pagina = (self.pasta / "index.html").read_text()
        dados = json.loads(pagina.split('id="dados">')[1].split("</script>")[0])
        self.assertEqual(rel, dados["escrita"])
        self.assertIn("repetição", rel["pecas"][4]["juncao"]["entrada"])
        self.assertEqual(rel["pecas"][-1]["avaliacoes"][0]["nota"], 2)
        self.assertEqual(rel["pecas"][-1]["avaliacoes"][0]["origem"], "regra")
        self.assertNotIn("áudio ouvido", saida)
        self.rodar("--escrita", self.saida, codigo=2)
        self.assertEqual(rel, json.loads(self.saida.read_text()))
        self.rodar("--escrita", self.guarda, codigo=2)
