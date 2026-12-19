// Run: node docs/art/motion-parity/build.cjs megumi-kato
// Existing character keys supply all face angles. The neck pivots above the
// ribbon, arms swing from the shoulders and the landing foot stays planted.
module.exports=function({key,pose,band,ramp,run,python,base}){
  const idle=key(0,0), smile=key(0,1);
  const looks=Array.from({length:16},(_,i)=>key(9+(i>>3),i%8));
  const smooth=t=>ramp(t)**2*(3-2*ramp(t));
  const turn=(src,{dx=0,dy=0,tilt=0,eyes=0,lift=0,hair=0,hips=0,hem=0,
                   bend=0,sleeve=0,step=0,side=1}={})=>pose(src,(x,y)=>{
    const head=1-smooth((y-68)/13),torso=1-smooth((y-112)/65);
    const face=band(x,68,124,13)*band(y,27,74,16);
    const tips=band(y,32,80,14)*smooth((Math.abs(x-96)-16)/12);
    const skirt=band(y,110,155+bend,14);
    const cuff=band(y,82,140+bend,18)*smooth((Math.abs(x-96)-14)/10);
    const swing=((96-x)*side>0 ? 1 : 0)*smooth((y-151-bend)/36);
    const leg=smooth((y-144-bend)/42);
    const cx=x-96,cy=y-74;
    const u=x-(dx-tilt*cy)*head-eyes*face-hair*tips-hips*torso
      -hem*skirt-sleeve*cuff+step*swing*side;
    const v=y-(dy+tilt*cx)*head+lift*face-bend*(1-leg)
      +step*swing*.58+Math.abs(sleeve)*cuff*.6;
    if(y>155+bend && swing>0 && (u-96)*side>=0) return [-1,-1];
    return [u,v];
  });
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
      const k=j<3 ? -1 : j===3 && oblique ? middle[i] : i;
      const flip=j===3 && i>=11 && i<=14;
      const idx=flip?(i===11?6:1):k;
      const t=[.02,.16,.41,.73,.95,1][j];
      const offset=k<0?0:(flip?97-centers[idx]:centers[idx]-95),drop=k<0?0:tops[idx]-5;
      seq.push(turn(k<0?idle:flip?mirrored[idx]:looks[k],{
        dx:(centers[i]-95)*t-offset+x*[0,1,4,1,0,0][j],
        dy:(tops[i]-5)*t-drop+[0,0,-1,0,-1,0][j],
        tilt:x*[0,.025,.044,.026,.009,0][j],
        eyes:x*[1,2,4,1,0,0][j],lift:up*[1,3,5,-3,-1,0][j]-(oblique && idx===1 && j===3?5:0),
        hair:x*[0,-1,-1,-1,2,1][j],hips:x*[0,0,1,2,1,0][j],
        hem:x*[0,0,0,-1,-1,0][j],sleeve:x*[0,0,-1,-1,0,0][j]
      }));
    }
    seq.push(looks[i]);return seq;
  }
  function stop(side){
    const right=side>0;
    // Contact, weight transfer, trailing toe gathers, and a soft blink.
    // The head settles before the hair and skirt finish returning.
    return [
      turn(looks[right?4:12],{side,step:14,hips:4*side,bend:1,hem:-3*side,sleeve:-3*side,hair:-3*side,dy:right?-2:-9}),
      turn(looks[right?3:13],{side,step:10,hips:5*side,bend:5,hem:-3*side,sleeve:-2*side,hair:-3*side,dy:right?0:-9}),
      turn(idle,{side,eyes:4*side,dx:2*side,tilt:.045*side,step:6,hips:4*side,bend:7,hem:-2*side,sleeve:-1*side,hair:-2*side,dy:2}),
      turn(smile,{side,step:1,hips:2*side,bend:6,dx:3*side,tilt:.055*side,hem:3*side,sleeve:2*side,hair:side}),
      turn(smile,{side,hips:side,bend:3,dx:2*side,tilt:.037*side,hem:2*side,sleeve:2*side,hair:2*side}),
      turn(idle,{side,dy:-1,tilt:.016*side,hem:2*side,sleeve:side,hair:side}),
      turn(idle,{dy:-1}),idle
    ];
  }
  const rows=looks.map((_,i)=>gaze(i).slice(1,-1));
  rows.push(stop(-1).slice(0,6));
  const pixels=Buffer.concat(rows.flatMap(row=>Array.from({length:208},(_,y)=>
    Buffer.concat(row.map(b=>b.subarray(y*768,(y+1)*768))))));
  run(python,['-c',"from PIL import Image;import sys;Image.frombytes('RGBA',(1152,3536),sys.stdin.buffer.read()).save(sys.argv[1],lossless=True)",base+'turns.webp'],{input:pixels});
  return {peek:gaze(0),settle:stop(1)};
};
