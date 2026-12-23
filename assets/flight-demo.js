/* Explicit fictional flight tour. No requests, real identities, or live mutations. */
(function (window) {
  'use strict';
  var NM_METRES=1852, FEET_METRES=.3048, NM_MILES=1.150779448;
  var seedMs=Date.now();
  var samples=[
    {id:'demo-a320',callsign:'DEMO 01',icaoType:'A320',typeName:'Airbus A320',bearing:60,centreNm:12,orbitNm:2,altitudeFt:22000,speedMph:230,direction:1,operator:'Demo Air',origin:'JFK',originCity:'New York',destination:'FLL',destinationCity:'Fort Lauderdale',elapsedMinutes:65,remainingMinutes:100},
    {id:'demo-b738',callsign:'DEMO 02',icaoType:'B738',typeName:'Boeing 737-800',bearing:210,centreNm:16,orbitNm:2,altitudeFt:28000,speedMph:215,direction:-1,operator:'Sample Airways',origin:'ATL',originCity:'Atlanta',destination:'MIA',destinationCity:'Miami',elapsedMinutes:50,remainingMinutes:55},
    {id:'demo-c172',callsign:'DEMO 03',icaoType:'C172',typeName:'Cessna Skyhawk',bearing:315,centreNm:5,orbitNm:1,altitudeFt:7800,speedMph:105,direction:1,operator:'Sample flying club',origin:'BCT',originCity:'Boca Raton',destination:'PBI',destinationCity:'West Palm Beach',elapsedMinutes:12,remainingMinutes:20}
  ];
  function copy(value){var result={};Object.keys(value||{}).forEach(function(key){result[key]=value[key];});return result;}
  function clock(value){return typeof value==='number'&&isFinite(value)?value:Date.now();}
  function iso(value){return new Date(value).toISOString();}
  function angle(value){return (value%360+360)%360;}
  function sample(profiles,nowMs){
    profiles=profiles||{};nowMs=clock(nowMs);
    return samples.map(function(spec,index){
      var profile=copy(profiles[spec.icaoType]),record=profile;
      if(Array.isArray(profile.facts))record.facts=profile.facts.map(function(fact){return fact&&typeof fact==='object'?copy(fact):fact;});
      var bearing=spec.bearing*Math.PI/180;
      // Analytic constant-speed circles about fixed illustrative anchors.
      var speedNmPerSecond=spec.speedMph/NM_MILES/3600;
      var omega=spec.direction*speedNmPerSecond/spec.orbitNm;
      var phase=((nowMs-seedMs)/1000*omega)%(2*Math.PI);
      var east=spec.centreNm*Math.sin(bearing)+spec.orbitNm*Math.cos(phase);
      var north=spec.centreNm*Math.cos(bearing)+spec.orbitNm*Math.sin(phase);
      var velocityEast=-spec.orbitNm*omega*Math.sin(phase),velocityNorth=spec.orbitNm*omega*Math.cos(phase);
      var distanceNm=Math.sqrt(east*east+north*north),observed=iso(nowMs);
      record.id=spec.id;record.callsign=spec.callsign;record.icaoType=spec.icaoType;record.typeName=spec.typeName;
      record.isDemo=true;record.source='Design sample';record.positionKind='simulated';record.viewEligible=true;record.trafficEligible=true;record.isGround=false;
      record.eastNm=east;record.northNm=north;record.rasterEastNm=east;record.rasterNorthNm=north;
      record.groundDistanceNm=distanceNm;record.distanceMi=distanceNm*NM_MILES;
      record.altitudeFt=spec.altitudeFt;record.altitudeSource='Simulated altitude';record.speedMph=spec.speedMph;record.speedKnots=spec.speedMph/NM_MILES;
      record.azimuth=angle(Math.atan2(east,north)*180/Math.PI);record.elevation=Math.atan2(spec.altitudeFt*FEET_METRES,distanceNm*NM_METRES)*180/Math.PI;
      record.trackDeg=angle(Math.atan2(velocityEast,velocityNorth)*180/Math.PI);record.headingDeg=null;record.seenSeconds=0;record.observedAt=observed;
      record.operator={name:spec.operator,isDemo:true,verified:false,quality:'design-demo',matchedAt:observed,fetchedAt:observed,expiresAt:iso(nowMs+180000)};
      record.route={isDemo:true,verified:false,quality:'design-demo',flightId:'demo-trip-'+spec.icaoType.toLowerCase(),flightNumber:'DEMO0'+(index+1),origin:spec.origin,originCity:spec.originCity,destination:spec.destination,destinationCity:spec.destinationCity,matchedAt:observed,fetchedAt:observed,expiresAt:iso(nowMs+180000),departureAt:iso(nowMs-spec.elapsedMinutes*60000),arrivalAt:iso(nowMs+spec.remainingMinutes*60000),departureTimeKind:'scheduledTime',arrivalTimeKind:'scheduledTime'};
      // A type profile must never smuggle a real identity into sample records.
      delete record.hex;delete record.registration;delete record.modeS;
      return record;
    });
  }
  function build(base,profiles,nowMs){
    base=base||{};nowMs=clock(nowMs);var aircraft=sample(profiles,nowMs),result=copy(base),map=copy(base.map);
    map.spotting={ids:aircraft.map(function(a){return a.id;}),heroId:aircraft[0].id,maxAgeSeconds:30,maxCandidates:3,status:'demo',quality:'simulated',isDemo:true};
    result.generatedAt=iso(nowMs);result.aircraft=aircraft;result.map=map;result.demoMode=true;
    result.demo={active:true,type:'flights',label:'SIMULATED FLIGHTS',description:'Fictional positions, sample trips and illustrative times. Aircraft-type facts retain their sources.'};
    return result;
  }
  window.SkyDeckFlightDemo={build:build,sample:sample,seedMs:seedMs};
})(window);
