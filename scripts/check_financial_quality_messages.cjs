// Real FinancialReference TSX, isolated source envelopes and no API requests.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const prefix=fs.readFileSync('scripts/check_financial_reference.cjs','utf8').split('// ===================================================== FinancialReference.tsx')[0];
const {load,text,render}=vm.runInNewContext(prefix+'({load,text,render:(C,p)=>{bucket=[];cursor=0;return C(p)}})',{require,console,process});
let envelope;
const Component=load(process.env.FINANCIAL_QUALITY_SOURCE||'frontend/src/components/FinancialReference.tsx',{
 '../lib/api':{useApi:()=>({data:envelope,error:''}),dateTime:v=>v||'—'},'./financialReference.css':{}});
const issue='FY 期间标签与日期锚点归属需核对，保持原值。';
const base=()=>({status:'unavailable',source:'Synthetic financial source',retrieved_at:'2026-10-01T00:00:00Z',data:{ticker:'AAPL',metrics:[],periods:{FY:{rows:[],issues:[]},FQ:{rows:[],issues:[]}},quality:{issues:[{period:'FY',code:'period_label_order',message:issue}]},reason:'合成来源不可用'}});
let passed=0,failed=0;
function test(name,fn){try{fn();passed++;console.log('PASS '+name)}catch(e){failed++;console.error('FAIL '+name+': '+e.message)}}
test('unavailable reference still exposes source-quality diagnostics',()=>{envelope=base();assert.ok(text(render(Component,{symbol:'AAPL'})).includes(issue))});
test('foreign ticker does not leak diagnostic metadata',()=>{envelope=base();envelope.data.ticker='NVDA';const t=text(render(Component,{symbol:'AAPL'}));assert.ok(!t.includes(issue));assert.ok(t.includes('已丢弃该回执'))});
test('clean unavailable source does not invent a quality issue',()=>{envelope=base();envelope.data.quality.issues=[];const t=text(render(Component,{symbol:'AAPL'}));assert.ok(!t.includes(issue));assert.ok(t.includes('合成来源不可用'))});
console.log(JSON.stringify({executed:passed+failed,passed,failed}));if(passed+failed!==3||failed)process.exitCode=1;
