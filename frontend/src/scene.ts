import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { displayPose, type CarPose, type MotionSnapshot } from './render-motion';

export type SceneSpec = { id: string; map_id: string; length_m: number };
type ActorPose = { id: string; kind: 'vehicle' | 'cone' | 'barrier' | 'zone_entry' | 'zone_exit'; x: number; y: number; yaw: number; speed: number };
type CaptureState = { epoch: string; capture_generation: number; tick: number; time: number; car: CarPose; actors: ActorPose[] };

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
  private mapSpec?: SceneSpec;
  private actorTemplates: Partial<Record<ActorPose['kind'], THREE.Object3D>> = {};
  private actorMeshes = new Map<string, THREE.Object3D>();
  private actorMotions = new Map<string, MotionSnapshot[]>();
  private displayedActors: ActorPose[] = [];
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
      this.actorMotions.clear();
    }
    const last = this.motion[this.motion.length - 1];
    if (!last || next.tick !== previous?.tick || next.epoch !== previous?.epoch) {
      const arrivedAt = performance.now();
      this.motion.push({ time: next.time, arrivedAt, car: { ...next.car } });
      while (this.motion.length > 16) this.motion.shift();
      for (const actor of (next.adas?.actors || []) as ActorPose[]) {
        if (actor.kind !== 'vehicle') continue;
        const history = this.actorMotions.get(actor.id) || [];
        history.push({ time: next.time, arrivedAt, car: {
          ...actor, speed_mps: actor.speed, steering_rad: 0, distance_m: 0,
        } });
        while (history.length > 16) history.shift();
        this.actorMotions.set(actor.id, history);
      }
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
    const lead = gltf.scene.clone();
    lead.traverse(node => {
      if (!(node instanceof THREE.Mesh)) return;
      const tint = (material: THREE.Material) => {
        if (!(material instanceof THREE.MeshStandardMaterial) ||
            !['teal','teal_dark'].includes(material.name)) return material;
        const copy = material.clone();
        copy.color.set(material.name === 'teal' ? '#d2863d' : '#73502a');
        return copy;
      };
      node.material = Array.isArray(node.material) ? node.material.map(tint) : tint(node.material);
    });
    this.actorTemplates.vehicle = lead;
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

  async loadMap(spec: SceneSpec) {
    const version = ++this.mapVersion;
    const loader = new GLTFLoader();
    const workZone = spec.id === 'lane_avoid' && !this.actorTemplates.cone
      ? Promise.all((['cone','barrier','zone_entry','zone_exit'] as const).map(async kind => {
          const model=await loader.loadAsync(`/assets/workzone_${kind}.glb`);
          this.actorTemplates[kind]=model.scene;
        }))
      : Promise.resolve(undefined);
    const revision=spec.map_id==='riverside' ? 'acc-circuit' : '1.5.0';
    const [gltf] = await Promise.all([loader.loadAsync(`/assets/${spec.map_id}.glb?v=${revision}`), workZone]);
    if (version !== this.mapVersion) { this.disposeMap(gltf.scene); return; }
    if (this.map) { this.scene.remove(this.map); this.disposeMap(this.map); }
    this.map = gltf.scene;
    const flatMaterials = new Set(['river_asphalt','test_asphalt','river_teal','asphalt', 'line_white', 'bay_fill', 'lawn', 'lawn_light', 'path', 'soil', 'water']);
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
    this.mapSpec = spec;
    const mood = spec.map_id === 'riverside' ? '#b9ced3' : spec.map_id === 'braking_lab' ? '#d8cbb8' : '#c5d7dc';
    (this.scene.background as THREE.Color).set(mood);
    (this.scene.fog as THREE.Fog).color.set(mood);
    const length = spec.map_id==='riverside' ? 0 : spec.length_m;
    const extent = length > 0 ? length*.63 : 12;
    this.sun.position.set(-6+length/2,14,8);
    this.sun.target.position.set(length/2,0,0);
    this.scene.add(this.sun.target);
    Object.assign(this.sun.shadow.camera,{left:-extent,right:extent});
    this.sun.shadow.camera.updateProjectionMatrix();
    this.shadowDirty = true;
    this.mode = 'follow';
  }

  resize() {
    const { width, height } = this.host.getBoundingClientRect();
    if (width <= 0 || height <= 0) return;
    this.renderer.setSize(width, height);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    if (this.mode === 'overview') this.setView('overview');
  }

  setView(mode: string) {
    this.mode = mode;
    if (mode === 'overview') {
      const length = this.mapSpec?.map_id==='riverside' ? 0 : this.mapSpec?.length_m || 0;
      const scale = Math.max(1, 1.55 / this.camera.aspect) * (this.mapSpec?.id === 'parking' ? .58 : 1);
      if (length) {
        this.camera.position.set(length/2+length*.17*scale, length*.54*scale, length*.68*scale);
        this.controls.target.set(length/2,0,0);
      } else {
        this.camera.position.set(9.6 * scale, 13 * scale, 13 * scale);
        this.controls.target.set(0, 0, 0);
      }
    } else if (mode === 'top') {
      const length = this.mapSpec?.map_id==='riverside' ? 0 : this.mapSpec?.length_m || 0;
      this.camera.position.set(length/2, length ? Math.max(14,length * .78 / this.camera.aspect) : 16, .001);
      this.controls.target.set(length/2, 0, 0);
    }
  }

  private positionActors(actors: ActorPose[]) {
    const ids = new Set(actors.map(actor => actor.id));
    for (const [id, node] of this.actorMeshes) {
      if (!ids.has(id)) { this.scene.remove(node); this.actorMeshes.delete(id); }
    }
    for (const actor of actors) {
      let node = this.actorMeshes.get(actor.id);
      if (!node) {
        node = this.actorTemplates[actor.kind]?.clone();
        if (!node) continue;
        node.name = actor.id;
        node.traverse(child => { if (child instanceof THREE.Mesh) { child.castShadow = false; child.receiveShadow = true; } });
        this.actorMeshes.set(actor.id,node);
        this.scene.add(node);
      }
      node.position.set(actor.x,0,-actor.y);
      node.rotation.y=actor.yaw;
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
      const actors = this.mapSpec?.id === state.experiment && state.adas
        ? [...state.adas.actors,...state.adas.markers] as ActorPose[] : [];
      this.displayedActors = actors.map(actor => {
        const pose = state.running && displayPose(this.actorMotions.get(actor.id) || [],now);
        return pose ? { ...actor, x:pose.x, y:pose.y, yaw:pose.yaw } : actor;
      });
      this.positionActors(this.displayedActors);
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
        const lookAhead=state.experiment==='acc_follow' || state.experiment==='aeb' ? .82 : .18;
        const target = new THREE.Vector3(c.x + Math.cos(c.yaw) * lookAhead, .13, -c.y - Math.sin(c.yaw) * lookAhead);
        const pos = target.clone().add(new THREE.Vector3(-Math.cos(c.yaw) * 1.18 + Math.sin(c.yaw) * .65, 1, Math.sin(c.yaw) * 1.18 + Math.cos(c.yaw) * .65));
        const blend = epochChanged ? 1 : 1 - Math.exp(-9 * elapsed);
        this.camera.position.lerp(pos, blend); this.controls.target.lerp(target, blend);
      }
      this.controls.update(elapsed);
      this.bakeCampusShadow();
      if (this.ready && this.map && this.mapSpec?.id === state.experiment && !document.hidden && state.result !== 'paused') {
        for (const [name, device] of Object.entries(state.devices) as [string, any][]) {
          const period = 1000 / device.fps;
          if (device.enabled && !this.busy[name] && now - (this.lastCapture[name] || 0) >= period) {
            this.lastCapture[name] = now - ((now - (this.lastCapture[name] || 0)) % period);
            // Only the authoritative snapshot supplies sensor transforms and timestamps.
            this.capture(name, { ...device }, { epoch: state.epoch, capture_generation: state.capture_generation, tick: state.tick, time: state.time, car: { ...state.car }, actors }).catch(console.error);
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
        this.positionActors(state.actors);
        this.renderer.setRenderTarget(target); this.renderer.render(this.scene, camera);
        this.renderer.setRenderTarget(previousTarget);
        readback = this.renderer.readRenderTargetPixelsAsync(target, 0, 0, d.width, d.height, rgba);
      } finally {
        this.renderer.setRenderTarget(previousTarget);
        if (this.displayedCar) { this.pose(this.displayedCar); this.steering(this.displayedCar.steering_rad); }
        this.positionActors(this.displayedActors);
      }
      await readback;
      if (this.latestState?.epoch !== state.epoch || this.latestState.capture_generation !== state.capture_generation || this.latestState.result === 'paused' || document.hidden || !this.latestState.devices[name].enabled) return;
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
      this.captures(name, { epoch: state.epoch, capture_generation: state.capture_generation, tick: state.tick, time: state.time, width: d.width, height: d.height, camera: name, config: { fov: d.fov, pitch: d.pitch, height_m: d.height_m } }, rgb);
    } finally { this.busy[name] = false; }
  }
}
