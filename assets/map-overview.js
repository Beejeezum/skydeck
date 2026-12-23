/* Shared satellite reference, north up. Caller driven; no extra map engine. */
(function(window,document){
'use strict';
if(window.SkyDeckMapOverview)return;
var root,canvas,raster,footprint,link,home,plane,neutral,dots,north,caption,host,last,loader;
var imageUrl='',ready=false,failedAt=0,generation=0,active=false,state=null;
var NS='http://www.w3.org/2000/svg',XL='http://www.w3.org/1999/xlink';
function finite(v){return typeof v==='number'&&isFinite(v);}
function point(p){return p&&finite(p.x)&&finite(p.y);}
function attr(el,key,value){value=String(value);if(el.getAttribute(key)!==value)el.setAttribute(key,value);}
function href(el,value){if(el.__href!==value){el.setAttributeNS(XL,'href',value);el.__href=value;}}
function make(tag,cls){var el=document.createElementNS(NS,tag);if(cls)attr(el,'class',cls);return el;}
function visible(value){var changed=active!==value;active=value;if(root&&root.hidden===value)root.hidden=!value;if(state)state.active=value;if(changed&&last&&typeof last.onActiveChange==='function')last.onActiveChange(value);}
function mount(value){
 if(root&&host===value)return;
 destroy();host=value;root=document.createElement('aside');root.className='map-overview';root.hidden=true;root.setAttribute('aria-label','North-up overview: home and highlighted aircraft');
 canvas=make('svg');attr(canvas,'preserveAspectRatio','xMidYMid slice');attr(canvas,'aria-hidden','true');raster=make('image');attr(raster,'preserveAspectRatio','none');canvas.appendChild(raster);
 dots=make('g','map-overview-traffic');canvas.appendChild(dots);footprint=make('polygon','map-overview-footprint');canvas.appendChild(footprint);link=make('line','map-overview-link');canvas.appendChild(link);
 home=make('image','map-overview-home');href(home,'assets/icons/house.svg');canvas.appendChild(home);plane=make('image','map-overview-plane');href(plane,'assets/icons/airplane-fill.svg');canvas.appendChild(plane);neutral=make('circle','map-overview-neutral');canvas.appendChild(neutral);
 north=document.createElement('span');north.className='map-overview-north';north.textContent='N';caption=document.createElement('span');caption.className='map-overview-caption';caption.textContent='HOME';root.appendChild(canvas);root.appendChild(north);root.appendChild(caption);host.appendChild(root);
}
function valid(o){var r=o&&o.overview&&o.overview.imageRect;return o&&o.host&&finite(o.width)&&finite(o.height)&&o.width>=100&&o.height>=100&&point(o.home)&&point(o.focus)&&o.overview&&typeof o.overview.imageUrl==='string'&&/^\/api\/map\/imagery(?:\/(?:near|wide|regional))?(?:\?[A-Za-z0-9_=%&:.+-]*)?$/.test(o.overview.imageUrl)&&r&&finite(r.x)&&finite(r.y)&&finite(r.width)&&finite(r.height)&&r.width>0&&r.height>0;}
function load(url){
 if(imageUrl===url&&(ready||loader||Date.now()-failedAt<60000))return;
 imageUrl=url;ready=false;visible(false);var token=++generation;
 if(typeof window.Image!=='function')return;
 loader=new window.Image();loader.onload=function(){if(token!==generation)return;loader=null;ready=true;failedAt=0;href(raster,url);if(last)render(last);};
 loader.onerror=function(){if(token!==generation)return;loader=null;ready=false;failedAt=Date.now();visible(false);};loader.src=url;
}
function render(o){
 if(!ready||!o.active||o.zoom<=1.6){visible(false);return;}
 var w=o.width,h=o.height,r=o.overview.imageRect,rows=o.overview.flights||[],selected=o.overview.selectedId,scale=h/208;
 // Keep a fixed north-up region. Its aspect equals the inset, without distortion.
 var mapHeight=Math.max(h,Math.abs(o.focus.y-o.home.y)*2+100,(Math.abs(o.focus.x-o.home.x)*2+100)/1.7),mapWidth=mapHeight*1.7,left=o.home.x-mapWidth/2,top=o.home.y-mapHeight/2;scale=mapHeight/208;
 attr(canvas,'viewBox',[left,top,mapWidth,mapHeight].join(' '));attr(raster,'x',r.x);attr(raster,'y',r.y);attr(raster,'width',r.width);attr(raster,'height',r.height);
 var points=(o.footprint||[]).filter(point).map(function(p){return p.x.toFixed(2)+','+p.y.toFixed(2);}).join(' ');attr(footprint,'points',points);attr(footprint,'stroke-width',1.2*scale);
 attr(link,'x1',o.home.x);attr(link,'y1',o.home.y);attr(link,'x2',o.focus.x);attr(link,'y2',o.focus.y);attr(link,'stroke-width',1.1*scale);attr(link,'stroke-dasharray',3*scale+' '+4*scale);
 var size=23*scale;attr(home,'x',o.home.x-size/2);attr(home,'y',o.home.y-size/2);attr(home,'width',size);attr(home,'height',size);
 var track=null;rows.forEach(function(p){if(p.id===selected&&finite(p.trackDeg))track=p.trackDeg;});size=27*scale;attr(plane,'x',o.focus.x-size/2);attr(plane,'y',o.focus.y-size/2);attr(plane,'width',size);attr(plane,'height',size);attr(plane,'transform','rotate('+(track===null?0:track)+' '+o.focus.x+' '+o.focus.y+')');attr(plane,'visibility',track===null?'hidden':'visible');attr(neutral,'cx',o.focus.x);attr(neutral,'cy',o.focus.y);attr(neutral,'r',5*scale);attr(neutral,'visibility',track===null?'visible':'hidden');
 var wanted=rows.filter(function(p){return point(p)&&p.id!==selected;}).slice(0,250);
 while(dots.childNodes.length>wanted.length)dots.removeChild(dots.lastChild);
 wanted.forEach(function(p,i){var dot=dots.childNodes[i];if(!dot){dot=make('circle');dots.appendChild(dot);}attr(dot,'cx',p.x);attr(dot,'cy',p.y);attr(dot,'r',2.1*scale);});
 // HOME label is anchored to the actual home, not a screen corner.
 var labelX=(o.home.x-left)/mapWidth*100,labelY=(o.home.y-top)/mapHeight*100;
 var x=labelX.toFixed(3)+'%',y=labelY.toFixed(3)+'%';if(caption.style.left!==x)caption.style.left=x;if(caption.style.top!==y)caption.style.top=y;
 var distance=finite(o.nmPerUnit)?Math.sqrt(Math.pow(o.focus.x-o.home.x,2)+Math.pow(o.focus.y-o.home.y,2))*o.nmPerUnit:null;
 state={active:true,northUp:true,home:{x:o.home.x,y:o.home.y},focus:{x:o.focus.x,y:o.focus.y},region:{left:left,top:top,width:mapWidth,height:mapHeight},distanceNm:distance,trafficCount:wanted.length+1,footprint:points};visible(true);
}
function update(o){
 if(!valid(o)){hide();return {active:false};}
 mount(o.host);last=o;load(o.overview.imageUrl);render(o);return {active:active};
}
function hide(){visible(false);last=null;}
function destroy(){generation++;loader=null;last=null;ready=false;imageUrl='';failedAt=0;active=false;state=null;if(root&&root.parentNode)root.parentNode.removeChild(root);root=canvas=raster=footprint=link=home=plane=neutral=dots=north=caption=host=null;}
window.SkyDeckMapOverview={update:update,hide:hide,destroy:destroy,getState:function(){return state;}};
})(window,document);
