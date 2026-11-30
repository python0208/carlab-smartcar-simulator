import { EditorView, basicSetup } from 'codemirror';
import { EditorState } from '@codemirror/state';
import { python } from '@codemirror/lang-python';
import { indentWithTab } from '@codemirror/commands';
import { keymap } from '@codemirror/view';
import { World } from './scene';
import './style.css';

const app = document.querySelector<HTMLDivElement>('#app')!;
app.innerHTML = `
<header class="topbar"><a class="brand" href="/" aria-label="CARLAB 首页"><span class="brand-icon">C<span></span></span><div>CARLAB<small>智能车仿真教学平台</small></div></a><div class="top-note">SIMULATION STUDIO <span>本地实验环境</span><a class="learn-link" href="/learn">控制示例与接口</a></div><div class="connection"><i id="connection-dot"></i><span id="connection">正在连接</span><button class="icon-btn" id="help-btn" title="使用指南">?</button></div></header>
<main><section class="workspace-heading"><div><span class="eyebrow">LEARN. CODE. DRIVE.</span><h1>让每一行代码，驶向真实反馈。</h1><p>在自己的电脑上，完成从传感器到控制的第一次闭环。</p></div><div class="heading-actions"><button class="secondary" id="physics-btn">车辆物理</button><button class="secondary" id="guide-btn">实验指南</button></div></section>
<nav class="experiment-nav" aria-label="实验选择"><button class="experiment active" data-experiment="lane"><span class="experiment-icon">⌁</span><span><b>车道保持</b><small>视觉感知 · 闭环控制</small></span><span class="experiment-tag">实验 01</span></button><button class="experiment" data-experiment="parking"><span class="experiment-icon">P</span><span><b>垂直倒车入库</b><small>路径规划 · 位姿反馈</small></span><span class="experiment-tag">实验 02</span></button><div class="local-note"><span>独立部署</span>Python · 本机数据</div></nav>
<div class="workspace"><div class="simulation-column"><section class="scene-card"><div class="panel-heading"><div><span class="live-mark"></span><b id="scene-title">综合挑战赛道</b><span class="muted">BLENDER 场景</span></div><div class="scene-tools"><span id="fps">— FPS</span><button class="icon-btn" id="settings-btn" title="相机参数">⚙</button></div></div><div id="stage"><div id="loading" class="stage-loading"><span class="spinner"></span>正在载入 Blender 场景与小车…</div><div class="scene-overlay"><span class="scene-label">CARLAB PROVING GROUND</span><b id="task-state">准备就绪</b></div><div class="view-switch"><button data-view="follow" class="active">跟车</button><button data-view="overview">全景</button><button data-view="top">俯视</button></div><div class="scene-bottom"><span id="position">X 0.00 · Y -3.70</span><span>拖动旋转 · 滚轮缩放</span></div></div><div id="map-summary" class="map-summary">连续 S 弯 · 组合弯 · 双车道 · 路侧设施</div><div class="telemetry"><div><small>纵向车速</small><b id="speed">0.00 <em>m/s</em></b></div><div><small>前轮转角</small><b id="steering">0.0 <em>°</em></b></div><div><small id="metric-label">横向偏离</small><b id="metric">0.000 <em>m</em></b></div><div><small>仿真时间</small><b id="sim-time">00:00.0</b></div><div class="lap-box"><small id="progress-label">完成圈数</small><b id="progress">0 <em>/ 3</em></b></div></div></section>
<section class="sensor-section"><div class="section-heading"><h2>传感器与感知</h2><span id="frame-meta">等待代码开启设备</span></div><div class="sensor-grid"><article class="sensor-card"><div class="sensor-heading"><select id="camera-select" aria-label="摄像头选择"><option value="front">前视摄像头</option><option value="rear">后视摄像头</option></select><button id="camera-toggle" class="device-toggle">开启预览</button></div><div class="image-area"><canvas id="camera-canvas"></canvas><div id="camera-empty" class="image-empty"><span>◉</span><b>摄像头未开启</b><small>通过 Python 代码或预览按钮启用</small></div></div><div class="sensor-footer"><span id="camera-status">OFF</span><span id="camera-info">320 × 240 · 15 Hz</span></div></article><article class="sensor-card"><div class="sensor-heading"><b id="debug-title">代码处理结果</b><span class="mini-tag" id="debug-frame">WAITING</span></div><div class="image-area"><img id="debug-image" alt="Python 图像处理结果" hidden/><div id="debug-empty" class="image-empty"><span>▧</span><b>等待处理图像</b><small>使用 node.show_image() 回显</small></div></div><div class="sensor-footer"><button id="compare-btn" class="text-btn">查看对应原始帧</button><button id="pipeline-btn" class="text-btn">展开全流程</button></div><div class="pipeline-picker" id="pipeline-picker" hidden><select id="stage-select" aria-label="图像处理阶段"></select></div></article><article class="sensor-card range-card"><div class="sensor-heading"><b>超声波测距</b><span class="mini-tag">4 CHANNELS</span></div><div class="range-content">${['front','rear','left','right'].map((n,i)=>`<div class="range-row"><span>${['前方','后方','左侧','右侧'][i]}</span><div class="range-track"><i id="range-bar-${n}"></i></div><b id="range-${n}">—</b></div>`).join('')}<p>量程 0.03–3.00 m<br>探测锥 30° · 7 射线</p></div><div class="sensor-footer"><span>距离反馈</span><span>m</span></div></article></div></section>
<section class="control-proof"><span id="control-source">控制来源：尚无指令</span><span id="control-values">请求 0.00 m/s · 0.0° / 限幅后 0.00 m/s · 0.0° / 实际 0.00 m/s · 0.0°</span><a href="/learn">如何编写速度与转向控制</a></section><div id="control-limit-warning" class="control-limit-warning" role="status" hidden></div><section class="physics-readout" aria-label="车辆动力学状态"><div class="physics-readout-heading"><b>车辆动力学</b><span id="physics-model">等待物理数据</span><button class="text-btn" id="physics-details-btn">调整参数</button></div><div class="physics-values"><div><small>横向加速度</small><b id="physics-lateral-accel">—</b></div><div><small>横向速度</small><b id="physics-lateral-speed">—</b></div><div><small>偏航角速度</small><b id="physics-yaw-rate">—</b></div><div class="grip-cell"><small>抓地利用</small><b id="physics-grip">—</b><span class="grip-meter"><i id="physics-grip-bar"></i></span></div></div><div class="physics-readout-foot"><span id="physics-limits">等待车辆参数</span><span id="physics-slip" class="physics-slip">等待轮胎状态</span></div></section><p id="vision-diagnostics" class="vision-diagnostics">感知诊断：等待 Python 输出。实测像素与推算边界会分别标注。</p><section class="score-card"><div class="score-heading"><div><b>实验得分 <strong id="score-total">100</strong><small>/ 100</small></b><span id="score-deductions">尚无扣分</span></div><a href="/learn#scoring">查看扣分规则</a></div><ol id="score-events"><li>记录出界、碰撞、超速等事件，扣分原因和时间可追溯。</li></ol></section><section class="results-strip"><span id="result-summary">目标：通过图像识别保持在指定车道，连续完成 3 圈。</span><span id="events">出界 0 · 碰撞 0</span></section></div>
<aside class="code-column"><section class="editor-card"><div class="panel-heading"><div><span class="python-dot"></span><b>Python 工作区</b></div><span class="muted">独立进程运行</span></div><div class="editor-toolbar"><select id="example-select" aria-label="加载代码模板"><option value="camera_intro">入门 · 开启摄像头</option><option value="lane_template">练习 · 车道保持</option><option value="lane_reference">参考 · 视觉车道保持</option><option value="parking_template">练习 · 垂直倒库</option><option value="parking_reference">参考 · 倒库反馈控制</option><option value="ultrasonic_intro">入门 · 超声波读取</option><option value="drive_basics">入门 · 速度与转角控制</option><option value="ultrasonic_stop">实验 · 超声波停车</option></select><button id="load-example" class="text-btn">载入</button><button id="save-code" class="text-btn">保存</button></div><div class="file-tab"><span>◉</span> student.py <small>Python 3.12</small></div><div id="editor"></div><div class="run-toolbar"><button id="run-btn" class="primary" disabled><span>▶</span>运行代码</button><button id="stop-btn" class="secondary">■ 停止</button><button id="reset-btn" class="secondary">↺ 重置</button></div><div class="editor-footnote">速度 m/s · 转角 rad <span id="save-state">代码保存在本机</span></div></section><section class="console-card"><div class="panel-heading"><div><b>运行日志</b><span id="program-state" class="mini-tag">IDLE</span></div><button id="clear-log" class="text-btn">清空</button></div><div id="logs" role="log"><div class="welcome-log"><b>欢迎来到 CARLAB。</b><br>从开启摄像头开始，观察代码如何影响小车。</div></div></section></aside></div>
<footer>CARLAB <span>让算法看得见，让学习有反馈。</span><span>教学车辆动力学 · 参数未实车标定</span></footer></main>
<dialog id="guide-dialog"><button class="close-dialog" aria-label="关闭">×</button><span class="eyebrow">QUICK START</span><h2>你的第一个闭环实验</h2><ol><li><b>连接设备</b><p>载入“入门 · 开启摄像头”，运行代码。前视相机开始采集，右侧显示 Python 灰度处理结果。</p></li><li><b>编写控制</b><p>载入实验练习模板，订阅图像或车辆状态，发布速度和前轮转角。定时发送指令，超过 0.5 秒未更新会停车。</p></li><li><b>观察反馈</b><p>对比原始图和处理图，观察实际车速、转角、偏离和距离。查看对应原始帧可核对算法输入。</p></li><li><b>完成任务</b><p>车道保持连续 3 圈；倒库完整进入车位、朝向误差 ≤10°，静止 2 秒且无碰撞。用参考程序理解方法，再完成自己的代码。</p></li></ol><p class="note">代码在本机以你的用户权限运行。停止或关闭页面会结束实验并关闭设备。第一版没有账号或云端上传。</p><a href="/api/guide" target="_blank">查看完整接口与部署说明</a></dialog>
<dialog id="settings-dialog"><button class="close-dialog" aria-label="关闭">×</button><span class="eyebrow">SENSOR SETUP</span><h2>摄像头参数</h2><p>参数作用于当前选中的仿真摄像头，下一帧开始生效。</p><form id="settings-form"><label>水平视场角 <input type="number" name="fov" min="35" max="110" value="70"/> °</label><label>向下俯仰角 <input type="number" name="pitch" min="0" max="60" value="18"/> °</label><label>安装高度 <input type="number" name="height_m" min="0.10" max="0.5" step="0.01" value="0.18"/> m</label><label>采样频率 <input type="number" name="fps" min="1" max="20" value="15"/> Hz</label><label>图像噪声 <input type="number" name="noise" min="0" max="30" value="0"/></label><label>分辨率 <select name="resolution"><option value="320,240">320 × 240</option><option value="640,480">640 × 480</option><option value="160,120">160 × 120</option></select></label><button class="primary" type="submit">应用参数</button></form></dialog>
<dialog id="physics-dialog" aria-labelledby="physics-dialog-title"><button class="close-dialog" aria-label="关闭">×</button><span class="eyebrow">VEHICLE PHYSICS</span><h2 id="physics-dialog-title">车辆物理参数</h2><p>这些是未实车标定的教学参数。速度指令先经过限幅，再由执行机构与轮胎响应形成实际运动。</p><div class="physics-edit-status"><span id="physics-edit-status">正在读取车辆参数…</span><button type="button" class="secondary" id="physics-stop-btn" hidden>停止实验后编辑</button></div><form id="physics-form"><fieldset class="physics-fields" id="physics-fields"><label>最高前进速度 <span><input type="number" name="max_speed_mps" min="0.1" max="6" step="0.1" required aria-label="最高前进速度"/> m/s</span></label><label>最高倒车速度 <span><input type="number" name="max_reverse_mps" min="0.1" max="3" step="0.1" required aria-label="最高倒车速度"/> m/s</span></label><label>路面抓地系数 <span><input type="number" name="friction" min="0.1" max="1.2" step="0.05" required aria-label="路面抓地系数"/></span></label><label>转向响应时间常数 <span><input type="number" name="steering_tau_s" min="0.02" max="0.5" step="0.01" required aria-label="转向响应时间常数"/> s</span></label><label>执行指令延迟 <span><input type="number" name="command_delay_s" min="0" max="0.3" step="0.01" required aria-label="执行指令延迟"/> s</span></label><label>最大加速度 <span><input type="number" name="max_accel_mps2" min="0.2" max="3" step="0.1" required aria-label="最大加速度"/> m/s²</span></label><label>最大制动减速度 <span><input type="number" name="max_brake_mps2" min="0.2" max="5" step="0.1" required aria-label="最大制动减速度"/> m/s²</span></label></fieldset><p class="physics-parameter-note">较低抓地系数会减少轮胎可提供的横向力；较大的转向响应时间和指令延迟会增加控制滞后。2 m/s 能否通过弯道取决于曲率、抓地力和控制效果。</p><p id="physics-error" class="physics-error" role="alert" hidden></p><button class="primary" type="submit" id="physics-apply-btn" disabled>应用车辆参数</button></form></dialog>
<dialog id="pipeline-dialog"><button class="close-dialog" aria-label="关闭">×</button><span class="eyebrow">PYTHON PERCEPTION PIPELINE</span><h2>同一帧 · 完整处理流程</h2><p id="pipeline-caption"></p><div id="pipeline-metrics" class="pipeline-metrics"></div><div id="pipeline-gallery" class="pipeline-gallery"></div><p class="pipeline-legend">青色：左侧实测像素/拟合 · 紫色：右侧实测像素/拟合 · 绿色：估算中心线 · 橙色虚线：根据另一侧与车道宽度推算，当前帧未检测到。</p></dialog><dialog id="compare-dialog"><button class="close-dialog" aria-label="关闭">×</button><h2>同一采集帧对照</h2><p id="compare-caption"></p><div class="compare-images"><figure><img id="source-image" alt="算法实际接收的原始帧"/><figcaption>Python 收到的原始帧</figcaption></figure><figure><img id="processed-image" alt="对应处理结果"/><figcaption>Python 处理结果</figcaption></figure></div></dialog><div id="toast" role="status"></div>`;

