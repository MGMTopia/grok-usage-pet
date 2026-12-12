// Build v0.6.6 from the shipped v0.6.5 pose library. Run from repository root.
// Node animates RGBA cells. Pillow supplies the lossless WebP codec only.
const {execFileSync: run} = require('node:child_process');
const fs = require('node:fs');
const W = 192, H = 208, stride = W * 8, cell = W * H * 4;
const python = process.env.PYTHON || 'python';
function decode(path) {
  return run(python, ['-c', "import sys;from PIL import Image;sys.stdout.buffer.write(Image.open(sys.argv[1]).convert('RGBA').tobytes())", path], {maxBuffer: 16e6});
}
function encode(path, data) {
  run(python, ['-c', "import sys;from PIL import Image;b=sys.stdin.buffer.read();Image.frombytes('RGBA',(1536,len(b)//6144),b).save(sys.argv[1],lossless=True)", path], {input:data});
}
function frame(sheet,r,c) {
  const b = Buffer.alloc(cell);
  for(let y=0;y<H;y++){
    const start = ((r*H+y)*stride+c*W)*4;
    sheet.copy(b,y*W*4,start,start+W*4);
  }
  return b;
}
function put(sheet,r,c,b) {
  for(let y=0;y<H;y++) b.copy(sheet,((r*H+y)*stride+c*W)*4,y*W*4,(y+1)*W*4);
}
function pose(src, map) {
  const result = Buffer.alloc(cell);
  for(let y=0;y<H;y++) for(let x=0;x<W;x++){
    const [u,v] = map(x,y).map(Math.round);
    if(u>=0 && u<W && v>=0 && v<H)
      result.writeUInt32LE(src.readUInt32LE((v*W+u)*4),(y*W+x)*4);
  }
  return result;
}
const ramp = t => Math.max(0, Math.min(1,t));
function bounds(b) {
  let l=W,t=H,r=0,d=0;
  for(let y=0;y<H;y++) for(let x=0;x<W;x++) if(b[(y*W+x)*4+3]){
    l=Math.min(l,x); t=Math.min(t,y); r=Math.max(r,x+1); d=Math.max(d,y+1);
  }
  return [l,t,r,d];
}
function catAtlas(a){
  for(let r of [9,10]) for(let c=0;c<8;c++){
    const b=frame(a,r,c), [l,t,right,d]=bounds(b);
    // Preserve foreshortening as the head dips. Use one scale for both axes.
    const scale=Math.min(182/(right-l),189/(d-t));
    put(a,r,c,pose(b,(x,y)=>[(x-95.5)/scale+(l+right-1)/2,(y-193.5)/scale+d-0.5]));
  }
  for(let r of [1,2]) for(let c=0;c<8;c++){
    const b=frame(a,r,c);
    put(a,r,c,pose(b,(x,y)=>[x,y-34]));
  }
}
for(const id of ['chujiu','crt-crab','original','megumi-kato']){
  const base='skins/'+id+'/', main=base+'spritesheet.webp', extra=base+'motions.webp';
  const a=decode(main), m=decode(extra), key=(r,c)=>frame(a,r,c);
  const idle=key(0,0);
  function anchor(row,col,bottom){
    const b=key(row,col),dy=bottom-bounds(b)[3];
    if(bounds(b)[1]+dy<1 || bottom>=H) throw Error('Clipped cell '+[id,row,col]);
    if(dy) put(a,row,col,pose(b,(x,y)=>[x,y-dy]));
  }
  if(id==='chujiu'){
    // A resting cat folds down to the floor. Keep the fur and tail at native scale.
    for(const [row,count] of [[5,8],[6,6],[7,6],[8,6]])
      for(let c=0;c<count;c++) anchor(row,c,row===5 && c===7 ? 197 : 194);
    // Draw up the hind legs during the hop, without shrinking the head.
    if(bounds(key(4,2))[3]===202)
      put(a,4,2,pose(key(4,2),(x,y)=>[x,y+16*ramp((y-124)/62)]));
    [194,190,186,190,194].forEach((y,i)=>anchor(4,i,y));
    encode(main,a);
  }else if(id==='original'){
    for(let i=0;i<8;i++) anchor(5,i,203);
    anchor(6,4,203);
    encode(main,a);
  }else if(id==='crt-crab' && !bounds(key(4,5))[3]){
    // Preserve the landing compression after a distinct descent pose.
    put(a,4,5,key(4,4));
    put(a,4,4,key(4,3));
    put(a,4,3,key(4,1));
    encode(main,a);
  }
  let peek, settle;
  // Joint influence falls off at each end of a limb. Keep the supporting
  // feet outside the moving regions and sample only the original palette.
  const band=(v,l,r,edge)=>ramp((v-l)/edge)*ramp((r-v)/edge);
  if(id==='chujiu'){
    if(bounds(key(9,0))[3]===175){catAtlas(a);encode(main,a);}
    function cat(src,head,ear,paw,tail,lean){
      return pose(src,(x,y)=>{
        const neck=ramp((148-y)/57)*ramp((148-x)/22);
        const tips=ramp((48-y)/25)*ramp((Math.abs(x-76)-18)/15);
        const plume=ramp((x-129)/25)*ramp((184-y)/45);
        const wrist=band(x,24,82,16)*ramp((y-131)/28);
        return [x-lean*neck-paw*wrist+tail*plume*0.22,
          y+head*neck+ear*tips+tail*plume+Math.abs(paw)*wrist*0.65];
      });
    }
    // Listen with the ears, raise the chin, let the tail follow.
    peek=[[0,0,0,0],[0,3,0,0],[1,5,1,0],[3,4,3,0],[6,3,6,1],
      [8,1,8,2],[7,1,6,2],[6,1,4,2]].map(([h,e,t,x])=>cat(idle,h,e,0,t,x));
    // The first two crouches face left. The loader mirrors these for rightward travel.
    const sit=key(6,1), ground=194-bounds(sit)[3];
    const low=pose(sit,(x,y)=>[x,y-ground]);
    const tucked=key(4,4);
    settle=[cat(low,-6,0,-3,0,-3),cat(low,0,2,0,3,0),
      cat(tucked,-4,0,-4,6,-2),cat(tucked,3,2,-2,9,0),
      cat(idle,-6,0,2,8,1),cat(idle,2,2,1,4,1),cat(idle,1,1,0,1,0),idle];
  } else if(id==='crt-crab'){
    function crab(shell,leg,claw,eye,lit){
      const src=lit?idle:key(0,2);
      return pose(src,(x,y)=>{
        const casing=ramp((158-y)/55),foot=ramp((y-149)/19)*ramp((x-69)/20);
        const pincer=ramp((81-x)/29)*ramp((y-123)/22);
        const stalk=band(x,40,103,12)*band(y,94,139,13);
        return [x-leg*foot+claw*pincer*0.45,
          y+shell*casing+claw*pincer+eye*stalk];
      });
    }
    peek=[[0,0,0,0,1],[0,0,1,1,1],[0,0,2,3,1],[1,0,3,4,0],
      [2,0,3,3,0],[2,0,2,2,1],[1,0,1,1,1],[0,0,0,0,1]].map(v=>crab(...v));
    settle=[[0,5,5,0,1],[-2,3,4,0,1],[-5,1,1,1,1],[-6,0,0,2,0],
      [-3,0,1,1,0],[1,0,2,0,0],[1,0,1,0,1],[0,0,0,0,1]].map(v=>crab(...v));
  } else if(id==='original'){
    function pip(tilt,eyes,sink,spread){
      return pose(idle,(x,y)=>{
        const antenna=ramp((64-y)/37),face=band(y,87,156,17);
        const body=ramp((192-y)/39), belly=band(y,56,188,42);
        return [x+tilt*antenna-(x-96)*spread*belly/75,
          y+eyes*face-sink*body];
      });
    }
    peek=[[0,0,0],[3,0,1],[9,1,2],[17,3,2],[23,6,1],[24,9,0],
      [21,11,0],[18,11,0]].map(([a,e,s])=>pip(a,e,s,0));
    settle=[key(9,4),key(9,3),pip(-6,0,5,3),pip(3,-1,12,7),
      pip(11,0,7,4),pip(6,1,1,1),pip(-3,0,-1,0),idle];
  } else {
    function step(src,bend,lean,hem,hair,heel){
      return pose(src,(x,y)=>{
        const upper=ramp((184-y)/88),skirt=band(y,109,159,17);
        const ends=band(y,38,83,15)*ramp((Math.abs(x-96)-15)/11);
        const shoe=ramp((y-153)/33)*ramp((98-x)/9);
        return [x-lean*upper-hem*skirt-hair*ends+heel*shoe,
          y-bend*upper+heel*shoe*0.5];
      });
    }
    peek=[[0,0,0,0],[1,0,0,0],[2,1,0,-1],[1,2,0,-2],
      [-1,3,1,-1],[-3,3,1,1],[-3,2,0,2],[-2,1,0,1]].map(v=>step(idle,...v,0));
    settle=[step(key(9,4),0,3,-2,-2,6),step(key(9,3),2,3,-3,-2,4),
      step(idle,5,3,-4,-2,3),step(idle,8,2,-2,-2,1),step(idle,6,0,2,0,0),
      step(idle,2,-1,3,2,0),step(idle,-1,0,1,1,0),idle];
  }
  peek.forEach((b,i)=>put(m,0,i,b));
  settle.forEach((b,i)=>put(m,1,i,b));
  encode(extra,m);
}
