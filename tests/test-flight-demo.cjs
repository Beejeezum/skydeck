'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../assets/flight-demo.js'),'utf8');
const NOW=Date.parse('2026-12-23T05:00:00Z');
function harness(){
 class Clock extends Date{static now(){return NOW;}}
 const window={},context={window,Date:Clock,fetch(){throw Error('network forbidden');},XMLHttpRequest(){throw Error('network forbidden');}};
 vm.runInNewContext(source,context);return window.SkyDeckFlightDemo;
}
function plain(value){return JSON.parse(JSON.stringify(value));}
function freeze(value){if(value&&typeof value==='object'){Object.values(value).forEach(freeze);Object.freeze(value);}return value;}
function close(actual,expected,tolerance=1e-8){assert.ok(Math.abs(actual-expected)<=tolerance,actual+' ≈ '+expected);}
test('three explicitly fictional planes have useful separated home-relative positions',()=>{
 const api=harness(),data=api.build({}, {}, NOW),rows=data.aircraft;
 assert.equal(rows.length,3);assert.equal(new Set(rows.map(a=>a.id)).size,3);assert.equal(data.demo.label,'SIMULATED FLIGHTS');assert.equal(data.demoMode,true);
 assert.ok(rows.every(a=>a.groundDistanceNm>=4&&a.groundDistanceNm<=18&&a.elevation>=10));
 assert.ok(rows.some(a=>a.northNm<0));assert.ok(rows.some(a=>a.northNm>0&&a.eastNm>0));assert.ok(rows.some(a=>a.northNm>0&&a.eastNm<0));
 assert.deepEqual(plain(data.map.spotting.ids),plain(rows.map(a=>a.id)));
});
test('sample identities routes and operators cannot pass real flight match gates',()=>{
 const rows=harness().sample({},NOW);
 for(const row of rows){
  assert.match(row.id,/^demo-/);assert.equal(row.isDemo,true);assert.equal(row.source,'Design sample');assert.equal(row.positionKind,'simulated');assert.equal(row.hex,undefined);assert.equal(row.registration,undefined);
  for(const metadata of [row.route,row.operator]){assert.equal(metadata.isDemo,true);assert.equal(metadata.verified,false);assert.equal(metadata.quality,'design-demo');assert.ok(Date.parse(metadata.expiresAt)>NOW);}
  assert.match(row.route.flightId,/^demo-/);assert.match(row.route.origin,/^[A-Z]{3}$/);assert.match(row.route.destination,/^[A-Z]{3}$/);assert.ok(row.route.originCity&&row.route.destinationCity);
  assert.ok(Date.parse(row.route.departureAt)<NOW);assert.ok(Date.parse(row.route.arrivalAt)>NOW);assert.equal(row.route.departureTimeKind,'scheduledTime');assert.equal(row.seenSeconds,0);assert.equal(Date.parse(row.observedAt),NOW);
 }
 assert.equal(new Set(rows.map(a=>a.route.flightId)).size,3);
});
test('distance bearing elevation and map positions use the same geometry',()=>{
 for(const a of harness().sample({},NOW+12345)){
  const nm=Math.hypot(a.eastNm,a.northNm);close(a.groundDistanceNm,nm);close(a.distanceMi,nm*1.150779448);
  close(a.rasterEastNm,a.eastNm);close(a.rasterNorthNm,a.northNm);close(a.azimuth,(Math.atan2(a.eastNm,a.northNm)*180/Math.PI+360)%360);
  close(a.elevation,Math.atan2(a.altitudeFt*.3048,nm*1852)*180/Math.PI);close(a.speedKnots,a.speedMph/1.150779448);
 }
});
test('analytic motion is deterministic continuous and matches reported track and speed',()=>{
 const api=harness(),rows=api.sample({},NOW+20000),later=api.sample({},NOW+20010);
 assert.deepEqual(plain(api.sample({},NOW+20000)),plain(rows));
 rows.forEach((a,i)=>{
  const east=(later[i].eastNm-a.eastNm)/.01,north=(later[i].northNm-a.northNm)/.01;
  close(Math.hypot(east,north)*3600*1.150779448,a.speedMph,.001);
  const angle=(Math.atan2(east,north)*180/Math.PI+360)%360;
  assert.ok(Math.abs((angle-a.trackDeg+540)%360-180)<.01);assert.ok(Math.hypot(later[i].eastNm-a.eastNm,later[i].northNm-a.northNm)<.001);
 });
});
test('bounded paths remain useful through a full hour without heading discontinuities',()=>{
 const api=harness();
 for(let seconds=0;seconds<=3600;seconds+=30)for(const a of api.sample({},NOW+seconds*1000)){
  assert.ok(a.groundDistanceNm>=4-1e-10&&a.groundDistanceNm<=18+1e-10);assert.ok(a.elevation>=10&&a.elevation<=90);assert.ok(a.trackDeg>=0&&a.trackDeg<360);
 }
});
test('build preserves live dashboard map and profiles without mutating them',()=>{
 const api=harness(),base=freeze({generatedAt:'before',aircraft:[{id:'abc123'}],weather:{temperature:80},map:{imagery:{url:'/api/map/imagery'},spotting:{ids:['abc123']}},sourceStatus:{aircraft:{status:'current'}}});
 const profiles=freeze({A320:{image:'assets/type.jpg',facts:[{text:'Sourced fact',sourceUrl:'https://example.test/official'}],hex:'abcdef',registration:'REAL'}});
 const before=JSON.stringify(base),beforeProfiles=JSON.stringify(profiles),data=api.build(base,profiles,NOW);
 assert.equal(JSON.stringify(base),before);assert.equal(JSON.stringify(profiles),beforeProfiles);assert.notEqual(data,base);assert.notEqual(data.map,base.map);assert.equal(data.map.imagery,base.map.imagery);assert.equal(data.weather,base.weather);
 assert.equal(data.aircraft[0].image,'assets/type.jpg');assert.equal(data.aircraft[0].hex,undefined);assert.notEqual(data.aircraft[0].facts,profiles.A320.facts);assert.notEqual(data.aircraft[0].facts[0],profiles.A320.facts[0]);
});
test('default two-argument API uses local clock without requiring network or a live feed',()=>{
 const api=harness(),a=api.build(),b=api.build({},{});
 assert.deepEqual(plain(a),plain(b));assert.equal(a.generatedAt,new Date(NOW).toISOString());assert.equal(api.seedMs,NOW);
});
test('legacy Chromium receives plain compatible syntax and no runtime dependency',()=>{
 assert.doesNotMatch(source,/\b(?:const|let|class|async|await)\b|=>|\.\.\.|\?\.|AbortController|requestAnimationFrame|\bfetch\s*\(/);
 assert.equal(typeof harness().build,'function');
});
