import assert from "node:assert/strict";
import { test } from "node:test";
import { S } from "./nucleo.mjs";
import { recado } from "./recados.mjs";

const manual = { alvo: "barra", origem: "manual", versao: "123456789012", comentario: 'Use <b> & "aspas"' };
const revisao = { alvo: "barra", versao: 2, comentario: "Corte <script>" };
const tela = '<p class="recado "><b>Tela manual:</b> “Use &lt;b> &amp; &quot;aspas&quot;”</p>';
const versao = '<p class="recado "><b>Versão 2:</b> “Corte &lt;script>”</p>';
const post = { id: "a", estado: "mudando", versao: 2, comentarios: [manual, revisao] };

test("separa notas da barra dos pedidos atuais e sem versão, na ordem em que chegaram", () => {
  const comentarios = [
    { versao: 1, comentario: "superado" },
    revisao,
    { comentario: "sem versão" },
    manual,
    { versao: 2, comentario: "troque <a> & <b>" },
  ];
  assert.equal(
    recado({ ...post, comentarios, recebido: true }),
    '<p class="recado "><b>Você pediu:</b> “sem versão”, “troque &lt;a> &amp; &lt;b>”. O escritor recebeu. Ele só sai depois do seu novo sim.</p>' +
      versao +
      tela,
  );
});

test("sem pedido local não inventa um pedido a partir das notas", () => {
  assert.equal(
    recado(post),
    '<p class="recado ">Indo para o escritor. Ele só sai depois do seu novo sim.</p>' + tela + versao,
  );
});

test("sem pedido da versão atual recupera só o último local, mesmo com nota posterior", () => {
  const anteriores = ["primeiro", "segundo", "último"].map((comentario) => ({ versao: 1, comentario }));
  assert.equal(
    recado({ ...post, comentarios: [...anteriores, manual], guardado: true }),
    '<p class="recado "><b>Você pediu:</b> “último”. Ainda neste aparelho. Ele só sai depois do seu novo sim.</p>' +
      tela,
  );
});

test("ao trocar o texto mantém as notas depois do alerta, sem recado do escritor", (t) => {
  const anterior = S.trocou;
  t.after(() => {
    S.trocou = anterior;
  });
  S.trocou = { id: post.id };
  assert.equal(
    recado(post),
    '<p class="recado aviso-troca"><b>O texto mudou enquanto você lia.</b> Leia a parte marcada antes de tocar.</p>' +
      tela +
      versao,
  );
});

test("mostra falha do robô e aprovação antes das notas; bloqueio vem depois", (t) => {
  const anterior = S.dados;
  t.after(() => {
    S.dados = anterior;
  });
  S.dados = { caminhos: [] };
  const aprovado = {
    ...post,
    estado: "aprovado",
    robo: { estado: "nao_saiu", frase: "Não publicado" },
    checks: [{ ok: false, bloqueia: true, frase: "Revise a imagem" }],
  };
  assert.equal(
    recado(aprovado),
    '<p class="recado ruim">Não publicado</p><p class="recado "><b>Você já aprovou.</b> Falta marcar.</p>' +
      tela +
      versao +
      '<p class="recado barra">Revise a imagem</p>',
  );
  assert.equal(
    recado({ ...aprovado, tirando: true }),
    '<p class="recado ruim"><b>Ainda não cancelou. O post pode sair.</b> Sem resposta do servidor.</p>' + tela + versao,
  );
});

test("sem notas ou avisos não deixa separadores, e escapa também o rótulo de versão", () => {
  const saiu = { ...post, estado: "postado", comentarios: [] };
  assert.equal(recado(saiu), "");
  assert.equal(
    recado({ ...saiu, comentarios: [{ ...revisao, versao: '<x "&"' }] }),
    '<p class="recado "><b>Versão &lt;x &quot;&amp;&quot;:</b> “Corte &lt;script>”</p>',
  );
});

test("nota só com imagem diz que há imagem, sem aspas de texto vazio", () => {
  const imagem = { ...revisao, comentario: "", so_imagem: true };
  assert.equal(
    recado({ ...post, estado: "postado", comentarios: [imagem, { ...manual, comentario: " ", so_imagem: true }] }),
    '<p class="recado "><b>Versão 2:</b> (só imagem)</p><p class="recado "><b>Tela manual:</b> (só imagem)</p>',
  );
});
