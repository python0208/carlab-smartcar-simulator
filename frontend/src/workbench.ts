export const workbench = `
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand" href="/" aria-label="CARLAB 首页"><span class="brand-mark" aria-hidden="true"></span>CARLAB</a>
    <span class="product-name">智能车实验室</span>
    <nav class="top-links" aria-label="帮助">
      <a href="/learn">接口与示例 <span aria-hidden="true">↗</span></a>
      <button id="guide-btn" class="text-btn">实验指南</button>
    </nav>
    <div class="connection"><i id="connection-dot"></i><span id="connection">正在连接</span></div>
  </div>
</header>
<main>
  <section class="workspace-heading">
    <div><h1>实验工作台</h1><p id="result-summary">视觉跟踪指定车道，连续完成 3 个有效圈。</p></div>
    <nav class="experiment-nav" id="experiment-nav" aria-label="选择实验">
      <button class="active" data-experiment="lane" aria-pressed="true">车道保持</button>
      <button data-experiment="parking" aria-pressed="false">垂直倒车入库</button>
    </nav>
  </section>

  <div class="runbar">
    <div class="run-status"><span class="status-pill" id="task-state" data-state="ready">准备就绪</span><span id="run-detail">载入「低速行驶演示」可验证小车运动。</span></div>
    <div class="run-toolbar">
      <button id="run-btn" class="primary" disabled><span class="play-icon" aria-hidden="true"></span>运行代码</button>
      <button id="pause-btn" class="secondary" disabled><span class="pause-icon" aria-hidden="true"></span>暂停</button>
      <button id="resume-btn" class="primary" hidden><span class="play-icon" aria-hidden="true"></span>继续</button>
      <button id="stop-btn" class="secondary" disabled><span class="stop-icon" aria-hidden="true"></span>停止</button>
      <button id="reset-btn" class="text-btn">重置</button>
    </div>
  </div>

  <div class="workspace">
    <section class="scene-card panel" aria-labelledby="scene-title">
      <div class="panel-heading">
        <div class="panel-title"><h2 id="scene-title">综合挑战赛道</h2><span id="map-summary" class="muted">双车道 · S 弯</span></div>
        <div class="scene-tools"><span id="fps" class="mono">— FPS</span><button id="physics-btn" class="text-btn">车辆参数</button></div>
      </div>
      <div class="scenario-toolbar" id="scenario-toolbar" hidden>
        <label id="variant-field">工况 <select id="scenario-variant" aria-label="实验工况"></select></label>
        <label>雷达 <select id="radar-profile" aria-label="雷达模式"><option value="basic">基础</option><option value="challenge">挑战</option></select></label>
        <label>种子 <input id="radar-seed" type="number" min="0" max="4294967295" step="1" value="7" aria-label="随机种子"></label>
      </div>
      <div id="stage">
        <div id="loading" class="stage-loading"><span class="spinner"></span>正在载入仿真场景</div>
        <div class="view-switch" aria-label="仿真视角">
          <button data-view="overview" class="active" aria-pressed="true">全景</button><button data-view="follow" aria-pressed="false">跟车</button><button data-view="top" aria-pressed="false">俯视</button>
        </div>
        <div class="scene-bottom"><span id="position" class="mono">X 0.00 · Y −3.70</span><span>拖动旋转 · 滚轮缩放</span></div>
      </div>
      <div class="telemetry">
        <div><small>实际车速</small><b id="speed">0.00 <em>m/s</em></b></div>
        <div><small>前轮转角</small><b id="steering">0.0 <em>°</em></b></div>
        <div><small>仿真时间</small><b id="sim-time">00:00.0</b></div>
        <div class="lap-box"><small id="progress-label">连续有效圈</small><b id="progress">0 <em>/ 3</em></b></div>
      </div>
    </section>

    <section class="editor-card panel" aria-labelledby="editor-title">
      <div class="panel-heading">
        <div class="panel-title"><span class="python-dot" aria-hidden="true"></span><h2 id="editor-title">Python 编辑器</h2></div>
        <a class="text-btn" href="/learn">控制示例 <span aria-hidden="true">↗</span></a>
      </div>
      <div class="editor-toolbar">
        <select id="example-select" aria-label="代码模板">
          <option value="">选择模板或示例</option>
          <optgroup label="可直接运行 · 车辆运动"><option value="drive_basics">低速行驶演示</option><option value="lane_reference">视觉车道保持参考</option><option value="parking_reference">倒库反馈控制参考</option><option value="ultrasonic_stop">超声波停车</option></optgroup>
          <optgroup label="可直接运行 · ADAS 参考"><option value="acc_follow_reference">ACC 跟车参考（弯道）</option><option value="lane_avoid_reference">施工避障参考</option><option value="aeb_reference">AEB 制动参考</option></optgroup>
          <optgroup label="练习模板 · 需要填写控制逻辑"><option value="lane_template">车道保持模板</option><option value="parking_template">垂直倒车入库模板</option><option value="acc_follow_template">ACC 跟车模板</option><option value="aeb_template">AEB 制动模板</option><option value="lane_avoid_template">车道保持＋避障模板</option></optgroup>
          <optgroup label="传感器演示 · 车辆静止"><option value="camera_intro">开启摄像头</option><option value="ultrasonic_intro">读取超声波</option></optgroup>
        </select>
        <button id="load-example" class="secondary">载入</button><button id="save-code" class="text-btn">保存</button>
      </div>
      <div class="file-tab"><div><span aria-hidden="true">●</span> student.py</div><small id="example-hint"></small></div>
      <div id="editor"></div>
      <div class="editor-footnote"><span>速度 m/s · 转角 rad</span><span id="save-state">保存在本机</span></div>
    </section>

    <section class="inspector panel" aria-label="实验诊断">
      <div class="inspector-heading" role="tablist" aria-label="实验诊断">
        <button type="button" role="tab" id="tab-perception" aria-selected="true" aria-controls="panel-perception">感知</button>
        <button type="button" role="tab" id="tab-radar" aria-selected="false" aria-controls="panel-radar" tabindex="-1" hidden>雷达</button>
        <button type="button" role="tab" id="tab-control" aria-selected="false" aria-controls="panel-control" tabindex="-1">控制与设备</button>
        <button type="button" role="tab" id="tab-results" aria-selected="false" aria-controls="panel-results" tabindex="-1">结果</button>
      </div>
      <div class="inspect-body" id="panel-perception" role="tabpanel" aria-labelledby="tab-perception">
        <div class="inspector-meta"><span id="frame-meta">等待代码开启设备</span><button class="text-btn" id="settings-btn">相机参数</button></div>
        <div class="sensor-grid">
          <article class="sensor-card"><div class="sensor-heading"><select id="camera-select" aria-label="摄像头选择"><option value="front">前视摄像头</option><option value="rear">后视摄像头</option></select><button id="camera-toggle" class="device-toggle">开启预览</button></div><div class="image-area"><canvas id="camera-canvas" aria-label="摄像头实时画面"></canvas><div id="camera-empty" class="image-empty"><b>摄像头未开启</b><small>通过 Python 或预览按钮启用</small></div></div><div class="sensor-footer"><span id="camera-status">已关闭</span><span id="camera-info">320 × 240 · 15 Hz</span></div></article>
          <article class="sensor-card"><div class="sensor-heading"><b id="debug-title">Python 图像处理</b><span class="mini-tag" id="debug-frame">等待输出</span></div><div class="image-area"><img id="debug-image" alt="Python 图像处理结果" hidden><div id="debug-empty" class="image-empty"><b>等待处理图像</b><small>通过 node.show_image() 或 show_pipeline()</small></div></div><div class="sensor-footer"><button id="compare-btn" class="text-btn">同帧原图</button><button id="pipeline-btn" class="text-btn">冻结并展开流程</button></div><div class="pipeline-picker" id="pipeline-picker" hidden><select id="stage-select" aria-label="图像处理阶段"></select></div></article>
        </div>
        <p id="vision-diagnostics" class="vision-diagnostics">Python 输出的实测像素与推算边界会分别标注。</p>
      </div>
      <div class="inspect-body" id="panel-radar" role="tabpanel" aria-labelledby="tab-radar" hidden>
        <div class="inspector-meta"><span id="radar-status">前向雷达未开启</span><a href="/learn#adas" class="text-btn">雷达接口 ↗</a></div>
        <div class="radar-layout">
          <canvas id="radar-canvas" width="400" height="286" aria-label="前向雷达俯视图"></canvas>
          <div class="radar-readout">
            <p class="muted" id="radar-frame"></p>
            <p class="muted" id="radar-spec"></p>
            <ol id="radar-hits" class="radar-hits"></ol>
          </div>
        </div>
      </div>
      <div class="inspect-body" id="panel-control" role="tabpanel" aria-labelledby="tab-control" hidden>
        <div class="inspector-meta"><span id="control-source">尚无控制指令</span><a href="/learn" class="text-btn">控制接口 ↗</a></div>
        <dl class="readout"><div><dt>Python 请求</dt><dd id="control-request">—</dd></div><div><dt>限幅后目标</dt><dd id="control-accepted">—</dd></div><div><dt>实测响应</dt><dd id="control-actual">—</dd></div></dl>
        <p id="control-limit-warning" class="control-limit-warning" role="status" hidden></p>
        <div class="readout-head"><h3>车载设备</h3><span id="control-cameras" class="muted"></span></div>
        <div class="range-content">${['front','rear','left','right'].map((n,i)=>`<div class="range-row"><span>${['前方','后方','左侧','右侧'][i]}</span><div class="range-track"><i id="range-bar-${n}"></i></div><b id="range-${n}">—</b></div>`).join('')}</div>
        <div class="readout-head"><h3>车辆动力学</h3><span id="physics-model" class="muted">等待物理数据</span><button class="text-btn" id="physics-details-btn">调整参数</button></div>
        <dl class="readout physics-values"><div><dt>横向加速度</dt><dd id="physics-lateral-accel">—</dd></div><div><dt>横向速度</dt><dd id="physics-lateral-speed">—</dd></div><div><dt>偏航角速度</dt><dd id="physics-yaw-rate">—</dd></div><div><dt>抓地利用</dt><dd id="physics-grip">—</dd><span class="grip-meter"><i id="physics-grip-bar"></i></span></div></dl>
        <div class="physics-readout-foot"><span id="physics-limits">等待车辆参数</span><span id="physics-slip" class="physics-slip">等待轮胎状态</span></div>
      </div>
      <div class="inspect-body" id="panel-results" role="tabpanel" aria-labelledby="tab-results" hidden>
        <div class="score-heading"><div id="score-mark"><span>练习分</span><strong id="score-total">100</strong><span>/ 100</span></div><a id="download-report" class="secondary" href="/api/experiments/latest-report" hidden>下载最近报告</a></div>
        <p id="events" class="muted"></p>
        <figure id="adas-trace" class="adas-trace" hidden>
          <canvas id="adas-chart" width="640" height="160" aria-label="实验结果时间曲线"></canvas>
          <figcaption id="adas-chart-label" class="muted"></figcaption>
        </figure>
        <dl class="readout">
          <div><dt id="metric-label">平均横向误差</dt><dd id="metric">—</dd></div><div><dt id="secondary-metric-label">最大横向误差</dt><dd id="secondary-metric">—</dd></div><div><dt id="third-metric-label">累计有效圈</dt><dd id="third-metric">—</dd></div>
        </dl>
        <div class="readout-head"><h3>实验记录</h3><span id="score-deductions" class="muted"></span><a id="result-rules" href="/learn#scoring" class="text-btn">扣分规则 ↗</a></div>
        <ol id="score-events" class="score-events"><li>尚无扣分事件。</li></ol>
      </div>
    </section>

    <section class="console-card panel">
      <div class="panel-heading"><div class="panel-title"><h2>运行日志</h2><span id="program-state" class="muted">等待运行</span></div><button id="clear-log" class="text-btn">清空</button></div>
      <div id="logs" role="log"><p class="welcome-log">Python 输出与运行错误会显示在这里。</p></div>
    </section>
  </div>
</main>
<dialog id="guide-dialog"><button class="close-dialog" aria-label="关闭">×</button><h2>你的第一个闭环实验</h2><ol><li><b>连接设备</b><p>载入「开启摄像头」，运行代码。前视相机开始采集，右侧显示 Python 灰度处理结果。</p></li><li><b>编写控制</b><p>载入实验练习模板，订阅图像或车辆状态，发布速度和前轮转角。定时发送指令，超过 0.5 秒未更新会停车。</p></li><li><b>观察反馈</b><p>对比原始图和处理图，观察实际车速、转角、偏离和距离。查看对应原始帧可核对算法输入。</p></li><li><b>完成任务</b><p>车道保持连续 3 个有效圈；倒库完整进入车位、朝向误差 ≤10°，静止 2 秒且无碰撞。用参考程序理解方法，再完成自己的代码。</p></li></ol><p class="note">代码在本机以你的用户权限运行。切到后台会暂停实验。回到页面后点击继续；停止或关闭页面会结束本次实验。</p><a href="/api/guide" target="_blank">查看完整接口与部署说明</a></dialog>
<dialog id="settings-dialog"><button class="close-dialog" aria-label="关闭">×</button><h2>摄像头参数</h2><p>参数作用于当前选中的仿真摄像头，下一帧开始生效。</p><form id="settings-form"><label>水平视场角 <input type="number" name="fov" min="35" max="110" value="70"/> °</label><label>向下俯仰角 <input type="number" name="pitch" min="0" max="60" value="18"/> °</label><label>安装高度 <input type="number" name="height_m" min="0.10" max="0.5" step="0.01" value="0.18"/> m</label><label>采样频率 <input type="number" name="fps" min="1" max="20" value="15"/> Hz</label><label>图像噪声 <input type="number" name="noise" min="0" max="30" value="0"/></label><label>分辨率 <select name="resolution"><option value="320,240">320 × 240</option><option value="640,480">640 × 480</option><option value="160,120">160 × 120</option></select></label><button class="primary" type="submit">应用参数</button></form></dialog>
<dialog id="physics-dialog" aria-labelledby="physics-dialog-title"><button class="close-dialog" aria-label="关闭">×</button><h2 id="physics-dialog-title">车辆物理参数</h2><p>这些是未实车标定的教学参数。速度指令先经过限幅，再由执行机构与轮胎响应形成实际运动。</p><div class="physics-edit-status"><span id="physics-edit-status">正在读取车辆参数…</span><button type="button" class="secondary" id="physics-stop-btn" hidden>停止实验后编辑</button></div><form id="physics-form"><fieldset class="physics-fields" id="physics-fields"><label>最高前进速度 <span><input type="number" name="max_speed_mps" min="0.1" max="6" step="0.1" required aria-label="最高前进速度"/> m/s</span></label><label>最高倒车速度 <span><input type="number" name="max_reverse_mps" min="0.1" max="3" step="0.1" required aria-label="最高倒车速度"/> m/s</span></label><label>路面抓地系数 <span><input type="number" name="friction" min="0.1" max="1.2" step="0.05" required aria-label="路面抓地系数"/></span></label><label>转向响应时间常数 <span><input type="number" name="steering_tau_s" min="0.02" max="0.5" step="0.01" required aria-label="转向响应时间常数"/> s</span></label><label>执行指令延迟 <span><input type="number" name="command_delay_s" min="0" max="0.3" step="0.01" required aria-label="执行指令延迟"/> s</span></label><label>最大加速度 <span><input type="number" name="max_accel_mps2" min="0.2" max="3" step="0.1" required aria-label="最大加速度"/> m/s²</span></label><label>最大制动减速度 <span><input type="number" name="max_brake_mps2" min="0.2" max="5" step="0.1" required aria-label="最大制动减速度"/> m/s²</span></label></fieldset><p class="physics-parameter-note">较低抓地系数会减少轮胎可提供的横向力；较大的转向响应时间和指令延迟会增加控制滞后。2 m/s 能否通过弯道取决于曲率、抓地力和控制效果。</p><p id="physics-error" class="physics-error" role="alert" hidden></p><button class="primary" type="submit" id="physics-apply-btn" disabled>应用车辆参数</button></form></dialog>
<dialog id="pipeline-dialog"><button class="close-dialog" aria-label="关闭">×</button><h2>同一帧 · 完整处理流程</h2><p id="pipeline-caption"></p><div id="pipeline-metrics" class="pipeline-metrics"></div><div id="pipeline-gallery" class="pipeline-gallery"></div><p class="pipeline-legend">黄色：左侧实测像素/拟合 · 紫色：右侧实测像素/拟合 · 绿色：估算中心线 · 橙色虚线：根据另一侧与车道宽度推算，当前帧未检测到。</p></dialog><dialog id="compare-dialog"><button class="close-dialog" aria-label="关闭">×</button><h2>同一采集帧对照</h2><p id="compare-caption"></p><div class="compare-images"><figure><img id="source-image" alt="算法实际接收的原始帧"/><figcaption>Python 收到的原始帧</figcaption></figure><figure><img id="processed-image" alt="对应处理结果"/><figcaption>Python 处理结果</figcaption></figure></div></dialog><div id="toast" role="status"></div>`;
