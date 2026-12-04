import { EditorView, basicSetup } from 'codemirror';
import { EditorState } from '@codemirror/state';
import { python } from '@codemirror/lang-python';
import { indentWithTab } from '@codemirror/commands';
import { keymap } from '@codemirror/view';
import { HighlightStyle, syntaxHighlighting } from '@codemirror/language';
import { tags } from '@lezer/highlight';
import { World, type SceneSpec } from './scene';
import { drawRadar, drawTrace, type ChartPoint, type RadarHit } from './adas-display';
import './style.css';

import { workbench } from './workbench';

document.querySelector<HTMLDivElement>('#app')!.innerHTML = workbench;


const $ = (id: string) => document.getElementById(id)!;
let connected = false;
let sceneReady = false;
let cameraChosen = false;
let operationPending = false;
let reportScrollKey = '';
type Experiment = SceneSpec & { title: string; map_title: string; summary: string; objective: string;
  radar: boolean; variants: string[]; camera: string; example: string };
let experiments: Record<string,Experiment> = {};
let chart: ChartPoint[] = [];
let radarKey = '';
let socket: WebSocket, state: any, cameraName = 'front', debugUrl = '', switching = false;
let savedTimer: ReturnType<typeof setTimeout>;
let editor: EditorView;
let fpsInterval: ReturnType<typeof setInterval>;
const cameraCache: Record<string, { meta: any, rgb: Uint8Array }> = {};
const pendingSources = new Map<number, Blob>();
let debugBlob: Blob | undefined;
let sourceBlob: Blob | undefined;
let debugTime: number | undefined;
let debugFrame = 0;
let compareUrls: string[] = [];
type StageImage = { name: string; url: string; blob: Blob };
let pipelineStages: StageImage[] = [];
let pipelineSource: Blob | undefined;
let pipelineFrame = 0;
let pipelineMetrics: any = {};
let selectedStage = '';
let galleryUrls: string[] = [];
const physicsKeys = ['max_speed_mps','max_reverse_mps','friction','steering_tau_s','command_delay_s','max_accel_mps2','max_brake_mps2'] as const;
let physicsLoading = false;
let physicsReady = false;
const finite = (value: unknown): number | undefined => typeof value === 'number' && Number.isFinite(value) ? value : undefined;
function renderPhysics(physics: any) {
  const config=physics?.config, telemetry=physics?.telemetry;
  $('physics-model').textContent=telemetry ? '教学动力学 · 未实车标定' : '等待物理数据';
  const setValue=(id:string,value:unknown,unit:string,digits=2)=>{const n=finite(value);$(id).textContent=n===undefined ? '—' : `${n.toFixed(digits)} ${unit}`;};
  setValue('physics-lateral-accel',telemetry?.lateral_accel_mps2,'m/s²');
  setValue('physics-lateral-speed',telemetry?.lateral_speed_mps,'m/s');
  const yaw=finite(telemetry?.yaw_rate_rps);setValue('physics-yaw-rate',yaw===undefined ? undefined : yaw*180/Math.PI,'°/s',1);
  const grip=finite(telemetry?.grip_utilization);
  $('physics-grip').textContent=grip===undefined ? '—' : `${Math.round(grip*100)}%`;
  $('physics-grip-bar').style.width=`${Math.max(0,Math.min(1,grip ?? 0))*100}%`;
  const slipping=telemetry?.slipping===true;
  $('physics-slip').textContent=!telemetry ? '等待轮胎状态' : slipping ? '达到抓地极限' : '抓地范围内';
  $('physics-slip').classList.toggle('slipping',slipping);
  $('physics-grip-bar').classList.toggle('near-limit',slipping || (grip ?? 0)>.9);
  $('physics-limits').textContent=config ? `限速 +${Number(config.max_speed_mps).toFixed(1)} / −${Number(config.max_reverse_mps).toFixed(1)} m/s · 抓地系数 ${Number(config.friction).toFixed(2)}` : '等待车辆参数';
  if (($('physics-dialog') as HTMLDialogElement).open) syncPhysicsEditing();
}
function syncPhysicsEditing() {
  const running=Boolean(state?.trial_active), locked=running || physicsLoading || !physicsReady;
  ($('physics-fields') as HTMLFieldSetElement).disabled=locked;
  ($('physics-apply-btn') as HTMLButtonElement).disabled=locked;
  $('physics-stop-btn').hidden=!running;
  $('physics-edit-status').textContent=physicsLoading ? '正在读取车辆参数…' : running ? '实验运行中，停止后可调整参数。' : '实验已停止，可以调整；编辑区代码会保留。';
}
async function openPhysics() {
  const dialog=$('physics-dialog') as HTMLDialogElement;
  $('physics-error').hidden=true;physicsLoading=true;physicsReady=false;syncPhysicsEditing();dialog.showModal();
  try {
    const response=await fetch('/api/physics'), payload=await response.json();
    if (!response.ok) throw new Error(payload.detail || '车辆参数读取失败');
    const config=payload.config || payload;
    const form=$('physics-form') as HTMLFormElement;
    for (const key of physicsKeys) {
      const value=finite(config[key]);
      if (value===undefined) throw new Error('车辆物理参数尚未完整就绪，请稍后重试。');
      (form.elements.namedItem(key) as HTMLInputElement).value=String(value);
    }
    physicsReady=true;
  } catch(error) {
    $('physics-error').textContent=error instanceof Error ? error.message : '车辆参数读取失败';$('physics-error').hidden=false;dialog.close();throw error;
  } finally {physicsLoading=false;syncPhysicsEditing();}
}
const statusLabel = (status: string) => ({ measured: '像素检测', detected: '像素检测', lost: '丢失', inferred_from_left: '由左侧推算（虚线间隙）', inferred_from_right: '由右侧推算', unavailable: '丢失' } as Record<string,string>)[status] || status;
function clearPipeline() {
  pipelineStages.forEach(stage => URL.revokeObjectURL(stage.url)); pipelineStages = [];
  pipelineSource = undefined; pipelineFrame = 0; pipelineMetrics = {};
  $('pipeline-picker').hidden = true;
}
function showSelectedStage() {
  const stage = pipelineStages.find(stage => stage.name === selectedStage) || pipelineStages.at(-1);
  if (!stage) return;
  selectedStage = stage.name;
  ($('stage-select') as HTMLSelectElement).value = stage.name;
  ($('debug-image') as HTMLImageElement).src = stage.url;
  ($('debug-image') as HTMLImageElement).hidden = false; $('debug-empty').hidden = true;
  $('debug-title').textContent = stage.name;
  debugBlob = stage.blob;
}
function decodePipeline(h: any, bytes: Uint8Array) {
  pipelineStages.forEach(stage => URL.revokeObjectURL(stage.url));
  pipelineStages = []; let offset = 0;
  for (const stage of h.stages || []) {
    const length = Number(stage.length);
    if (!Number.isInteger(length) || length <= 0 || offset + length > bytes.length) return;
    const blob = new Blob([bytes.slice(offset, offset + length)], {type:'image/jpeg'});
    pipelineStages.push({name:String(stage.name),blob,url:URL.createObjectURL(blob)}); offset += length;
  }
  pipelineFrame = h.frame_id; pipelineMetrics = h.metrics || {};
  pipelineSource = sourceBlob = pendingSources.get(h.frame_id); pendingSources.delete(h.frame_id);
  debugFrame = h.frame_id;
  debugTime = h.capture_time;
  if (debugUrl) URL.revokeObjectURL(debugUrl);
  debugUrl = '';
  const select = $('stage-select') as HTMLSelectElement; select.replaceChildren();
  for (const stage of pipelineStages) { const option = document.createElement('option'); option.value=stage.name; option.textContent=stage.name; select.append(option); }
  $('pipeline-picker').hidden = false; showSelectedStage(); refreshDebug();
  const m = pipelineMetrics;
  $('vision-diagnostics').textContent = m.left_status || m.right_status
    ? `左侧 ${m.left_support ?? 0} 点 / ${statusLabel(m.left_status || 'unavailable')} · 右侧 ${m.right_support ?? 0} 点 / ${statusLabel(m.right_status || 'unavailable')} · 置信度 ${finite(m.confidence) === undefined ? '—' : Math.round(m.confidence*100)+'%'}`
    : '这些处理阶段来自当前 Python 程序。';

}
function openPipeline() {
  if (!pipelineStages.length) { toast('请载入并运行“参考 · 视觉车道保持”，或在代码中调用 node.show_pipeline()。'); return; }
  galleryUrls.forEach(url => URL.revokeObjectURL(url)); galleryUrls=[];
  const gallery = $('pipeline-gallery'); gallery.replaceChildren();
  const images = [...(pipelineSource ? [{name:'原始图像（Python 输入）',blob:pipelineSource}] : []), ...pipelineStages];
  for (const stage of images) {
    const figure=document.createElement('figure'), image=document.createElement('img'), label=document.createElement('figcaption');
    const url=URL.createObjectURL(stage.blob); galleryUrls.push(url); image.src=url; image.alt=stage.name; label.textContent=stage.name;
    figure.append(image,label); gallery.append(figure);
  }
  $('pipeline-caption').textContent=`来源 FRAME #${pipelineFrame} · 已冻结此采集帧，所有阶段为同一张图像的真实 Python 处理结果。`;
  const m=pipelineMetrics;
  const stagesHaveMetrics = !!(m.left_status || m.right_status);
  $('pipeline-metrics').hidden = !stagesHaveMetrics;
  $('pipeline-metrics').textContent = $('vision-diagnostics').textContent;
  $('pipeline-dialog').querySelector<HTMLElement>('.pipeline-legend')!.hidden = !stagesHaveMetrics;
  ($('pipeline-dialog') as HTMLDialogElement).showModal();
}

