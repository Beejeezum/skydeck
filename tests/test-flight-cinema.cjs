'use strict';
const assert=require('assert/strict'),fs=require('fs'),path=require('path'),vm=require('vm');
const source=fs.readFileSync(path.join(__dirname,'../assets/flight-cinema.js'),'utf8');
const NOW=Date.UTC(2026,11,22,17),stamp=value=>new Date(value).toISOString();
function record(hex='abc001',origin='JFK',destination='FLL',now=NOW) {
  const proof={verified:true,quality:'current-flight-match',matchedAt:stamp(now-1000),fetchedAt:stamp(now-1000),expiresAt:stamp(now+300000)};
  return {id:hex,hex,source:'adsb.fi',callsign:'EXM'+hex.slice(-3),typeName:'Boeing 737-800',altitudeFt:12000,seenSeconds:1,observedAt:stamp(now-1000),
    operator:{...proof,name:'Example Airline'},route:{...proof,origin,destination,originCity:'Origin '+origin,destinationCity:'Destination '+destination,
      originName:origin+' Airport',destinationName:destination+' Airport',flightId:'EX'+hex+'@'+stamp(now-1800000),flightNumber:'EX'+hex,
      departureAt:stamp(now-1800000),arrivalAt:stamp(now+3600000),departureTimeKind:'runwayTime',arrivalTimeKind:'revisedTime'}};
}
function harness(withRoot=true) {
  let created=0;
  class Element {
    constructor(tag) {this.tagName=tag;this.children=[];this.attributes={};this.dataset={};this.className='';this.hidden=false;this._text='';this.style={setProperty(){}};created++;}
    set textContent(value){this._text=String(value);this.children=[];}
    get textContent(){return this._text+this.children.map(child=>child.textContent).join(' ');}
    set innerHTML(value){throw Error('Provider HTML insertion is forbidden');}
    append(...children){this.children.push(...children);}
    replaceChildren(...children){this.children=children;this._text='';}
    setAttribute(key,value){this.attributes[key]=String(value);if(key==='class')this.className=String(value);}
  }
  const root=new Element('div'),window={};
  const document={getElementById:id=>withRoot&&id==='flightCinema'?root:null,createElement:tag=>new Element(tag),createElementNS:(namespace,tag)=>new Element(tag)};
  vm.runInNewContext(source,{window,document,Intl,Date,console,fetch(){throw Error('Unexpected network request');}});
  function all(cls,inside=root){const results=[];function walk(element){if(element.className.split(' ').includes(cls))results.push(element);element.children.forEach(walk);}walk(inside);return results;}
  return {root,api:window.SkyDeckFlightCinema,all,find:cls=>all(cls)[0],get created(){return created;},
    update(selected,records=[selected],elapsedMs=0,nowMs=NOW,extra={}){return window.SkyDeckFlightCinema.update({selected,records,elapsedMs,nowMs,active:true,paused:false,...extra});}};
}
const tests=[];
function test(name,fn){fn();tests.push(name);}

