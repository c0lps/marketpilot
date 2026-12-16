// AST migration to instance-safe controls. Default is preview; --apply writes.
const fs=require('node:fs'),path=require('node:path'),ts=require('../frontend/node_modules/typescript');
const apply=process.argv.includes('--apply'),only=process.argv.find(a=>a.startsWith('--file='))?.slice(7);
function files(dir){return fs.readdirSync(dir,{withFileTypes:true}).flatMap(e=>e.isDirectory()?files(path.join(dir,e.name)):[path.join(dir,e.name)])}
const results=[];
for(const file of files('frontend/src').filter(p=>p.endsWith('.tsx')&&!p.endsWith('FormFields.tsx')&&(!only||p===only))){
 const source=fs.readFileSync(file,'utf8'),ast=ts.createSourceFile(file,source,ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX),edits=[],used=new Set();
 function visit(node){
  if(ts.isJsxOpeningElement(node)||ts.isJsxSelfClosingElement(node)||ts.isJsxClosingElement(node)){
   const tag=node.tagName.getText(ast),replacement={input:'FormInput',select:'FormSelect',textarea:'FormTextarea'}[tag];
   if(replacement){used.add(replacement);edits.push({start:node.tagName.getStart(ast),end:node.tagName.end,text:replacement})}
  }
  ts.forEachChild(node,visit);
 }
 visit(ast);if(!edits.length)continue;
 const from='./'+path.relative(path.dirname(file),'frontend/src/lib/FormFields').replaceAll(path.sep,'/');
 edits.push({start:0,end:0,text:`import {${[...used].join(',')}} from '${from}';\n`});
 let updated=source;for(const edit of edits.sort((a,b)=>b.start-a.start))updated=updated.slice(0,edit.start)+edit.text+updated.slice(edit.end);
 results.push({file,tags:edits.length-1,controls:[...used]});if(apply)fs.writeFileSync(file,updated);
}
console.log(JSON.stringify({mode:apply?'apply':'preview',files:results},null,2));