function experimentUI(experiment: string) {
  document.querySelectorAll<HTMLButtonElement>('[data-experiment]').forEach(b => {
    const selected = b.dataset.experiment === experiment;
    b.classList.toggle('active', selected);
    b.setAttribute('aria-pressed', String(selected));
  });
  const spec = experiments[experiment];
  $('scene-title').textContent = spec.map_title;
  $('map-summary').textContent = spec.summary;
  $('result-summary').textContent = spec.objective;
  $('scenario-toolbar').hidden = !spec.radar;
  $('variant-field').hidden = spec.variants.length<2;
  const variant=$('scenario-variant') as HTMLSelectElement;
  variant.replaceChildren(...spec.variants.map((v,i)=>new Option(v,String(i))));
  variant.value=String(state?.adas?.variant || 0);
  $('tab-radar').hidden = !spec.radar;
  const rules = $('result-rules') as HTMLAnchorElement;
  rules.href = spec.radar ? '/learn#adas' : '/learn#scoring';
  rules.textContent = spec.radar ? '通过条件 ↗' : '扣分规则 ↗';
  selectInspector(spec.radar && experiment!=='lane_avoid' ? 'radar' : 'perception');
  cameraName = spec.camera;
  cameraChosen = false;
  ($('camera-select') as HTMLSelectElement).value = cameraName;
}

