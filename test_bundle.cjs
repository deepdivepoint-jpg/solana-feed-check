/* Run with node test_bundle.cjs. Offline VM tests for Track 2 pages (/solana-bundle-check/ & /hyperliquid-builder-fees/). */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');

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
      add(c) { this.classes.add(c); },
      remove(c) { this.classes.delete(c); },
      contains(c) { return this.classes.has(c); }
    },
    replaceChildren() { this.children = []; },
    append(...nodes) { this.children.push(...nodes); },
    click() { if (this.onclick) return this.onclick(); }
  };
}

// ============================================================================
// Part 1: /solana-bundle-check/index.html
// ============================================================================
const bundlePath = path.resolve(__dirname, '../website/dist/solana-bundle-check/index.html');
const bundleHtml = fs.readFileSync(bundlePath, 'utf8');

assert(bundleHtml.includes('Content-Security-Policy'), 'CSP required on solana-bundle-check');
assert(bundleHtml.includes('connect-src https:'), 'HTTPS-only connect-src required');
assert(!bundleHtml.includes('.innerHTML'), 'Must never use innerHTML on untrusted RPC data');
assert(!bundleHtml.includes('shared.'), 'Must never expose raw RPC endpoint tokens');
assert(bundleHtml.includes('ref=jzeuas1t'), 'SwiftNodes referral link required');
assert(bundleHtml.includes('solana-rpc?ref=e4efzmwv'), 'Solana Tracker RPC referral link required');
assert(bundleHtml.includes('data-api?ref=e4efzmwv'), 'Solana Tracker Data API referral link required');
assert(bundleHtml.includes('ref=MTI5MzhlNjQtY2E1MC01MTY0LTkxN2QtMmQ3MzY5NjRmYzc5'), 'GetBlock referral link required');

const bundleSrc = bundleHtml.split('<script>')[1].split('</script>')[0];
const bEls = {};
for (const [id, val] of Object.entries({
  mintInput: '',
  scanDepth: '6',
  customRpc: '',
  payAsset: 'SOL',
  payAmount: '1'
})) {
  const el = makeEl('input');
  el.value = val;
  bEls[id] = el;
}

let mockTimezone = 'UTC';
let mockLanguages = ['en-US'];
let mockFetchImpl = async () => { throw new Error('unexpected fetch'); };
const mockWindow = {};
let offset=0, expirePreview;

const bCtx = {
  document: {
    getElementById: id => (bEls[id] ??= makeEl()),
    createElement: tag => makeEl(tag)
  },
  Intl: {
    DateTimeFormat: () => ({
      resolvedOptions: () => ({ timeZone: mockTimezone })
    })
  },
  navigator: {
    get languages() { return mockLanguages; },
    get language() { return mockLanguages[0] || 'en-US'; }
  },
  window: mockWindow,
  AbortController, clearTimeout,
  setTimeout(fn,ms){if(ms===15000){expirePreview=fn;return 0}return setTimeout(fn,ms)},
  Date: class extends Date {static now(){return Date.now()+offset}},
  URLSearchParams,
  atob: b64 => Buffer.from(b64, 'base64').toString('binary'),
  fetch: (...args) => mockFetchImpl(...args)
};

vm.runInNewContext(bundleSrc, bCtx);

// 1. Initial offline sybil-bundle demo render
assert.equal(bEls.riskBadge.textContent, 'High risk signals');
assert.equal(bEls.kpiAuth.textContent, 'Freeze ON · permanentDelegate');
assert.equal(bEls.kpiTop10.textContent, '54.50%');
assert.equal(bEls.kpiFresh.textContent, '66.7% (4/6)');
assert.equal(bEls.kpiClusters.textContent, '1 funder / 1 slot');
assert.equal(bEls.lpShareText.textContent, '22.00%');
assert.equal(bEls.holderRows.children.length, 6);

