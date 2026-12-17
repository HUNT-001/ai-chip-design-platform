// Runs AVA Triage for Jira's own triage code on every report in reports/ and
// writes golden.json.  Run from the repository root:
//   AVA_FORGE_DIR=../ava-triage-forge node tests/fixtures/forge_contract/make_golden.mjs [out.json]
// With no argument it writes golden.json next to this file.
// It reads the Forge clone and changes nothing in it.
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { execFileSync } from 'node:child_process';

const here = dirname(fileURLToPath(import.meta.url));
const forge = process.env.AVA_FORGE_DIR;
if (!forge) { console.error('set AVA_FORGE_DIR to a clone of ava-triage-forge'); process.exit(2); }
const t = await import(pathToFileURL(join(forge, 'src/core/triage.js')).href);
let commit = null;
try { commit = execFileSync('git', ['-C', forge, 'rev-parse', 'HEAD']).toString().trim(); } catch { /* not a git clone */ }

const out = { forge_commit: commit, produced_by: 'ava-triage-forge src/core/triage.js', reports: {} };
for (const name of readdirSync(join(here, 'reports')).sort()) {
  const body = readFileSync(join(here, 'reports', name), 'utf8');
  let entry;
  try {
    const r = t.parseReport(body);
    entry = {
      status: r.status,
      test_key: t.testKey(r),
      findings: t.findings(r, 'contract').map((f) => ({
        sig: f.sig, type: f.type, field: f.field, mnemonic: f.mnemonic,
        occurrences: f.evidence.length, labels: t.labels(f),
      })),
      ci: r.ci ?? null,
    };
  } catch (e) {
    entry = { error: e.message };
  }
  out.reports[name] = entry;
}
const dest = process.argv[2] || join(here, 'golden.json');
writeFileSync(dest, JSON.stringify(out, null, 1) + '\n');
console.log(`wrote ${dest} for ${Object.keys(out.reports).length} reports, forge ${commit}`);
