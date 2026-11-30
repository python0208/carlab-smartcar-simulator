import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { displayPose, type CarPose, type MotionSnapshot } from './render-motion';

type CaptureState = { epoch: string; tick: number; time: number; car: CarPose };

export class World {
  renderer: THREE.WebGLRenderer;
  scene = new THREE.Scene();
  // A bounded depth range protects the millimetre-separated road markings.
  camera = new THREE.PerspectiveCamera(43, 1, .05, 65);
  controls: OrbitControls;
  car = new THREE.Group();
  map?: THREE.Object3D;
  mode = 'follow';
  ready = false;
  private latestState: any;
  private motion: MotionSnapshot[] = [];
  private displayedCar?: CarPose;
  private renderedEpoch = '';
  private lastDraw = performance.now();
  private targets: Record<string, THREE.WebGLRenderTarget> = {};
  private busy: Record<string, boolean> = {};
  private lastCapture: Record<string, number> = {};
  private mapVersion = 0;
  private mapExperiment = '';
  private noiseState = 1234567;
  private captures: (camera: string, meta: any, rgb: Uint8Array) => void;
  private deviceCameras: Record<string, THREE.PerspectiveCamera> = {};
  private wheels: THREE.Object3D[] = [];
  private steer: THREE.Object3D[] = [];
  private previousDistance = 0;
  private leds: Record<string, THREE.Mesh> = {};
  private sun: THREE.DirectionalLight;
  private shadowDirty = true;
  fps = 0;

  get state() { return this.latestState; }
  set state(next: any) {
    const previous = this.latestState;
    this.latestState = next;
    if (!next?.car) return;
    if (!previous || next.epoch !== previous.epoch || next.time < previous.time || !next.running) {
      this.motion = [];
    }
    const last = this.motion[this.motion.length - 1];
    if (!last || next.tick !== previous?.tick || next.epoch !== previous?.epoch) {
      this.motion.push({ time: next.time, arrivedAt: performance.now(), car: { ...next.car } });
      while (this.motion.length > 16) this.motion.shift();
    }
  }

  constructor(public host: HTMLElement, capture: (camera: string, meta: any, rgb: Uint8Array) => void) {
    this.captures = capture;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.18;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    // Campus geometry is static. A sensor render must never replace its shadow map.
    this.renderer.shadowMap.autoUpdate = false;
    this.scene.background = new THREE.Color('#c5d7dc');
    this.scene.fog = new THREE.Fog('#c5d7dc', 25, 65);
    this.scene.add(new THREE.HemisphereLight(0xe4f6ff, 0x8b9580, 2.2));
    this.sun = new THREE.DirectionalLight(0xfff2d8, 3.4);
    this.sun.position.set(-6, 14, 8); this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    Object.assign(this.sun.shadow.camera, { left: -12, right: 12, top: 11, bottom: -11, near: .5, far: 40 });
    this.sun.shadow.camera.updateProjectionMatrix();
    this.sun.shadow.bias = -.00008;
    this.sun.shadow.normalBias = .006;
    this.sun.shadow.autoUpdate = false;
    this.scene.add(this.sun);
    this.camera.position.set(9, 10, 11);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.maxPolarAngle = Math.PI * .47;
    this.controls.minDistance = .45; this.controls.maxDistance = 35;
    this.controls.addEventListener('start', () => this.mode = 'orbit');
    this.scene.add(this.car);
    // Stable local contact shading without baking a moving car into the campus shadow.
    const contact = new THREE.Mesh(new THREE.CircleGeometry(1, 32), new THREE.MeshBasicMaterial({
      color: 0x102c29, transparent: true, opacity: .16, depthWrite: false,
    }));
    contact.name = 'ego_contact_shadow';
    contact.rotation.x = -Math.PI / 2;
    contact.position.set(.13, .0003, 0); contact.scale.set(.225, .115, 1);
    this.car.add(contact);
    host.appendChild(this.renderer.domElement);
    new ResizeObserver(() => this.resize()).observe(host);
    this.renderer.setAnimationLoop(() => this.draw());
  }

  async loadCar() {
    const gltf = await new GLTFLoader().loadAsync('/assets/car.glb');
    this.car.add(gltf.scene);
    gltf.scene.traverse((node: any) => {
      // Moving shadow casters cannot be included in the once-baked campus shadow.
      if (node.isMesh) { node.castShadow = false; node.receiveShadow = true; }
      if (/^wheel_(fl|fr|rl|rr)$/.test(node.name)) this.wheels.push(node);
      if (/^steer_(fl|fr)$/.test(node.name)) this.steer.push(node);
      if (/^camera_led_(front|rear)$/.test(node.name) && node.isMesh) {
        node.material = node.material.clone(); this.leds[node.name.split('_').pop()!] = node;
      }
    });
    this.ready = true;
  }

