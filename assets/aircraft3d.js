/* Original low-poly type illustrations; source dimensions in aircraft3d-provenance.json.
 * Approximate educational geometry, not CAD or an aircraft/registration identification.
 * Software Canvas2D only. No requests, textures, WebGL, or runtime dependencies.
 */
(function(window,document){
  'use strict';
  var TYPES={
    A320:{name:'Airbus A320-200 family',lengthM:37.57,wingspanM:35.8,widthM:3.95,kind:'twinjet'},
    B738:{name:'Boeing 737-800 family',lengthM:39.5,wingspanM:35.8,widthM:3.76,kind:'twinjet'},
    C172:{name:'Cessna 172 / Skyhawk family',lengthM:8.28,wingspanM:11,widthM:1.1,kind:'high-wing-propeller'}
  };
  var meshes={},frames={},frameKeys=[],MAX_CACHE=64,MAX_FPS=12;
  var PALETTE={body:[245,242,233],wing:[226,231,232],tail:[218,226,229],engine:[225,229,228],glass:[30,49,61],dark:[24,39,49]};
  function finite(value){return typeof value==='number'&&isFinite(value);}
  function normalized(value){return (value%360+360)%360;}
  function typeCode(record){return String(typeof record==='string'?record:record&&(record.icaoType||record.typeCode)||'').toUpperCase();}
  function info(type){var value=TYPES[typeCode(type)];if(!value)return null;return {name:value.name,lengthM:value.lengthM,wingspanM:value.wingspanM,kind:value.kind,label:'Type illustration · approximate model'};}
  function face(mesh,points,color,part){mesh.faces.push({points:points,color:color||'body',part:part||'body'});}
  function slab(mesh,outline,z,thickness,color,part){
    var top=outline.map(function(p){return [p[0],p[1],z+thickness/2];}),bottom=outline.map(function(p){return [p[0],p[1],z-thickness/2];});
    face(mesh,top,color,part);face(mesh,bottom.slice().reverse(),color,part);
    for(var i=0;i<outline.length;i++){var j=(i+1)%outline.length;face(mesh,[bottom[i],bottom[j],top[j],top[i]],color,part);}
  }
  function loft(mesh,stations,cx,cz,segments,color,part,flatBottom){
    var rings=stations.map(function(station){var ring=[];for(var i=0;i<segments;i++){var angle=i/segments*Math.PI*2,z=Math.sin(angle)*station[2];if(flatBottom)z=Math.max(z,-station[2]*.72);ring.push([cx+Math.cos(angle)*station[1],station[0],cz+z]);}return ring;});
    face(mesh,rings[0].slice().reverse(),color,part);face(mesh,rings[rings.length-1],color,part);
    for(var r=0;r<rings.length-1;r++)for(var k=0;k<segments;k++){var n=(k+1)%segments;face(mesh,[rings[r][k],rings[r][n],rings[r+1][n],rings[r+1][k]],color,part);}
  }
  function buildMesh(type){
    type=typeCode(type);if(!TYPES[type])return null;if(meshes[type])return meshes[type];
    var spec=TYPES[type],l=spec.lengthM,s=spec.wingspanM,w=spec.widthM,jet=spec.kind==='twinjet',mesh={type:type,faces:[],info:info(type)};
    var stations=jet?[[-l*.5,w*.015,w*.015],[-l*.46,w*.14,w*.15],[-l*.37,w*.34,w*.34],[-l*.25,w*.49,w*.46],[-l*.05,w*.50,w*.47],[l*.18,w*.50,w*.47],[l*.30,w*.48,w*.45],[l*.38,w*.36,w*.34],[l*.45,w*(type==='B738' ? .16:.22),w*.20],[l*.5,w*.015,w*.015]]:[[-l*.5,w*.06,w*.06],[-l*.41,w*.15,w*.15],[-l*.31,w*.25,w*.25],[-l*.17,w*.4,w*.35],[-l*.05,w*.5,w*.45],[l*.085,w*.5,w*.48],[l*.205,w*.45,w*.44],[l*.28,w*.4,w*.35],[l*.42,w*.33,w*.3],[l*.5,w*.32,w*.28]];
    loft(mesh,stations,0,0,16,'body','fuselage',false);
    [-1,1].forEach(function(side){
      var wingZ=jet?-.55:.65;
      var outline=jet?[[side*w*.28,l*.075],[side*s*.5,-l*.12],[side*s*.5,-l*.18],[side*w*.28,-l*.16]]:[[side*w*.25,1.15],[side*s*.5,1.0],[side*s*.5,-.55],[side*w*.25,-.55]];
      slab(mesh,outline,wingZ,jet ? .22:.10,'wing','wing');
      slab(mesh,[[side*w*.16,-l*.32],[side*s*.19,-l*.39],[side*s*.19,-l*.46],[side*w*.16,-l*.45]],jet ? .5:.35,jet ? .15:.07,'tail','horizontal-tail');
      if(jet){
        face(mesh,[[side*s*.5,-l*.12,wingZ],[side*s*.5,-l*.16,wingZ+1.35],[side*s*.5,-l*.18,wingZ]],'tail','winglet');
        var engineX=side*s*.175,engineY=l*.025,engineRadius=type==='B738' ? .99:1.12,engineLength=jet?3.5:0;
        loft(mesh,[[engineY-engineLength*.5,engineRadius*.72,engineRadius*.72],[engineY-engineLength*.25,engineRadius*.88,engineRadius*.88],[engineY+engineLength*.12,engineRadius,engineRadius],[engineY+engineLength*.40,engineRadius*.96,engineRadius*.96],[engineY+engineLength*.5,engineRadius*.86,engineRadius*.86]],engineX,-1.55,16,'engine','engine',type==='B738');
        var intake=[];for(var a=0;a<16;a++){var theta=a/16*Math.PI*2;intake.push([engineX+Math.cos(theta)*engineRadius*.71,engineY+engineLength*.505,-1.55+Math.sin(theta)*engineRadius*.71]);}face(mesh,intake,'dark','engine-intake');
      }else{
        // Fixed high-wing braces and undercarriage distinguish the light aircraft.
        face(mesh,[[side*.4,.1,-.3],[side*3.25,.1,.6],[side*3.15,.1,.65],[side*.4,.1,-.22]],'engine','wing-strut');
        face(mesh,[[side*.3,-.1,-.35],[side*1.1,-.3,-1.12],[side*1.22,-.3,-1.12],[side*.4,-.1,-.35]],'engine','fixed-gear');
        slab(mesh,[[side*.96,-.50],[side*1.23,-.50],[side*1.23,-.16],[side*.96,-.16]],-1.15,.24,'dark','wheel');
      }
    });
    var finHeight=jet?l*.18:1.52;
    face(mesh,[[0,-l*.28,.2],[0,-l*.405,finHeight],[0,-l*.48,finHeight*.88],[0,-l*.47,.2]],'tail','vertical-tail');
    // A conforming cockpit window band, without paint, logos or tail numbers.
    var rearY=l*(jet ? .335:.14),frontY=l*(jet ? .395:.24);
    function windowPoint(y,theta){var index=0;while(index<stations.length-2&&stations[index+1][0]<y)index++;var left=stations[index],right=stations[index+1],mix=(y-left[0])/(right[0]-left[0]),rx=left[1]+(right[1]-left[1])*mix+.015,rz=left[2]+(right[2]-left[2])*mix+.015;return [Math.cos(theta)*rx,y,Math.sin(theta)*rz];}
    for(var band=0;band<6;band++){var low=(20+band*140/6)*Math.PI/180,high=(20+(band+1)*140/6)*Math.PI/180;face(mesh,[windowPoint(rearY,low),windowPoint(frontY,low),windowPoint(frontY,high),windowPoint(rearY,high)],'glass','windscreen');}
    if(!jet){slab(mesh,[[-.91,l*.5],[-.91,l*.49],[.91,l*.49],[.91,l*.5]],0,.12,'dark','propeller');}
    meshes[type]=mesh;return mesh;
  }
  function project(point,options){
    options=options||{};var heading=(finite(options.headingDeg)?options.headingDeg:0)*Math.PI/180,tilt=(finite(options.tiltDeg)?options.tiltDeg:24)*Math.PI/180;
    var x=point[0],y=point[1],z=point[2];
    if(options.mode==='detail'){var worldX=x*Math.cos(heading)+y*Math.sin(heading);y=-x*Math.sin(heading)+y*Math.cos(heading);x=worldX;}
    var sx=x,sy=-y*Math.cos(tilt)-z*Math.sin(tilt),depth=y*Math.sin(tilt)-z*Math.cos(tilt);
    if(options.mode!=='detail'){var rotatedX=sx*Math.cos(heading)-sy*Math.sin(heading);sy=sx*Math.sin(heading)+sy*Math.cos(heading);sx=rotatedX;}
    return {x:sx,y:sy,depth:depth};
  }
  function shade(face){
    if(face.shade)return face.shade;
    var a=face.points[0],b=face.points[1],c=face.points[2],u=[b[0]-a[0],b[1]-a[1],b[2]-a[2]],v=[c[0]-a[0],c[1]-a[1],c[2]-a[2]];
    var n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]],length=Math.sqrt(n[0]*n[0]+n[1]*n[1]+n[2]*n[2])||1;
    var light=.62+.38*Math.abs((n[0]*-.32+n[1]*.38+n[2]*.87)/length),color=PALETTE[face.color]||PALETTE.body;
    face.shade='rgb('+color.map(function(c,index){return Math.round(c*light+(1-light)*(index===2?15:index===1?7:0));}).join(',')+')';return face.shade;
  }
  function draw(canvas,record,options){
    options=options||{};var mesh=buildMesh(record),context;
    try{context=canvas&&canvas.getContext&&canvas.getContext('2d');}catch(error){return false;}
    if(!mesh||!context)return false;
    var size=Math.max(32,Math.min(480,Math.round(finite(options.size)?options.size:64)));
    if(canvas.width!==size)canvas.width=size;if(canvas.height!==size)canvas.height=size;
    if(canvas.style){canvas.style.width=size+'px';canvas.style.height=size+'px';}
    if(canvas.setAttribute){canvas.setAttribute('role','img');canvas.setAttribute('aria-label','Type illustration · '+mesh.info.name+' · approximate model');}
    context.clearRect(0,0,size,size);
    var scale=size*.79/Math.max(mesh.info.lengthM,mesh.info.wingspanM);
    var rows=mesh.faces.map(function(face){var points=face.points.map(function(point){return project(point,options);}),depth=0;points.forEach(function(p){depth+=p.depth;});return {face:face,points:points,depth:depth/points.length};});
    rows.sort(function(a,b){return b.depth-a.depth;});
    context.lineJoin='round';context.lineWidth=Math.max(.65,size/420);context.strokeStyle='rgba(18,38,49,.7)';
    function path(row){context.beginPath();row.points.forEach(function(p,index){var x=size*.5+p.x*scale,y=size*.53+p.y*scale;if(index)context.lineTo(x,y);else context.moveTo(x,y);});context.closePath();}
    // Complete dark undercoat first; all interior strokes are then covered by
    // the union of unoutlined lit faces. Only the exterior silhouette remains.
    rows.forEach(function(row){path(row);context.fillStyle='rgb(24,41,51)';context.fill();context.stroke();});
    rows.forEach(function(row){path(row);context.fillStyle=shade(row.face);context.fill();});
    return true;
  }
  function reportedHeading(record){if(record&&finite(record.trackDeg))return normalized(record.trackDeg);if(record&&finite(record.headingDeg))return normalized(record.headingDeg);return null;}
  function marker(record,options){
    options=options||{};var type=typeCode(record),heading=reportedHeading(record);
    if(!TYPES[type]||heading===null||!document||!document.createElement)return null;
    var size=Math.max(60,Math.min(144,Math.round(finite(options.size)?options.size:90))),rounded=normalized(Math.round(heading)),key=type+'|'+rounded;
    try{
      if(!frames[key]){
        var canvas=document.createElement('canvas');if(!draw(canvas,type,{size:96,headingDeg:rounded,mode:'marker'}))return null;
        var url=canvas.toDataURL('image/png');if(typeof url!=='string'||url.indexOf('data:image/png')!==0)return null;
        frames[key]=url;frameKeys.push(key);if(frameKeys.length>MAX_CACHE)delete frames[frameKeys.shift()];
      }
      return {url:frames[key],width:size,height:size,rasterWidth:96,rasterHeight:96,headingDeg:rounded,label:'Type illustration · '+TYPES[type].name+' · approximate model'};
    }catch(error){return null;}
  }
  function createViewer(host,options){
    options=options||{};if(!host||!document||!document.createElement)return null;
    var canvas=document.createElement('canvas'),lastTime=-Infinity,lastKey='',angle=30,lastType='',lastUpdate=null,destroyed=false;
    try{if(!canvas.getContext||!canvas.getContext('2d'))return null;}catch(error){return null;}
    canvas.className='aircraft3d-turntable';host.appendChild(canvas);
    return {canvas:canvas,update:function(state){
      state=state||{};if(destroyed)return false;
      var type=typeCode(state.record),time=finite(state.nowMs)?state.nowMs:Date.now(),active=state.active!==false&&document.visibilityState!=='hidden';
      var delta=lastUpdate===null?0:Math.max(0,Math.min(250,time-lastUpdate));lastUpdate=time;
      canvas.hidden=!active||!TYPES[type];if(canvas.hidden)return false;
      var reduced=false;try{reduced=!!(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches);}catch(error){}
      if(!state.paused&&!reduced)angle=normalized(angle+delta*.006);
      var heading=angle,key=type+'|'+Math.round(heading*2);
      if(key===lastKey||time-lastTime<1000/MAX_FPS&&type===lastType)return false;
      var ok=draw(canvas,type,{size:options.size||320,headingDeg:heading,tiltDeg:54,mode:'detail'});
      if(ok){lastTime=time;lastKey=key;lastType=type;}return ok;
    },destroy:function(){destroyed=true;if(canvas.parentNode)canvas.parentNode.removeChild(canvas);}};
  }
  window.SkyDeckAircraft3D={marker:marker,draw:draw,createViewer:createViewer,typeInfo:info,createMesh:buildMesh,project:project,reportedHeading:reportedHeading,cacheSize:function(){return frameKeys.length;},requiresOptIn:true};
})(window,document);
