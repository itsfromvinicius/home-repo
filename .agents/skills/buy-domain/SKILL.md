---
name: buy-domain
description: Buy a domain with the owner's yes on a button and put the site live on our VPS. Say the name.
disable-model-invocation: true
---

`scripts/comprar.py` quotes Hostinger and Cloudflare, asks the owner, buys at most once with auto-renewal off, sets Cloudflare DNS (proxied) and publishes on this VPS with nginx and HTTPS. Run every script with `python3 -I`, from this folder.

A purchase spends the owner's money and has no refund: buy only the name he asked for, only through his yes on the question's button. Test against the fake providers in the tests, never with a real purchase. Keys and card numbers never appear in chat, logs or arguments.

## Buy

1. **Ask.** `scripts/comprar.py <domain> [--pasta DIR]` checks everything that could need the owner (keys, card, contact, VPS) and sends him the question with the total, the renewal, the provider and the card. Done when it exits 5 and prints the decision code.
2. **Buy.** After he taps buy: `scripts/comprar.py <domain> --decisao Dnn [--pasta DIR]`. It can take half an hour (DNS), so run it detached. Done when it exits 0; then tell him the link.

A domain we already own goes straight to DNS and site with step 1's command, no question, and its auto-renewal stays as it is. `--so-preco` only shows prices; `--conferir` only reads both accounts; `--fornecedor hostinger|cloudflare` forces one.

## It stopped

The text after `PAROU <code>` says what happened and whether money moved. Rerunning is safe: one lock per domain blocks a second purchase.

| Exit | Do |
|---|---|
| 2 | Invalid or taken: offer other names (`scripts/cf_domain.py search "<words>"`). |
| 3 | DNS still spreading: rerun the same command later. |
| 4 | The price rose and a new question was sent: wait for it, use its code. |
| 5 | Question sent: wait for his answer. |
| 6 | No clean yes on that decision (not answered, typed, undone, another domain's, or he wrote something along with it): read what he wrote, wait, or run step 1 again. |
| 7 | A step failed: fix the cause printed above it, rerun. |
| 8 | No card or owner details at the provider (ask him to save them in its panel), or no working Cloudflare key (step «Keys»). |
| 9 | A purchase was sent and its result is unknown: never repeat. He checks both accounts and the card charges; only with no order and no charge, delete the lock file the message names. |
| 10 | certbot failed: fix the cause first, Let's Encrypt limits failed tries. |
| 11 | The provider did not answer: if the text says the purchase is uncertain, treat as 9; otherwise rerun. |

## Keys (once)

`scripts/ligar.py` prints a one-use link on the tailnet where the owner pastes both keys; send him that link. In a terminal he is at, `scripts/chaves.py hostinger|cloudflare` does the same. The Cloudflare account also needs, in its dashboard, a default payment method, a default registrant contact and the accepted registration agreement.

## Only the panel sells it

When neither API sells the name but a provider's website does: buy in the owner's logged-in browser, only after his yes to that name and total, with auto-renewal off, and only if the total on screen is within what he approved. Then run step 1's command: the domain is ours, so it goes to DNS and site.

## Other paths

- A domain whose DNS stays elsewhere: `scripts/vps_site.py <domain> [--site-dir DIR]` publishes it here once `@` and `www` reach this VPS.
- A site on an aaPanel server: `scripts/go.py <domain> [--site-dir DIR]`, for a domain already on our Cloudflare account. It never buys.
