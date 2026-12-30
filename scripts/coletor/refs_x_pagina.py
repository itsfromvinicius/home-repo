CARREGOU = 'article, [data-testid="emptyState"]'

ARTIGOS = r"""
() => {
  const texto = no => !no ? '' : [...no.childNodes].map(c =>
    c.nodeType === 3 ? c.textContent : c.nodeName === 'IMG' ? (c.alt || '') : c.nodeName === 'BR' ? '\n' : c.nodeName === 'BUTTON' ? '' : texto(c)).join('');
  const CORPO = '[data-testid="tweetText"], div[dir="auto"][lang]';
  const NOMES = '[data-testid="User-Name"]';
  const PROPRIO = /^\/\w{1,15}\/status\/(\d{5,20})$/;
  const doNumero = numero => new Date(Number((BigInt(numero) >> 22n) + 1288834974657n)).toISOString();
  const deFora = no => [...no.querySelectorAll('article')].filter(a => !a.parentElement.closest('article'));
  const linkDe = artigo => artigo && [...artigo.querySelectorAll('a[href*="/status/"]')].map(a => a.getAttribute('href')).find(h => PROPRIO.test(h));
  const autorDe = link => link?.split('/')[1].toLowerCase();
  const continuaDe = artigo => {
    const celula = artigo.closest('li');
    const primeiro = celula && deFora(celula)[0];
    return primeiro && primeiro !== artigo && autorDe(linkDe(primeiro)) === autorDe(linkDe(artigo)) ? linkDe(primeiro) : '';
  };
  return deFora(document).map(artigo => {
    const citado = [...artigo.querySelectorAll('div[role="link"], article')].find(d => d.querySelector(NOMES) || d.matches('article') || d.querySelector('article'));
    const meus = seletor => [...artigo.querySelectorAll(seletor)].filter(e => !citado || !citado.contains(e));
    const um = seletor => meus(seletor)[0];
    const corpo = um(CORPO);
    const soltos = meus('div, span, a').filter(e => !corpo || !corpo.contains(e)).map(e => e.textContent.trim());
    const marca = soltos.findIndex(t => /^(Article|Artigo)$/.test(t));
    const link = meus('a[href*="/status/"]').find(a => PROPRIO.test(a.getAttribute('href')));
    const endereco = link ? link.getAttribute('href') : '';
    const hora = link && link.querySelector('time');
    const video = um('[data-testid="videoPlayer"]') || um('[role="group"][aria-label="Video"], [role="group"][aria-label="Vídeo"]') || um('video')?.parentElement;
    const rotulos = seletor => meus(seletor).map(e => e.getAttribute('aria-label'));
    const contagens = rotulos('[role="group"][aria-label]').filter(t => /^[\d.,]+\s*(K|M|B|mil|mi)?\s*(repl|repost|like|bookmark|view|resposta|curtida|salvo|visualiza)/i.test(t));
    const botoes = rotulos('button[aria-label], a[aria-label]').filter(t => /^[\d.,]+\s*(K|M|B|mil|mi)?\s*(repl|repost|like|bookmark|view|resposta|curtida|salvo|visualiza)/i.test(t)).map(t => t.split('. ')[0]);
    return {
      link: endereco,
      continua: continuaDe(artigo),
      data: hora ? hora.getAttribute('datetime') : endereco ? doNumero(endereco.match(PROPRIO)[1]) : '',
      texto: texto(corpo),
      protegido: !!um('[data-testid="icon-lock"]') || meus('[aria-label], svg title').some(e => /^(Protected account|Conta protegida)$/i.test((e.getAttribute('aria-label') || e.textContent).trim())),
      anuncio: soltos.some(t => /^(Ad|Promoted|Anúncio|Promovido)$/.test(t)),
      cortado: !!um('[data-testid="tweet-text-show-more-link"]') || meus('button, a').some(e => /^(Show more|Mostrar mais)$/.test(e.textContent.trim())),
      contexto: (um('[data-testid="socialContext"]') || {}).textContent || soltos.find(t => /^(Pinned|Fixado)$/.test(t) || /^.{1,60} (reposted|repostou)$/.test(t)) || '',
      resposta: soltos.some(t => /^(Replying to|Respondendo a)\s*@/.test(t)),
      fio: soltos.some(t => /^(Show this thread|Mostrar esta sequência|Mostrar este fio)$/.test(t)),
      artigo: marca < 0 ? null : (soltos.slice(marca + 1).find(t => t && !/^(Article|Artigo)$/.test(t)) || ''),
      metricas: [...contagens, ...botoes].join(', '),
      alts: meus('[data-testid="tweetPhoto"] img, a[href*="/photo/"] img').filter(i => !video || !video.contains(i)).map(i => i.alt || ''),
      video: !!video,
      duracao: video?.textContent.match(/\d{1,2}(:\d{2}){1,2}/)?.[0] || '',
      cartao: !!um('[data-testid="card.wrapper"]') || meus('a[href^="http"]').some(e => (!corpo || !corpo.contains(e)) && !!e.querySelector('img')),
      enquete: !!um('[data-testid="cardPoll"]') || soltos.some(t => /^[\d.,]+ (votes?|votos?)$/.test(t)),
      citado: citado ? {
        autor: [...citado.querySelectorAll('span, div, a')].map(e => e.textContent.trim()).find(t => /^@\w{1,15}$/.test(t)) || '',
        texto: texto(citado.querySelector(CORPO)),
      } : null,
    };
  });
}
"""

PAGINA = r"""
() => {
  const resto = document.body.cloneNode(true);
  resto.querySelectorAll('article, script, style, aside, [data-testid="sidebarColumn"], [data-testid="UserDescription"], [data-testid="UserName"], [data-testid="UserProfileHeader_Items"]')
    .forEach(e => e.remove());
  const de = seletor => document.querySelector(seletor);
  const menu = de('[data-testid="SideNav_AccountSwitcher_Button"] [data-testid^="UserAvatar-Container-"]');
  const perfis = new Set([...document.querySelectorAll('nav a[aria-label="Profile"], nav a[aria-label="Perfil"], a[data-testid="AppTabBar_Profile_Link"]')].map(a => a.getAttribute('href')));
  return {
    caixa: !!de('[role="dialog"], [role="alertdialog"], [aria-modal="true"]'),
    fora: resto.textContent,
    conta: perfis.size === 1 ? [...perfis][0] : perfis.size ? 'mais de uma' : (menu ? '/' + menu.getAttribute('data-testid').slice('UserAvatar-Container-'.length) : ''),
    login: !!de('[data-testid="loginButton"], [data-testid="login"], input[autocomplete="username"], input[type="password"], a[href="/login"], a[href^="/i/flow/login"]'),
    captcha: !!de('iframe[src*="arkoselabs"], iframe[src*="captcha"]'),
    aba: de('[role="tab"][aria-selected="true"]')?.innerText.trim() || '',
    vazio: de('[data-testid="emptyState"]')?.textContent || '',
    seguidores: de('a[href$="/verified_followers"], a[href$="/followers"]')?.textContent || '',
    destaques: !!de('[role="tablist"] a[href$="/highlights"], a[role="tab"][href$="/highlights"]'),
  };
}
"""
