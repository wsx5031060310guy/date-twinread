// Reads {"strings": [...], "libs": [...], "paths": [...]} as JSON on stdin and
// writes {"libraries": {name: {version, path} | {reason}}, "results": {name: [{ms} | {error}]}}
// on stdout. The machine time zone comes from the TZ environment variable.
"use strict";

const fs = require("fs");
const path = require("path");

const NOT_INSTALLED =
  "not installed (run date-twinread --install-js, or run from a project that has it)";

function firstLine(message) {
  const text = String(message === undefined || message === null ? "" : message);
  return Array.from(text.split(/\r?\n/)[0]).slice(0, 200).join("");
}

function findVersion(resolved, name) {
  let dir = path.dirname(resolved);
  for (;;) {
    const candidate = path.join(dir, "package.json");
    try {
      const pkg = JSON.parse(fs.readFileSync(candidate, "utf8"));
      if (pkg && pkg.name === name) return String(pkg.version);
    } catch (e) {
      // no package.json here, or unreadable: keep walking up
    }
    const parent = path.dirname(dir);
    if (parent === dir) return null;
    dir = parent;
  }
}

function load(name, paths) {
  let resolved;
  try {
    resolved = require.resolve(name, { paths });
  } catch (e) {
    return { reason: NOT_INSTALLED };
  }
  const version = findVersion(resolved, name);
  if (version === null) return { reason: "package.json not found for " + name };
  try {
    return { version, path: resolved, module: require(resolved) };
  } catch (e) {
    return { reason: "failed to load: " + firstLine(e && e.message) };
  }
}

function makeParser(name, mod) {
  if (name === "Date") {
    return (s) => {
      const t = new Date(s).getTime();
      return Number.isNaN(t) ? { error: "Invalid Date" } : { ms: t };
    };
  }
  if (name === "dayjs") {
    return (s) => {
      const d = mod(s);
      return d.isValid() ? { ms: d.valueOf() } : { error: "Invalid Date" };
    };
  }
  if (name === "luxon") {
    return (s) => {
      const d = mod.DateTime.fromISO(s);
      if (!d.isValid) return { error: firstLine(d.invalidReason + ": " + d.invalidExplanation) };
      return { ms: d.toMillis() };
    };
  }
  if (name === "date-fns") {
    return (s) => {
      const t = mod.parseISO(s).getTime();
      return Number.isNaN(t) ? { error: "Invalid Date" } : { ms: t };
    };
  }
  throw new Error("unknown library " + name);
}

function main(input) {
  const request = JSON.parse(input);
  const libraries = {};
  const results = {};
  for (const name of request.libs) {
    let mod = null;
    if (name === "Date") {
      libraries[name] = { version: "Node " + process.versions.node, path: null };
    } else {
      const loaded = load(name, request.paths);
      if (loaded.reason) {
        libraries[name] = { reason: loaded.reason };
        continue;
      }
      libraries[name] = { version: loaded.version, path: loaded.path };
      mod = loaded.module;
    }
    const parse = makeParser(name, mod);
    results[name] = request.strings.map((s) => {
      try {
        return parse(s);
      } catch (e) {
        return { error: firstLine((e && e.message) || String(e)) || "error" };
      }
    });
  }
  process.stdout.write(JSON.stringify({ libraries, results }));
}

let data = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", (chunk) => {
  data += chunk;
});
process.stdin.on("end", () => main(data));