function toast(message: string) { $('toast').textContent = message; $('toast').classList.add('show'); setTimeout(() => $('toast').classList.remove('show'), 4200); }
async function action(type: string, args: any = {}) {
  const response = await fetch('/api/action', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ type, ...args }) });
  const payload = await response.json(); if (!response.ok) throw new Error(payload.detail || '操作未完成');
  if (payload.state) update(payload.state);
  return payload;
}
function guard(task: () => Promise<any>) { return () => task().catch(e => { toast(e.message); addLog({ time: state?.time || 0, message: e.message, level: 'error' }); }); }
function addLog(log: any) {
  const welcome = document.querySelector('.welcome-log'); welcome?.remove();
  const row = document.createElement('div'); row.className = `log-line ${log.level || ''}`;
  const stamp = document.createElement('time'); stamp.textContent = Number(log.time).toFixed(2).padStart(6, ' ') + 's';
  const text = document.createElement('span'); text.textContent = log.message; row.append(stamp, text); $('logs').append(row);
  while ($('logs').children.length > 160) $('logs').firstElementChild?.remove();
  $('logs').scrollTop = $('logs').scrollHeight;
}
function frameBytes(header: any, bytes: Uint8Array) {
  const h = new TextEncoder().encode(JSON.stringify(header)); const output = new Uint8Array(4 + h.length + bytes.length);
  new DataView(output.buffer).setUint32(0, h.length); output.set(h, 4); output.set(bytes, 4 + h.length); return output;
}
function drawRaw(name: string) {
  const cached = cameraCache[name]; if (!cached) return;
  const canvas = $('camera-canvas') as HTMLCanvasElement, { meta, rgb } = cached;
  canvas.width = meta.width; canvas.height = meta.height;
  const rgba = new Uint8ClampedArray(meta.width * meta.height * 4);
  for (let i = 0, p = 0; i < rgb.length; i += 3, p += 4) { rgba[p] = rgb[i]; rgba[p + 1] = rgb[i + 1]; rgba[p + 2] = rgb[i + 2]; rgba[p + 3] = 255; }
  canvas.getContext('2d')!.putImageData(new ImageData(rgba, meta.width, meta.height), 0, 0);
  $('camera-empty').hidden = true;
}
const world = new World($('stage'), (name, meta, rgb) => {
  cameraCache[name] = { meta, rgb };
  if (name === cameraName && !$('panel-perception').hidden) drawRaw(name);
  if (socket?.readyState === WebSocket.OPEN && socket.bufferedAmount < 2 * 1024 * 1024) socket.send(frameBytes(meta, rgb));
});

const stateNames: Record<string, string> = {
  ready: '准备就绪', failed: '未通过', running: '代码运行中', paused: '已暂停', resuming: '正在继续', stopped: '已停止',
  manual: '手动控制', collision: '发生碰撞', success: '实验完成', disconnected: '连接中断', error: '程序退出',
};
const courseLabels: Record<string, string> = { road_exit: '驶出道路，本圈无效', reverse_gate: '反向通过检查点，本圈无效', out_of_order: '检查点顺序有误，本圈无效', valid_lap: '完成有效圈' };
const cameraStates: Record<string, string> = { off: '已关闭', starting: '正在启动', running: '采集中', waiting: '等待画面' };
const numberUnit = (value: number | undefined, unit: string, digits=2) => value === undefined ? '—' : value.toFixed(digits) + unit;
const adasEvents: Record<string,string> = {
  acc_lap:'完成弯道跟车一圈', lead_brake:'前车开始制动', aeb_armed:'通过预备线', brake_requested:'Python 发出制动指令', avoid_cleared:'通过绕行区',
};
const buttons = (id: string) => $(id) as HTMLButtonElement;

function refreshDebug() {
  const stale = debugTime !== undefined && state?.time - debugTime > .65;
  const frozen = state?.result === 'paused' || state?.result === 'resuming';
  $('debug-frame').textContent = debugFrame ? `#${debugFrame}${frozen || stale ? ' · 最近帧' : ''}` : debugBlob ? '程序输出' : '等待输出';
  buttons('compare-btn').disabled = !sourceBlob || !debugBlob;
  buttons('pipeline-btn').disabled = !pipelineStages.length;
}

function refreshRunControls() {
  const paused = state?.result === 'paused' || state?.result === 'resuming';
  const busy = operationPending || switching;
  buttons('run-btn').hidden = paused;
  buttons('run-btn').disabled = Boolean(!connected || !sceneReady || busy || state?.trial_active);
  buttons('pause-btn').hidden = paused;
  buttons('pause-btn').disabled = !connected || busy || !state?.running;
  buttons('resume-btn').hidden = !paused;
  buttons('resume-btn').disabled = !connected || !sceneReady || busy || state?.result === 'resuming';
  buttons('stop-btn').disabled = !connected || busy || !state?.trial_active;
  buttons('reset-btn').disabled = !connected || busy;
  for (const id of ['scenario-variant','radar-profile','radar-seed']) {
    ($(id) as HTMLInputElement).disabled=busy || !connected || Boolean(state?.trial_active);
  }
  const example = ($('example-select') as HTMLSelectElement).value;
  buttons('load-example').disabled = busy || !connected || !example;
  const hint = example.endsWith('_template') ? '所选模板默认速度为 0'
    : ['camera_intro', 'ultrasonic_intro'].includes(example) ? '所选演示只读取传感器'
    : example ? '所选示例载入后可直接开动' : '';
  if ($('example-hint').textContent !== hint) $('example-hint').textContent = hint;
  document.querySelectorAll<HTMLButtonElement>('[data-experiment]').forEach(button => { button.disabled = busy || !connected; });
}

