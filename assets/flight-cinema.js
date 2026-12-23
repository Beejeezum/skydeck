/* Current flight stories and a separately gated sample tour. No requests or inferred tracks. */
(function (window, document) {
  'use strict';
  const TURN_MS = 18000;
  const SVG = 'http://www.w3.org/2000/svg';
  const timezone = 'America/New_York';
  const timeFormat = new Intl.DateTimeFormat('en-US', {timeZone:timezone,hour:'numeric',minute:'2-digit',timeZoneName:'short'});
  const dateFormat = new Intl.DateTimeFormat('en-US', {timeZone:timezone,month:'short',day:'numeric'});
  let root=null, journey=null, connections=null, directionCue=null, lastView=null, lastSelection=null, lastSnapshot='', lastRender=-Infinity, lastElapsed=0;

  function text(value, limit=160) {
    return typeof value==='string' ? value.replace(/[\u0000-\u001f\u007f]/g,' ').replace(/\s+/g,' ').trim().slice(0,limit) : '';
  }
  function instant(value) { const result=typeof value==='string'?Date.parse(value):NaN; return Number.isFinite(result)?result:null; }
  function numeric(value) { return typeof value==='number'&&Number.isFinite(value)?value:null; }
  function hide(element,value) { if(element&&element.hidden!==value) element.hidden=value; }
  function node(tag,classes,content) {
    const element=document.createElement(tag);
    if(classes) element.className=classes;
    if(content!==undefined) element.textContent=content;
    return element;
  }
  function svgNode(tag,attributes) {
    const element=document.createElementNS(SVG,tag);
    Object.entries(attributes||{}).forEach(([key,value])=>element.setAttribute(key,String(value)));
    return element;
  }
  function freshRecord(record, now) {
    if(!record||typeof record!=='object') return false;
    if(['isDemo','demo','isSample','sample'].some(key=>record[key])) return false;
    const marker=['id','source','positionKind'].map(key=>text(record[key])).join(' ').toUpperCase();
    if(/DEMO|SAMPLE|FIXTURE|SIMULAT|SYNTHETIC/.test(marker)) return false;
    if(!/^[0-9a-f]{6}$/i.test(text(record.hex||record.id,20))) return false;
    if(record.isGround||record.ground||record.trafficEligible===false) return false;
    const height=numeric(record.altitudeFt);
    if(height!==null&&height<=0) return false;
    const observed=instant(record.observedAt), age=numeric(record.seenSeconds);
    if(observed===null||now-observed < -5000||now-observed>30000) return false;
    if(age!==null&&(age<0||age>30)) return false;
    return true;
  }
  function freshMatch(value,now) {
    if(!value||value.verified!==true||value.quality!=='current-flight-match'||['isDemo','demo','isSample','sample'].some(key=>value[key])) return false;
    const stamps=[value.matchedAt,value.fetchedAt].filter(value=>value!==undefined&&value!==null);
    if(!stamps.length||stamps.some(value=>{const stamp=instant(value);return stamp===null||now-stamp < -5000||now-stamp>300000;})) return false;
    const expires=instant(value.expiresAt);
    return expires!==null&&expires>now;
  }
  function airport(value,route,side) {
    const source=value&&typeof value==='object'?value:null;
    const code=text(source?(source.iata||source.icao||source.code):value,8).toUpperCase();
    if(!/^[A-Z0-9]{3,4}$/.test(code)) return null;
    return {code,city:text(route[side+'City']||(source&&(source.municipalityName||source.city)),90),
      name:text(route[side+'Name']||(source&&(source.name||source.fullName)),120)};
  }
  function sampleTagged(r){return !!r&&(r.isDemo===true||r.demo===true||r.isSample===true||/^demo-/.test(text(r.id))||r.route&&(r.route.isDemo===true||r.route.quality==='design-demo'));}
  function isDemoRecord(r){return !!r&&r.isDemo===true&&/^demo-[a-z0-9-]+$/.test(text(r.id,80))&&!text(r.hex)&&/^Design (sample|demo)$/i.test(text(r.source))&&numeric(r.elevation)!==null&&r.elevation>=0&&r.elevation<=90&&numeric(r.altitudeFt)!==null&&r.altitudeFt>0;}
  function demoMatch(v){return !!v&&v.isDemo===true&&v.verified===false&&v.quality==='design-demo';}
  function demoTripFor(r){if(!isDemoRecord(r)||!demoMatch(r.route)||!/^demo-/.test(text(r.route.flightId,200)))return null;const route=r.route,origin=airport(route.origin,route,'origin'),destination=airport(route.destination,route,'destination');return origin&&destination?{record:r,route,origin,destination,id:text(route.flightId,200),isDemo:true}:null;}
  function tripFor(record,now,demoMode=false) {
    if(demoMode===true)return demoTripFor(record);
    if(!freshRecord(record,now)||!freshMatch(record.route,now)) return null;
    const route=record.route, origin=airport(route.origin,route,'origin'), destination=airport(route.destination,route,'destination');
    if(!origin||!destination) return null;
    return {record,route,origin,destination,id:text(route.flightId,200)};
  }
  function durationText(milliseconds,roundUp) {
    const minutes=Math.max(0,roundUp?Math.ceil(milliseconds/60000):Math.floor(milliseconds/60000));
    return minutes>=60?Math.floor(minutes/60)+'h'+(minutes%60?' '+minutes%60+'m':''):minutes+'m';
  }
  function zonedInstant(value){return typeof value==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value)?instant(value):null;}
  function timingFor(record,now,options) {
    now=numeric(now)===null?Date.now():now;
    const demoMode=!!options&&options.demoMode===true,trip=tripFor(record,now,demoMode);if(!trip||!trip.id)return null;
    const route=trip.route, kinds=['runwayTime','revisedTime','scheduledTime'];
    if(!kinds.includes(route.departureTimeKind)||!kinds.includes(route.arrivalTimeKind))return null;
    const departure=zonedInstant(route.departureAt),arrival=zonedInstant(route.arrivalAt);
    if(arrival===null||arrival<=now||arrival-now>86400000)return null;
    const arrivalOnly=departure===null&&!route.departureAt&&!!options&&options.allowArrivalOnly===true;
    if(!arrivalOnly&&(departure===null||arrival<=departure||departure>now||arrival-departure>86400000||arrival-departure<60000))return null;
    const scheduled=route.departureTimeKind==='scheduledTime',arrivalScheduled=route.arrivalTimeKind==='scheduledTime';
    const elapsed=arrivalOnly||scheduled&&!demoMode?null:now-departure,remaining=arrival-now;
    const elapsedText=elapsed===null?'':'≈'+durationText(elapsed,false)+' elapsed';
    const remainingText=arrivalScheduled?'Scheduled arrival in '+durationText(remaining,true):'Est. '+durationText(remaining,true)+' left';
    const summary=[elapsedText,remainingText].filter(Boolean).join(' · ');
    // AeroDataBox defines runwayTime as actual/estimated and revisedTime as
    // potentially gate movement. A schedule alone never establishes air time.
    const elapsedLabel=elapsed===null||demoMode||route.departureTimeKind==='runwayTime'?'Time in air':'Since departure';
    const remainingLabel=!demoMode&&route.arrivalTimeKind==='runwayTime'?'Landing in':'Arrival in';
    return {fraction:arrivalOnly?null:Math.max(0,Math.min(1,(now-departure)/(arrival-departure))),elapsedMs:elapsed,remainingMs:remaining,
      elapsedLabel,elapsedQualifier:elapsed===null||demoMode?'':'est.',elapsedValue:elapsed===null?'Not reported':durationText(elapsed,false),remainingLabel,remainingQualifier:demoMode?'':arrivalScheduled?'sched.':'est.',remainingValue:durationText(remaining,true),isDemo:demoMode,arrivalOnly,
      departureKind:route.departureTimeKind,arrivalKind:route.arrivalTimeKind,label:demoMode?(scheduled?'Sample schedule':'Sample timing'):scheduled?'Schedule estimate':'Time estimate',summary,
      details:(demoMode?'Fictional sample timeline. ':elapsed===null?'No reported takeoff time is available. ':route.departureTimeKind==='runwayTime'?'Time in air is approximate, based on a reported runway departure that may be estimated. ':'Elapsed is since reported departure, which may be estimated or describe a gate movement; it is not asserted as time in the air. ')+(scheduled&&!demoMode?'Departure is scheduled; no elapsed flight time is asserted. ':'')+'Arrival is '+(arrivalScheduled?'scheduled':route.arrivalTimeKind==='runwayTime'?'an estimated runway landing':'an estimate that may describe arrival at the gate')+'. Progress represents time between these endpoints, not distance flown, the current aircraft position or a tracked flight path.'};
  }

  function matchedSnapshot(records,now,demoMode=false) {
    const unique=new Map(), conflicts=new Set();
    (Array.isArray(records)?records:[]).forEach(record=>{
      const trip=tripFor(record,now,demoMode);
      if(!trip||!trip.id||conflicts.has(trip.id)) return;
      const previous=unique.get(trip.id);
      if(previous&&(previous.origin.code!==trip.origin.code||previous.destination.code!==trip.destination.code)) {
        unique.delete(trip.id); conflicts.add(trip.id); return;
      }
      if(!previous||(instant(trip.route.matchedAt||trip.route.fetchedAt)||0)>(instant(previous.route.matchedAt||previous.route.fetchedAt)||0)) unique.set(trip.id,trip);
    });
    return Array.from(unique.values());
  }
  function ensureRoot() {
    const supplied=document.getElementById('flightCinema');
    if(!supplied) return false;
    if(root!==supplied) {
      root=supplied; journey=node('section','fc-journey'); connections=node('section','fc-connections');
      journey.setAttribute('aria-label','Current flight journey'); connections.setAttribute('aria-label','Connections in the current nearby flight snapshot');
      journey.hidden=true; connections.hidden=true;directionCue=node('p','fc-direction');directionCue.hidden=true;root.replaceChildren(journey,connections,directionCue);
      lastView=null; lastSelection=null; lastRender=-Infinity;
    }
    return true;
  }
  function heading(section,kicker,title,identity) {
    const top=node('div','fc-top'); top.append(node('p','fc-kicker',kicker));
    if(identity) top.append(node('p','fc-identity',identity));
    section.append(top);if(title)section.append(node('h1','fc-title',title));
  }
  function endpoint(item,side) {
    const element=node('div','fc-endpoint fc-'+side);
    element.append(node('p','fc-label',side==='origin'?'From':'To'),node('div','fc-airport-code',item.code));
    if(item.city) element.append(node('p','fc-city',item.city));
    element.setAttribute('aria-label',[side==='origin'?'From':'To',item.code,item.city,item.name].filter(Boolean).join(' · '));
    return element;
  }
  function detail(parent,label,value) {
    if(!value) return;
    const element=node('div','fc-time'); element.append(node('p','fc-label',label),node('p','fc-value',value)); parent.append(element);
  }
  function timingPair(parent,timing){
    if(!timing)return;
    if(timing.isDemo)parent.append(node('p','fc-timing-context','Sample timeline'));
    const pair=node('div','fc-time-pair');
    [[timing.elapsedLabel,timing.elapsedQualifier,timing.elapsedValue,timing.elapsedMs===null],[timing.remainingLabel,timing.remainingQualifier,timing.remainingValue,false]].forEach(([label,qualifier,value,unreported])=>{
      const item=node('div','fc-time'+(unreported?' fc-time-unreported':'')),caption=node('p','fc-label',label);
      if(qualifier)caption.append(node('span','fc-time-qualifier',qualifier));
      item.append(caption,node('p','fc-value',value));pair.append(item);
    });
    parent.append(pair);parent.setAttribute('aria-label',(timing.isDemo?'Sample timeline. ':'')+timing.elapsedLabel+' '+timing.elapsedValue+(timing.elapsedQualifier?' estimated':'')+'. '+timing.remainingLabel+' '+timing.remainingValue+(timing.remainingQualifier==='sched.'?' scheduled':timing.remainingQualifier?' estimated':'')+'.');
  }
  function renderTimingPair(parent,timing){
    if(!parent)return false;
    const key=timing?JSON.stringify([timing.elapsedLabel,timing.elapsedQualifier,timing.elapsedValue,timing.elapsedMs===null,timing.remainingLabel,timing.remainingQualifier,timing.remainingValue,timing.isDemo]):'';
    if(parent.skyDeckTimingKey===key)return false;
    parent.replaceChildren();if(timing)timingPair(parent,timing);else parent.setAttribute('aria-label','');
    parent.skyDeckTimingKey=key;return true;
  }
  function localTime(value,now) {
    const stamp=instant(value);
    if(stamp===null) return '';
    const time=timeFormat.format(new Date(stamp));
    return dateFormat.format(new Date(stamp))===dateFormat.format(new Date(now))?time:dateFormat.format(new Date(stamp))+' · '+time;
  }
  function renderJourney(trip,now,demoMode=false) {
    const {record,route,origin,destination}=trip;
    journey.replaceChildren();
    const operator=(demoMode?demoMatch(record.operator):freshMatch(record.operator,now))?text(record.operator.name,100):'';
    const flight=text(route.flightNumber,24), call=text(record.callsign,24);
    const model=text(record.typeName||record.name||record.aircraftType||record.model||record.icaoType,100);
    const title=operator||flight||call||origin.code+' → '+destination.code;
    const identity=operator?(flight||call):'';
    heading(journey,demoMode?'Sample journey':'The journey',title,identity);
    const airports=node('div','fc-airports'), arrow=node('span','fc-route-arrow','→'); arrow.setAttribute('aria-hidden','true');
    airports.append(endpoint(origin,'origin'),arrow,endpoint(destination,'destination')); journey.append(airports);
    const timing=timingFor(record,now,{demoMode,allowArrivalOnly:true}),hasProgress=timing&&numeric(timing.fraction)!==null,arc=svgNode('svg',{class:'fc-stage fc-journey-arc',viewBox:'0 0 1000 150',preserveAspectRatio:'none',role:'img','aria-label':hasProgress?timing.label+' · '+Math.round(timing.fraction*100)+' percent. Time estimate, not the aircraft position or track.':'Airport connection diagram, not a tracked flight path.'});
    arc.append(svgNode('path',{class:'fc-arc-line',d:'M20 130 Q500 -65 980 130'}),
      svgNode('circle',{class:'fc-arc-dot',cx:20,cy:130,r:5}),svgNode('circle',{class:'fc-arc-dot',cx:980,cy:130,r:5}));if(hasProgress)arc.append(svgNode('path',{class:'fc-time-progress',d:'M20 130 Q500 -65 980 130',pathLength:1000,'stroke-dasharray':(timing.fraction*1000).toFixed(2)+' 1000','data-time-progress':timing.fraction}));journey.append(arc);
    const times=node('div','fc-time-row');
    if(timing)timingPair(times,timing);else if(instant(route.arrivalAt)!==null&&instant(route.arrivalAt)>now)detail(times,route.arrivalTimeKind==='scheduledTime'?'Scheduled arrival':route.arrivalTimeKind==='runwayTime'?'Estimated landing':route.arrivalTimeKind==='revisedTime'?'Expected arrival':'Arrival',localTime(route.arrivalAt,now));
    if(times.children.length) journey.append(times);
    journey.setAttribute('aria-label',(demoMode?'Sample journey.':'Current matched journey.')+' Airport connection diagram, not a tracked flight path. Times in Eastern Time.');
  }

  function grouped(trips,side) {
    const values=new Map();
    trips.forEach(trip=>{
      const item=trip[side], previous=values.get(item.code);
      if(previous) {
        previous.count+=1;
        if(!previous.city&&item.city) previous.city=item.city;
        if(!previous.name&&item.name) previous.name=item.name;
      } else values.set(item.code,{...item,count:1});
    });
    return Array.from(values.values()).sort((a,b)=>b.count-a.count||a.code.localeCompare(b.code));
  }
  function placeNodes(items,side,selectedCode) {
    const column=node('div','fc-nodes fc-'+side);
    column.dataset.count=String(items.length);
    if(column.style&&column.style.setProperty) column.style.setProperty('--fc-node-count',String(items.length));
    items.forEach(item=>{
      const element=node('div','fc-node'+(item.code===selectedCode?' fc-is-selected':''));
      element.dataset.airport=item.code; element.dataset.count=String(item.count);
      element.append(node('div','fc-node-code fc-airport-code',item.code));
      if(item.city||item.name) element.append(node('p','fc-node-city',item.city||item.name));
      element.setAttribute('aria-label',item.code+' · '+(item.city||item.name||'')+' · '+item.count+' matched '+(item.count===1?'flight':'flights'));
      column.append(element);
    });
    return column;
  }
  function renderConnections(trips,selectedTrip,now,demoMode=false) {
    connections.replaceChildren();
    const origins=grouped(trips,'origin'), destinations=grouped(trips,'destination');
    const selectedPresent=selectedTrip&&selectedTrip.id&&trips.some(trip=>trip.id===selectedTrip.id);
    const selectedOrigin=selectedPresent?selectedTrip.origin.code:null,selectedDestination=selectedPresent?selectedTrip.destination.code:null;
    const selectedTiming=selectedPresent?timingFor(selectedTrip.record,now,{demoMode}):null;
    const pairs=new Map();
    trips.forEach(trip=>{
      const key=trip.origin.code+'>'+trip.destination.code;
      if(!pairs.has(key)) pairs.set(key,{origin:trip.origin.code,destination:trip.destination.code,count:0});
      pairs.get(key).count+=1;
    });
    const pairOrder=Array.from(pairs.values()).sort((a,b)=>{
      const selectedA=a.origin===selectedOrigin&&a.destination===selectedDestination;
      const selectedB=b.origin===selectedOrigin&&b.destination===selectedDestination;
      return Number(selectedB)-Number(selectedA)||b.count-a.count||(a.origin+'>'+a.destination).localeCompare(b.origin+'>'+b.destination);
    });
    const originCodes=new Set(),destinationCodes=new Set();
    pairOrder.forEach(pair=>{
      if((originCodes.has(pair.origin)||originCodes.size<3)&&(destinationCodes.has(pair.destination)||destinationCodes.size<3)) {
        originCodes.add(pair.origin); destinationCodes.add(pair.destination);
      }
    });
    const left=origins.filter(item=>originCodes.has(item.code)),right=destinations.filter(item=>destinationCodes.has(item.code));
    heading(connections,demoMode?'Sample connections':'Connected sky','','');
    const network=node('div','fc-network');
    const leftColumn=placeNodes(left,'origins',selectedOrigin),rightColumn=placeNodes(right,'destinations',selectedDestination);
    const flows=svgNode('svg',{class:'fc-stage fc-flows',viewBox:'0 0 1000 500',preserveAspectRatio:'none','aria-hidden':'true'});
    const leftIndex=new Map(left.map((item,index)=>[item.code,index])),rightIndex=new Map(right.map((item,index)=>[item.code,index]));
    // Pick connected pairs, and paint the selected one last. Independent top
    // origin/destination lists can have no shared edge despite valid flights.
    pairOrder.slice().reverse().forEach(pair=>{
      if(!leftIndex.has(pair.origin)||!rightIndex.has(pair.destination)) return;
      const fromY=(leftIndex.get(pair.origin)+.5)/left.length*500, toY=(rightIndex.get(pair.destination)+.5)/right.length*500;
      const selected=pair.origin===selectedOrigin&&pair.destination===selectedDestination;
      flows.append(svgNode('path',{class:'fc-flow'+(selected?' fc-is-selected':''),
        d:'M0 '+fromY+' C360 '+fromY+' 640 '+toY+' 1000 '+toY,
        'data-origin':pair.origin,'data-destination':pair.destination,'data-count':pair.count,
        'stroke-width':Math.min(14,3+2*Math.sqrt(pair.count))}));
      if(selected&&selectedTiming)flows.append(svgNode('path',{class:'fc-flow-progress',d:'M0 '+fromY+' C360 '+fromY+' 640 '+toY+' 1000 '+toY,pathLength:1000,'stroke-dasharray':(selectedTiming.fraction*1000).toFixed(2)+' 1000','data-time-progress':selectedTiming.fraction,'aria-label':selectedTiming.label+', not the current aircraft position'}));
    });
    network.append(leftColumn,flows,rightColumn); connections.append(network);
    const truncated=origins.length>3||destinations.length>3;
    const coverage=truncated?left.length+' of '+origins.length+' origins · '+right.length+' of '+destinations.length+' destinations shown':'Counts cover these matched nearby flights';
    const timing=selectedPresent?timingFor(selectedTrip.record,now,{demoMode,allowArrivalOnly:true}):null;if(timing){const note=node('div','fc-connection-timing');timingPair(note,timing);connections.append(note);}
    connections.setAttribute('aria-label',demoMode?'Sample connections. '+trips.length+' illustrative flights. '+left.length+' origins and '+right.length+' destinations shown.':trips.length+' matched flights nearby. Current nearby snapshot. '+coverage+'. Lines connect airports, not tracked flight paths.');
  }

  function update(options) {
    options=options||{};
    const now=numeric(options.nowMs)===null?Date.now():options.nowMs;
    const selected=options.selected;
    const demoMode=options.demoMode===true,records=Array.isArray(options.records)?options.records:[],domainOkay=demoMode?records.length>0&&records.every(isDemoRecord):!records.some(sampleTagged);
    const usable=options.active===true&&domainOkay&&(demoMode?isDemoRecord(selected):freshRecord(selected,now));
    if(!ensureRoot()) return {view:'spotter',planeDurationMs:TURN_MS};
    if(!usable) {
      hide(root,true); hide(journey,true); hide(connections,true);hide(directionCue,true);if(directionCue.textContent)directionCue.textContent='';
      if(root.dataset.view!=='spotter') root.dataset.view='spotter';
      lastView='spotter'; lastSelection=null; lastElapsed=0;
      return {view:'spotter',planeDurationMs:TURN_MS};
    }
    const selectedTrip=tripFor(selected,now,demoMode), trips=matchedSnapshot(records,now,demoMode);
    const views=['spotter'];
    if(selectedTrip) views.push('journey');
    if(trips.length>=2) views.push('connections');
    const duration=TURN_MS*views.length;
    const selection=(demoMode?'demo|':'live|')+(text(selected.id,40)||text(selected.hex,40))+'|'+(selectedTrip?selectedTrip.id:'');
    const suppliedElapsed=Math.max(0,numeric(options.elapsedMs)===null?0:options.elapsedMs);
    const elapsed=options.paused===true&&selection===lastSelection?lastElapsed:suppliedElapsed;
    const view=views[Math.floor((elapsed%duration)/TURN_MS)];
    const snapshot=trips.map(trip=>trip.id+'|'+trip.origin.code+'>'+trip.destination.code).sort().join('\n');
    const changed=view!==lastView||selection!==lastSelection||(view==='connections'&&snapshot!==lastSnapshot);
    hide(root,view==='spotter'); hide(journey,view!=='journey'); hide(connections,view!=='connections');
    if(root.dataset.view!==view) root.dataset.view=view;const direction=text(options.direction,80);hide(directionCue,view==='spotter'||!direction);if(directionCue.textContent!==direction)directionCue.textContent=direction;
    if(view!=='spotter'&&(changed||now-lastRender>=1000||now<lastRender)) {
      if(view==='journey') renderJourney(selectedTrip,now,demoMode); else renderConnections(trips,selectedTrip,now,demoMode);
      lastRender=now; lastSnapshot=snapshot;
    }
    lastView=view; lastSelection=selection; lastElapsed=elapsed;
    return {view,planeDurationMs:duration};
  }

  window.SkyDeckFlightCinema=Object.freeze({update,timingFor,renderTimingPair,isDemoRecord,isDemoTrip:r=>!!demoTripFor(r)});
})(window,document);
