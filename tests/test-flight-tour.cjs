/* Offline real-flight queue/geometry fixtures; no network, keys or service. */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const ROOT=path.resolve(__dirname,'..'),BASE=Date.parse('2026-12-23T12:00:00Z');
const image={projection:'local-web-mercator-nm',variants:{regional:{url:'/api/map/imagery/regional',bounds:{west:-120,east:120,south:-75,north:75}}}};
function fixture(legacy=false){
 let clock=0,frame;const nodes=new Map(),storage=new Map([['skydeck.minimumElevation','5']]);
 class Clock extends Date{constructor(...args){super(...(args.length?args:[BASE+clock]));}static now(){return BASE+clock;}}
 class Element{constructor(){this.children=[];this.style={};this.dataset={};this.attributes={};this._text='';this.className='';this.hidden=false;this.offsetWidth=100;this.scrollTop=0;this.classList={add(){},remove(){},toggle(){}};}set textContent(value){this._text=String(value);this.children=[];}get textContent(){return this._text+this.children.map(n=>n.textContent||'').join(' ');}append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=nodes;this._text='';}setAttribute(k,v){this.attributes[k]=String(v);}addEventListener(type,fn){(this.listeners||(this.listeners={}))[type]=fn;}querySelector(){return new Element();}scrollIntoView(){}}
 const el=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);},window={innerWidth:1824,innerHeight:984,addEventListener(){},matchMedia(){return{matches:false};},SkyDeckLegacyTV:{enabled:legacy}},document={body:new Element(),getElementById:el,createElement:()=>new Element(),createElementNS:()=>new Element(),createTextNode:text=>({textContent:text})};
 const context={window,document,navigator:{getGamepads:()=>[]},location:{href:'http://127.0.0.1:8765/sky-deck-demo.html?view=aircraft'},localStorage:{getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value)},Date:Clock,performance:{now:()=>clock},requestAnimationFrame:fn=>frame=fn,Image:class{set src(value){if(this.onload)this.onload();}},URL,AbortController,setTimeout:()=>1,clearTimeout(){},setInterval(){},fetch:async url=>{if(url.startsWith('/api/'))throw Error('offline API');return{ok:true,json:async()=>JSON.parse(fs.readFileSync(path.join(ROOT,url),'utf8'))};},console};
 vm.createContext(context);for(const file of ['flight-cinema.js','ambient.js'])vm.runInContext(fs.readFileSync(path.join(ROOT,'assets',file),'utf8'),context);
 const api=window.skyDeckTest;
 return{window,context,el,api,input:api.input,now:()=>BASE+clock,step(ms){clock+=ms;frame(clock);},update(rows,order=rows.map(r=>r.id)){window.SkyDeck.updateData({generatedAt:new Date(BASE+clock).toISOString(),aircraft:rows,map:{imagery:image,traffic:{ids:order,tourIds:order,maxAgeSeconds:30,rangeNm:25}},sourceStatus:{aircraft:{status:'current'}}});},mode(index){api.input('start');while(api.getState().menuIndex!==index)api.input('down');api.input('b');}};
}
function plane(id,now,extra={}){return{id,hex:id,source:'adsb.fi',callsign:'TST'+id,icaoType:'A320',seenSeconds:1,observedAt:new Date(now-1000).toISOString(),elevation:15,azimuth:135,altitudeFt:12000,trackDeg:90,rasterEastNm:6,rasterNorthNm:4,distanceMi:8,trafficEligible:true,...extra};}
function fresh(h,ids,extras={}){return ids.map(id=>plane(id,h.now(),extras[id]||{}));}
function state(h){return h.api.getState();}
function ids(h){return Array.from(state(h).map.tourIds);}
function selected(h){return state(h).map.selectedId;}
function walk(node){return[node,...(node.children||[]).flatMap(walk)];}
async function ready(legacy=false){const h=fixture(legacy);await new Promise(setImmediate);return h;}
const A='aa0001',B='aa0002',C='aa0003',D='aa0004',E='aa0005';