  private disposeMap(map: THREE.Object3D) {
    const materials = new Set<THREE.Material>();
    map.traverse((o: any) => {
      if (o.isMesh) {
        o.geometry.dispose();
        for (const material of Array.isArray(o.material) ? o.material : [o.material]) materials.add(material);
      }
    });
    materials.forEach(m => m.dispose());
  }

  async loadMap(experiment: string) {
    const version = ++this.mapVersion;
    const gltf = await new GLTFLoader().loadAsync(`/assets/${experiment === 'lane' ? 'track' : 'parking'}.glb?v=1.3.0`);
    if (version !== this.mapVersion) { this.disposeMap(gltf.scene); return; }
    if (this.map) { this.scene.remove(this.map); this.disposeMap(this.map); }
    this.map = gltf.scene;
    const flatMaterials = new Set(['asphalt', 'line_white', 'bay_fill', 'lawn', 'lawn_light', 'path', 'soil', 'water']);
    this.map.traverse((node: any) => {
      if (!node.isMesh) return;
      const materials: THREE.Material[] = Array.isArray(node.material) ? node.material : [node.material];
      node.receiveShadow = true;
      node.castShadow = materials.some(material => !flatMaterials.has(material.name));
      for (const material of materials) {
        if (material.name === 'line_white' || material.name === 'bay_fill') {
          // Bias is only a small paint tie-breaker; Blender provides actual Z separation.
          material.polygonOffset = true; material.polygonOffsetFactor = -1; material.polygonOffsetUnits = -1;
        }
      }
    });
    this.scene.add(this.map);
    this.mapExperiment = experiment;
    this.shadowDirty = true;
    this.mode = 'follow';
  }

  resize() {
    const { width, height } = this.host.getBoundingClientRect();
    if (width <= 0 || height <= 0) return;
    this.renderer.setSize(width, height);
    this.camera.aspect = width / height; this.camera.updateProjectionMatrix();
  }

  setView(mode: string) {
    this.mode = mode;
    if (mode === 'overview') {
      this.camera.position.set(9, 12, 12); this.controls.target.set(0, 0, 0);
    } else if (mode === 'top') {
      this.camera.position.set(0, 16, .001); this.controls.target.set(0, 0, 0);
    }
  }

  private pose(car: CarPose) {
    this.car.position.set(car.x, 0, -car.y); this.car.rotation.y = car.yaw;
  }

  private steering(delta: number) {
    const radius = Math.abs(delta) < .00001 ? 1e9 : .26 / Math.tan(delta);
    this.steer.forEach(s => s.rotation.y = Math.atan(.26 / (radius + (s.name.endsWith('fl') ? -.09 : .09))));
  }

  private bakeCampusShadow() {
    if (!this.shadowDirty || !this.map) return;
    this.renderer.shadowMap.needsUpdate = true;
    this.sun.shadow.needsUpdate = true;
    this.renderer.setRenderTarget(null);
    this.renderer.render(this.scene, this.camera);
    this.renderer.shadowMap.needsUpdate = false;
    this.sun.shadow.needsUpdate = false;
    this.shadowDirty = false;
  }

