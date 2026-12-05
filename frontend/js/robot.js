import { icon } from "./icons.js";

const COLORS = {
  shell: 0xf2f6fd,
  metal: 0xaebbd2,
  joint: 0x40547c,
  screen: 0x060d1f,
  cyan: 0x55c8f0,
  blue: 0x315eeb,
  amber: 0xf0a955,
  green: 0x5fd9ae,
};

const SATELLITES = [
  { key: "web_search", label: "Research", icon: "search", position: [-1.9, 0.85, -0.2] },
  { key: "calculator", label: "Calculator", icon: "calculator", position: [1.95, 0.55, -0.1] },
  { key: "file_reader", label: "Files", icon: "file-text", position: [-1.75, -0.85, 0.2] },
  { key: "agents", label: "Agents", icon: "network", position: [1.75, -1.05, 0.1] },
];

const STATE_LABELS = {
  idle: "Ready",
  thinking: "Thinking",
  executing: "Running tools",
  completed: "Completed",
  error: "Needs attention",
};

export async function mountRobot(container, options = {}) {
  container.classList.add("robot-stage");
  container.dataset.state = "idle";
  let THREE;
  try {
    if (options.disabled || !hasWebGL()) {
      return mountFallback(container);
    }
    THREE = await import("../assets/vendor/three.module.min.js");
    return new RobotScene(THREE, container, options);
  } catch (error) {
    console.warn("3D robot unavailable, using the CSS fallback.", error);
    return mountFallback(container);
  }
}

function hasWebGL() {
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("webgl2");
  context?.getExtension("WEBGL_lose_context")?.loseContext();
  return Boolean(context);
}

function mountFallback(container) {
  container.innerHTML = `
    <div class="css-robot" role="img" aria-label="NEXUS AI robot">
      <div class="css-halo"></div>
      <div class="css-head"><div class="css-face"><span></span><span></span></div></div>
      <div class="css-body"><div class="css-core"></div></div>
      <div class="css-arm css-arm-left"></div>
      <div class="css-arm css-arm-right"></div>
      <div class="css-shadow"></div>
    </div>`;
  return {
    isFallback: true,
    setState(state) {
      container.dataset.state = state;
    },
    wave() {},
    destroy() {
      container.innerHTML = "";
    },
  };
}

class RobotScene {
  constructor(THREE, container, options) {
    this.THREE = THREE;
    this.container = container;
    this.compact = Boolean(options.compact);
    this.lowPower = (navigator.hardwareConcurrency || 4) <= 4;
    this.calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.state = "idle";
    this.activeTool = null;
    this.stateStarted = 0;
    this.waveStarted = -10;
    this.nextBlink = 2;
    this.pointer = { x: 0, y: 0 };
    this.visible = true;
    this.lastFrame = 0;
    this.createRenderer();
    this.createLights();
    this.createRobot();
    this.createConnections();
    this.bindEvents();
    this.resize();
    this.renderer.setAnimationLoop((time) => this.tick(time));
  }