const $ = (id: string) => document.getElementById(id)!;
let connected = false;
let socket: WebSocket, state: any, cameraName = 'front', debugUrl = '', sourceUrl = '', switching = false;
let savedTimer: ReturnType<typeof setTimeout>;
let editor: EditorView;
let fpsInterval: ReturnType<typeof setInterval>;
const cameraCache: Record<string, { meta: any, rgb: Uint8Array }> = {};
const pendingSources = new Map<number, string>();
const pendingSourceData = new Map<number, Blob>();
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
  const running=Boolean(state?.running || state?.program_running), locked=running || physicsLoading || !physicsReady;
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
  pendingSourceData.clear(); $('pipeline-picker').hidden = true;
}
function showSelectedStage() {
  const stage = pipelineStages.find(stage => stage.name === selectedStage) || pipelineStages.at(-1);
  if (!stage) return;
  selectedStage = stage.name;
  ($('stage-select') as HTMLSelectElement).value = stage.name;
  ($('debug-image') as HTMLImageElement).src = stage.url;
  ($('debug-image') as HTMLImageElement).hidden = false; $('debug-empty').hidden = true;
  $('debug-title').textContent = stage.name; $('debug-frame').textContent = `FRAME #${pipelineFrame}`;
  debugUrl = stage.url;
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
  pipelineSource = pendingSourceData.get(h.frame_id); pendingSourceData.delete(h.frame_id);
  if (sourceUrl) URL.revokeObjectURL(sourceUrl);
  sourceUrl = pendingSources.get(h.frame_id) || ''; pendingSources.delete(h.frame_id);
  const select = $('stage-select') as HTMLSelectElement; select.replaceChildren();
  for (const stage of pipelineStages) { const option = document.createElement('option'); option.value=stage.name; option.textContent=stage.name; select.append(option); }
  $('pipeline-picker').hidden = false; showSelectedStage();
  const m = pipelineMetrics;
  $('vision-diagnostics').textContent = `来源帧 #${pipelineFrame} · 左侧 ${m.left_support ?? 0} 点 / ${statusLabel(m.left_status || 'unavailable')} · 右侧 ${m.right_support ?? 0} 点 / ${statusLabel(m.right_status || 'unavailable')} · 置信度 ${Math.round((m.confidence || 0)*100)}%`;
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
  $('pipeline-metrics').textContent=`左侧：${statusLabel(m.left_status || 'unavailable')}（${m.left_support || 0} 点） | 右侧：${statusLabel(m.right_status || 'unavailable')}（${m.right_support || 0} 点） | 置信度 ${Math.round((m.confidence || 0)*100)}% | Python 输出 ${Number(m.speed_mps || 0).toFixed(2)} m/s，${(Number(m.steering_rad || 0)*180/Math.PI).toFixed(1)}°`;
  ($('pipeline-dialog') as HTMLDialogElement).showModal();
}

