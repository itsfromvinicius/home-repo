#!/usr/bin/env bash
set -euo pipefail
mkdir "$1"
cd "$1"
git init -q -b main
git config user.name demo && git config user.email demo@example.com
mkdir -p game/inventory game/shop spec
printf 'std = "lua54"\n' > .luacheckrc
printf 'check:\n\tluacheck game spec\n\tbusted\n' > Makefile
printf '# Game\n\n- `make check` must pass before you commit.\n' > AGENTS.md
cat > game/inventory/slots.lua <<'X'
local slots = {}
function slots.free(items, size) return size - #items end
return slots
X
cat > game/inventory/init.lua <<'X'
local slots = require("game.inventory.slots")
local inventory = {}
function inventory.fits(items) return slots.free(items, 10) > 0 end
return inventory
X
cat > game/shop/init.lua <<'X'
local slots = require("game.inventory.slots")
local shop = {}
function shop.can_buy(items) return slots.free(items, 10) > 0 end
return shop
X
cat > spec/shop_spec.lua <<'X'
local shop = require("game.shop")
describe("shop", function()
  it("sells while there is room", function() assert.is_true(shop.can_buy({})) end)
end)
X
git add -A
git commit -qm "Small game"