function renderAdas(held: boolean) {
  const adas = state.adas;
  if (!adas) return;
  const radar = adas.radar;
  const sample = radar.sample;
  const key = JSON.stringify([state.epoch,radar.enabled,sample?.frame_id,held,radar.profile]);
  if (key!==radarKey) {
    radarKey=key;
    $('radar-status').textContent = held && radar.enabled ? '采样暂停' : !radar.enabled ? '等待 Python 开启前向雷达' : sample ? '前向雷达正在采集' : '正在等待新回波';
    $('radar-spec').textContent = `${radar.rate_hz} Hz · ${radar.fov_deg}° · ${radar.max_range_m} m`;
    $('radar-frame').textContent = sample ? `采样 #${sample.frame_id} · ${sample.time.toFixed(2)} s` : '';
    const items=(sample?.detections || []).map((hit: RadarHit) => {
      const li = document.createElement('li');
      li.textContent = `${hit.range_m.toFixed(2)} m · ${(hit.azimuth_rad*180/Math.PI).toFixed(1)}° · ${hit.range_rate_mps.toFixed(2)} m/s`;
      return li;
    });
    if (sample && !items.length) {
      const empty=document.createElement('li'); empty.textContent='当前帧无目标回波'; items.push(empty);
    }
    $('radar-hits').replaceChildren(...items);
    drawRadar($('radar-canvas') as HTMLCanvasElement,radar,held);
  }
  const point = adas.chart_point as ChartPoint | null;
  if (point && chart.at(-1)?.time_s!==point.time_s) {
    chart.push(point);
    if (chart.length>400) chart.shift();
    if (!$('panel-results').hidden) drawTrace($('adas-chart') as HTMLCanvasElement,chart,state.experiment);
  }
}

function renderResult() {
  const isLane = state.experiment === 'lane', m = state.metrics;
  $('metric-label').textContent = isLane ? '平均横向误差' : '后轴位置误差';
  $('metric').textContent = `${(isLane ? m.mean_error_m : m.parking_position_error_m).toFixed(3)} m`;
  $('secondary-metric-label').textContent = isLane ? '最大横向误差' : '朝向误差';
  $('secondary-metric').textContent = isLane ? `${m.max_error_m.toFixed(3)} m` : `${m.parking_heading_error_deg.toFixed(1)}°`;
  $('third-metric-label').textContent = isLane ? '累计有效圈' : '有效停稳';
  $('third-metric').textContent = isLane ? String(m.valid_laps) : `${m.parking_hold_s.toFixed(2)} s`;
  $('events').textContent = isLane ? `偏离指定车道 ${m.departures} 次 · 驶出道路 ${m.road_exits} 次 · 碰撞 ${m.collisions} 次` : `碰撞 ${m.collisions} 次`;
  const adas = state.adas, metrics = adas?.metrics;
  $('score-mark').hidden=Boolean(adas);
  $('score-deductions').hidden=Boolean(adas);
  $('adas-trace').hidden=!adas || state.experiment==='lane_avoid' || chart.length<2;
  if (adas) {
    const set = (label: string, value: string, id: string, labelId: string) => {
      $(labelId).textContent=label; $(id).textContent=value;
    };
    const metricsList: [string,string][] = state.experiment==='acc_follow'
      ? [['最小车距',numberUnit(metrics.min_gap_m,' m')],['稳定阶段达标率',numberUnit(metrics.in_band_fraction===undefined ? undefined : 100*metrics.in_band_fraction,'%',0)],['加速度均方根',numberUnit(metrics.accel_rms_mps2,' m/s²')]]
      : state.experiment==='aeb'
        ? [['制动指令时刻',numberUnit(metrics.brake_trigger_s,' s')],['停车余量',numberUnit(metrics.stop_margin_m,' m')],['碰撞残余速度',numberUnit(metrics.impact_speed_mps,' m/s')]]
        : [['已通过绕行区',`${metrics.obstacles_cleared || 0} / 3`],['连续有效圈',String(m.laps)],['当前横向偏差',numberUnit(Math.abs(m.lane_error_m),' m')]];
    set(...metricsList[0],'metric','metric-label');
    set(...metricsList[1],'secondary-metric','secondary-metric-label');
    set(...metricsList[2],'third-metric','third-metric-label');
    $('events').textContent = adas.reason_label || `碰撞 ${m.collisions} 次`;
    $('adas-chart-label').textContent = state.experiment==='acc_follow' ? '实线：实际车距 · 虚线：目标车距 · 单位 m' : '实线：本车速度 · 虚线：目标速度 · 单位 m/s';
  }
  $('download-report').hidden = !state.report_available;
  const score = state.score;
  $('score-total').textContent = String(score.total);
  $('score-deductions').textContent = `累计扣分 ${score.deductions}`;
  const events = [
    ...(score.events || []).map((e: any) => ({time:e.time, text:`${e.label} · −${e.points} 分`})),
    ...(adas?.events || []).map((e: any) => ({time:e.time_s, text:adasEvents[e.type] || (e.type===adas?.reason ? adas?.reason_label : '')})).filter((e:any) => e.text),
    ...(state.course_events || []).map((e: any) => ({time:e.time_s, text:courseLabels[e.type]})).filter((e:any) => e.text),
  ].sort((a,b) => b.time-a.time).slice(0,8);
  const key = JSON.stringify(events);
  if (key !== reportScrollKey) {
    reportScrollKey = key;
    const list = $('score-events'); list.replaceChildren();
    for (const event of events) {
      const item = document.createElement('li');
      item.textContent = `${Number(event.time).toFixed(2)} s · ${event.text}`;
      list.append(item);
    }
    if (!events.length) {
      const item = document.createElement('li'); item.textContent = '尚无扣分或赛道事件。'; list.append(item);
    }
  }
}