function experimentUI(experiment: string) {
  document.querySelectorAll<HTMLButtonElement>('[data-experiment]').forEach(b => b.classList.toggle('active', b.dataset.experiment === experiment));
  $('scene-title').textContent = experiment === 'lane' ? '综合挑战赛道' : '垂直倒库训练场';
  $('map-summary').textContent = experiment === 'lane' ? '连续 S 弯 · 组合弯 · 双车道 · 路侧设施' : '垂直车位 · 邻位车辆 · 超声波测距';
  $('result-summary').textContent = experiment === 'lane' ? '目标：通过图像识别保持在指定车道，连续完成 3 圈。' : '目标：完整进入车位、朝向误差 ≤10°，静止 2 秒且无碰撞。';
  cameraName = experiment === 'lane' ? 'front' : 'rear';
  ($('camera-select') as HTMLSelectElement).value = cameraName;
}

function toast(message: string) { $('toast').textContent = message; $('toast').classList.add('show'); setTimeout(() => $('toast').classList.remove('show'), 4200); }
async function action(type: string, args: any = {}) {
  const response = await fetch('/api/action', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ type, ...args }) });
  const payload = await response.json(); if (!response.ok) throw new Error(payload.detail || '操作未完成'); return payload;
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
  if (name === cameraName) drawRaw(name);
  if (socket?.readyState === WebSocket.OPEN && socket.bufferedAmount < 2 * 1024 * 1024) socket.send(frameBytes(meta, rgb));
});

