import time
import unittest

from scripts.coletor import pessoa, segredo


class Documentos(unittest.TestCase):
    def test_cartao_e_cpf_saem_antes_de_gravar(self):
        texto = "cartão " + "4111 " * 4 + "e cpf " + "111.222.333" + "-44, dia 02/01/2026"
        self.assertEqual(segredo.sem_segredo(texto), "cartão [documento] e cpf [documento], dia 02/01/2026")

    def test_numero_solto_ficha_e_segredo_saem(self):
        ficha = "NOME: Fulana\nCPF: 1\nMÃE: Beltrana\nENDEREÇO: rua"
        casos = {
            "liga " + "8" * 11 + " às 10:30 de 2026": "liga [número] às 10:30 de 2026",
            ficha: "[ficha de pessoa]",
            "MEU_TOKEN=" + "abc12345xyz": "MEU_TOKEN=[segredo]",
        }
        for texto, limpo in casos.items():
            with self.subTest(limpo=limpo):
                self.assertEqual(pessoa.sem_dado_de_pessoa(texto), limpo)

    def test_dado_de_pessoa_em_frase_comum_sai(self):
        casos = {
            "a senha do cartão é " + "4829" + "13": "a senha do cartão é [segredo]",
            "a senha que eu uso no banco é " + "4829" + "13": "a senha que eu uso no banco é [segredo]",
            "a senha do cartão de crédito da loja é "
            + "4829"
            + "13": "a senha do cartão de crédito da loja é [segredo]",
            "4829" + "13 é a senha": "[segredo] é a senha",
            "cvv " + "123": "cvv [segredo]",
            "o código de segurança é " + "987": "o código de segurança é [segredo]",
            "meu RG é " + "12.345.678" + "-9": "meu RG é [documento]",
            "é " + "12.345.678" + "-X mesmo": "é [documento] mesmo",
            "agência " + "1234 conta " + "56789-0": "agência [conta] conta [conta]",
            "moro na Rua das Flores, " + "123": "moro na [endereço]",
            "o cep é " + "12345" + "-678": "o cep é [endereço]",
            "cep " + "12345" + "678": "cep [endereço]",
            "me liga " + "9" + "12345678": "me liga [telefone]",
            "manda para fulana@" + "exemplo.test": "manda para [email]",
            "https://wa.me/" + "55" + "11912345678": "https://wa.me/[telefone]",
        }
        for texto, limpo in casos.items():
            with self.subTest(limpo=limpo):
                self.assertEqual(pessoa.sem_dado_de_pessoa(texto), limpo)

    def test_senha_so_de_numeros_sai_em_frase_longa_ou_depois_de_virgula(self):
        for frase in (
            "a senha que eu uso em todos os lugares desde que mudei de casa era ",
            "a senha que eu uso, ",
            "o pin que eu uso no cartao que fica na gaveta de casa é ",
            "a senha que eu uso no banco agora: ",
            "a senha que eu uso no banco agora=",
            "senha: ",
            "senha=",
            "a senha e o login é ",
            "mudei a senha e o total é 1500, a senha nova é ",
        ):
            with self.subTest(frase=frase):
                self.assertEqual(pessoa.sem_dado_de_pessoa(frase + "0000" + "00"), frase + "[segredo]")

    def test_senha_explicada_com_total_ou_saldo_no_meio_sai(self):
        for frase in (
            "a senha do app que mostra o extrato e o saldo é ",
            "a senha pra ver o extrato e o saldo: ",
            "o pin para abrir o caixa e o total, ",
            "a senha que uso e o preço que pago por ela é ",
            "a senha do app onde vejo o extrato e o saldo é ",
            "a senha de ver o extrato e o saldo: ",
            "o pin de acessar o caixa e o total é ",
            "a senha do app q mostra o extrato e o saldo é ",
            "a senha do app cujo resumo traz o extrato e o saldo é ",
            "a senha pedida quando abro o extrato e o saldo é ",
            "a senha do app com o extrato e o saldo é ",
            "a senha pra eu ver o extrato e o saldo: ",
            "a senha pra vocês verem o extrato e o saldo é ",
            "a senha ao abrir o extrato e o saldo é ",
            "a senha mostrando o extrato e o saldo: ",
            "a senha usada no caixa e o total é ",
            "o pin no qual vejo o extrato e o valor é ",
            "a senha usada e o total ",
            "a senha de entrar e o saldo é ",
        ):
            with self.subTest(frase=frase):
                self.assertEqual(pessoa.sem_dado_de_pessoa(frase + "0000" + "00"), frase + "[segredo]")

    def test_valor_ambiguo_nao_revela_senha_nem_pin(self):
        for frase in (
            "a senha e o valor é ",
            "a senha do app e o saldo é ",
            "a senha mudou e o total: ",
            "a senha mudou e o custo era ",
            "a senha mudou, e o saldo: ",
            "o pin do app e o preço é ",
            "senha e o total ",
            "a senha e o valor = ",
            "a senha trocou e o saldo é ",
        ):
            for numero in ("0" * 6, "1357", "1500"):
                with self.subTest(frase=frase, tamanho=len(numero)):
                    self.assertEqual(pessoa.sem_dado_de_pessoa(frase + numero), frase + "[segredo]")

    def test_mesmo_depois_de_trocar_senha_nao_libera_codigo_como_total(self):
        for numero in ("0" * 4, "0" * 6, "135" + "791", "13 57", "135-791"):
            frase = "mudei a senha e o total é "
            with self.subTest(tamanho=len(numero)):
                self.assertEqual(pessoa.sem_dado_de_pessoa(frase + numero), frase + "[segredo]")

    def test_espacos_longos_nao_travam_a_limpeza_nem_deixam_a_senha_passar(self):
        espacos = " " * 3200
        inicio = time.process_time()
        for prefixo in ("senha", "senha do app", "senha e o total", "pin"):
            texto = prefixo + espacos
            self.assertEqual(pessoa.sem_dado_de_pessoa(texto + "x"), texto + "x")
            self.assertEqual(pessoa.sem_dado_de_pessoa(texto + "1357"), texto + "[segredo]")
        for separador in (" ", " é ", " : ", " = "):
            texto = "senha do app" + espacos + separador
            self.assertEqual(pessoa.sem_dado_de_pessoa(texto + "teste" + "1357"), texto + "[segredo]")
        self.assertLess(time.process_time() - inicio, 1.0)

    def test_todas_as_senhas_da_mesma_frase_saem(self):
        uma, outra = "0000" + "00", "1111" + "11"
        for frase in (
            "a senha antiga era {} e a nova é {}",
            "a senha antiga era {}, a nova é {}",
            "as senhas do banco, {} e {}",
            "o pin do cartão era {} e agora é {}",
        ):
            with self.subTest(frase=frase):
                limpo = pessoa.sem_dado_de_pessoa(frase.format(uma, outra))
                self.assertEqual(limpo, frase.format("[segredo]", "[segredo]"))

    def test_total_depois_da_senha_explicada_fica(self):
        for frase in (
            "a senha que eu uso é {} e o total é 1500",
            "a senha pra entrar é {} e o saldo: 1500",
            "o pin que eu uso era {} e o valor era 1500",
        ):
            with self.subTest(frase=frase):
                limpo = pessoa.sem_dado_de_pessoa(frase.format("0000" + "00"))
                self.assertEqual(limpo, frase.format("[segredo]"))

    def test_total_protege_so_o_proprio_numero(self):
        for frase in (
            "troquei a senha e o valor novo é ",
            "a senha do app e o saldo ficam no caderno, é ",
            "a senha do cartao e o saldo eu te passo: ",
            "mudei a senha e o total é 1500 e a nova é ",
            "mudei a senha e o total é 1500, a nova: ",
        ):
            with self.subTest(frase=frase):
                self.assertEqual(pessoa.sem_dado_de_pessoa(frase + "0000" + "00"), frase + "[segredo]")

    def test_total_fora_da_forma_simples_sai(self):
        for frase in (
            "a senha mudou e o valor que eu digito é ",
            "a senha do app e o valor que eu uso: ",
            "mudei a senha e o valor da nova é ",
            "a senha e o valor ",
            "a senha e o valor, ",
        ):
            with self.subTest(frase=frase):
                self.assertEqual(pessoa.sem_dado_de_pessoa(frase + "0000" + "00"), frase + "[segredo]")

    def test_segunda_senha_explicada_com_saldo_no_meio_sai(self):
        frase = "a senha que eu uso era {} e a que mostra o extrato e o saldo é {}"
        limpo = pessoa.sem_dado_de_pessoa(frase.format("0000" + "00", "1111" + "11"))
        self.assertEqual(limpo, frase.format("[segredo]", "[segredo]"))

    def test_senha_trocada_nao_encurta_o_alcance_ate_a_segunda(self):
        frase = "a senha do banco quando entro no caixa era {} e a que mostra o extrato e o saldo é {}"
        limpo = pessoa.sem_dado_de_pessoa(frase.format("0000" + "00", "1111" + "11"))
        self.assertEqual(limpo, frase.format("[segredo]", "[segredo]"))

    def test_alcance_ate_a_segunda_senha_nao_depende_da_troca_da_primeira(self):
        frase = "a senha era {}" + " e depois" * 7 + " a nova é {}"
        limpo = pessoa.sem_dado_de_pessoa(frase.format("0000" + "00", "1111" + "11"))
        self.assertEqual(limpo, frase.format("[segredo]", "[segredo]"))

    def test_texto_comum_fica_inteiro(self):
        for texto in (
            "https://x.com/i/status/" + "1" * 19,
            "ganhou 5 mil views em 2026",
            "a senha mudou às 10:30",
            "a senha chegou. O prazo é 2026",
            "mudei a senha e o total é 1500",
            "mudei a senha do cartão da loja e o valor é 1500",
            "troquei o pin e o preço é 1500",
            "Mudei o PIN e o saldo é 350",
            "troquei a senha e o custo era 1500",
            "mudei a senha, e o saldo: 1500",
            "2026 é a data",
            "a rua estava cheia",
            "a conta fechou em 30%",
            "versão 1.2.3 de 02/01/2026",
        ):
            with self.subTest(texto=texto):
                self.assertEqual(pessoa.sem_dado_de_pessoa(texto), texto)

    def test_limpar_de_novo_nao_muda(self):
        uma = pessoa.sem_dado_de_pessoa("a senha é " + "4829" + "13, agência " + "1234, me liga " + "9" + "12345678")
        self.assertEqual(pessoa.sem_dado_de_pessoa(uma), uma)
