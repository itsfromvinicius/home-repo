const { existsSync } = require("node:fs");

const MODULE = "^(src/[^/]+)/";
const ENTRY = "^src/[^/]+/index[.][cm]?[jt]sx?$";
const TEST = "[.](test|spec)[.][cm]?[jt]sx?$|/(tests|__tests__)/";
const SOURCE = "^src/";

module.exports = {
  forbidden: [
    {
      name: "entry-only",
      comment: "A module imports another module only through its entry.",
      severity: "error",
      from: { path: MODULE, pathNot: TEST },
      to: { path: MODULE, pathNot: ["^$1/", ENTRY] },
    },
    {
      name: "entry-only-from-outside",
      comment: "Code outside every module imports a module only through its entry.",
      severity: "error",
      from: { pathNot: [MODULE, TEST] },
      to: { path: MODULE, pathNot: ENTRY },
    },
    {
      name: "tests-through-the-entry",
      comment: "A test imports modules through their entry, its own module included. Test fixtures are free.",
      severity: "error",
      from: { path: TEST },
      to: { path: MODULE, pathNot: [ENTRY, TEST] },
    },
    {
      name: "no-cycles",
      comment: "Files that import each other in a circle cannot be understood one at a time.",
      severity: "error",
      from: { path: SOURCE },
      to: { circular: true },
    },
  ],
  options: {
    doNotFollow: { path: "node_modules" },
    tsPreCompilationDeps: true,
    ...(existsSync("tsconfig.json") && { tsConfig: { fileName: "tsconfig.json" } }),
  },
};
