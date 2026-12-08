/* Live House V21: True Live, Live Show and isolated browser Simulation. */
(() => {
const T='light.twinkly_', H='light.', STATUS='sensor.twinkly_christmas_show_status';
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const rooms=[['Bedroom','master_bedroom'],['Landing','landing'],['Office','office'],['Lounge','lounge'],['Hall','hall','hall_stairs_lightstrip'],['Kitchen Disco','kitchen_hue_ceiling'],['Bar','bar'],['Loo','downstairs_toilet'],['Front door','front_door_lights','front_door_1','front_door_2'],['Drive','drive_lights','drive_1','drive_2'],['Garage','garage_light']];
const pane=(id,x,y,w,h)=>({id:T+id,d:`M${x} ${y}h${w}v${h}h-${w}Z`,kind:'pane',bounds:[x,y,w,h]});
const customPane=(id,d)=>({id:T+id,d,kind:'pane',bounds:id.endsWith('left')?[460,210,75,150]:[536,210,75,150]});
const panes=[
 customPane('master_bedroom_left','M460 360V255Q463 212 535 210V360Z'),
 customPane('master_bedroom_right','M536 210Q607 212 611 255V360H536Z'),
 pane('landing_pane_1',818,330,25,72),pane('landing_pane_2',850,330,22,72),
 ...Array.from({length:3},(_,i)=>pane('office_left_pane_'+(i+1),1010+i*30,320,23,72)),
 ...Array.from({length:3},(_,i)=>pane('office_right_pane_'+(i+1),1202+i*30,324,23,72)),
 ...Array.from({length:3},(_,i)=>pane('lounge_pane_'+(i+1),487+i*37,492,31,77)),
 ...Array.from({length:4},(_,i)=>pane('bar_pane_'+(i+1),1001+i*30,496,23,57))
];
// Traced approximate silhouettes from the user's front-on photographs. Combined bush controllers are treated as one zone.
const bushes=[
 {name:'Front left',ids:['front_left_bush','front_left_bottom','front_left_top'],d:'M34 728Q29 635 70 566Q85 484 169 480Q241 456 290 518Q321 559 307 671Q326 760 278 807Q218 851 120 832Q38 815 34 728Z'},
 {name:'Back left',ids:['back_left_bush'],d:'M272 668Q271 606 289 564Q276 514 307 483Q295 453 326 430Q353 420 369 453Q371 486 391 514Q415 571 414 671Q402 734 350 742Q290 740 272 668Z'},
 {name:'Back right',ids:['back_right_bush','back_right_bottom','back_right_top'],d:'M546 563Q547 492 589 469Q652 432 706 461Q757 476 766 548L778 631L549 626Z'},
 {name:'Mid right',ids:['mid_right'],d:'M710 572Q752 538 797 555Q838 585 824 654L815 744Q794 772 751 756Z'},
 {name:'Right bush left',ids:['front_right_left_bush'],fallback:'front_right_bush',d:'M232 780Q225 675 254 591Q275 518 302 532Q332 552 352 640Q382 738 370 852Q310 905 247 872Z'},
 {name:'Right bush right',ids:['front_right_right_bush'],fallback:'front_right_bush',d:'M492 797Q486 696 520 618Q543 566 619 558Q747 544 798 606Q842 662 847 784Q856 855 812 884Q757 905 619 894Q554 900 516 874Q495 852 492 797Z'},
 {name:'Light tree',ids:['light_tree'],d:'M438 292L389 793L506 793Z',tree:true}
];
const base=`<defs><linearGradient id="movieRainbow" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stop-color="#ff477e"/><stop offset="25%" stop-color="#ffe65a"/><stop offset="50%" stop-color="#37f8ac"/><stop offset="75%" stop-color="#58b6ff"/><stop offset="100%" stop-color="#e88aff"/></linearGradient>
 <linearGradient id="sky" x2="0" y2="1"><stop stop-color="#101b30"/><stop offset="1" stop-color="#45556a"/></linearGradient>
 <linearGradient id="drive" x2="0" y2="1"><stop stop-color="#41494b"/><stop offset="1" stop-color="#222e36"/></linearGradient>
 <pattern id="brick" width="40" height="20" patternUnits="userSpaceOnUse"><rect width="40" height="20" fill="#593a36"/><path d="M0 0H40M0 10H40M0 0V10M20 10V20" stroke="#8a6251" stroke-opacity=".38" stroke-width="1.2"/></pattern>
 <pattern id="tile" width="24" height="15" patternUnits="userSpaceOnUse"><rect width="24" height="15" fill="#323642"/><path d="M0 0H24M0 7.5H24M12 0V7.5M0 7.5V15" stroke="#777784" stroke-opacity=".25"/></pattern>
 <pattern id="pavers" width="76" height="26" patternUnits="userSpaceOnUse" ><rect width="76" height="26" fill="#756354"/><path d="M0 0H37V12H0ZM38 14H75V26H38Z" fill="#886e5d"/><path d="M0 0H76M0 13H76M0 0V13M38 13V26" stroke="#393737" stroke-width="1.5"/></pattern>
 <pattern id="redGravel" width="25" height="23" patternUnits="userSpaceOnUse"><rect width="25" height="23" fill="#795044"/><path d="M1 2l4 -1 2 3 -4 2ZM12 4l5 -2 2 4 -5 2ZM4 15l3 -4 5 3 -1 4ZM19 16l4 -3 2 5 -5 2Z" fill="#a4765b"/><path d="M8 7l3 1 -1 4 -3 -1ZM16 20l3 -2 3 3 -3 2ZM0 20l3 -2 3 3Z" fill="#543e36"/><circle cx="22" cy="7" r="1.5" fill="#b08469"/></pattern>
 <radialGradient id="bush"><stop stop-color="#3f5840"/><stop offset="1" stop-color="#192f2b"/></radialGradient>
 <radialGradient id="beam"><stop stop-color="#fff9de" stop-opacity=".9"/><stop offset="1" stop-color="#fff9de" stop-opacity="0"/></radialGradient>
 </defs><rect width="1408" height="960" fill="url(#sky)"/>
 <path d="M0 647L1408 593V960H0Z" fill="url(#drive)"/>
 <path d="M0 655L960 636Q960 679 1050 706Q1230 758 1135 846Q1045 924 906 960H0Z" fill="url(#pavers)"/><path d="M960 636Q960 679 1050 706Q1230 758 1135 846Q1045 924 906 960" fill="none" stroke="#85817b" stroke-width="23"/><path d="M960 636Q960 679 1050 706Q1230 758 1135 846Q1045 924 906 960" fill="none" stroke="#4f504f" stroke-width="17"/><path d="M960 636Q960 679 1050 706Q1230 758 1135 846Q1045 924 906 960" fill="none" stroke="#77736d" stroke-width="15" stroke-dasharray="17 2"/>
 <path d="M0 171H204L256 262V688H0Z" fill="#39333b"/><path d="M0 171L201 168 257 264H0Z" fill="url(#tile)"/>
 <path d="M240 282L540 39 817 294V640H240Z" fill="url(#brick)" stroke="#241f25" stroke-width="8"/>
 <path d="M799 299H1350V640H799Z" fill="url(#brick)" stroke="#241f25" stroke-width="7"/>
 <path d="M738 191L1219 207 1373 347 1302 346 1245 279 1191 338 1111 335 1046 261 981 336 927 336 898 304 808 304Z" fill="url(#tile)" stroke="#222630" stroke-width="8"/>
 <path d="M244 282L540 39 824 302" fill="none" stroke="#28282f" stroke-width="18" stroke-linejoin="round"/>
 <g fill="#324d60" stroke="#7892a2" stroke-width="2" opacity=".9"><path d="M752 199L899 200 949 287 837 285Z"/><path d="M902 200L1065 205 1098 247 926 244Z"/><path d="M1068 205L1217 212 1260 252 1100 247Z"/><path d="M802 248L927 247 950 287 838 285Z"/></g>
 <path d="M244 404H798" stroke="#956c58" stroke-width="19" opacity=".55"/>
 <path d="M456 255Q458 207 535 205Q609 205 617 255Z" fill="#1b2935" stroke="#27242a" stroke-width="8"/><rect x="451" y="250" width="169" height="116" rx="2" fill="#19232e" stroke="#29262b" stroke-width="7"/>
 <path d="M459 253H613M536 253V359M491 253V359M580 253V359M535 207V252" stroke="#66544d" stroke-width="5"/>
 <rect x="810" y="321" width="69" height="88" fill="#1b2732" stroke="#24252b" stroke-width="7"/>
 <path d="M984 319L1047 252 1115 319Z" fill="url(#tile)" stroke="#2c292e" stroke-width="7"/><rect x="1001" y="314" width="104" height="88" fill="#17232e" stroke="#29272a" stroke-width="7"/>
 <path d="M1176 321L1240 260 1307 321Z" fill="url(#tile)" stroke="#2c292e" stroke-width="7"/><rect x="1193" y="319" width="102" height="86" fill="#17232e" stroke="#29272a" stroke-width="7"/>
 <path d="M433 483L465 439 596 439 649 482Z" fill="url(#tile)" stroke="#222630" stroke-width="6"/><rect x="464" y="486" width="153" height="105" fill="#1b2834" stroke="#2b2427" stroke-width="6"/>
 <path d="M799 483L805 426H935L950 483Z" fill="url(#tile)" stroke="#2b282d" stroke-width="6"/><path d="M799 483H950" stroke="#353039" stroke-width="8"/>
 <rect x="803" y="490" width="54" height="150" fill="#182630" stroke="#2c262a" stroke-width="6"/><rect x="868" y="499" width="38" height="63" fill="#152330" stroke="#29272c" stroke-width="5"/><rect x="998" y="488" width="118" height="75" fill="#182630" stroke="#29272c" stroke-width="6"/>
 <rect x="1164" y="489" width="155" height="146" rx="2" fill="#263845" stroke="#20252c" stroke-width="7"/><path d="M1178 495V635M1196 495V635M1214 495V635M1232 495V635M1250 495V635M1268 495V635M1286 495V635M1304 495V635" stroke="#65727a" stroke-opacity=".4"/>
 <path d="M1077 327L1167 332 1169 438 1304 489" fill="none" stroke="#30292a" stroke-width="7"/>
 <path d="M814 518v62" stroke="#71808b" stroke-width="4"/><path d="M733 298Q744 292 755 298L751 312Q744 318 737 312Z" fill="#87929d" stroke="#454b53" stroke-width="2"/>
 <path d="M109 760Q116 710 190 687Q279 652 406 658Q600 629 740 664Q780 693 781 762L771 823Q748 851 690 859Q536 873 407 851Q247 838 148 814Q113 802 109 760Z" fill="url(#redGravel)" stroke="#4f3933" stroke-width="12"/><path d="M109 760Q116 710 190 687Q279 652 406 658Q600 629 740 664Q780 693 781 762L771 823Q748 851 690 859Q536 873 407 851Q247 838 148 814Q113 802 109 760Z" fill="none" stroke="#a57d65" stroke-width="7" stroke-dasharray="21 3"/>
 `;
const car=`<g><path d="M975 654L967 613Q978 578 1027 567L1063 551Q1131 544 1193 564L1248 595 1294 613 1314 654 1309 689Q1238 714 1099 697L1026 692Z" fill="#293748" stroke="#7c8a99" stroke-width="3"/><path d="M1027 568L1064 553 1128 553 1188 570 1220 590 1049 589Z" fill="#132332" stroke="#64778a" stroke-width="3"/><path d="M1090 615Q1200 595 1292 625M1099 681Q1213 694 1299 670" fill="none" stroke="#85909b" stroke-opacity=".5" stroke-width="3"/><ellipse cx="1010" cy="676" rx="15" ry="26" fill="#151d26" stroke="#525e68" stroke-width="4"/><ellipse cx="1101" cy="681" rx="17" ry="26" fill="#151d26" stroke="#525e68" stroke-width="4"/><path d="M1111 625Q1135 620 1174 632L1146 641 1111 636Z M1271 629L1303 617 1306 631 1291 639Z" fill="#74818a"/><path d="M1188 645Q1200 641 1212 645L1210 648Q1200 645 1190 648ZM1195 649Q1200 647 1205 649L1200 659Z" fill="#c7cdd2"/></g>`;
function active(s){return s?.state==='on'}
function color(s,def='#83d8ff'){const a=s?.attributes||{},v=a.rgb_color||a.rgbw_color;if(!Array.isArray(v)||v.length<3)return def;let rgb=v.slice(0,3).map(x=>Math.max(0,Math.min(255,Number(x)||0)));if(v.length===4&&v[3])rgb=rgb.map(x=>Math.min(255,x+v[3]));return `rgb(${rgb.join(',')})`;}

const offState={state:'off',attributes:{}};
const previewVariants=[['elf_chase_v3','V3'],['house_chase','V2'],['original','V1'],['countdown','Countdown']];
const defaultHouse={garage:['garage_light'],drive:['drive_lights','drive_1','drive_2'],front_door:['front_door_lights','front_door_1','front_door_2'],lounge:['lounge'],hall:['hall','hall_stairs_lightstrip'],kitchen_disco:['kitchen_hue_ceiling'],downstairs_loo:['downstairs_toilet'],bar:['bar'],office:['office'],landing:['landing'],master_bedroom:['master_bedroom'],drive_1:['drive_1'],drive_2:['drive_2'],front_door_1:['front_door_1'],front_door_2:['front_door_2']};
const fallbackFront=[...panes.map(p=>p.id),...bushes.flatMap(b=>b.ids.map(x=>T+x)),T+'icicles'];
function previewState(plan,time){
 const delay=Number.isFinite(plan.carFlashDelay)?Math.max(0,Math.min(30,plan.carFlashDelay)):5;
 const out={},maps=plan.maps||{},aliases=plan.aliases||{};
 let flashing=false, movie=null;
 for(const [at,cues] of plan.timeline){if(at>time)break;
  for(const cue of cues){
   if(cue.car_flash&&time>=at+delay&&time<at+delay+1.5)flashing=true;
   for(const target of cue.targets){
    if(target.startsWith('house:')){
     if(cue.car_wake||cue.car_flash)continue;
     const key=target.slice(6), raw=plan.house_rooms?.[target];
     const ids=plan.variant==='symphony'?(defaultHouse[key]||[]).map(x=>H+x):raw?(Array.isArray(raw)?raw:[raw]):(defaultHouse[key]||[]).map(x=>H+x);
     for(const id of ids){out[id]=cue.off||cue.brightness===0?offState:{state:'on',attributes:{rgb_color:plan.variant==='elf_chase_v3'?[255,244,220]:cue.rgb||[255,244,220],brightness:cue.brightness??255}};}
     continue;
    }
    let effect=cue.effect||'Solid';
    if(cue.stored_movie){const list=plan.movies?.[target]||[];effect=list.length?list[(cue.movie_index||0)%list.length]:'Movie: Stored movie';}
    if(effect.startsWith('Movie: '))movie=effect;
    else if(target===T+'front'&&cue.off)movie=null;
    let keys=aliases[target];
    if(!keys?.length){if(target===T+'front')keys=fallbackFront;else keys=[target,...panes.filter(p=>p.id.startsWith(target+'_')).map(p=>p.id)];}
    const st=cue.off?offState:{state:'on',attributes:{rgb_color:cue.rgb||cue.fallback_rgb||[255,190,65],brightness:cue.brightness??255,effect,at,target}};
    for(const id of new Set([target,...keys]))out[id]=st;
   }
  }
 }
 // The live show restores house lights after the soundtrack; preview is deliberately dark instead.
 if(time>=plan.duration)for(const id of Object.keys(out))if(!id.startsWith(T))out[id]=offState;
 if(movie)out[T+'front']={state:'on',attributes:{effect:movie}};
 out[STATUS]={state:'SIMULATION',attributes:{variant:plan.variant}};
 return {out,flashing,movie};
}
function afterShowFrame(plan,elapsed,interval=60){
 const frame=previewState(plan,plan.duration),front=T+'front';
 if(!frame.movie||plan.variant==='countdown')return frame;
 const names=[...new Set((plan.movies?.[front]||[]).map(v=>String(v)).filter(Boolean).map(v=>v.startsWith('Movie: ')?v:'Movie: '+v))];
 const order=[frame.movie,...names.filter(n=>n.toLowerCase()!==frame.movie.toLowerCase())];
 const step=Math.floor(Math.max(0,elapsed)/interval),effect=order[step%order.length];
 if(step===0||order.length===1){frame.flashing=false;return frame;}
 const st={state:'on',attributes:{effect,at:plan.duration+step*interval,brightness:255,target:front}};
 for(const id of new Set([front,...(plan.aliases?.[front]||fallbackFront)]))frame.out[id]=st;
 frame.movie=effect;frame.flashing=false;return frame;
}
const hsv=(h,s=1,v=1)=>{h=((h%1)+1)%1;const k=n=>(n+h*6)%6;const f=n=>v-v*s*Math.max(0,Math.min(k(n),4-k(n),1));return [f(5),f(3),f(1)].map(x=>Math.round(x*255));};
const digitSegments={5:'afgcd',4:'fgbc',3:'abgcd',2:'abged',1:'bc'};
const segments={a:[.2,.13,.8,.13],b:[.82,.19,.82,.44],c:[.82,.56,.82,.82],d:[.2,.87,.8,.87],e:[.18,.56,.18,.82],f:[.18,.19,.18,.44],g:[.2,.5,.8,.5]};
function nearSegment(x,y,[x1,y1,x2,y2]){const dx=x2-x1,dy=y2-y1,t=Math.max(0,Math.min(1,((x-x1)*dx+(y-y1)*dy)/(dx*dx+dy*dy)));return Math.hypot(x-x1-t*dx,y-y1-t*dy)<=.105;}
function sampleAsset(asset,elapsed,u,v,bright=1){
 if(!asset)return undefined;
 const ms=((elapsed*1000)%asset.total+asset.total)%asset.total;
 let lo=0,hi=asset.ends.length-1;while(lo<hi){const mid=(lo+hi)>>1;if(ms<asset.ends[mid])hi=mid;else lo=mid+1;}
 const x=Math.round(Math.max(0,Math.min(1,u))*(asset.width-1)),y=Math.round(Math.max(0,Math.min(1,v))*(asset.height-1));
 const k=(lo*asset.width*asset.height+y*asset.width+x)*3;
 const rgb=[0,1,2].map(j=>Math.round(asset.bytes[k+j]*bright));return rgb.some(Boolean)?`rgb(${rgb.join(',')})`:null;
}
function movieKey(name){return name.trim().toLowerCase().replace(/^christmas auror$/,'christmas aurora');}
function decodeAsset(data){
 const {width,height,durations_ms:d}=data;
 if(!Number.isInteger(width)||!Number.isInteger(height)||width<1||height<1||width*height>65536||!Array.isArray(d)||!d.length||d.length>1800||!d.every(v=>Number.isFinite(v)&&v>0&&v<=60000))throw Error('Invalid effect dimensions');
 const length=width*height*3*d.length;if(length>32*1024*1024||typeof data.rgb!=='string'||data.rgb.length!==4*Math.ceil(length/3))throw Error('Invalid effect length');
 const bytes=Uint8Array.from(atob(data.rgb),c=>c.charCodeAt(0));if(bytes.length!==length)throw Error('Invalid frame data');let total=0;const ends=d.map(v=>total+=v);return {width,height,bytes,ends,total};
}
function ledColor(st,map,i,x,y,t,assets,globalXY){
 const exactRgb=st?.attributes?.symphony_rgb;
 if(exactRgb){const k=i*3;if(k+2>=exactRgb.length)return null;const rgb=exactRgb.subarray(k,k+3);return rgb.some(Boolean)?'rgb('+Array.from(rgb).join(',')+')':null;}

 const a=st?.attributes||{},effect=a.effect||'Solid',elapsed=Math.max(0,t-(a.at||0)),bright=(a.brightness??255)/255;
 let rgb=a.rgb_color||[255,190,65],level=bright;
 const exact=(a.target&&a.target!==map?.key?map?.parentDecoded:map?.decoded)?.[effect];
 if(exact){const w=map.width,k=i*w,white=w===4?exact[k]:0,offset=k+(w===4?1:0);const vals=[0,1,2].map(j=>Math.min(255,exact[offset+j]+white));if(!vals.some(Boolean))return null;return 'rgb('+vals.map(v=>Math.round(v*bright)).join(',')+')';}
 const geom=map?.geometry?.[i], uv=map?.controller_xy?.[i]||[x,y];
 if(effect.startsWith('Countdown ')){
   const digit=Number(effect.slice(-1));if(!(digitSegments[digit]||'').split('').some(k=>nearSegment(uv[0],uv[1],segments[k])))return null;rgb=[255,190,65];
 }else if(effect.includes('spiral')||effect==='Double helix'){
   if(geom){const [angle,height]=geom,phase=effect==='Static spiral'?0:(effect==='Falling spiral'?-1:1)*(elapsed%6)/6,arms=effect==='Double helix'?2:1;level*=Math.pow((1+Math.cos(2*Math.PI*arms*(angle-2*height+phase)))/2,8);if(effect==='Rainbow spiral')rgb=hsv(height+phase);}
 }else if(effect.includes('rainbow')){rgb=hsv(effect==='Horizontal rainbow'?x:effect.includes('reversed')?y:1-y);}
 else if(effect.startsWith('Movie: ')){
  const name=effect.slice(7).toLowerCase(),phase=elapsed*.5;
  const asset=assets?.get(movieKey(name));if(asset){const uv=globalXY||[x,y];const u=asset.geometry==='linear'?(map?.controller_xy?.[i]?.[0]??uv[0]):uv[0];return sampleAsset(asset,elapsed,u,uv[1],bright);}
  if(name.includes('eclipse')){rgb=[115,90,255];level*=Math.pow((1+Math.cos(6.28*(x+y-phase)))/2,4);}
  else if(name.includes('updown'))rgb=hsv(y+Math.sin(elapsed*2)*.5);
  else if(name.includes('twinkle')||name.includes('night sky')){rgb=name.includes('night')?[125,185,255]:[255,235,185];level*=.1+.9*Math.pow((1+Math.sin(i*27.13+elapsed*5))/2,9);}
  else if(name.includes('vertical flag'))rgb=[[255,30,20],[250,250,255],[30,90,255]][Math.floor(((x+phase*.3)%1)*3)];
  else if(name.includes('christmas spirit'))rgb=[[255,35,10],[20,255,65],[255,190,50]][Math.floor(((y+phase*.5)%1)*3)];
  else rgb=hsv(x+y+phase);
 }
 if(level<.025)return null;
 return 'rgb('+rgb.map(v=>Math.max(0,Math.min(255,Math.round(v*level)))).join(',')+')';
}
// Match window_chase.py: 320 ms per stop, window route reverses at each end.
const windowRoute=[...['lounge','bar','office_right','office_left','landing'].flatMap((name,i)=>{const n=[3,4,3,3,2][i];return Array.from({length:n},(_,j)=>[T+name+'_pane_'+(i>=2?n-j:j+1)]);}),[T+'master_bedroom_right'],[T+'master_bedroom_left']];
const gardenRoute=[[T+'front_left_top',T+'front_left_bottom'],[T+'light_tree'],[T+'front_right_left_bush'],[T+'front_right_right_bush'],[T+'mid_right'],[T+'back_right_top',T+'back_right_bottom'],[T+'back_left_bush'],...windowRoute.slice(0,7),[T+'icicles'],...windowRoute.slice(7)];
function chaseSelection(effect,elapsed){
 const route=effect==='Window Chase'?windowRoute:effect==='House and Garden Chase'?gardenRoute:null;
 if(!route)return null;
 const period=effect==='Window Chase'?2*route.length-2:route.length;
 const step=Math.floor(Math.max(0,elapsed)/.32)%period;
 return route[effect==='Window Chase'?Math.min(step,period-step):step];
}
function normalizedDots(map,count){
 if(Array.isArray(map?.points)&&map.points.length){const xs=map.points.map(p=>p[0]),ys=map.points.map(p=>p[1]),l=Math.min(...xs),r=Math.max(...xs),b=Math.min(...ys),top=Math.max(...ys);if(r>l&&top>b)return map.points.map(([x,y])=>[(x-l)/(r-l),(top-y)/(top-b)]);}
 const n=count||map?.count||63,cols=Math.max(2,Math.round(n/21));return Array.from({length:n},(_,i)=>[(Math.floor(i/Math.ceil(n/cols))+.5)/cols,((i%Math.ceil(n/cols))+.5)/Math.ceil(n/cols)]);
}

class LiveHouseCard extends HTMLElement{
 setConfig(c){this.config=c||{};this.last='';if(this._hass&&this.isConnected)this.render();}
 getCardSize(){return 9;}
 connectedCallback(){if(!this.shadowRoot)this.attachShadow({mode:'open'});this._fit=()=>this.fitViewport();window.addEventListener('resize',this._fit);window.visualViewport?.addEventListener('resize',this._fit);if(typeof ResizeObserver!=='undefined'){this._observer=new ResizeObserver(this._fit);this._observer.observe(this);}if(this._hass)this.render();this.fitViewport();}
 fitViewport(){if(!this.isConnected||this.config?.fit_to_screen===false)return;const top=Math.max(0,this.getBoundingClientRect().top);const viewport=window.visualViewport?.height||window.innerHeight;const px=Math.max(260,Math.floor(viewport-top-12));const value=px+'px';if(this.style.getPropertyValue('--live-house-height')!==value)this.style.setProperty('--live-house-height',value);}
 
 disconnectedCallback(){this.clearLiveSymphony();if(this._livePlan?.variant==='symphony')this._livePlan=null;this.stopPreview(false);this._liveFrame=null;this._liveHouseIds=null;if(this._exportURL){URL.revokeObjectURL(this._exportURL);this._exportURL=null;}clearTimeout(this._liveTimer);this._liveTimer=null;clearTimeout(this.timer);this.timer=null;this.last='';if(this._fit){window.removeEventListener('resize',this._fit);window.visualViewport?.removeEventListener('resize',this._fit);}this._observer?.disconnect();this._observer=null;}
 set hass(h){this._hass=h;if(this.isConnected)this.render();}
 realState(id){return this._hass?.states[this.config?.entities?.[id]||id]}
 state(id){if(this._previewMode)return this._previewFrame?.out?.[id]||offState;
  if(this._mode==='live-show'&&this._liveFrame&&id.startsWith('light.')){
   if(id.startsWith(T)||this._liveHouseIds?.has(id))return this._liveFrame.out[id]||offState;
  }
  return this.realState(id);
 }
 firstOn(ids){return ids.map(id=>this.state(id)).find(active)}
 initLayout(){
  if(this.shadowRoot.querySelector('.v5layout'))return;
  this.shadowRoot.innerHTML=`<style>
  .v5layout{display:grid;grid-template-columns:minmax(0,1fr) clamp(210px,24vw,285px);gap:10px;align-items:start}.v5visual{min-width:0}.v5controls{box-sizing:border-box;background:#101925;color:#edf3fc;border:1px solid #344357;border-radius:12px;padding:12px;display:flex;flex-direction:column;gap:8px;max-height:var(--live-house-height,calc(100dvh - 100px));overflow:auto;font:14px var(--primary-font-family,system-ui,sans-serif)}.v5controls h3{margin:0;font-size:17px}.v5controls label{display:flex;flex-direction:column;gap:4px;color:#aebed0;font-size:12px}.v5controls button,.v5controls select{box-sizing:border-box;width:100%;min-height:34px;border:1px solid #465a73;border-radius:7px;background:#23344a;color:#edf3fc;font:inherit;padding:6px 8px}.v5controls button{cursor:pointer;font-weight:600}.v5controls button:disabled,.v5controls select:disabled{opacity:.38;cursor:default}.v5controls button[data-action=go]{background:#205d42;border-color:#4aa477;font-size:18px;min-height:46px}.v5controls button[data-action=stop]{background:#722e37;border-color:#a94c55;min-height:40px}.v5controls input{width:100%;accent-color:#85b9f0;margin:3px 0}.v5controls .ctrlstate{font-weight:700;text-transform:uppercase;letter-spacing:.06em;color:#b9d6fc}.v5controls .ctrlnote{font-size:11px;color:#aebed0;line-height:1.35}.v5controls .ctrlerror{color:#ffb3a9;font-size:12px;overflow-wrap:anywhere}.v5controls .pair{display:grid;grid-template-columns:1fr 1fr;gap:5px}.v5controls hr{border:0;border-top:1px solid #344357;width:100%;margin:2px 0}.v5controls [hidden]{display:none!important}@media(max-width:650px){.v5layout{grid-template-columns:minmax(0,1fr)}.v5controls{max-height:none}.v5visual ha-card.fit{height:min(58dvh,var(--live-house-height))}}
  </style><div class="v5layout"><div><div class="v5visual"></div><section data-preview="conservatory-panel" hidden style="padding:12px"><strong>Conservatory · mapped LEDs</strong><canvas data-preview="conservatory-canvas" width="800" height="400" style="width:100%;background:#090d17"></canvas></section></div><aside class="v5controls" aria-label="Christmas show controls"><h3>Show control</h3><label>House display<select data-preview="mode" aria-label="House display mode"><option value="true-live">True Live · real states</option><option value="live-show">Live Show · mapped playback</option><option value="simulation">Simulation · browser only</option></select></label><div data-preview="mode-note" class="ctrlnote"></div><div class="preview-controls" hidden><div class="ctrlstate">SIMULATION ONLY</div><label>Preview programme<select data-preview="programme"><option value="elf_chase_v3">V3</option><option value="house_chase">V2</option><option value="original">V1</option><option value="countdown">Countdown</option><option value="symphony">Symphony</option></select></label><button data-preview="load">Load preview</button><audio data-preview="audio" controls preload="metadata" style="width:100%"></audio><button data-preview="stop">Stop preview</button><button data-preview="export">Export show as video</button><button data-preview="export-cancel" hidden>Cancel video export</button><div data-preview="export-status" class="ctrlnote" aria-live="polite"></div><a data-preview="export-download" hidden style="color:#b9d6fc">Download video</a><hr><button data-preview="library">Load effect library</button><label>Individual effect<select data-preview="effect"></select></label><button data-preview="effectplay">Preview selected effect</button><div data-preview="library-status" class="ctrlnote"></div><hr><label>Display<select data-preview="flourish-display"><option value="front">Front</option><option value="conservatory">Conservatory</option><option value="both">Both displays</option></select></label><label>Conservatory flourish<select data-preview="conservatory-flourish"><option>Random</option><option>Grand illumination</option><option>Candy cane</option><option>Christmas magic</option></select></label><label>Conservatory palette<select data-preview="conservatory-palette"><option>Same as Front</option><option>Random</option><option>Traditional</option><option>Winter</option><option>Royal</option><option>Candy cane</option><option>Northern lights</option><option>Rainbow</option></select></label><label>Conservatory brightness (%)<input data-preview="conservatory-level" type="number" min="1" max="100" value="100"></label><label>Custom flourish<select data-preview="flourish"></select></label><label>Palette<select data-preview="palette"></select></label><label>Brightness (%)<input data-preview="flourish-level" type="number" min="1" max="100" value="100"></label><label>Simulated occupancy<select data-preview="flourish-occupancy"><option value="occupied">Occupied (Twinkly only)</option><option value="away">Unoccupied (include house)</option></select></label><label>Playback<select data-preview="flourish-repeat"><option value="once">Once</option><option value="repeat">Repeat</option><option value="random">Random cycle</option></select></label><button data-preview="flourishplay">Preview flourish on house</button><div data-preview="status" class="ctrlnote" aria-live="polite">No physical devices are controlled.</div><div data-preview="caption" class="ctrlnote"></div></div><div class="live-controls" style="display:flex;flex-direction:column;gap:8px"><div class="ctrlstate" aria-live="polite"></div><label>Programme<select data-role="programme"></select></label><button data-action="performance">Prepare performance</button><div class="pair"><button data-action="quiet">Quiet prep</button><button data-action="silent">Silent prep</button></div><button data-action="go">GO</button><button data-action="stop">Stop / cancel</button><hr><label>Sonos volume <span data-role="volume-label"></span><input type="range" min="0" max="100" step="1" data-role="volume" aria-label="Sonos volume"></label><div class="pair"><button data-action="audio">Audio test</button><button data-action="stopaudio">Stop audio</button></div><div class="ctrlnote" data-role="maintenance"></div><div class="ctrlnote">Quiet / silent rehearsals still use full house lights and may flash Jyggy.</div><div class="ctrlerror" aria-live="polite"></div></div></aside></div>`;
  const panel=this.shadowRoot.querySelector('.v5controls');
  const q=x=>panel.querySelector('[data-preview="'+x+'"]');
  q('mode').onchange=()=>this.setMode(q('mode').value);
  this._mode=this._mode||(['true-live','live-show','simulation'].includes(this.config?.display_mode)?this.config.display_mode:'true-live');
  this._previewMode=this._mode==='simulation';this.updateModeUI();
  q('load').onclick=()=>this.loadPreview();
  q('stop').onclick=()=>this.stopPreview();
  q('export').onclick=()=>this.exportVideo();
  q('export-cancel').onclick=()=>this.cancelVideoExport();
  q('library').onclick=()=>this.loadLibrary();
  q('effectplay').onclick=()=>this.playLibraryEffect();
  q('flourishplay').onclick=()=>this.playHouseFlourish();
  this.populateFlourishes();
  q('programme').onchange=()=>this.stopPreview();
  const audio=q('audio');
  for(const ev of ['play','pause','seeking','seeked','ended','timeupdate'])audio.addEventListener(ev,()=>{if(!this._previewMode||!this._previewPlan)return;if(ev==='seeking'&&this._previewPlan.variant==='symphony'){this._symphonyAdapter?.clear();this._symphonyPending=null;}this.previewTick();});
  audio.addEventListener('error',()=>{if(this._previewMode&&this._previewPlan)q('status').textContent='Audio unavailable. Check soundtrack path and reload.';});
  panel.addEventListener('click',e=>{const button=e.target.closest('button[data-action]');if(button&&!button.disabled)this.controlAction(button.dataset.action);});
  panel.querySelector('[data-role=programme]').addEventListener('change',e=>this.invoke('input_select','select_option',{entity_id:'input_select.christmas_show_programme',option:e.target.value}));
  const volume=panel.querySelector('[data-role=volume]');volume.addEventListener('input',()=>{this._volumeEditing=true;panel.querySelector('[data-role=volume-label]').textContent=volume.value+'%';});volume.addEventListener('change',()=>{this._volumeEditing=false;this.invoke('media_player','volume_set',{entity_id:'media_player.sonos_move',volume_level:Number(volume.value)/100});});volume.addEventListener('blur',()=>{this._volumeEditing=false;});
 }
 controlFlags(){const show=this.realState(STATUS),maintenance=this.realState('switch.twinkly_area_manager_maintenance_mode'),speaker=this.realState('media_player.sonos_move'),programme=this.realState('input_select.christmas_show_programme'),script=this.realState('script.christmas_programme_control');const status=show?.state||'unknown',idle=['idle','finished','expired','error'].includes(status),audioIdle=['idle','paused','standby','off'].includes(speaker?.state),enabled=maintenance?.state==='off',scriptOK=!!script&&!['unknown','unavailable'].includes(script.state),progOK=!!programme&&Array.isArray(programme.attributes?.options)&&programme.attributes.options.includes(programme.state),base=idle&&enabled&&scriptOK&&progOK;return {show,speaker,programme,maintenance,status,allowed:{performance:base&&audioIdle,quiet:base&&audioIdle,silent:base,go:status==='ready'&&enabled,stop:['preparing','ready','starting','running','finished','error','stopping'].includes(status),audio:idle&&scriptOK&&progOK&&audioIdle,stopaudio:idle&&scriptOK&&['playing','paused'].includes(speaker?.state)},select:idle&&!!programme,volume:typeof speaker?.attributes?.volume_level==='number'&&!['preparing','starting','stopping'].includes(status)};}
 updateControls(){if(this._previewMode)return;const f=this.controlFlags(),p=this.shadowRoot.querySelector('.v5controls');if(!p)return;const $=q=>p.querySelector(q);$('.live-controls .ctrlstate').textContent=f.status;const select=$('[data-role=programme]'),options=f.programme?.attributes?.options||[];const optKey=JSON.stringify(options);if(select.dataset.options!==optKey){select.replaceChildren(...options.map(v=>{const o=document.createElement('option');o.value=v;o.textContent=v;return o;}));select.dataset.options=optKey;}if(document.activeElement!==select&&this.shadowRoot.activeElement!==select)select.value=f.programme?.state||'';select.disabled=!f.select||!!this._pending;for(const b of p.querySelectorAll('button[data-action]'))b.disabled=!f.allowed[b.dataset.action]||(b.dataset.action==='stop'?!!this._stopPending:!!this._pending||!!this._stopPending);const vol=$('[data-role=volume]');vol.disabled=!f.volume;if(!this._volumeEditing){const n=f.speaker?.attributes?.volume_level;vol.value=typeof n==='number'?Math.round(n*100):0;$('[data-role=volume-label]').textContent=typeof n==='number'?vol.value+'%':'Unavailable';}$('[data-role=maintenance]').textContent=f.maintenance?.state==='off'?'Maintenance mode off':f.maintenance?.state==='on'?'Maintenance mode ON - show start blocked':'Maintenance state unavailable';$('.ctrlerror').textContent=this._controlError||f.show?.attributes?.last_error||'';}
 async invoke(domain,service,data={}){if(this._previewMode||this._pending)return;this._pending=true;this._controlError='';this.updateControls();try{await this._hass.callService(domain,service,data);}catch(e){this._controlError=String(e?.message||e);}finally{this._pending=false;this.updateControls();}}
 async stopShow(){if(this._previewMode||this._stopPending)return;this._stopPending=true;this._controlError='';this.updateControls();try{await this._hass.callService('twinkly_area_state','stop_christmas_show',{});}catch(e){this._controlError=String(e?.message||e);}finally{this._stopPending=false;this.updateControls();}}
 controlAction(action){if(this._previewMode)return;if(!this.controlFlags().allowed[action])return;if(action==='stop')return this.stopShow();if(this._pending||this._stopPending)return;if(action==='go')return this.invoke('twinkly_area_state','start_prepared_show');const data=action==='audio'?{command:'audio_rehearsal'}:action==='stopaudio'?{command:'stop_audio'}:{command:'prepare',preset:action};return this.invoke('script','christmas_programme_control',data);}

 previewEl(key){return this.shadowRoot?.querySelector('[data-preview="'+key+'"]');}
 updateModeUI(){
  const on=this._mode==='simulation';
  this.shadowRoot.querySelector('.live-controls').hidden=on;
  this.shadowRoot.querySelector('.preview-controls').hidden=!on;
  this.previewEl('mode').value=this._mode;
  this.shadowRoot.querySelector('.preview-controls .ctrlstate').textContent='SIMULATION ONLY';
  this.previewEl('mode-note').textContent=on?'Browser only: no lights, Sonos or car commands.':this._mode==='live-show'?'Mapped reconstruction of the running programme; real controls remain active.':'Actual HA states, simplified panes and bushes; real controls remain active.';
 }
 setMode(mode){
  if(!['true-live','live-show','simulation'].includes(mode)||mode===this._mode||this._videoExport||this._pending||this._stopPending){this.previewEl('mode').value=this._mode;return;}
  if(this._previewMode)this.stopPreview(false);
  clearTimeout(this._liveTimer);this._liveTimer=null;
  this.clearLiveSymphony();if(this._livePlan?.variant==='symphony')this._livePlan=null;this._liveFrame=null;this._liveHouseIds=null;this._liveChase=null;this._liveClock='';
  this._mode=mode;this._previewMode=mode==='simulation';
  this.updateModeUI();this.last='';this.render();
 }
 setPreviewMode(on){this.setMode(on?'simulation':'true-live');}
 stopPreview(redraw=true){
  this.cancelVideoExport();
  clearTimeout(this._flourishTimer);this._flourishTimer=null;this._flourishRunning=false;
  const panel=this.previewEl("conservatory-panel");if(panel)panel.hidden=true;
  this._previewGeneration=(this._previewGeneration||0)+1;
  cancelAnimationFrame(this._previewRAF||0);this._previewRAF=0;
  this._symphonyAdapter?.clear();this._symphonyAdapter=null;this._symphonyPending=null;
  this._previewPlan=null;this._previewFrame=null;this._previewTime=0;this._afterShowStart=null;this._effectStarted=null;this._effectEntry=null;
  const audio=this.previewEl('audio');if(audio){audio.pause();audio.removeAttribute('src');audio.load();}
  const status=this.previewEl('status');if(status)status.textContent='Select a programme, load it, then press Play on the browser audio player.';
  const caption=this.previewEl('caption');if(caption)caption.textContent='';
  if(redraw&&this.isConnected&&this._previewMode){this.last='';this.render();}
 }
 async loadLibrary(){
  if(!this._previewMode)return [];
  const status=this.previewEl('library-status'),generation=this._previewGeneration;
  try{
   const base=new URL(this.config?.preview_effect_base||'/local/twinkly-preview-cache/',location.href);if(base.origin!==location.origin)throw Error('Effect cache must be same-origin');
   if(!base.pathname.endsWith('/'))base.pathname+='/';
   const res=await fetch(new URL('index.json',base),{cache:'no-cache'});if(!res.ok)throw Error('Cache index not installed');const index=await res.json();
   if(index.version!==1||!Array.isArray(index.effects)||index.effects.length>500)throw Error('Invalid effect index');
   if(!this._previewMode||generation!==this._previewGeneration)return [];
   this._effectBase=base;this._effectEntries=index.effects.filter(e=>typeof e.name==='string'&&typeof e.id==='string'&&/^[0-9a-f-]{36}\.json$/.test(e.file)&&e.file===e.id+'.json'&&typeof e.method==='string');
   this._effectAssets=new Map();this._assetsById=new Map();
   const select=this.previewEl('effect');select.replaceChildren(...this._effectEntries.map(e=>{const o=document.createElement('option');o.value=e.id;o.textContent=e.name+' · '+e.method+' · '+e.id.slice(0,8);return o;}));
   status.textContent=`${this._effectEntries.length} cached effects. Original controller frames not available.`;return this._effectEntries;
  }catch(e){if(generation===this._previewGeneration)status.textContent='Effect library unavailable: '+String(e.message||e);return [];}
 }
 async getEffect(entry){
  if(this._assetsById?.has(entry.id))return this._assetsById.get(entry.id);
  const res=await fetch(new URL(entry.file,this._effectBase));if(!res.ok)throw Error('Effect frame cache missing');
  const asset={...decodeAsset(await res.json()),geometry:entry.geometry,method:entry.method};this._assetsById.set(entry.id,asset);return asset;
 }
 async prepareMovieAssets(plan,generation){
  const entries=await this.loadLibrary();if(generation!==this._previewGeneration)return;
  const names=new Set(Object.values(plan.movies||{}).flat().map(v=>movieKey(String(v).replace(/^Movie: /,''))));
  for(const [,cues] of plan.timeline)for(const cue of cues)if(cue.effect?.startsWith('Movie: '))names.add(movieKey(cue.effect.slice(7)));
  for(const name of names){
   if(generation!==this._previewGeneration)return;
   let matches=entries.filter(e=>movieKey(e.name)===name);const selected=this.config?.preview_effect_ids?.[name];if(selected)matches=matches.filter(e=>e.id===selected);
   if(matches.length>1){const flat=matches.filter(e=>e.geometry==='2d');if(flat.length===1)matches=flat;}
   if(matches.length!==1)continue;
   try{const asset=await this.getEffect(matches[0]);if(generation===this._previewGeneration)this._effectAssets.set(name,asset);}catch(e){console.warn('Preview effect unavailable',name);}
  }
 }
 populateFlourishes(){
  const names=['Random','Window pane chase','Bush chase','Grand illumination','Candy cane','Christmas magic','Countdown'];
  const palettes=['Random','Traditional','Winter','Royal','Candy cane','Northern lights','Rainbow'];
  for(const [key,options] of [['flourish',names],['palette',palettes]]){const el=this.previewEl(key);if(el&&!el.options.length)for(const v of options)el.add(new Option(v,v));}
 }
 flourishRoomColor(ids,rgb){
  const visited=new Set(), modes=new Set(['hs','xy','rgb','rgbw','rgbww']);let colour=0,white=0;
  const visit=id=>{if(visited.has(id))return;visited.add(id);const st=this.realState(id),a=st?.attributes;if(!a||['unavailable','unknown'].includes(st.state))return;if(Array.isArray(a.entity_id)&&a.entity_id.length){a.entity_id.forEach(visit);return;}const m=a.supported_color_modes||[];if(m.some(v=>modes.has(v)))colour++;else if(m.length)white++;};
  ids.forEach(visit);const ratio=colour+white?colour/(colour+white):0;return rgb.map((v,i)=>Math.round(v*ratio+[255,177,110][i]*(1-ratio)));
 }
 async playHouseFlourish(){
  if(!this._previewMode||this._videoExport)return;
  if(this.previewEl("flourish-display").value!=="front")return this.playCombinedFlourish();
  const choice=this.previewEl('flourish').value, palette=this.previewEl('palette').value,repeat=this.previewEl('flourish-repeat').value;
  const simulateHouse=this.previewEl('flourish-occupancy').value==='away';
  const brightness=Number(this.previewEl('flourish-level').value),status=this.previewEl('status');
  if(!Number.isInteger(brightness)||brightness<1||brightness>100){status.textContent='Brightness must be 1–100%';return;}
  this.stopPreview();const generation=this._previewGeneration;this._flourishRunning=true;
  const valid=()=>this._previewMode&&this.isConnected&&generation===this._previewGeneration&&this._flourishRunning;
  const pick=(key,prev)=>{const options=Array.from(this.previewEl(key).options,o=>o.value).filter(x=>x!=='Random'&&x!==prev);return options[Math.floor(Math.random()*options.length)];};
  const delay=(fn,ms)=>{this._flourishTimer=setTimeout(()=>{this._flourishTimer=null;if(valid())fn();},ms);};
  try{
   status.textContent='Loading mapped front display…';
   const plan=await this._hass.callWS({type:'twinkly_area_state/show_preview',variant:'elf_chase_v3'});
   if(!valid())return;
   this._previewPlan={...plan,variant:'flourish'};
   let name=choice==='Random'?pick('flourish'):choice,color=palette==='Random'?pick('palette'):palette;
   let start=0;
   const chunk=async()=>{
    if(!valid())return;
    try{
     const data=await this._hass.callWS({type:'twinkly_area_state/flourish_preview',entity_id:this.config?.flourish_front_entity||this.config?.entities?.[T+'front']||T+'front',flourish:name,palette:color,brightness,start,count:10,simulate_house:simulateHouse});
     if(!valid())return;
     if(data.format!=='RGB'||data.fps!==10||data.start!==start||data.frames?.length!==10||!Array.isArray(data.points)||data.points.length>6000||!data.leaf_indices||!Number.isInteger(data.duration)||data.duration<1||data.duration>30)throw Error('Invalid flourish response; update Area Manager');
     const leaves=Object.entries(data.leaf_indices),expected=plan.aliases?.[T+'front']||[];
     if(!expected.length||expected.some(k=>!Object.hasOwn(data.leaf_indices,k))||leaves.some(([k,ids])=>!Array.isArray(ids)||ids.length!==plan.maps?.[k]?.count||ids.some(i=>!Number.isInteger(i)||i<0||i>=data.points.length)))throw Error('Flourish mapping differs from saved house map');
     const used=leaves.flatMap(([,ids])=>ids);if(used.length!==data.points.length||new Set(used).size!==used.length)throw Error('Incomplete or overlapping LED map');
     const frames=data.frames.map(v=>Uint8Array.from(atob(v),c=>c.charCodeAt(0)));
     if(frames.some(f=>f.length!==data.points.length*3))throw Error('Invalid RGB frame');
     if(simulateHouse&&name!=='Bush chase'&&(!Array.isArray(data.house_frames)||data.house_frames.length!==frames.length))throw Error('House choreography unavailable; update Area Manager');
     let i=0;
     const draw=()=>{
      if(!valid())return;
      const bytes=frames[i],out=Object.create(null);
      for(const [key,ids] of leaves){const rgb=new Uint8Array(ids.length*3);ids.forEach((n,j)=>rgb.set(bytes.subarray(n*3,n*3+3),j*3));out[key]={state:rgb.some(Boolean)?'on':'off',attributes:{effect:'Flourish RGB',brightness:255,symphony_rgb:rgb}};}
      for(const cue of data.house_frames?.[i]||[]){for(const target of cue.targets||[]){const ids=(defaultHouse[target.slice(6)]||[]).map(id=>H+id);const rgb=this.flourishRoomColor(ids,cue.rgb||[255,177,110]);for(const id of ids)out[id]=cue.off?offState:{state:'on',attributes:{rgb_color:rgb,brightness:Math.round((cue.brightness??255)*0.5)}};}}
      out[STATUS]={state:'SIMULATION',attributes:{variant:name}};
      this._previewTime=(start+i)/10;this._previewFrame={out,flashing:false,movie:null};this.last='';this.render();
      this.previewEl('caption').textContent=name+' · '+color+' · '+this._previewTime.toFixed(1)+' / '+data.duration+' s';
      i++;if(i<10){delay(draw,100);return;}
      start+=10;if(start<data.duration*10){delay(chunk,100);return;}
      if(repeat==='once'){this._flourishRunning=false;status.textContent='Flourish preview complete';return;}
      start=0;if(repeat==='random'){name=pick('flourish',name);if(palette==='Random')color=pick('palette',color);}delay(chunk,100);
     };
     status.textContent='Front display · exact RGB · '+(simulateHouse?'unoccupied':'occupied')+' · simulation only';draw();
    }catch(e){if(valid()){this._flourishRunning=false;status.textContent='Flourish preview unavailable: '+String(e.message||e);}}
   };await chunk();
  }catch(e){if(valid()){this._flourishRunning=false;status.textContent='Flourish preview unavailable: '+String(e.message||e);}}
 }
 async playCombinedFlourish(){
  if(!this._previewMode||this._videoExport)return;
  const front=this.previewEl('flourish-display').value==='both',house=front&&this.previewEl('flourish-occupancy').value==='away';
  const brightness=Number(this.previewEl('flourish-level').value),conservatoryBrightness=Number(this.previewEl('conservatory-level').value),status=this.previewEl('status'),repeat=this.previewEl('flourish-repeat').value;
  if((front&&(!Number.isInteger(brightness)||brightness<1||brightness>100))||!Number.isInteger(conservatoryBrightness)||conservatoryBrightness<1||conservatoryBrightness>100){status.textContent='Brightness must be 1–100%';return;}
  const pick=key=>{const el=this.previewEl(key),choices=Array.from(el.options,o=>o.value).filter(x=>x!=='Random');return el.value==='Random'?choices[Math.floor(Math.random()*choices.length)]:el.value;};
  this.stopPreview();
  const generation=this._previewGeneration;this._flourishRunning=true;
  const valid=()=>this._previewMode&&this.isConnected&&generation===this._previewGeneration&&this._flourishRunning;
  const canvas=this.previewEl('conservatory-canvas'),ctx=canvas.getContext('2d');
  this.previewEl('conservatory-panel').hidden=false;
  const fail=e=>{if(valid()){this._flourishRunning=false;status.textContent='Combined preview unavailable: '+String(e.message||e);}};
  try{
   status.textContent='Loading mapped previews…';
   const plan=front?await this._hass.callWS({type:'twinkly_area_state/show_preview',variant:'elf_chase_v3'}):null;
   if(!valid())return;
   this._previewPlan={...(plan||{}),variant:'flourish'};
   const makeStreams=()=>{const frontColor=pick('palette'),conservatoryColor=this.previewEl('conservatory-palette').value==='Same as Front'?frontColor:pick('conservatory-palette');return [...(front?[{kind:'front',name:pick('flourish'),palette:frontColor,brightness,entity:this.config?.flourish_front_entity||this.config?.entities?.[T+'front']||T+'front'}]:[]),{kind:'conservatory',name:pick('conservatory-flourish'),palette:conservatoryColor,brightness:conservatoryBrightness,entity:this.config?.flourish_conservatory_entity||T+'conservatory'}];};
   let streams=makeStreams(),start=0;
   const fetchChunk=async stream=>{
    if(stream.duration!=null&&start>=stream.duration*10)return null;
    const data=await this._hass.callWS({type:'twinkly_area_state/flourish_preview',entity_id:stream.entity,flourish:stream.name,palette:stream.palette,brightness:stream.brightness,start,count:10,simulate_house:stream.kind==='front'&&house});
    if(data.format!=='RGB'||data.fps!==10||data.start!==start||data.frames?.length!==10||!Array.isArray(data.points)||!data.points.length||data.points.length>6000||!data.points.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite))||!Number.isInteger(data.duration)||data.duration<1||data.duration>30)throw Error('Invalid mapped preview');
    if(stream.duration!=null&&stream.duration!==data.duration)throw Error('Duration changed');
    stream.duration=data.duration;
    const frames=data.frames.map(v=>Uint8Array.from(atob(v),c=>c.charCodeAt(0)));
    if(frames.some(f=>f.length!==data.points.length*3))throw Error('Invalid RGB frame');
    if(stream.kind==='front'){
     const leaves=Object.entries(data.leaf_indices||{}),expected=plan.aliases?.[T+'front']||[];
     if(!expected.length||expected.some(k=>!Object.hasOwn(data.leaf_indices||{},k))||leaves.some(([k,ids])=>!Array.isArray(ids)||ids.length!==plan.maps?.[k]?.count||ids.some(i=>!Number.isInteger(i)||i<0||i>=data.points.length)))throw Error('Front mapping differs');
     const used=leaves.flatMap(([,ids])=>ids);if(used.length!==data.points.length||new Set(used).size!==used.length)throw Error('Incomplete or overlapping map');
     if(house&&stream.name!=='Bush chase'&&data.house_frames?.length!==10)throw Error('House choreography unavailable');
     return {frames,leaves,houseFrames:data.house_frames};
    }
    const xs=data.points.map(p=>p[0]),ys=data.points.map(p=>p[1]),left=Math.min(...xs),right=Math.max(...xs),bottom=Math.min(...ys),top=Math.max(...ys),scale=Math.min((canvas.width-30)/Math.max(right-left,1e-6),(canvas.height-30)/Math.max(top-bottom,1e-6));
    stream.projected=data.points.map(([x,y])=>[(canvas.width-(right-left)*scale)/2+(x-left)*scale,(canvas.height-(top-bottom)*scale)/2+(top-y)*scale]);
    return {frames};
   };
   const delay=(fn,ms)=>{this._flourishTimer=setTimeout(()=>{this._flourishTimer=null;if(valid())fn();},ms);};
   const chunk=async()=>{
    try{
     const chunks=await Promise.all(streams.map(fetchChunk));if(!valid())return;
     let i=0;
     const draw=()=>{
      if(!valid())return;
      try{
       const out=Object.create(null);
       ctx.fillStyle='#090d17';ctx.fillRect(0,0,canvas.width,canvas.height);
       streams.forEach((stream,k)=>{
        const data=chunks[k],frame=data?.frames[i];if(!frame)return;
        if(stream.kind==='conservatory'){
         stream.projected.forEach(([x,y],n)=>{const r=frame[n*3],g=frame[n*3+1],b=frame[n*3+2];ctx.fillStyle=r||g||b?'rgb('+r+','+g+','+b+')':'#202635';ctx.fillRect(x-1.5,y-1.5,3,3);});return;
        }
        for(const [key,ids] of data.leaves){const rgb=new Uint8Array(ids.length*3);ids.forEach((n,j)=>rgb.set(frame.subarray(n*3,n*3+3),j*3));out[key]={state:rgb.some(Boolean)?'on':'off',attributes:{effect:'Flourish RGB',brightness:255,symphony_rgb:rgb}};}
        for(const cue of data.houseFrames?.[i]||[])for(const target of cue.targets||[]){const ids=(defaultHouse[target.slice(6)]||[]).map(id=>H+id),rgb=this.flourishRoomColor(ids,cue.rgb||[255,177,110]);for(const id of ids)out[id]=cue.off?offState:{state:'on',attributes:{rgb_color:rgb,brightness:Math.round((cue.brightness??255)*.5)}};}
       });
       out[STATUS]={state:'SIMULATION',attributes:{variant:'Combined flourish'}};
       this._previewTime=(start+i)/10;this._previewFrame={out,flashing:false,movie:null};this.last='';this.render();
       this.previewEl('caption').textContent=streams.map(s=>s.kind+': '+s.name+' / '+s.palette+' / '+s.brightness+'%').join(' · ')+' · '+this._previewTime.toFixed(1)+' s';
       if(++i<10){delay(draw,100);return;}
       start+=10;
       if(streams.some(s=>start<s.duration*10)){delay(chunk,100);return;}
       if(repeat==='once'){this._flourishRunning=false;status.textContent='Preview complete';return;}
       start=0;if(repeat==='random')streams=makeStreams();delay(chunk,100);
      }catch(e){fail(e);}
     };
     status.textContent='Mapped LEDs · shared frame clock · simulation only';draw();
    }catch(e){fail(e);}
   };
   await chunk();
  }catch(e){fail(e);}
 }
 async playLibraryEffect(){
  if(!this._previewMode)return;
  const entry=this._effectEntries?.find(e=>e.id===this.previewEl('effect').value);if(!entry)return;
  this.stopPreview();const generation=this._previewGeneration;
  try{const plan=await this._hass.callWS({type:'twinkly_area_state/show_preview',variant:this.previewEl('programme').value==='symphony'?'elf_chase_v3':this.previewEl('programme').value});const asset=await this.getEffect(entry);if(generation!==this._previewGeneration||!this._previewMode)return;
   this._previewPlan=plan;this._effectAssets.set(movieKey(entry.name),asset);this._effectEntry=entry;this._effectStarted=performance.now();this.previewEl('status').textContent=entry.name+' · '+entry.method+' · simulation only';this.previewTick();
  }catch(e){if(generation===this._previewGeneration)this.previewEl('status').textContent='Effect preview unavailable: '+String(e.message||e);}
 }
 async loadPreview(){
  if(!this._previewMode)return;
  this.stopPreview();const generation=this._previewGeneration,variant=this.previewEl('programme').value,status=this.previewEl('status');
  status.textContent='Loading the installed choreography and archived maps…';
  try{
   if(variant==='symphony'){await this.loadSymphony(generation);return;}
   const plan=await this._hass.callWS({type:'twinkly_area_state/show_preview',variant});
   if(!this._previewMode||generation!==this._previewGeneration||!this.isConnected)return;
   if(!Array.isArray(plan.timeline)||!Number.isFinite(plan.duration)||!/^[-\w.]+\.mp3$/i.test(plan.soundtrack?.file||''))throw Error('Invalid preview data');
   for(const [key,map] of Object.entries(plan.maps||{})){map.key=key;const decode=o=>Object.fromEntries(Object.entries(o||{}).map(([k,v])=>[k,Uint8Array.from(atob(v),c=>c.charCodeAt(0))]));map.decoded=decode(map.patterns);map.parentDecoded=decode(map.parent_patterns);}
   await this.prepareMovieAssets(plan,generation);if(generation!==this._previewGeneration||!this._previewMode)return;
   this._previewPlan={...plan,variant,carFlashDelay:this.config?.preview_car_flash_delay};
   const audio=this.previewEl('audio'),base=this.config?.preview_audio_base||'/local/christmas_lights_on/christmas_audio/';
   const url=new URL(base.replace(/\/?$/,'/')+plan.soundtrack.file,location.href);if(url.origin!==location.origin)throw Error('Preview audio must be hosted on this Home Assistant origin');
   audio.src=url.href;audio.load();
   const n=panes.filter(p=>plan.maps?.[p.id]?.points?.length).length;
   status.textContent=`Ready: ${n}/${panes.length} mapped panes. Press Play. ${this._effectAssets?.size||0} cached movie approximations; remaining movies illustrative.`;
   this.previewTick();
  }catch(e){if(generation===this._previewGeneration){this._previewPlan=null;status.textContent='Preview unavailable: '+String(e?.message||e);}}
 }
 async loadSymphony(generation){
  if(typeof globalThis.SymphonyFrameAdapter!=='function')throw Error('Install symphony-frame-adapter.js as a dashboard resource first');
  const [maps,seasons]=await Promise.all([
   this._hass.callWS({type:'twinkly_area_state/show_preview',variant:'elf_chase_v3'}),
   this._hass.callWS({type:'twinkly_area_state/orchestra_seasons',action:'list'})]);
  if(generation!==this._previewGeneration||!this._previewMode||!this.isConnected)return;
  const roles=this.config?.symphony_roles||seasons.profiles?.[seasons.active]?.roles;
  if(!roles||!Object.keys(roles).length)throw Error('Save and activate a Symphony profile or set symphony_roles in the card configuration');
  const adapter=new globalThis.SymphonyFrameAdapter(this._hass,roles,1);
  this._symphonyAdapter=adapter;
  await adapter.prime(0);
  if(generation!==this._previewGeneration||!this._previewMode)return;
  const initial=await adapter.frame(0);
  if(generation!==this._previewGeneration||!this._previewMode)return;
  for(const [key,state] of Object.entries(initial||{}))if(maps.maps?.[key]?.count*3!==state.attributes.symphony_rgb.length)throw Error('House map and Symphony fixture differ: '+key);
  this._previewPlan={...maps,variant:'symphony',timeline:this.config?.symphony_house===false?[]:adapter.houseTimeline,duration:240,soundtrack:{file:'christmas_symphony.mp3'}};
  const audio=this.previewEl('audio'),base=this.config?.preview_audio_base||'/local/christmas_lights_on/christmas_audio/';
  const url=new URL(base.replace(/\/?$/,'/')+'christmas_symphony.mp3',location.href);
  if(url.origin!==location.origin)throw Error('Preview audio must be hosted on this Home Assistant origin');
  audio.src=url.href;audio.load();
  this.previewEl('status').textContent='Symphony ready · exact mapped LED RGB · browser only';
  this.previewTick();
 }
 symphonyFrame(plan,time,out){
  const frame=previewState(plan,time);Object.assign(frame.out,out);
  frame.flashing=this.config?.symphony_guest===true&&[62,237].some(at=>time>=at&&time<at+.35);
  return frame;
 }
 symphonyTick(){
  const audio=this.previewEl('audio'),adapter=this._symphonyAdapter,generation=this._previewGeneration;
  if(!adapter||!audio||this._symphonyPending)return;
  if(this._previewRAF){cancelAnimationFrame(this._previewRAF);this._previewRAF=0;}
  const time=Math.min(240,Math.max(0,audio.currentTime||0));
  const pending=adapter.frame(time);this._symphonyPending=pending;
  pending.then(out=>{
   if(generation!==this._previewGeneration||adapter!==this._symphonyAdapter||this._symphonyPending!==pending||!this._previewMode||!out)return;
   const now=Math.min(240,Math.max(0,audio.currentTime||0));
   // Prefer the exact current buffered frame when audio advanced during the request.
   // Never discard every completed response merely because rendering is slower than 15 fps.
   const current=now<240?adapter.cachedFrame(now):null;
   const displayed=current?now:time;
   const frame=this.symphonyFrame(this._previewPlan,displayed,current||out);
   this._previewTime=displayed;this._previewFrame=frame;this.last='';this.render();
   const lag=Math.max(0,now-displayed);
   this.previewEl('caption').textContent=displayed.toFixed(1)+' / 240 s · Symphony'+(lag>.2?' · buffering '+lag.toFixed(1)+' s':'');
   if(now>=240)this.previewEl('caption').textContent='240 / 240 s · Symphony finished';
  }).catch(e=>{if(generation===this._previewGeneration&&this._symphonyPending===pending){audio.pause();this.previewEl('status').textContent='Symphony preview failed: '+String(e.message||e);}}).finally(()=>{
   if(this._symphonyPending!==pending)return;
   this._symphonyPending=null;
   if(generation===this._previewGeneration&&this._previewMode&&(!audio.paused||Math.floor(Math.min(240,audio.currentTime||0)*15)!==Math.floor(time*15)))
    this._previewRAF=requestAnimationFrame(()=>{this._previewRAF=0;this.previewTick();});
  });
 }
 previewTick(){
  if(this._videoExport||this._flourishRunning||this._previewPlan?.variant==='flourish')return;
  if(!this._previewMode||!this._previewPlan||!this.isConnected)return;
  if(this._previewPlan.variant==='symphony'){this.symphonyTick();return;}
  if(this._effectEntry){const time=(performance.now()-this._effectStarted)/1000,entry=this._effectEntry;this._previewTime=time;const state={state:'on',attributes:{effect:'Movie: '+entry.name,at:0,brightness:255}};const out=Object.fromEntries([...fallbackFront,...(this._previewPlan.aliases?.[T+'front']||[]),T+'front'].map(k=>[k,state]));out[STATUS]={state:'SIMULATION',attributes:{variant:'Effect library'}};this._previewFrame={out,flashing:false,movie:state.attributes.effect};this.previewEl('caption').textContent=entry.name+' · '+entry.method;this.render();if(!this._previewRAF)this._previewRAF=requestAnimationFrame(()=>{this._previewRAF=0;this.previewTick();});return;}
  const audio=this.previewEl('audio');if(!audio)return;
  const plan=this._previewPlan;
  if(audio.ended&&plan.variant!=='countdown'&&previewState(plan,plan.duration).movie){
   const now=performance.now();if(this._afterShowStart==null)this._afterShowStart=now;
   const elapsed=(now-this._afterShowStart)/1000,configured=Number(this.config?.preview_movie_interval??60),interval=Number.isFinite(configured)?Math.max(5,configured):60;
   this._previewTime=plan.duration+elapsed;this._previewFrame=afterShowFrame(plan,elapsed,interval);
   this.previewEl('caption').textContent='Show finished · '+this._previewFrame.movie.replace(/^Movie: /,'')+' · next rotation in '+Math.ceil(interval-elapsed%interval)+'s';
   this.render();if(!this._previewRAF)this._previewRAF=requestAnimationFrame(()=>{this._previewRAF=0;this.previewTick();});return;
  }
  this._afterShowStart=null;
  const time=Math.min(plan.duration,Math.max(0,audio.currentTime||0));
  // Keep animated finale effects moving when an installed soundtrack outlasts the cue sheet.
  const audioTime=Math.max(0,audio.currentTime||0);
  const tail=audioTime>plan.duration&&plan.variant!=='countdown'&&previewState(plan,plan.duration).movie;
  this._previewTime=tail?audioTime:time;this._previewFrame=tail?afterShowFrame(plan,audioTime-plan.duration,60):previewState(plan,time);
  const caption=this._previewPlan.narration?.find(n=>n.at<=time&&time<n.until);
  this.previewEl('caption').textContent=`${Math.floor(time/60)}:${String(Math.floor(time%60)).padStart(2,'0')} / ${Math.floor(this._previewPlan.duration/60)}:${String(Math.floor(this._previewPlan.duration%60)).padStart(2,'0')} · ${caption?.text||''}`;
  if(tail)this.previewEl('caption').textContent='Finale · soundtrack continuing '+(audioTime-plan.duration).toFixed(1)+' s beyond cue sheet';
  this.render();
  if(!audio.paused&&!audio.ended&&!this._previewRAF){this._previewRAF=requestAnimationFrame(()=>{this._previewRAF=0;if(performance.now()-(this._previewLastDraw||0)>=100){this._previewLastDraw=performance.now();this.previewTick();}else if(!audio.paused)this._previewRAF=requestAnimationFrame(()=>{this._previewRAF=0;this.previewTick();});});}
 }
 cancelVideoExport(){
  if(this._videoExport)this._videoExport.cancelled=true;
 }
 async exportVideo(){

  if(!this._previewMode||this._videoExport)return;
  const status=this.previewEl('export-status'),link=this.previewEl('export-download');
  if(!this._previewPlan||this._effectEntry||this._previewPlan.variant==='flourish'){status.textContent='Load a show programme first, then export.';return;}
  const plan=this._previewPlan,audio=this.previewEl('audio'),generation=this._previewGeneration;
  const leaves=plan.aliases?.[T+'front']||[];
  if(!leaves.length||leaves.some(k=>!plan.maps?.[k]?.points?.length)||panes.some(p=>!plan.maps?.[p.id]?.points?.length)){status.textContent='Export requires the complete archived LED map. Reload preview first.';return;}
  const AC=window.AudioContext||window.webkitAudioContext;
  if(!AC||!window.MediaRecorder||!HTMLCanvasElement.prototype.captureStream){status.textContent='Video export needs a supported desktop browser (Edge or Chrome recommended).';return;}
  const job={cancelled:false};this._videoExport=job;
  const controls=[...this.shadowRoot.querySelectorAll('.preview-controls button,.preview-controls select'),this.previewEl('mode')].filter(b=>b&&b!==this.previewEl('export-cancel'));
  const previous=controls.map(b=>b.disabled);controls.forEach(b=>b.disabled=true);this.previewEl('export-cancel').hidden=false;
  link.hidden=true;if(this._exportURL){URL.revokeObjectURL(this._exportURL);this._exportURL=null;}
  let ac,source,stream,recorder,frameURL,finished;const chunks=[];
  const check=()=>{if(job.cancelled||generation!==this._previewGeneration||!this.isConnected||!this._previewMode)throw Error('Export cancelled');if(document.hidden)throw Error('Keep the dashboard tab visible while exporting');};
  try{
   ac=new AC();await ac.resume();check();
   audio.pause();cancelAnimationFrame(this._previewRAF||0);this._previewRAF=0;this._afterShowStart=null;
   status.textContent='Loading soundtrack for recording…';
   const url=new URL(audio.src,location.href);if(url.origin!==location.origin)throw Error('Soundtrack must be same-origin');
   const response=await fetch(url.href);if(!response.ok)throw Error('Soundtrack HTTP '+response.status);
   const buffer=await ac.decodeAudioData(await response.arrayBuffer());check();
   if(!Number.isFinite(buffer.duration)||buffer.duration<=0)throw Error('Empty soundtrack');
   if(plan.variant==='symphony'&&Math.abs(buffer.duration-240)>.15)throw Error('Symphony soundtrack must be four minutes');
   const duration=plan.variant==='symphony'?240:Math.max(plan.duration,buffer.duration),tail=['countdown','symphony'].includes(plan.variant)?0:10,end=duration+tail;
   const canvas=document.createElement('canvas');canvas.width=1920;canvas.height=1080;
   const ctx=canvas.getContext('2d');if(!ctx)throw Error('Canvas unavailable');
   const paint=async time=>{
    check();this._previewTime=time;if(plan.variant==='symphony'){const out=await this._symphonyAdapter.frame(time);check();if(!out)throw Error('Symphony frame unavailable');this._previewFrame=this.symphonyFrame(plan,time,out);this.last='';}else this._previewFrame=time>plan.duration&&plan.variant!=='countdown'?afterShowFrame(plan,time-plan.duration,60):previewState(plan,Math.min(time,plan.duration));this.render();
    const svg=this.shadowRoot.querySelector('svg.stage')?.cloneNode(true);if(!svg)throw Error('House drawing missing');
    svg.setAttribute('width','1920');svg.setAttribute('height','1080');
    const style=document.createElementNS('http://www.w3.org/2000/svg','style');style.textContent='.roomGlow{filter:drop-shadow(0 0 9px #ffeab0)}.lit{filter:drop-shadow(0 0 4px #a5dfff)}';svg.prepend(style);
    frameURL=URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(svg)],{type:'image/svg+xml;charset=utf-8'}));
    try{const image=new Image();image.src=frameURL;await image.decode();check();ctx.fillStyle='#101925';ctx.fillRect(0,0,1920,1080);ctx.drawImage(image,0,0,1920,1080);}finally{URL.revokeObjectURL(frameURL);frameURL=null;}
   };
   await paint(0);check();
   const dest=ac.createMediaStreamDestination();source=ac.createBufferSource();source.buffer=buffer;source.connect(dest);source.connect(ac.destination);
   stream=canvas.captureStream(30);for(const track of dest.stream.getAudioTracks())stream.addTrack(track);
   const mime=['video/mp4;codecs=avc1.42001f,mp4a.40.2','video/webm;codecs=vp9,opus','video/webm;codecs=vp8,opus','video/webm'].find(t=>MediaRecorder.isTypeSupported(t));
   recorder=new MediaRecorder(stream,{...(mime?{mimeType:mime}:{}),videoBitsPerSecond:8000000,audioBitsPerSecond:192000});
   finished=new Promise(resolve=>{recorder.onstop=resolve;});
   let recorderError;recorder.onerror=e=>{recorderError=e.error||Error('Recorder failed');};recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};
   recorder.start(1000);const start=ac.currentTime+.1;source.start(start);
   let lastFrame=-1;
   while(true){check();if(recorderError)throw recorderError;if(recorder.state!=='recording')throw Error('Recorder stopped unexpectedly');const time=Math.max(0,ac.currentTime-start);if(time>=end)break;
    const frame=Math.floor(time*(plan.variant==='symphony'?15:10));if(frame!==lastFrame){await paint(time);lastFrame=frame;status.textContent='Recording '+Math.floor(time)+' / '+Math.ceil(end)+' seconds — keep this tab open.';}
    await new Promise(resolve=>requestAnimationFrame(resolve));
   }
   recorder.stop();await finished;check();if(!chunks.length)throw Error('No recorded video data');
   const type=recorder.mimeType||chunks[0].type||'video/webm',ext=type.includes('mp4')?'mp4':'webm';
   this._exportURL=URL.createObjectURL(new Blob(chunks,{type}));link.href=this._exportURL;link.download='christmas-show-'+plan.variant+'.'+ext;link.textContent='Download video (.'+ext+')';link.hidden=false;status.textContent='Recording complete — '+Math.ceil(end)+' seconds with soundtrack.';
  }catch(e){status.textContent=String(e?.message||e);}
  finally{
   if(recorder&&recorder.state!=='inactive'){recorder.stop();if(finished)await finished;}
   try{source?.stop();}catch(e){}stream?.getTracks().forEach(t=>t.stop());if(frameURL)URL.revokeObjectURL(frameURL);if(ac&&ac.state!=='closed')await ac.close();
   this._videoExport=null;controls.forEach((b,i)=>b.disabled=previous[i]);this.previewEl('export-cancel').hidden=true;
   if(this.isConnected&&this._previewMode&&generation===this._previewGeneration){this.last='';this.previewTick();}
  }
 }
 liveSymphony(){const show=this.realState(STATUS);return show?.state==='running'&&show.attributes?.variant==='symphony'?show.attributes.live_symphony:null;}
 clearLiveSymphony(){this._liveSymphonyAdapter?.clear();this._liveSymphonyAdapter=null;this._liveSymphonyKey=null;this._liveSymphonyPending=null;this._liveSymphonyResult=null;}
 liveSymphonyKey(meta){return JSON.stringify([meta.epoch,meta.season,meta.roles,meta.brightness_pct,meta.house_enabled,meta.house_brightness_pct,meta.audio,meta.offset_ms]);}
 liveSymphonyTime(meta){
  if(!Number.isFinite(meta.epoch)||!Number.isFinite(meta.offset_ms))return null;
  if(!meta.audio)return Math.max(0,Math.min(240,Date.now()/1000-meta.epoch));
  const speaker=this.realState('media_player.sonos_move'),a=speaker?.attributes||{};
  let matches=false;try{matches=decodeURIComponent(new URL(a.media_content_id||'',location.href).pathname.split('/').pop())==='christmas_symphony.mp3';}catch{}
  const stamp=Date.parse(a.media_position_updated_at||'');
  if(!matches||speaker.state!=='playing'||!Number.isFinite(a.media_position)||!Number.isFinite(stamp))return null;
  return Math.max(0,Math.min(240,a.media_position+Math.max(0,(Date.now()-stamp)/1000)-meta.offset_ms/1000));
 }
 syncLiveSymphony(meta){
  const key=this.liveSymphonyKey(meta),time=this.liveSymphonyTime(meta),plan=this._livePlan;
  if(!Number.isFinite(time)||!plan||plan.variant!=='symphony'||plan.session!==key)return;
  const adapter=this._liveSymphonyAdapter;
  if(!adapter||this._liveSymphonyKey!==key)return;
  const current=time>=240?{}:adapter.cachedFrame(time);
  const result=current?{time,out:current}:this._liveSymphonyResult;
  if(result&&Math.abs(time-result.time)<=.5){
   const frame=previewState(plan,result.time);Object.assign(frame.out,result.out);
   // Reconstructed house brightness uses the selected rehearsal cap.
   for(const [id,state] of Object.entries(frame.out))if(id.startsWith('light.')&&!id.startsWith(T)&&state.state==='on')frame.out[id]={...state,attributes:{...state.attributes,brightness:Math.round((state.attributes.brightness??255)*meta.house_brightness_pct/100)}};
   this._liveFrame=frame;this._liveTime=result.time;
   this._liveHouseIds=new Set(plan.targets.filter(k=>k.startsWith('house:')).flatMap(k=>(defaultHouse[k.slice(6)]||[]).map(x=>H+x)));
   this._liveClock=meta.audio?'Symphony · Sonos · intended output':'Symphony · rehearsal clock · intended output';
  }
  if(time<240&&!this._liveSymphonyPending){
   const pending=adapter.frame(time);this._liveSymphonyPending=pending;
   pending.then(out=>{if(this._liveSymphonyAdapter===adapter&&this._liveSymphonyPending===pending&&out)this._liveSymphonyResult={time,out};})
    .catch(e=>{if(this._liveSymphonyAdapter===adapter){this._liveError=String(e.message||e);this._liveSymphonyResult=null;this._liveRetry=Date.now()+3000;}})
    .finally(()=>{if(this._liveSymphonyPending===pending)this._liveSymphonyPending=null;});
  }
 }
 liveVariant(){const a=this.realState(STATUS)?.attributes||{};return a.variant==='symphony'&&this.realState(STATUS)?.state==='running'?'symphony':a.programme==='countdown'?'countdown':previewVariants.some(([v])=>v===a.variant)?a.variant:'elf_chase_v3';}
 async loadLiveMaps(){
  const variant=this.liveVariant(),meta=this.liveSymphony(),session=meta?this.liveSymphonyKey(meta):null;
  if(variant!=='symphony'&&this._liveSymphonyAdapter)this.clearLiveSymphony();
  if(variant==='symphony'&&!meta)return;
  if(this._mode!=='live-show'||this._liveLoading||(this._livePlan?.variant===variant&&(variant!=='symphony'||this._livePlan.session===session))||!this._hass||!this.isConnected||(this._liveRetryVariant===variant&&Date.now()<(this._liveRetry||0)))return;
  this._liveLoading=true;
  try{
   const plan=await this._hass.callWS({type:'twinkly_area_state/show_preview',variant:variant==='symphony'?'elf_chase_v3':variant});
   if(variant==='symphony'){
    if(this._mode!=='live-show'||!this.liveSymphony()||this.liveSymphonyKey(this.liveSymphony())!==session)return;
    this.clearLiveSymphony();
    const adapter=new globalThis.SymphonyFrameAdapter(this._hass,meta.roles,meta.brightness_pct/100);
    this._liveSymphonyAdapter=adapter;this._liveSymphonyKey=session;
    const time=this.liveSymphonyTime(meta);await adapter.prime(Number.isFinite(time)?Math.min(239,time):0);
    if(this._mode!=='live-show'||this._liveSymphonyAdapter!==adapter||!this.liveSymphony()||this.liveSymphonyKey(this.liveSymphony())!==session)return;
    const out=await adapter.frame(Number.isFinite(time)?Math.min(239,time):0);
    if(this._liveSymphonyAdapter!==adapter||this._mode!=='live-show'||!this.liveSymphony()||this.liveSymphonyKey(this.liveSymphony())!==session)return;
    for(const [id,state] of Object.entries(out||{}))if(plan.maps?.[id]?.count*3!==state.attributes.symphony_rgb.length)throw Error('Live Symphony map differs: '+id);
    plan.variant='symphony';plan.session=session;plan.duration=240;plan.timeline=meta.house_enabled?adapter.houseTimeline:[];
    plan.targets=[...new Set(plan.timeline.flatMap(([,cues])=>cues.flatMap(c=>c.targets)))];
    this._livePlan=plan;this._liveAssets=new Map();this._liveError='';return;
   }
   plan.variant=variant;plan.carFlashDelay=this.config?.preview_car_flash_delay;
   if(!Array.isArray(plan.timeline)||!Number.isFinite(plan.duration))throw Error('Invalid show timeline');
   if(!plan.maps||!panes.every(p=>plan.maps[p.id]?.points?.length)||!(plan.aliases?.[T+'front']||[]).length)throw Error('Incomplete archived LED map');
   for(const [key,map] of Object.entries(plan.maps)){map.key=key;const decode=o=>Object.fromEntries(Object.entries(o||{}).map(([k,v])=>[k,Uint8Array.from(atob(v),c=>c.charCodeAt(0))]));map.decoded=decode(map.patterns);map.parentDecoded=decode(map.parent_patterns);}
   this._livePlan=plan;this._liveAssets=new Map();this._liveError='';this.last='';if(this.isConnected&&!this._previewMode)this.render();
   try{
    const base=new URL(this.config?.preview_effect_base||'/local/twinkly-preview-cache/',location.href);if(base.origin!==location.origin)throw Error('Cache must be same-origin');if(!base.pathname.endsWith('/'))base.pathname+='/';
    const res=await fetch(new URL('index.json',base));if(!res.ok)throw Error('No cache index');const index=await res.json();if(index.version!==1||!Array.isArray(index.effects)||index.effects.length>500)throw Error('Invalid cache');
    const names=new Set(Object.values(plan.movies||{}).flat().map(n=>movieKey(String(n).replace(/^Movie: /,''))));
    for(const name of names){let matches=index.effects.filter(e=>typeof e.name==='string'&&movieKey(e.name)===name&&/^[0-9a-f-]{36}\.json$/.test(e.file)&&e.file===e.id+'.json');const selected=this.config?.preview_effect_ids?.[name];if(selected)matches=matches.filter(e=>e.id===selected);if(matches.length>1){const flat=matches.filter(e=>e.geometry==='2d');if(flat.length===1)matches=flat;}if(matches.length!==1)continue;try{const e=matches[0],r=await fetch(new URL(e.file,base));if(r.ok)this._liveAssets.set(name,{...decodeAsset(await r.json()),geometry:e.geometry,method:e.method});}catch{}}
   }catch(e){this._liveError='Cached movies unavailable; illustrative effects only';}
  }catch(e){this._liveError=String(e.message||e);this._liveRetryVariant=variant;this._liveRetry=Date.now()+30000;}
  finally{this._liveLoading=false;this.last='';if(this.isConnected&&!this._previewMode)this.render();}
 }
 syncLiveFrame(){
  this._liveFrame=null;this._liveHouseIds=null;this._liveClock='';
  if(this._mode!=='live-show')return;
  if(this.liveVariant()==='symphony'){const meta=this.liveSymphony();if(meta&&Date.now()>=(this._liveRetry||0))this.syncLiveSymphony(meta);return;}
  const plan=this._livePlan,show=this.realState(STATUS);
  if(!plan||plan.variant!==this.liveVariant()||show?.state!=='running')return;
  const speaker=this.realState('media_player.sonos_move'),a=speaker?.attributes||{};
  let matches=false;
  try{matches=decodeURIComponent(new URL(a.media_content_id||'',location.href).pathname.split('/').pop())===plan.soundtrack.file;}catch{}
  let time;
  if(matches&&['playing','paused'].includes(speaker.state)&&typeof a.media_position==='number'&&Number.isFinite(a.media_position)){
   const stamp=Date.parse(a.media_position_updated_at||'');
   if(speaker.state==='paused'||Number.isFinite(stamp)){
    time=a.media_position+(speaker.state==='playing'?Math.max(0,(Date.now()-stamp)/1000):0);
    this._liveClock='Sonos soundtrack position';
   }
  }
  // If no soundtrack position is reported (e.g. silent rehearsal), use the
  // actual HA state renderer rather than inventing an exact show clock.
  if(!Number.isFinite(time))return;
  const rawOffset=Number(this.config?.live_show_offset_ms||0);
  const offset=Number.isFinite(rawOffset)?Math.max(-2000,Math.min(2000,rawOffset))/1000:0;
  this._liveTime=Math.max(0,Math.min(plan.duration,time-offset));
  this._liveFrame=previewState(plan,this._liveTime);
  this._liveHouseIds=new Set((plan.targets||[]).filter(k=>k.startsWith('house:')).flatMap(k=>{
   const raw=plan.house_rooms?.[k];return raw?(Array.isArray(raw)?raw:[raw]):(defaultHouse[k.slice(6)]||[]).map(x=>H+x);
  }));
 }
 mappedPlan(){return this._previewMode?this._previewPlan:this._mode==='live-show'&&this._livePlan?.variant===this.liveVariant()&&(this.liveVariant()!=='symphony'||this._liveFrame)?this._livePlan:null;}
 mappedTime(){return this._previewMode?this._previewTime||0:this._liveFrame?this._liveTime:Date.now()/1000;}
 mappedAssets(){return this._previewMode?this._effectAssets:this._liveAssets;}
 mappedState(id){
  if(this._previewMode||this._liveFrame)return this.state(id);
  const plan=this._livePlan,own=this.state(id),front=this.state(T+'front');
  const chase=this._liveChase;
  if(chase && plan?.maps?.[id]){
   const selected=chaseSelection(chase.effect,(performance.now()-chase.started)/1000);
   if(selected){if(!selected.includes(id))return offState;
    const a=front.attributes||{},local=own?.attributes||{};
    return {state:'on',attributes:{...a,rgb_color:local.rgb_color||a.rgb_color||[255,190,65],effect:'Solid',target:id,at:0}};
   }
  }
  const parents=Object.entries(plan?.aliases||{}).filter(([k,v])=>k!==id&&k!==T+'front'&&v.includes(id)).map(([k])=>[k,this.state(k)]);
  const candidates=[[id,own],...parents];if(active(front)&&/^Movie: /i.test(front.attributes?.effect||''))candidates.push([T+'front',front]);
  if(active(front)&&/^Movie: /i.test(front.attributes?.effect||'')&&(plan?.aliases?.[T+'front']||[]).includes(id))return {...front,attributes:{...front.attributes,target:T+'front',at:(Date.parse(front.last_updated||front.last_changed)||Date.now())/1000}};
  const known=candidates.filter(([k,v])=>['on','off'].includes(v?.state));
  const stamp=v=>Date.parse(v?.last_updated||v?.last_changed||'')||0;
  known.sort((a,b)=>stamp(b[1])-stamp(a[1]));const [target,st]=known[0]||[id,own];if(!st)return st;
  return {...st,attributes:{...st.attributes,target,at:(stamp(st)||Date.now())/1000}};
 }
 syncLiveChase(front){
  const effect=active(front)?front.attributes?.effect:null;
  if(!chaseSelection(effect,0)){this._liveChase=null;return;}
  if(this._liveChase?.effect!==effect){
   const stamp=Date.parse(front.last_updated||front.last_changed||'');
   const age=Number.isFinite(stamp)?Math.max(0,Date.now()-stamp):0;
   this._liveChase={effect,started:performance.now()-age};
  }
 }
 liveTick(){
  if(this._liveTimer||this._mode!=='live-show'||!this.isConnected)return;
  this._liveTimer=setTimeout(()=>{this._liveTimer=null;if(this.isConnected&&this._mode==='live-show')this.render();},this._liveChase?33:100);
 }
 previewMappedZone(ids,d,bounds){
  const plan=this.mappedPlan();if(!plan)return '';
  const keys=[...new Set(ids.flatMap(id=>plan.aliases?.[id]?.length?plan.aliases[id]:[id]))];
  const available=keys.filter(k=>plan.maps?.[k]?.points?.length);
  if(!available.length)return null;
  const [x,y,w,h]=bounds,clip='zone'+ids[0].replace(/[^a-z0-9]/g,'');
  const dots=available.map((key,k)=>{const map=plan.maps[key],st=this.mappedState(key);if(!active(st))return '';
    const points=normalizedDots(map);return points.map(([u,v],i)=>{const offset=available.length>1?(k+v)/available.length:v;const tree=key===T+'light_tree';const yy=tree?Math.min(.995,Math.max(.015,offset)):offset;const xx=tree?438+yy*(-49+117*(.03+.94*u)):x+u*w;const cy=y+yy*h;const c=ledColor(st,map,i,u,v,this.mappedTime(),this.mappedAssets(),[xx/1408,cy/960]);return c?`<circle cx="${xx.toFixed(1)}" cy="${cy.toFixed(1)}" r="2.5" fill="${c}"/>`:'';}).join('');}).join('');
  return `<g><clipPath id="${clip}"><path d="${d}"/></clipPath><g clip-path="url(#${clip})">${dots}</g></g>`;
 }
 previewPane(p,st,roomOn){
  const map=this.mappedPlan()?.maps?.[p.id],pts=normalizedDots(map,map?.count||((p.id.includes('master_bedroom'))?105:p.id.includes('landing')?(p.id.endsWith('1')?126:84):p.id.includes('bar')?([42,63,63,42][Number(p.id.slice(-1))-1]):p.id.endsWith('2')?84:63)),[x,y,w,h]=p.bounds;
  const id='pv'+p.id.replace(/[^a-z0-9]/g,'');
  const dots=active(st)?pts.map(([u,v],i)=>{const c=ledColor(st,map,i,u,v,this.mappedTime(),this.mappedAssets(),[(x+u*w)/1408,(y+v*h)/960]);const arch=p.id.includes('master_bedroom')?45*Math.pow(p.id.endsWith('left')?1-u:u,2):0;return c?`<circle cx="${(x+2+u*(w-4)).toFixed(1)}" cy="${(y+2+arch+v*(h-4-arch)).toFixed(1)}" r="1.9" fill="${c}"/>`:'';}).join(''):'';
  return `<g><title>${esc(p.id)} · ${map?.source||'estimated strands'} · ${pts.length} LEDs</title><path d="${p.d}" fill="${roomOn?'transparent':'#13212f'}" stroke="#35454a"/><clipPath id="${id}"><path d="${p.d}"/></clipPath><g clip-path="url(#${id})">${dots}</g></g>`;
 }

 render(){
 this.initLayout();this.updateControls();if(this._mode==='live-show'){this.loadLiveMaps();this.syncLiveFrame();this.liveTick();}const mapped=!!this.mappedPlan();
 const fit=this.config?.fit_to_screen!==false;const scale=typeof this.config?.image_scale==='number'&&Number.isFinite(this.config.image_scale)?Math.min(1,Math.max(.25,this.config.image_scale)):1;
 const s=id=>this.state(id),front=s(T+'front'),show=s(STATUS),flash=s('button.jyggy_flash_lights');
 if(this._mode==='live-show'&&!this._liveFrame)this.syncLiveChase(front);else this._liveChase=null;
 const movie=/^Movie:/i.test(front?.attributes?.effect||'')&&front?.state!=='unavailable'&&front?.state!=='unknown'&&front?.state!=='off';
 const age=Date.now()-Date.parse(flash?.state||''),flashing=this._previewMode?!!this._previewFrame?.flashing:this._liveFrame?!!this._liveFrame.flashing:age>=0&&age<6000;
 if(!this._previewMode&&flashing&&!this.timer)this.timer=setTimeout(()=>{this.timer=null;this.render()},Math.max(30,6000-age+20));
 const R=Object.fromEntries(rooms.map(([name,...ids])=>[name,this.firstOn(ids.map(id=>H+id))]));
 const roomKnown=Object.fromEntries(rooms.map(([name,...ids])=>[name,ids.some(id=>['on','off'].includes(s(H+id)?.state))]));
 const paneStates=panes.map(p=>mapped?this.mappedState(p.id):s(p.id));
 const bushStates=bushes.map(b=>{const ids=b.ids.map(id=>T+id),present=(mapped?ids.flatMap(id=>this.mappedPlan().aliases?.[id]||[id]).map(id=>this.mappedState(id)):ids.map(s)).filter(v=>['on','off'].includes(v?.state));return present.find(active)||present[0]||(b.fallback?s(T+b.fallback):null)});
 const ic=mapped?this.mappedState(T+'icicles'):s(T+'icicles');
 const signature=JSON.stringify([this._mode,this._liveClock,mapped?Math.floor(this.mappedTime()*(this._liveChase&&!this._previewMode?30:10)):null,Object.values(R).map(v=>[v?.state,v?.attributes?.rgb_color,v?.attributes?.brightness]),roomKnown,paneStates.map(v=>[v?.state,color(v)]),bushStates.map(v=>[v?.state,color(v)]),ic?.state,color(ic),movie,front?.attributes?.effect,show?.state,show?.attributes?.variant,flashing,flash?.state,...['drive_1','drive_2','front_door_1','front_door_2'].map(id=>s(H+id)?.state)]);if(signature===this.last)return;this.last=signature;
 const glow=(d,st,kind='pane',roomOn=false)=>{const c=movie&&!mapped?'url(#movieRainbow)':color(st),on=!mapped&&(active(st)||movie),unknown=!['on','off'].includes(st?.state);return `<path d="${d}" fill="${on?c:kind==='bush'?'url(#bush)':roomOn?'#ffe4a7':'#13212f'}" fill-opacity="${on?kind==='bush'?(movie?'.82':'.46'):(movie?'1':'.74'):roomOn?'0':'1'}" stroke="${on?c:unknown?'#718096':'#35454a'}" stroke-width="${on?3:1.5}" ${unknown&&!movie?'stroke-dasharray="5 4"':''} class="${movie&&mapped?'movie':on?'lit':''}"/>`};
 const windowRoom=(name,d)=>R[name]?`<path d="${d}" fill="${color(R[name],'#fff0bf')}" fill-opacity="${(this._previewMode&&['symphony','flourish'].includes(this._previewPlan?.variant)||this._mode==='live-show'&&this._liveFrame&&this._livePlan?.variant==='symphony')?(.92*Math.max(0,Math.min(255,R[name].attributes?.brightness??255))/255).toFixed(3):'.92'}" stroke="#ffe8af" stroke-width="4" class="roomGlow"/>`:'';
 const roomWindows=windowRoom('Bedroom','M456 362V255Q461 205 535 203Q609 205 615 255V362Z')+windowRoom('Landing','M815 326H874V405H815Z')+windowRoom('Office','M1004 316H1101V398H1004Z M1198 320H1290V401H1198Z')+windowRoom('Lounge','M473 490H614V581H473Z')+windowRoom('Bar','M1000 493H1112V564H1000Z')+windowRoom('Kitchen Disco','M811 512H825V584H811Z')+windowRoom('Hall','M811 512H825V584H811Z')+windowRoom('Loo','M871 502H903V559H871Z');
 const garageGlow=R.Garage?`<g aria-label="Garage light"><title>Garage light</title><path d="M1168 492H1315" fill="none" stroke="#fff3d4" stroke-width="6" stroke-linecap="round" class="roomGlow"/><path d="M1168 494V632M1315 494V632" fill="none" stroke="#fff3d4" stroke-width="2.5" stroke-opacity=".42" stroke-linecap="round" class="roomGlow"/></g>`:'';
 const windowPanes=panes.map((p,i)=>mapped?this.previewPane(p,paneStates[i],!!R[p.id.includes('master_bedroom')?'Bedroom':p.id.includes('landing')?'Landing':p.id.includes('office')?'Office':p.id.includes('lounge')?'Lounge':'Bar']):`<g><title>${esc(p.id)}: ${movie?'movie (simulated)':esc(paneStates[i]?.state||'unknown')}</title>${glow(p.d,paneStates[i],'pane',!!R[p.id.includes('master_bedroom')?'Bedroom':p.id.includes('landing')?'Landing':p.id.includes('office')?'Office':p.id.includes('lounge')?'Lounge':'Bar'])}</g>`).join('');
 // Generate a stable dot field clipped to each physical silhouette. Dots indicate on, not exact LEDs.
 const plants=bushes.map((b,i)=>{const st=bushStates[i],on=active(st)||movie,c=movie?'#ceb7ff':color(st);const mappedZone=mapped?this.previewMappedZone(b.ids.map(id=>T+id),b.d,[[30,460,290,390],[270,420,145,325],[545,430,240,205],[710,538,130,235],[225,515,160,390],[490,540,370,370],[388,292,118,501]][i]):null;const dots=mapped&&mappedZone===null&&on?Array.from({length:480},(_,j)=>{const x=22+840*((Math.sin((j+1)*127.1+i*19.7)*43758.5453)%1+1)%840,y=287+620*((Math.sin((j+1)*311.7+i*31.9)*17431.157)%1+1)%620;return `<circle cx="${x}" cy="${y}" r="${movie?4.5:3.3}" fill="${movie?['#ff577b','#ffe66d','#4efcba','#69baff','#f59cff'][j%5]:c}"/>`}).join(''):'';return `<g><title>${esc(b.name)}: ${movie?'movie (simulated)':esc(st?.state||'unknown')}</title><clipPath id="b${i}"><path d="${b.d}"/></clipPath>${b.tree?`<path d="${b.d}" fill="none" stroke="${on?c:'#3c4850'}" stroke-width="2"/>`:glow(b.d,st,'bush')}<g clip-path="url(#b${i})" class="${mapped?'':'lit'}">${mappedZone||dots}</g></g>`}).join('');
 const icicles=(mapped?this.previewMappedZone([T+'icicles'],'M806 471H1120V510H806Z',[806,471,314,39]):null)??Array.from({length:35},(_,i)=>{const x=806+i*8.9,y=474+(i%4)*3;return `<path d="M${x} 471v${10+(i%4)*7}" stroke="${active(ic)||movie?movie?['#ff577b','#ffe66d','#4efcba','#69baff','#f59cff'][i%5]:color(ic):'#263c45'}" stroke-width="3" class="${movie?'movie':active(ic)?'lit':''}"/>`}).join('');
 const wallLamp=(x,y,up,down)=>`<g><defs><linearGradient id="up${x}" x1="0" y1="1" x2="0" y2="0"><stop stop-color="#ffdf9a" stop-opacity=".96"/><stop offset="1" stop-color="#ffae55" stop-opacity="0"/></linearGradient><linearGradient id="down${x}" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#ffdf9a" stop-opacity=".96"/><stop offset="1" stop-color="#ffae55" stop-opacity="0"/></linearGradient></defs>${up?`<path d="M${x-7} ${y-6}L${x-47} ${y-88}H${x+47}L${x+7} ${y-6}Z" fill="url(#up${x})"/>`:''}${down?`<path d="M${x-7} ${y+6}L${x-47} ${y+88}H${x+47}L${x+7} ${y+6}Z" fill="url(#down${x})"/>`:''}<rect x="${x-8}" y="${y-10}" width="16" height="20" rx="3" fill="#41464b" stroke="#85898a" stroke-width="1.5"/><rect x="${x-6}" y="${y-10}" width="12" height="3" fill="${up?'#fff2c0':'#60646a'}"/><rect x="${x-6}" y="${y+7}" width="12" height="3" fill="${down?'#fff2c0':'#60646a'}"/></g>`;
 const indicators=rooms.map(([name])=>`<div class="chip ${R[name]?'on':!roomKnown[name]?'unknown':''}"><i></i>${esc(name)}</div>`).join('');
 const activeRooms=Object.keys(R).filter(k=>R[k]);
 const fairyCount=paneStates.filter(active).length+bushStates.filter(active).length+(active(ic)?1:0);
 this.shadowRoot.querySelector('.v5visual').innerHTML=`<style>:host{display:block}ha-card{overflow:hidden;background:#101925;color:#edf3fc;border:1px solid #344357;font-family:var(--primary-font-family,system-ui,sans-serif)}.head{padding:16px 18px 10px;display:flex;gap:12px;align-items:center;justify-content:space-between;flex-wrap:wrap}h2{margin:0;font-size:21px}.status{font-size:13px;color:#b9cce1;text-transform:uppercase}.stage{display:block;width:100%;height:auto;transform:scale(${scale});transform-origin:center}.fit{box-sizing:border-box;display:flex;flex-direction:column;height:var(--live-house-height,calc(100dvh - 100px));min-height:260px}.fit .head,.fit .chips,.fit .foot{flex:0 0 auto}.fit .stage{flex:1 1 0;min-height:0;height:0;width:100%;align-self:center}.fit .head{padding:9px 14px 5px}.fit .chips{padding:6px 12px;gap:5px}.fit .chip{padding:4px 8px}.fit .foot{padding:0 12px 8px}.fit .info{margin-bottom:2px}.lit{filter:drop-shadow(0 0 4px #a5dfff)}.roomGlow{filter:drop-shadow(0 0 9px #ffeab0)}.movie{animation:pulse 2.4s linear infinite;filter:drop-shadow(0 0 8px #a58cff)}@keyframes pulse{0%{opacity:.82;filter:hue-rotate(0deg) drop-shadow(0 0 7px #f8bcff)}50%{opacity:1;filter:hue-rotate(180deg) drop-shadow(0 0 10px #c6f8ff)}100%{opacity:.82;filter:hue-rotate(360deg) drop-shadow(0 0 7px #f8bcff)}}@media(prefers-reduced-motion:reduce){.movie{animation:none}}.chips{padding:12px 16px;display:flex;gap:7px;flex-wrap:wrap}.chip{border:1px solid #425065;background:#192536;color:#9aafc5;padding:7px 10px;border-radius:7px;font-size:12px;display:flex;gap:6px;align-items:center}.chip i{width:8px;height:8px;border-radius:50%;background:#56667a}.chip.on{color:#fff2cc;background:#473a28;border-color:#dbc28a}.chip.on i{background:#ffedab;box-shadow:0 0 9px #ffdb7a}.chip.unknown{border-style:dashed}.foot{padding:0 16px 15px;font-size:12px;color:#aebed0;line-height:1.5}.info{font-size:14px;color:#e5edf7;margin-bottom:6px}</style><ha-card class="${fit?'fit':''}"><div class="head"><h2>${esc(this._previewMode?'Virtual Christmas House':this.config.title||'Live Christmas House')}</h2><span class="status">${this._previewMode?'SIMULATION':this._mode==='live-show'?'LIVE SHOW':'TRUE LIVE'} · ${esc(show?.state||'unknown')} ${movie?' · Movie playing':''}</span></div><svg class="stage" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1408 960" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Photo-referenced live house frontage">${base}${roomWindows}${garageGlow}${windowPanes}${icicles}${wallLamp(797,516,active(s(H+'front_door_1')),active(s(H+'front_door_2')))}${wallLamp(1142,524,active(s(H+'drive_1')),active(s(H+'drive_2')))}${car}${flashing?'<ellipse cx="1140" cy="632" rx="68" ry="32" fill="url(#beam)"/><ellipse cx="1296" cy="628" rx="58" ry="29" fill="url(#beam)"/>':''}${plants}<path d="M445 666Q449 570 480 530Q501 506 519 556L554 745Q526 790 479 774Z" fill="url(#bush)" stroke="#324b38" opacity=".94"/><text x="1190" y="731" text-anchor="middle" fill="#d4dfed" font-size="15">Jyggy${flashing?(this._previewMode||this._liveFrame?' · simulated headlights':' · flash command'):''}</text></svg><div class="chips">${indicators}</div><div class="foot"><div class="info">Rooms lit: ${esc(activeRooms.join(', ')||'None')} · ${movie?'Movie: '+esc(front.attributes.effect)+(mapped?' (mapped effect approximation)':' (simulated glow)'):fairyCount+' fairy-light zones on'}</div>${this._previewMode?'SIMULATION ONLY · Browser audio · archived LED maps where available · cached effect imagery mapped to house projection · no physical commands':(this._mode==='true-live'?'TRUE LIVE · Actual HA states · whole panes and bushes · movie glow illustrative · car flash command only.':mapped?(this._liveFrame?'LIVE SHOW · '+esc(this._liveClock)+' · planned cues reconstructed on archived LED positions · not proof of physical response. ':'LIVE SHOW · no matched running audio clock; showing mapped HA states · not LED telemetry. ')+esc(this._liveError||''):'LIVE SHOW · archived maps loading/unavailable: '+esc(this._liveError||'loading')+' · schematic fallback only')}</div></ha-card>`;
 if(fit)this.fitViewport();
 }
}
if(!customElements.get('live-house-card'))customElements.define('live-house-card',LiveHouseCard);window.customCards=window.customCards||[];if(!window.customCards.some(c=>c.type==='live-house-card'))window.customCards.push({type:'live-house-card',name:'Live Christmas House',description:'Photo-referenced real-time frontage'});
})();