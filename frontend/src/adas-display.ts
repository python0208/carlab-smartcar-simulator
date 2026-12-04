export type RadarHit = { range_m: number; azimuth_rad: number; range_rate_mps: number };
type RadarSample = { frame_id: number; time: number; detections: RadarHit[] };
type RadarState = { enabled: boolean; max_range_m: number; fov_deg: number; rate_hz: number; sample: RadarSample | null };
export type ChartPoint = { time_s: number; speed_mps: number; gap_m: number; desired_gap_m?: number; lead_speed_mps?: number };

export function drawRadar(canvas: HTMLCanvasElement, radar: RadarState, paused: boolean) {
  const ctx = canvas.getContext('2d')!;
  const w = canvas.width, h = canvas.height, x = w / 2, y = h - 36, radius = h - 63;
  ctx.clearRect(0,0,w,h);
  ctx.fillStyle = '#f0ebe2';
  ctx.fillRect(0,0,w,h);
  const half = radar.fov_deg * Math.PI / 360;
  const start = -Math.PI / 2 - half, finish = -Math.PI / 2 + half;
  ctx.fillStyle = '#e6e2d5';
  ctx.beginPath(); ctx.moveTo(x,y); ctx.arc(x,y,radius,start,finish); ctx.closePath(); ctx.fill();
  ctx.strokeStyle = '#a39d8d';
  ctx.fillStyle = '#665e50';
  ctx.font = '13px Cascadia Mono, monospace';
  for (const f of [.25,.5,.75,1]) {
    ctx.beginPath(); ctx.arc(x,y,radius*f,start,finish); ctx.stroke();
    ctx.fillText(`${(radar.max_range_m*f).toFixed(0)} m`,x+Math.sin(half)*radius*f+6,y-Math.cos(half)*radius*f+3);
  }
  ctx.setLineDash([5,5]);
  ctx.beginPath(); ctx.moveTo(x,y); ctx.lineTo(x,y-radius); ctx.stroke(); ctx.setLineDash([]);
  ctx.fillStyle = '#4d5e4c';
  ctx.fillRect(x-8,y-4,16,16);
  for (const hit of radar.sample?.detections || []) {
    const r = hit.range_m/radar.max_range_m*radius;
    const px=x-r*Math.sin(hit.azimuth_rad), py=y-r*Math.cos(hit.azimuth_rad);
    ctx.fillStyle = !radar.enabled || paused ? '#7c776d' : hit.range_rate_mps < -.08 ? '#a74a32' : '#47634e';
    ctx.beginPath(); ctx.arc(px,py,5,0,Math.PI*2); ctx.fill();
  }
}

export function drawTrace(canvas: HTMLCanvasElement, samples: ChartPoint[], experiment: string) {
  const ctx=canvas.getContext('2d')!;
  const {width:w,height:h}=canvas, inset=28, floor=h-24;
  ctx.clearRect(0,0,w,h);
  ctx.fillStyle='#f0ebe2';ctx.fillRect(0,0,w,h);
  const last=Math.max(1,samples.at(-1)?.time_s || 0);
  const value=experiment==='acc_follow' ? 'gap_m' : 'speed_mps';
  const compare=experiment==='acc_follow' ? 'desired_gap_m' : 'lead_speed_mps';
  const scale=Math.max(1,...samples.map(p=>Math.max(p[value],p[compare] || 0)));
  const line=(key: 'gap_m'|'speed_mps'|'desired_gap_m'|'lead_speed_mps',color: string,dashes: number[])=>{
    ctx.strokeStyle=color;ctx.lineWidth=2;ctx.setLineDash(dashes);ctx.beginPath();
    samples.forEach((p,i)=>{
      const x=inset+p.time_s/last*(w-2*inset);
      const y=floor-(p[key] || 0)/scale*(h-53);
      if (i===0) ctx.moveTo(x,y); else ctx.lineTo(x,y);
    });
    ctx.stroke();ctx.setLineDash([]);
  };
  ctx.strokeStyle='#b1a797';ctx.lineWidth=1;
  ctx.beginPath();ctx.moveTo(inset,14);ctx.lineTo(inset,floor);ctx.lineTo(w-inset,floor);ctx.stroke();
  ctx.fillStyle='#625548';ctx.font='12px Cascadia Mono, monospace';
  ctx.fillText('0 s',inset,floor+16);ctx.fillText(last.toFixed(1)+' s',w-74,floor+16);
  ctx.fillText(scale.toFixed(1),5,19);
  line(value,'#a34731',[]); line(compare,'#4e6855',[6,4]);
}
