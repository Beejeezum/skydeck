const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../assets/map-camera.js'),'utf8');let passed=0;
class Element{
 constructor(tag='div'){this.tagName=tag;this.children=[];this.parentNode=null;this.style={};this.attributes={};this.className='';this.textContent='';this.hidden=false;this.offsetLeft=0;this.offsetTop=0;const set=new Set();this.classList={add:v=>set.add(v),remove:v=>set.delete(v),contains:v=>set.has(v)};}
 appendChild(el){if(el.parentNode)el.parentNode.removeChild(el);this.children.push(el);el.parentNode=this;return el;}
 removeChild(el){this.children.splice(this.children.indexOf(el),1);el.parentNode=null;return el;}
 insertBefore(el,ref){if(el.parentNode)el.parentNode.removeChild(el);this.children.splice(this.children.indexOf(ref),0,el);el.parentNode=this;return el;}
 setAttribute(k,v){this.attributes[k]=v;}
}
function fixture(options={}){
 const deck=new Element(),map=new Element(),svg=new Element('svg');deck.appendChild(map);map.appendChild(svg);const events={},mediaEvents={},tweens=[];
 const media={matches:!!options.reduced,addEventListener:(k,fn)=>mediaEvents[k]=fn};
 const document={hidden:false,documentElement:new Element('html'),createElement:tag=>new Element(tag),addEventListener:(k,fn)=>events[k]=fn};
 const gsap={to(target,vars){const start={...target},opacity=target.style?Number(target.style.opacity||1):1,t={target,vars,killed:false,paused:false,kill(){this.killed=true;},pause(){this.paused=true;},resume(){this.paused=false;},advance(p){if(this.killed||this.paused)return;if(vars.opacity!==undefined)target.style.opacity=String(opacity+(vars.opacity-opacity)*p);else for(const k of ['zoom','panX','panY','tilt'])target[k]=start[k]+(vars[k]-start[k])*p;if(vars.onUpdate)vars.onUpdate();if(p===1&&vars.onComplete)vars.onComplete();}};tweens.push(t);return t;}};
 const window={SkyDeckLegacyTV:{enabled:!!options.legacy},matchMedia:()=>media};if(options.gsap!==false)window.gsap=gsap;
 vm.runInNewContext(source,{window,document,console});const api=window.SkyDeckMapCamera;
 const base={svg,width:1000,height:600,home:{x:500,y:300},nmPerUnit:.1,key:'home',mode:'overview'};
 return{api,deck,map,svg,events,document,tweens,window,base,update:o=>api.update({...base,...o}),reduce:v=>mediaEvents.change({matches:v}),stage:()=>svg.parentNode,overlay:()=>deck.children.find(n=>n.className==='map-camera-home-overlay')};
}
function check(name,fn){fn();passed++;console.log('PASS '+name);}
function near(a,b,e=1e-6){assert.ok(Math.abs(a-b)<e,`${a} != ${b}`);}
function matrixPoint(m,x,y,w,h){const rx=x-w/2,ry=y-h/2,den=m[3]*rx+m[7]*ry+m[15];return{x:w/2+(m[0]*rx+m[4]*ry+m[12])/den,y:h/2+(m[1]*rx+m[5]*ry+m[13])/den};}
check('overview preserves geometry and mounts exactly one stage and HOME overlay',()=>{
 const f=fixture();assert.equal(f.update().status,'active');near(f.api.projectPoint(700,150).x,780);near(f.api.projectPoint(700,150).y,90);
 assert.equal(f.map.children.length,1);assert.equal(f.stage().children[0],f.svg);assert.equal(f.deck.children.length,2);assert.equal(f.api.getState().home.onScreen,true);assert.equal(f.api.getState().terrain,false);
 for(let i=0;i<10;i++)f.update();assert.equal(f.deck.children.length,2);assert.equal(f.tweens.length,0);
});
check('focus and HOME follow the exact CSS3D projective matrix',()=>{
 const f=fixture();f.update();f.update({key:'plane',mode:'follow',focus:{x:800,y:120}});const t=f.tweens.at(-1);assert.equal(t.vars.duration,5.2);
 for(const progress of [.1,.5,.8,1]){t.advance(progress);const m=f.stage().style.transform.match(/matrix3d\((.*)\)/)[1].split(',').map(Number);for(const p of [{x:500,y:300},{x:800,y:120},{x:150,y:480}]){const css=matrixPoint(m,p.x,p.y,1000,600),actual=f.api.projectPoint(p.x,p.y);near(css.x,actual.x,.0001);near(css.y,actual.y,.0001);}near(f.api.getState().home.x,f.api.projectPoint(500,300).x);}
 near(f.api.projectPoint(800,120).x,610);near(f.api.projectPoint(800,120).y,276);
});
check('offscreen HOME arrow remains readable and uses ground-map distance',()=>{
 const f=fixture({gsap:false});f.update({key:'far',mode:'follow',focus:{x:1000,y:300},zoom:2.2});const h=f.api.getState().home;
 assert.equal(h.onScreen,false);assert.equal(h.edgeIndicator,true);assert.ok(h.badgeX>=112&&h.badgeX<=888);assert.ok(h.badgeY>=34&&h.badgeY<=566);assert.ok(h.x<h.badgeX);assert.ok(h.edgeAngleDegrees<0);near(h.distanceNm,50);assert.match(f.overlay().children[0].attributes['aria-label'],/beyond this view/);
});
check('HOME edge cue stays clear of the flight captions without changing its true position',()=>{
 const f=fixture({legacy:true,gsap:false});f.update({key:'north',mode:'follow',focus:{x:500,y:0}});const h=f.api.getState().home,actual=f.api.projectPoint(500,300);
 assert.equal(h.onScreen,false);assert.equal(h.edgeIndicator,true);assert.ok(h.badgeY+30<=f.base.height*.75);near(h.x,actual.x);near(h.y,actual.y);near(h.distanceNm,30);assert.ok(h.edgeAngleDegrees>140);
});
check('no target returns smoothly HOME',()=>{
 const f=fixture();f.update({key:'plane',mode:'follow',focus:{x:700,y:200}});f.tweens[0].advance(.5);f.update({key:'quiet',mode:'follow',focus:null});assert.equal(f.tweens.length,2);f.tweens.at(-1).advance(1);
 const s=f.api.getState();near(s.zoom,1.4);near(s.tiltDegrees,0);near(s.home.x,500);near(s.home.y,300);assert.equal(s.home.distanceNm,null);
});
check('same-flight motion recenters but identical/subthreshold polls do not restart',()=>{
 const f=fixture();f.update({key:'plane',mode:'follow',focus:{x:700,y:200}});f.tweens[0].advance(1);f.tweens.length=0;for(let i=0;i<20;i++)f.update({key:'plane',mode:'follow',focus:{x:700,y:200}});assert.equal(f.tweens.length,0);
 f.update({key:'plane',mode:'follow',focus:{x:702,y:200}});assert.equal(f.tweens.length,0);f.update({key:'plane',mode:'follow',focus:{x:703,y:200}});assert.equal(f.tweens.length,1);const t=f.tweens[0];for(let i=0;i<20;i++)f.update({key:'plane',mode:'follow',focus:{x:703,y:200}});assert.equal(f.tweens.length,1);t.advance(1);near(f.api.projectPoint(703,200).x,610);
});
check('changed map scale rebases current view before smoothly reframing',()=>{
 const f=fixture();f.update({key:'plane',mode:'follow',focus:{x:700,y:200}});f.tweens[0].advance(1);f.tweens.length=0;const before=f.api.projectPoint(700,200);
 f.update({key:'plane',mode:'follow',focus:{x:900,y:100},nmPerUnit:.05});const after=f.api.projectPoint(900,100);
 near(before.x,after.x);near(before.y,after.y);assert.equal(f.tweens.length,1);f.tweens[0].advance(1);near(f.api.projectPoint(900,100).x,610);
});
check('one-pixel-per-NM geometry still uses the ground-distance movement threshold',()=>{
 const f=fixture();f.update({key:'plane',mode:'follow',focus:{x:700,y:200},nmPerUnit:1});f.tweens[0].advance(1);f.tweens.length=0;f.update({key:'plane',mode:'follow',focus:{x:701,y:200},nmPerUnit:1});assert.equal(f.tweens.length,1);
});
check('pause/visibility hold the current camera and resume its existing tween',()=>{
 const f=fixture();f.update();f.update({key:'one',mode:'follow',focus:{x:700,y:200}});const t=f.tweens[0];t.advance(.2);const x=f.api.getState().panX;
 f.api.setPaused(true);t.advance(.8);near(f.api.getState().panX,x);f.api.setPaused(false);t.advance(.5);assert.notEqual(f.api.getState().panX,x);
 f.document.hidden=true;f.events.visibilitychange();assert.equal(t.paused,true);f.api.setPaused(false);assert.equal(t.paused,true);f.document.hidden=false;f.events.visibilitychange();assert.equal(t.paused,false);
});
check('new selection during pause queues only its final framing',()=>{
 const f=fixture();f.update();f.api.setPaused(true);f.update({key:'one',mode:'follow',focus:{x:700,y:200},paused:true});f.update({key:'two',mode:'follow',focus:{x:300,y:400},paused:true});assert.equal(f.tweens.length,0);near(f.api.getState().zoom,1.4);
 f.api.setPaused(false);assert.equal(f.tweens.length,1);f.tweens[0].advance(1);near(f.api.projectPoint(300,400).x,610);
});
check('cancelled tween callbacks cannot replace the new camera ownership',()=>{
 const f=fixture();f.update();f.update({key:'one',mode:'follow',focus:{x:700,y:200}});const old=f.tweens[0];f.update({key:'two',mode:'follow',focus:{x:300,y:400}});const next=f.tweens[1];assert.equal(old.killed,true);old.vars.onComplete();f.api.setPaused(true);assert.equal(next.paused,true);f.api.setPaused(false);next.advance(1);near(f.api.projectPoint(300,400).x,610);
});
check('legacy fades the bounded viewport and reframes the raster only once',()=>{
 const f=fixture({legacy:true});f.update();const before=f.stage().style.transform;f.update({key:'one',mode:'follow',focus:{x:700,y:200},tiltDegrees:22});const out=f.tweens[0];assert.equal(out.target,f.map);assert.equal(out.vars.opacity,0);assert.equal(out.vars.zoom,undefined);
 for(const p of [.2,.5,.8]){out.advance(p);assert.equal(f.stage().style.transform,before,'fade never rescales the raster between frames');}
 out.advance(1);near(Number(f.map.style.opacity),0);assert.match(f.stage().style.transform,/^matrix\(/);near(f.api.getState().tiltDegrees,0);near(f.api.projectPoint(700,200).x,610);near(f.api.projectPoint(700,200).y,276);assert.equal(f.tweens.length,2);f.tweens[1].advance(1);near(Number(f.map.style.opacity),1);assert.equal(f.api.getState().home.edgeIndicator,true);
});
check('legacy cancellation and reduced motion cannot leave a dark map or stale target',()=>{
 const f=fixture({legacy:true});f.update();f.update({key:'one',mode:'follow',focus:{x:700,y:200}});const old=f.tweens[0];old.advance(.5);f.update({key:'two',mode:'follow',focus:{x:300,y:400}});const next=f.tweens[1];assert.equal(old.killed,true);old.vars.onComplete();near(f.api.getState().zoom,1.4);f.api.setPaused(true);assert.equal(next.paused,true);f.api.setPaused(false);next.advance(1);near(f.api.projectPoint(300,400).x,610);f.reduce(true);near(Number(f.map.style.opacity),1);f.api.cancel();near(Number(f.map.style.opacity),1);near(f.api.getState().home.x,500);
});
check('reduced motion and missing GSAP remain static and correct',()=>{
 for(const options of [{reduced:true},{gsap:false}]){const f=fixture(options);f.update();f.update({key:'one',mode:'follow',focus:{x:700,y:200}});assert.equal(f.tweens.length,0);near(f.api.projectPoint(700,200).x,610);}
 const f=fixture();f.update();f.update({key:'one',mode:'follow',focus:{x:700,y:200}});f.reduce(true);assert.equal(f.tweens[0].killed,true);near(f.api.projectPoint(700,200).x,610);
});
check('cancel returns home and retains bounded DOM ownership',()=>{
 const f=fixture();f.update({key:'one',mode:'follow',focus:{x:700,y:200}});f.api.cancel();near(f.api.getState().home.x,500);near(f.api.getState().home.y,300);f.update();assert.equal(f.deck.children.length,2);assert.equal(f.svg.parentNode,f.stage());
 const bad=fixture();assert.equal(bad.api.update({...bad.base,svg:null}).status,'unavailable');assert.equal(bad.api.update({...bad.base,width:NaN}).status,'unavailable');
});
check('raster overflow is available for pan, CSS works on Chromium60, module is ES5',()=>{
 const css=fs.readFileSync(path.join(__dirname,'../assets/map-camera.css'),'utf8');assert.match(css,/stage>svg\{[^}]*overflow:visible/);assert.doesNotMatch(css,/#[a-f\d]{8}\b|\bgap:/i);assert.doesNotMatch(source,/\b(?:const|let|class)\s+[A-Za-z_$]|=>|DOMMatrix|WebGL|fetch\(/);
});

check('first selected flight zooms slowly from overview to5.32 without repeated restarts',()=>{
 const f=fixture();f.update({key:'first',mode:'follow',focus:{x:700,y:200}});near(f.api.getState().zoom,1.4);assert.equal(f.tweens.length,1);assert.ok(f.tweens[0].vars.duration>=5);f.tweens[0].advance(.5);assert.ok(f.api.getState().zoom>1.4&&f.api.getState().zoom<5.32);for(let i=0;i<30;i++)f.update({key:'first',mode:'follow',focus:{x:700,y:200}});assert.equal(f.tweens.length,1);f.tweens[0].advance(1);near(f.api.getState().zoom,5.32);
 const staticView=fixture({gsap:false});staticView.update({key:'first',mode:'follow',focus:{x:700,y:200},zoom:4});near(staticView.api.getState().zoom,4);staticView.update({key:'clamped',mode:'follow',focus:{x:700,y:200},zoom:99});near(staticView.api.getState().zoom,6);
});
check('close framing stays inside real raster coverage in modern and legacy projection',()=>{
 for(const legacy of [false,true]){const f=fixture({gsap:false,legacy}),coverage={left:-200,top:-100,right:1200,bottom:700};f.update({key:'edge',mode:'follow',focus:{x:1190,y:-90},zoom:3.8,coverage});const m=f.api.getState().matrix;
 for(const sx of [0,1000])for(const sy of [0,600]){const dx=sx-500,dy=sy-300,A=m[0]-dx*m[3],B=m[4]-dx*m[7],C=dx*m[15]-m[12],D=m[1]-dy*m[3],E=m[5]-dy*m[7],F=dy*m[15]-m[13],det=A*E-B*D,x=500+(C*E-B*F)/det,y=300+(A*F-C*D)/det;assert.ok(x>=coverage.left-.0001&&x<=coverage.right+.0001);assert.ok(y>=coverage.top-.0001&&y<=coverage.bottom+.0001);}
 const p=f.api.projectPoint(1190,-90);assert.ok(p.x>=0&&p.x<=1000&&p.y>=0&&p.y<=600);near(f.api.getState().home.distanceNm,Math.hypot(690,-390)*.1);}
});
check('HOME uses a real house icon and keeps its beacon when it becomes an edge cue',()=>{
 const css=fs.readFileSync(path.join(__dirname,'../assets/map-camera.css'),'utf8');assert.match(css,/icons\/house\.svg/);assert.match(css,/width:38px;height:38px/);assert.doesNotMatch(css,/is-edge \.map-camera-home-pin\{display:none/);const icon=fs.readFileSync(path.join(__dirname,'../assets/icons/house.svg'),'utf8');assert.match(icon,/viewBox="0 0 24 24"/);const provenance=JSON.parse(fs.readFileSync(path.join(__dirname,'../assets/icons/provenance.json')));assert.ok(provenance.icons.some(i=>i.name==='house'&&i.sourceURL.includes('lucide-icons')));
});


check('coverage remains constrained throughout a close-camera animation',()=>{
 const f=fixture(),coverage={left:-200,top:-100,right:1200,bottom:700};f.update({key:'edge',mode:'follow',focus:{x:1190,y:-90},zoom:3.8,coverage});for(const progress of [.1,.3,.5,.8,1]){f.tweens[0].advance(progress);const m=f.api.getState().matrix;for(const sx of [0,1000])for(const sy of [0,600]){const dx=sx-500,dy=sy-300,A=m[0]-dx*m[3],B=m[4]-dx*m[7],C=dx*m[15]-m[12],D=m[1]-dy*m[3],E=m[5]-dy*m[7],F=dy*m[15]-m[13],det=A*E-B*D,x=500+(C*E-B*F)/det,y=300+(A*F-C*D)/det;assert.ok(x>=coverage.left-.0001&&x<=coverage.right+.0001);assert.ok(y>=coverage.top-.0001&&y<=coverage.bottom+.0001);}}
});


check('marker Jacobian counter-transform keeps glyphs screen-sized through perspective zoom',()=>{
 for(const legacy of [false,true]){const f=fixture({gsap:false,legacy});f.update({key:'plane',mode:'follow',focus:{x:700,y:200},zoom:3.8});for(const point of [{x:700,y:200},{x:200,y:450}]){const values=f.api.markerTransform(point.x,point.y).match(/matrix\((.*)\)/)[1].split(' ').map(Number),base=f.api.projectPoint(point.x,point.y);for(const vector of [[1,0],[0,1]]){const p=f.api.projectPoint(point.x+values[0]*vector[0]+values[2]*vector[1],point.y+values[1]*vector[0]+values[3]*vector[1]);near(p.x-base.x,vector[0],.003);near(p.y-base.y,vector[1],.003);}}}
});
check('inverse footprint matches camera projection including tilt',()=>{
 for(const legacy of [false,true]){const f=fixture({gsap:false,legacy});f.update({key:'plane',mode:'follow',focus:{x:700,y:200}});for(const p of [{x:0,y:0},{x:1000,y:0},{x:1000,y:600},{x:0,y:600},{x:610,y:276}]){const ground=f.api.unprojectPoint(p.x,p.y),back=f.api.projectPoint(ground.x,ground.y);near(p.x,back.x);near(p.y,back.y);}}
});
check('inset hides duplicate edge HOME and restores fallback on failure',()=>{
 const f=fixture({gsap:false});let last;f.window.SkyDeckMapOverview={update:o=>{last=o;return{active:true};},destroy:()=>{}};f.update({key:'far',mode:'follow',focus:{x:1000,y:300}});assert.equal(last.host,f.deck);assert.equal(last.footprint.length,4);assert.equal(f.overlay().children[0].hidden,true);last.onActiveChange(false);assert.equal(f.overlay().children[0].hidden,false);f.update({key:'near',mode:'follow',focus:{x:500,y:300}});assert.equal(f.overlay().children[0].hidden,false);
});
check('flight font and silhouette retain their official licenses and hashes',()=>{
 const crypto=require('node:crypto');for(const file of ['../assets/fonts/barlow-semi-condensed-provenance.json','../assets/icons/airplane-fill-provenance.json']){const location=path.join(__dirname,file),data=JSON.parse(fs.readFileSync(location));for(const entry of data.files){const bytes=fs.readFileSync(path.join(path.dirname(location),entry.file));assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'),entry.sha256);assert.equal(entry.modified,false);}}
 const css=fs.readFileSync(path.join(__dirname,'../assets/ambient.css'),'utf8');assert.match(css,/Barlow Semi Condensed/);assert.match(css,/barlow-semi-condensed-semibold\.ttf/);assert.match(css,/\.aerial-selection\{fill:none/);const icon=fs.readFileSync(path.join(__dirname,'../assets/icons/airplane-fill.svg'),'utf8').match(/<path[^>]*d="([^"]+)"/)[1];const ambient=fs.readFileSync(path.join(__dirname,'../assets/ambient.js'),'utf8');assert.ok(ambient.includes(JSON.stringify(icon)));
});

console.log('PASS '+passed+' camera checks; offline DOM/GSAP, no hardware-performance claim.');