function update(next: any) {
  const previousEpoch = state?.epoch;
  state = next; world.state = state;
  if (!state.devices[cameraName].enabled) {
    const activeCamera = Object.keys(state.devices).find(name => state.devices[name].enabled);
    if (activeCamera) { cameraName = activeCamera; ($('camera-select') as HTMLSelectElement).value = activeCamera; }
  }
  if (previousEpoch && previousEpoch !== state.epoch) {
    Object.keys(cameraCache).forEach(k => delete cameraCache[k]);
    $('debug-empty').hidden = false; ($('debug-image') as HTMLImageElement).hidden = true;
    if (debugUrl) URL.revokeObjectURL(debugUrl); if (sourceUrl) URL.revokeObjectURL(sourceUrl); debugUrl = ''; sourceUrl = '';
    pendingSources.forEach(url => URL.revokeObjectURL(url)); pendingSources.clear(); clearPipeline();
    $('vision-diagnostics').textContent='感知诊断：等待 Python 输出。';
    $('debug-title').textContent = '代码处理结果'; $('debug-frame').textContent = 'WAITING';
  }
  $('speed').innerHTML = `${state.car.speed_mps.toFixed(2)} <em>m/s</em>`;
  $('steering').innerHTML = `${(state.car.steering_rad * 180 / Math.PI).toFixed(1)} <em>°</em>`;
  $('metric-label').textContent = state.experiment === 'lane' ? '横向偏离' : '入库静止';
  $('metric').innerHTML = `${(state.experiment === 'lane' ? state.metrics.lane_error_m : state.metrics.parking_hold_s).toFixed(3)} <em>${state.experiment === 'lane' ? 'm' : 's'}</em>`;
  const t = state.time; $('sim-time').textContent = `${Math.floor(t / 60).toString().padStart(2, '0')}:${(t % 60).toFixed(1).padStart(4, '0')}`;
  $('position').textContent = `X ${state.car.x.toFixed(2)} · Y ${state.car.y.toFixed(2)} · ${(state.car.yaw * 180 / Math.PI).toFixed(1)}°`;
  $('progress-label').textContent = state.experiment === 'lane' ? '完成圈数' : '任务状态';
  $('progress').innerHTML = state.experiment === 'lane' ? `${state.metrics.laps} <em>/ 3</em>` : (state.result === 'success' ? '已入库' : '待完成');
  const names: Record<string, string> = { ready: '准备就绪', running: '代码控制中', stopped: '实验已停止', manual: '手动控制', collision: '检测到碰撞', success: '实验完成', disconnected: '连接已中断' };
  $('task-state').textContent = names[state.result] || state.result;
  $('task-state').className = state.result === 'success' ? 'success' : state.result === 'collision' ? 'danger' : '';
  $('program-state').textContent = state.program_running ? 'RUNNING' : 'IDLE';
  ($('run-btn') as HTMLButtonElement).disabled = state.program_running || switching || !connected;
  $('events').textContent = `出界 ${state.metrics.departures} · 碰撞 ${state.metrics.collisions}`;
  const control=state.control || {};
  const source=({python:'Python 代码',manual:'手动指令',none:'尚无指令'} as any)[control.last_source] || control.last_source || '尚无指令';
  $('control-source').textContent=`控制来源：${source}${control.source_frame_id ? ' · 来源帧 #'+control.source_frame_id : ''} · ${!state.running ? '已停止' : control.active === false ? '指令已过期，自动停车' : '仿真指令龄 '+Number(control.age_s || 0).toFixed(2)+'s'}`;
  const requestedSpeed=Number(control.requested_speed_mps || 0), acceptedSpeed=Number(control.applied_speed_mps || 0);
  const requestedSteering=Number(control.requested_steering_rad || 0)*180/Math.PI, acceptedSteering=Number(control.applied_steering_rad || 0)*180/Math.PI;
  $('control-values').textContent=`请求 ${requestedSpeed.toFixed(2)} m/s · ${requestedSteering.toFixed(1)}° / 限幅后 ${acceptedSpeed.toFixed(2)} m/s · ${acceptedSteering.toFixed(1)}° / 实际 ${state.car.speed_mps.toFixed(2)} m/s · ${(state.car.steering_rad*180/Math.PI).toFixed(1)}°`;
  const limitWarning=$('control-limit-warning');limitWarning.hidden=control.limited!==true;
  if (control.limited===true) {
    const reasons=Array.isArray(control.limit_reasons) ? control.limit_reasons.map(String).filter(Boolean).join('；') : '';
    limitWarning.textContent=`指令已限幅：请求 ${requestedSpeed.toFixed(2)} m/s、${requestedSteering.toFixed(1)}°，接收 ${acceptedSpeed.toFixed(2)} m/s、${acceptedSteering.toFixed(1)}°。${reasons ? ' '+reasons : ' 请检查车辆物理参数中的速度与转角上限。'}`;
  }
  renderPhysics(state.physics);
  const score=state.score || {total:100,deductions:0,events:[]};
  $('score-total').textContent=String(score.total); $('score-deductions').textContent=`累计扣分 ${score.deductions} 分`;
  const list=$('score-events'); list.replaceChildren();
  for (const event of (score.events || []).slice(-5).reverse()) {const item=document.createElement('li');item.textContent=`${Number(event.time).toFixed(2)}s · ${event.label} · −${event.points} 分 · 余 ${event.total} 分`;list.append(item);}
  if (!list.children.length) {const item=document.createElement('li');item.textContent='尚无扣分事件。';list.append(item);}
  for (const r of state.ranges) {
    $('range-' + r.sensor).textContent = r.enabled === false ? '关闭' : r.valid ? r.distance_m.toFixed(2) : '≥3.00';
    ($('range-bar-' + r.sensor) as HTMLElement).style.width = `${r.enabled === false ? 0 : Math.max(4, (3 - Number(r.distance_m ?? 3)) / 3 * 100)}%`;
  }
  const d = state.devices[cameraName];
  $('camera-empty').hidden = !!d.enabled && !!cameraCache[cameraName];
  $('camera-canvas').style.visibility = d.enabled ? 'visible' : 'hidden';
  $('camera-empty').querySelector('b')!.textContent = d.enabled ? '等待相机采集…' : '摄像头未开启';
  $('camera-toggle').textContent = d.enabled ? '关闭预览' : '开启预览';
  $('camera-toggle').classList.toggle('on', d.enabled);
  $('camera-info').textContent = `${d.width} × ${d.height} · ${d.fps} Hz`;
  $('camera-status').textContent = ({ off: 'OFF', starting: 'STARTING', running: 'LIVE', waiting: 'WAITING' } as any)[d.status];
  $('frame-meta').textContent = d.enabled ? `采集 ${d.frames} 帧 · ${state.latency_p95_ms ? '控制延迟 P95 ' + state.latency_p95_ms + ' ms' : '等待控制反馈'}` : '等待代码开启设备';
}