function update(next: any) {
  const previousEpoch = state?.epoch;
  const previousResult = state?.result;
  state = next; world.state = state;
  if (state.epoch !== previousEpoch) {
    chart=[];
    if (state.adas) {
      ($('scenario-variant') as HTMLSelectElement).value=String(state.adas.variant);
      ($('radar-profile') as HTMLSelectElement).value=state.adas.radar.profile;
      ($('radar-seed') as HTMLInputElement).value=String(state.adas.radar.seed);
    }
  }
  if (previousEpoch && previousEpoch !== state.epoch) {
    Object.keys(cameraCache).forEach(k => delete cameraCache[k]);
    $('debug-empty').hidden = false; ($('debug-image') as HTMLImageElement).hidden = true;
    if (debugUrl) URL.revokeObjectURL(debugUrl);
    debugUrl = ''; debugBlob = sourceBlob = undefined; debugFrame = 0; debugTime = undefined;
    pendingSources.clear(); clearPipeline();
    $('vision-diagnostics').textContent = 'Python 输出的实测像素与推算边界会分别标注。';
    $('debug-title').textContent = 'Python 图像处理';
  }
  if (!state.devices[cameraName].enabled && !cameraChosen) {
    const liveCamera = Object.keys(state.devices).find(name => state.devices[name].enabled);
    if (liveCamera) {
      cameraName = liveCamera; ($('camera-select') as HTMLSelectElement).value = liveCamera;
    }
  }

  const speed = state.car.speed_mps, degrees = state.car.steering_rad * 180 / Math.PI;
  $('speed').innerHTML = `${speed.toFixed(2)} <em>m/s</em>`;
  $('steering').innerHTML = `${degrees.toFixed(1)} <em>°</em>`;
  const t = state.time;
  $('sim-time').textContent = `${Math.floor(t / 60).toString().padStart(2,'0')}:${(t % 60).toFixed(1).padStart(4,'0')}`;
  $('position').textContent = `X ${state.car.x.toFixed(2)} · Y ${state.car.y.toFixed(2)} · ${(state.car.yaw * 180 / Math.PI).toFixed(1)}°`;
  const isLane = state.experiment === 'lane', m = state.metrics;
  $('progress-label').textContent = isLane ? '连续有效圈' : '有效停稳';
  $('progress').innerHTML = isLane ? `${m.laps} <em>/ ${m.target_laps}</em>` : `${m.parking_hold_s.toFixed(1)} <em>/ 2 s</em>`;
  const meters = state.adas?.metrics;
  let adasDetail = '';
  if (state.adas) {
    if (state.experiment==='acc_follow') {
      $('progress-label').textContent='实际车距';
      $('progress').textContent=numberUnit(meters.gap_m,' m');
      adasDetail=`跟车进度 ${Math.round((meters.lap_fraction || 0)*100)}% · 随前车通过弯道`;
    } else if (state.experiment==='aeb') {
      $('progress-label').textContent='制动工况';
      const complete=state.result==='success' ? state.adas.variant===2 ? '已通过' : '已停稳' : undefined;
      $('progress').textContent=complete || (state.trial_active || state.result==='ready'
        ? meters.brake_trigger_s!==undefined ? '制动中' : meters.armed ? '已通过' : '预备'
        : stateNames[state.result] || '已结束');
      adasDetail=meters.armed ? '预备线已通过，处理当前目标。' : '以 1.0–1.3 m/s 通过预备线。';
    } else {
      $('progress-label').textContent='通过绕行区';
      $('progress').textContent=`${meters.obstacles_cleared || 0} / 3`;
      adasDetail=meters.in_work_zone ? '当前绕行区允许借用相邻车道。' : '沿原车道行驶，在施工区内绕行。';
    }
  }
  const name = stateNames[state.result] || '等待运行';
  $('task-state').textContent = name;
  $('task-state').dataset.state = state.result;
  $('program-state').textContent = state.trial_active || state.result !== 'ready' ? name : '等待运行';
  const detail = isLane
    ? m.next_gate === null ? `${courseLabels[m.lap_invalid_reason] || '当前圈未开始'} · 正向驶过起终点可重新计圈`
      : m.next_gate === 0 ? '本圈检查点已通过 · 前往起终点'
      : `本圈检查点 ${m.next_gate - 1} / ${m.gate_count - 1}`
    : `位置误差 ${m.parking_position_error_m.toFixed(2)} m · 朝向误差 ${m.parking_heading_error_deg.toFixed(1)}°`;
  const zeroSpeedRequested = state.result === 'running' && state.time >= 1 && state.control.active &&
    state.control.last_source?.startsWith('python:') && state.control.requested_speed_mps === 0 && Math.abs(speed) < .02;
  $('run-detail').textContent = ({
    ready: '载入「低速行驶演示」可验证小车运动。',
    running: zeroSpeedRequested ? '当前 Python 请求速度为 0.00 m/s，小车保持静止。' : '',
    paused: state.pause_reason,
    resuming: '等待新的相机帧。',
    collision: state.adas?.reason_label || '在「结果」里查看实验记录。',
    failed: state.adas?.reason_label || '未达到通过条件。',
    success: '可在「结果」中下载本次报告。',
    stopped: '可在「结果」中查看本次试验。',
    error: '请查看运行日志中的 Python 错误。',
    disconnected: '重新连接后可以开始新的实验。',
  } as Record<string,string>)[state.result] || adasDetail || detail;
  if (previousResult !== state.result && ['success','collision','failed'].includes(state.result)) selectInspector('results');
  refreshRunControls();
  renderAdas(state.result==='paused' || state.result==='resuming');
  renderResult();

  const control = state.control;
  const source = control.last_source?.startsWith('python:') ? 'Python 代码' : control.last_source === 'manual' ? '手动指令' : '尚无控制指令';
  const held = state.result === 'paused' || state.result === 'resuming';
  $('control-source').textContent = `${source}${control.source_frame_id ? ' · 相机帧 #'+control.source_frame_id : control.source_radar_frame_id ? ' · 雷达帧 #'+control.source_radar_frame_id : ''}${held ? ' · 暂停前读数' : state.running && !control.active ? ' · 等待有效指令' : ''}`;
  const motion = (v: number, rad: number) => `${v.toFixed(2)} m/s · ${(rad*180/Math.PI).toFixed(1)}°`;
  $('control-request').textContent = motion(control.requested_speed_mps,control.requested_steering_rad);
  $('control-accepted').textContent = motion(control.applied_speed_mps,control.applied_steering_rad);
  $('control-actual').textContent = motion(speed,state.car.steering_rad);
  const warning = $('control-limit-warning');
  warning.hidden = !control.limited;
  if (control.limited) warning.textContent = (control.limit_reasons || []).join('。');
  renderPhysics(state.physics);

  for (const r of state.ranges) {
    $('range-' + r.sensor).textContent = !r.enabled ? '关闭' : r.valid ? `${r.distance_m.toFixed(2)} m` : '≥3.00 m';
    $('range-bar-' + r.sensor).style.width = `${r.enabled ? Math.max(4,(3 - Number(r.distance_m ?? 3))/3*100) : 0}%`;
  }
  $('control-cameras').textContent = ['front','rear'].map((name,i) => `${i ? '后视' : '前视'}相机 ${held && state.devices[name].enabled ? '暂停' : cameraStates[state.devices[name].status]}`).join(' · ');
  const d = state.devices[cameraName], imageAvailable = Boolean(d.enabled && cameraCache[cameraName]);
  $('camera-empty').hidden = imageAvailable;
  $('camera-canvas').style.visibility = imageAvailable ? 'visible' : 'hidden';
  $('camera-empty').querySelector('b')!.textContent = d.enabled ? '等待相机采集…' : '摄像头未开启';
  $('camera-toggle').textContent = d.enabled ? '关闭预览' : '开启预览';
  $('camera-toggle').classList.toggle('on', d.enabled);
  $('camera-info').textContent = `${d.width} × ${d.height} · ${d.fps} Hz`;
  $('camera-status').textContent = held && d.enabled ? '相机已暂停' : cameraStates[d.status];
  $('frame-meta').textContent = !d.enabled ? '等待代码开启设备'
    : held ? '显示最近一帧'
    : `采集 ${d.frames} 帧${state.latency_p95_ms === null ? '' : ' · 控制延迟 P95 '+state.latency_p95_ms+' ms'}`;
  refreshDebug();
}

