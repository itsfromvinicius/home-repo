# Relógio da Fábrica

O GitHub atrasa o agendamento (issue 1399). Um timer do usuário na VPS dispara `agent-destrava.yml`, `agent-promote-queued.yml` e `agent-promote-behind.yml` a cada 10 minutos.

Os arquivos `fabrica-relogio.*` são cópias das unidades em `~/.config/systemd/user/`. Mudar aqui não muda o relógio instalado.

## Mescla na VPS (#1697)

As unidades `mescla.*` são separadas. Não substitua o relógio acima. A cada 25 s o lançador lê a referência da main pela API e baixa o arquivo daquela main só se mudou. Se não consegue confirmar a referência, não executa a cópia anterior. Com menos de 1.000 chamadas REST restantes, para antes de consultar as PRs.

### Observar, sem agir

Só depois de entrar na main. Use uma chave de acesso refinada exclusiva de home-repo, com leitura de Actions, Checks, Contents, Issues, Pull requests, Variables e Metadata. Guarde em `~/.config/fabrica/mescla.env` (modo 600) como `GH_TOKEN=...`, sem `VPS_PERMITE_AGIR`. Não use a chave do usuário. Com os agentes e a revisão ligados, no checkout atualizado da main:

```bash
gh variable set FABRICA_VPS --body observar --repo itsfromvinicius/home-repo
install -d ~/.config/systemd/user
install -m 644 scripts/fabrica/relogio/mescla.{service,timer,sh} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now mescla.timer
journalctl --user -u mescla.service -f
```

O log mostra a cota, a main, a proposta e, separadamente, se passou pela reconferência. Compare a proposta com os passos reais de Actions na mesma PR e ponta, não com o resultado de uma tentativa de auto-merge. Em diretório privado, fora do Git:

```bash
journalctl --user -u mescla.service -o cat | grep 'passo #' > vps.log
gh run view NUMERO --repo itsfromvinicius/home-repo --log | grep 'passo #' >> actions.log
```

Repita a segunda linha para execuções de Next Step e Promote Queued após a entrada. Da raiz da main, rode `python3 -m scripts.fabrica.comparar_vps /caminho/actions.log /caminho/vps.log`. Não conta repetições; acusa inclusive propostas diferentes para uma mesma ponta. Exige 20 pares distintos. Confira os horários, as etiquetas e a revisão de cada diferença. Não ligue com divergência inexplicada.

### Ativação manual e volta

Só com a prova acima, a autorização do responsável e a fila de passos antigos drenada. Antes da troca, configure no ambiente protegido do Actions o segredo `RESERVA_PAT` (Variables escrita, Actions leitura, somente neste repo). Na VPS troque a chave por outra que também escreva em Contents, Pull requests e Variables e adicione `VPS_PERMITE_AGIR=sim` ao arquivo privado. Para PRs que alteram workflows o GitHub pode exigir Workflows escrita; sem permissão a mescla é recusada. Não amplie a chave de observação. Use `FABRICA_VPS=ligada` por último. **Deixe FABRICA_VPS_REVISAO vazia** até #1690 entrar e ser conferida.

A VPS só age em PRs da casa, autorizadas pela agenda, sem etiquetas nem auto-merge e com checks verdes. O pedido opcional de revisão põe a etiqueta; o disparo continua no relógio do Actions. Herança de sim que exige git, trabalho em andamento, consertos e paradas continuam com a agenda. Não é uma reprodução de todos os eventos do sino. A agenda roda mesmo com a VPS saudável; no modo ligado intercala outra varredura, de modo que há uma a cada cinco minutos. O GitHub pode atrasar cron e runner.

O POST de uma variável temporária `PASSO_<PR>_<SHA>` reserva a decisão. Só a agenda serializada por ramo recolhe uma reserva órfã: execução encerrada ou VPS há mais de dois minutos (serviço limitado a 90 s mais 5 s para sair). Não execute o módulo ativo à mão. Se faltar permissão para reservar, volte ao modo antigo. Confira após as dez primeiras mesclas a diferença entre `merged_at` e o último requisito verde (check obrigatório, revisão ou sim); meta abaixo de um minuto.

Para voltar, pare o timer e o serviço, espere terminar a rodada e troque a variável: `systemctl --user disable --now mescla.timer && systemctl --user stop mescla.service && gh variable set FABRICA_VPS --body desligada --repo itsfromvinicius/home-repo`. Sem acesso à VPS, mude a variável diretamente: a próxima rodada não age. Antes de reativar, confira reservas de pontas já fechadas se houve uma queda durante o DELETE.
