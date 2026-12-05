'use strict';
const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const elements=new Map(), requests=[];
const $=id=>{
  if(!elements.has(id)) elements.set(id,{value:'',innerHTML:'',textContent:'',disabled:false,replaceChildren(){this.innerHTML='';},querySelectorAll(){return [];},addEventListener(){}});
  return elements.get(id);
};
let completed=0;
const ctx=vm.createContext({$,URL,JSON,Number,S:{projects:[{slug:'game',name:'Game'}]},
  esc:s=>String(s).replaceAll('<','&lt;'),cmdBox:s=>String(s),wireCopies:()=>{},
  disclosureContext:()=>{},
  beginWork:()=>()=>{completed++;},showJobError:(log,error)=>{log.textContent=error;},
  api:(url,options)=>url.startsWith('/api/vibe')  // (the page's vibe panel asks too: an empty bridge answers itself)
    ? Promise.resolve({running:false,workers:[],known:[]})
    : new Promise((resolve,reject)=>requests.push({url,options,resolve,reject}))});
const source=fs.readFileSync('src/decompnet/app/static/js/pages.js','utf8');
vm.runInContext(source.slice(source.indexOf('let manualMcpRead')),ctx);
// (the page asks the vibe panel too, so a load takes a few more turns than it used to:
// settle rather than count them)
const settle=async()=>{for(let i=0;i<40;i++) await Promise.resolve();};
(async()=>{
  $('mcpProject').value='game';
  const firstLoad=ctx.loadManualMcp();
  requests[0].reject(Error('Projects unavailable'));
  await firstLoad;
  assert.equal(typeof $('mcpRefresh').onclick,'function');
  assert.equal($('mcpCreate').disabled,true);
  requests.length=0;
  const firstRetry=$('mcpRefresh').onclick();
  requests[0].resolve([{slug:'game',title:'Game'}]);
  await settle();
  requests[1].resolve({url:'http://127.0.0.1:6464/mcp',transport:'Streamable HTTP',tools:[],connections:[]});
  await firstRetry;
  requests.length=0;
  const load=ctx.loadManualMcp();
  assert.equal($('mcpCreate').disabled,true);
  requests[0].resolve([{slug:'game',title:'Game'}]);
  await settle();
  requests[1].resolve({url:'http://127.0.0.1:6464/mcp',transport:'Streamable HTTP',tools:[{name:'<unsafe>',description:'<script>',inputSchema:{type:'object'}}],connections:[]});
  await load;
  assert.match($('mcpStatus').innerHTML,/6464/);
  assert.match($('mcpTools').innerHTML,/&lt;unsafe>/);
  const creating=$('mcpCreate').onclick();
  assert.equal(requests[2].options.body.slug,'game');
  requests[2].resolve({url:'http://127.0.0.1:6464/mcp',token:'dn_private',instructions:'Read project_info'});
  await settle();
  assert.match($('mcpConfig').innerHTML,/Bearer dn_private/);
  assert.match($('mcpConfig').innerHTML,/"type": "http"/);
  requests[3].resolve({url:'http://127.0.0.1:6464/mcp',transport:'Streamable HTTP',tools:[],connections:[]});
  await creating;
  assert.equal($('mcpCreate').disabled,false);
  const failure=$('mcpCreate').onclick(); requests.at(-1).reject(Error('Cannot connect')); await failure;
  assert.equal($('mcpLog').textContent,'Cannot connect');
  assert.equal($('mcpCreate').disabled,false); assert.equal(completed,8);
  const reload=ctx.loadManualMcp();
  assert.equal($('mcpCreate').disabled,true);
  requests.at(-1).reject(Error('Projects unavailable'));
  await reload;
  assert.equal($('mcpCreate').disabled,true);
  await $('mcpCreate').onclick();
  assert.equal(requests.length,6);
  const retry=$('mcpRefresh').onclick();
  requests[6].resolve([{slug:'game',title:'Game'}]);
  await settle();
  requests[7].resolve({url:'http://127.0.0.1:6464/mcp',transport:'Streamable HTTP',tools:[],connections:[]});
  await retry;
  assert.equal($('mcpCreate').disabled,false);
})().catch(e=>{console.error(e);process.exitCode=1;});
