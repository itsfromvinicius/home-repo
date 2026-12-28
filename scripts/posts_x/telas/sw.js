const VERSAO = "casca-__VERSAO__";
const CASCA = "__ARQUIVOS__";
const IMAGENS = "imagens";
const MAXIMO_DE_IMAGENS = 60;
const { caches, clients, registration } = globalThis;
const raiz = new URL("./", registration.scope).href;

async function montar() {
  const cache = await caches.open(VERSAO);
  const pedidos = Object.entries(CASCA).map(([nome, integrity]) => new Request(nome, { cache: "no-store", integrity }));
  await cache.addAll(pedidos);
}
async function limpar() {
  const nomes = await caches.keys();
  const antigas = nomes.filter((n) => n !== VERSAO && (n === "casca" || n.startsWith("casca-")));
  await Promise.all(antigas.map((n) => caches.delete(n)));
  await clients.claim();
}
async function imagem(pedido) {
  const cache = await caches.open(IMAGENS);
  const guardada = await cache.match(pedido);
  if (guardada) return guardada;
  const resposta = await fetch(pedido).catch(() => new Response(null, { status: 504 }));
  if (resposta.ok) {
    await cache.put(pedido, resposta.clone());
    const chaves = await cache.keys();
    await Promise.all(chaves.slice(0, -MAXIMO_DE_IMAGENS).map((c) => cache.delete(c)));
  }
  return resposta;
}
async function casca(pedido, nome) {
  const cache = await caches.open(VERSAO);
  const chave = nome === "index.html" ? raiz : pedido;
  return (await cache.match(chave, { ignoreSearch: true })) ?? fetch(pedido);
}

globalThis.addEventListener("install", (e) => e.waitUntil(montar()));
globalThis.addEventListener("activate", (e) => e.waitUntil(limpar()));
globalThis.addEventListener("fetch", (e) => {
  const { request } = e;
  if (request.method !== "GET" || !request.url.startsWith(raiz)) return;
  const nome = request.url.slice(raiz.length).split(/[?#]/)[0];
  if (nome.endsWith(".mp4")) return;
  if (nome.startsWith("img/")) e.respondWith(imagem(request));
  else if (!nome || nome === "index.html" || Object.hasOwn(CASCA, nome)) e.respondWith(casca(request, nome));
});
