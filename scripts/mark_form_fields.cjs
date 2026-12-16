// AST-based id/name maintenance for native form controls; never changes handlers.
const fs=require('node:fs'),path=require('node:path'),ts=require('../frontend/node_modules/typescript');
function walk(dir){return fs.readdirSync(dir,{withFileTypes:true}).flatMap(entry=>entry.isDirectory()?walk(path.join(dir,entry.name)):[path.join(dir,entry.name)])}
let changed=0,controls=0;
for(const file of walk('frontend/src').filter(file=>file.endsWith('.tsx'))){const source=fs.readFileSync(file,'utf8'),ast=ts.createSourceFile(file,source,ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX),edits=[];let index=0;
 function visit(node){if((ts.isJsxOpeningElement(node)||ts.isJsxSelfClosingElement(node))&&['input','select','textarea'].includes(node.tagName.getText(ast))){index++;controls++;const names=node.attributes.properties.filter(ts.isJsxAttribute).map(attr=>attr.name.getText(ast)),marker=path.basename(file,'.tsx').toLowerCase()+'-field-'+index;let text='';if(!names.includes('id'))text+=' id="'+marker+'"';if(!names.includes('name'))text+=' name="'+marker+'"';if(text)edits.push({at:node.tagName.end,text})}ts.forEachChild(node,visit)}visit(ast);
 if(edits.length){let output=source;for(const edit of edits.sort((a,b)=>b.at-a.at))output=output.slice(0,edit.at)+edit.text+output.slice(edit.at);fs.writeFileSync(file,output);changed+=edits.length}}
console.log(JSON.stringify({controls,marked:changed}));
