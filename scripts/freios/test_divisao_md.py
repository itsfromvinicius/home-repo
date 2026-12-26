import unittest

from scripts.freios import divisao_md

FONTE = """---
name: x
---
# Notas

Abertura.

## Vídeo

Veja [a voz](#voz-e-som).

```
## isto e codigo
```

### Cortes

c

## Voz e som

v
""".encode()


class Secoes(unittest.TestCase):
    def setUp(self):
        self.blocos = divisao_md.blocos(FONTE)

    def test_uma_secao_por_titulo_do_nivel_que_divide(self):
        self.assertEqual([b.nome for b in self.blocos], ["", "Vídeo", "Voz e som"])
        self.assertTrue(self.blocos[0].fica)

    def test_cobre_o_arquivo_inteiro(self):
        self.assertEqual(self.blocos[0].inicio, 0)
        self.assertEqual(self.blocos[-1].fim, len(FONTE))
        for antes, depois in zip(self.blocos, self.blocos[1:]):
            self.assertEqual(antes.fim, depois.inicio)

    def test_link_para_outra_secao_junta_as_duas(self):
        self.assertEqual(self.blocos[1].afim, {2})

    def test_lista_as_partes_da_secao(self):
        self.assertEqual([nome for nome, _ in self.blocos[1].partes], ["Cortes"])

    def test_sem_titulo_nao_ha_o_que_dividir(self):
        self.assertEqual([b.nome for b in divisao_md.blocos(b"a\n" * 10)], [""])


if __name__ == "__main__":
    unittest.main()