  private draw() {
    const now = performance.now(), elapsed = Math.min(.1, (now - this.lastDraw) / 1000);
    this.lastDraw = now;
    this.fps = this.fps * .94 + (1 / Math.max(.001, elapsed)) * .06;
    const state = this.latestState;
    if (state?.car) {
      const epochChanged = this.renderedEpoch !== state.epoch;
      this.renderedEpoch = state.epoch;
      const c = (state.running ? displayPose(this.motion, now) : undefined) || { ...state.car };
      this.displayedCar = c;
      this.pose(c); this.steering(c.steering_rad);
      const distanceDelta = epochChanged ? 0 : c.distance_m - this.previousDistance;
      this.previousDistance = c.distance_m;
      if (Math.abs(distanceDelta) < .2) this.wheels.forEach(w => w.rotateZ(distanceDelta / .045 * (c.speed_mps < 0 ? -1 : 1)));
      for (const [name, mesh] of Object.entries(this.leds)) {
        const material = mesh.material as THREE.MeshStandardMaterial;
        material.emissive.set(state.devices[name]?.enabled ? '#6cebab' : '#182d2a');
        material.emissiveIntensity = state.devices[name]?.enabled ? 1 : .05;
      }
      if (this.mode === 'follow') {
        const target = new THREE.Vector3(c.x + Math.cos(c.yaw) * .18, .13, -c.y - Math.sin(c.yaw) * .18);
        const pos = target.clone().add(new THREE.Vector3(-Math.cos(c.yaw) * 1.18 + Math.sin(c.yaw) * .65, 1, Math.sin(c.yaw) * 1.18 + Math.cos(c.yaw) * .65));
        const blend = epochChanged ? 1 : 1 - Math.exp(-9 * elapsed);
        this.camera.position.lerp(pos, blend); this.controls.target.lerp(target, blend);
      }
      this.controls.update(elapsed);
      this.bakeCampusShadow();
      if (this.ready && this.map && this.mapExperiment === state.experiment) {
        for (const [name, device] of Object.entries(state.devices) as [string, any][]) {
          const period = 1000 / device.fps;
          if (device.enabled && !this.busy[name] && now - (this.lastCapture[name] || 0) >= period) {
            this.lastCapture[name] = now - ((now - (this.lastCapture[name] || 0)) % period);
            // Only the authoritative snapshot supplies sensor transforms and timestamps.
            this.capture(name, { ...device }, { epoch: state.epoch, tick: state.tick, time: state.time, car: { ...state.car } }).catch(console.error);
          }
        }
      }
    }
    this.renderer.setRenderTarget(null);
    this.renderer.render(this.scene, this.camera);
  }

  private async capture(name: string, d: any, state: CaptureState) {
    this.busy[name] = true;
    try {
      let target = this.targets[name];
      if (!target || target.width !== d.width || target.height !== d.height) {
        target?.dispose(); target = new THREE.WebGLRenderTarget(d.width, d.height, { depthBuffer: true });
        target.texture.colorSpace = THREE.SRGBColorSpace; this.targets[name] = target;
      }
      const camera = this.deviceCameras[name] ||= new THREE.PerspectiveCamera(50, 1, .03, 30);
      camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(d.fov / 2)) * d.height / d.width));
      camera.aspect = d.width / d.height; camera.updateProjectionMatrix();
      const c = state.car, heading = c.yaw + (name === 'rear' ? Math.PI : 0);
      const offset = name === 'front' ? .335 : -.085;
      camera.position.set(c.x + offset * Math.cos(c.yaw), d.height_m, -c.y - offset * Math.sin(c.yaw));
      camera.lookAt(camera.position.clone().add(new THREE.Vector3(Math.cos(heading), -Math.tan(THREE.MathUtils.degToRad(d.pitch)), -Math.sin(heading))));
      const rgba = new Uint8Array(d.width * d.height * 4);
      let readback: Promise<unknown>;
      const previousTarget = this.renderer.getRenderTarget();
      // All scene mutations are synchronous. No awaited callback can snap the visible car.
      try {
        this.pose(c); this.steering(c.steering_rad);
        this.renderer.setRenderTarget(target); this.renderer.render(this.scene, camera);
        this.renderer.setRenderTarget(previousTarget);
        readback = this.renderer.readRenderTargetPixelsAsync(target, 0, 0, d.width, d.height, rgba);
      } finally {
        this.renderer.setRenderTarget(previousTarget);
        if (this.displayedCar) { this.pose(this.displayedCar); this.steering(this.displayedCar.steering_rad); }
      }
      await readback;
      if (this.latestState?.epoch !== state.epoch || !this.latestState.devices[name].enabled) return;
      const rgb = new Uint8Array(d.width * d.height * 3);
      for (let y = 0; y < d.height; y++) for (let x = 0; x < d.width; x++) {
        const from = ((d.height - 1 - y) * d.width + x) * 4, to = (y * d.width + x) * 3;
        if (!d.noise) {
          rgb[to] = rgba[from]; rgb[to + 1] = rgba[from + 1]; rgb[to + 2] = rgba[from + 2];
        } else for (let k = 0; k < 3; k++) {
          this.noiseState = (1664525 * this.noiseState + 1013904223) >>> 0;
          rgb[to + k] = Math.max(0, Math.min(255, rgba[from + k] + ((this.noiseState / 4294967296) - .5) * d.noise * 3.46));
        }
      }
      this.captures(name, { epoch: state.epoch, tick: state.tick, time: state.time, width: d.width, height: d.height, camera: name, config: { fov: d.fov, pitch: d.pitch, height_m: d.height_m } }, rgb);
    } finally { this.busy[name] = false; }
  }
}
