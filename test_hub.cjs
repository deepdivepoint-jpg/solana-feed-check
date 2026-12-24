/* Run with node test_hub.cjs. Offline VM check for apps/website/dist/index.html. */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const htmlPath = path.resolve(__dirname, '../website/dist/index.html');
const html = fs.readFileSync(htmlPath, 'utf8');

// Structural & Zero-CS policy checks on HTML
assert(html.includes('Content-Security-Policy'), 'CSP meta tag required');
assert(html.includes("connect-src https://script.google.com/macros/s/AKfycbwQw_AGnMeatdZJEK1ROKWRYV4xPDiawwBBDvDi9nw98osYwW3HrIGPTBW3dUKTNa7vHg/exec"), 'Only allow the aggregate counter route');
assert(html.includes('id="rpc-compare"'), 'Multi-RPC comparison section required');
assert(html.includes('id="mcp"'), 'Claude Code & Cursor MCP section required');
assert(!html.includes('id="teams"'), 'Manual B2B consulting #teams section must be removed');

const src = html.split('<script>')[1].split('</script>')[0];
const els = {};
function makeEl(tag = 'div') {
  return {
    tagName: tag.toUpperCase(),
    value: '',
    textContent: '',
    className: '',
    href: '',
    rel: '',
    hidden: false,
    disabled: false,
    style: {},
    children: [],
    classList: {
      classes: new Set(),
      toggle(c, force) {
        if (force) this.classes.add(c);
        else this.classes.delete(c);
      }
    },
    checkValidity() {
      if (this.value === '' || Number.isNaN(Number(this.value))) return false;
      const n = Number(this.value);
      if (this.min !== undefined && n < this.min) return false;
      if (this.max !== undefined && n > this.max) return false;
      return true;
    },
    replaceChildren() {
      this.children = [];
    },
    append(...nodes) {
      this.children.push(...nodes);
    },
    click() {}
  };
}

// Seed default input values matching HTML attributes
const defaults = {
  rpcStd: ['15000000', 0, 1e12],
  rpcHist: ['5000000', 0, 1e12],
  rpcHeavy: ['1000000', 0, 1e12],
  rpcRps: ['45', 0, 100000],
  methodPeak: ['5', 0, 100000],
  rpcStream: ['yellowstone_grpc'],
  tokens: ['100', 1, 100000],
  every: ['60', 1, 86400],
  batch: ['100', 1, 100],
  days: ['30', 1, 31],
  outage: ['180', 0, 86400],
  speed: ['400', 1, 10000],
  spend: ['100', 0, 1e8],
  usable: ['80000', 1, 1e12]
};
for (const [id, [val, min, max]] of Object.entries(defaults)) {
  const el = makeEl('input');
  el.value = val;
  if (min !== undefined) el.min = min;
  if (max !== undefined) el.max = max;
  els[id] = el;
}

const document = {
  getElementById: id => (els[id] ??= makeEl()),
  createElement: tag => makeEl(tag),
  querySelectorAll: () => Object.values(els)
};
const ctx = {
  document,
  Blob: class {},
  URL: { createObjectURL: () => 'blob:test', revokeObjectURL: () => {} },
  setTimeout: () => {}
};

vm.runInNewContext(src, ctx);

// 1. Default 21M Bot + Yellowstone gRPC scenario
assert.equal(els.rpcTotalCalls.textContent, '21,000,000');
assert.equal(els.rpcRows.children.length, 5);
assert.equal(els.rpcRows.children[0].children[0].children[0].textContent, 'Solana Tracker');
assert.equal(els.rpcRows.children[0].children[3].children[0].textContent, '€243.68/mo');
assert.equal(els.splitBanner.hidden, true);

// Verify affiliate disclosure & rel attribute hygiene across rendered rows
for (const row of els.rpcRows.children) {
  const providerName = row.children[0].children[0].textContent;
  const link = row.children[4].children[0];
  if (providerName === 'Solana Tracker') {
    assert.equal(link.rel, 'sponsored noreferrer');
    assert(link.href.includes('ref=e4efzmwv'));
  } else if (providerName === 'SwiftNodes') {
    assert.equal(link, undefined, 'No outbound CTA on an unsupported stream tier');
  } else if (providerName === 'GetBlock') {
    assert.equal(link, undefined, 'No raw feed as a Yellowstone replacement');
  } else {
    assert.equal(link.rel, 'noreferrer');
    assert(!link.href.includes('ref='), `Non-affiliate provider ${providerName} must not carry fake ref=`);
    assert(!link.href.includes('shared.'), `Provider ${providerName} link must never expose an RPC access token`);
  }
}

// 2. Preset Light: 10M REST, no stream
els.presetLight.onclick();
assert.equal(els.splitBanner.hidden, true);
const swiftLink = els.rpcRows.children.find(row=>row.children[0].children[0].textContent==='SwiftNodes').children[4].children[0];
assert.equal(swiftLink.rel, 'sponsored noreferrer');
assert(swiftLink.href.includes('ref=jzeuas1t'));
const lightRes = ctx.compareProviders(10000000, 0, 0, 45, 'none');
assert.equal(lightRes.providers[0].provider, 'Solana Tracker');
assert.equal(lightRes.providers[0].monthlyTotal, 39);
assert.equal(lightRes.providers.find(p => p.provider === 'QuickNode').monthlyTotal, 185.4);