test('shuffled fifteen-second polls keep the current turn and queued order',async()=>{
 const h=await ready();h.update(fresh(h,[A,B,C]));assert.equal(selected(h),'flight-'+A);h.step(15000);h.update(fresh(h,[C,A,B]),[C,A,B]);assert.equal(selected(h),'flight-'+A);assert.equal(state(h).map.turnElapsedMs,15000);assert.deepEqual(ids(h),[A,B,C].map(id=>'flight-'+id));h.step(3001);assert.equal(selected(h),'flight-'+B);assert.equal(state(h).map.turnElapsedMs,0);assert.deepEqual(ids(h),[B,C,A].map(id=>'flight-'+id));
});
test('new arrivals join after already-waiting flights and cannot starve a returning flight',async()=>{
 const h=await ready();h.update(fresh(h,[A,B,C]));h.step(15000);h.update(fresh(h,[B,A,C]));h.step(3001);assert.equal(selected(h),'flight-'+B);
 h.update(fresh(h,[D,A,B,C]));assert.deepEqual(ids(h),[B,C,A,D].map(id=>'flight-'+id));h.step(15000);h.update(fresh(h,[C,D,A,B]));h.step(3001);assert.equal(selected(h),'flight-'+C);
 h.update(fresh(h,[E,D,C,B,A]));assert.deepEqual(ids(h),[C,A,D,B,E].map(id=>'flight-'+id));h.step(15000);h.update(fresh(h,[E,A,C,D,B]));h.step(3001);assert.equal(selected(h),'flight-'+A,'waiting A precedes newer D/E');
});
test('departed or ineligible selected flight continues at its next queued survivor',async()=>{
 const h=await ready();h.update(fresh(h,[A,B,C,D]));h.input('next');assert.equal(selected(h),'flight-'+B);h.step(6000);h.update(fresh(h,[D,A,C]));assert.equal(selected(h),'flight-'+C);assert.equal(state(h).map.turnElapsedMs,0);assert.deepEqual(ids(h),[C,D,A].map(id=>'flight-'+id));h.update(fresh(h,[A,D,C],{[C]:{elevation:4}}));assert.equal(selected(h),'flight-'+D);
});
test('per-frame position expiry skips the expired head and a quiet sky never invents flights',async()=>{
 const h=await ready();h.update(fresh(h,[A,B,C],{[A]:{seenSeconds:20}}));h.step(11000);assert.equal(selected(h),'flight-'+B);assert.deepEqual(ids(h),[B,C].map(id=>'flight-'+id));h.step(19001);assert.equal(state(h).story.id,'quiet-sky');assert.deepEqual(ids(h),[]);const toast=h.el('toast').textContent;h.step(20000);assert.equal(h.el('toast').textContent,toast);
});
test('controller previous/next and pause retain a fair turn under polling',async()=>{
 const h=await ready();h.update(fresh(h,[A,B,C]));h.input('next');assert.equal(selected(h),'flight-'+B);h.input('previous');assert.equal(selected(h),'flight-'+A);h.input('pause');const elapsed=state(h).map.turnElapsedMs;
 for(let i=0;i<100;i++){h.step(100);if(i%25===0)h.update(fresh(h,[C,B,A]));}assert.equal(selected(h),'flight-'+A);assert.equal(state(h).map.turnElapsedMs,elapsed);h.input('pause');h.update(fresh(h,[B,A,C]));h.step(18001);assert.equal(selected(h),'flight-'+B);
});
function matched(h,id,extra={}){const a=plane(id,h.now(),extra),proof={verified:true,quality:'current-flight-match',matchedAt:new Date(h.now()-1000).toISOString(),fetchedAt:new Date(h.now()-1000).toISOString(),expiresAt:new Date(h.now()+300000).toISOString()};a.route={...proof,flightId:'trip-'+id+'@'+BASE,flightNumber:'TST'+id,origin:'JFK',destination:'BOS',originCity:'New York',destinationCity:'Boston',departureAt:new Date(BASE-1800000).toISOString(),arrivalAt:new Date(BASE+3600000).toISOString(),departureTimeKind:'runwayTime',arrivalTimeKind:'revisedTime'};return a;}
test('matching route refreshes preserve all18-second phases within a54-second turn',async()=>{
 const h=await ready();h.update([matched(h,A),matched(h,B)]);for(const [step,view] of [[15000,'spotter'],[15000,'journey'],[15000,'connections']]){h.step(step);h.update([matched(h,B),matched(h,A)],[B,A]);assert.equal(selected(h),'flight-'+A);assert.equal(state(h).map.view,view);}assert.equal(state(h).map.turnElapsedMs,45000);h.step(9001);assert.equal(selected(h),'flight-'+B);assert.equal(state(h).map.turnElapsedMs,0);
});
test('Auto includes and fairly cycles every regional eligible flight despite shuffled polls',async()=>{
 const h=await ready(),all=Array.from({length:8},(_,i)=>'bb000'+i);h.update(fresh(h,all));h.mode(0);let slots=0;const count=state(h).storyCount;for(let i=0;i<count;i++){if(state(h).story.record)slots++;h.input('right');}assert.equal(slots,8,'regional Auto has no three-aircraft cap');
 const visited=[];for(let i=0;i<120&&visited.length<8;i++){h.step(15000);const order=i%2?all.slice().reverse():all.slice(2).concat(all.slice(0,2));h.update(fresh(h,order),order);const a=state(h).story.record;if(a&&visited.at(-1)!==a.id)visited.push(a.id);}assert.deepEqual(visited,all);
});
test('overview contains raw raster bounds and all fresh projected aircraft before legacy clamp',async()=>{
 const h=await ready(true);let options;h.window.SkyDeckMapCamera={update(value){options=value;return{status:'active'};},cancel(){},setPaused(){}};
 const rows=fresh(h,[A,B,C,D,E],{[A]:{rasterEastNm:6,rasterNorthNm:4,trackDeg:450},[B]:{trackDeg:null,headingDeg:180},[E]:{seenSeconds:31}});h.update(rows);const overview=options.overview;assert.equal(overview.imageUrl,'/api/map/imagery/regional');assert.ok(overview.imageRect.x<0);assert.ok(overview.imageRect.width>options.width);assert.ok(options.coverage.left>=0);assert.equal(overview.flights.length,4);assert.equal(overview.selectedId,selected(h));const a=overview.flights.find(a=>a.id==='flight-'+A);assert.equal(a.trackDeg,90);assert.equal(a.callsign,'TST'+A);assert.ok(Math.abs((a.x-options.home.x)*options.nmPerUnit-6)<1e-8);assert.ok(Math.abs((options.home.y-a.y)*options.nmPerUnit-4)<1e-8);assert.equal(overview.flights.find(a=>a.id==='flight-'+B).trackDeg,null,'reported heading is not relabeled ground track');
});
test('map footer presents two truthful values and a room-relative horizon direction',async()=>{
 const h=await ready(),a=matched(h,A);h.update([a]);const timing=walk(h.el('flightRoute')).find(n=>n.className==='flight-timing');assert.ok(timing&&!timing.hidden);assert.deepEqual(walk(timing).filter(n=>n.className==='fc-value').map(n=>n.textContent),['30m','1h']);assert.match(timing.textContent,/Time in air.*est\..*Arrival in/);assert.match(h.el('storyTitle').textContent,/Behind right.*15°/);
 const scheduled=matched(h,A);scheduled.route.departureTimeKind='scheduledTime';scheduled.route.arrivalTimeKind='scheduledTime';h.update([scheduled]);const schedule=walk(h.el('flightRoute')).find(n=>n.className==='flight-timing');assert.match(schedule.textContent,/Time in air.*Not reported.*Arrival in.*sched\./);assert.doesNotMatch(schedule.textContent,/30m/);scheduled.route.expiresAt=new Date(h.now()).toISOString();h.update([scheduled]);assert.equal(h.el('flightRoute').hidden,true);
});
test('sample contamination is excluded from the real queue and paid focus',async()=>{
 const h=await ready();h.update(fresh(h,[A,B]));const sample=plane('demo-one',h.now(),{isDemo:true,source:'Design sample'});h.update([plane(A,h.now()),sample]);assert.deepEqual(ids(h),[]);assert.equal(state(h).map.visibleCount,0);assert.equal(h.api.dashboardURL(),'/api/dashboard?flightView=none');h.update(fresh(h,[B,A]));assert.deepEqual(ids(h),[B,A].map(id=>'flight-'+id));assert.match(h.api.dashboardURL(),/focus=aa0002/);
});