function connect() {
  socket = new WebSocket(`ws://${location.host}/ws/ui`); socket.binaryType = 'arraybuffer';
  socket.onopen = () => { $('connection').textContent = '本机已连接'; $('connection-dot').className = 'connected'; notifyVisibility(); };
  socket.onclose = () => { connected = false; refreshRunControls(); $('connection').textContent = '连接中断 · 正在重连'; $('connection-dot').className = ''; setTimeout(connect, 2000); };
  socket.onmessage = async event => {
    if (typeof event.data === 'string') {
      const msg = JSON.parse(event.data);
      if (msg.type === 'state') { connected = true; update(msg.state); }
      else if (msg.type === 'log') addLog(msg);
      else if (msg.type === 'error') toast(msg.message);
      else if (msg.type === 'frame_ack' && msg.camera === cameraName && state?.result !== 'paused') $('camera-status').textContent = `采集中 · #${msg.frame_id}`;
    } else {
      const data = new Uint8Array(event.data), length = new DataView(data.buffer).getUint32(0);
      const h = JSON.parse(new TextDecoder().decode(data.subarray(4, 4 + length)));
      if (h.epoch !== state?.epoch) return;
      if (h.kind === 'pipeline') { decodePipeline(h,data.subarray(4+length)); return; }
      const blob = new Blob([data.subarray(4 + length)], { type: 'image/png' });
      if (h.kind === 'debug_source') {
        pendingSources.set(h.frame_id,blob);
        if (pendingSources.size > 10) pendingSources.delete(pendingSources.keys().next().value!);
      }
      else if (h.kind === 'debug') {
        clearPipeline();
        sourceBlob = pendingSources.get(h.frame_id); pendingSources.delete(h.frame_id);
        debugBlob = blob; debugFrame = h.frame_id; debugTime = h.capture_time;
        if (debugUrl) URL.revokeObjectURL(debugUrl);
        debugUrl = URL.createObjectURL(blob);
        const image = $('debug-image') as HTMLImageElement; image.src = debugUrl; image.hidden = false; $('debug-empty').hidden = true;
        $('debug-title').textContent = h.title;
        $('vision-diagnostics').textContent = sourceBlob ? '可查看算法接收的同帧原图。' : '当前程序输出没有对应的采集帧。';
        refreshDebug();
      }
    }
  };
}

const pythonColors = HighlightStyle.define([
  {tag:[tags.keyword,tags.controlKeyword,tags.operatorKeyword],color:'#884631',fontWeight:'600'},
  {tag:[tags.string,tags.special(tags.string)],color:'#415e43'},
  {tag:[tags.number,tags.bool,tags.null],color:'#76558b'},
  {tag:[tags.definition(tags.variableName),tags.function(tags.variableName),tags.propertyName],color:'#325e75'},
  {tag:[tags.comment,tags.lineComment,tags.blockComment],color:'#746a5e',fontStyle:'italic'},
  {tag:tags.operator,color:'#765340'},
]);