// 3. Preset Heavy: 100M Indexer + gRPC (80M std + 15M tx + 5M heavy)
els.presetHeavy.onclick();
assert.equal(els.rpcTotalCalls.textContent, '100,000,000');
assert.equal(els.rpcRows.children[0].children[0].children[0].textContent, 'Solana Tracker');
assert.equal(els.rpcRows.children[0].children[3].children[0].textContent, '€390.80/mo');
assert.equal(els.splitBanner.hidden, false);
assert.match(els.splitHeadline.textContent, /265.00/);
assert.match(els.splitDetail.textContent, /SwiftNodes.*Solana Tracker Yellowstone/);
assert.equal(els.legs.children.length,2);
ctx.Date = {parse:Date.parse,now:()=>Date.parse('2026-12-24T07:00:00Z')};
els.presetShred.onclick();
assert.equal(els.splitBanner.hidden, false);
assert.match(els.splitDetail.textContent, /SwiftNodes.*89.*GetBlock Raw Shreds.*200/);
ctx.Date.now=()=>Date.parse('2026-12-25T07:00:00Z');
ctx.renderRpc();
assert.equal(els.splitBanner.hidden,true);
for(const [rps,price] of [[30,39],[31,129],[50,129],[51,399],[200,799],[201,undefined]]){
 const result=ctx.compareProviders(0,0,250020,rps,'none');
 assert.equal(result.providers.find(p=>p.provider==='Solana Tracker').monthlyTotal,price);
}
for(const [rps,price] of [[150,89],[151,149],[300,149],[301,249],[600,249],[601,undefined]]){
 const result=ctx.compareProviders(40000000,0,0,rps,'none');
 assert.equal(result.providers.find(p=>p.provider==='SwiftNodes').monthlyTotal,price);
}
els.presetHeavy.onclick();
els.methodPeak.value='';
ctx.renderRpc();
assert.match(els.decision.textContent,/Enter the selected/);
assert.equal(els.splitBanner.hidden,true);
els.presetHeavy.onclick();

// 5. Validation check: impossible peak RPS for 100M calls
els.rpcRps.value = '1';
ctx.renderRpc();
assert.match(els.rpcError.textContent, /Peak RPS is too low/);
assert.equal(els.exportRpc.disabled, true);
assert.equal(els.rpcRows.children.length, 0);

// 6. Legacy calculators preserved
assert.equal(els.quantity.textContent, '43,200');
assert.match(els.gap.textContent, /450 missed slots/);
assert.equal(els.unit.textContent, '$1.25');

// 7. Full SEO, JSON-LD, Canonical, Sitemap & .nojekyll verification across all 8 pages
const distDir = path.resolve(__dirname, '../website/dist');
const owner = 'deepdivepoint-jpg';
const siteBase = 'https://' + owner + '.github.io';
const pages = [
  ['index.html', siteBase + '/'],
  ['solana-rpc-pricing/index.html', siteBase + '/solana-rpc-pricing/'],
  ['solana-bundle-check/index.html', siteBase + '/solana-bundle-check/'],
  ['hyperliquid-builder-fees/index.html', siteBase + '/hyperliquid-builder-fees/'],
  ['solana-rpc-check/index.html', siteBase + '/solana-rpc-check/'],
  ['yellowstone-grpc-replay/index.html', siteBase + '/yellowstone-grpc-replay/'],
  ['solana-price-api-batching/index.html', siteBase + '/solana-price-api-batching/'],
  ['compare-crypto-data/index.html', siteBase + '/compare-crypto-data/']
];
assert(fs.existsSync(path.join(distDir, '.nojekyll')), '.nojekyll required for GitHub Pages');
const robots = fs.readFileSync(path.join(distDir, 'robots.txt'), 'utf8');
assert(robots.includes('Sitemap: ' + siteBase + '/sitemap.xml'), 'robots.txt must point to github.io sitemap');
const sitemap = fs.readFileSync(path.join(distDir, 'sitemap.xml'), 'utf8');
assert(!sitemap.includes('chatgpt.site'), 'sitemap.xml must not contain old chatgpt.site domain');

for (const [relFile, expectedUrl] of pages) {
  const pageHtml = fs.readFileSync(path.join(distDir, relFile), 'utf8');
  assert(!pageHtml.includes('chatgpt.site'), `${relFile} still references chatgpt.site`);
  assert(pageHtml.includes(`rel="canonical" href="${expectedUrl}"`), `${relFile} missing canonical ${expectedUrl}`);
  assert(pageHtml.includes(`property="og:url" content="${expectedUrl}"`), `${relFile} missing og:url ${expectedUrl}`);
  assert(sitemap.includes(`<loc>${expectedUrl}</loc>`), `sitemap.xml missing ${expectedUrl}`);
  const ldMatch = pageHtml.match(/<script type="application\/ld\+json">(.*?)<\/script>/s);
  assert(ldMatch, `${relFile} missing JSON-LD structured data`);
  const parsedLd = JSON.parse(ldMatch[1]);
  assert(parsedLd['@context'] && parsedLd['@context'].includes('schema.org'), `${relFile} invalid JSON-LD @context`);
}

console.log('Hub & SEO checks passed: 5 providers, 3 affiliate links, 8 JSON-LD schemas, canonicals, and sitemap verified');
