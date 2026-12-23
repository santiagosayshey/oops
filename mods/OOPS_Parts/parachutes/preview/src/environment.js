import * as THREE from 'three';
import { createGrassTexture, createRunwayTexture } from './textures.js';

export function buildEnvironment(scene) {
  const envGroup = new THREE.Group();
  scene.add(envGroup);

  // Sky gradient dome (procedural vertex-colored sphere, zero external assets)
  const skyGeo = new THREE.SphereGeometry(2800, 32, 20);
  const posAttr = skyGeo.attributes.position;
  const colors = [];
  const zenith = new THREE.Color('#275ca8');
  const midSky = new THREE.Color('#6ca7dc');
  const horizon = new THREE.Color('#d2e4f0');
  const groundHaze = new THREE.Color('#8ea289');
  const tmp = new THREE.Color();

  for (let i = 0; i < posAttr.count; i++) {
    const y = posAttr.getY(i) / 2800;
    if (y >= 0) {
      const t = Math.pow(Math.min(1, y), 0.52);
      if (t < 0.35) {
        tmp.copy(horizon).lerp(midSky, t / 0.35);
      } else {
        tmp.copy(midSky).lerp(zenith, (t - 0.35) / 0.65);
      }
    } else {
      tmp.copy(horizon).lerp(groundHaze, Math.min(1, -y * 5));
    }
    colors.push(tmp.r, tmp.g, tmp.b);
  }
  skyGeo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  const skyMat = new THREE.MeshBasicMaterial({
    vertexColors: true,
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
  });
  const skyDome = new THREE.Mesh(skyGeo, skyMat);
  envGroup.add(skyDome);

  // Subtle atmospheric haze
  scene.fog = new THREE.FogExp2('#c6dceb', 0.00045);

  // Lighting: bright Kerbol sun + hemisphere sky/grass fill + gentle rim
  const hemi = new THREE.HemisphereLight('#b9dcff', '#5c6b47', 0.72);
  scene.add(hemi);

  const sun = new THREE.DirectionalLight('#fff6e5', 2.35);
  sun.position.set(65, 115, 55);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.camera.near = 10;
  sun.shadow.camera.far = 360;
  const d = 52;
  sun.shadow.camera.left = -d;
  sun.shadow.camera.right = d;
  sun.shadow.camera.top = d;
  sun.shadow.camera.bottom = -d;
  sun.shadow.bias = -0.00045;
  sun.shadow.normalBias = 0.03;
  scene.add(sun);
  scene.add(sun.target);

  const rim = new THREE.DirectionalLight('#8bb8e8', 0.42);
  rim.position.set(-70, 35, -60);
  scene.add(rim);

  // Lush KSC grassy plain
  const grassTex = createGrassTexture();
  const groundMat = new THREE.MeshStandardMaterial({
    map: grassTex,
    roughness: 0.92,
    metalness: 0.0,
  });
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(3600, 3600), groundMat);
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  envGroup.add(ground);

  // Capsule Drop Scenario Prop Group: landing target pad + distant KSC skyline
  const capsuleProps = new THREE.Group();
  envGroup.add(capsuleProps);

  // Subtle landing zone cross/ring marker on the grass so descent speed & lateral drift read cleanly
  const ringMat = new THREE.MeshStandardMaterial({
    color: '#c9cfd6',
    roughness: 0.85,
    polygonOffset: true,
    polygonOffsetFactor: -1,
  });
  const outerRing = new THREE.Mesh(new THREE.RingGeometry(14.2, 15.0, 48), ringMat);
  outerRing.rotation.x = -Math.PI / 2;
  outerRing.position.y = 0.02;
  outerRing.receiveShadow = true;
  capsuleProps.add(outerRing);

  const innerRing = new THREE.Mesh(new THREE.RingGeometry(5.2, 5.7, 36), ringMat);
  innerRing.rotation.x = -Math.PI / 2;
  innerRing.position.y = 0.02;
  innerRing.receiveShadow = true;
  capsuleProps.add(innerRing);

  // Distant VAB silhouette offset cleanly off-axis on the KSC skyline
  const vabGroup = new THREE.Group();
  vabGroup.position.set(-420, 0, -210);
  const vabMat = new THREE.MeshStandardMaterial({ color: '#c4c7cc', roughness: 0.85 });
  const vabDoorMat = new THREE.MeshStandardMaterial({ color: '#383e47', roughness: 0.8 });
  const vabMain = new THREE.Mesh(new THREE.BoxGeometry(62, 76, 62), vabMat);
  vabMain.position.y = 38;
  vabGroup.add(vabMain);
  const vabDoor = new THREE.Mesh(new THREE.BoxGeometry(16, 54, 2), vabDoorMat);
  vabDoor.position.set(0, 27, 31.2);
  vabGroup.add(vabDoor);
  const vabStripe = new THREE.Mesh(
    new THREE.BoxGeometry(63, 4.5, 63),
    new THREE.MeshStandardMaterial({ color: '#d45a28', roughness: 0.7 })
  );
  vabStripe.position.y = 66;
  vabGroup.add(vabStripe);
  capsuleProps.add(vabGroup);

  // Spaceplane Runway Scenario Prop Group: KSC Runway 09/27 along -Z -> +Z (travel along +Z)
  const runwayProps = new THREE.Group();
  envGroup.add(runwayProps);

  const runwayTex = createRunwayTexture();
  const runwayMat = new THREE.MeshStandardMaterial({
    map: runwayTex,
    roughness: 0.82,
    metalness: 0.04,
  });
  const runwayLength = 1600;
  const runwayWidth = 46;
  const runwayMesh = new THREE.Mesh(new THREE.PlaneGeometry(runwayWidth, runwayLength), runwayMat);
  runwayMesh.rotation.x = -Math.PI / 2;
  // Runway starts at z = -600 (threshold 09) and extends to z = +1000
  runwayMesh.position.set(0, 0.03, 200);
  runwayMesh.receiveShadow = true;
  runwayProps.add(runwayMesh);

  // Concrete shoulder aprons
  const apronMat = new THREE.MeshStandardMaterial({ color: '#585d63', roughness: 0.9 });
  for (const side of [-1, 1]) {
    const apron = new THREE.Mesh(new THREE.BoxGeometry(3.2, 0.12, runwayLength), apronMat);
    apron.position.set(side * (runwayWidth / 2 + 1.6), 0.01, 200);
    apron.receiveShadow = true;
    runwayProps.add(apron);
  }

  // Runway edge light posts every 80m + distance signs for vivid speed perception!
  const postMat = new THREE.MeshStandardMaterial({ color: '#d89f28', roughness: 0.5 });
  const lampMat = new THREE.MeshStandardMaterial({
    color: '#fff4cc',
    emissive: '#ffcf66',
    emissiveIntensity: 0.9,
  });
  const postGeo = new THREE.CylinderGeometry(0.12, 0.14, 0.85, 6);
  const lampGeo = new THREE.SphereGeometry(0.18, 8, 8);
  for (let z = -560; z <= 960; z += 80) {
    for (const side of [-1, 1]) {
      const post = new THREE.Mesh(postGeo, postMat);
      post.position.set(side * (runwayWidth / 2 + 2.4), 0.42, z);
      runwayProps.add(post);
      const lamp = new THREE.Mesh(lampGeo, lampMat);
      lamp.position.set(side * (runwayWidth / 2 + 2.4), 0.92, z);
      runwayProps.add(lamp);
    }
  }

  // Distant KSC SPH hangar beside the runway
  const sphGroup = new THREE.Group();
  sphGroup.position.set(-145, 0, -260);
  const sphBody = new THREE.Mesh(new THREE.BoxGeometry(58, 28, 72), vabMat);
  sphBody.position.y = 14;
  sphGroup.add(sphBody);
  const sphRoof = new THREE.Mesh(
    new THREE.CylinderGeometry(29, 29, 72, 16, 1, false, 0, Math.PI),
    new THREE.MeshStandardMaterial({ color: '#7b838e', roughness: 0.7 })
  );
  sphRoof.rotation.z = Math.PI / 2;
  sphRoof.rotation.y = Math.PI / 2;
  sphRoof.position.y = 28;
  sphGroup.add(sphRoof);
  runwayProps.add(sphGroup);

  // Distant mountain range ring along horizon
  const mtnMat = new THREE.MeshStandardMaterial({ color: '#5f7382', roughness: 0.95 });
  const mtnData = [
    [-680, -900, 260, 140],
    [-250, -1080, 320, 195],
    [320, -1020, 300, 160],
    [840, -760, 280, 130],
    [-920, -220, 290, 150],
  ];
  for (const [mx, mz, mr, mh] of mtnData) {
    const cone = new THREE.Mesh(new THREE.ConeGeometry(mr, mh, 7), mtnMat);
    cone.position.set(mx, mh * 0.45, mz);
    envGroup.add(cone);
  }

  return {
    sun,
    skyDome,
    setScenarioMode(scenario) {
      capsuleProps.visible = scenario === 'capsule';
      runwayProps.visible = scenario === 'spaceplane';
    },
    trackShadowTarget(worldPos) {
      skyDome.position.set(worldPos.x, 0, worldPos.z);
      sun.target.position.set(worldPos.x, Math.max(0, worldPos.y * 0.25), worldPos.z);
      sun.position.set(
        worldPos.x + 65,
        Math.max(0, worldPos.y * 0.25) + 115,
        worldPos.z + 55
      );
      sun.target.updateMatrixWorld();
    },
  };
}
