/* Run with node test_rpc.cjs. No packages or network access. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(__dirname+'/rpc-check.html','utf8');
const src=html.split('<script>')[1].split('</script>')[0];
const els={};
const element=()=>({value:'',replaceChildren(){},append(){},validity:{valid:true}});
const document={documentElement:{outerHTML:html},getElementById:k=>els[k]??=element(),createElement:element,querySelectorAll:()=>[]};
const ctx={document};
vm.runInNewContext(src,ctx);
const title=()=>els.title.textContent;
assert.match(title(),/Ready to diagnose/);
ctx.example(0);
assert.match(title(),/Version mismatch/);
for(const [a,b,t] of [
  ['null','',/unknown/],['{"result":null}','{"result":{"meta":{"err":null}}}',/one read/],
  ['HTTP 429','',/throttled/],['-32001','',/history/],['{"result":{"meta":{"err":"test"}}}','',/Execution failed/],
  ['{"result":{"meta":null}}','',/unknown/],['bad','',/input/],['{"code":{"toString":1}}','',/Unrecognized/],
  ['{"slot":1,"meta":{"err":null}}','{"slot":2,"meta":{"err":null}}',/differ/],
  ['-32015','{"meta":{"err":"test"}}',/execution failed/],
  ['{"error":{"code":-32015,"message":"testsecret"}}','',/Version/]
]){
 els.a.value=a;els.b.value=b;ctx.run();assert.match(title(),t);
 assert(!vm.runInNewContext("report",ctx).includes('testsecret'));
}
for(const [d,r,plan] of [[8333,1,'Free'],[8334,1,'Developer'],[1,31,'Growth'],[1,51,'Business'],[1,101,'Professional'],[1,201,'Above'],[100000,1,'Check'],[400000,10,'Developer · €48.36'],[0,50,'No calls']]){
 els.daily.valueAsNumber=d;els.peak.valueAsNumber=r;ctx.fit();assert(els.plan.textContent.startsWith(plan));
}
console.log('12 diagnosis checks and 9 capacity checks passed');
