// Offline only. Node 18+ and ImageMagick 7. Coordinates in the 584 x 390 plate.
// Keep the drawing hand, nock and arrow on one trajectory. The bow, the
// opposite arm, the face and the two string anchors are fixed in world space.
const { execFileSync } = require('node:child_process');
const { resolve } = require('node:path');
const magick = (args,input) => execFileSync('magick', args, {
  cwd:resolve(__dirname,'../assets'),input,maxBuffer:32*1024*1024
});
const w=584,h=390,cell=w*h*4,steps=24;
const original=magick(['rama-archer.webp','-background','#003145','-alpha','remove','-depth','8','rgba:-']);
if(original.length!==cell) throw Error('Expected 584 x 390 archer');
const plate=Buffer.from(original), atlas=Buffer.alloc(cell*(steps+1));
function smooth(lo,hi,x) {
  const v=Math.max(0, Math.min(1,(x-lo)/(hi-lo)));
  return v*v*(3-2*v);
}
const index=(x,y)=>4*(w*y+x);
function sample(src,x,y,k) {
  const i=Math.floor(x),j=Math.floor(y),u=x-i,v=y-j;
  const p=index(i,j)+k;
  return (1-v)*((1-u)*src[p]+u*src[p+4])+v*((1-u)*src[p+4*w]+u*src[p+4*w+4]);
}
const mix=(a,b,t)=>a+(b-a)*t;
const shaftY=x=>175.3-(x-245)*.005;
// Sunlight follows the upper semicircle, well above the eyes.
const glow=Buffer.alloc(cell);
for(let y=0;y<98;y++)for(let x=83;x<335;x++){
  const d=Math.hypot(x-210,y-107),a=Math.atan2(y-107,x-210);
  const v=smooth(44,78,d)*(1-smooth(85,112,d))*(1-smooth(74,98,y));
  glow.set([255,240,138,Math.round(166*v*(.82+.18*Math.cos(a*32)))],index(x,y));
}
magick(['-size','584x390','-depth','8','rgba:-','-define','webp:lossless=true','rama-rays.webp'],glow);
// A smaller, still fan frames the lower edge, behind the animated fronds.
magick(['rama-leaves-upper.webp','-resize','78%','-channel','A','-evaluate','multiply','.72','+channel',
        '-background','none','-gravity','northwest','-extent','584x390+0-227','-define','webp:lossless=true','rama-leaves-backdrop.webp']);
if(process.argv.includes('--lighting'))process.exit(0);
// Trace both painted strands from where they emerge at the fingers.
const stringX=y=>y<175 ? 267+(175-y)*1.203 : 229+(y-196)*1.158-Math.max(0,y-280)*.08;
const strand=y=>(y>=43 && y<=173)||(y>=196 && y<=355);
const sky=[0,49,69];
// A very narrow clean plate underneath the string. At the ornament and
// fabric, interpolate material on either side rather than painting it blue.
for(let y=40;y<363;y++) for(let x=175;x<570;x++) {
  const s=stringX(y), d=x-s, p=index(x,y);
  for(let k=0;k<3;k++) {
    if(strand(y)&&Math.abs(d)<3.6)
      plate[p+k]=mix(sample(original,s-4,y,k),sample(original,s+4,y,k),(d+4)/8);
    if(x>=506 && x<565 && Math.abs(y-shaftY(x))<13) plate[p+k]=sky[k];
  }
}
for (let frame=1;frame<=steps;frame++) {
  const t=frame/steps, pull=24*t;
  for(let y=40;y<360;y++) for(let x=44;x<567;x++) {
    const p=index(x,y);
    // Bent arm follows the draw, with weight falling off across the deltoid.
    const axis=207-(x-85)*.165;
    const arm=smooth(47,74,x)*(1-smooth(245-pull,270-pull,x))
      *smooth(-39,-16,y-axis)*(1-smooth(15,36,y-axis))
      *(1-smooth(192,205,y)*smooth(155,180,x));
    const reach=arm*(.48+.52*smooth(81,202,x+pull));
    const line=stringX(y), delta=(y<175 ? (y-43)/132 : (355-y)/159);
    const side=x-(line-pull*delta);
    const wire=strand(y) && Math.abs(side)<4;
    // Keep the motion mask outside the knuckles, including the sampling fringe.
    const head=x>=496&&x<565&&Math.abs(y-shaftY(x))<13&&(x>=508||y<176);
    const shaft=x>=246-pull&&x<286&&Math.abs(y-shaftY(x))<2.5;
    if(!arm && !wire && !head && !shaft && !(strand(y)&&Math.abs(x-line)<4)) continue;
    for(let k=0;k<3;k++){
      let c=reach ? sample(plate,x+reach*pull,y+reach*t*1.6,k) : plate[p+k];
      if(wire) {
        const ink=(1-smooth(.66,1.72,Math.abs(side)))*smooth(19,22,Math.hypot(x-235,y-229));
        c=mix(c,[255,192,72][k],ink);
      }
      if(shaft) c=mix(c,sample(original,320,shaftY(320)+y-shaftY(x),k),1-smooth(1.6,2.45,Math.abs(y-shaftY(x))));
      if(head && x+pull>=519) c=x+pull<565?original[index(x+pull,y)+k]:sky[k];
      const q=frame*cell+p;
      if((strand(y)&&Math.abs(x-line)<4)||head) atlas[q+3]=255;
      atlas[q+k]=Math.round(mix(original[p+k],c,smooth(0,.14,t)));
      if(Math.abs(atlas[q+k]-original[p+k])>1) atlas[q+3]=255;
    }
  }
}
// First pose is transparent. Padding the motion mask by one source pixel
// limits colour fringing at antialiased edges during the 2:1 reduction.
for(let q=cell;q<atlas.length;q+=4) {
  if(atlas[q+3]!==255)continue;
  for (const offset of [-4,4,-4*w,4*w]){
    const n=q+offset;
    if(!atlas[n+3]) {
      original.copy(atlas,n,n%cell,n%cell+3);
      atlas[n+3]=254;
    }
  }
}
magick(['-size',w+'x'+h*(steps+1),'-depth','8','rgba:-','-resize','50%','-quality','90','-define','webp:method=6','rama-draw.webp'],atlas);
