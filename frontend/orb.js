// 3D animated "AI core" built with Three.js.
// It changes colour and movement with the assistant's state:
//   idle (orange) · listening (cyan) · thinking (purple) · speaking (green)
(function () {
  if (typeof THREE === "undefined") {
    window.setOrbState = () => {};
    return;
  }

  const canvas = document.getElementById("orb-canvas");
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 100);
  camera.position.z = 9;

  // everything that makes up the orb sits in one group, raised above the welcome text
  const orb = new THREE.Group();
  orb.position.y = 2.0;
  orb.scale.setScalar(0.75);
  scene.add(orb);

  const STATES = {
    idle:      { color: new THREE.Color("#ff7a3d"), amp: 0.05, speed: 0.8, spin: 0.15 },
    listening: { color: new THREE.Color("#22d3ee"), amp: 0.16, speed: 3.0, spin: 0.35 },
    thinking:  { color: new THREE.Color("#a855f7"), amp: 0.10, speed: 2.2, spin: 0.9 },
    speaking:  { color: new THREE.Color("#34d399"), amp: 0.14, speed: 4.0, spin: 0.3 },
  };
  let target = STATES.idle;
  const current = { color: STATES.idle.color.clone(), amp: 0.05, speed: 0.8, spin: 0.15 };

  // --- particle sphere (the core) ---
  const base = new THREE.IcosahedronGeometry(1.6, 5);
  const basePos = base.attributes.position.array.slice();
  const count = basePos.length / 3;
  const phases = new Float32Array(count);
  for (let i = 0; i < count; i++) phases[i] = Math.random() * Math.PI * 2;

  const coreGeo = new THREE.BufferGeometry();
  coreGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(basePos), 3));
  const coreMat = new THREE.PointsMaterial({
    size: 0.035, color: current.color, transparent: true, opacity: 0.95,
    blending: THREE.AdditiveBlending, depthWrite: false,
  });
  const core = new THREE.Points(coreGeo, coreMat);
  orb.add(core);

  // --- wireframe shell ---
  const shellMat = new THREE.MeshBasicMaterial({ color: current.color, wireframe: true, transparent: true, opacity: 0.12 });
  const shell = new THREE.Mesh(new THREE.IcosahedronGeometry(2.05, 1), shellMat);
  orb.add(shell);

  // --- orbit rings ---
  const rings = [];
  [2.5, 2.9, 3.3].forEach((r, i) => {
    const mat = new THREE.MeshBasicMaterial({ color: current.color, transparent: true, opacity: 0.25 - i * 0.05 });
    const ring = new THREE.Mesh(new THREE.TorusGeometry(r, 0.008, 8, 160), mat);
    ring.rotation.x = Math.PI / 2 + (i - 1) * 0.5;
    ring.rotation.y = i * 0.6;
    orb.add(ring);
    rings.push(ring);
  });

  // --- background stars ---
  const starGeo = new THREE.BufferGeometry();
  const stars = new Float32Array(900 * 3);
  for (let i = 0; i < stars.length; i++) stars[i] = (Math.random() - 0.5) * 40;
  starGeo.setAttribute("position", new THREE.BufferAttribute(stars, 3));
  const starField = new THREE.Points(starGeo, new THREE.PointsMaterial({ size: 0.03, color: 0x8892b0, transparent: true, opacity: 0.6 }));
  scene.add(starField);

  // --- mouse parallax ---
  const mouse = { x: 0, y: 0 };
  window.addEventListener("mousemove", (e) => {
    mouse.x = (e.clientX / window.innerWidth - 0.5) * 2;
    mouse.y = (e.clientY / window.innerHeight - 0.5) * 2;
  });

  function resize() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  window.addEventListener("resize", resize);
  resize();

  const clock = new THREE.Clock();
  function animate() {
    requestAnimationFrame(animate);
    const t = clock.getElapsedTime();

    // smoothly move towards the target state
    current.color.lerp(target.color, 0.05);
    current.amp += (target.amp - current.amp) * 0.05;
    current.speed += (target.speed - current.speed) * 0.05;
    current.spin += (target.spin - current.spin) * 0.05;
    [coreMat, shellMat, ...rings.map((r) => r.material)].forEach((m) => m.color.copy(current.color));

    // wave the particles
    const pos = coreGeo.attributes.position.array;
    for (let i = 0; i < count; i++) {
      const ix = i * 3;
      const wave = 1 + current.amp * Math.sin(t * current.speed + phases[i] + basePos[ix + 1] * 2);
      pos[ix] = basePos[ix] * wave;
      pos[ix + 1] = basePos[ix + 1] * wave;
      pos[ix + 2] = basePos[ix + 2] * wave;
    }
    coreGeo.attributes.position.needsUpdate = true;

    core.rotation.y += current.spin * 0.01;
    core.rotation.x = Math.sin(t * 0.3) * 0.2;
    shell.rotation.y -= current.spin * 0.006;
    shell.rotation.z += 0.001;
    rings.forEach((r, i) => (r.rotation.z += (0.002 + i * 0.001) * (1 + current.spin)));
    starField.rotation.y += 0.0004;

    const pulse = 1 + Math.sin(t * current.speed) * current.amp * 0.3;
    core.scale.setScalar(pulse);

    camera.position.x += (mouse.x * 0.6 - camera.position.x) * 0.04;
    camera.position.y += (-mouse.y * 0.4 - camera.position.y) * 0.04;
    camera.lookAt(0, 0, 0);
    renderer.render(scene, camera);
  }
  animate();

  window.setOrbState = (name) => { target = STATES[name] || STATES.idle; };
})();
