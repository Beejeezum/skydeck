'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../assets/aircraft3d.js'),'utf8');
function harness(options={}){
 const canvases=[],document={visibilityState:'visible',createElement(tag){assert.equal(tag,'canvas');const context={draws:0,paths:[],current:[],clearRect(){this.draws++;this.paths=[];},beginPath(){this.current=[];},moveTo(x,y){assert.ok(Number.isFinite(x)&&Number.isFinite(y));this.current.push([x,y]);},lineTo(x,y){this.moveTo(x,y);},closePath(){},fill(){this.paths.push({points:this.current.slice(),color:this.fillStyle});},stroke(){if(this.paths.length)this.paths[this.paths.length-1].stroke=true;}};const canvas={width:0,height:0,style:{},attributes:{},context,getContext(){return options.unsupported?null:context;},setAttribute(key,value){this.attributes[key]=value;},toDataURL(){return 'data:image/png;base64,'+Buffer.from(String(canvases.length)).toString('base64');}};canvases.push(canvas);return canvas;}};
 const window={matchMedia(){return {matches:!!options.reduced};}},context={window,document,Date,requestAnimationFrame(){throw Error('must not own animation loop');},setTimeout(){throw Error('must not own timers');},fetch(){throw Error('no network');}};
 vm.runInNewContext(source,context);return {api:window.SkyDeckAircraft3D,document,canvases};
}
function close(actual,expected,tolerance=1e-8){assert.ok(Math.abs(actual-expected)<tolerance,actual+' ≈ '+expected);}
function host(){return {children:[],appendChild(node){this.children.push(node);node.parentNode=this;},removeChild(node){this.children.splice(this.children.indexOf(node),1);node.parentNode=null;}};}
test('three original meshes preserve manufacturer reference length and span',()=>{
 const {api}=harness();
 for(const [type,length,span] of [['A320',37.57,35.8],['B738',39.5,35.8],['C172',8.28,11]]){
  const mesh=api.createMesh(type),vertices=mesh.faces.flatMap(f=>f.points);
  close(Math.max(...vertices.map(v=>v[0]))-Math.min(...vertices.map(v=>v[0])),span);
  close(Math.max(...vertices.map(v=>v[1]))-Math.min(...vertices.map(v=>v[1])),length);
  assert.ok(mesh.faces.length<=600);assert.ok(mesh.faces.every(f=>f.points.length>=3&&f.points.every(v=>v.length===3&&v.every(Number.isFinite))));
  assert.match(api.typeInfo(type).label,/illustration.*approximate/);
 }
 assert.equal(api.createMesh('A380'),null);assert.equal(api.typeInfo('unknown'),null);
});
test('light aircraft has high wings struts propeller and fixed gear rather than jet engines',()=>{
 const {api}=harness(),light=api.createMesh('C172'),jet=api.createMesh('A320');
 for(const part of ['propeller','wing-strut','fixed-gear','wheel'])assert.ok(light.faces.some(f=>f.part===part));
 assert.ok(!light.faces.some(f=>f.part==='engine'));assert.ok(jet.faces.some(f=>f.part==='engine'));assert.ok(!jet.faces.some(f=>f.part==='propeller'));
 assert.ok(Math.min(...light.faces.filter(f=>f.part==='wing').flatMap(f=>f.points.map(p=>p[2])))>.5);
 assert.ok(Math.max(...jet.faces.filter(f=>f.part==='wing').flatMap(f=>f.points.map(p=>p[2])))<0);
});
test('north-up projected nose follows reported cardinal tracks',()=>{
 const {api}=harness();
 for(const heading of [0,45,90,180,270,359]){const p=api.project([0,1,0],{headingDeg:heading});const bearing=(Math.atan2(p.x,-p.y)*180/Math.PI+360)%360;close(bearing,heading);}
});
test('reported track wins over heading; bearing is never substituted',()=>{
 const {api}=harness();assert.equal(api.reportedHeading({trackDeg:370,headingDeg:180}),10);assert.equal(api.reportedHeading({trackDeg:null,headingDeg:-90}),270);
 assert.equal(api.reportedHeading({azimuth:45}),null);assert.equal(api.marker({icaoType:'A320',azimuth:45}),null);
});
test('selected marker is a sharp cached 96px source with bounded memory and requested display size',()=>{
 const {api,canvases}=harness(),record={icaoType:'A320',trackDeg:42.1};
 const a=api.marker(record,{size:90});assert.equal(a.rasterWidth,96);assert.equal(a.width,90);assert.equal(a.headingDeg,42);assert.equal(canvases[0].width,96);assert.match(a.label,/Type illustration/);
 api.marker({...record,trackDeg:42.2},{size:120});assert.equal(canvases.length,1);
 api.marker({...record,trackDeg:45});assert.equal(canvases.length,2);
 for(let i=0;i<100;i++)api.marker({...record,trackDeg:i});assert.equal(api.cacheSize(),64);assert.equal(api.cacheSize()*a.rasterWidth*a.rasterHeight*4,2359296);
});
test('unsupported Canvas or unknown types return null for existing 2D fallback',()=>{
 assert.equal(harness({unsupported:true}).api.marker({icaoType:'A320',trackDeg:0}),null);
 const {api}=harness();assert.equal(api.marker({icaoType:'OTHER',trackDeg:0}),null);assert.equal(api.requiresOptIn,true);
});
test('Canvas software renderer draws finite bounded polygons without GPU use',()=>{
 const h=harness(),canvas=h.document.createElement('canvas');
 assert.equal(h.api.draw(canvas,'B738',{size:320,headingDeg:210,mode:'detail',tiltDeg:54}),true);
 assert.equal(canvas.width,320);assert.equal(canvas.context.paths.length,2*h.api.createMesh('B738').faces.length);assert.ok(canvas.context.paths.every(p=>/^rgb\(/.test(p.color)));
 const count=h.api.createMesh('B738').faces.length;assert.ok(canvas.context.paths.slice(0,count).every(p=>p.stroke));assert.ok(canvas.context.paths.slice(count).every(p=>!p.stroke));
 assert.match(canvas.attributes['aria-label'],/approximate model/);
});
test('Details is caller-driven at maximum twelve frames per second and idle when hidden',()=>{
 const h=harness(),parent=host(),viewer=h.api.createViewer(parent,{size:320}),record={icaoType:'A320'};
 assert.equal(viewer.update({record,nowMs:0}),true);const start=viewer.canvas.context.draws;
 for(let time=1;time<84;time++)viewer.update({record,nowMs:time});assert.equal(viewer.canvas.context.draws,start);
 viewer.update({record,nowMs:100});assert.equal(viewer.canvas.context.draws,start+1);
 for(let time=101;time<400;time+=10)viewer.update({record,nowMs:time,active:false});assert.equal(viewer.canvas.context.draws,start+1);assert.equal(viewer.canvas.hidden,true);
 h.document.visibilityState='hidden';viewer.update({record,nowMs:500});assert.equal(viewer.canvas.context.draws,start+1);
 viewer.destroy();assert.equal(parent.children.length,0);assert.equal(viewer.update({record,nowMs:900}),false);
});
test('paused and reduced-motion Details stays static',()=>{
 for(const options of [{reduced:true},{}]){const h=harness(options),viewer=h.api.createViewer(host());const record={icaoType:'C172'};
  viewer.update({record,nowMs:0,paused:true});const count=viewer.canvas.context.draws;for(let t=100;t<1000;t+=100)viewer.update({record,nowMs:t,paused:true});assert.equal(viewer.canvas.context.draws,count);
 }
 const h=harness({reduced:true}),viewer=h.api.createViewer(host());viewer.update({record:{icaoType:'B738'},nowMs:0});viewer.update({record:{icaoType:'B738'},nowMs:1000});assert.equal(viewer.canvas.context.draws,1);
});
test('source is legacy compatible and creates no automatic rendering work',()=>{
 assert.doesNotMatch(source,/\b(?:const|let|class|async|await)\b|=>|\.\.\.|\?\.|\b(?:fetch|requestAnimationFrame|setInterval|setTimeout|WebGLRenderingContext)\s*\(/);
 const h=harness();assert.equal(h.canvases.length,0);assert.equal(h.api.cacheSize(),0);
});
