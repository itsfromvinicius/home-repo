# Stress de tela

Força uma tela em navegador real e devolve `PASSOU`, `FALHOU` ou `FALTA PROVA`. Roda a pedido: não é trava e não entra em toda PR.

```bash
~/video-venv/bin/python -m scripts.stress decisoes
~/video-venv/bin/python -m scripts.stress volta
```

Requer o mesmo ambiente do [verify-home](../../.agents/skills/verify-home/SKILL.md): Linux com glibc, GCC, Playwright e WebKit. `--motor chromium` serve onde o WebKit não abre; aí só os pedidos da página são barrados fora da cópia, não os do processo.

Cada tela roda sete casos em 390 e 1280 px, com dados sintéticos e servidor próprio: texto enorme, lista vazia, lista cheia, clique duplo, rede lenta, rede caída e voltar no meio. A saída traz uma linha por caso, o passo que quebrou, o tempo e a pasta `Provas:` com os prints. O do momento da quebra começa com `FALHOU-`.

Caso pulado sai como `FALTA PROVA`. `--caso <nome>` roda um só. `--plantar clique-duplo|largura|corte|rede` planta o defeito só na cópia, para provar que a ferramenta o pega; `/volta` só aceita `largura` e `corte`, porque não envia nada. Em `/volta`, o aviso de rede caída é o do próprio navegador.

Tela nova: uma classe como `scripts/stress/volta.py`, com um método por caso, registrada em `TELAS` no `__main__.py`.