async function init() {
  const bootstrap = await (await fetch('/api/bootstrap')).json();
  experiments=Object.fromEntries((bootstrap.experiments as Experiment[]).map(e=>[e.id,e]));
  $('experiment-nav').replaceChildren(...Object.values(experiments).map(experiment=>{
    const button=document.createElement('button');
    button.textContent=experiment.title;
    button.dataset.experiment=experiment.id;
    return button;
  }));
  editor = new EditorView({ state: EditorState.create({ doc: bootstrap.code, extensions: [basicSetup, python(), syntaxHighlighting(pythonColors), keymap.of([indentWithTab]), EditorView.updateListener.of(update => {
    if (update.docChanged) {
      $('save-state').textContent = '正在保存…'; clearTimeout(savedTimer);
      savedTimer = setTimeout(() => action('save', { code: editor.state.doc.toString() }).then(() => $('save-state').textContent = '已自动保存').catch(() => $('save-state').textContent = '保存失败'), 1000);
    }
  }), EditorView.theme({ '&': { height: '100%', backgroundColor: '#fdfbf7', fontSize: '13px' }, '.cm-scroller': { overflow: 'auto', fontFamily: 'Cascadia Mono, Consolas, monospace', lineHeight: '1.7' }, '.cm-gutters': { backgroundColor: '#f4f0e8', color: '#756d63', border: 'none' }, '.cm-activeLine': { backgroundColor: '#ebe3d666' }, '.cm-activeLineGutter': { backgroundColor: '#e9e1d5' }, '.cm-content': { padding: '9px 0' } })] }), parent: $('editor') });
  experimentUI(bootstrap.state.experiment);
  ($('example-select') as HTMLSelectElement).value = bootstrap.default_example;
  update(bootstrap.state); bootstrap.logs.forEach(addLog); connect();
  try {
    await Promise.all([world.loadCar(), world.loadMap(experiments[state.experiment])]);
    world.setView('overview'); sceneReady = true; $('loading').hidden = true;
  } catch (error) {
    $('loading').textContent = '场景加载失败，请检查 Blender 资产后刷新。'; console.error(error);
  }
  refreshRunControls();
  fpsInterval = setInterval(() => $('fps').textContent = `${Math.round(world.fps)} FPS`, 1000);
  setInterval(() => { if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'ping' })); }, 1000);
}

