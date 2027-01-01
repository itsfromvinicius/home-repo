# Ensaio do isolamento do agente

Mostra o que a Fábrica entrega ao Claude Code antes e depois da [PR #1393](https://github.com/itsfromvinicius/home-repo/pull/1393). Não prova que o sandbox barra a gravação: só a configuração gerada. Rode na raiz do repositório.

Os dois comandos usam este filtro:

```sh
F='import json,sys; c=json.load(sys.stdin); print("allow:", c["permissions"]["allow"]); print("deny:", c["permissions"]["deny"]); print("sandbox:", c.get("sandbox")); print("só regras gerenciadas:", c.get("allowManagedPermissionRulesOnly"))'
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
só regras gerenciadas: None
```

## Depois

Como no `blindar.sh`, o `cercar.py` lê o ambiente do job. Não limpe as variáveis: é delas que saem as pastas de `denyWrite`.

```sh
python3 -I scripts/fabrica/cercar.py /tmp/ensaio-repo | python3 -I -c "$F"
```

```
allow: ['Bash', 'Read', 'Glob', 'Grep', 'Agent', 'Skill', 'TodoWrite', 'Edit(//tmp/ensaio-repo/**)', 'Edit(//tmp/**)']
deny: ['Read(//proc/**)', 'Edit(//**/.github/workflows/**)', 'Edit(//**/.github/actions/**)']
sandbox: {'allowUnsandboxedCommands': False, 'filesystem': {'denyWrite': ['/home/runner/work/_temp/_runner_file_commands', '/opt/hostedtoolcache', '/home/runner/work/_actions', '/home/runner/.local', '/var/lib/fabrica-base']}}
só regras gerenciadas: True
```

Saída com as pastas do job de implementação da Fábrica; o `deny` é conferido por `test_cercar.py`. `denyWrite` só lista pasta que existe, então muda com o job e a máquina: `$RUNNER_TEMP/fabrica`, por exemplo, só entra onde foi criada. O `deny` de edição só cobre os workflows e as actions, e some com `FLUXOS_ABERTOS=sim` ([como abrir](../fabrica-chaves.md)). O resto do modelo `claude-gerenciado.json` (`env` e coautoria) não muda. Nos jobs `implement` e `implement-pr`, o `cercar.py` também liga o hook de [espera de comando](issue-tracker.md#medir-a-suíte).
