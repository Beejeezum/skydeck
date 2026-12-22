/* Fictional positions for design review. Never sent to the live aircraft service. */
(function () {
'use strict';
const samples=[
 {id:'demo-01',callsign:'DEMO 01',icaoType:'A320',typeName:'Airbus A320',east:1.10,north:.50,altitudeFt:6500,speedMph:235,trackDeg:235},
 {id:'demo-02',callsign:'DEMO 02',icaoType:'B738',typeName:'Boeing 737-800',east:1.25,north:-.65,altitudeFt:5300,speedMph:215,trackDeg:310},
 {id:'demo-03',callsign:'DEMO 03',icaoType:'C172',typeName:'Cessna Skyhawk',east:.25,north:.20,altitudeFt:11000,speedMph:105,trackDeg:45}
];
function build(base={},profiles={}){
 const aircraft=samples.map(s=>{const nm=Math.hypot(s.east,s.north);return{...(profiles[s.icaoType]||{}),...s,isDemo:true,viewEligible:true,source:'Design demo',seenSeconds:0,rasterEastNm:s.east,rasterNorthNm:s.north,eastNm:s.east,northNm:s.north,distanceMi:nm*1.15077945,groundDistanceNm:nm,azimuth:(Math.atan2(s.east,s.north)*180/Math.PI+360)%360,elevation:Math.atan2(s.altitudeFt*.3048,nm*1852)*180/Math.PI,operator:{name:s.id==='demo-01'?'JetBlue':s.id==='demo-02'?'Southwest':'Private aircraft'},route:s.id==='demo-01'?{isDemo:true,verified:false,origin:'JFK',originName:'New York',destination:'FLL',destinationName:'Fort Lauderdale'}:s.id==='demo-02'?{isDemo:true,verified:false,origin:'BWI',originName:'Baltimore',destination:'FLL',destinationName:'Fort Lauderdale'}:{verified:false}};});
 return{...base,generatedAt:new Date().toISOString(),aircraft,map:{...(base.map||{}),spotting:{ids:aircraft.map(a=>a.id),heroId:aircraft[0].id,maxAgeSeconds:30,maxCandidates:3,status:'demo',quality:'simulated',isDemo:true}},demo:{type:'flights',label:'Sample aircraft positions'}};
}
window.SkyDeckFlightDemo={build};
})();