// 2. Clean distribution demo switch
bEls.demoClean.onclick();
assert.equal(bEls.riskBadge.textContent, 'Low risk signals');
assert.equal(bEls.kpiAuth.textContent, 'Renounced (spl-token)');
assert.equal(bEls.kpiClusters.textContent, '0 funder / 0 slot');
assert.equal(bEls.lpShareText.textContent, '58.00%');

// 3. Base58 round-trip & validation
function makePubkey(seed) {
  const arr = new Uint8Array(32);
  for (let i = 0; i < 32; i++) arr[i] = (seed * 31 + i + 7) & 255;
  return bCtx.encodeBase58(arr);
}
const sampleMint = makePubkey(1);
const decodedMint = bCtx.decodeBase58(sampleMint);
assert.equal(decodedMint.length, 32);
assert.equal(bCtx.encodeBase58(Uint8Array.from(decodedMint)), sampleMint);
assert.equal(bCtx.decodeBase58('1'.repeat(32)).length, 32);
assert.throws(() => bCtx.decodeBase58('0'.repeat(36)), /Invalid Base58/);

// 4. South Korean (KR) geofencing compliance checks
assert.equal(bCtx.applyGeoGuard({ timeZone: 'Asia/Seoul', languages: ['en-US'] }), true);
assert.equal(bEls.swapPanel.hidden, true);
assert.equal(bEls.krGuardNotice.hidden, false);

assert.equal(bCtx.applyGeoGuard({ timeZone: 'America/New_York', languages: ['ko-KR'] }), true);
assert.equal(bEls.swapPanel.hidden, true);
assert.equal(bEls.krGuardNotice.hidden, false);

assert.equal(bCtx.applyGeoGuard({ timeZone: 'America/New_York', languages: ['en-US'] }), false);
assert.equal(bEls.swapPanel.hidden, false);
assert.equal(bEls.krGuardNotice.hidden, true);