function connect() {
  socket = new WebSocket(`ws://${location.host}/ws/ui`); socket.binaryType = 'arraybuffer';
  socket.onopen = () => { $('connection').textContent = '本地服务已连接'; $('connection-dot').className = 'connected'; };
  socket.onclose = () => { connected = false; ($('run-btn') as HTMLButtonElement).disabled = true; $('connection').textContent = '连接中断 · 正在重连'; $('connection-dot').className = ''; setTimeout(connect, 2000); };
  socket.onmessage = async event => {
    if (typeof event.data === 'string') {
      const msg = JSON.parse(event.data);
      if (msg.type === 'state') { connected = true; update(msg.state); }
      else if (msg.type === 'log') addLog(msg);
      else if (msg.type === 'error') toast(msg.message);
      else if (msg.type === 'frame_ack' && msg.camera === cameraName) $('camera-status').textContent = `LIVE · #${msg.frame_id}`;
    } else {
      const data = new Uint8Array(event.data), length = new DataView(data.buffer).getUint32(0);
      const h = JSON.parse(new TextDecoder().decode(data.subarray(4, 4 + length)));
      if (h.epoch !== state?.epoch) return;
      if (h.kind === 'pipeline') { decodePipeline(h,data.subarray(4+length)); return; }
      const blob = new Blob([data.subarray(4 + length)], { type: 'image/png' });
      if (h.kind === 'debug_source') {
        pendingSources.set(h.frame_id, URL.createObjectURL(blob)); pendingSourceData.set(h.frame_id,blob);
        if (pendingSources.size > 10) { const key = pendingSources.keys().next().value!; URL.revokeObjectURL(pendingSources.get(key)!); pendingSources.delete(key); pendingSourceData.delete(key); }
      }
      else if (h.kind === 'debug') {
        clearPipeline();
        if (sourceUrl) URL.revokeObjectURL(sourceUrl);
        sourceUrl = pendingSources.get(h.frame_id) || ''; pendingSources.delete(h.frame_id);
        if (debugUrl) URL.revokeObjectURL(debugUrl); debugUrl = URL.createObjectURL(blob);
        const image = $('debug-image') as HTMLImageElement; image.src = debugUrl; image.hidden = false; $('debug-empty').hidden = true;
        $('debug-title').textContent = h.title; $('debug-frame').textContent = `FRAME #${h.frame_id}`;
      }
    }
  };
}

