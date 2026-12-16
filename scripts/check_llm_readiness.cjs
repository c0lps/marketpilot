const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),ts=require('../frontend/node_modules/typescript');
const output={};vm.runInNewContext(ts.transpileModule(fs.readFileSync('frontend/src/lib/llmReadiness.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,{exports:output});
const {modelReadiness}=output,ready={configured:true,paused:false,needs_review:false,daily_limit:'2.000000',remaining:'1.000000'};
assert.equal(modelReadiness(ready).allowed,true);
for(const [data,error,reason] of [[null,'','loading'],[ready,'network failure','unavailable'],[{configured:false},'','unset'],[{...ready,paused:true},'','paused'],[{...ready,needs_review:true},'','review'],[{...ready,remaining:'0'},'','exhausted'],[{...ready,remaining:null},'','unknown'],[{configured:true},'','unknown']]){
 const result=modelReadiness(data,error);assert.equal(result.allowed,false);assert.equal(result.reason,reason);
}
for(const remaining of ['',true,{},[],NaN,Infinity,'Infinity'])assert.equal(modelReadiness({...ready,remaining}).allowed,false);
console.log('PASS: loading, stale-on-error, unset, paused, review, exhausted and unknown amounts block new analysis; positive known local state permits only backend-checked submission');
