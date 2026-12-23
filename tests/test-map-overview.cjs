const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('assets/map-overview.js','utf8');let passed=0;
function check(name,fn){fn();passed++;console.log('PASS '+name);}
function fixture(){
 let writes=0,now=100000;const images=[];
 class Element{
  constructor(tag){this.tagName=tag;this.childNodes=[];this.attributes={};this.style={};this.parentNode=null;this.hidden=false;}
  appendChild(n){this.childNodes.push(n);n.parentNode=this;return n;}
  removeChild(n){this.childNodes.splice(this.childNodes.indexOf(n),1);n.parentNode=null;}
  get lastChild(){return this.childNodes.at(-1);}
  setAttribute(k,v){writes++;this.attributes[k]=String(v);}
  setAttributeNS(ns,k,v){this.setAttribute(k,v);}
  getAttribute(k){return this.attributes[k];}
 }
 const document={createElement:t=>new Element(t),createElementNS:(ns,t)=>new Element(t)},window={Image:class{constructor(){images.push(this);}}};
 vm.runInNewContext(source,{window,document,Date:{now:()=>now},isFinite});
 const host=new Element('div'),base={host,width:1824,height:984,home:{x:912,y:492},focus:{x:1200,y:300},zoom:5.32,active:true,nmPerUnit:64/984,footprint:[{x:1100,y:200},{x:1400,y:200},{x:1400,y:400},{x:1100,y:400}],overview:{imageUrl:'/api/map/imagery/regional?v=abc',imageRect:{x:-100,y:-300,width:2400,height:1800},selectedId:'real1',flights:[{id:'real1',x:1200,y:300,trackDeg:72},{id:'real2',x:650,y:600,trackDeg:180}]}};
 return{api:window.SkyDeckMapOverview,host,images,base,update:o=>window.SkyDeckMapOverview.update({...base,...o}),load:()=>images.at(-1).onload(),writes:()=>writes,advance:ms=>now+=ms};
}
check('waits for the shared local image and preserves geometry',()=>{
 const f=fixture();assert.equal(f.update().active,false);assert.equal(f.images[0].src,f.base.overview.imageUrl);f.load();const s=f.api.getState();assert.equal(s.active,true);assert.equal(s.northUp,true);assert.equal(s.footprint,'1100.00,200.00 1400.00,200.00 1400.00,400.00 1100.00,400.00');for(const p of [s.home,s.focus]){assert.ok(p.x>=s.region.left&&p.x<=s.region.left+s.region.width);assert.ok(p.y>=0&&p.y<=s.region.height);}assert.ok(Math.abs(s.distanceNm-Math.hypot(288,-192)*64/984)<1e-6);assert.equal(f.host.childNodes[0].childNodes[0].childNodes[5].attributes.transform,'rotate(72 1200 300)');
});
check('identical frames allocate no new images or SVG writes',()=>{
 const f=fixture();f.update();f.load();const count=f.writes();for(let i=0;i<100;i++)f.update();assert.equal(f.images.length,1);assert.equal(f.writes(),count);assert.equal(f.host.childNodes.length,1);
});
check('image failure restores fallback and retries after backoff',()=>{
 const f=fixture(),changes=[];f.update({onActiveChange:v=>changes.push(v)});f.load();f.images[0].onerror();assert.deepEqual(changes,[true,false]);for(let i=0;i<10;i++)f.update();assert.equal(f.images.length,1);f.advance(60001);f.update();assert.equal(f.images.length,2);
});
check('old image callbacks cannot revive a cancelled view',()=>{
 const f=fixture();f.update();const old=f.images[0];f.update({overview:{...f.base.overview,imageUrl:'/api/map/imagery/wide'}});old.onload();assert.equal(f.host.childNodes[0].hidden,true);f.load();assert.equal(f.api.getState().active,true);f.api.destroy();const done=f.images.at(-1);done.onerror();done.onload();assert.equal(f.host.childNodes.length,0);
});
check('invalid URLs, absent focus and overview hide the inset',()=>{
 const f=fixture();f.update();f.load();assert.equal(f.update({active:false}).active,false);assert.equal(f.update({focus:null}).active,false);assert.equal(f.update({overview:{...f.base.overview,imageUrl:'https://remote.example/map'}}).active,false);assert.equal(f.images.length,1);
});
check('hide restores HOME and missing track never invents a north heading',()=>{
 const f=fixture(),changes=[];f.update({onActiveChange:v=>changes.push(v),overview:{...f.base.overview,flights:[{id:'real1',x:1200,y:300,trackDeg:null}]}});f.load();const svg=f.host.childNodes[0].childNodes[0];assert.equal(svg.childNodes[5].attributes.visibility,'hidden');assert.equal(svg.childNodes[6].attributes.visibility,'visible');f.api.hide();assert.deepEqual(changes,[true,false]);
});
check('distant selection expands context while keeping equal north-up scale',()=>{
 const f=fixture();f.update({focus:{x:3000,y:-500}});f.load();const s=f.api.getState(),r=s.region;for(const p of [s.home,s.focus]){assert.ok(p.x>r.left&&p.x<r.left+r.width);assert.ok(p.y>r.top&&p.y<r.top+r.height);}assert.ok(Math.abs(r.width/r.height-1.7)<1e-6);
});
check('ES5 caller-driven rendering needs no independent ticker or map engine',()=>{
 assert.doesNotMatch(source,/\b(?:const|let|class)\s+[A-Za-z_$]|=>|requestAnimationFrame|setInterval|setTimeout|fetch\(|WebGL|innerHTML/);
});
console.log('PASS '+passed+' overview checks; offline DOM only.');
