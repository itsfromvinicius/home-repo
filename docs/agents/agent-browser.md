# agent-browser: tirar a própria dúvida sobre uma página

Dúvida sobre o que a página faz ou mostra se responde abrindo a página, não perguntando. Feito quando a resposta cita o que o DOM devolveu depois da ação.

## Onde rodar

No GitHub Actions, ou numa máquina que já tenha `agent-browser`. Na VPS ele não está instalado: não instale. Para instalar no job:

```
npm install -g agent-browser@0.27.0 && agent-browser install --with-deps
```

Medido num `ubuntu-24.04`: `open` em cerca de 1 s; memória somada dos processos cerca de 1,4 GB (conta a partilhada mais de uma vez, é o teto).

`agent-browser skills get core --full` traz o guia inteiro da versão instalada; este documento é o mínimo e as regras daqui.

## Regras

- Só página local ou de teste, em perfil novo (o padrão). Nunca `connect` a um navegador já aberto, `--profile` de alguém nem conta logada.
- Nada de publicar, comprar, apagar ou enviar formulário que saia da máquina.

## Passo a passo

1. Suba a página e abra:

   ```
   python3 -m http.server 8123 --bind 127.0.0.1 --directory <pasta> &
   agent-browser open http://127.0.0.1:8123/form.html
   ```

2. Veja o que existe. Cada linha ganha um `ref`:

   ```
   $ agent-browser snapshot -i
   - heading "Cadastro de teste" [level=1, ref=e1]
   - textbox "Nome" [ref=e4]
   - button "Enviar" [ref=e2]
   - button "Apagar" [disabled, ref=e3]
   ```

   A ordem dos `ref` não segue a ordem da tela: leia o nome antes de usar `@eN`.

3. Aja e leia o efeito:

   ```
   $ agent-browser fill '#nome' Maria
   ✓ Done
   $ agent-browser find role button click --name Enviar
   ✓ Done
   $ agent-browser get text '#saida'
   Olá, Maria
   ```

   `✓ Done` diz que o comando rodou, não que a página reagiu: clicar num botão desabilitado também responde `✓ Done`. A prova é a leitura.

   Outras leituras: `get count <seletor>`, `get value <seletor>`, `is visible <seletor>`, `console` (o `console.log` da página) e `errors` (exceções).

4. Foto, quando o que importa é visual, e anexo na PR:

   ```
   agent-browser screenshot foto.png
   gh pr comment <número> --body "O que a foto mostra" --attach './foto.png#texto alternativo'
   ```

5. Feche: `agent-browser close`.

## Quando falha

| Saída | Faça |
| --- | --- |
| `✗ Element not found` | `snapshot -i` de novo: o seletor está errado ou a página mudou |
| `net::ERR_CONNECTION_REFUSED` no `open` | o servidor local não subiu: confira a porta |
| navegador não abre | `agent-browser doctor` |
