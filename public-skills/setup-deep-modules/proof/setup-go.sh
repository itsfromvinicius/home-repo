#!/usr/bin/env bash
set -euo pipefail
mkdir "$1"
cd "$1"
git init -q -b main
git config user.name demo && git config user.email demo@example.com
mkdir -p fleet/registry routes/internal/distance dispatch
go mod init example.com/courier
cat > .golangci.yml <<'X'
version: "2"
linters:
  default: standard
X
cat > Makefile <<'X'
check:
	go test ./...
	golangci-lint run
X
printf '# Courier\n\n- `make check` must pass before you commit.\n' > AGENTS.md
cat > fleet/registry/registry.go <<'X'
// Package registry knows every van.
package registry

// Plates maps a van to its plate.
var Plates = map[int]string{1: "VAN-001"}
X
cat > fleet/fleet.go <<'X'
// Package fleet answers questions about the vans.
package fleet

import "example.com/courier/fleet/registry"

// Plate returns the plate of a van.
func Plate(van int) string { return registry.Plates[van] }
X
cat > routes/internal/distance/distance.go <<'X'
// Package distance measures a route.
package distance

// Between returns the distance between two stops.
func Between(a, b int) int { return max(a, b) - min(a, b) }
X
cat > routes/routes.go <<'X'
// Package routes plans a trip.
package routes

import "example.com/courier/routes/internal/distance"

// Minutes returns how long a trip takes.
func Minutes(from, to int) int { return distance.Between(from, to) * 2 }
X
cat > routes/routes_test.go <<'X'
package routes_test

import (
	"testing"

	"example.com/courier/routes"
	"example.com/courier/routes/internal/distance"
)

func TestMinutes(t *testing.T) {
	if routes.Minutes(3, 8) != distance.Between(3, 8)*2 {
		t.Fatal("wrong trip time")
	}
}
X
cat > dispatch/dispatch.go <<'X'
// Package dispatch sends vans out.
package dispatch

import (
	"fmt"

	"example.com/courier/fleet/registry"
	"example.com/courier/routes"
)

// Send says which van goes and for how long.
func Send(van, from, to int) string {
	return fmt.Sprintf("%s for %d min", registry.Plates[van], routes.Minutes(from, to))
}
X
mkdir .githooks
cat > .githooks/pre-commit <<'X'
#!/bin/sh
test -z "$(gofmt -l .)"
X
chmod +x .githooks/pre-commit
git config core.hooksPath .githooks
make check
git add -A
git commit -qm "Small courier"
