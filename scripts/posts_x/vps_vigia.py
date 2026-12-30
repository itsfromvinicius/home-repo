import json

AVISAR = "avisoDoX"
VIGIAR = """([fora, padrao, avisar]) => {
  if (window !== top) return
  const limite = new RegExp(padrao, 'iu'), antigos = new Map()
  const visiveis = () => {
    const nos = new Set(), letras = document.createTreeWalker(document, NodeFilter.SHOW_TEXT)
    while (letras.nextNode()) {
      const pai = letras.currentNode.parentElement
      if (!pai.closest(fora) && pai.checkVisibility()) nos.add(letras.currentNode)
    }
    return nos
  }
  const observador = new MutationObserver(() => {
    const nos = visiveis()
    for (const no of antigos.keys()) if (!nos.has(no)) antigos.delete(no)
    const novos = [...nos].filter(no => antigos.get(no) !== no.data)
    const visto = novos.map(no => no.data).join(' ').replace(/\\s+/g, ' ').match(limite)
    if (!visto) return
    observador.disconnect()
    window[avisar](visto[0])
  })
  for (const no of visiveis()) antigos.set(no, no.data)
  observador.observe(document, {subtree: true, childList: true, characterData: true, attributes: true})
}"""


def vigiar(pagina, limite, fora):
    vistos = []
    pagina.expose_binding(AVISAR, lambda _, aviso: vistos.append(aviso))
    pedido = [fora, limite.pattern.replace(r"\w", r"\p{L}\p{N}_"), AVISAR]
    pagina.add_init_script(f"({VIGIAR})({json.dumps(pedido)})")
    pagina.evaluate(VIGIAR, pedido)
    return vistos
