import re

from scripts.fabrica.porteiro import CREW, mexe_no_crew

LIMITE_PRODUCAO = 50
COMUNS = {
    "ciclo": "mede duração e custo já ocorrido",
    "frente_campos": "aponta campos ausentes na Frente",
    "frentes": "lê issues e monta a lista de Frentes",
    "handoff": "avisa sobre compactações",
    "imagens": "lista anexos do pedido",
    "log": "tabula o histórico de uso",
    "main_vermelha": "avisa sobre falha nos freios",
    "medida": "mede tempo e tokens já usados",
    "mesa_texto": "formata a Mesa",
    "orfas": "avisa sobre commits sem PR",
    "painel": "apresenta o estado das sessões",
    "pasta": "isola os testes e limpa diretórios temporários dos ensaios",
    "quadro": "agrupa tarefas e Frentes para exibição",
    "recarga": "lê carimbos dos arquivos",
    "recibo": "lê o andamento de uma resposta",
    "rotina": "resume avisos de rotina",
    "sessao": "lê eventos de sessões",
    "triagem": "lista PRs e checks com falha",
}
PESSOA = {
    "acorda": "acorda o chief e pode consumir cota",
    "agy": "inicia agente",
    "alarmes": "consulta painel de worker inclusive remoto",
    "atraso": "consulta logins",
    "autoatualiza": "junta main e empurra commits",
    "autopull": "atualiza a árvore de trabalho",
    "avise": "encerra processos",
    "busca": "consulta máquina remota",
    "causa": "identifica processo para recuperação",
    "chefes": "distribui autoridade entre chefes",
    "chefes_portao": "autoriza ações e merge",
    "chefes_sono": "inicia o Pi",
    "chief": "controla a recuperação do chief",
    "ciclo_recursos": "lê a chave do histórico de recursos",
    "coletas": "liga e desliga serviços",
    "compactacao": "escolhe parâmetros por modelo",
    "conversa": "encaminha ordens e decisões",
    "coracao": "derruba Vigia travado",
    "cota": "decide disponibilidade de cota",
    "cota_inline": "consulta cota e login",
    "decisoes": "sincroniza decisões entre máquinas",
    "decisoes_servidor": "serve conversas e decisões",
    "destino": "autoriza fechar trabalho",
    "ditado": "valida ordem de mescla",
    "doctor": "sonda máquina remota",
    "dono": "altera a lista do dono entre máquinas",
    "drill": "cria e limpa ambientes de teste",
    "drill_chief": "inicia e encerra chief de ensaio",
    "drill_servico": "exercita serviço e processos",
    "drill_sozinha": "inicia ensaio de recuperação",
    "empurrar": "envia dados para outra máquina",
    "entregas": "autoriza quem registra a fala do dono e quem recebe o pedido",
    "esforco": "controla esforço do modelo",
    "etapas": "valida passagem de etapa da PR",
    "falas": "guarda e reentrega falas do dono",
    "nomes_antigos": "reconcilia pedidos e etapas de PR após a troca de nome do repositório",
    "fecha_sozinho": "fecha worker e libera árvore",
    "fila": "autoriza gasto e abertura de worker",
    "fila_abrir": "inicia worker local ou remoto",
    "filtro": "controla divulgação e pedidos ao dono",
    "firstmate": "lê respostas de outro serviço",
    "frota": "repassa comandos entre máquinas",
    "gc": "mata processos e limpa travas",
    "gerente": "atribui responsabilidade por pedidos",
    "leve": "autoriza e executa comandos",
    "maquinas": "aceita e limpa estado recebido",
    "medidor": "altera configuração de avisos",
    "mesa": "envia respostas e executa comandos",
    "mesclar": "executa merge",
    "metricas": "executa medição em outro host",
    "migrar": "move estado",
    "notas": "apaga notas e sincroniza decisões",
    "origem": "traz arquivos de outra máquina",
    "passar": "publica e pede merge",
    "pesado": "reserva recursos e executa comandos",
    "porta": "veta merge",
    "prazos": "consulta estado de máquinas e dispara alertas",
    "pronto": "confere head e checks",
    "prs": "decide prontidão para merge",
    "rascunhos": "confere pendências da PR",
    "recursos": "consulta recursos por SSH",
    "recursos_pc": "altera dados de capacidade usados pela fila",
    "registro": "registra saída da fila",
    "remote": "executa SSH",
    "resposta": "repassa resposta para outra máquina",
    "retomada": "abre sessão de agente",
    "retomada_auto": "decide retomada e gasto",
    "revisor_auto": "abre revisor",
    "servico": "controla processos do chief",
    "slide": "confere aprovação de publicação",
    "suite": "controla permissão para executar testes",
    "triagem_pedido": "autoriza abertura de tarefa",
    "troca": "derruba painel",
    "troca_conversa": "fecha conversa e altera estado",
    "uma_revisao": "autoriza nova revisão",
    "vigia": "dispara merge e recuperação",
    "vigia_no_logon": "instala e desfaz serviço",
    "visto": "encaminha eventos entre máquinas",
    "voz": "autoriza texto na voz do dono",
    "worktree": "cria árvore de trabalho",
}


def comum(caminho):
    nome = re.fullmatch(r"scripts/crew_(\w+)\.py", caminho)
    return bool(nome and nome[1] in COMUNS and nome[1] not in PESSOA)


def tamanho(bruto):
    soma = 0
    for registro in bruto.removesuffix(b"\0").split(b"\0"):
        novas, antigas, caminho = registro.split(b"\t", 2)
        if not re.fullmatch(rb"scripts/test_\w+\.py", caminho):
            soma += int(novas) + int(antigas)
    return soma


def risco(caminhos, numstat):
    if not mexe_no_crew(caminhos):
        return None
    if any(not comum(c) for c in caminhos if c.lower().startswith(CREW)):
        return "MÉDIA"
    try:
        linhas = tamanho(numstat())
    except ValueError:
        return "MÉDIA"
    return "BAIXA" if linhas <= LIMITE_PRODUCAO else "MÉDIA"