function runtimeButton(task: () => Promise<unknown>) {
  return guard(async () => {
    if (operationPending || switching) return;
    operationPending = true; refreshRunControls();
    try { await task(); }
    finally { operationPending = false; refreshRunControls(); }
  });
}
$('run-btn').onclick = runtimeButton(async () => {
  await action('run', { code: editor.state.doc.toString() });
  if (state.adas && world.mode==='overview') setView('follow');
});
$('pause-btn').onclick = runtimeButton(() => action('pause'));
$('resume-btn').onclick = runtimeButton(() => action('resume'));
$('stop-btn').onclick = runtimeButton(() => action('stop'));
$('reset-btn').onclick = runtimeButton(async () => { await action('reset'); toast('已回到实验起点。'); });
$('save-code').onclick = guard(async () => { await action('save', { code: editor.state.doc.toString() }); toast('代码已保存到本机。'); });
$('load-example').onclick = runtimeButton(async () => {
  const name = ($('example-select') as HTMLSelectElement).value;
  clearTimeout(savedTimer);
  await action('save', { code: editor.state.doc.toString() });
  const experiment = state.experiment;
  const response = await fetch('/api/load-example', {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({name}),
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.detail || '示例载入失败');
  if (payload.state.experiment !== experiment) await showExperiment(payload.state.experiment);
  update(payload.state);
  editor.dispatch({changes: {from: 0, to: editor.state.doc.length, insert: payload.code}});
  toast('已载入代码，原稿已在本机备份。');
});

async function showExperiment(experiment: string) {
  experimentUI(experiment);
  sceneReady = false; refreshRunControls();
  $('loading').textContent = '正在载入仿真场景';
  $('loading').hidden = false;
  try {
    await world.loadMap(experiments[experiment]);
    setView('overview');
    sceneReady = true;
    $('loading').hidden = true;
  } catch (error) {
    $('loading').textContent = '场景加载失败，请刷新实验室。';
    throw error;
  } finally {
    refreshRunControls();
  }
}

$('experiment-nav').onclick = event => {
  const button=(event.target as HTMLElement).closest<HTMLButtonElement>('[data-experiment]');
  if (button && !button.disabled) changeExperiment(button.dataset.experiment!);
};
const changeExperiment = (experiment: string) => runtimeButton(async () => {
  if (experiment === state.experiment) return;
  switching = true; refreshRunControls();
  clearTimeout(savedTimer);
  try {
    await action('save', {code: editor.state.doc.toString()});
    await action('experiment', {experiment});
    await showExperiment(experiment);
    const data = await (await fetch('/api/bootstrap')).json();
    editor.dispatch({changes: {from:0, to:editor.state.doc.length, insert:data.code}});
    ($('example-select') as HTMLSelectElement).value = data.default_example;
  } finally { switching = false; refreshRunControls(); }
})();
const applyScenario = runtimeButton(async () => {
  const seed=$('radar-seed') as HTMLInputElement;
  if (!seed.reportValidity() || !seed.value) throw new Error('请输入 0 至 4294967295 的整数种子。');
  await action('experiment',{
    experiment:state.experiment,variant:Number(($('scenario-variant') as HTMLSelectElement).value),
    radar_profile:($('radar-profile') as HTMLSelectElement).value,seed:Number(seed.value),
  });
});
for (const id of ['scenario-variant','radar-profile','radar-seed']) $(id).onchange=applyScenario;
$('example-select').onchange = refreshRunControls;
$('camera-select').onchange = () => { cameraChosen = true; cameraName = ($('camera-select') as HTMLSelectElement).value; drawRaw(cameraName); if (state) update(state); };
$('camera-toggle').onclick = guard(() => action('device', { camera: cameraName, enabled: !state.devices[cameraName].enabled }));
const viewButtons = Array.from(document.querySelectorAll<HTMLButtonElement>('[data-view]'));
function setView(view: string) {
  world.setView(view);
  for (const button of viewButtons) {
    const selected = button.dataset.view === view;
    button.classList.toggle('active', selected);
    button.setAttribute('aria-pressed', String(selected));
  }
}
viewButtons.forEach(button => button.onclick = () => setView(button.dataset.view!));
const inspectorTabs = Array.from(document.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
function selectInspector(id: string, focus = false) {
  for (const tab of inspectorTabs) {
    const selected = tab.id === `tab-${id}`;
    tab.setAttribute('aria-selected', String(selected));
    tab.tabIndex = selected ? 0 : -1;
    $(tab.getAttribute('aria-controls')!).hidden = !selected;
    if (focus && selected) tab.focus();
  }
  if (id === 'perception') drawRaw(cameraName);
  if (id === 'results' && chart.length) drawTrace($('adas-chart') as HTMLCanvasElement,chart,state.experiment);
}
inspectorTabs.forEach(tab => {
  tab.onclick = () => selectInspector(tab.id.slice(4));
  tab.onkeydown = event => {
    const visible=inspectorTabs.filter(t=>!t.hidden);
    const at=visible.indexOf(tab);
    const next = ({ArrowLeft:(at+visible.length-1)%visible.length, ArrowRight:(at+1)%visible.length, Home:0, End:visible.length-1} as Record<string,number>)[event.key];
    if (next === undefined) return;
    event.preventDefault(); selectInspector(visible[next].id.slice(4),true);
  };
});
$('clear-log').onclick = () => $('logs').replaceChildren();
$('guide-btn').onclick = () => ($('guide-dialog') as HTMLDialogElement).showModal();
$('settings-btn').onclick = () => {
  const form = $('settings-form') as HTMLFormElement, d = state.devices[cameraName];
  for (const key of ['fov','pitch','height_m','fps','noise']) (form.elements.namedItem(key) as HTMLInputElement).value = d[key];
  (form.elements.namedItem('resolution') as HTMLSelectElement).value = `${d.width},${d.height}`;
  ($('settings-dialog') as HTMLDialogElement).showModal();
};
$('settings-form').onsubmit = event => { event.preventDefault(); guard(async () => {
  const data = new FormData(event.target as HTMLFormElement), settings: any = {};
  for (const key of ['fov','pitch','height_m','fps','noise']) settings[key] = Number(data.get(key));
  [settings.width,settings.height] = String(data.get('resolution')).split(',').map(Number);
  await action('configure', { camera: cameraName, settings }); ($('settings-dialog') as HTMLDialogElement).close(); toast('相机参数已应用。');
})() };
for (const id of ['physics-btn','physics-details-btn']) $(id).onclick=guard(openPhysics);
$('physics-stop-btn').onclick=guard(async()=>{await action('stop'); syncPhysicsEditing();});
$('physics-form').onsubmit=event=>{event.preventDefault();guard(async()=>{
  const form=event.target as HTMLFormElement,config:Record<string,number>={};
  for(const key of physicsKeys)config[key]=Number((form.elements.namedItem(key) as HTMLInputElement).value);
  $('physics-error').hidden=true;
  const response=await fetch('/api/physics',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(config)});
  const payload=await response.json();
  if(!response.ok){$('physics-error').textContent=String(payload.detail || '车辆参数应用失败');$('physics-error').hidden=false;throw new Error(String(payload.detail || '车辆参数应用失败'));}
  if(payload.state)update(payload.state);
  ($('physics-dialog') as HTMLDialogElement).close();toast('车辆物理参数已应用；下一次运行按新参数计算。');
})()};
$('stage-select').onchange=()=>{selectedStage=($('stage-select') as HTMLSelectElement).value;showSelectedStage();};
$('pipeline-btn').onclick=openPipeline;
$('pipeline-dialog').addEventListener('close',()=>{galleryUrls.forEach(url=>URL.revokeObjectURL(url));galleryUrls=[];});
$('compare-btn').onclick = () => {
  if (!sourceBlob || !debugBlob) return;
  compareUrls = [URL.createObjectURL(sourceBlob), URL.createObjectURL(debugBlob)];
  ($('source-image') as HTMLImageElement).src = compareUrls[0];
  ($('processed-image') as HTMLImageElement).src = compareUrls[1];
  $('compare-caption').textContent = `采集帧 #${debugFrame} · 已冻结本组图像`;
  ($('compare-dialog') as HTMLDialogElement).showModal();
};
$('compare-dialog').addEventListener('close', () => { compareUrls.forEach(url => URL.revokeObjectURL(url)); compareUrls = []; });
document.querySelectorAll<HTMLButtonElement>('.close-dialog').forEach(b => b.onclick = () => b.closest('dialog')!.close());
function notifyVisibility() {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'visibility', visible: !document.hidden }));
}
document.addEventListener('visibilitychange', notifyVisibility);
window.addEventListener('beforeunload', () => { clearInterval(fpsInterval); socket?.close(); });
init().catch(e => { toast('启动失败：' + e.message); console.error(e); });
