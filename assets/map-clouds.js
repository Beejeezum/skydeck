/* NOAA cloud-mask layer; observed scan times are never advanced by image loading. */
(function (window) {
'use strict';
if (window.SkyDeckMapClouds) return;
var NS='http://www.w3.org/2000/svg', XLINK='http://www.w3.org/1999/xlink';
var MAX_AGE=30*60*1000, STALE_AGE=15*60*1000, PREFIX='/api/map/clouds/image/';
function finite(v){return typeof v==='number'&&isFinite(v);}
function text(v,max){return typeof v==='string'&&v.length>0&&v.length<=max&&!/[\x00-\x1f\x7f<>]/.test(v)?v:null;}
function clock(v){return finite(v)?v:Date.now();}
function instant(v){
 if(typeof v!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(v))return NaN;
 var n=Date.parse(v);return finite(n)?n:NaN;
}
function sourceURL(value){
 if(!text(value,700))return null;
 var match=/^https:\/\/([a-z0-9.-]+)(?::443)?(?:[/?#][^\s]*)?$/i.exec(value),host=match&&match[1].toLowerCase();
 if(!host)return null;
 return host==='noaa.gov'||/\.noaa\.gov$/.test(host)||host==='goes-r.gov'||/\.goes-r\.gov$/.test(host)||host==='registry.opendata.aws'||host==='noaa-goes19.s3.amazonaws.com'||host==='cira.colostate.edu'||/\.cira\.colostate\.edu$/.test(host)?value:null;
}
function metadata(data,now){
 if(!data||typeof data!=='object'||(data.status!=='current'&&data.status!=='stale')||data.nearRealTime!==true)return null;
 if(data.projection!==undefined&&data.projection!=='local-web-mercator-nm')return null;
 var id=data.imageId,b=data.bounds,observed=instant(data.observedAt),fetched=instant(data.fetchedAt),source=text(data.source,180),credit=text(data.credit,240),url=sourceURL(data.sourceUrl);
 if(typeof id!=='string'||!/^cloudmask-[a-f0-9]{24}$/.test(id)||data.url!==PREFIX+id||!source||!credit||!url)return null;
 if(!finite(observed)||!finite(fetched)||observed>now||fetched>now||fetched<observed||now-observed>MAX_AGE)return null;
 if(!finite(data.width)||!finite(data.height)||data.width%1||data.height%1||data.width<1||data.height<1||data.width>4096||data.height>4096||data.nominalResolutionKm!==2)return null;
 if(!b||!finite(b.west)||!finite(b.east)||!finite(b.south)||!finite(b.north)||b.west>=b.east||b.south>=b.north||Math.max(Math.abs(b.west),Math.abs(b.east),Math.abs(b.south),Math.abs(b.north))>1000)return null;
 return {imageId:id,url:data.url,width:data.width,height:data.height,bounds:{west:b.west,east:b.east,south:b.south,north:b.north},observedAt:data.observedAt,fetchedAt:data.fetchedAt,observed:observed,source:source,credit:credit,sourceUrl:url,status:data.status};
}
function shape(meta){return [meta.width,meta.height,meta.bounds.west,meta.bounds.east,meta.bounds.south,meta.bounds.north].join('|');}
function element(root,tag){return (root.ownerDocument||window.document).createElementNS(NS,tag);}
function cancel(state){
 var pending=state.pending;
 if(pending){state.pending=null;pending.loader.onload=null;pending.loader.onerror=null;if(pending.loader.removeAttribute)pending.loader.removeAttribute('src');}
}
function attribute(el,key,value){var string=String(value),cache=el.__skyDeckCloudAttrs||(el.__skyDeckCloudAttrs={});if(cache[key]!==string){el.setAttribute(key,string);cache[key]=string;}}
function display(el,value){if(el.style.display!==value)el.style.display=value;}
function geometry(state){
 if(!state.committed||typeof state.project!=='function')return false;if(state.geometryDirty===false)return state.geometryValid===true;state.geometryDirty=false;state.geometryValid=false;
 try{
  var b=state.committed.bounds,nw=state.project(b.west,b.north),se=state.project(b.east,b.south);
  if(!nw||!se||!finite(nw.x)||!finite(nw.y)||!finite(se.x)||!finite(se.y)||se.x<=nw.x||se.y<=nw.y)return false;
  attribute(state.image,'x',nw.x);attribute(state.image,'y',nw.y);attribute(state.image,'width',se.x-nw.x);attribute(state.image,'height',se.y-nw.y);state.geometryValid=true;return true;
 }catch(unused){return false;}
}
function refresh(root,nowMs){
 var state=root&&root.__skyDeckMapCloudState;
 if(!state)return null;
 var now=clock(nowMs),meta=state.committed,age=meta?now-meta.observed:Infinity;
 state.nowMs=now;
 var visible=!!meta&&age>=0&&age<=MAX_AGE&&geometry(state),stale=!!meta&&(meta.status==='stale'||age>STALE_AGE||state.failed);
 display(state.group,visible?'':'none');attribute(state.group,'class','skydeck-map-clouds'+(stale?' skydeck-map-clouds--stale':''));
 attribute(state.group,'opacity',stale?'.34':'.5');
 var info=meta?{status:visible?(stale?'stale':'current'):'expired',visible:visible,stale:stale,loading:!!state.pending,imageId:meta.imageId,observedAt:meta.observedAt,fetchedAt:meta.fetchedAt,ageSeconds:Math.max(0,Math.floor(age/1000)),source:meta.source,credit:meta.credit,sourceUrl:meta.sourceUrl,nominalResolutionKm:2,nearRealTime:true,label:(stale?'Clouds delayed':'Cloud mask')+' · '+Math.max(0,Math.floor(age/60000))+' min old'}:null;
 state.group.sourceInfo=info;
 if(info){attribute(state.group,'data-cloud-status',info.status);attribute(state.group,'aria-label',info.label+' · '+info.credit);}
 return info;
}
function load(state,meta){
 cancel(state);
 var loader=new window.Image(),pending={meta:meta,loader:loader};state.pending=pending;
 function fail(){if(state.pending===pending){state.nowMs=Math.max(state.nowMs,Date.now()-state.clockOffset);state.pending=null;state.failed=true;state.failedImageId=pending.meta.imageId;state.retryAt=state.nowMs+60000;refresh(state.root,state.nowMs);}}
 function commit(){
  if(state.pending!==pending)return;
  state.nowMs=Math.max(state.nowMs,Date.now()-state.clockOffset);
  var current=pending.meta;
  if(state.nowMs-current.observed>MAX_AGE||current.observed>state.nowMs){fail();return;}
  if(loader.naturalWidth!==current.width||loader.naturalHeight!==current.height){fail();return;}
  if(state.committed&&state.image.parentNode)state.image.parentNode.removeChild(state.image);
  var image=element(state.root,'image');image.setAttribute('class','skydeck-map-clouds__image');image.setAttribute('preserveAspectRatio','none');image.setAttribute('href',current.url);image.setAttributeNS(XLINK,'xlink:href',current.url);
  state.image=image;state.committed=current;state.geometryDirty=true;state.pending=null;state.failed=false;state.failedImageId=null;state.group.appendChild(image);refresh(state.root,state.nowMs);
 }
 loader.onload=function(){
  if(state.pending!==pending)return;
  if(typeof loader.decode==='function'){
   try{var decoded=loader.decode();if(decoded&&typeof decoded.then==='function'){decoded.then(commit,fail);return;}}catch(unused){fail();return;}
  }
  commit();
 };
 loader.onerror=fail;loader.src=meta.url;
}
function createLayer(options){
 options=options||{};var root=options.svgNode;
 if(!root||typeof root.setAttribute!=='function')return null;
 var state=root.__skyDeckMapCloudState,now=clock(options.nowMs);
 if(!state){
  var group=element(root,'g');group.setAttribute('pointer-events','none');group.style.display='none';
  state={root:root,group:group,committed:null,pending:null,image:null,failed:false};root.__skyDeckMapCloudState=state;
 }
 state.project=options.project;state.geometryDirty=true;state.nowMs=now;state.clockOffset=Date.now()-now;
 var meta=metadata(options.data,now);
 if(!meta){cancel(state);state.failed=true;}
 else if(state.committed&&meta.imageId===state.committed.imageId){
  cancel(state);
  if(shape(meta)===shape(state.committed)){state.committed=meta;state.failed=false;}else state.failed=true;
 }else if(state.pending&&meta.imageId===state.pending.meta.imageId){
  if(shape(meta)===shape(state.pending.meta))state.pending.meta=meta;else{cancel(state);state.failed=true;}
 }else if(meta.imageId!==state.failedImageId||now>=state.retryAt)load(state,meta);
 refresh(root,now);return state.group;
}
function destroy(root){var state=root&&root.__skyDeckMapCloudState;if(!state)return;cancel(state);if(state.group.parentNode)state.group.parentNode.removeChild(state.group);delete root.__skyDeckMapCloudState;}
window.SkyDeckMapClouds={createLayer:createLayer,refresh:refresh,getSourceInfo:refresh,destroy:destroy};
}(window));