test('inactive, null, missing mount and stale positions keep the real spotter view',()=>{
  const h=harness(),r=record();
  for(const [selected,extra] of [[r,{active:false}],[null,{}],[{...r,seenSeconds:31},{}],[{...r,observedAt:undefined},{}],[{...r,observedAt:stamp(NOW-31000)},{}]]) {
    const state=h.update(selected,[r,record('abc002')],36000,NOW,extra);assert.equal(state.view,'spotter');assert.equal(state.planeDurationMs,18000);assert.equal(h.root.hidden,true);
  }
  assert.equal(harness(false).update(r).view,'spotter');
});
test('unsupported, legacy, future, malformed and demo records cannot create a journey',()=>{
  const h=harness(),r=record();
  const invalid=[{...r,route:{...r.route,verified:false}},{...r,route:{...r.route,quality:'published-callsign-route'}},
    {...r,route:{...r.route,matchedAt:stamp(NOW+6000)}},{...r,route:{...r.route,fetchedAt:stamp(NOW-301000)}},
    {...r,route:{...r.route,origin:'<script>'}},{...r,isDemo:true},{...r,source:'synthetic demo'},{...r,hex:'not-an-icao'}];
  for(const item of invalid){const state=h.update(item,[item],18000);assert.equal(state.view,'spotter');assert.equal(state.planeDurationMs,18000);assert.equal(h.root.hidden,true);}
});
test('one current trip adds exactly one eighteen-second Journey phase',()=>{
  const h=harness(),r=record();
  for(const [elapsed,expected] of [[0,'spotter'],[17999,'spotter'],[18000,'journey'],[35999,'journey'],[36000,'spotter']]) {
    const state=h.update(r,[r],elapsed);assert.equal(state.view,expected);assert.equal(state.planeDurationMs,36000);
  }
  h.update(r,[r],18000);const section=h.find('fc-journey');assert.match(section.textContent,/JFK/);assert.match(section.textContent,/FLL/);
  assert.match(section.textContent,/Example Airline/);assert.doesNotMatch(section.textContent,/Boeing 737-800|Reported departure|Airport$/);assert.equal(h.all('fc-time',section).length,2);assert.equal(h.root.dataset.view,'journey');
});
test('two distinct fresh matched trips enable all three phases for fifty-four seconds',()=>{
  const h=harness(),a=record(),b=record('abc002','LAX','MIA');
  for(const [elapsed,view] of [[0,'spotter'],[18000,'journey'],[36000,'connections'],[53999,'connections'],[54000,'spotter']]) {
    const state=h.update(a,[a,b],elapsed);assert.equal(state.view,view);assert.equal(state.planeDurationMs,54000);
  }
  h.update(a,[a,b],36000);assert.match(h.find('fc-connections').attributes['aria-label'],/2 matched flights nearby/);
});
test('Connections can use other matched flights when the selected plane has no confirmed trip',()=>{
  const h=harness(),selected={...record('abc003'),route:{verified:false}},a=record(),b=record('abc002');
  const state=h.update(selected,[selected,a,b],18000);assert.equal(state.view,'connections');assert.equal(state.planeDurationMs,36000);
  assert.equal(h.all('fc-flow').filter(node=>node.className.includes('fc-is-selected')).length,0);
});
test('flight IDs deduplicate records; conflicting and absent IDs cannot pad a network',()=>{
  const h=harness(),a=record(),duplicate={...a,id:'abc002',hex:'abc002'},b=record('abc003','LAX','MIA');
  h.update(a,[a,duplicate,b],36000);assert.match(h.find('fc-connections').attributes['aria-label'],/2 matched flights nearby/);
  assert.equal(h.update(a,[a,duplicate],36000).planeDurationMs,36000);
  const conflict={...duplicate,route:{...duplicate.route,destination:'BOS'}};
  assert.equal(h.update(a,[a,conflict,b],36000).planeDurationMs,36000);
  const noId={...b,route:{...b.route,flightId:undefined}};
  assert.equal(h.update(a,[a,noId],36000).planeDurationMs,36000);
});
test('route expiry changes availability immediately between throttled DOM renders',()=>{
  const h=harness(),a=record();a.route.expiresAt=stamp(NOW+100);
  assert.equal(h.update(a,[a],18000).view,'journey');
  const result=h.update(a,[a],18050,NOW+101);assert.equal(result.view,'spotter');assert.equal(result.planeDurationMs,18000);assert.equal(h.root.hidden,true);
  assert.equal(h.find('fc-journey').hidden,true);
});
test('an expired network member disappears immediately while two valid trips remain',()=>{
  const h=harness(),a=record(),b=record('abc002'),c=record('abc003','LAX','MIA');b.route.expiresAt=stamp(NOW+50);
  h.update(a,[a,b,c],36000);assert.match(h.find('fc-connections').attributes['aria-label'],/3 matched flights nearby/);
  const state=h.update(a,[a,b,c],36051,NOW+51);assert.equal(state.view,'connections');assert.match(h.find('fc-connections').attributes['aria-label'],/2 matched flights nearby/);
});
test('time labels distinguish estimates and schedules, and format EST/EDT correctly',()=>{
  const h=harness(),a=record();a.route.departureAt='invalid';h.update(a,[a],18000);
  let copy=h.find('fc-journey').textContent;assert.doesNotMatch(copy,/Reported departure|Aircraft/);assert.match(copy,/Expected arrival/);assert.match(copy,/EST/);assert.doesNotMatch(copy,/\bactual\b/i);
  const summer=Date.UTC(2026,6,1,17),b=record('abc002','JFK','MIA',summer);b.route.departureTimeKind='scheduledTime';b.route.departureAt='invalid';b.route.arrivalTimeKind='scheduledTime';
  h.update(b,[b],18000,summer);copy=h.find('fc-journey').textContent;assert.doesNotMatch(copy,/Scheduled departure/);assert.match(copy,/Scheduled arrival/);assert.match(copy,/EDT/);
});
test('only a current matched operator supplies the airline headline; provider strings remain text',()=>{
  const h=harness(),a=record();a.operator={name:'Unverified airline guess',verified:true,quality:'callsign-prefix'};
  h.update(a,[a],18000);assert.equal(h.all('fc-title',h.find('fc-journey'))[0].textContent,a.route.flightNumber);
  const b=record('abc002');b.operator.name='<img src=x onerror=attack()>';h.update(b,[b],18000);
  assert.match(h.find('fc-journey').textContent,/<img src=x onerror=attack\(\)>/);
  function countTag(element,tag){return Number(element.tagName===tag)+element.children.reduce((sum,child)=>sum+countTag(child,tag),0);}
  assert.equal(countTag(h.root,'img'),0);assert.equal(countTag(h.root,'script'),0);
});
test('a sixty-fps caller does not rebuild DOM; source updates appear within one second',()=>{
  const h=harness(),a=record();h.update(a,[a],18000);const initial=h.created;
  const renamed={...a,operator:{...a.operator,name:'Updated Airline'}};
  for(let i=1;i<60;i++)h.update(renamed,[renamed],18000+i*16,NOW+i*16);
  assert.equal(h.created,initial);assert.doesNotMatch(h.find('fc-journey').textContent,/Updated Airline/);
  h.update(renamed,[renamed],19001,NOW+1001);assert.match(h.find('fc-journey').textContent,/Updated Airline/);
  const other=record('abc002','SEA','BOS');h.update(other,[other],18000,NOW+1002);assert.match(h.find('fc-journey').textContent,/SEA/);
});
test('capped network nodes remain connected and highlight only the selected real pair',()=>{
  const pairs=[['AAA','ZZZ'],['AAB','ZZY'],['AAC','ZZX'],['ZZZ','AAA'],['ZZY','AAB'],['ZZX','AAC']];
  const records=pairs.map(([from,to],index)=>record('abc00'+(index+1),from,to)),h=harness();h.update(records[0],records,36000);
  const section=h.find('fc-connections'),left=h.all('fc-node',h.find('fc-origins')),right=h.all('fc-node',h.find('fc-destinations')),flows=h.all('fc-flow',section);
  assert.ok(left.length<=3&&right.length<=3);assert.ok(flows.length>0);assert.match(section.attributes['aria-label'],/6 matched flights nearby/);assert.match(section.attributes['aria-label'],/Current nearby snapshot/);assert.equal(h.all('fc-node-count',section).length,0);assert.equal(h.all('fc-title',section).length,0);
  for(const node of left)assert.ok(flows.some(flow=>flow.attributes['data-origin']===node.dataset.airport));
  for(const node of right)assert.ok(flows.some(flow=>flow.attributes['data-destination']===node.dataset.airport));
  const highlighted=flows.filter(flow=>flow.className.includes('fc-is-selected'));assert.equal(highlighted.length,1);assert.equal(highlighted[0].attributes['data-origin'],'AAA');assert.equal(highlighted[0].attributes['data-destination'],'ZZZ');assert.equal(flows.at(-1),highlighted[0]);
});
test('pause holds the phase but never preserves an expired route',()=>{
  const h=harness(),a=record(),b=record('abc002');assert.equal(h.update(a,[a,b],18000).view,'journey');
  assert.equal(h.update(a,[a,b],40000,NOW+100,{paused:true}).view,'journey');
  const expired={...a,route:{...a.route,expiresAt:stamp(NOW+50)}};
  assert.notEqual(h.update(expired,[expired],40000,NOW+101,{paused:true}).view,'journey');
});
test('airport connection drawing contains no simulated plane progress or filed track',()=>{
  const h=harness(),a=record();h.update(a,[a],18000);
  const arc=h.find('fc-journey-arc');assert.equal(arc.children.filter(node=>node.tagName==='circle').length,2);
  assert.ok(arc.children.every(node=>['path','circle'].includes(node.tagName)));assert.match(h.find('fc-journey').attributes['aria-label'],/Airport connection/);assert.doesNotMatch(h.find('fc-journey').textContent,/Time airborne|minutes remaining|filed route/i);
});

