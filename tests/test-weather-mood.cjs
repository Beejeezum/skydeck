'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert'),crypto=require('crypto');
const root=path.resolve(__dirname,'..');
const source=fs.readFileSync(path.join(root,'assets/weather-mood.js'),'utf8');
const manifest=JSON.parse(fs.readFileSync(path.join(root,'assets/weather-moods.json'),'utf8'));
function harness(options={}) {
  const nodes=[],requests=[],timers=new Map(),events={},windowEvents={};let timerId=0;
  class Element {
    constructor(tag){this.tagName=tag;this.children=[];this.events={};this.attributes={};this.hidden=false;this.paused=true;this.playCalls=0;this.pauseCalls=0;this.classList={values:new Set(),add(x){this.values.add(x);},remove(x){this.values.delete(x);},contains(x){return this.values.has(x);}};nodes.push(this);}
    appendChild(x){this.children.push(x);return x;}
    setAttribute(k,v){this.attributes[k]=v;}
    removeAttribute(k){delete this.attributes[k];if(k==='src')this.src='';}
    addEventListener(k,f){this.events[k]=f;}
    dispatch(k){if(this.events[k])this.events[k]();}
    set textContent(x){this.text=x;this.children=[];}
    play(){this.playCalls++;this.paused=false;return options.playErrors&&options.playErrors.length?Promise.reject(options.playErrors.shift()):Promise.resolve();}
    pause(){this.pauseCalls++;this.paused=true;}
    load(){}
  }
  const body=new Element('body'),head=new Element('head'),deck=new Element('main');deck.id='deck';body.appendChild(deck);
  const motion={matches:!!options.reducedMotion,addEventListener(k,f){this.listener=f;}};
  const document={body,head,currentScript:{src:'http://127.0.0.1:8765/assets/weather-mood.js'},hidden:false,createElement:t=>new Element(t),getElementById:id=>nodes.find(n=>n.id===id)||null,addEventListener(k,f){events[k]=f;}};
  const store=new Map(options.savedMode?[['skydeck.weatherMood.mode.v1',options.savedMode]]:[]);
  const window={location:{href:'http://127.0.0.1:8765/sky-deck-demo.html',origin:'http://127.0.0.1:8765'},matchMedia:()=>motion,localStorage:{getItem(k){if(options.noStorage)throw Error('denied');return store.get(k);},setItem(k,v){if(options.noStorage)throw Error('denied');store.set(k,v);}},fetch(url){requests.push(url);return Promise.resolve({ok:!options.fetchFailed,json:()=>Promise.resolve(options.manifest||manifest)});},setTimeout(f){const id=++timerId;timers.set(id,f);return id;},clearTimeout(id){timers.delete(id);},addEventListener(k,f){windowEvents[k]=f;}};
  vm.runInNewContext(source,{window,document,URL,Promise,console});
  return {api:window.SkyDeckWeatherMood,document,motion,nodes,requests,store,
    get video(){return nodes.find(n=>n.tagName==='video');},get layer(){return document.getElementById('sky-deck-weather-mood');},get credit(){return document.getElementById('sky-deck-weather-mood-credit');},
    visibility(hidden){document.hidden=hidden;events.visibilitychange();},expire(){const callbacks=[...timers.values()];timers.clear();callbacks.forEach(f=>f());},pagehide(){windowEvents.pagehide();}};
}
async function settle(){for(let i=0;i<8;i++)await Promise.resolve();}
async function activate(h,weather={shortForecast:'Sunny'}){h.api.update({active:true,weather});await settle();}
const checks=[];
async function test(name,fn){await fn();checks.push(name);}
(async()=>{
  await test('inactive, off, and reduced motion create no video or network request',async()=>{
    const inactive=harness();inactive.api.update({active:false});assert.strictEqual(inactive.requests.length,0);
    for(const h of [harness({savedMode:'off'}),harness({reducedMotion:true})]){await activate(h);assert.strictEqual(h.requests.length,0);assert.strictEqual(h.video,undefined);}
  });
  await test('muted eight-percent autoplay uses one player and only local URLs',async()=>{
    const h=harness();await activate(h);assert.strictEqual(h.api.getMode(),'soft');assert.strictEqual(h.video.muted,true);assert.strictEqual(h.video.volume,.08);assert.ok(h.video.src.endsWith('beach-waves.mp4'));
    assert.ok(h.requests.every(url=>new URL(url).origin==='http://127.0.0.1:8765'));
    for(let i=0;i<30;i++)h.api.update({active:true,weather:{shortForecast:'Sunny'}});
    assert.strictEqual(h.video.playCalls,1);assert.strictEqual(h.requests.length,1);h.video.dispatch('playing');assert.ok(h.document.body.classList.contains('weather-mood-playing'));assert.strictEqual(h.credit.hidden,false);
  });
  await test('gesture enables soft audio; muted mode and inactive scene stop sound',async()=>{
    const h=harness();await activate(h);h.video.dispatch('playing');h.api.onGesture();assert.strictEqual(h.video.muted,false);assert.strictEqual(h.video.volume,.08);
    h.api.update({active:true,weather:{shortForecast:'Sunny'}});assert.strictEqual(h.video.muted,false);h.api.setMode('muted');assert.strictEqual(h.video.muted,true);
    h.api.setMode('soft');h.api.update({active:false});assert.strictEqual(h.video.paused,true);assert.strictEqual(h.video.muted,true);assert.strictEqual(h.layer.hidden,true);assert.ok(!h.document.body.classList.contains('weather-mood-playing'));
  });
  await test('off releases source; mode cycle and denied local storage remain usable',async()=>{
    const h=harness({noStorage:true});await activate(h);h.api.setMode('off');assert.strictEqual(h.video.src,'');assert.strictEqual(h.api.getMode(),'off');assert.strictEqual(h.api.cycleMode(),'soft');assert.strictEqual(h.api.cycleMode(),'muted');assert.strictEqual(h.api.cycleMode(),'off');assert.strictEqual(h.api.setMode('loud'),'off');
  });
  await test('rain, clouds, gusts, and night choose complementary reference footage',async()=>{
    for(const [weather,file] of [[{shortForecast:'Rain showers'},'rain-chain.mp4'],[{shortForecast:'Mostly Cloudy'},'lake-wind.mp4'],[{shortForecast:'Fog'},'lake-wind.mp4'],[{shortForecast:'Sunny',windSpeed:'10 to 20 mph'},'lake-wind.mp4'],[{shortForecast:'Clear',isDaytime:false},'lake-wind.mp4']]){const h=harness();await activate(h,weather);assert.ok(h.video.src.endsWith(file));}
  });
  await test('visibility and reduced-motion changes stop playback immediately',async()=>{
    const h=harness();await activate(h);h.video.dispatch('playing');h.api.onGesture();h.visibility(true);assert.strictEqual(h.video.paused,true);assert.strictEqual(h.video.muted,true);assert.strictEqual(h.layer.hidden,true);h.visibility(false);assert.strictEqual(h.video.paused,false);h.motion.matches=true;h.motion.listener();assert.strictEqual(h.video.src,'');
  });
  await test('late async completion cannot start after leaving weather',async()=>{
    const h=harness();h.api.update({active:true,weather:{shortForecast:'Sunny'}});h.api.update({active:false});await settle();assert.strictEqual(h.video,undefined);
  });
  await test('decode/load failures keep photo and suppress retries until a gesture',async()=>{
    for(const reason of ['error','timeout']){const h=harness();await activate(h);if(reason==='error')h.video.dispatch('error');else h.expire();assert.strictEqual(h.layer.hidden,true);assert.strictEqual(h.credit.hidden,true);assert.strictEqual(h.video.src,'');const before=h.video.playCalls;await activate(h);assert.strictEqual(h.video.playCalls,before);h.api.onGesture();await settle();assert.ok(h.video.playCalls>before);}
  });
  await test('audible autoplay rejection retries muted and stays muted until next gesture',async()=>{
    const h=harness({playErrors:[{name:'NotAllowedError'}]});h.api.onGesture();await activate(h);assert.strictEqual(h.video.playCalls,2);assert.strictEqual(h.video.muted,true);h.video.dispatch('playing');h.api.update({active:true,weather:{shortForecast:'Sunny'}});assert.strictEqual(h.video.muted,true);h.api.onGesture();assert.strictEqual(h.video.muted,false);
  });
  await test('muted autoplay denial and invalid source metadata quietly leave photo',async()=>{
    const denied=harness({playErrors:[{name:'NotAllowedError'}]});await activate(denied);assert.strictEqual(denied.layer.hidden,true);
    const bad=JSON.parse(JSON.stringify(manifest));bad.moods.fair.file='https://unapproved.example/movie.mp4';const h=harness({manifest:bad});await activate(h);assert.strictEqual(h.video,undefined);const unavailable=harness({fetchFailed:true});await activate(unavailable);assert.strictEqual(unavailable.video,undefined);
  });
  await test('mood changes reuse one player; page exit pauses and releases media',async()=>{
    const h=harness();await activate(h);h.video.dispatch('playing');await activate(h,{shortForecast:'Rain'});assert.ok(h.video.src.endsWith('rain-chain.mp4'));assert.strictEqual(h.nodes.filter(n=>n.tagName==='video').length,1);h.pagehide();assert.strictEqual(h.video.src,'');assert.strictEqual(h.video.paused,true);
  });
  await test('three packaged films match provenance hashes and stay below fifty MiB',async()=>{
    let total=0;for(const mood of Object.values(manifest.moods)){const bytes=fs.readFileSync(path.join(root,'assets',mood.file));total+=bytes.length;assert.strictEqual(bytes.length,mood.bytes);assert.strictEqual(crypto.createHash('sha256').update(bytes).digest('hex'),mood.sha256);assert.strictEqual(mood.hasAudio,true);}assert.ok(total<50*1024*1024);
  });
  const report={passed:checks.length,checks,scope:'Fake DOM state tests and local asset integrity. Not physical television/controller, browser audio, or full auditory playback certification.'};console.log(JSON.stringify(report,null,2));
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
