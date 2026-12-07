/* CAD empty-view drafting animation. No dependencies. */
(() => {
  "use strict";
  const TAU = Math.PI * 2;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  const $ = id => document.getElementById(id);
  let canvas, ctx, width = 1, height = 1, dpr = 1, raf = 0, last = 0, time = 0;
  let mode = "idle", progress = 0, phase = 0, shapeIndex = 0, visible = false;
  let ink = "#667085", accent = "#d94f0a", muted = "#667085", resizeObserver, intersectionObserver, themeObserver;

  const circle = (r, z, steps = 48) => Array.from({length: steps + 1}, (_, i) => [r * Math.cos(i / steps * TAU), r * Math.sin(i / steps * TAU), z]);
  const line = (a, b) => [a, b];
  const polygon = (points, z) => [...points, points[0]].map(([x,y]) => [x,y,z]);
  const extrude = (points, z0, z1) => [
    polygon(points,z0), polygon(points,z1),
    ...points.map(([x,y]) => [[x,y,z0],[x,y,z1]])
  ];
  const rect = (w,h) => [[-w/2,-h/2],[w/2,-h/2],[w/2,h/2],[-w/2,h/2]];
  const gear = (teeth,r1,r2) => {
    const p = TAU/(teeth*4), out=[];
    for(let i=0;i<teeth;i++) [[r1,0],[r2,.18],[r2,.52],[r1,.7]].forEach(([r,f])=>{
      const a=(i+f)*TAU/teeth; out.push([r*Math.cos(a),r*Math.sin(a)]);
    });
    return out;
  };
  const shapes = [
    [...extrude(rect(92,58),0,13), circle(8,13), circle(8,13)],
    [circle(43,0),circle(43,12),line([0,0,0],[0,0,12]),circle(15,12),circle(9,0)],
    [...extrude(gear(12,34,42),0,12),circle(9,12)],
    [...extrude([[0,0],[76,0],[76,13],[13,13],[13,58],[0,58]],0,28)],
    [...extrude(Array.from({length:6},(_,i)=>[17*Math.cos(i*TAU/6),17*Math.sin(i*TAU/6)]),20,31),circle(7,0),circle(7,20)]
  ];

  function palette(){
    const root=getComputedStyle(document.documentElement);
    const view=$("view"), panel=view?getComputedStyle(view):root;
    ink=root.getPropertyValue("--text").trim()||ink;
    accent=root.getPropertyValue("--accent").trim()||accent;
    muted=root.getPropertyValue("--muted").trim()||muted;
    return panel.getPropertyValue("--vp1").trim()||"transparent";
  }
  function resize(){
    if(!canvas||!ctx)return;
    const r=canvas.getBoundingClientRect();
    width=Math.max(1,r.width); height=Math.max(1,r.height);
    dpr=Math.min(window.devicePixelRatio||1,2);
    canvas.width=Math.round(width*dpr); canvas.height=Math.round(height*dpr);
    ctx.setTransform(dpr,0,0,dpr,0,0);
    draw();
  }
  function project(p, scale, cx, cy, yaw){
    const c=Math.cos(yaw),s=Math.sin(yaw),x=p[0]*c-p[1]*s,y=p[0]*s+p[1]*c;
    return [cx+(x-y)*.866*scale,cy+(x+y)*.5*scale-p[2]*scale];
  }
  function draw(){
    if(!ctx)return;
    ctx.clearRect(0,0,width,height);
    const paths=shapes[shapeIndex], yaw=.55+time*.12;
    const scale=Math.min(width,height)*.0038, cx=width/2, cy=height*.44;
    const bg=palette();
    // Subtle isometric construction grid.
    ctx.save();ctx.strokeStyle=ink;ctx.lineWidth=1;
    for(let i=-5;i<=5;i++){
      ctx.globalAlpha=.07;
      let a=project([i*18,-90,-12],scale,cx,cy,yaw),b=project([i*18,90,-12],scale,cx,cy,yaw);
      ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.stroke();
      a=project([-90,i*18,-12],scale,cx,cy,yaw);b=project([90,i*18,-12],scale,cx,cy,yaw);
      ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.stroke();
    }
    // Working scan highlight.
    if(mode==="working"){
      const x=((time*.55)%1.5-.25)*width, beam=ctx.createLinearGradient(x,0,x+width*.22,0);
      beam.addColorStop(0,"transparent");beam.addColorStop(.5,accent);beam.addColorStop(1,"transparent");
      ctx.globalAlpha=.09;ctx.fillStyle=beam;ctx.fillRect(x,0,width,height);
    }
    let total=0;
    const projected=paths.map(path=>{
      const pts=path.map(p=>project(p,scale,cx,cy,yaw));
      for(let i=1;i<pts.length;i++)total+=Math.hypot(pts[i][0]-pts[i-1][0],pts[i][1]-pts[i-1][1]);
      return pts;
    });
    const reveal=phase===0?progress:1;
    let remaining=total*reveal, tip=null;
    ctx.beginPath();
    for(const pts of projected){
      if(remaining<=0)break;
      ctx.moveTo(...pts[0]);
      for(let i=1;i<pts.length;i++){
        const a=pts[i-1],b=pts[i],len=Math.hypot(b[0]-a[0],b[1]-a[1]);
        if(remaining>=len){ctx.lineTo(...b);remaining-=len;tip=b;}
        else{const f=len?remaining/len:0;tip=[a[0]+(b[0]-a[0])*f,a[1]+(b[1]-a[1])*f];ctx.lineTo(...tip);remaining=0;break;}
      }
    }
    ctx.strokeStyle=accent;ctx.lineWidth=4;ctx.globalAlpha=.15;ctx.stroke();
    ctx.strokeStyle=ink;ctx.lineWidth=1.45;ctx.globalAlpha=.88;ctx.stroke();
    if(tip&&phase===0){
      ctx.beginPath();ctx.arc(tip[0],tip[1],4,0,TAU);ctx.fillStyle=accent;ctx.globalAlpha=.9;ctx.fill();
    }
    if(phase===1){
      ctx.globalAlpha=.9;ctx.strokeStyle=accent;ctx.fillStyle=accent;ctx.lineWidth=1;
      const y=height*.78;
      ctx.beginPath();ctx.moveTo(width*.28,y);ctx.lineTo(width*.72,y);ctx.stroke();
      ctx.textAlign="center";ctx.font='11px "JetBrains Mono",monospace';
      ctx.fillText("ISOMETRIC PREVIEW",width/2,y+18);
    }
    ctx.globalAlpha=1;ctx.fillStyle=muted;ctx.textAlign="center";
    ctx.font="500 13px system-ui,sans-serif";
    ctx.fillText(mode==="working"?"Drafting your design"+ ".".repeat(1+Math.floor(time*2)%3):"Describe a part and watch it take shape",width/2,height*.91);
    ctx.restore();
  }
  function tick(now){
    raf=requestAnimationFrame(tick);
    const dt=Math.min(.05,(now-last)/1000||0);last=now;time+=dt;
    if(!reduce.matches){
      const speed=mode==="working"?1.25:.48;
      progress+=dt*speed;
      if(progress>=1){progress=0;phase=phase===0?1:0;if(phase===0)shapeIndex=(shapeIndex+1)%shapes.length;}
    }
    draw();
  }
  function run(){if(visible&&!raf&&!reduce.matches){last=performance.now();raf=requestAnimationFrame(tick);}}
  function halt(){if(raf)cancelAnimationFrame(raf);raf=0;}
  const api={
    start(el){
      api.stop();canvas=el;ctx=canvas.getContext("2d");palette();resize();
      visible=true;
      resizeObserver=new ResizeObserver(resize);resizeObserver.observe(canvas);
      intersectionObserver=new IntersectionObserver(entries=>{visible=!!entries[0]?.isIntersecting;if(visible)run();else halt();});
      intersectionObserver.observe(canvas);
      themeObserver=new MutationObserver(()=>{palette();if(!raf)draw();});
      themeObserver.observe(document.documentElement,{attributes:true,attributeFilter:["data-theme","class"]});
      const view=$("view");if(view)themeObserver.observe(view,{attributes:true,attributeFilter:["class"]});
      reduce.addEventListener("change",onMotionChange);
      if(reduce.matches)draw();else run();
    },
    stop(){
      halt();resizeObserver?.disconnect();intersectionObserver?.disconnect();themeObserver?.disconnect();
      reduce.removeEventListener("change",onMotionChange);
      resizeObserver=intersectionObserver=themeObserver=null;
    },
    setMode(next){mode=next==="working"?"working":"idle";if(reduce.matches)draw();}
  };
  function onMotionChange(){if(reduce.matches){halt();draw();}else run();}
  window.CadAnim=api;
  function boot(){const el=$("anim");if(el)api.start(el);}
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",boot,{once:true});else boot();
})();