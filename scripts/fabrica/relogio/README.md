# Relógio da Fábrica

O GitHub atrasa o agendamento (issue 1399). Um timer do usuário na VPS dispara `agent-destrava.yml`, `agent-promote-queued.yml` e `agent-promote-behind.yml` a cada 10 minutos.

Os dois arquivos desta pasta são cópia das unidades em `~/.config/systemd/user/`. Mudar aqui não muda o relógio instalado.