async function init() {
  const bootstrap = await (await fetch('/api/bootstrap')).json();
  editor = new EditorView({ state: EditorState.create({ doc: bootstrap.code, extensions: [basicSetup, python(), keymap.of([indentWithTab]), EditorView.updateListener.of(update => {
    if (update.docChanged) {
      $('save-state').textContent = '正在保存…'; clearTimeout(savedTimer);
      savedTimer = setTimeout(() => action('save', { code: editor.state.doc.toString() }).then(() => $('save-state').textContent = '已自动保存').catch(() => $('save-state').textContent = '保存失败'), 1000);
    }
  }), EditorView.theme({ '&': { height: '100%', backgroundColor: '#fcfdfd', fontSize: '13px' }, '.cm-scroller': { overflow: 'auto', fontFamily: 'Cascadia Code, Consolas, monospace', lineHeight: '1.75' }, '.cm-gutters': { backgroundColor: '#f2f6f5', color: '#91a4a1', border: 'none' }, '.cm-activeLine': { backgroundColor: '#e9f3ef88' }, '.cm-content': { padding: '15px 0' } })] }), parent: $('editor') });
  experimentUI(bootstrap.state.experiment); update(bootstrap.state); bootstrap.logs.forEach(addLog); connect();
  try { await Promise.all([world.loadCar(), world.loadMap(state.experiment)]); $('loading').hidden = true; }
  catch (error) { $('loading').textContent = 'Blender 资产载入失败，请检查 assets 文件夹。'; console.error(error); }
  fpsInterval = setInterval(() => $('fps').textContent = `${Math.round(world.fps)} FPS`, 1000);
  setInterval(() => { if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'ping' })); }, 1000);
}

