// Run: node docs/art/motion-parity/build.cjs megumi-kato
// Existing character keys supply all face angles. The neck pivots above the
// ribbon, arms swing from the shoulders and the landing foot stays planted.
module.exports=function({key,pose,band,ramp,run,python,base}){
  const idle=key(0,0), smile=key(0,1);
  const looks=Array.from({length:16},(_,i)=>key(9+(i>>3),i%8));
  const smooth=t=>ramp(t)**2*(3-2*ramp(t));
  // The lower body comes from a standing key, never from the head/arm warp.
  // Keep the support legs rigid. Only the outer fabric can trail the torso.
  function turn(src,{dx=0,dy=0,tilt=0,eyes=0,lift=0,hair=0,lean=0,hem=0,
                     bend=0,sleeve=0,stance=idle}={}){
    const map=(x,y)=>{
      const head=1-smooth((y-68)/13), torso=1-smooth((y-79)/46);
      const face=band(x,68,124,13)*band(y,27,74,16);
      const tips=band(y,32,80,14)*smooth((Math.abs(x-96)-16)/12);
      const cuff=band(y,88,129,18)*smooth((Math.abs(x-96)-14)/10);
      const u=x-(dx-tilt*(y-74))*head-eyes*face-hair*tips-lean*torso-sleeve*cuff;
      const v=y-(dy+tilt*(x-96))*head+lift*face-bend*torso;
      return [u,v];
    };
    const upper=pose(src,map);
    if(src!==stance){
      // Keep the neckline, sleeves and waist on the same standing key.
      const torso=pose(stance,(x,y)=>{
        const weight=1-smooth((y-79)/46);
        const cuff=band(y,88,129,18)*smooth((Math.abs(x-96)-14)/10);
        return [x-lean*weight-sleeve*cuff,y-bend*weight];
      });
      const collar=(76+bend)*192*4;
      torso.copy(upper,collar,collar);
    }
    const lower=hem ? pose(stance,(x,y)=>{
      const fabric=band(y,131,147,6)*smooth((Math.abs(x-96)-20)/9);
      return [x-hem*fabric,y];
    }) : stance;
    const seam=131*192*4;
    lower.copy(upper,seam,seam);
    return upper;
  }
  // Angles are clockwise from noon. The first movement is a saccade,
  // followed by a small chin arc, then a delayed bob of the hair ends.
  const middle=[0,1,1,1,1,6,6,7,8,9,10,10,10,15,15,15];
  const mirrored=looks.map(b=>pose(b,(x,y)=>[191-x,y]));
  const tops=[5,5,5,7,8,13,17,23,15,16,17,17,17,17,17,17];
  const centers=[95,88,88,87,89,91,93,95,95,96,96,98,99,101,102,102];
  function gaze(i){
    const angle=i*Math.PI/8,x=Math.sin(angle),up=Math.cos(angle);
    const seq=[idle];
    for(let j=0;j<6;j++){
      const oblique=Math.abs(x)>.64;
      const k=j<3 ? -1 : j===3 && oblique && i<=4 ? middle[i] : i;
      const flip=j===3 && i>=12 && i<=14;
      const idx=flip?1:k;
      const t=[.02,.16,.41,.73,.95,1][j];
      const offset=k<0?0:(flip?97-centers[idx]:centers[idx]-95),drop=k<0?0:tops[idx]-5;
      seq.push(turn(k<0?idle:flip?mirrored[idx]:looks[k],{
        dx:(centers[i]-95)*t-offset+x*[0,1,4,1,0,0][j],
        dy:(tops[i]-5)*t-drop+[0,0,-1,0,-1,0][j],
        tilt:x*[0,.025,.044,.026,.009,0][j],
        eyes:x*[1,2,4,1,0,0][j],lift:up*[1,3,5,-3,-1,0][j]-(oblique && idx===1 && j===3?5:0),
        hair:x*[0,-1,-1,-1,2,1][j],lean:x*[0,0,1,1,1,0][j],
        stance:k===i && !flip ? looks[i] : idle,sleeve:x*[0,0,-1,-1,0,0][j]
      }));
    }
    seq.push(looks[i]);return seq;
  }
  function stop(side){
    const right=side>0;
    // Finish the stride in a planted stance. The shoulders absorb the stop,
    // then the outer pleats settle by at most two pixels.
    return [
      turn(looks[right?4:12],{lean:2*side,hem:-side,sleeve:-2*side,hair:-2*side,dy:right?-2:-9}),
      turn(looks[right?3:13],{lean:2*side,bend:1,hem:-2*side,sleeve:-side,hair:-2*side,dy:right?0:-9}),
      turn(idle,{eyes:3*side,dx:2*side,tilt:.04*side,lean:side,bend:3,hem:-side,hair:-side,dy:1}),
      turn(smile,{bend:3,dx:2*side,tilt:.045*side,sleeve:side,hair:side}),
      turn(smile,{bend:2,dx:side,tilt:.025*side,hem:side,sleeve:side,hair:side}),
      turn(idle,{tilt:.016*side,hair:side}),
      turn(idle,{dy:-1}),idle
    ];
  }
  const rows=looks.map((_,i)=>gaze(i).slice(1,-1));
  // Coming to rest from the left starts on the left gaze's own frames. Raising
  // that head over the standing torso cut the hair ends flat at the collar.
  // Only the legs stay on the standing key: the feet remain planted.
  const planted=b=>{const out=Buffer.from(b),seam=147*192*4;idle.copy(out,seam,seam);return out;};
  const left=gaze(12);
  rows.push([planted(left[6]),planted(left[5]),...stop(-1).slice(2,6)]);
  const pixels=Buffer.concat(rows.flatMap(row=>Array.from({length:208},(_,y)=>
    Buffer.concat(row.map(b=>b.subarray(y*768,(y+1)*768))))));
  run(python,['-c',"from PIL import Image;import sys;Image.frombytes('RGBA',(1152,3536),sys.stdin.buffer.read()).save(sys.argv[1],lossless=True)",base+'turns.webp'],{input:pixels});
  return {peek:gaze(0),settle:stop(1)};
};
