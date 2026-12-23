/* One flat georeferenced map plane: no terrain or synthetic height model. */
(function(window,document){
'use strict';
if(window.SkyDeckMapCamera)return;
var svg,stage,parent,overlay,badge,arrow,label,frame,homeState;
var camera={zoom:1,panX:0,panY:0,tilt:0},tween=null,queued=null;
var lastKey='',lastGeometry='',requestedPause=false,lastPause=null,sequence=0,lastFocus=null;
var media=window.matchMedia?window.matchMedia('(prefers-reduced-motion: reduce)'):null;
var reduced=!!(media&&media.matches),keys=['zoom','panX','panY','tilt'];
function styleValue(el,key,value){if(el.style[key]!==value)el.style[key]=value;}
function finite(v){return typeof v==='number'&&isFinite(v);}
function point(v){return v&&finite(v.x)&&finite(v.y);}
function clamp(v,a,b){return Math.max(a,Math.min(b,v));}
function legacy(){return !!(window.SkyDeckLegacyTV&&window.SkyDeckLegacyTV.enabled)||!!(document.documentElement.classList&&document.documentElement.classList.contains('legacy-tv'));}
function paused(){return requestedPause||document.hidden===true;}
function engine(){return window.gsap&&typeof window.gsap.to==='function'?window.gsap:null;}
function stop(){sequence++;if(tween&&tween.kill)tween.kill();tween=null;}
function make(tag,cls){var el=document.createElement(tag);el.className=cls;return el;}
function copy(target){keys.forEach(function(k){camera[k]=target[k];});}
function perspective(){return Math.max(frame.width,frame.height)*1.6;}
function matrix(){
 var a=camera.tilt*Math.PI/180,s=Math.sin(a),c=Math.cos(a),p=perspective();
 return [camera.zoom,0,0,0,0,camera.zoom*c,camera.zoom*s,-camera.zoom*s/p,0,-s,c,-c/p,camera.panX,camera.panY*c,camera.panY*s,1-camera.panY*s/p];
}
function projectPoint(x,y){
 if(!frame||!finite(x)||!finite(y))return null;
 var cx=frame.width/2,cy=frame.height/2,u=camera.zoom*(x-cx)+camera.panX;
 var v=camera.zoom*(y-cy)+camera.panY,a=camera.tilt*Math.PI/180,w=1-Math.sin(a)*v/perspective();
 return w>.1?{x:cx+u/w,y:cy+Math.cos(a)*v/w}:null;
}
function unprojectPoint(x,y){
 if(!frame||!finite(x)||!finite(y)||camera.zoom<=0)return null;
 var cx=frame.width/2,cy=frame.height/2,a=camera.tilt*Math.PI/180,s=Math.sin(a),c=Math.cos(a),p=perspective(),dy=y-cy;
 var denominator=c+dy*s/p;if(Math.abs(denominator)<.1)return null;
 var v=dy/denominator,w=1-s*v/p,u=(x-cx)*w;
 return {x:cx+(u-camera.panX)/camera.zoom,y:cy+(v-camera.panY)/camera.zoom};
}
function constrainCoverage(target,options){
 var b=options.coverage;
 if(!b||!finite(b.left)||!finite(b.right)||!finite(b.top)||!finite(b.bottom)||b.left>=b.right||b.top>=b.bottom)return target;
 var cx=frame.width/2,cy=frame.height/2,a=target.tilt*Math.PI/180,s=Math.sin(a),c=Math.cos(a),p=perspective(),us=[],vs=[];
 [0,frame.height].forEach(function(y){var dy=y-cy,v=dy/(c+dy*s/p),w=1-s*v/p;[0,frame.width].forEach(function(x){us.push((x-cx)*w);vs.push(v);});});
 var minX=Math.max.apply(null,us)+target.zoom*(cx-b.right),maxX=Math.min.apply(null,us)+target.zoom*(cx-b.left);
 var minY=Math.max.apply(null,vs)+target.zoom*(cy-b.bottom),maxY=Math.min.apply(null,vs)+target.zoom*(cy-b.top);
 target.panX=minX<=maxX?clamp(target.panX,minX,maxX):(minX+maxX)/2;
 target.panY=minY<=maxY?clamp(target.panY,minY,maxY):(minY+maxY)/2;
 return target;
}
function markerTransform(x,y){
 if(!frame||!finite(x)||!finite(y)||camera.zoom<=0)return 'matrix(1 0 0 1 0 0)';
 var a=camera.tilt*Math.PI/180,s=Math.sin(a),c=Math.cos(a),p=perspective(),u=camera.zoom*(x-frame.width/2)+camera.panX,v=camera.zoom*(y-frame.height/2)+camera.panY,w=1-s*v/p;
 if(w<=.1||Math.abs(c)<.1)return 'matrix(1 0 0 1 0 0)';
 var A=camera.zoom/w,C=u*s*camera.zoom/(p*w*w),D=c*camera.zoom/(w*w);
 return 'matrix('+[1/A,0,-C/(A*D),1/D,0,0].map(function(n){return n.toFixed(8);}).join(' ')+')';
}
function targetFor(options){
 var focus=point(options.focus)?options.focus:null,follow=focus&&options.mode!=='overview';
 var zoom=follow?clamp(finite(options.zoom)?options.zoom:5.32,1.4,6):1.4;
 var tilt=follow&&!legacy()?clamp(finite(options.tiltDegrees)?options.tiltDegrees:16,0,22):0;
 var anchor=options.anchor||{},cx=frame.width/2,cy=frame.height/2;
 var x=follow?frame.width*clamp(finite(anchor.x)?anchor.x:.61,.25,.75):cx;
 var y=follow?frame.height*clamp(finite(anchor.y)?anchor.y:.46,.25,.75):cy;
 var target=follow?focus:frame.home,a=tilt*Math.PI/180,s=Math.sin(a),c=Math.cos(a);
 // Invert the same homography so the real focus lands exactly on its anchor.
 var v=(y-cy)/(c+(y-cy)*s/perspective()),w=1-s*v/perspective();
 return constrainCoverage({zoom:zoom,tilt:tilt,panX:(x-cx)*w-zoom*(target.x-cx),panY:v-zoom*(target.y-cy)},options);
}
function distanceText(v){return v<10?v.toFixed(1):String(Math.round(v));}
function renderHome(overviewActive){
 var p=projectPoint(frame.home.x,frame.home.y);
 if(!p){if(!badge.hidden)badge.hidden=true;homeState=null;return;}
 var mx=Math.min(frame.width/2-12,Math.max(128,frame.width*.05)),my=Math.min(frame.height/2-12,Math.max(46,frame.height*.04));
 var bottom=Math.min(frame.height/2-12,Math.max(210,frame.height*.29)),maxY=frame.height-bottom;
 var inside=p.x>=mx&&p.x<=frame.width-mx&&p.y>=my&&p.y<=maxY;
 var hidden=!!overviewActive&&!inside;if(badge.hidden!==hidden)badge.hidden=hidden;
 var onScreen=p.x>=0&&p.x<=frame.width&&p.y>=0&&p.y<=frame.height;
 var x=p.x,y=p.y,angle=0;
 if(!inside){
  var cx=frame.width/2,cy=frame.height/2,dx=x-cx,dy=y-cy;
  var ratio=Math.min(dx?(cx-mx)/Math.abs(dx):Infinity,dy?((dy>0?maxY-cy:cy-my)/Math.abs(dy)):Infinity);
  x=cx+dx*ratio;y=cy+dy*ratio;angle=Math.atan2(p.x-x,-(p.y-y))*180/Math.PI;
 }
 var distance=null;
 if(point(frame.focus)&&finite(frame.nmPerUnit)&&frame.nmPerUnit>0){
  var ex=frame.focus.x-frame.home.x,ny=frame.focus.y-frame.home.y;
  distance=Math.sqrt(ex*ex+ny*ny)*frame.nmPerUnit;
 }
 var className='map-camera-home'+(inside?'':' is-edge');if(badge.className!==className)badge.className=className;
 styleValue(badge,'left',x.toFixed(2)+'px');styleValue(badge,'top',y.toFixed(2)+'px');
 if(arrow.hidden!==inside)arrow.hidden=inside;styleValue(arrow,'transform','rotate('+angle.toFixed(3)+'deg)');
 var text='HOME'+(distance===null?'':'  '+distanceText(distance)+' NM');
 if(label.textContent!==text)label.textContent=text;
 var aria='Home area'+(inside?'':onScreen?', near the view edge':', beyond this view')+(distance===null?'':'; approximately '+distanceText(distance)+' nautical miles from the highlighted aircraft map position');if(badge.__skyAria!==aria){badge.setAttribute('aria-label',aria);badge.__skyAria=aria;}
 homeState={x:p.x,y:p.y,badgeX:x,badgeY:y,onScreen:onScreen,edgeIndicator:!inside,edgeAngleDegrees:angle,distanceNm:distance};
}
function render(){
 if(!frame||!stage)return;
 constrainCoverage(camera,frame);
 var transform=legacy()?'matrix('+[camera.zoom,0,0,camera.zoom,camera.panX,camera.panY].join(',')+')':'matrix3d('+matrix().map(function(v){return v.toFixed(10);}).join(',')+')';
 styleValue(stage,'transform',transform);
 var overview=window.SkyDeckMapOverview,result=null;
 if(overview&&typeof overview.update==='function')result=overview.update({host:parent.parentNode||parent,width:frame.width,height:frame.height,home:frame.home,focus:frame.focus,nmPerUnit:frame.nmPerUnit,zoom:camera.zoom,active:!!point(frame.focus)&&frame.mode!=='overview',overview:frame.overview,footprint:[unprojectPoint(0,0),unprojectPoint(frame.width,0),unprojectPoint(frame.width,frame.height),unprojectPoint(0,frame.height)],onActiveChange:function(value){if(frame&&badge)renderHome(value);}});
 renderHome(!!(result&&result.active));if(typeof frame.onFrame==='function')frame.onFrame(getState());
}
function unmount(){
 stop();queued=null;
 if(window.SkyDeckMapOverview&&window.SkyDeckMapOverview.destroy)window.SkyDeckMapOverview.destroy();
 if(parent)styleValue(parent,'opacity','1');
 if(stage&&stage.parentNode&&svg&&svg.parentNode===stage){stage.parentNode.insertBefore(svg,stage);stage.parentNode.removeChild(stage);}
 if(overlay&&overlay.parentNode)overlay.parentNode.removeChild(overlay);
 if(parent&&parent.classList)parent.classList.remove('map-camera-active');
 svg=stage=parent=overlay=badge=arrow=label=frame=homeState=null;lastKey=lastGeometry='';
}
function mount(value){
 if(value===svg&&stage&&overlay)return true;
 if(!value||!value.parentNode||!value.parentNode.insertBefore)return false;
 unmount();svg=value;parent=svg.parentNode;stage=make('div','map-camera-stage');
 parent.insertBefore(stage,svg);stage.appendChild(svg);
 overlay=make('div','map-camera-home-overlay');overlay.setAttribute('aria-live','off');
 badge=make('div','map-camera-home');badge.setAttribute('role','img');
 var pin=make('span','map-camera-home-pin');pin.setAttribute('aria-hidden','true');
 arrow=make('span','map-camera-home-arrow');arrow.setAttribute('aria-hidden','true');arrow.textContent='\u2191';
 label=make('span','map-camera-home-label');badge.appendChild(arrow);badge.appendChild(pin);badge.appendChild(label);overlay.appendChild(badge);
 // The sibling overlay remains readable; its point uses the map's exact matrix.
 (parent.parentNode||parent).appendChild(overlay);parent.classList.add('map-camera-active');return true;
}
function animate(target){
 stop();queued=null;
 if(!engine()||reduced){copy(target);render();return;}
 if(paused()){queued=target;return;}
 var token=sequence;
 if(legacy()){
  // Fade the clipped TV viewport; rescale the large SVG only once while dark.
  // Old software rendering cannot sustain a camera transform every frame.
  tween=engine().to(parent,{opacity:0,duration:.16,ease:'power1.out',overwrite:true,onComplete:function(){
   if(token!==sequence)return;copy(target);render();
   tween=engine().to(parent,{opacity:1,duration:1.1,ease:'power1.inOut',overwrite:true,onComplete:function(){if(token===sequence)tween=null;}});
  }});return;
 }
 tween=engine().to(camera,{zoom:target.zoom,panX:target.panX,panY:target.panY,tilt:target.tilt,duration:5.2,ease:'power2.inOut',overwrite:true,onUpdate:function(){if(token===sequence)render();},onComplete:function(){if(token===sequence){tween=null;render();}}});
}
function syncPause(){
 var value=paused();
 if(value!==lastPause){if(tween){if(value&&tween.pause)tween.pause();else if(!value&&tween.resume)tween.resume();}lastPause=value;}
 if(!value&&queued)animate(queued);
}
function setPaused(value){requestedPause=!!value;syncPause();}
function focusCoordinates(options){
 if(!point(options.focus))return null;
 var units=finite(options.nmPerUnit)&&options.nmPerUnit>0,scale=units?options.nmPerUnit:1;
 return {x:(options.focus.x-options.home.x)*scale,y:(options.focus.y-options.home.y)*scale,threshold:units ? .25 : 4};
}
function rebase(previous,next){
 var oldUnit=finite(previous.nmPerUnit)&&previous.nmPerUnit>0?previous.nmPerUnit:1;
 var newUnit=finite(next.nmPerUnit)&&next.nmPerUnit>0?next.nmPerUnit:1;
 var oldX=previous.width/2-camera.panX/camera.zoom,oldY=previous.height/2-camera.panY/camera.zoom;
 var nextX=next.home.x+(oldX-previous.home.x)*oldUnit/newUnit;
 var nextY=next.home.y+(oldY-previous.home.y)*oldUnit/newUnit;
 camera.zoom*=next.height*newUnit/(previous.height*oldUnit);
 camera.panX=-camera.zoom*(nextX-next.width/2);camera.panY=-camera.zoom*(nextY-next.height/2);
}
function update(options){
 options=options||{};
 if(!finite(options.width)||!finite(options.height)||options.width<100||options.height<100||!point(options.home))return {status:'unavailable'};
 if(!mount(options.svg))return {status:'unavailable'};
 var previous=frame;frame=options;styleValue(stage,'width',options.width+'px');styleValue(stage,'height',options.height+'px');
 styleValue(overlay,'width',options.width+'px');styleValue(overlay,'height',options.height+'px');
 styleValue(overlay,'left',(finite(options.offsetX)?options.offsetX:parent.offsetLeft||0)+'px');
 styleValue(overlay,'top',(finite(options.offsetY)?options.offsetY:parent.offsetTop||0)+'px');
 if(options.paused!==undefined)requestedPause=!!options.paused;
 var geometry=[options.width,options.height,options.home.x,options.home.y,options.nmPerUnit,legacy()].join('|');
 var key=[options.key||(options.focus&&options.focus.id)||'home',options.mode||'follow',!!point(options.focus),options.zoom,options.tiltDegrees,options.anchor&&options.anchor.x,options.anchor&&options.anchor.y].join('|');
 var focus=focusCoordinates(options),moved=focus&&lastFocus&&Math.sqrt(Math.pow(focus.x-lastFocus.x,2)+Math.pow(focus.y-lastFocus.y,2))>=focus.threshold;
 var target=targetFor(options);
 if(!previous){stop();queued=null;copy(targetFor({mode:'overview',coverage:options.coverage}));lastFocus=focus;if(focus&&options.mode!=='overview')animate(target);else copy(target);}
 else if(geometry!==lastGeometry){stop();rebase(previous,options);lastFocus=focus;animate(target);}
 else if(key!==lastKey||moved){lastFocus=focus;animate(target);}
 lastGeometry=geometry;lastKey=key;
 render();syncPause();return {status:'active',projection:'flat-map-plane',terrain:false};
}
function cancel(){stop();queued=null;lastKey='';if(parent)styleValue(parent,'opacity','1');if(frame){copy(targetFor({mode:'overview'}));render();}}
function getState(){return {active:!!stage,key:lastKey,zoom:camera.zoom,panX:camera.panX,panY:camera.panY,tiltDegrees:camera.tilt,paused:paused(),reducedMotion:reduced,legacy:legacy(),projection:'flat-map-plane',terrain:false,home:homeState,matrix:frame?matrix():null};}
function reduceChanged(event){reduced=!!event.matches;if(reduced&&frame){stop();queued=null;if(parent)styleValue(parent,'opacity','1');copy(targetFor(frame));render();}}
if(document.addEventListener)document.addEventListener('visibilitychange',syncPause);
if(media&&media.addEventListener)media.addEventListener('change',reduceChanged);else if(media&&media.addListener)media.addListener(reduceChanged);
window.SkyDeckMapCamera={update:update,projectPoint:projectPoint,unprojectPoint:unprojectPoint,markerTransform:markerTransform,setPaused:setPaused,cancel:cancel,getState:getState};
})(window,document);
