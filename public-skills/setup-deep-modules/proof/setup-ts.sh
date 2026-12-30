#!/usr/bin/env bash
set -euo pipefail
mkdir "$1"
cd "$1"
git init -q -b main
git config user.name demo && git config user.email demo@example.com
mkdir -p src/catalog/tests src/pricing src/notify src/mailer src/checkout .github/workflows

cat > package.json <<'X'
{
  "name": "bookshop",
  "private": true,
  "type": "module",
  "scripts": {
    "typecheck": "tsc",
    "test": "node --test 'src/**/*.test.ts'",
    "check": "npm run typecheck && npm test"
  }
}
X
cat > tsconfig.json <<'X'
{
  "compilerOptions": {
    "target": "es2023",
    "module": "nodenext",
    "strict": true,
    "noEmit": true,
    "allowImportingTsExtensions": true,
    "types": ["node"]
  },
  "include": ["src"]
}
X
cat > .github/workflows/ci.yml <<'X'
on: push
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: npm ci
      - run: npm run check
X
echo node_modules > .gitignore
cat > AGENTS.md <<'X'
# Bookshop

- Money is an integer number of cents.
- `npm run check` must pass before you commit.
X
cat > src/catalog/shelf.ts <<'X'
export type Book = { id: number; title: string; cents: number };

const books: Book[] = [
  { id: 1, title: "Dune", cents: 1200 },
  { id: 2, title: "Emma", cents: 900 },
];

export const lookup = (id: number): Book | undefined => books.find((book) => book.id === id);
export const countBooks = (): number => books.length;
X
cat > src/catalog/index.ts <<'X'
import { countBooks, lookup, type Book } from "./shelf.ts";

export type { Book };
export { countBooks };

export function findBook(id: number): Book {
  const book = lookup(id);
  if (!book) throw new Error(`No book ${id}`);
  return book;
}
X
cat > src/catalog/tests/catalog.test.ts <<'X'
import assert from "node:assert/strict";
import { test } from "node:test";
import { findBook } from "../index.ts";
import { lookup } from "../shelf.ts";

test("finds a book", () => {
  assert.equal(findBook(1).title, "Dune");
  assert.equal(lookup(99), undefined);
});
X
cat > src/pricing/discount.ts <<'X'
import { round } from "./index.ts";

export const discounted = (cents: number, copies: number): number => (copies >= 10 ? round(cents * 0.9) : cents);
X
cat > src/pricing/index.ts <<'X'
import { discounted } from "./discount.ts";

export const round = (cents: number): number => Math.round(cents);
export const priceOf = (cents: number, copies: number): number => discounted(cents, copies) * copies;
X
cat > src/notify/index.ts <<'X'
const sent: string[] = [];

export function notify(to: string, text: string): string {
  if (!to.includes("@")) throw new Error(`Not an address: ${to}`);
  const message = `${to}: ${text.trim()}`;
  sent.push(message);
  return message;
}
X
cat > src/mailer/index.ts <<'X'
import { notify } from "../notify/index.ts";

export const sendMail = (to: string, text: string): string => notify(to, text);
X
cat > src/checkout/index.ts <<'X'
import { lookup } from "../catalog/shelf.ts";
import { sendMail } from "../mailer/index.ts";
import { priceOf } from "../pricing/index.ts";

export function buy(id: number, copies: number, email: string): string {
  const book = lookup(id);
  if (!book) throw new Error(`No book ${id}`);
  return sendMail(email, `${copies} x ${book.title} = ${priceOf(book.cents, copies)}`);
}
X
cat > src/checkout/checkout.test.ts <<'X'
import assert from "node:assert/strict";
import { test } from "node:test";
import { buy } from "./index.ts";

test("charges ten copies with the discount", () => {
  assert.equal(buy(1, 10, "ada@example.com"), "ada@example.com: 10 x Dune = 10800");
});
X
cat > src/main.ts <<'X'
import { buy } from "./checkout/index.ts";

console.log(buy(2, 1, "ada@example.com"));
X
npm install --save-dev typescript @types/node
npm run check
mkdir .githooks
cat > .githooks/pre-commit <<'X'
#!/bin/sh
if git diff --cached --name-only | grep -q '\.ts$'; then npm run -s typecheck; fi
X
chmod +x .githooks/pre-commit
git config core.hooksPath .githooks
git add -A
git commit -qm "Small bookshop"
