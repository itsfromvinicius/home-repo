# Ensaio do isolamento do agente

Mostra o que a Fábrica entrega ao Claude Code antes e depois da [PR #1393](https://github.com/itsfromvinicius/home-repo/pull/1393). Não prova que o sandbox barra a gravação: só a configuração gerada. Rode na raiz do repositório.

Os dois comandos usam este filtro:

```sh
F='import json,sys; c=json.load(sys.stdin); print("allow:", c["permissions"]["allow"]); print("deny:", c["permissions"]["deny"]); print("sandbox:", c.get("sandbox"))'
```

## Antes

O `blindar.sh` instalava o modelo sem mudar nada.

```sh
git show 760f49c471e4139249a683a2b14157b5e6628c6d:scripts/fabrica/claude-gerenciado.json | python3 -I -c "$F"
```

```
allow: ['Bash', 'Read', 'Edit', 'Write', 'Glob', 'Grep', 'Agent', 'Skill', 'TodoWrite']
deny: ['Read(//proc/**)']
sandbox: None
```

## Depois

```sh
env -i "$(command -v python3)" -I scripts/fabrica/cercar.py /tmp/ensaio-repo | python3 -I -c "$F"
```

```
allow: ['Bash', 'Read', 'Glob', 'Grep', 'Agent', 'Skill', 'TodoWrite', 'Edit(//tmp/ensaio-repo/**)', 'Edit(//tmp/**)']
deny: ['Read(//proc/**)', 'Edit(//**/.githooks/**)', 'Edit(//**/scripts/freios/**)', 'Edit(//**/.github/**)', 'Edit(//**/.claude/**)']
sandbox: {'allowUnsandboxedCommands': False, 'filesystem': {'denyWrite': ['/var/lib/fabrica-base']}}
```

Saída colhida num job da Fábrica. `denyWrite` só lista pasta que existe: numa máquina sem `/var/lib/fabrica-base`, vem vazio.