$('run-btn').onclick = guard(async () => { await action('run', { code: editor.state.doc.toString() }); });
$('stop-btn').onclick = guard(() => action('stop'));
$('reset-btn').onclick = guard(async () => { await action('reset'); toast('起点、设备和实验指标已重置。'); });
$('save-code').onclick = guard(async () => { await action('save', { code: editor.state.doc.toString() }); toast('代码已保存到本机。'); });
$('load-example').onclick = guard(async () => {
  const name = ($('example-select') as HTMLSelectElement).value;
  if (name === 'ultrasonic_stop') {
    clearTimeout(savedTimer);
    const response=await fetch('/api/load-example',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,code:editor.state.doc.toString()})});
    const payload=await response.json(); if(!response.ok)throw new Error(payload.detail || '示例载入失败'); location.reload();return;
  }
  clearTimeout(savedTimer);
  await action('save', { code: editor.state.doc.toString(), backup: true });
  if (state.program_running) await action('stop');
  const payload = await (await fetch('/api/examples/' + name)).json();
  editor.dispatch({ changes: { from: 0, to: editor.state.doc.length, insert: payload.code } }); toast('模板已载入。原代码可从本机数据目录找回。');
});
document.querySelectorAll<HTMLButtonElement>('[data-experiment]').forEach(button => button.onclick = guard(async () => {
  switching = true;
  clearTimeout(savedTimer);
  try {
    await action('save', { code: editor.state.doc.toString() });
    const experiment = button.dataset.experiment!;
    await action('experiment', { experiment }); await world.loadMap(experiment);
    document.querySelectorAll('[data-experiment]').forEach(b => b.classList.toggle('active', b === button));
    $('scene-title').textContent = experiment === 'lane' ? '综合挑战赛道' : '垂直倒库训练场';
  $('map-summary').textContent = experiment === 'lane' ? '连续 S 弯 · 组合弯 · 双车道 · 路侧设施' : '垂直车位 · 邻位车辆 · 超声波测距';
    $('result-summary').textContent = experiment === 'lane' ? '目标：通过图像识别保持在指定车道，连续完成 3 圈。' : '目标：完整进入车位、朝向误差 ≤10°，静止 2 秒且无碰撞。';
    cameraName = experiment === 'lane' ? 'front' : 'rear'; ($('camera-select') as HTMLSelectElement).value = cameraName;
    const data = await (await fetch('/api/bootstrap')).json();
    const defaultName = experiment === 'lane' ? 'lane_template' : 'parking_template';
    const code = data.code.includes('camera_intro') ? (await (await fetch('/api/examples/' + defaultName)).json()).code : data.code;
    editor.dispatch({ changes: { from: 0, to: editor.state.doc.length, insert: code } });
    ($('example-select') as HTMLSelectElement).value = defaultName;
  } finally { switching = false; }
}));
$('camera-select').onchange = () => { cameraName = ($('camera-select') as HTMLSelectElement).value; drawRaw(cameraName); if (state) update(state); };
$('camera-toggle').onclick = guard(() => action('device', { camera: cameraName, enabled: !state.devices[cameraName].enabled }));
document.querySelectorAll<HTMLButtonElement>('[data-view]').forEach(button => button.onclick = () => { world.setView(button.dataset.view!); document.querySelectorAll('[data-view]').forEach(b => b.classList.toggle('active', b === button)); });
$('clear-log').onclick = () => $('logs').replaceChildren();
for (const id of ['guide-btn', 'help-btn']) $(id).onclick = () => ($('guide-dialog') as HTMLDialogElement).showModal();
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
$('physics-stop-btn').onclick=guard(async()=>{await action('stop');if(state)state={...state,running:false,program_running:false};syncPhysicsEditing();});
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
  if (!sourceUrl || !debugUrl) { toast('先运行带有 node.show_image() 的图像处理程序。'); return; }
  ($('source-image') as HTMLImageElement).src = sourceUrl; ($('processed-image') as HTMLImageElement).src = debugUrl;
  $('compare-caption').textContent = $('debug-frame').textContent + ' · 数据源与处理结果来自同一采集帧';
  ($('compare-dialog') as HTMLDialogElement).showModal();
};
document.querySelectorAll<HTMLButtonElement>('.close-dialog').forEach(b => b.onclick = () => b.closest('dialog')!.close());
document.addEventListener('visibilitychange', () => { if (document.hidden && socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'hidden' })); });
window.addEventListener('beforeunload', () => { clearInterval(fpsInterval); socket?.close(); });
init().catch(e => { toast('启动失败：' + e.message); console.error(e); });
