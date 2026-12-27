# Entrega do dono

O dono manda ou aponta algo pronto (skill, workflow ou documento) e o chief traz com um comando:

```
python scripts/crew.py passar mac:~/Downloads/minha-skill --do-dono "<as palavras dele>"
```

A origem é `mac:<caminho>` ou `pc:<caminho>`. O comando busca o original na máquina dele, tira comentário e fim de linha que os freios recusam, abre a PR e põe na fila de merge. A frase, a origem, os sha256 e a hora ficam na PR, que é pública.

- **Limite, aceito pelo dono:** isso é rastro, não prova contra um agente decidido a burlar.
- Só entra arquivo novo ou idêntico, em `.agents/skills/`, `docs/` ou `.github/workflows-desligados/`. O workflow entra desligado.
- `Freios`, `Registro da PR` e `Auditoria` rodam sempre. O Registro dispensa revisor e prova só se a PR é um commit único em cima da main, cada arquivo é novo e bate com o sha256 escrito (`scripts/freios/entrega_do_dono.py`).
- Sem a frase ou sem a origem na máquina dele, a PR segue com revisor. Worker não roda `passar`.
