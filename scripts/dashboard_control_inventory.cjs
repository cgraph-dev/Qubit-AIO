// Run from the repository root after installing the dashboard dependencies.
// Source discovery only. No amount of matching here proves an action worked.
const fs = require('node:fs');
const { execFileSync } = require('node:child_process');
const ts = require('../frontend/qubit-web/node_modules/typescript');
const read = file => fs.readFileSync(file, 'utf8');
const json = file => JSON.parse(read(file));
const old = json('docs/e2e/2026-11-21-dashboard-cli-inventory.json');
const audit = json('docs/e2e/2026-11-22-dashboard-cli-audit-results.json');
const samples = audit.dashboard_sampled_controls_96_reconciled_2026_12_10.by_page;
const root = 'frontend/qubit-web/src/';
const tracked = pattern => execFileSync('git', ['ls-files', '-z', '--', pattern],
  {encoding:'utf8'}).split('\0').filter(Boolean);
const routes = new Map(), nav = new Set(), controls = [];
const events = /^on(Click|Submit|Change|Select|ValueChange|CheckedChange|Press|KeyDown|PointerDown|DoubleClick|OpenChange|Action|Toggle)$/;
const tags = new Set('button Button a input textarea select summary form Link NavLink Toggle Checkbox Switch'.split(' '));
const key = (file, tag) => file + '#' + tag;
const byTag = new Map();
for (const file of tracked(root + '*.tsx')) {
  if (/\.(test|spec|stories)\.|\/(__tests__|fixtures)\//.test(file)) continue;
  const source = ts.createSourceFile(file, read(file), ts.ScriptTarget.Latest, true);
  const line = n => source.getLineAndCharacterOfPosition(n.getStart(source)).line + 1;
  const defs = new Map();
  function visit(n) {
    if ((ts.isVariableDeclaration(n) || ts.isFunctionDeclaration(n)) && n.name) {
      const id = n.name.getText(source);
      if (!defs.has(id)) defs.set(id, []);
      defs.get(id).push(line(n));
    }
    if (file === root + 'App.tsx' && ts.isPropertyAssignment(n)) {
      const owner = ts.findAncestor(n, ts.isVariableDeclaration)?.name.getText(source);
      if (["BUILTIN_ROUTES_CORE","builtinRoutes"].includes(owner) && ts.isStringLiteral(n.name) && n.name.text.startsWith('/')) {
        const path = n.name.text;
        if (routes.has(path)) throw Error('Duplicate route ' + path);
        routes.set(path, {owner:n.initializer.getText(source).replace(/\s+/g,' '), line:line(n)});
      }
      if (n.name.getText(source) === 'path' && ts.isStringLiteral(n.initializer))
        nav.add(n.initializer.text);
    }
    if (ts.isJsxSelfClosingElement(n) || ts.isJsxOpeningElement(n)) {
      const tag = n.tagName.getText(source);
      const attrs = Object.fromEntries(n.attributes.properties.filter(ts.isJsxAttribute)
        .map(a => [a.name.getText(source), a.initializer?.getText(source) ?? 'true']));
      const actions = Object.keys(attrs).filter(k => events.test(k));
      if (tags.has(tag) || actions.length || ['button','tab','menuitem'].includes(attrs.role?.slice(1,-1))) {
        const row = {file, tag, line:line(n), attrs, actions, defs};
        controls.push(row);
        const id = key(file, tag);
        if (!byTag.has(id)) byTag.set(id, []);
        byTag.get(id).push(row);
      }
    }
    ts.forEachChild(n, visit);
  }
  visit(source);
}
if (!routes.has('/chat') || !routes.has('/qubit-office') || !nav.size || !controls.length)
  throw Error('Dashboard structure changed. Review the discovery rules.');
const plugins = new Map();
const overlays = [];
for (const m of [...json('frontend/qubit-web/public/plugins/fleet.json'),
  ...tracked(':(glob)frontend/qubit-app/plugins/*/manifest.json').map(json)]) {
  if (m.name === 'qubit-office' || plugins.has(m.name)) continue;
  plugins.set(m.name, m);
  const path = m.tab.override || m.tab.path;
  overlays.push({name:m.name, path, hidden:!!m.tab.hidden, override:!!m.tab.override});
  if (!routes.has(path) || m.tab.override) routes.set(path, {owner:m.name});
  if (!m.tab.hidden && !m.tab.override) nav.add(path);
}
const missing = [...nav].filter(p => !routes.has(p));
const retired = [...new Set([...old.frontend_builtin_routes, ...old.frontend_overlay_manifest_routes]
  .filter(r => !routes.has(r.path)).map(r => r.path))];
const historic = old.static_react_controls.map(({source,tag,attributes}) => {
  const candidates = byTag.get(key(source.replace(/:\d+$/, ''),tag)) || [];
  const keys = Object.keys(attributes).filter(k => events.test(k) ||
    ['href','to','aria-label','id','title','name'].includes(k));
  const trim = x => String(x).trim().replace(/\s+/g, ' ');
  const matches = !keys.length ? [] : candidates.filter(c =>
    keys.every(k => k in c.attrs && trim(c.attrs[k]) === trim(attributes[k])));
  return {source,tag,match: !keys.length ? 'no identity' : !matches.length ? 'changed or removed' :
    matches.length > 1 ? 'ambiguous' : 'candidate', lines:matches.map(c=>c.line)};
});
const report = {
  scope:'Tracked dashboard JSX and shipped route declarations. Excludes runtime plugins, generated DOM and indirect spread handlers. Local definitions are hints only. Browser evidence is historical.',
  counts:{routes:routes.size, navigation:nav.size, controls:controls.length,
    original:historic.length, candidates:historic.filter(h=>h.match==='candidate').length},
  missing, retired, overlays,
  routes:[...routes].map(([path,r])=>({path,...r,nav:nav.has(path),
    historicalWidths:audit.route_checks.filter(x=>x.requested===path && x.rendered &&
      !x.browser_errors && !x.error_boundary && x.document_status===200).map(x=>x.width),
    historicalSample:samples[path] || null})),
  historic,
  controls:controls.map(({file,line,tag,attrs,actions,defs})=>({
    source:file+':'+line,tag,actions:actions.map(event=>{
      const id = attrs[event].match(/^\{\s*([\w$]+)\s*\}$/)?.[1];
      return {event,handler:id || 'expression',localLines:defs.get(id) || []};
    }),
  })),
};
if (process.argv.includes('--summary')) {
  const counts = {};
  for (const h of historic) counts[h.match] = (counts[h.match] || 0) + 1;
  console.log('# Dashboard source reconciliation');
  console.log('\n' + report.scope);
  console.log('\nRegenerate with `node scripts/dashboard_control_inventory.cjs --summary`. Omit `--summary` for the individual control, handler and historical evidence records.');
  console.log(`\nFound ${routes.size} paths including conditional chat routes, ${nav.size} distinct navigation targets and ${controls.length} JSX control sites. Unresolved navigation targets — ${missing.join(', ') || 'none'}. Old paths absent today — ${retired.join(', ') || 'none'}.`);
  console.log(`\nOf ${historic.length} original rows, ${counts.candidate} have one candidate in the same file with matching tag and selected attributes, ${counts.ambiguous} have several and ${counts['no identity']} lack identifying attributes. The remaining ${counts['changed or removed']} have no match under these rules. None of these categories proves a control was removed or that an action succeeded.`);
  console.log('\n| Path | Owner | Navigation | Overlay declarations | Historical clean widths | Historical sample size |');
  console.log('| --- | --- | --- | --- | --- | --- |');
  for (const r of report.routes) {
    const names = overlays.filter(m => m.path === r.path).map(m => m.name);
    console.log(`| \`${r.path}\` | \`${r.owner}\` | ${r.nav ? 'yes' : '—'} | ${names.join(', ') || '—'} | ${r.historicalWidths.join(', ') || '—'} | ${r.historicalSample?.sampled_controls ?? '—'} |`);
  }
} else {
  console.log(JSON.stringify(report, null, 2));
}
if (missing.length) process.exitCode = 1;