test('runway and revised departure timing stay approximate and time-based',()=>{
 const h=harness(),a=record();let timing=h.api.timingFor(a,NOW);assert.ok(timing);assert.equal(timing.elapsedMs,1800000);assert.equal(timing.remainingMs,3600000);assert.equal(timing.fraction,1/3);assert.match(timing.summary,/≈30m elapsed.*Est. 1h left/);assert.match(timing.details,/may be estimated/);assert.match(timing.details,/not distance flown/);assert.doesNotMatch(timing.summary,/actual|airborne/i);
 a.route.departureTimeKind='revisedTime';timing=h.api.timingFor(a,NOW);assert.match(timing.summary,/≈30m elapsed/);h.update(a,[a],18000);const progress=h.find('fc-time-progress');assert.ok(progress);assert.equal(+progress.attributes['data-time-progress'],1/3);assert.match(h.find('fc-journey-arc').attributes['aria-label'],/Time estimate, not the aircraft position/);
});
test('scheduled departure never supplies elapsed and scheduled arrival is explicit',()=>{
 const h=harness(),a=record();a.route.departureTimeKind='scheduledTime';a.route.arrivalTimeKind='scheduledTime';const timing=h.api.timingFor(a,NOW);assert.equal(timing.elapsedMs,null);assert.doesNotMatch(timing.summary,/elapsed|airborne/i);assert.equal(timing.label,'Schedule estimate');assert.match(timing.summary,/Scheduled arrival in/);h.update(a,[a],18000);assert.match(h.find('fc-journey').textContent,/Time in air.*Not reported.*Arrival in.*sched\./);
});
test('unusable, past, future, stale or demo timing cannot draw progress',()=>{
 const h=harness(),a=record(),invalid=[{departureAt:undefined},{arrivalAt:'broken'},{departureAt:'2026-12-22T16:30:00'},{arrivalAt:stamp(NOW)},{arrivalAt:stamp(NOW-1)},{departureAt:stamp(NOW+1)},{arrivalAt:stamp(NOW-3600000)},{arrivalAt:stamp(NOW+90000000)},{departureTimeKind:'unknown'},{arrivalTimeKind:'predictedTime'},{flightId:undefined},{isDemo:true},{expiresAt:stamp(NOW)}];
 for(const values of invalid){const r={...a,route:{...a.route,...values}};assert.equal(h.api.timingFor(r,NOW),null);h.update(r,[r],18000);assert.equal(h.all('fc-time-progress',h.find('fc-journey')).length,0);}
 assert.equal(h.api.timingFor({...a,isDemo:true},NOW),null);assert.equal(h.api.timingFor({...a,observedAt:stamp(NOW-30001)},NOW),null);
 const zero={...a,route:{...a.route,departureAt:stamp(NOW)}};assert.equal(h.api.timingFor(zero,NOW).fraction,0);
});
test('selected Connections progress uses only that fresh matched trip timing',()=>{
 const h=harness(),a=record(),b=record('abc002','LAX','MIA');h.update(a,[a,b],36000);assert.equal(h.all('fc-flow-progress').length,1);assert.equal(+h.find('fc-flow-progress').attributes['data-time-progress'],1/3);assert.match(h.find('fc-connection-timing').textContent,/Time in air.*30m.*Arrival in.*1h/);const noTimes={...a,route:{...a.route,arrivalAt:undefined}};h.update(noTimes,[noTimes,b],36000,NOW+1001);assert.equal(h.all('fc-flow-progress').length,0);assert.equal(h.all('fc-connection-timing').length,0);
});


