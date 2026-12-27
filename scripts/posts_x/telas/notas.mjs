import { S, lembrado, lembrar } from './nucleo.mjs';

const todas = () => S.notas ?? lembrado('notas') ?? {};
export const notasDe = id => todas()[id] ?? [];
export const acharNota = (id, uid) => notasDe(id).find(n => n.uid === uid);
function trocar(id, lista) {
  const { [id]: _, ...outros } = todas();
  const novas = lista.length ? { ...outros, [id]: lista } : outros;
  S.notas = lembrar('notas', novas) ? null : novas;
}
export function tirarNotas(id, notas) {
  const fora = notas.map(n => n.uid);
  trocar(id, notasDe(id).filter(n => !fora.includes(n.uid)));
}
export function devolverNotas(id, notas) {
  tirarNotas(id, notas);
  trocar(id, [...notas, ...notasDe(id)]);
}
export function escreverNota(id, ponto, comentario) {
  const nova = { ...ponto, comentario, uid: crypto.randomUUID() };
  const antes = notasDe(id);
  const lista = acharNota(id, ponto.uid) ? antes.map(n => (n.uid === ponto.uid ? nova : n)) : [...antes, nova];
  trocar(id, lista);
  return nova.uid;
}
