import json
import os
import subprocess
import unittest
from unittest import mock

from scripts import crew_teto

FIM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "decisoes", "fim.js")
JORNADA = """
const criar = (tag, texto) => ({ texto, dataset: {}, append() {}, addEventListener(_, fazer) { this.tocar = fazer; } });
Object.assign(globalThis, {
  visual: { criar },
  envio: { guardado: () => "", novoEvento: () => "e" },
  notas: { presas: () => [] },
  recibo: { fecho: () => ({ titulo: "", fim: "", classe: "" }) },
  anotador: {},
});
require(process.argv[1]);
const depois = new Set(["adiada", "outra"]);
const ler = (...ids) => {
  const lido = { faltam: [{ id: "aberta" }], esperam: ids.length, guardadas: ids.map((id) => ({ id })), teto: 8 };
  const { faltam, esperam } = globalThis.fim.fila(lido, depois);
  return { faltam: faltam.map((d) => d.id), esperam };
};
const passos = { antes: ler("adiada") };
const tela = { respostas: [], lista: [], depois: 2, esperam: 1, teto: 8, reler: () => (passos.vista = ler("adiada")) };
globalThis.fim.pintar(tela).find((peca) => peca.texto === "Ver agora").tocar();
passos.depois = [...depois];
passos.nova = ler("adiada", "nova");
console.log(JSON.stringify(passos));
"""


class Repartir(unittest.TestCase):
    def test_sem_configurar_cabem_oito_e_a_reaberta_passa_mesmo_sem_vaga(self):
        comuns = [dict(id=n) for n in range(9)]
        reaberta = dict(id="reaberta", reaberta_at="2027-01-02T10:00:00Z")
        with mock.patch.dict(os.environ, CREW_DECISOES_TETO=""):
            mostrar, guardadas = crew_teto.repartir([*comuns, reaberta], 0, lambda d: False)
        self.assertEqual((mostrar, guardadas), ([*comuns[:8], reaberta], comuns[8:]))


class VerAgora(unittest.TestCase):
    def setUp(self):
        feito = subprocess.run(["node", "-e", JORNADA, FIM], capture_output=True, text=True, timeout=30, check=True)
        self.passos = json.loads(feito.stdout)

    def test_mostra_a_guardada_mesmo_se_o_dono_a_deixou_para_depois(self):
        self.assertEqual(self.passos["antes"], dict(faltam=["aberta"], esperam=1))
        self.assertEqual(self.passos["vista"], dict(faltam=["aberta", "adiada"], esperam=0))
        self.assertEqual(self.passos["depois"], ["outra"])

    def test_o_teto_continua_valendo_para_a_que_chega_depois_do_toque(self):
        self.assertEqual(self.passos["nova"], dict(faltam=["aberta", "adiada"], esperam=1))


if __name__ == "__main__":
    unittest.main()