test('each full-screen flight view retains a fresh room-relative arrow and elevation',()=>{
 const h=harness(),a=record(),b=record('abc002','LAX','MIA'),direction='↙ Behind left · 14°';h.update(a,[a,b],0,NOW,{direction});assert.equal(h.find('fc-direction').hidden,true);for(const elapsed of [18000,36000]){h.update(a,[a,b],elapsed,NOW,{direction});assert.equal(h.find('fc-direction').hidden,false);assert.equal(h.find('fc-direction').textContent,direction);}h.update({...a,observedAt:stamp(NOW-31000)},[a,b],36001,NOW,{direction});assert.equal(h.find('fc-direction').hidden,true);assert.equal(h.find('fc-direction').textContent,'');
});


test('demo accessibility names and timing avoid live-match claims and duplicate sample prefixes',()=>{
 const h=harness(),sample=(hex,id)=>{const a=record(hex);delete a.hex;a.id=id;a.source='Design sample';a.isDemo=true;a.elevation=20;a.route={...a.route,isDemo:true,verified:false,quality:'design-demo',flightId:'demo-trip-'+id};a.operator={...a.operator,isDemo:true,verified:false,quality:'design-demo'};return a;},a=sample('abc001','demo-one'),b=sample('abc002','demo-two');h.update(a,[a,b],18000,NOW,{demoMode:true});assert.match(h.find('fc-journey').attributes['aria-label'],/^Sample journey/);assert.doesNotMatch(h.find('fc-journey').attributes['aria-label'],/Current matched/);assert.doesNotMatch(h.api.timingFor(a,NOW,{demoMode:true}).summary,/^Sample/);h.update(a,[a,b],36000,NOW,{demoMode:true});assert.match(h.find('fc-connections').attributes['aria-label'],/^Sample connections/);assert.doesNotMatch(h.find('fc-connections').attributes['aria-label'],/Current nearby|matched flights/);
});