  createRenderer() {
    const THREE = this.THREE;
    this.renderer = new THREE.WebGLRenderer({ antialias: !this.lowPower, alpha: true, powerPreference: "low-power" });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, this.lowPower ? 1 : 1.75));
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.renderer.domElement.setAttribute("aria-label", "Animated NEXUS AI robot");
    this.container.innerHTML = "";
    this.container.append(this.renderer.domElement);
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(30, 1, 0.1, 100);
    this.scene.environment = this.createEnvironment();
  }

  createEnvironment() {
    const THREE = this.THREE;
    const room = new THREE.Scene();
    room.background = new THREE.Color(0x1b2b4d);
    const panels = [
      [0xffffff, 3.5, [0, 6, 2], [8, 4]],
      [0x9fd8ff, 2.2, [-7, 1, 2], [3, 7]],
      [0x4a6dff, 2.0, [7, 0, -2], [3, 7]],
      [0xffffff, 1.2, [2, 1, 8], [5, 3]],
    ];
    panels.forEach(([color, strength, position, size]) => {
      const material = new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(strength), side: THREE.DoubleSide });
      const panel = new THREE.Mesh(new THREE.PlaneGeometry(...size), material);
      panel.position.set(...position);
      panel.lookAt(0, 0, 0);
      room.add(panel);
    });
    const generator = new THREE.PMREMGenerator(this.renderer);
    this.environmentTarget = generator.fromScene(room, 0.04);
    generator.dispose();
    this.disposeTree(room);
    return this.environmentTarget.texture;
  }

  createLights() {
    const THREE = this.THREE;
    this.scene.add(new THREE.HemisphereLight(0xdcecff, 0x0b1630, 0.7));
    const key = new THREE.DirectionalLight(0xffffff, 1.4);
    key.position.set(2.5, 3, 4);
    const rim = new THREE.DirectionalLight(COLORS.cyan, 2.2);
    rim.position.set(-4, 1, -3);
    this.coreLight = new THREE.PointLight(COLORS.cyan, 1.2, 4);
    this.coreLight.position.set(0, -0.6, 1.2);
    this.scene.add(key, rim, this.coreLight);
  }

  material(color, settings = {}) {
    return new this.THREE.MeshStandardMaterial({ color, metalness: 0.28, roughness: 0.26, ...settings });
  }

  glow(color) {
    return new this.THREE.MeshBasicMaterial({ color, toneMapped: false });
  }

  mesh(geometry, material, position = [0, 0, 0], parent = this.robot) {
    const mesh = new this.THREE.Mesh(geometry, material);
    mesh.position.set(...position);
    parent.add(mesh);
    return mesh;
  }

  superellipsoid(width, height, depth, power) {
    const geometry = new this.THREE.SphereGeometry(1, 56, 40);
    const points = geometry.attributes.position;
    const shape = (value) => Math.sign(value) * Math.pow(Math.abs(value), power);
    for (let index = 0; index < points.count; index += 1) {
      points.setXYZ(
        index,
        shape(points.getX(index)) * width / 2,
        shape(points.getY(index)) * height / 2,
        shape(points.getZ(index)) * depth / 2,
      );
    }
    geometry.computeVertexNormals();
    return geometry;
  }

  createRobot() {
    this.robot = new this.THREE.Group();
    this.scene.add(this.robot);
    this.shellMaterial = this.material(COLORS.shell);
    this.metalMaterial = this.material(COLORS.metal, { metalness: 0.85, roughness: 0.22 });
    this.jointMaterial = this.material(COLORS.joint, { metalness: 0.7, roughness: 0.35 });
    this.accentMaterial = this.glow(COLORS.cyan);
    this.createHead();
    this.createTorso();
    this.arms = [this.createArm(-1), this.createArm(1)];
    this.createShadow();
  }

  createHead() {
    const THREE = this.THREE;
    this.head = new THREE.Group();
    this.head.position.y = 0.52;
    this.robot.add(this.head);
    this.mesh(this.superellipsoid(1.72, 1.14, 1.22, 0.68), this.shellMaterial, [0, 0, 0], this.head);
    const screen = new THREE.MeshPhysicalMaterial({ color: COLORS.screen, metalness: 0.1, roughness: 0.22, clearcoat: 0.6, clearcoatRoughness: 0.15, envMapIntensity: 0.18 });
    this.mesh(this.superellipsoid(1.38, 0.78, 0.34, 0.55), screen, [0, -0.02, 0.52], this.head);
    this.eyeMaterial = this.glow(COLORS.cyan);
    this.eyes = new THREE.Group();
    this.eyes.position.set(0, 0.03, 0.705);
    this.head.add(this.eyes);
    this.openEyes = [-0.26, 0.26].map((x) => this.mesh(new THREE.CapsuleGeometry(0.082, 0.1, 6, 18), this.eyeMaterial, [x, 0, 0], this.eyes));
    this.openEyes.forEach((eye) => (eye.scale.z = 0.3));
    this.happyEyes = [-0.26, 0.26].map((x) => this.mesh(new THREE.TorusGeometry(0.11, 0.032, 10, 28, Math.PI), this.eyeMaterial, [x, -0.04, 0], this.eyes));
    this.happyEyes.forEach((eye) => (eye.visible = false));
    this.signalDots = [-0.1, 0, 0.1].map((x) => this.mesh(new THREE.SphereGeometry(0.022, 10, 10), this.eyeMaterial, [x, -0.24, 0.7], this.head));
    [-1, 1].forEach((side) => {
      const pod = this.mesh(new THREE.CylinderGeometry(0.25, 0.25, 0.16, 36), this.metalMaterial, [side * 0.89, 0, 0], this.head);
      pod.rotation.z = Math.PI / 2;
      const ring = this.mesh(new THREE.TorusGeometry(0.15, 0.022, 10, 36), this.accentMaterial, [side * 0.975, 0, 0], this.head);
      ring.rotation.y = Math.PI / 2;
    });
    this.halo = new THREE.Group();
    this.halo.position.y = 0.77;
    this.head.add(this.halo);
    const arc = this.mesh(new THREE.TorusGeometry(0.46, 0.016, 8, 64, Math.PI * 1.55), this.metalMaterial, [0, 0, 0], this.halo);
    arc.rotation.x = Math.PI / 2;
    this.haloNode = this.mesh(new THREE.SphereGeometry(0.06, 18, 18), this.accentMaterial, [0.46, 0, 0], this.halo);
  }

  createTorso() {
    const THREE = this.THREE;
    const profile = [[0, -0.62], [0.2, -0.61], [0.34, -0.52], [0.48, -0.26], [0.57, 0.08], [0.55, 0.28], [0.42, 0.4], [0.2, 0.45], [0, 0.45]];
    const curve = new THREE.SplineCurve(profile.map(([x, y]) => new THREE.Vector2(x, y)));
    const points = curve.getPoints(48).map((point) => new THREE.Vector2(Math.max(point.x, 0), point.y));
    const torso = this.mesh(new THREE.LatheGeometry(points, 56), this.shellMaterial, [0, -0.7, 0]);
    torso.scale.z = 0.82;
    this.mesh(new THREE.CylinderGeometry(0.17, 0.22, 0.2, 32), this.jointMaterial, [0, -0.17, 0]);
    const collar = this.mesh(new THREE.TorusGeometry(0.34, 0.035, 12, 56), this.metalMaterial, [0, -0.3, 0]);
    collar.rotation.x = Math.PI / 2;
    collar.scale.y = 0.82;
    const plate = this.mesh(new THREE.CylinderGeometry(0.2, 0.2, 0.07, 6), this.jointMaterial, [0, -0.62, 0.455]);
    plate.rotation.x = Math.PI / 2;
    this.coreMaterial = this.glow(COLORS.cyan);
    this.core = this.mesh(new THREE.CylinderGeometry(0.095, 0.095, 0.04, 6), this.coreMaterial, [0, -0.62, 0.5]);
    this.core.rotation.x = Math.PI / 2;
    this.hoverRings = [0.34, 0.22].map((radius, index) => {
      const ring = this.mesh(new THREE.TorusGeometry(radius, 0.018, 8, 56), this.accentMaterial, [0, -1.46 - index * 0.13, 0]);
      ring.rotation.x = Math.PI / 2;
      return ring;
    });
  }

  createArm(side) {
    const THREE = this.THREE;
    const shoulder = new THREE.Group();
    shoulder.position.set(side * 0.7, -0.46, 0);
    this.robot.add(shoulder);
    this.mesh(new THREE.SphereGeometry(0.13, 24, 24), this.metalMaterial, [0, 0, 0], shoulder);
    const upper = this.mesh(new THREE.CapsuleGeometry(0.11, 0.3, 8, 20), this.shellMaterial, [side * 0.09, -0.3, 0], shoulder);
    upper.rotation.z = side * 0.22;
    this.mesh(new THREE.SphereGeometry(0.065, 18, 18), this.jointMaterial, [side * 0.16, -0.54, 0.01], shoulder);
    const hand = this.mesh(this.superellipsoid(0.23, 0.26, 0.2, 0.75), this.shellMaterial, [side * 0.2, -0.72, 0.04], shoulder);
    const band = this.mesh(new THREE.TorusGeometry(0.085, 0.013, 8, 28), this.accentMaterial, [0, 0.095, 0], hand);
    band.rotation.x = Math.PI / 2;
    return { shoulder, side };
  }

  createShadow() {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 128;
    const context = canvas.getContext("2d");
    const gradient = context.createRadialGradient(64, 64, 4, 64, 64, 62);
    gradient.addColorStop(0, "rgba(85, 200, 240, 0.42)");
    gradient.addColorStop(1, "rgba(85, 200, 240, 0)");
    context.fillStyle = gradient;
    context.fillRect(0, 0, 128, 128);
    const material = new this.THREE.MeshBasicMaterial({ map: new this.THREE.CanvasTexture(canvas), transparent: true, depthWrite: false });
    this.shadow = this.mesh(new this.THREE.PlaneGeometry(1.8, 1.8), material, [0, -1.82, 0], this.scene);
    this.shadow.rotation.x = -Math.PI / 2 + 0.28;
  }

  createConnections() {
    const THREE = this.THREE;
    const origin = new THREE.Vector3(0, -0.45, -0.35);
    const spread = this.compact ? 0.86 : 1;
    this.satellites = SATELLITES.map((definition, index) => {
      const anchor = new THREE.Vector3(...definition.position).multiplyScalar(spread);
      const middle = origin.clone().lerp(anchor, 0.5).add(new THREE.Vector3(0, 0.25, -0.35));
      const curve = new THREE.QuadraticBezierCurve3(origin, middle, anchor);
      const lineMaterial = new THREE.LineBasicMaterial({ color: COLORS.cyan, transparent: true, opacity: 0.2 });
      this.scene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(curve.getPoints(32)), lineMaterial));
      const pulse = this.mesh(new THREE.SphereGeometry(0.035, 12, 12), this.glow(COLORS.cyan), [0, 0, 0], this.scene);
      const chip = document.createElement("div");
      chip.className = "robot-chip";
      chip.innerHTML = `${icon(definition.icon)}<span>${definition.label}</span>`;
      this.container.append(chip);
      return { ...definition, anchor, curve, lineMaterial, pulse, chip, offset: index * 0.27 };
    });
    const positions = new Float32Array((this.lowPower ? 18 : 36) * 3);
    for (let index = 0; index < positions.length; index += 3) {
      const angle = index * 2.4;
      positions.set([Math.cos(angle) * (1.4 + (index % 7) * 0.14), Math.sin(index * 1.7) * 1.6, Math.sin(angle) * 0.8 - 0.9], index);
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    this.dust = new THREE.Points(geometry, new THREE.PointsMaterial({ color: 0x8fb4ff, size: 0.028, transparent: true, opacity: 0.65 }));
    this.scene.add(this.dust);
  }

  bindEvents() {
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(this.container);
    this.intersectionObserver = new IntersectionObserver((entries) => {
      this.visible = entries[entries.length - 1].isIntersecting;
    });
    this.intersectionObserver.observe(this.container);
    this.onPointerMove = (event) => {
      const box = this.container.getBoundingClientRect();
      this.pointer.x = clamp((event.clientX - box.left - box.width / 2) / window.innerWidth, -0.6, 0.6);
      this.pointer.y = clamp((event.clientY - box.top - box.height / 2) / window.innerHeight, -0.6, 0.6);
    };
    this.onClick = () => this.wave();
    this.onContextLost = (event) => {
      event.preventDefault();
      const state = this.state;
      this.destroy();
      Object.assign(this, mountFallback(this.container));
      this.setState(state);
    };
    window.addEventListener("pointermove", this.onPointerMove, { passive: true });
    this.container.addEventListener("click", this.onClick);
    this.renderer.domElement.addEventListener("webglcontextlost", this.onContextLost);
  }

  resize() {
    const { clientWidth: width, clientHeight: height } = this.container;
    if (!width || !height) {
      return;
    }
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    const halfAngle = Math.tan((this.camera.fov * Math.PI) / 360);
    const distance = Math.max(2.1 / halfAngle, 2.45 / (halfAngle * this.camera.aspect));
    this.camera.position.set(0, 0.12, distance);
    this.camera.lookAt(0, -0.12, 0);
    this.camera.updateProjectionMatrix();
  }

  setState(state, tool = null) {
    this.state = state;
    this.activeTool = tool;
    this.stateStarted = this.time || 0;
    this.container.dataset.state = state;
    this.container.setAttribute("aria-label", `Robot status: ${STATE_LABELS[state]}`);
    const color = state === "error" ? COLORS.amber : state === "completed" ? COLORS.green : COLORS.cyan;
    this.eyeMaterial.color.setHex(color);
    this.coreMaterial.color.setHex(color);
    const happy = state === "completed";
    this.openEyes.forEach((eye) => (eye.visible = !happy));
    this.happyEyes.forEach((eye) => (eye.visible = happy));
  }

  wave() {
    this.waveStarted = this.time || 0;
  }

  tick(milliseconds) {
    const interval = this.lowPower || this.calm ? 33 : 0;
    if (!this.visible || document.hidden || milliseconds - this.lastFrame < interval) {
      return;
    }
    const delta = Math.min((milliseconds - this.lastFrame) / 1000, 0.1);
    this.lastFrame = milliseconds;
    this.time = milliseconds / 1000;
    this.animateBody(this.time, delta);
    this.animateFace(this.time);
    this.animateConnections(this.time);
    this.renderer.render(this.scene, this.camera);
  }

  animateBody(time, delta) {
    const motion = this.calm ? 0.25 : 1;
    const working = this.state === "thinking" || this.state === "executing";
    const age = time - this.stateStarted;
    const hop = this.state === "completed" ? Math.max(0, Math.sin(Math.min(age * 4, Math.PI))) * 0.16 : 0;
    this.robot.position.y = (Math.sin(time * (working ? 2.1 : 1.25)) * 0.075 + hop) * motion;
    this.robot.rotation.y = damp(this.robot.rotation.y, this.pointer.x * 0.35 * motion, delta);
    let yaw = Math.sin(time * 0.55) * 0.13 + this.pointer.x * 0.5;
    let pitch = Math.sin(time * 0.8) * 0.025 + this.pointer.y * 0.25;
    let roll = Math.sin(time * 0.42) * 0.025;
    if (this.state === "thinking") {
      yaw = Math.sin(time * 1.9) * 0.28;
      roll = Math.sin(time * 1.3) * 0.11;
      pitch = -0.08;
    } else if (this.state === "executing") {
      const target = this.satellites.find((item) => item.key === this.activeTool);
      yaw = target ? target.anchor.x * 0.2 : Math.sin(time * 2.4) * 0.18;
      pitch = target ? -target.anchor.y * 0.1 : 0;
    } else if (this.state === "error") {
      yaw = age < 1 ? Math.sin(age * 16) * 0.16 * (1 - age) : 0;
      roll = 0.09;
    }
    this.head.rotation.y = damp(this.head.rotation.y, yaw * motion, delta);
    this.head.rotation.x = damp(this.head.rotation.x, pitch * motion, delta);
    this.head.rotation.z = damp(this.head.rotation.z, roll * motion, delta);
    const waveAge = time - this.waveStarted;
    this.arms.forEach(({ shoulder, side }) => {
      let swing = side * (0.04 + Math.sin(time * 1.25 + side) * 0.045);
      let forward = Math.sin(time * 0.9 + side * 1.4) * 0.06;
      if (working) {
        forward = -0.34 + Math.sin(time * 6 + side * 1.6) * 0.14;
      }
      if (side === 1 && waveAge < 1.8) {
        swing = 2.15 + Math.sin(waveAge * 12) * 0.28;
      }
      shoulder.rotation.z = damp(shoulder.rotation.z, swing * motion, delta);
      shoulder.rotation.x = damp(shoulder.rotation.x, forward * motion, delta);
    });
    this.halo.rotation.y += delta * (working ? 3.2 : 0.6) * motion;
    this.hoverRings.forEach((ring, index) => ring.scale.setScalar(1 + Math.sin(time * 3 - index * 1.4) * 0.07));
    this.shadow.scale.setScalar(1 - this.robot.position.y * 0.7);
  }

  animateFace(time) {
    if (time > this.nextBlink + 0.16) {
      this.nextBlink = time + 2.2 + Math.random() * 3.2;
    }
    const blinking = time > this.nextBlink;
    const working = this.state === "thinking" || this.state === "executing";
    const openness = blinking ? 0.1 : this.state === "error" ? 0.55 : working ? 1.08 : 1;
    const brightness = working ? 1.14 + Math.sin(time * 7) * 0.08 : 1;
    this.openEyes.forEach((eye) => eye.scale.set(brightness, openness * brightness, 0.3));
    this.eyes.position.x = working ? Math.sin(time * 2.7) * 0.045 : this.pointer.x * 0.08;
    this.signalDots.forEach((dot, index) => dot.scale.setScalar(working ? 0.7 + Math.max(0, Math.sin(time * 8 - index)) : 0.75));
    this.core.scale.setScalar(1 + Math.sin(time * (working ? 7 : 2)) * 0.09);
    this.coreLight.intensity = working ? 2.6 + Math.sin(time * 7) : 1.2;
    this.coreLight.color.copy(this.coreMaterial.color);
  }

  animateConnections(time) {
    const { clientWidth: width, clientHeight: height } = this.container;
    this.satellites.forEach((item) => {
      const active = this.state === "executing" && (item.key === this.activeTool || (!this.activeTool && item.key === "agents"));
      const thinking = this.state === "thinking" && item.key === "agents";
      const speed = active ? 1.1 : thinking ? 0.7 : 0.14;
      const progress = (time * speed + item.offset) % 1;
      item.pulse.position.copy(item.curve.getPoint(active ? progress : 1 - progress));
      item.pulse.scale.setScalar(active || thinking ? 1.6 : 0.8);
      item.lineMaterial.opacity = active ? 0.95 : thinking ? 0.6 : 0.2;
      const point = item.anchor.clone();
      point.y += Math.sin(time * 1.1 + item.offset * 9) * 0.045;
      point.project(this.camera);
      const half = item.chip.offsetWidth / 2 + 4;
      const x = clamp(((point.x + 1) / 2) * width, half, width - half);
      const y = ((1 - point.y) / 2) * height;
      item.chip.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
      item.chip.classList.toggle("is-active", active || thinking);
    });
    if (!this.calm) {
      this.dust.rotation.y = Math.sin(time * 0.12) * 0.25;
    }
  }

  disposeTree(root) {
    root.traverse((object) => {
      object.geometry?.dispose();
      const materials = [object.material].flat().filter(Boolean);
      materials.forEach((material) => {
        material.map?.dispose();
        material.dispose();
      });
    });
  }

  destroy() {
    this.renderer.setAnimationLoop(null);
    this.resizeObserver.disconnect();
    this.intersectionObserver.disconnect();
    window.removeEventListener("pointermove", this.onPointerMove);
    this.container.removeEventListener("click", this.onClick);
    this.renderer.domElement.removeEventListener("webglcontextlost", this.onContextLost);
    this.disposeTree(this.scene);
    this.environmentTarget.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    this.container.innerHTML = "";
  }
}

function clamp(value, minimum, maximum) {
  return Math.min(Math.max(value, minimum), maximum);
}

function damp(current, target, delta) {
  return current + (target - current) * Math.min(1, delta * 7);
}
