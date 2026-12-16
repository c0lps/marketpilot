const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),ts=require('../frontend/node_modules/typescript');
const target={};
vm.runInNewContext(ts.transpileModule(fs.readFileSync('frontend/src/lib/mtfSync.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,{exports:target});
const small=[{time:0,available_at:300},{time:300,available_at:600},{time:900,available_at:1200}];
const large=[{time:0,available_at:900},{time:900,available_at:1800}];
assert.equal(target.containingBar(large,600).time,0); // Different logical indexes, same clock window.
assert.equal(target.containingBar(small,600),null); // Never bridge a missing candle.
assert.equal(target.containingBar(small,-1),null);
assert.equal(target.containingBar(small,1200),null); // No future candle at the right edge.
assert.equal(target.containingBar(large,900).time,900);
const plain=v=>JSON.parse(JSON.stringify(v));
assert.deepEqual(plain(target.sharedTimeRange(large,{from:300,to:1500})),{from:0,to:900});
assert.deepEqual(plain(target.sharedTimeRange(large,{from:600,to:1200})),{from:300,to:900});
assert.deepEqual(plain(target.sharedTimeRange(large,{from:-300,to:300})),{from:0,to:600});
assert.equal(target.containingBar([{time:0,available_at:900},{time:1000}],1000),null);
assert.equal(target.sharedTimeRange(large,{from:1000,to:1500}),null);
assert.equal(target.sharedTimeRange([], {from:0,to:900}),null);
console.log('PASS: multi-period timestamp alignment, missing-bar clearing, boundaries and shared time windows');