(async () => {
  // 5. Mocked live 3-layer JSON-RPC scan (LP vault separated + shared funder + <=2 slot bundle)
  const lpOwner = makePubkey(2);
  const ammProgram = makePubkey(3);
  const holder1 = makePubkey(4);
  const holder2 = makePubkey(5);
  const holder3 = makePubkey(6);
  const sharedFunder = makePubkey(7);
  const soloFunder = makePubkey(8);
  const ta0 = makePubkey(10);
  const ta1 = makePubkey(11);
  const ta2 = makePubkey(12);
  const ta3 = makePubkey(13);
  const sysProg = '1'.repeat(32);
  const nowSec = Math.floor(Date.now() / 1000);

  mockFetchImpl = async (_url, opts) => {
    const req = JSON.parse(opts.body);
    const { method, params } = req;
    let result = null;
    if (method === 'getAccountInfo') {
      result = {
        value: {
          owner: 'TokenzQdBN' + '2022',
          data: {
            program: 'spl-token-2022',
            parsed: {type:'mint',
              info: {
                decimals: 6,
                supply: '1000000',
                mintAuthority: sharedFunder,
                freezeAuthority: null,
                extensions: [
                  { extension: 'transferFeeConfig', state: { newerTransferFee: { transferFeeBasisPoints: 250 } } }
                ]
              }
            }
          }
        }
      };
    } else if (method === 'getTokenLargestAccounts') {
      result = {
        value: [
          { address: ta0, amount: '400000' },
          { address: ta1, amount: '200000' },
          { address: ta2, amount: '150000' },
          { address: ta3, amount: '100000' }
        ]
      };
    } else if (method === 'getMultipleAccounts' && params[1].encoding === 'jsonParsed') {
      result = {
        value: [
          { data: { parsed: { info: { mint: sampleMint, owner: lpOwner } } } },
          { data: { parsed: { info: { mint: sampleMint, owner: holder1 } } } },
          { data: { parsed: { info: { mint: sampleMint, owner: holder2 } } } },
          { data: { parsed: { info: { mint: sampleMint, owner: holder3 } } } }
        ]
      };
    } else if (method === 'getMultipleAccounts' && params[1].encoding === 'base64') {
      result = {
        value: params[0].map(pk => pk === lpOwner
          ? { owner: ammProgram, executable: false, data: ['AQID', 'base64'] }
          : { owner: sysProg, executable: false, data: ['', 'base64'] }
        )
      };
    } else if (method === 'getSignaturesForAddress') {
      const target = params[0];
      const slot = target === holder1 ? 485000100 : target === holder2 ? 485000101 : 485009999;
      result = [
        { signature: 'sig_' + target.slice(0, 8), slot, blockTime: nowSec - 1800 }
      ];
    } else if (method === 'getTransaction') {
      const sig = params[0];
      const isCluster = sig.includes(holder1.slice(0, 8)) || sig.includes(holder2.slice(0, 8));
      const h = sig.includes(holder1.slice(0, 8)) ? holder1 : sig.includes(holder2.slice(0, 8)) ? holder2 : holder3;
      const funder = isCluster ? sharedFunder : soloFunder;
      result = {
        slot: isCluster ? 485000100 : 485009999,
        meta: { fee: 5000, preBalances: [500000000, 0], postBalances: [400000000 - 5000, 100000000] },
        transaction: { message: { accountKeys: [funder, h] } }
      };
    }
    return { ok: true, status: 200, json: async () => ({ jsonrpc: '2.0', id: 1, result }) };
  };

  bEls.mintInput.value = sampleMint;
  await bCtx.runLiveScan();

  assert.equal(bEls.riskBadge.textContent, 'High risk signals');
  assert.equal(bEls.lpShareText.textContent, '40.00%');
  assert.equal(bEls.kpiTop10.textContent, '45.00%');
  assert.equal(bEls.kpiFresh.textContent, '100.0% (3/3)');
  assert.equal(bEls.kpiClusters.textContent, '1 funder / 1 slot');
  assert.match(bEls.kpiAuth.textContent, /Mint ON/);
  assert.match(bEls.kpiAuth.textContent, /transferFee\(250bps\)/);
  // Ensure rendered cells shorten pubkeys rather than dumping raw 44-char strings
  const firstHolderCell = bEls.holderRows.children[0].children[0].textContent;
  assert(firstHolderCell.includes('…') && firstHolderCell.length <= 12, 'Rendered holder ID must be shortened');

  // Use real mint fields in the account batch and fail closed on incomplete data.
  const normalRpc = mockFetchImpl;
  const fixture = (edit) => async (url, opts) => {
    const body = JSON.parse(opts.body);
    const doc = await (await normalRpc(url, opts)).json();
    edit(body, doc, url);
    return {ok:true, status:200, json:async()=>doc};
  };
  for (const edit of [
    ({method}, doc) => { if (method === 'getTokenLargestAccounts') doc.result.value = []; },
    ({method}, doc) => { if (method === 'getTokenLargestAccounts') doc.result.value.reverse(); },
    ({method}, doc) => { if (method === 'getTokenLargestAccounts') doc.result.value[1].address = ta0; },
    ({method}, doc) => { if (method === 'getMultipleAccounts') doc.result.value.pop(); },
    ({method}, doc) => { if (method === 'getMultipleAccounts') doc.result.value[0].data.parsed.info.mint = ta0; },
    ({method}, doc) => { if (method === 'getMultipleAccounts') delete doc.result.value[0].data.parsed.info.mint; },
    ({method}, doc) => { if (method === 'getTransaction') doc.result = null; },
    ({method}, doc) => { if (method === 'getSignaturesForAddress') doc.result = null; },
    (_req, doc) => { delete doc.result; doc.error = {code:sampleMint, message:sampleMint}; }
  ]) {
    mockFetchImpl = fixture(edit);
    await bCtx.runLiveScan();
    assert(bEls.reportBox.hidden && bEls.viewReport.hidden && !bEls.scanBtn.disabled);
    assert(bEls.scanError.textContent && !bEls.scanError.textContent.includes(sampleMint));
  }
  let historyCalls=0, txCalls=0;
  mockFetchImpl = fixture(({method, params}, doc) => {
    if (method === 'getSignaturesForAddress' && params[0] === holder1) {
      historyCalls++;
      doc.result = [];
    }
    if (method === 'getTransaction' && ++txCalls === 1) doc.result = null;
  });
  await bCtx.runLiveScan();
  assert.equal(historyCalls, 2);
  assert.equal(txCalls, 3);
  assert.equal(bEls.kpiFresh.textContent, '100.0% (2/2)');
  assert.match(bEls.coverage.textContent, /History available for 2\/3 holders/);
  assert.equal(bEls.holderRows.children[0].children[3].textContent, 'Unknown');
  assert(!bEls.signalChips.children.some(c=>c.textContent==='HIGH_FRESH_WALLET_COHORT'));
  mockFetchImpl = fixture(({method}, doc) => {
    if (method === 'getAccountInfo') doc.result.value.data.parsed.info = {supply:'10000000',decimals:6};
    if (method === 'getSignaturesForAddress') doc.result = [];
  });
  await bCtx.runLiveScan();
  assert.equal(bEls.kpiFresh.textContent, 'Unknown');
  assert.equal(bEls.riskBadge.textContent, 'Insufficient history');

  bEls.customRpc.value = 'https://example.invalid/private-marker';
  const urls=[];
  mockFetchImpl = async url => {urls.push(url); return {ok:false,status:403}};
  await bCtx.runLiveScan();
  assert.deepEqual(urls,[bEls.customRpc.value]);
  assert.match(bEls.scanError.textContent,/getAccountInfo.*403/);
  assert(!bEls.scanError.textContent.includes('private-marker'));
  assert(bEls.reportBox.hidden && !bEls.scanBtn.disabled);
  bEls.customRpc.value = '';

  // 6. HTTP 429 rate-limit upsell trigger
  mockFetchImpl = async () => ({ ok: false, status: 429, json: async () => ({}) });
  await bCtx.runLiveScan();
  assert.match(bEls.scanError.textContent, /HTTP 429/);
  assert.equal(bEls.rpcUpsell.classList.contains('hot'), true);

  const publicUrls=new Set();
  mockFetchImpl = fixture((_req, _doc, url) => publicUrls.add(url));
  await bCtx.runLiveScan();
  assert.deepEqual([...publicUrls], ['https://moltnode.ag/solana']);
  assert.equal(bEls.scanError.textContent, '');
  assert(!bEls.reportBox.hidden && !bEls.viewReport.hidden);

  // Quotes must stay read-only even with an injected provider.
  Object.defineProperty(mockWindow,'solana',{get(){throw Error('Unexpected wallet access')}});
  assert(!bundleSrc.includes('signAndSendTransaction'));
  const response = (url, changes={}) => {
    const params = new URL(url).searchParams;
    assert.deepEqual([...params.keys()],['inputMint','outputMint','amount']);
    return {ok:true,json:async()=>({...Object.fromEntries(params),inAmount:params.get('amount'),outAmount:'245000000',feeBps:2,transaction:null,...changes})};
  };
  const quote=async()=>{offset+=3000;await bCtx.previewQuote()};
  mockFetchImpl=async url=>response(url);
  await quote();
  assert.match(bEls.quoteOut.textContent,/245,000,000/);
  assert.equal(bEls.swapBtn.hidden,true);
  assert.equal(bEls.swapBtn.disabled,true);
  expirePreview();
  assert.match(bEls.quoteOut.textContent,/expired/);
  assert.equal(bEls.swapBtn.hidden,true);
  await quote();
  for(const id of ['mintInput','payAsset','payAmount']){
    bEls[id].oninput();
    assert.equal(bEls.quoteOut.textContent,'');
    await quote();
  }
  for(const change of [{transaction:'unexpected'},{outputMint:'other'},{inAmount:'3'},{outAmount:'0'},{errorCode:1},{feeBps:-1}]){
    mockFetchImpl=async url=>response(url,change);
    await quote();assert.match(bEls.quoteOut.textContent,/No valid/);
    assert.equal(bEls.swapBtn.hidden,true);
  }
  let finish,calls=0;
  mockFetchImpl=url=>new Promise(resolve=>{calls++;finish=()=>resolve(response(url))});
  const pending=quote();await quote();assert.equal(calls,1);
  bEls.payAsset.onchange();finish();await pending;assert.equal(bEls.quoteOut.textContent,'');
  mockFetchImpl=async()=>({ok:false,status:429});await quote();assert.match(bEls.quoteOut.textContent,/429/);
  mockTimezone='Asia/Seoul';mockFetchImpl=async()=>{calls++;throw Error()};
  await quote();mockTimezone='UTC';mockLanguages=['en-US','ko-KR'];await quote();
  assert.equal(calls,1);assert.equal(bEls.swapPanel.hidden,true);
  assert.equal(bEls.quoteOut.textContent,'');

  // ============================================================================
  // Part 2: /hyperliquid-builder-fees/index.html
  // ============================================================================
  const hlPath = path.resolve(__dirname, '../website/dist/hyperliquid-builder-fees/index.html');
  const hlHtml = fs.readFileSync(hlPath, 'utf8');
  assert(hlHtml.includes("connect-src https://script.google.com/macros/s/AKfycbwQw_AGnMeatdZJEK1ROKWRYV4xPDiawwBBDvDi9nw98osYwW3HrIGPTBW3dUKTNa7vHg/exec"), 'Allow only the aggregate counter route');
  assert(!hlHtml.includes('.innerHTML'), 'Hyperliquid audit page must not use innerHTML');
  assert(hlHtml.includes('ref=b2df449e-188e-434f-9f4f-9c749f20cf4b'), 'CoinAPI referral link required');
  for (const appName of [
    'Phantom Perps', 'Pump.fun Perps', 'Rabby Perps', 'Axiom Perps',
    'Dreamcash', 'PvP.trade', 'Bullpen', 'Nansen Perps',
    'Fomo Perps', 'Dexari', 'Coinpilot Perps'
  ]) {
    assert(hlHtml.includes(appName), `Missing audited builder row: ${appName}`);
  }

  const hlSrc = hlHtml.split('<script>')[1].split('</script>')[0];
  const hEls = {};
  hEls.hlVol = makeEl('input'); hEls.hlVol.value = '500000';
  hEls.hlRate = makeEl('select'); hEls.hlRate.value = '4.68';
  const hCtx = {
    document: { getElementById: id => (hEls[id] ??= makeEl()) }
  };
  vm.runInNewContext(hlSrc, hCtx);

  assert.equal(hEls.hlMonthly.textContent, '$234.00 / month');
  assert.match(hEls.hlAnnual.textContent, /\$2,808\.00 \/ year/);

  hEls.hlVol.value = '1000000';
  hEls.hlRate.value = '9.12';
  hCtx.calcDrag();
  assert.equal(hEls.hlMonthly.textContent, '$912.00 / month');
  assert.match(hEls.hlAnnual.textContent, /\$10,944\.00 \/ year/);

  hEls.hlRate.value = '0';
  hCtx.calcDrag();
  assert.equal(hEls.hlMonthly.textContent, '$0.00 / month');

  console.log('Track 2 bundle scanner, KR geofence, Jupiter V2 read-only previews, and 11-app Hyperliquid fee audit verified.');
})().catch(err => {
  console.error(err);
  process.exit(1);
});
