import * as THREE from "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js";
import { GLTFLoader } from "https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/loaders/GLTFLoader.js";

const API_BASE = "http://127.0.0.1:8000";
const elements = {
  canvas: document.querySelector("#scene"),
  stage: document.querySelector(".visual-stage"),
  transcript: document.querySelector("#transcript"),
  input: document.querySelector("#messageInput"),
  send: document.querySelector("#sendButton"),
  mic: document.querySelector("#micButton"),
  micHint: document.querySelector("#micHint"),
  language: document.querySelector("#languageSelect"),
  languageLabel: document.querySelector("#languageLabel"),
  stateLabel: document.querySelector("#stateLabel"),
  stateIndicator: document.querySelector("#stateIndicator"),
  sideState: document.querySelector("#sideState"),
  provider: document.querySelector("#providerLabel"),
  voice: document.querySelector("#voiceLabel"),
  error: document.querySelector("#errorMessage"),
  audio: document.querySelector("#responseAudio"),
  connectionDot: document.querySelector("#connectionDot"),
  connectionLabel: document.querySelector("#connectionLabel"),
};
const stateColors = {
  idle: 0x4aa9ff,
  listening: 0x22d3ee,
  thinking: 0xfacc15,
  speaking: 0xfb7185,
};
const TRANSCRIPT_LINK_PATTERN = /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)|(https?:\/\/[^\s<>"']+)/gi;
const sessionKey = "flex-ai-session-id";
const clock = new THREE.Clock();
const sessionId = getSessionId();
let currentState = "idle";
let recognition = null;
let recognizing = false;
let recognitionCancelled = false;
let sending = false;
let finalizedSpeech = "";
let audioContext = null;
let analyser = null;
let audioSource = null;
let timeDomainData = null;
let core;
let outerRing;
let avatarFrame = null;
let avatarBaseY = 0;
let avatarHeadBone = null;
let avatarNeckBone = null;
let avatarHeadRest = null;
let avatarNeckRest = null;
let mouthMorphTargets = [];
let blinkMorphTargets = [];
let smoothedAmplitude = 0;
let nextBlinkAt = 0;
let blinkStartedAt = null;
let lastAmplitudeLogAt = 0;
let scene;
let camera;
let renderer;
let animationFrame;

function getSessionId() {
  let id = localStorage.getItem(sessionKey);
  if (!id || !/^[a-zA-Z0-9_-]{1,80}$/.test(id)) {
    id = crypto.randomUUID().replaceAll("-", "");
    localStorage.setItem(sessionKey, id);
  }
  return id;
}

function setState(nextState) {
  currentState = nextState;
  document.body.dataset.state = nextState;
  const label = nextState.toUpperCase();
  elements.stateLabel.textContent = label;
  elements.sideState.textContent = nextState === "idle" ? "STANDBY" : label;
  const color = stateColors[nextState];
  elements.stateIndicator.style.backgroundColor = `#${color.toString(16).padStart(6, "0")}`;
  elements.stateIndicator.style.boxShadow = `0 0 12px #${color.toString(16).padStart(6, "0")}`;
}

function addTranscript(speaker, text, kind = "") {
  elements.transcript.querySelector(".empty-note")?.remove();
  const row = document.createElement("p");
  row.className = `message-row ${speaker.toLowerCase()} ${kind}`.trim();
  if (!kind) {
    const label = document.createElement("span");
    label.className = "speaker";
    label.textContent = speaker.toUpperCase();
    row.append(label);
  }
  if (speaker.toLowerCase() === "flex") {
    appendAssistantText(row, text);
  } else {
    row.append(document.createTextNode(text));
  }
  elements.transcript.append(row);
  while (elements.transcript.children.length > 40) {
    elements.transcript.firstElementChild.remove();
  }
  elements.transcript.scrollTop = elements.transcript.scrollHeight;
}

function appendAssistantText(row, text) {
  let cursor = 0;
  for (const match of text.matchAll(TRANSCRIPT_LINK_PATTERN)) {
    const [rawMatch, markdownLabel, markdownUrl, plainUrl] = match;
    const matchStart = match.index;
    const candidateUrl = markdownUrl || plainUrl;
    let safeUrl = candidateUrl;
    while (/[.,!?;:]$/.test(safeUrl)) safeUrl = safeUrl.slice(0, -1);
    while (
      safeUrl.endsWith(")")
      && (safeUrl.match(/\)/g) || []).length > (safeUrl.match(/\(/g) || []).length
    ) {
      safeUrl = safeUrl.slice(0, -1);
    }
    let parsedUrl;
    try {
      parsedUrl = new URL(safeUrl);
    } catch {
      continue;
    }
    if (parsedUrl.protocol !== "http:" && parsedUrl.protocol !== "https:") continue;

    row.append(document.createTextNode(text.slice(cursor, matchStart)));
    const anchor = document.createElement("a");
    anchor.href = parsedUrl.href;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    anchor.className = "transcript-link";
    anchor.textContent = markdownLabel || safeUrl;
    row.append(anchor);
    row.append(document.createTextNode(candidateUrl.slice(safeUrl.length)));
    cursor = matchStart + rawMatch.length;
  }
  row.append(document.createTextNode(text.slice(cursor)));
}

function showError(message) {
  elements.error.textContent = message;
  addTranscript("SYSTEM", message, "error");
}

function setConnection(connected, provider = "") {
  elements.connectionDot.classList.toggle("offline", !connected);
  elements.connectionLabel.textContent = connected ? "LINK ONLINE" : "LINK OFFLINE";
  if (provider) elements.provider.textContent = provider.toUpperCase();
}

async function checkHealth() {
  try {
    const response = await fetch(`${API_BASE}/api/health`);
    if (!response.ok) throw new Error(`Backend returned HTTP ${response.status}.`);
    const data = await response.json();
    setConnection(true, data.provider);
  } catch {
    setConnection(false);
  }
}

function initializeScene() {
  scene = new THREE.Scene();
  camera = new THREE.PerspectiveCamera(38, 1, 0.1, 100);
  const cameraTargetY = 0.2;
  camera.position.set(0, cameraTargetY + 0.05, 4.1);
  camera.lookAt(0, cameraTargetY, 0);
  renderer = new THREE.WebGLRenderer({ canvas: elements.canvas, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(0x000000, 0);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;

  scene.add(new THREE.HemisphereLight(0xddeaff, 0x243044, 1.8));
  const keyLight = new THREE.DirectionalLight(0xfff3e8, 2.4);
  keyLight.position.set(0.2, 2.2, 4);
  scene.add(keyLight);
  const rimLight = new THREE.DirectionalLight(0x83cfff, 1.15);
  rimLight.position.set(-2.2, 1.5, -2.5);
  scene.add(rimLight);

  core = new THREE.Group();
  scene.add(core);
  const headGeometry = new THREE.SphereGeometry(1.22, 32, 24);
  headGeometry.scale(0.78, 1.08, 0.78);
  const head = new THREE.Mesh(
    headGeometry,
    new THREE.MeshBasicMaterial({ color: stateColors.idle, wireframe: true, transparent: true, opacity: 0.55 }),
  );
  core.add(head);

  const inner = new THREE.Mesh(
    new THREE.IcosahedronGeometry(0.72, 2),
    new THREE.MeshBasicMaterial({ color: 0x9feaff, wireframe: true, transparent: true, opacity: 0.28 }),
  );
  core.add(inner);
  outerRing = new THREE.Mesh(
    new THREE.TorusGeometry(1.58, 0.006, 8, 160),
    new THREE.MeshBasicMaterial({ color: stateColors.idle, transparent: true, opacity: 0.58 }),
  );
  outerRing.rotation.x = Math.PI * 0.38;
  core.add(outerRing);

  const orbit = new THREE.Mesh(
    new THREE.TorusGeometry(1.38, 0.004, 8, 140),
    new THREE.MeshBasicMaterial({ color: 0x9edfff, transparent: true, opacity: 0.35 }),
  );
  orbit.rotation.set(Math.PI * 0.74, Math.PI * 0.12, 0.2);
  core.add(orbit);

  const points = [];
  for (let index = 0; index < 180; index += 1) {
    const phi = Math.acos(1 - 2 * (index + 0.5) / 180);
    const theta = Math.PI * (1 + Math.sqrt(5)) * index;
    points.push(new THREE.Vector3(
      1.72 * Math.cos(theta) * Math.sin(phi),
      1.72 * Math.sin(theta) * Math.sin(phi),
      1.72 * Math.cos(phi),
    ));
  }
  const particles = new THREE.Points(
    new THREE.BufferGeometry().setFromPoints(points),
    new THREE.PointsMaterial({ color: 0x6ccfff, size: 0.018, transparent: true, opacity: 0.65 }),
  );
  core.add(particles);
  nextBlinkAt = 3 + Math.random() * 2;
  void loadAvatar(cameraTargetY);
  resizeScene();
  window.addEventListener("resize", resizeScene);
  animate();
}

async function loadAvatar(cameraTargetY) {
  const loader = new GLTFLoader();
  let gltf = null;
  let loadedUrl = "";
  for (const url of ["./avatar.glb", "./model.glb"]) {
    try {
      gltf = await new Promise((resolve, reject) => {
        loader.load(url, resolve, undefined, reject);
      });
      loadedUrl = url;
      break;
    } catch (error) {
      console.warn(`Could not load ${url}; trying the next avatar asset.`, error);
    }
  }
  if (!gltf) {
    console.warn("No avatar GLB could be loaded; keeping the holographic fallback.");
    return;
  }

  const avatar = gltf.scene;
  const bounds = new THREE.Box3().setFromObject(avatar);
  const size = bounds.getSize(new THREE.Vector3());
  const center = bounds.getCenter(new THREE.Vector3());
  if (bounds.isEmpty() || size.y <= 0) {
    console.warn(`Avatar asset ${loadedUrl} has no usable bounds; keeping the holographic fallback.`);
    return;
  }

  const avatarHeight = 5.8;
  const scale = avatarHeight / size.y;
  const focusY = bounds.min.y + size.y * 0.88;
  avatarFrame = new THREE.Group();
  avatarFrame.add(avatar);
  avatarFrame.scale.setScalar(scale);
  avatarFrame.position.set(
    -center.x * scale,
    cameraTargetY - focusY * scale,
    -center.z * scale,
  );
  scene.add(avatarFrame);
  avatarBaseY = avatarFrame.position.y;

  const armBones = { left: null, right: null, leftForearm: null, rightForearm: null };
  const armBoneNames = [];
  const morphTargetNames = [];
  avatar.traverse((object) => {
    if (object.isBone) {
      const boneName = object.name.toLowerCase();
      const normalizedBoneName = boneName.replace(/[^a-z]/g, "");
      if (boneName.includes("arm") || boneName.includes("shoulder")) {
        armBoneNames.push(object.name);
      }
      if (boneName === "head" && !avatarHeadBone) {
        avatarHeadBone = object;
        avatarHeadRest = object.quaternion.clone();
      } else if (boneName === "neck" && !avatarNeckBone) {
        avatarNeckBone = object;
        avatarNeckRest = object.quaternion.clone();
      }
      if (normalizedBoneName.includes("leftarm")) armBones.left = object;
      if (normalizedBoneName.includes("rightarm")) armBones.right = object;
      if (normalizedBoneName.includes("leftforearm")) armBones.leftForearm = object;
      if (normalizedBoneName.includes("rightforearm")) armBones.rightForearm = object;
    }
    if (
      !object.isMesh
      || !object.morphTargetDictionary
      || !object.morphTargetInfluences
    ) return;

    const targetNames = Object.keys(object.morphTargetDictionary);
    morphTargetNames.push({ mesh: object.name || "(unnamed mesh)", targets: targetNames });
    for (const [name, index] of Object.entries(object.morphTargetDictionary)) {
      const normalizedName = name.toLowerCase();
      if ([
        "jawopen",
        "mouthopen",
        "viseme_aa",
        "viseme_o",
        "viseme_e",
        "mouthfunnel",
        "mouthpucker",
        "jawforward",
      ].includes(normalizedName)) {
        mouthMorphTargets.push({ influences: object.morphTargetInfluences, index, name: normalizedName });
      }
      if (["eyeblinkleft", "eyeblinkright"].includes(normalizedName)) {
        blinkMorphTargets.push({ influences: object.morphTargetInfluences, index });
      }
    }
  });

  console.info("Avatar arm/shoulder bones:", armBoneNames);
  console.info("Avatar morph targets by mesh:", morphTargetNames);
  if (armBones.left) armBones.left.rotation.z += 1.4;
  if (armBones.right) armBones.right.rotation.z -= 1.4;
  if (armBones.leftForearm) armBones.leftForearm.rotation.z += 0.14;
  if (armBones.rightForearm) armBones.rightForearm.rotation.z -= 0.14;
  core.visible = false;
  console.info(
    `Loaded avatar ${loadedUrl}; found ${mouthMorphTargets.length} mouth and ${blinkMorphTargets.length} blink morph targets.`,
  );
  if (mouthMorphTargets.length === 0 || blinkMorphTargets.length === 0) {
    console.info("This avatar has no matching facial morph targets; available head/neck bones will still animate.");
  }
}

function resizeScene() {
  const { width, height } = elements.stage.getBoundingClientRect();
  if (!width || !height || !renderer) return;
  renderer.setSize(width, height, false);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
}

function animate() {
  animationFrame = requestAnimationFrame(animate);
  if (!core) return;
  const now = performance.now() * 0.001;
  const delta = Math.min(clock.getDelta(), 0.05);
  let rms = 0;
  if (analyser && timeDomainData) {
    analyser.getByteTimeDomainData(timeDomainData);
    let sumOfSquares = 0;
    for (const sample of timeDomainData) {
      const centeredSample = (sample - 128) / 128;
      sumOfSquares += centeredSample * centeredSample;
    }
    rms = Math.sqrt(sumOfSquares / timeDomainData.length);
  }
  const isPlaying = currentState === "speaking" && !elements.audio.paused && !elements.audio.ended;
  const proceduralAmplitude = 0.24 + 0.16 * Math.sin(now * 10) + 0.08 * Math.sin(now * 17.3);
  const amplitudeTarget = !isPlaying
    ? 0
    : rms > 0.005
      ? Math.min(1.0, rms * 6.0)
      : proceduralAmplitude;
  const smoothing = amplitudeTarget > smoothedAmplitude ? 18 : 8;
  smoothedAmplitude += (amplitudeTarget - smoothedAmplitude) * Math.min(1, delta * smoothing);
  if (currentState === "speaking" && now - lastAmplitudeLogAt >= 0.5) {
    console.debug(`[Flex AI] speaking audio amplitude: ${smoothedAmplitude.toFixed(3)}`);
    lastAmplitudeLogAt = now;
  }

  core.rotation.y += currentState === "thinking" ? 0.009 : 0.0025;
  core.rotation.x = Math.sin(now * 0.36) * 0.06;
  const scale = 1 + rms * (currentState === "speaking" ? 0.28 : 0.06) + Math.sin(now * 1.7) * 0.012;
  core.scale.setScalar(scale);
  if (outerRing) {
    outerRing.rotation.z += 0.0018;
    outerRing.material.color.setHex(stateColors[currentState]);
  }
  const head = core.children[0];
  if (head?.material) head.material.color.setHex(stateColors[currentState]);
  animateAvatar(now, delta);
  renderer.render(scene, camera);
}

function animateAvatar(now, delta) {
  if (!avatarFrame) return;

  let rootYaw = 0;
  let rootRoll = 0;
  let headPitch = Math.sin(now * 0.9) * 0.012;
  let headYaw = Math.sin(now * 0.55) * 0.018;
  let headRoll = Math.sin(now * 0.7) * 0.012;
  if (currentState === "listening") {
    rootRoll = -0.025;
    headPitch -= 0.018;
    headRoll -= 0.035;
  } else if (currentState === "thinking") {
    rootYaw = Math.sin(now * 0.42) * 0.035;
    headPitch = -0.025 + Math.sin(now * 0.7) * 0.018;
    headYaw += Math.sin(now * 0.35) * 0.025;
    headRoll += 0.018;
  } else if (currentState === "speaking") {
    headPitch += smoothedAmplitude * 0.012;
  }

  avatarFrame.position.y = avatarBaseY + Math.sin(now * 1.5) * 0.018;
  avatarFrame.rotation.set(0, rootYaw, rootRoll);
  const headDelta = new THREE.Quaternion().setFromEuler(new THREE.Euler(headPitch, headYaw, headRoll));
  if (avatarHeadBone && avatarHeadRest) {
    avatarHeadBone.quaternion.copy(avatarHeadRest).multiply(headDelta);
  }
  if (avatarNeckBone && avatarNeckRest) {
    const neckDelta = new THREE.Quaternion().setFromEuler(
      new THREE.Euler(headPitch * 0.35, headYaw * 0.25, headRoll * 0.3),
    );
    avatarNeckBone.quaternion.copy(avatarNeckRest).multiply(neckDelta);
  }

  for (const target of mouthMorphTargets) {
    const weight = target.name === "viseme_o" || target.name === "mouthfunnel"
      ? smoothedAmplitude * 0.45
      : smoothedAmplitude;
    const current = target.influences[target.index] ?? 0;
    target.influences[target.index] = current + (weight - current) * Math.min(1, delta * 16);
  }
  animateBlink(now, delta);
}

function animateBlink(now, delta) {
  if (blinkStartedAt === null && now >= nextBlinkAt) {
    blinkStartedAt = now;
    nextBlinkAt = now + 3 + Math.random() * 2;
  }
  const blinkDuration = 0.16;
  const blinkProgress = blinkStartedAt === null ? 1 : (now - blinkStartedAt) / blinkDuration;
  const blinkWeight = blinkStartedAt === null || blinkProgress >= 1
    ? 0
    : Math.sin(Math.PI * blinkProgress);
  if (blinkProgress >= 1) blinkStartedAt = null;
  for (const target of blinkMorphTargets) {
    const current = target.influences[target.index] ?? 0;
    target.influences[target.index] = current + (blinkWeight - current) * Math.min(1, delta * 24);
  }
}

function configureRecognition() {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognition) {
    elements.mic.disabled = true;
    elements.micHint.textContent = "Voice input is not supported in this browser";
    elements.voice.textContent = "UNAVAILABLE";
    return;
  }
  recognition = new SpeechRecognition();
  recognition.continuous = false;
  recognition.interimResults = true;
  recognition.maxAlternatives = 1;
  recognition.onstart = () => {
    recognizing = true;
    recognitionCancelled = false;
    finalizedSpeech = "";
    elements.mic.classList.add("listening");
    elements.mic.setAttribute("aria-pressed", "true");
    elements.micHint.textContent = "Listening… tap to finish";
    elements.voice.textContent = "LISTENING";
    setState("listening");
  };
  recognition.onresult = (event) => {
    let interim = "";
    for (let index = event.resultIndex; index < event.results.length; index += 1) {
      const transcript = event.results[index][0].transcript;
      if (event.results[index].isFinal) finalizedSpeech += `${transcript} `;
      else interim += transcript;
    }
    elements.input.value = `${finalizedSpeech}${interim}`.trim();
  };
  recognition.onerror = (event) => {
    if (event.error !== "no-speech" && event.error !== "aborted") {
      elements.error.textContent = `Voice recognition failed: ${event.error}.`;
    }
  };
  recognition.onend = () => {
    recognizing = false;
    elements.mic.classList.remove("listening");
    elements.mic.setAttribute("aria-pressed", "false");
    elements.micHint.textContent = "Tap to speak";
    elements.voice.textContent = "READY";
    const phrase = recognitionCancelled ? "" : finalizedSpeech.trim();
    recognitionCancelled = false;
    if (phrase) {
      elements.input.value = phrase;
      void sendMessage(phrase);
    } else if (currentState === "listening") {
      setState("idle");
    }
  };
}

function stopSpeaking() {
  if (elements.audio.paused) return;
  elements.audio.pause();
  elements.audio.currentTime = 0;
  elements.voice.textContent = "INTERRUPTED";
  setState("idle");
}

function prepareAudioGraph() {
  if (!audioContext) {
    audioContext = new AudioContext();
    analyser = audioContext.createAnalyser();
    analyser.fftSize = 256;
    timeDomainData = new Uint8Array(analyser.fftSize);
    audioSource = audioContext.createMediaElementSource(elements.audio);
    audioSource.connect(analyser);
    analyser.connect(audioContext.destination);
  }
}

async function playResponse(audioUrl) {
  if (!audioUrl) {
    elements.voice.textContent = "TEXT ONLY";
    setState("idle");
    return;
  }
  elements.audio.crossOrigin = "anonymous";
  elements.audio.src = new URL(audioUrl, API_BASE).toString();
  try {
    prepareAudioGraph();
    setState("speaking");
    elements.voice.textContent = "SPEAKING";
    await audioContext.resume();
    await elements.audio.play();
  } catch (error) {
    setState("idle");
    elements.voice.textContent = "READY";
    showError(`Audio playback could not start: ${error.message}`);
  }
}

async function sendMessage(rawMessage) {
  const message = rawMessage.trim();
  if (!message || sending) return;
  stopSpeaking();
  if (recognizing) {
    recognition.stop();
    return;
  }
  sending = true;
  elements.error.textContent = "";
  elements.input.value = "";
  elements.send.disabled = true;
  addTranscript("YOU", message);
  setState("thinking");
  elements.voice.textContent = "PROCESSING";
  try {
    const response = await fetch(`${API_BASE}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, message, audio: true }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || `Request failed with HTTP ${response.status}.`);
    addTranscript("FLEX", data.reply);
    setConnection(true, data.provider);
    if (data.audio_error) showError(data.audio_error);
    await playResponse(data.audio_url);
  } catch (error) {
    setState("idle");
    elements.voice.textContent = "READY";
    showError(error.message || "The request could not be completed.");
  } finally {
    sending = false;
    elements.send.disabled = false;
    if (currentState === "thinking") setState("idle");
  }
}

async function resetConversation() {
  stopSpeaking();
  if (recognizing) {
    recognitionCancelled = true;
    recognition.abort();
  }
  try {
    const response = await fetch(`${API_BASE}/api/reset`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || `Reset failed with HTTP ${response.status}.`);
    elements.transcript.replaceChildren();
    const empty = document.createElement("p");
    empty.className = "empty-note";
    empty.textContent = "Your conversation will appear here.";
    elements.transcript.append(empty);
    elements.error.textContent = "";
    setState("idle");
  } catch (error) {
    showError(error.message || "Conversation history could not be cleared.");
  }
}

elements.mic.addEventListener("click", () => {
  stopSpeaking();
  if (!recognition) return;
  if (recognizing) {
    recognition.stop();
    return;
  }
  recognition.lang = elements.language.value;
  try {
    recognition.start();
  } catch (error) {
    showError(`Voice input could not start: ${error.message}`);
  }
});
elements.send.addEventListener("click", () => void sendMessage(elements.input.value));
elements.input.addEventListener("keydown", (event) => {
  if (event.key === "Enter") void sendMessage(elements.input.value);
});
elements.language.addEventListener("change", () => {
  elements.languageLabel.textContent = elements.language.value.toUpperCase();
});
elements.audio.addEventListener("ended", () => {
  setState("idle");
  elements.voice.textContent = "READY";
});
elements.audio.addEventListener("error", () => {
  setState("idle");
  elements.voice.textContent = "READY";
  showError("The generated audio could not be loaded.");
});
elements.resetButton = document.querySelector("#resetButton");
elements.resetButton.addEventListener("click", () => void resetConversation());
document.addEventListener("click", (event) => {
  if (currentState === "speaking" && !event.target.closest("#responseAudio")) stopSpeaking();
}, true);

initializeScene();
configureRecognition();
setState("idle");
void checkHealth();
window.setInterval(() => void checkHealth(), 15000);

window.addEventListener("beforeunload", () => {
  cancelAnimationFrame(animationFrame);
  renderer?.dispose();
  audioContext?.close();
});
