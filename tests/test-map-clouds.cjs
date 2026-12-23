/* Offline SVG/image lifecycle tests. No DOM browser, network or service calls. */
'use strict';
const assert=require('assert'),fs=require('fs'),vm=require('vm'),path=require('path');
const NOW=Date.parse('2026-12-23T04:40:00Z'),iso=n=>new Date(n).toISOString();
let passed=0;
function harness(){
 const images=[];let now=NOW;const doc={createElementNS:(ns,tag)=>new Node(tag)};
 function Node(tag){this.tag=tag;this.attrs={};this.style={};this.children=[];this.ownerDocument=doc;this.parentNode=null;}
 Node.prototype.setAttribute=function(k,v){this.attrs[k]=String(v);};
 Node.prototype.setAttributeNS=function(ns,k,v){this.setAttribute(k,v);};
 Node.prototype.appendChild=function(n){if(n.parentNode)n.parentNode.removeChild(n);this.children.push(n);n.parentNode=this;return n;};
 Node.prototype.removeChild=function(n){this.children.splice(this.children.indexOf(n),1);n.parentNode=null;};
 function Image(){this.naturalWidth=64;this.naturalHeight=64;images.push(this);}
 Image.prototype.removeAttribute=function(k){if(k==='src')this.cancelled=true;};
 const window={document:doc,Image},context={window,Date:{now:()=>now,parse:Date.parse},isFinite};
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../assets/map-clouds.js'),'utf8'),context);
 const api=window.SkyDeckMapClouds,root=new Node('svg'),project=(east,north)=>({x:100+east*10,y:100-north*10});
 function data(n=1,changes={}){const imageId='cloudmask-'+String(n).padStart(24,'0');return Object.assign({status:'current',imageId,url:'/api/map/clouds/image/'+imageId,width:64,height:64,bounds:{west:-2,east:2,south:-1,north:1},observedAt:iso(NOW-300000),fetchedAt:iso(NOW-1000),nominalResolutionKm:2,source:'NOAA GOES-19 ABI',credit:'NOAA / GOES-R',sourceUrl:'https://www.goes-r.gov/products/baseline-cloud-mask.html',nearRealTime:true},changes);}
 function create(value=data(),projection=project){return api.createLayer({data:value,project:projection,svgNode:root,nowMs:now});}
 function loaded(index=images.length-1){assert.equal(typeof images[index].onload,'function');images[index].onload();}
 return {api,root,images,data,create,loaded,setNow:n=>{now=n;},info:()=>api.getSourceInfo(root,now)};
}
function test(name,fn){try{fn();passed++;}catch(e){e.message=name+': '+e.message;throw e;}}
test('exact same flat projection and old-Chrome onload fallback',()=>{
 const h=harness(),group=h.create();assert.equal(group.tag,'g');assert.equal(group.style.display,'none');h.loaded();
 const image=group.children[0];assert.equal(image.attrs.x,'80');assert.equal(image.attrs.y,'90');assert.equal(image.attrs.width,'40');assert.equal(image.attrs.height,'20');
 assert.equal(image.attrs.href,h.data().url);assert.equal(image.attrs['xlink:href'],h.data().url);assert.equal(group.attrs.opacity,'.5');assert.equal(h.info().observedAt,h.data().observedAt);
});
test('deduplicate polls and update projection without another image request',()=>{
 const h=harness(),group=h.create();h.loaded();const front=group.children[0];
 for(let i=0;i<5;i++)assert.strictEqual(h.create(),group);
 h.create(h.data(),(x,y)=>({x:200+x*20,y:200-y*20}));assert.equal(h.images.length,1);assert.strictEqual(group.children[0],front);assert.equal(front.attrs.x,'160');assert.equal(front.attrs.width,'80');
});
test('new source info commits only with decoded new image',()=>{
 const h=harness(),group=h.create();h.loaded();const first=h.info();
 h.create(h.data(2,{observedAt:iso(NOW-60000),credit:'NOAA newer scan'}));assert.equal(h.info().imageId,first.imageId);assert.equal(h.info().observedAt,first.observedAt);assert.equal(h.info().credit,first.credit);assert(h.info().loading);assert.equal(group.children.length,1);
 h.loaded();assert.equal(h.info().imageId,h.data(2).imageId);assert.equal(h.info().credit,'NOAA newer scan');assert.equal(group.children.length,1);
});
test('modern decode promise is awaited and latest timestamp stays old meanwhile',()=>{
 const h=harness();h.create();h.loaded();let done;const old=h.info().observedAt;
 h.create(h.data(2,{observedAt:iso(NOW-60000)}));h.images[1].decode=()=>({then:resolve=>{done=resolve;}});h.loaded();assert.equal(h.info().observedAt,old);done();assert.equal(h.info().observedAt,iso(NOW-60000));
});
test('failure retains last image/time and is visibly marked delayed',()=>{
 const h=harness(),group=h.create();h.loaded();const front=group.children[0],old=h.info();h.create(h.data(2));h.images[1].onerror();
 assert.strictEqual(group.children[0],front);assert.equal(h.info().imageId,old.imageId);assert.equal(h.info().observedAt,old.observedAt);assert.equal(h.info().status,'stale');assert(/delayed/i.test(h.info().label));assert.equal(group.attrs.opacity,'.34');
 h.create(h.data(2));assert.equal(h.images.length,2);h.setNow(NOW+60000);h.create(h.data(2));assert.equal(h.images.length,3);
});
test('latest wins, cancelled callbacks cannot commit',()=>{
 const h=harness();h.create();h.loaded();h.create(h.data(2));const late=h.images[1].onload;h.create(h.data(3));assert(h.images[1].cancelled);late();assert.equal(h.info().imageId,h.data().imageId);h.loaded(2);assert.equal(h.info().imageId,h.data(3).imageId);
});
test('hide after thirty minutes and mark scans stale after fifteen',()=>{
 const h=harness(),group=h.create();h.loaded();h.setNow(NOW+11*60000);assert.equal(h.info().status,'stale');assert(/delayed/.test(h.info().label));h.setNow(NOW+26*60000);assert.equal(h.info().visible,false);assert.equal(group.style.display,'none');
});
test('backend stale state is marked even when observation is recent',()=>{
 const h=harness();h.create(h.data(1,{status:'stale'}));h.loaded();assert.equal(h.info().status,'stale');assert(h.info().stale);assert(/delayed/.test(h.info().label));
});
test('expired pending data does not commit after a delayed decode',()=>{
 const h=harness(),group=h.create();let done;h.images[0].decode=()=>({then:resolve=>{done=resolve;}});h.loaded();h.setNow(NOW+31*60000);h.api.refresh(h.root,NOW+31*60000);done();assert.equal(h.info(),null);assert.equal(group.children.length,0);
});
test('reject off-origin or traversal image paths and inconsistent IDs',()=>{
 for(const url of ['https://evil.example/a.png','//evil.example/a.png','/api/map/clouds/image/../private','/api/map/clouds/image/%2e%2e','/api/map/clouds/image/cloudmask-000000000000000000000001?x=1']){
  const h=harness();h.create(h.data(1,{url}));assert.equal(h.images.length,0);
 }
 const h=harness();h.create(h.data(1,{imageId:'other'}));assert.equal(h.images.length,0);
});
test('reject future, malformed, expired or missing observation metadata',()=>{
 for(const changes of [{observedAt:iso(NOW+1)},{fetchedAt:iso(NOW+1)},{observedAt:'2026-12-23 04:30'},{observedAt:iso(NOW-31*60000)},{fetchedAt:iso(NOW-400000)},{nearRealTime:false},{status:'unavailable'}]){
  const h=harness();h.create(h.data(1,changes));assert.equal(h.images.length,0);
 }
});
test('validate image dimensions, resolution, bounds and official source attribution',()=>{
 for(const changes of [{width:0},{height:9000},{width:64.1},{nominalResolutionKm:1},{projection:'latitude-longitude'},{bounds:{west:1,east:-1,south:-1,north:1}},{bounds:{west:NaN,east:2,south:-1,north:1}},{sourceUrl:'http://www.noaa.gov/x'},{sourceUrl:'https://noaa.gov.evil.example/x'},{sourceUrl:'https://user@www.noaa.gov/x'},{credit:'<script>'},{source:''}]){
  const h=harness();h.create(h.data(1,changes));assert.equal(h.images.length,0);
 }
});
test('invalid projection hides layer rather than registering it incorrectly',()=>{
 const h=harness(),group=h.create(h.data(),()=>({x:NaN,y:0}));h.loaded();assert.equal(group.style.display,'none');assert.equal(h.info().visible,false);
});
test('dimension mismatch preserves previous valid image',()=>{
 const h=harness(),group=h.create();h.loaded();const front=group.children[0];h.create(h.data(2));h.images[1].naturalWidth=32;h.loaded();assert.strictEqual(group.children[0],front);assert.equal(h.info().status,'stale');
});
test('same ID cannot silently move its decoded imagery bounds',()=>{
 const h=harness(),group=h.create();h.loaded();h.create(h.data(1,{bounds:{west:-4,east:4,south:-2,north:2}}));assert.equal(h.images.length,1);assert.equal(group.children[0].attrs.x,'80');assert.equal(h.info().status,'stale');
});
test('destroy cancels pending loads and safely ignores queued callbacks',()=>{
 const h=harness();h.create();const late=h.images[0].onload;h.api.destroy(h.root);assert(h.images[0].cancelled);late();assert.equal(h.info(),null);
});
assert(!/\b(?:let|const)\b|=>|\?\./.test(fs.readFileSync(path.join(__dirname,'../assets/map-clouds.js'),'utf8')),'Cloud module remains ES5 syntax');
console.log('map-clouds: '+passed+' focused checks passed');
