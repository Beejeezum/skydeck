/* Offline compatibility fixtures: no browser, server, network or private data. */
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert/strict');
const root=path.resolve(__dirname,'..');
const source=fs.readFileSync(path.join(root,'assets/legacy-tv.js'),'utf8');
let checks=0;
function fixture(legacy=true,forced=false){
  const requests=[],timers=new Map(),classes=new Set();let timerId=0;
  class Node{
    constructor(type=1,text=''){this.nodeType=type;this.textContent=text;this.childNodes=[];this.parentNode=null;}
    get firstChild(){return this.childNodes[0]||null;}
    appendChild(node){if(node.nodeType===11){while(node.firstChild)this.appendChild(node.firstChild);return node;}if(node.parentNode)node.parentNode.removeChild(node);this.childNodes.push(node);node.parentNode=this;return node;}
    removeChild(node){const i=this.childNodes.indexOf(node);if(i<0)throw Error('Not a child');this.childNodes.splice(i,1);node.parentNode=null;return node;}
  }
  class Element extends Node{}
  class DocumentFragment extends Node{constructor(){super(11);}}
  class Document extends Node{constructor(){super(9);this.documentElement=new Element();this.documentElement.classList={add:n=>classes.add(n)};}createDocumentFragment(){return new DocumentFragment();}createTextNode(s){return new Node(3,s);}}
  const document=new Document();
  class XHR{
    constructor(){this.headers={};this.abortCount=0;requests.push(this);}
    open(method,url,async){this.method=method;this.url=url;this.async=async;this.opened=true;}
    setRequestHeader(name,value){this.headers[name]=value;}
    send(){this.sent=true;}
    abort(){this.abortCount++;this.aborted=true;if(this.onabort)this.onabort();}
    load(status,text,url){this.status=status;this.responseText=text;this.responseURL=url||this.url;if(this.onload)this.onload();}
  }
  const c={Element,DocumentFragment,Document,document,XMLHttpRequest:XHR,URL,
    location:{href:'http://127.0.0.1:8765/sky-deck-demo.html'+(legacy||forced?'?legacy=1':''),origin:'http://127.0.0.1:8765'},
    CSS:{supports:()=>!legacy},AbortController:legacy?undefined:class{},
    setTimeout(fn,ms){const id=++timerId;timers.set(id,{fn,ms});return id;},clearTimeout(id){timers.delete(id);}};
  c.window=c;vm.createContext(c);
  if(legacy)vm.runInContext('Promise.allSettled=undefined;Promise.prototype.finally=undefined;Array.prototype.flatMap=undefined;',c);
  else Element.prototype.replaceChildren=function nativeReplace(){};
  vm.runInContext('var originalAllSettled=Promise.allSettled,originalFinally=Promise.prototype.finally,originalFlatMap=Array.prototype.flatMap;',c);
  vm.runInContext(source,c,{filename:'legacy-tv.js'});
  return{c,requests,timers,classes,document,Element,DocumentFragment,run:s=>vm.runInContext(s,c),timeout(){const entry=[...timers.values()].find(t=>t.ms===10000);assert.ok(entry);entry.fn();}};
}
async function check(name,fn){await fn();checks++;console.log('PASS '+name);}
async function rejected(p,pattern){await assert.rejects(p,error=>pattern.test(String(error.message)));}
(async()=>{
 await check('modern gate preserves native methods, layout and ambience',async()=>{
   const f=fixture(false);assert.equal(f.c.SkyDeckLegacyTV.enabled,false);assert.equal(f.classes.size,0);assert.equal(f.c.SkyDeckWeatherMood,undefined);assert.equal(f.requests.length,0);
   assert.equal(f.run('Promise.allSettled===originalAllSettled && Promise.prototype.finally===originalFinally && Array.prototype.flatMap===originalFlatMap'),true);
   const first=f.c.SkyDeckLegacyTV;f.run(source);assert.equal(f.c.SkyDeckLegacyTV,first);
 });
 await check('explicit legacy URL enables the same TV path in a modern preview',async()=>{const f=fixture(false,true);assert.equal(f.c.SkyDeckLegacyTV.enabled,true);assert.ok(f.classes.has('legacy-tv'));assert.equal(f.c.SkyDeckWeatherMood.disabledForLegacy,true);});
 await check('legacy feature gate disables optional video/audio before it can load',async()=>{
   const f=fixture();assert.equal(f.c.SkyDeckLegacyTV.enabled,true);assert.ok(f.classes.has('legacy-tv'));assert.equal(f.c.SkyDeckWeatherMood.getMode(),'off');assert.equal(f.c.SkyDeckWeatherMood.cycleMode(),'off');assert.equal(f.c.SkyDeckWeatherMood.disabledForLegacy,true);
   f.c.SkyDeckWeatherMood.update({active:true});assert.equal(f.requests.length,0);
 });
 await check('replaceChildren moves nodes, handles fragments and inserts text safely',async()=>{
   const f=fixture(),parent=new f.Element(),old=new f.Element(),keeper=new f.Element(),fragment=new f.DocumentFragment(),other=new f.Element();
   keeper.handler=()=>42;parent.appendChild(old);parent.appendChild(keeper);fragment.appendChild(other);
   parent.replaceChildren(keeper,'<b>literal</b>',fragment);
   assert.deepEqual(parent.childNodes.map(n=>n.nodeType),[1,3,1]);assert.equal(parent.firstChild,keeper);assert.equal(keeper.handler(),42);assert.equal(parent.childNodes[1].textContent,'<b>literal</b>');assert.equal(old.parentNode,null);assert.equal(other.parentNode,parent);assert.equal(fragment.firstChild,null);
   parent.replaceChildren();assert.equal(parent.firstChild,null);f.document.replaceChildren('document');assert.equal(f.document.firstChild.textContent,'document');
 });
 await check('allSettled preserves iterable order, reasons and empty input',async()=>{
   const f=fixture();const result=await f.run('Promise.allSettled(new Set([Promise.resolve(7),Promise.reject("no"),9]))');
   assert.equal(JSON.stringify(result),JSON.stringify([{status:'fulfilled',value:7},{status:'rejected',reason:'no'},{status:'fulfilled',value:9}]));
   assert.equal((await f.run('Promise.allSettled([])')).length,0);await rejected(f.run('Promise.allSettled(null)'),/iterable/);
 });
 await check('finally awaits cleanup, preserves result/rejection and handles cleanup failure',async()=>{
   const f=fixture();assert.equal(await f.run('Promise.resolve(7).finally(function(){return Promise.resolve(99);})'),7);
   await rejected(f.run('Promise.reject(new Error("original")).finally(function(){return Promise.resolve();})'),/original/);
   await rejected(f.run('Promise.resolve(7).finally(function(){throw new Error("cleanup");})'),/cleanup/);
   assert.equal(await f.run('Promise.resolve(4).finally(null)'),4);
   assert.equal(await f.run('var clean=false;Promise.resolve().finally(function(){return Promise.resolve().then(function(){clean=true;});}).then(function(){return clean;})'),true);
 });
 await check('flatMap handles sparse arrays, array-like receivers and one-level flattening',async()=>{
   const f=fixture();assert.equal(f.run('JSON.stringify([1,,3].flatMap(function(x){return [x,,[x*2]];}))'),'[1,[2],3,[6]]');
   assert.equal(f.run('Array.prototype.flatMap.call({0:2,2:4,length:3},function(x,i,o){return [x*this.m,i,o.length];},{m:3}).join(",")'),'6,0,3,12,2,3');
   assert.throws(()=>f.run('Array.prototype.flatMap.call(null,function(){})'),/receiver/);assert.throws(()=>f.run('[1].flatMap(null)'),/callback/);
   assert.equal(f.run('Object.keys(Array.prototype).includes("flatMap")'),false);
 });
 await check('XHR fetch parses same-origin JSON and preserves dashboard identification header',async()=>{
   const f=fixture(),p=f.c.SkyDeckLegacyTV.fetchJson('/api/dashboard',{'X-Sky-Deck-Client':'tv'}),xhr=f.requests[0];
   assert.equal(xhr.url,'http://127.0.0.1:8765/api/dashboard');assert.equal(xhr.method,'GET');assert.equal(xhr.async,true);assert.equal(xhr.timeout,10000);assert.equal(xhr.headers['X-Sky-Deck-Client'],'tv');assert.equal(xhr.headers.Accept,'application/json');assert.equal(xhr.headers['Cache-Control'],'no-cache');assert.equal(xhr.sent,true);
   xhr.load(200,'{"aircraft":[]}');assert.equal(JSON.stringify(await p),'{"aircraft":[]}');assert.equal(f.timers.size,0);assert.equal(xhr.abortCount,0);
 });
 await check('off-origin, credentials and non-HTTP URLs are refused before requests',async()=>{
   for(const url of ['https://other.example/api','//other.example/api','file:///tmp/private','data:application/json,{}','http://name:secret@127.0.0.1:8765/api']){
     const f=fixture();await rejected(f.c.SkyDeckLegacyTV.fetchJson(url),/Local request/);assert.equal(f.requests.length,0);
   }
 });
 await check('bad status, malformed JSON and off-origin final response are rejected',async()=>{
   for(const [status,text,url]of [[503,'{}'],[200,'not JSON'],[200,'{}','https://other.example/api']]){
     const f=fixture(),p=f.c.SkyDeckLegacyTV.fetchJson('/api/dashboard');f.requests[0].load(status,text,url);await rejected(p,/Invalid or unsuccessful/);assert.equal(f.timers.size,0);
   }
 });
 await check('manual timeout aborts the real request once and ignores a late response',async()=>{
   const f=fixture(),p=f.c.SkyDeckLegacyTV.fetchJson('/api/dashboard'),xhr=f.requests[0],late=xhr.onload;f.timeout();await rejected(p,/timed out/);assert.equal(xhr.abortCount,1);assert.equal(f.timers.size,0);xhr.status=200;xhr.responseText='{}';late();assert.equal(xhr.abortCount,1);
 });
 await check('native timeout, network errors and oversized responses clean up safely',async()=>{
   for(const mode of ['timeout','error','large']){
     const f=fixture(),p=f.c.SkyDeckLegacyTV.fetchJson('/api/dashboard'),xhr=f.requests[0];
     if(mode==='timeout')xhr.ontimeout();else if(mode==='error')xhr.onerror();else xhr.onprogress({loaded:4*1024*1024+1});
     await rejected(p,/timed out|failed|too large/);assert.equal(f.timers.size,0);assert.equal(xhr.abortCount,mode==='error'?0:1);
   }
 });
 const ambient=fs.readFileSync(path.join(root,'assets/ambient.js'),'utf8');
 const fetchFunction=ambient.split('\n').find(line=>line.startsWith('async function fetchJson('));assert.ok(fetchFunction);
 await check('ambient missing-AbortController path uses aborting XHR and required header',async()=>{
   const f=fixture();f.run(fetchFunction+';window.testFetchJson=fetchJson;');const p=f.c.testFetchJson('/api/dashboard',{'X-Sky-Deck-Client':'tv'});assert.equal(f.requests[0].headers['X-Sky-Deck-Client'],'tv');f.requests[0].load(200,'{"sourceStatus":{}}');assert.equal(JSON.stringify(await p),'{"sourceStatus":{}}');
 });
 await check('ambient modern fetch path remains native with signal/cache/credentials',async()=>{
   const f=fixture(false);let call,aborts=0;f.c.AbortController=class{constructor(){this.signal={fixture:true};}abort(){aborts++;}};
   f.c.fetch=async(url,options)=>{call={url,options};return{ok:true,json:async()=>({native:true})};};
   f.c.SkyDeckLegacyTV={fetchJson(){throw Error('Must not use legacy transport');}};f.run(fetchFunction+';window.testFetchJson=fetchJson;');assert.equal((await f.c.testFetchJson('/api/dashboard',{'X-Sky-Deck-Client':'tv'})).native,true);assert.equal(call.options.cache,'no-store');assert.equal(call.options.credentials,'same-origin');assert.equal(call.options.headers['X-Sky-Deck-Client'],'tv');assert.equal(call.options.signal.fixture,true);assert.equal(aborts,0);assert.equal(f.timers.size,0);
 });
 await check('adapter loads before application modules and layout rules stay gated',async()=>{
   const html=fs.readFileSync(path.join(root,'sky-deck-demo.html'),'utf8');const scripts=[...html.matchAll(/<script\b[^>]*src="([^"]+)"[^>]*>/g)].map(m=>m[1]);assert.match(scripts[0],/^assets\/legacy-tv\.js/);assert.ok(scripts.every(s=>fs.existsSync(path.join(root,s.split('?')[0]))));assert.ok(html.indexOf('legacy-tv.css')>html.indexOf('flight-cinema.css'));
   const css=fs.readFileSync(path.join(root,'assets/legacy-tv.css'),'utf8').replace(/\/\*[\s\S]*?\*\//g,'');for(const block of css.matchAll(/([^{}]+)\{/g)){const selector=block[1].trim();if(selector.startsWith('@'))continue;for(const part of selector.split(','))assert.match(part.trim(),/^(?:html)?\.legacy-tv\b/);}
   assert.match(css,/top:0;right:0;bottom:0;left:0/);assert.match(css,/grid-column-gap/);assert.doesNotMatch(css,/--tv-headline|font-size: 10[0-9]px/);assert.match(css,/animation:none!important/);
 });
 console.log('PASS: '+checks+' legacy-TV offline fixture groups. Actual Chromium/Pi rendering is a separate check.');
})().catch(error=>{console.error(error);process.exitCode=1;});