test('Journey pairs reported takeoff elapsed and estimated arrival with compact truthful labels',()=>{
 const h=harness(),a=record(),timing=h.api.timingFor(a,NOW);assert.equal(timing.elapsedLabel,'Time in air');assert.equal(timing.elapsedQualifier,'est.');assert.equal(timing.elapsedValue,'30m');assert.equal(timing.remainingLabel,'Arrival in');assert.equal(timing.remainingValue,'1h');
 h.update(a,[a],18000);const pair=h.find('fc-time-pair'),values=h.all('fc-value',pair);assert.equal(values.length,2);assert.equal(values[0].textContent,'30m');assert.equal(values[1].textContent,'1h');assert.equal(h.all('fc-time-qualifier',pair).length,2);assert.doesNotMatch(pair.textContent,/actual|gate movement|not distance/);
});
test('gate or revised departure is never labeled time in the air',()=>{
 const h=harness(),a=record();a.route.departureTimeKind='revisedTime';const timing=h.api.timingFor(a,NOW);assert.equal(timing.elapsedLabel,'Since departure');assert.equal(timing.elapsedQualifier,'est.');assert.match(timing.details,/gate movement/);h.update(a,[a],18000);const first=h.all('fc-time',h.find('fc-time-pair'))[0];assert.match(first.textContent,/Since departure.*30m/);assert.doesNotMatch(first.textContent,/Time in air/);
});
test('future reported runway arrival is an estimated landing countdown',()=>{
 const h=harness(),a=record();a.route.arrivalTimeKind='runwayTime';const timing=h.api.timingFor(a,NOW);assert.equal(timing.remainingLabel,'Landing in');assert.equal(timing.remainingQualifier,'est.');assert.match(timing.details,/estimated runway landing/);h.update(a,[a],18000);assert.match(h.find('fc-time-pair').textContent,/Landing in.*1h/);assert.doesNotMatch(h.find('fc-time-pair').textContent,/actual/i);
});
test('arrival-only display leaves airborne duration unreported and never draws progress',()=>{
 const h=harness(),a=record();delete a.route.departureAt;assert.equal(h.api.timingFor(a,NOW),null);const timing=h.api.timingFor(a,NOW,{allowArrivalOnly:true});assert.equal(timing.fraction,null);assert.equal(timing.elapsedValue,'Not reported');assert.equal(timing.remainingValue,'1h');h.update(a,[a],18000);assert.equal(h.all('fc-time',h.find('fc-time-pair')).length,2);assert.match(h.find('fc-time-pair').textContent,/Time in air.*Not reported.*Arrival in.*1h/);assert.equal(h.all('fc-time-progress').length,0);assert.match(h.find('fc-journey-arc').attributes['aria-label'],/^Airport connection/);
});
test('two displayed values advance with current data and vanish on expired trip proof',()=>{
 const h=harness(),a=record();h.update(a,[a],18000);const now=NOW+61000,newer={...a,observedAt:stamp(now),route:{...a.route,matchedAt:stamp(now),fetchedAt:stamp(now),expiresAt:stamp(now+300000)}};h.update(newer,[newer],18000,now);const values=h.all('fc-value',h.find('fc-time-pair'));assert.equal(values[0].textContent,'31m');assert.equal(values[1].textContent,'59m');const expired={...newer,route:{...newer.route,expiresAt:stamp(now)}};assert.equal(h.update(expired,[expired],18000,now).view,'spotter');assert.equal(h.find('fc-journey').hidden,true);
});
test('Connections timing belongs only to the selected fresh trip',()=>{
 const h=harness(),a=record(),b=record('abc002');b.route.departureAt=stamp(NOW-7200000);h.update(a,[a,b],36000);const pair=h.find('fc-time-pair'),values=h.all('fc-value',pair);assert.equal(values[0].textContent,'30m');assert.equal(values[1].textContent,'1h');assert.equal(h.all('fc-time',h.find('fc-connection-timing')).length,2);assert.match(h.find('fc-connection-timing').attributes['aria-label'],/Time in air 30m estimated/);
});
test('demo schedule gets two illustrative durations only under explicit sample gate',()=>{
 const h=harness(),sample=(id)=>{const a=record();delete a.hex;a.id=id;a.source='Design sample';a.isDemo=true;a.elevation=20;a.route={...a.route,isDemo:true,verified:false,quality:'design-demo',flightId:'demo-trip-'+id,departureTimeKind:'scheduledTime'};a.operator={...a.operator,isDemo:true,verified:false,quality:'design-demo'};return a;},a=sample('demo-one'),b=sample('demo-two');assert.equal(h.api.timingFor(a,NOW),null);const timing=h.api.timingFor(a,NOW,{demoMode:true});assert.equal(timing.elapsedValue,'30m');assert.equal(timing.remainingValue,'1h');assert.match(timing.details,/Fictional sample timeline/);h.update(a,[a,b],18000,NOW,{demoMode:true});assert.equal(h.find('fc-timing-context').textContent,'Sample timeline');assert.match(h.find('fc-time-row').attributes['aria-label'],/^Sample timeline/);h.update(a,[a,b],36000,NOW,{demoMode:true});assert.equal(h.all('fc-value',h.find('fc-connection-timing')).length,2);assert.equal(a.route.verified,false);assert.equal(a.route.quality,'design-demo');
});

test('shared footer timing renderer updates values without per-frame DOM churn',()=>{
 const h=harness(),a=record(),timing=h.api.timingFor(a,NOW);assert.equal(h.api.renderTimingPair(h.root,timing),true);const created=h.created;for(let i=0;i<60;i++)assert.equal(h.api.renderTimingPair(h.root,{...timing,sourceProof:i}),false);assert.equal(h.created,created);assert.equal(h.all('fc-value').length,2);assert.equal(h.api.renderTimingPair(h.root,{...timing,remainingValue:'59m'}),true);assert.equal(h.all('fc-value')[1].textContent,'59m');assert.equal(h.api.renderTimingPair(h.root,null),true);assert.equal(h.root.children.length,0);assert.equal(h.root.attributes['aria-label'],'');assert.equal(h.api.renderTimingPair(h.root,null),false);
});

console.log('PASS: '+tests.length+' flight-cinema checks\n'+tests.map(name=>' - '+name).join('\n')+'\nOffline DOM/state validation only; no network, keys, paid calls or browser/server access.');
