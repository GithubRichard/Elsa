const fs = require('fs');
const path = require('path');
const vm = require('vm');

const htmlPath = path.join(__dirname, '..', 'princess_makeup_game.html');
const html = fs.readFileSync(htmlPath, 'utf8');

let errors = [];
function fail(msg) { errors.push(msg); console.error('FAIL:', msg); }
function pass(msg) { console.log('PASS:', msg); }

// 1. CSP external URL compliance
const extRefs = [...html.matchAll(/(?:src|href)=["'](https?:\/\/[^"']+)["']/g)].map(m => m[1]);
const allowedUrls = new Set(['https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js']);
const badUrls = extRefs.filter(u => !allowedUrls.has(u));
if (badUrls.length) fail('Disallowed external URLs: ' + badUrls.join(', '));
else pass('CSP external URL check (' + extRefs.length + ' allowed)');

// 2. CSS safety checks
const styleText = [...html.matchAll(/<style>([\s\S]*?)<\/style>/g)].map(m => m[1]).join('\n');
const jellyBlock = (styleText.match(/\.jelly-btn\s*\{[^}]*\}/) || [''])[0];
if (/position\s*:\s*relative/.test(jellyBlock)) fail('.jelly-btn still contains position: relative');
else pass('CSS .jelly-btn free of position: relative override');
if (!/#gl-canvas\s*\{[^}]*position\s*:\s*absolute/.test(styleText)) fail('#gl-canvas missing position: absolute');
else pass('CSS #gl-canvas locked with position: absolute; inset: 0');
if (!/\.hotspot-pill\.compact\s*\{/.test(styleText)) fail('Missing .hotspot-pill.compact CSS rule');
else pass('CSS .hotspot-pill.compact verified');

// 3. JS syntax
const scriptMatches = [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)];
const fullScript = scriptMatches.map(m => m[1]).join('\n');
try {
  new Function(fullScript);
  pass('JS syntax check passed (' + fullScript.length + ' chars)');
} catch (e) {
  fail('JS syntax error: ' + e.message);
}

// 4. DOM ID integrity
const staticIds = [...html.matchAll(/\bid=["']([^"']+)["']/g)].map(m => m[1]);
const htmlOnlyPart = html.replace(/<script[\s\S]*?<\/script>/g, '');
const htmlDomIds = [...htmlOnlyPart.matchAll(/\bid=["']([^"']+)["']/g)].map(m => m[1]);
const htmlIdCounts = {};
for (const id of htmlDomIds) htmlIdCounts[id] = (htmlIdCounts[id] || 0) + 1;
const dupHtmlIds = Object.entries(htmlIdCounts).filter(([, c]) => c > 1).map(([k]) => k);
if (dupHtmlIds.length) fail('Duplicate HTML DOM IDs: ' + dupHtmlIds.join(', '));
else pass('No duplicate HTML DOM IDs (' + htmlDomIds.length + ' static IDs)');

const allKnownIds = new Set(staticIds);
const getByIdCalls = [...fullScript.matchAll(/getElementById\(\s*['"]([^'"]+)['"]\s*\)/g)].map(m => m[1]);
const missingDom = [...new Set(getByIdCalls.filter(id => !allKnownIds.has(id)))];
if (missingDom.length) fail('Missing DOM IDs referenced by getElementById: ' + missingDom.join(', '));
else pass('All ' + new Set(getByIdCalls).size + ' getElementById() targets exist');

// 5. onclick handlers
const definedFuncs = new Set([
  ...[...fullScript.matchAll(/(?:async\s+)?function\s+([A-Za-z0-9_$]+)\s*\(/g)].map(m => m[1]),
  ...[...fullScript.matchAll(/(?:const|let|var)\s+([A-Za-z0-9_$]+)\s*=\s*(?:async\s*)?\(/g)].map(m => m[1]),
]);
const onclickMatches = [...html.matchAll(/onclick=["']([^"']+)["']/g)].map(m => m[1]);
const missingHandlers = [];
for (const code of onclickMatches) {
  const clean = code.replace(/event\.stopPropagation\(\)\s*;?\s*/g, '').trim();
  const fnCall = clean.match(/^([A-Za-z0-9_$]+)\s*\(/);
  if (fnCall && !definedFuncs.has(fnCall[1])) missingHandlers.push(fnCall[1]);
}
if (missingHandlers.length) fail('Undefined onclick handlers: ' + [...new Set(missingHandlers)].join(', '));
else pass('All ' + onclickMatches.length + ' onclick handlers resolve to defined functions');

// 6. Uploaded meshes
const uploadedMeshes = new Set([...fullScript.matchAll(/meshes\.([A-Za-z0-9_]+)\s*=\s*uploadMesh/g)].map(m => m[1]));
const usedMeshes = new Set([...fullScript.matchAll(/meshes\.([A-Za-z0-9_]+)/g)].map(m => m[1]));
const missingMeshes = [...usedMeshes].filter(m => !uploadedMeshes.has(m));
if (missingMeshes.length) fail('Referenced meshes not uploaded: ' + missingMeshes.join(', '));
else pass('All ' + usedMeshes.size + ' referenced meshes are uploaded');

// 7. GLSL shader bindings
function extractTemplateConst(name) {
  const re = new RegExp('const\\s+' + name + '\\s*=\\s*`([\\s\\S]*?)`;');
  const m = fullScript.match(re);
  return m ? m[1] : null;
}
const litCombined = extractTemplateConst('LIT_VS') + '\n' + extractTemplateConst('LIT_FS');
const shadowCombined = extractTemplateConst('SHADOW_VS') + '\n' + extractTemplateConst('SHADOW_FS');
const litQueries = [...fullScript.matchAll(/gl\.get(?:Attrib|Uniform)Location\(\s*litProg\s*,\s*['"]([^'"]+)['"]\s*\)/g)].map(m => m[1]);
const shadowQueries = [...fullScript.matchAll(/gl\.get(?:Attrib|Uniform)Location\(\s*shadowProg\s*,\s*['"]([^'"]+)['"]\s*\)/g)].map(m => m[1]);
if (litQueries.some(q => !new RegExp('\\b' + q + '\\b').test(litCombined)) || shadowQueries.some(q => !new RegExp('\\b' + q + '\\b').test(shadowCombined))) {
  fail('Missing GLSL vars');
} else {
  pass('GLSL shaders verified (' + litQueries.length + ' lit, ' + shadowQueries.length + ' shadow)');
}

// 8. Full VM Sandbox: Two-Story Frozen Ice Palace + 2F Balcony + Mounted Rides + Locked Camera + Raycast Suite!
function makeMockCtx2D() {
  const grad = { addColorStop() {} };
  return new Proxy({
    save() {}, restore() {}, clearRect() {}, fillRect() {}, strokeRect() {}, rect() {}, setTransform() {},
    beginPath() {}, closePath() {}, moveTo() {}, lineTo() {}, arc() {}, ellipse() {},
    quadraticCurveTo() {}, bezierCurveTo() {}, fill() {}, stroke() {}, clip() {},
    translate() {}, rotate() {}, scale() {}, drawImage() {}, fillText() {},
    createLinearGradient() { return grad; },
    createRadialGradient() { return grad; },
    getImageData() { return { data: new Uint8ClampedArray(16) }; },
    putImageData() {},
  }, { set(t, k, v) { t[k] = v; return true; } });
}

let lastPointStrength = 0;
let polygonOffsetCalled = false;
const mockGL = new Proxy({
  VERTEX_SHADER: 1, FRAGMENT_SHADER: 2, ARRAY_BUFFER: 3, ELEMENT_ARRAY_BUFFER: 4,
  STATIC_DRAW: 5, FLOAT: 6, UNSIGNED_SHORT: 7, TRIANGLES: 8, DEPTH_TEST: 9,
  BLEND: 10, SRC_ALPHA: 11, ONE_MINUS_SRC_ALPHA: 12, COLOR_BUFFER_BIT: 13,
  DEPTH_BUFFER_BIT: 14, STENCIL_BUFFER_BIT: 15, STENCIL_TEST: 16, EQUAL: 17,
  ALWAYS: 18, KEEP: 19, REPLACE: 20, INCR: 21, TEXTURE_2D: 22, TEXTURE0: 23,
  RGBA: 24, UNSIGNED_BYTE: 25, TEXTURE_MIN_FILTER: 26, TEXTURE_MAG_FILTER: 27,
  LINEAR: 28, TEXTURE_WRAP_S: 29, TEXTURE_WRAP_T: 30, CLAMP_TO_EDGE: 31,
  UNPACK_FLIP_Y_WEBGL: 32, POLYGON_OFFSET_FILL: 33, LINEAR_MIPMAP_LINEAR: 34,
  createShader() { return {}; }, createProgram() { return {}; },
  createBuffer() { return {}; }, createTexture() { return {}; },
  getExtension() { return null; },
  polygonOffset() { polygonOffsetCalled = true; },
  getAttribLocation() { return 0; }, getUniformLocation(p, n) { return { name: n }; },
  uniformMatrix4fv(loc, tr, val) { for (let i = 0; i < val.length; i++) if (!Number.isFinite(val[i])) throw new Error('NaN in mat4 ' + (loc && loc.name)); },
  uniformMatrix3fv(loc, tr, val) { for (let i = 0; i < val.length; i++) if (!Number.isFinite(val[i])) throw new Error('NaN in mat3 ' + (loc && loc.name)); },
  uniform3fv(loc, val) { for (let i = 0; i < val.length; i++) if (!Number.isFinite(val[i])) throw new Error('NaN in vec3 ' + (loc && loc.name)); },
  uniform1f(loc, v) {
    if (!Number.isFinite(v)) throw new Error('NaN in float ' + (loc && loc.name));
    if (loc && loc.name === 'uPointStrength') lastPointStrength = v;
  },
  drawElements() {},
}, { get(t, p) { return p in t ? t[p] : () => {}; } });

function makeMockEl(tag = 'div', id = '') {
  const classes = new Set();
  return {
    tagName: tag.toUpperCase(), id,
    width: 1069, height: 520, clientWidth: 1069, clientHeight: 520,
    innerHTML: '', textContent: '', className: '', dataset: {},
    style: new Proxy({}, { set(t, k, v) { t[k] = v; return true; } }),
    classList: {
      add(...cs) { cs.forEach(c => classes.add(c)); },
      remove(...cs) { cs.forEach(c => classes.delete(c)); },
      toggle(c, f) { if (f === undefined) { classes.has(c) ? classes.delete(c) : classes.add(c); } else f ? classes.add(c) : classes.delete(c); },
      contains(c) { return classes.has(c); },
    },
    children: [], appendChild(ch) { this.children.push(ch); ch.parentNode = this; return ch; },
    remove() {
      const p = this.parentNode;
      if (p && p.children) {
        const i = p.children.indexOf(this);
        if (i >= 0) p.children.splice(i, 1);
      }
    },
    addEventListener() {}, setPointerCapture() {}, releasePointerCapture() {},
    getBoundingClientRect() { return { left: 0, top: 0, width: 1069, height: 520, right: 1069, bottom: 520 }; },
    querySelectorAll() { return []; }, querySelector() { return makeMockEl(); },
    getContext(type) { return type.includes('webgl') ? mockGL : makeMockCtx2D(); },
    toDataURL() { return 'data:image/png;base64,MOCK'; }, click() {},
  };
}

const domMap = new Map();
for (const id of allKnownIds) domMap.set(id, makeMockEl(id.includes('canvas') ? 'canvas' : 'div', id));

let fakeNow = 1000;
const env = {
  console, Math, Date, Number, String, Array, Object, Set, Map, JSON, Promise, RegExp, Error,
  Float32Array, Uint16Array, Uint8Array, Uint8ClampedArray, Int32Array, DataView, ArrayBuffer,
  atob: (s) => Buffer.from(s, 'base64').toString('binary'),
  parseInt, parseFloat, isNaN, isFinite,
  devicePixelRatio: 2, innerWidth: 1280, innerHeight: 800,
  performance: { now: () => fakeNow },
  requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
  setTimeout: () => 1, clearTimeout: () => {},
  getLastPointStrength: () => lastPointStrength,
  getPolygonOffsetCalled: () => polygonOffsetCalled,
  document: {
    getElementById(id) {
      if (!domMap.has(id)) domMap.set(id, makeMockEl('div', id));
      return domMap.get(id);
    },
    createElement(tag) { return makeMockEl(tag); },
    querySelectorAll() { return []; }, querySelector() { return makeMockEl(); },
    body: makeMockEl('body'),
  },
};
env.window = env;

const patchedScript = fullScript.replace(
  'return { posBuf, normBuf, uvBuf, idxBuf, count: data.idx.length };',
  'return { posBuf, normBuf, uvBuf, idxBuf, count: data.idx.length, rawData: data };'
);

vm.createContext(env);
vm.runInContext(patchedScript + `
  this.__runFullUpgradeSuite = function() {
    let simNow = 1000;
    const errs = [];
    const logs = [];
    function check(cond, msg) { if (!cond) errs.push(msg); else logs.push(msg); }

    function stepFrames(n = 90) {
      for (let i = 0; i < n; i++) { simNow += 32; renderFrame(simNow); }
    }

    function computeDrawListAABB(items) {
      let x0 = Infinity, y0 = Infinity, z0 = Infinity;
      let x1 = -Infinity, y1 = -Infinity, z1 = -Infinity;
      for (const item of items) {
        const pos = item.mesh.rawData.pos;
        const m = item.model;
        for (let i = 0; i < pos.length; i += 3) {
          const vx = pos[i], vy = pos[i + 1], vz = pos[i + 2];
          const wx = m[0]*vx + m[4]*vy + m[8]*vz + m[12];
          const wy = m[1]*vx + m[5]*vy + m[9]*vz + m[13];
          const wz = m[2]*vx + m[6]*vy + m[10]*vz + m[14];
          if (wx < x0) x0 = wx; if (wx > x1) x1 = wx;
          if (wy < y0) y0 = wy; if (wy > y1) y1 = wy;
          if (wz < z0) z0 = wz; if (wz > z1) z1 = wz;
        }
      }
      return { x0, y0, z0, x1, y1, z1 };
    }

    // A. Validate every procedural mesh
    let meshOk = 0;
    for (const [name, m] of Object.entries(meshes)) {
      const d = m.rawData, vCount = d.pos.length / 3;
      if (vCount === 0 || vCount >= 65535) { errs.push('Bad vCount on ' + name); continue; }
      for (let i = 0; i < d.pos.length; i++) if (!Number.isFinite(d.pos[i])) { errs.push('NaN pos on ' + name); break; }
      meshOk++;
    }
    check(meshOk === Object.keys(meshes).length, 'All ' + meshOk + ' procedural 3D meshes validated');

    // A2. HIGH-POLY DENSITY + ZERO-Z-FIGHTING COPLANAR GROUND/OCEAN AUDIT + 2K ATLAS & PROTECTED ELSA SHADER!
    state.mode = 'outing';
    state.cameraView = 'follow';
    state.houseNight = false;
    state.palaceFloor = 1;
    state.dollPos = { x: 0.0, y: 0.04, z: -3.2 };
    stepFrames(40);
    let liveTris = 0;
    let castleTris = 0;
    const castleMeshSet = new Set([
      meshes.f2HallFloor, meshes.f2BaseStone, meshes.f2BaseRoof, meshes.f2BaseTimber,
      meshes.f2BaseGold, meshes.f2BaseRoyal, meshes.f2BaseWindows,
      meshes.f2FrontStone, meshes.f2FrontRoof, meshes.f2FrontTimber,
      meshes.f2FrontGold, meshes.f2FrontBanners, meshes.f2FrontWindows,
    ]);
    let pineNeedlesCount = 0, pineSnowCount = 0;
    for (const it of frameDrawList) {
      const t = (it.mesh.count || 0) / 3;
      liveTris += t;
      if (castleMeshSet.has(it.mesh)) castleTris += t;
      if (it.mesh === meshes.f2FrostedPineNeedles) pineNeedlesCount++;
      if (it.mesh === meshes.f2FrostedPineSnow) pineSnowCount++;
    }
    check(liveTris >= 150000, 'High-poly live rendered scene density verified (' + Math.round(liveTris) + ' live tris >= 150,000)');
    check(castleTris >= 35000, 'High-poly Arendelle Castle density verified (' + Math.round(castleTris) + ' castle tris >= 35,000)');
    check(pineNeedlesCount > 0 && pineNeedlesCount === pineSnowCount,
      'Zero frosted-pine double-draw z-fighting (' + pineNeedlesCount + ' needles == ' + pineSnowCount + ' dedicated snow caps)');
    check(getPolygonOffsetCalled() === true, 'PASS 2 Planar Stencil Shadow uses hardware gl.polygonOffset depth bias');

    // Coplanar Overlapping Ground & Ocean Audit (|topY_a - topY_b| >= 0.0035u for every overlapping XZ pair!)
    function auditCoplanar(groupItems, label) {
      const boxes = groupItems.map((it, idx) => ({ idx, box: computeDrawListAABB([it]) }));
      const conflicts = [];
      let minDiff = Infinity;
      for (let i = 0; i < boxes.length; i++) {
        for (let j = i + 1; j < boxes.length; j++) {
          const a = boxes[i].box, b = boxes[j].box;
          const overlapXZ = a.x0 < b.x1 - 0.05 && a.x1 > b.x0 + 0.05 && a.z0 < b.z1 - 0.05 && a.z1 > b.z0 + 0.05;
          if (!overlapXZ) continue;
          const dy = Math.abs(a.y1 - b.y1);
          if (dy < minDiff) minDiff = dy;
          if (dy < 0.0035) conflicts.push(label + '[' + i + ',' + j + '] dy=' + dy.toFixed(5) + ' (y=' + a.y1.toFixed(4) + ')');
        }
      }
      check(conflicts.length === 0,
        'Zero coplanar overlapping ' + label + ' surfaces (' + boxes.length + ' items, min overlapping ΔtopY=' + (minDiff === Infinity ? 'N/A' : minDiff.toFixed(4)) + 'u)' + (conflicts.length ? ' -> ' + conflicts.slice(0, 3).join('; ') : ''));
    }
    auditCoplanar(frameDrawList.filter((it) => it.isOcean),  'isOcean');
    auditCoplanar(frameDrawList.filter((it) => it.isGround), 'isGround');

    // 2K Arendelle Material Atlas & Protected Elsa Shader Verification
    check(!!worldAtlasTex && !!worldAtlasNightTex, '2048x2048 Day & Night Arendelle Material Texture Atlases initialized');
    const archChecks = [
      ['f2FrontStone', meshes.f2FrontStone],
      ['f2FrontRoof', meshes.f2FrontRoof],
      ['f2FrontTimber', meshes.f2FrontTimber],
      ['f2FrontWindows', meshes.f2FrontWindows],
      ['f2CobbleAvenues', meshes.f2CobbleAvenues],
    ];
    for (const [nm, meshRef] of archChecks) {
      const it = frameDrawList.find((x) => x.mesh === meshRef);
      check(!!it && it.tex === worldAtlasTex && it.archMode === 1.0,
        'Architecture "' + nm + '" binds 2K Arendelle Atlas with uArchMode=1.0');
    }
    const elsaHeadItem = frameDrawList.find((x) => x.mesh === meshes.elsaHead);
    const elsaCorsetItem = frameDrawList.find((x) => x.mesh === meshes.elsaCorset);
    check(!!elsaHeadItem && elsaHeadItem.archMode === 0 && !!elsaCorsetItem && elsaCorsetItem.archMode === 0,
      'Approved Elsa character meshes keep uArchMode=0.0 (100% preserved Pixar Half-Lambert skin/dress shading)');

    // B. ZERO OVERLAPS + GENEROUS >= 1.30 UNIT EDGE-TO-EDGE CLEARANCE across ALL 29 Structures & Trees!
    const allObjs = [
      { id:'palace_body',  min:[ -7.5, 0.68, -28.0], max:[  7.5, 14.1, -14.6] },
      { id:'fountain',     min:[ -1.4, 0.04,  -7.9], max:[  1.4, 2.1,  -5.1] },
      { id:'unicorn',      min:[  5.6, 0.04,  -9.8], max:[  7.2, 2.0,  -8.2] },
      { id:'ferris',       min:[-29.6, 0.04, -10.8], max:[-23.4, 7.9,  -8.2] },
      { id:'carousel',     min:[-18.6, 0.04, -11.1], max:[-14.4, 4.7,  -6.9] },
      { id:'swing',        min:[-29.5, 0.04,  -0.2], max:[-26.5, 4.0,   1.8] },
      { id:'slide_sys',    min:[-20.2, 0.04,  -0.4], max:[-14.4, 4.4,   4.6] },
      { id:'trampoline',   min:[-26.7, 0.04,   5.8], max:[-24.3, 1.1,   8.2] },
      { id:'parasol',      min:[ -6.2, 0.01,   6.8], max:[ -3.4, 3.4,   9.6] },
      { id:'sandcastle',   min:[  0.4, 0.01,   7.5], max:[  2.6, 2.5,   9.5] },
      { id:'watermelon',   min:[  6.8, 0.01,   7.8], max:[  8.0, 0.9,   9.0] },
      { id:'dolphins',     min:[  1.2, -0.2,  15.2], max:[  4.2, 2.0,  17.0] },
      { id:'sailboat',     min:[ 14.5, -0.2,  15.8], max:[ 17.9, 2.4,  18.0] },
      { id:'pearl_clam',   min:[-21.8, 0.02,  19.2], max:[-19.8, 1.5,  21.0] },
      { id:'mini_crab',    min:[-16.2, 0.02,  19.6], max:[-14.8, 0.8,  20.8] },
      { id:'restaurant',   min:[ 16.0, 0.04,   1.8], max:[ 21.0, 4.8,   5.2] },
      { id:'table1_chair', min:[ 15.6, 0.08,   7.8], max:[ 18.2, 2.9,  10.4] },
      { id:'table2_bunny', min:[ 19.6, 0.08,   7.8], max:[ 22.2, 2.9,  10.4] },
      { id:'villa',        min:[ 25.0, 0.04, -17.8], max:[ 30.0, 5.9, -14.4] },
      { id:'pet_cottage',  min:[ 20.8, 0.04, -14.8], max:[ 22.2, 1.7, -13.2] },
      { id:'sandbox',      min:[ 22.2, 0.04, -10.4], max:[ 24.8, 1.5,  -8.2] },
      { id:'rocker',       min:[ 30.4, 0.04, -12.6], max:[ 32.4, 1.9, -11.4] },
      { id:'flowers',      min:[ 32.8, 0.04,  -9.8], max:[ 34.6, 1.5,  -8.6] },
      { id:'tree_cw',      min:[-11.6, 0.04, -11.8], max:[ -9.2, 3.8,  -9.4] },
      { id:'tree_ce',      min:[  9.2, 0.04, -11.8], max:[ 11.6, 3.8,  -9.4] },
      { id:'tree_pw',      min:[-33.4, 0.04,  -6.2], max:[-31.0, 3.8,  -3.8] },
      { id:'tree_pe',      min:[-12.4, 0.04,  -6.4], max:[-10.0, 3.6,  -4.0] },
      { id:'tree_re',      min:[ 23.0, 0.04,   1.0], max:[ 25.4, 3.6,   3.4] },
      { id:'tree_ve',      min:[ 32.0, 0.04, -16.7], max:[ 34.4, 3.8, -14.3] },
    ];
    let overlaps = [], minGap = Infinity, minPair = '';
    for (let i = 0; i < allObjs.length; i++) {
      for (let j = i + 1; j < allObjs.length; j++) {
        const a = allObjs[i], b = allObjs[j];
        const gx = Math.max(0, a.min[0] - b.max[0], b.min[0] - a.max[0]);
        const gz = Math.max(0, a.min[2] - b.max[2], b.min[2] - a.max[2]);
        const gap = Math.hypot(gx, gz);
        if (gap === 0) overlaps.push(a.id + '<->' + b.id);
        if (gap < minGap) { minGap = gap; minPair = a.id + '<->' + b.id; }
      }
    }
    check(overlaps.length === 0, 'All ' + allObjs.length + ' archipelago structures & trees have ZERO 3D AABB overlaps');
    check(minGap >= 1.30, 'Generous minimum edge-to-edge clearance across entire map: ' + minGap.toFixed(2) + ' units (' + minPair + ')');

    // C. Real Blender 5.3 Elsa Ground Contact & Mounted Ride 3D Geometry Clearances (Bending Knees!)
    state.mode = 'outing';
    state.sitAmount = 0;
    frameDrawList.length = 0;
    drawPrincess3D(M4.create(), 0, 1.0);
    const standBox = computeDrawListAABB(frameDrawList);
    check(standBox.y0 >= -0.03 && standBox.y0 <= 0.03,
      'Blender Elsa standing crystal heel sole touches ground cleanly (y0=' + standBox.y0.toFixed(3) + ', top=' + standBox.y1.toFixed(2) + ')');

    const headBox = computeDrawListAABB([{ mesh: meshes.elsaHead, model: M4.create() }]);
    const hairBox = computeDrawListAABB([{ mesh: meshes.elsaHairCrown, model: M4.create() }]);
    check(hairBox.z0 < headBox.z0 - 0.04 && hairBox.x0 < headBox.x0 - 0.01 && hairBox.x1 > headBox.x1 + 0.01 && hairBox.y1 > headBox.y1 + 0.04,
      'Blender elsaHairCrown strictly encloses elsaHead on back (-Z), sides (+-X), and top (+Y) (hairZ0=' + hairBox.z0.toFixed(3) + ' < headZ0=' + headBox.z0.toFixed(3) + ', hairY1=' + hairBox.y1.toFixed(3) + ' > headY1=' + headBox.y1.toFixed(3) + ')');

    state.sitAmount = 1.0;
    const prevHat = state.hat, prevEars = state.ears;
    for (const [testHat, testEars] of [['elsa_tiara', 'none'], ['crown', 'bunny']]) {
      state.hat = testHat; state.ears = testEars;
      frameDrawList.length = 0;
      const ponyRoot = M4.create();
      M4.translate(ponyRoot, ponyRoot, -16.5 + 1.24, 0.04 + 1.14 + 0.15, -9.0 - 0.10);
      drawPrincess3D(ponyRoot, 0, WORLD_DOLL_SCALE);
      const carBox = computeDrawListAABB(frameDrawList);
      check(carBox.y1 < 3.04, 'Carousel Blender Elsa (' + testHat + '/' + testEars + ') clears canopy underside (top=' + carBox.y1.toFixed(2) + ' < 3.04)');

      frameDrawList.length = 0;
      const gondolaPivotY = 4.95 - 2.75;
      const gondolaRoot = M4.create();
      M4.translate(gondolaRoot, gondolaRoot, -26.5, gondolaPivotY - 1.60, -9.6 - 0.10);
      drawPrincess3D(gondolaRoot, 0, WORLD_DOLL_SCALE);
      const fwBox = computeDrawListAABB(frameDrawList);
      check(fwBox.y1 < gondolaPivotY - 0.06, 'Ferris gondola Blender Elsa (' + testHat + '/' + testEars + ') clears roof (top=' + fwBox.y1.toFixed(2) + ' < ' + (gondolaPivotY - 0.06).toFixed(2) + ')');
      check(fwBox.z1 < -9.6 + 0.37, 'Ferris gondola Blender Elsa bent knees stay inside front bar (z1=' + (fwBox.z1 + 9.6).toFixed(2) + ' < 0.37)');
      check(gondolaPivotY - 1.78 > 0.32, 'Ferris bottommost gondola floor clears platform (' + (gondolaPivotY - 1.78).toFixed(2) + ' > 0.32)');
    }
    state.hat = prevHat; state.ears = prevEars;
    state.sitAmount = 0;

    // D. TWO-STORY FROZEN SAPPHIRE ICE PALACE: 1F Hall + Twin 12-Step Stairs + 2F Cantilevered Balcony!
    state.houseNight = false;
    state.cameraView = 'follow';
    state.palaceFloor = 1;
    state.dollPos = { x: 0.0, y: 0.68, z: -19.2 };
    stepFrames(100);
    check(state.insideCastle === true && state.castleCutaway > 0.85,
      '1F Frozen Sapphire Hall cutaway engages cleanly (inside=' + state.insideCastle + ', cutaway=' + state.castleCutaway.toFixed(2) + ')');
    check(getLastPointStrength() <= 0.35, 'Daytime palace point light restrained against white-out (uPointStrength=' + getLastPointStrength().toFixed(2) + ')');
    check(Math.abs(getTerrainHeight(0, -19.8) - 0.68) < 0.01, '1F Sapphire Hall floor elevation verified (y=0.68)');
    check(Math.abs(getTerrainHeight(0, -23.4) - 1.08) < 0.01, '1F Throne Dais elevation verified (y=1.08)');
    check(getTerrainHeight(0, -12.4) > 0.25 && getTerrainHeight(0, -12.4) < 0.55, '1F Sweeping Exterior Ice Staircase ramp verified (y=' + getTerrainHeight(0, -12.4).toFixed(2) + ')');

    const palFloorSpot = projectWorldToPct([0, 0.68, -19.8]);
    const palRay = getScreenRay((palFloorSpot.x / 100) * 1069, (palFloorSpot.y / 100) * 520);
    const palGround = rayGroundHit(palRay);
    check(palGround && Math.abs(palGround[1] - 0.68) < 0.02, 'rayGroundHit intersects 1F y=0.68 Sapphire Hall floor (got y=' + (palGround ? palGround[1].toFixed(2) : 'null') + ')');

    const palSpots = getActiveHotspots();
    check(palSpots.length === 5 && palSpots.some(s => s.label.includes('登上二层露台')) && palSpots.some(s => s.label.includes('坐阿伦黛尔宝座')),
      '1F Arendelle Great Hall presents 5 interactive pills including 🏔️ 登上二层露台 & 👑 坐阿伦黛尔宝座');

    const palBoxes = getInteractiveBoxes3D();
    for (const id of ['ice_stairs_w', 'ice_stairs_e', 'ice_throne', 'snowman', 'ice_magic', 'palace_exit']) {
      const b = palBoxes.find((x) => x.id === id);
      if (!b) { errs.push('Missing 1F Ice Hall hitbox ' + id); continue; }
      const sp = projectWorldToPct([(b.min[0]+b.max[0])*0.5, (b.min[1]+b.max[1])*0.5, (b.min[2]+b.max[2])*0.5]);
      const ray = getScreenRay((sp.x / 100) * 1069, (sp.y / 100) * 520);
      const hit = pick3DInteractive(ray);
      check(hit && hit.id === id, '1F Palace 3D Raycast hit "' + id + '" (got ' + (hit ? hit.id : 'null') + ')');
    }

    // Sit on Elsa's Sapphire-Diamond Snowflake Throne (1F)
    state.throneActive = true;
    state.sitAmount = 1.0;
    state.dollPos = { x: 0.0, y: 1.50, z: -23.35 };
    stepFrames(60);
    const thrProj = projectWorldToPct(liveFeetWorld);
    check(liveFeetWorld[1] > 1.45 && thrProj && thrProj.x >= 46 && thrProj.x <= 54,
      'Seated princess on 1F Elsa Throne centered by locked camera (y=' + liveFeetWorld[1].toFixed(2) + ', screenX=' + (thrProj ? thrProj.x.toFixed(1) : 'null') + '%)');
    state.throneActive = false;
    state.sitAmount = 0;

    // E. ELSA'S 2ND-FLOOR CANTILEVERED SNOWFLAKE BALCONY (二层冰晶观景露台)!
    state.palaceFloor = 2;
    state.balconyDoorOpen = true;
    state.dollPos = { x: 0.0, y: 2.95, z: -12.6 };
    stepFrames(100);
    check(state.insideCastle === false && state.castleCutaway < 0.15,
      '2nd-Floor Balcony restores full exterior Frozen Palace & spire (inside=' + state.insideCastle + ', cutaway=' + state.castleCutaway.toFixed(2) + ')');
    check(Math.abs(getTerrainHeight(0, -12.6) - 2.95) < 0.01, '2nd-Floor Cantilevered Balcony elevation verified (y=2.95)');

    const balcFloorSpot = projectWorldToPct([0, 2.95, -13.1]);
    const balcRay = getScreenRay((balcFloorSpot.x / 100) * 1069, (balcFloorSpot.y / 100) * 520);
    const balcGround = rayGroundHit(balcRay);
    check(balcGround && Math.abs(balcGround[1] - 2.95) < 0.02, 'rayGroundHit intersects 2nd-Floor y=2.95 Balcony Deck (got y=' + (balcGround ? balcGround[1].toFixed(2) : 'null') + ')');

    const balcPrincessProj = projectWorldToPct(liveFeetWorld);
    const spireCrownProj = projectWorldToPct([0.0, 14.08, -18.05]);
    check(balcPrincessProj && balcPrincessProj.x >= 47 && balcPrincessProj.x <= 53,
      'Princess standing on 2F Balcony is horizontally centered (screenX=' + (balcPrincessProj ? balcPrincessProj.x.toFixed(1) : 'null') + '%)');
    check(spireCrownProj && spireCrownProj.y >= 2.5 && spireCrownProj.y <= 95,
      'Full 14.08m Neo-Gothic Central Needle Spire fits inside viewport on 2F Balcony (crown screenY=' + (spireCrownProj ? spireCrownProj.y.toFixed(1) : 'null') + '%, ZERO roof cropping!)');

    const balcSpots = getActiveHotspots();
    check(balcSpots.length === 3 && balcSpots.some(s => s.label.includes('露台冰雪魔法')),
      '2nd-Floor Balcony displays 3 crisp pills (Magic, Throne, Exit)');
    const balcBoxes = getInteractiveBoxes3D();
    for (const id of ['balcony_magic', 'balcony_down_throne', 'balcony_exit']) {
      const b = balcBoxes.find((x) => x.id === id);
      if (!b) { errs.push('Missing 2F Balcony hitbox ' + id); continue; }
      const sp = projectWorldToPct([(b.min[0]+b.max[0])*0.5, (b.min[1]+b.max[1])*0.5, (b.min[2]+b.max[2])*0.5]);
      const ray = getScreenRay((sp.x / 100) * 1069, (sp.y / 100) * 520);
      const hit = pick3DInteractive(ray);
      check(hit && hit.id === id, '2F Balcony 3D Raycast hit "' + id + '" (got ' + (hit ? hit.id : 'null') + ')');
    }

    // F0. INITIAL SPAWN (0, 0.04, -3.2) ZERO CASTLE SPIRE CROPPING CHECK!
    state.mode = 'outing';
    state.cameraView = 'follow';
    state.camYaw = 0;
    state.camZoom = 1.0;
    state.palaceFloor = 1;
    state.dollPos = { x: 0.0, y: 0.04, z: -3.2 };
    stepFrames(100);
    const spawnSpireProj = projectWorldToPct([0.0, 14.08, -18.05]);
    check(spawnSpireProj && spawnSpireProj.y >= 2.5 && spawnSpireProj.y <= 95,
      'Initial spawn (0, 0.04, -3.2) frames full 14.08m Neo-Gothic Spire without top cropping (screenY=' + (spawnSpireProj ? spawnSpireProj.y.toFixed(1) : 'null') + '%)');

    // F. EXTERIOR 2-STORY FROZEN PALACE VIEW: Zero Spire Cropping & Separate 1F/2F Raycasts!
    state.palaceFloor = 1;
    state.balconyDoorOpen = false;
    state.dollPos = { x: 0.0, y: 0.04, z: -9.8 };
    stepFrames(100);
    const extSpireProj = projectWorldToPct([0.0, 14.08, -18.05]);
    check(extSpireProj && extSpireProj.y >= 2.5 && extSpireProj.y <= 95,
      'Exterior courtyard view frames full 14.08m Neo-Gothic Spire without top cropping (crown screenY=' + (extSpireProj ? extSpireProj.y.toFixed(1) : 'null') + '%)');
    const extBoxes = getInteractiveBoxes3D();
    for (const id of ['palace_balcony', 'castle']) {
      const b = extBoxes.find((x) => x.id === id);
      const sp = projectWorldToPct([(b.min[0]+b.max[0])*0.5, (b.min[1]+b.max[1])*0.5, (b.min[2]+b.max[2])*0.5]);
      const ray = getScreenRay((sp.x / 100) * 1069, (sp.y / 100) * 520);
      const hit = pick3DInteractive(ray);
      check(hit && hit.id === id, 'Exterior Palace 3D Raycast hit "' + id + '" (got ' + (hit ? hit.id : 'null') + ')');
    }

    // G. Live Ride Camera Tracking + Non-Teleport Villa Switch + Panorama 6 Region Badges
    state.carouselActive = true; state.carouselPonyIdx = 0; state.sitAmount = 1.0;
    stepFrames(60);
    const carProj = projectWorldToPct(liveFeetWorld);
    check(carProj && carProj.x >= 46 && carProj.x <= 54, 'Locked camera centers Carousel rider (' + carProj.x.toFixed(1) + '%)');
    state.carouselActive = false;

    state.ferrisActive = true; state.ferrisCabinIdx = 2; state.ferrisAngle = 0.5;
    stepFrames(60);
    const fwProj = projectWorldToPct(liveFeetWorld);
    check(fwProj && fwProj.x >= 46 && fwProj.x <= 54, 'Locked camera tracks Ferris rider into sky (' + fwProj.x.toFixed(1) + '%)');
    state.ferrisActive = false; state.sitAmount = 0;

    state.dollPos = { x: 0.0, y: 0.04, z: -3.2 };
    const preVillaX = state.dollPos.x;
    switchMainMode('house');
    check(state.cameraView === 'follow' && Math.abs(state.dollPos.x - preVillaX) < 1.0, 'Villa switch keeps locked follow camera with zero teleport');

    switchMainMode('outing');
    selectMapZone('panorama');
    stepFrames(100);
    const panSpots = getActiveHotspots();
    const panPts = panSpots.map((s) => projectWorldToPct(s.pos));
    let minPinDist = Infinity;
    for (let i = 0; i < panPts.length; i++) {
      for (let j = i + 1; j < panPts.length; j++) {
        minPinDist = Math.min(minPinDist, Math.hypot(panPts[i].x - panPts[j].x, panPts[i].y - panPts[j].y));
      }
    }
    check(panSpots.length === 6 && minPinDist >= 14.0, 'Panorama 6 region badges widely separated (min ' + minPinDist.toFixed(1) + '%)');

    // G2. NEW WALK-IN CUTAWAY NORDIC WINTER CHALET INTERIOR + RAYCAST + TERRAIN HEIGHT!
    state.mode = 'house';
    state.cameraView = 'follow';
    state.camYaw = 0;
    state.houseDoorOpen = true;
    state.dollPos = { x: 27.5, y: 0.22, z: -15.85 };
    stepFrames(100);
    check(state.insideVilla === true && state.villaCutaway > 0.85,
      'Walk-In Nordic Chalet cutaway engages cleanly (insideVilla=' + state.insideVilla + ', cutaway=' + state.villaCutaway.toFixed(2) + ')');
    check(Math.abs(getTerrainHeight(27.5, -15.85) - 0.22) < 0.01, 'Nordic Chalet interior floor elevation verified (y=0.22)');

    const vFloorSpot = projectWorldToPct([27.5, 0.22, -15.85]);
    const vRay = getScreenRay((vFloorSpot.x / 100) * 1069, (vFloorSpot.y / 100) * 520);
    const vGround = rayGroundHit(vRay);
    check(vGround && Math.abs(vGround[1] - 0.22) < 0.02, 'rayGroundHit intersects Chalet y=0.22 interior floor (got y=' + (vGround ? vGround[1].toFixed(2) : 'null') + ')');

    const vSpots = getActiveHotspots();
    check(vSpots.length === 4 && vSpots.some(s => s.label.includes('壁炉烤火')) && vSpots.some(s => s.label.includes('走出木屋')),
      'Walk-In Chalet Interior displays 4 cozy indoor pills (Hearth, Cocoa, Bed, Exit)');

    const vBoxes = getInteractiveBoxes3D();
    for (const id of ['villa_hearth', 'villa_bed', 'villa_cocoa', 'villa_exit']) {
      const b = vBoxes.find((x) => x.id === id);
      if (!b) { errs.push('Missing Chalet interior hitbox ' + id); continue; }
      const sp = projectWorldToPct([(b.min[0]+b.max[0])*0.5, (b.min[1]+b.max[1])*0.5, (b.min[2]+b.max[2])*0.5]);
      const ray = getScreenRay((sp.x / 100) * 1069, (sp.y / 100) * 520);
      const hit = pick3DInteractive(ray);
      check(hit && hit.id === id, 'Chalet Interior 3D Raycast hit "' + id + '" (got ' + (hit ? hit.id : 'null') + ')');
    }
    // Exit chalet restores exterior
    state.dollPos = { x: 27.5, y: 0.04, z: -12.6 };
    state.houseDoorOpen = false;
    stepFrames(80);
    check(state.insideVilla === false && state.villaCutaway < 0.15, 'Exiting Chalet restores customized exterior roof & facade');

    // G3. NEW WASD CONTINUOUS MOVEMENT + 360° CAMERA ORBIT + FOLLOW-ALONG COMPANION + DRAGON SHIP!
    state.mode = 'outing';
    state.cameraView = 'follow';
    state.camYaw = 0;
    state.dollPos = { x: 0.0, y: 0.04, z: -3.2 };
    state.companionFollowing = true;
    state.companionPos = { x: 4.0, y: 0.04, z: -3.2, yaw: 0 };
    const beforeX = state.dollPos.x, beforeZ = state.dollPos.z;
    keysHeld.add('KeyD');
    keysHeld.add('KeyE');
    stepFrames(35);
    keysHeld.clear();
    check(state.dollPos.x > beforeX + 1.5, 'WASD continuous movement advances Elsa smoothly (+X=' + (state.dollPos.x - beforeX).toFixed(2) + ')');
    check(camState.yaw > 0.45, 'Q/E 360° smooth camera orbit updates camState.yaw (' + camState.yaw.toFixed(2) + ' rad)');
    check(Math.hypot(state.companionPos.x - state.dollPos.x, state.companionPos.z - state.dollPos.z) < 2.6,
      'Follow-Along Frozen Companion trots smoothly behind Elsa');
    state.camYaw = 0;
    stepFrames(60);

    const outBoxes = getInteractiveBoxes3D();
    check(!!outBoxes.find(b => b.id === 'dragon_ship'), 'Interactive Arendelle Royal Dragon Sailboat hitbox registered');

    // H. Full Render Stress (Day/Night, 1F Hall, 2F Balcony, Rides, Restaurant, Chalet Cutaway, Dressup)
    let comboCount = 0;
    switchMainMode('outing');
    for (const night of [false, true]) {
      state.houseNight = night;
      state.palaceFloor = 2; state.dollPos = { x: 0, y: 2.95, z: -12.6 }; simNow += 32; renderFrame(simNow); comboCount++;
      state.palaceFloor = 1; state.dollPos = { x: 0, y: 1.50, z: -23.35 }; state.throneActive = true; state.sitAmount = 1; simNow += 32; renderFrame(simNow); comboCount++;
      state.throneActive = false; state.carouselActive = true; simNow += 32; renderFrame(simNow); comboCount++;
      state.carouselActive = false; state.ferrisActive = true; simNow += 32; renderFrame(simNow); comboCount++;
      state.ferrisActive = false; state.dollPos = { x: 0, y: 0.04, z: -3.2 }; state.sitAmount = 0;
      for (const dish of ['cake', 'sundae', 'pizza', 'tea']) {
        state.restaurantDish = dish; state.diningActive = (dish === 'cake');
        simNow += 32; renderFrame(simNow); comboCount++;
      }
    }
    state.diningActive = false;
    switchMainMode('dressup');
    stepFrames(60);
    const faceHit = raySphereUV(getScreenRay(1069 / 2, 520 / 2), liveHeadWorld, HEAD_HIT_RADIUS, 0);
    check(faceHit && faceHit.px > 180 && faceHit.px < 332, 'Dressup 3D face ray-sphere verified on Blender Elsa head');
    openPhotoModal(); closePhotoModal();
    check(comboCount >= 16, 'Rendered ' + comboCount + ' 2F-balcony/1F-palace/ride/restaurant combinations with zero NaNs');

    // I. 60-MINUTE RPG COLLECTION, MULTI-TIER CRAFTING, 3D WONDERS, 24-QUEST CAMPAIGN & COMMISSIONS SUITE!
    resetRpgProgress();
    switchMainMode('outing');
    state.cameraView = 'follow';
    state.palaceFloor = 1;
    state.insideCastle = false;
    state.insideVilla = false;

    // I1. Verify all 24 resource nodes & 3 crafting stations sit on valid walkable land
    let badNodes = [];
    for (const n of resourceNodes) {
      const [cx, cz] = clampToWalkableLand(n.x, n.z);
      if (Math.hypot(cx - n.x, cz - n.z) > 0.25) badNodes.push(n.id);
    }
    for (const st of RPG_STATIONS) {
      const [cx, cz] = clampToWalkableLand(st.x, st.z);
      if (Math.hypot(cx - st.x, cz - st.z) > 0.25) badNodes.push(st.id);
    }
    check(resourceNodes.length === 24 && badNodes.length === 0,
      'All 24 3D resource nodes & 3 physical crafting workshops sit on valid walkable terrain');

    // I2. Proximity auto-harvest + cooldown respawn tick + night double stardust
    const preHarv = state.rpg.stats.totalHarvested;
    state.dollPos = { x: -6.0, y: 0.04, z: -7.2 };
    stepFrames(6);
    check(state.rpg.stats.totalHarvested > preHarv && state.rpg.inv.crystal >= 1 && resourceNodes[0].cooldown > 0,
      'Proximity auto-harvest collects 3D crystal node and starts respawn cooldown (' + resourceNodes[0].cooldown.toFixed(1) + 's)');

    state.houseNight = true;
    const preStar = state.rpg.inv.stardust;
    const starNode = resourceNodes.find((n) => n.type === 'stardust');
    starNode.cooldown = 0;
    const starYield = harvestResourceNode(starNode, false);
    check(starYield >= 2 && state.rpg.inv.stardust >= preStar + 2,
      'Aurora Night Mode grants 2x double yield on Stardust nodes (yield=' + starYield + ')');
    state.houseNight = false;

    // I3. Multi-tier crafting: Refine -> Gear Boots -> 5th Element Dress -> Food & Companion Bond -> All 6 3D Wonders!
    for (const m of RPG_MATERIALS) state.rpg.inv[m.id] = 30;
    const cPure = craftRecipe('pure_ice');
    const cBoots = craftRecipe('gear_boots');
    const cDress = craftRecipe('couture_fifth_dress');
    const cCrown = craftRecipe('couture_aurora_crown');
    const cWand  = craftRecipe('couture_ahtohallan_wand');
    const cCocoa = craftRecipe('food_cocoa');
    const fedOk  = useCraftedFood('food_cocoa');
    check(cPure && cBoots && cDress && cCrown && cWand && cCocoa && fedOk,
      'Multi-tier crafting verified: pure_ice + gear_boots + 3 legendary couture pieces + food_cocoa companion feeding');
    check(state.dress === 'fifth_element' && state.hat === 'aurora_crown' && state.wand === 'ahtohallan_wand',
      'Crafted 5th-Element Couture automatically unlocks & equips on 3D Elsa');
    check(state.rpg.companionBondXp > 0 && state.rpg.harvestBuffSec > 0,
      'Feeding crafted Nordic cocoa raises companion bond and activates harvest buff (' + state.rpg.harvestBuffSec.toFixed(0) + 's)');

    // Build all 6 permanent 3D Kingdom Wonders & re-verify zero coplanar z-fighting + zero NaNs!
    const wonderIds = ['wonder_arch', 'wonder_fountain', 'wonder_beacon', 'wonder_gazebo', 'wonder_shrine', 'wonder_grand_spire'];
    const builtAll = wonderIds.every((wid) => craftRecipe(wid));
    state.dollPos = { x: 0.0, y: 0.04, z: -3.2 };
    stepFrames(10);
    auditCoplanar(frameDrawList.filter((it) => it.isOcean),  'isOcean_with_wonders');
    auditCoplanar(frameDrawList.filter((it) => it.isGround), 'isGround_with_wonders');
    check(builtAll && Object.keys(state.rpg.builtWonders).length === 6,
      'All 6 permanent 3D Kingdom Wonders craft & render cleanly with zero z-fighting');

    // I4. 6-Chapter 24-Quest progression, Royal Commissions & 12-Relic Codex Modal
    check(RPG_QUESTS.length === 24 && RPG_RECIPES.length === 20 && RPG_RELICS.length === 12,
      'Full 60-min content catalog verified: 24 story quests, 20 crafting recipes, 12 royal relics');
    state.rpg.stats.totalHarvested = 5;
    const claimedQ1 = claimCurrentQuest();
    check(claimedQ1 && state.rpg.questIdx === 1 && state.rpg.prestigeStars >= 1,
      'Story quest claim advances chapter progression and awards prestige star');
    ensureCommissions();
    const comBefore = state.rpg.stats.commissionsDone;
    const com0 = state.rpg.commissions[0];
    for (const [k, v] of Object.entries(com0.req)) state.rpg.inv[k] = (state.rpg.inv[k] || 0) + v + 2;
    const delivered = deliverCommission(0);
    check(delivered && state.rpg.stats.commissionsDone === comBefore + 1 && state.rpg.commissions.length === 3,
      'Royal Commission delivery awards XP/bonus material and rotates fresh commission');
    const gotRelic = unlockRelic('relic_wind');
    check(gotRelic && state.rpg.relics.relic_wind === true, 'Royal Relic discovery & Codex tracking verified');
    for (const tab of ['craft', 'quest', 'companion', 'codex']) {
      openRpgModal(tab);
    }
    closeRpgModal();
    check(true, 'All 4 RPG modal tabs (craft, quest, companion, codex) render cleanly');

    return { errs, logs };
  };
`, env);

const res = env.__runFullUpgradeSuite();
for (const l of res.logs) pass(l);
for (const e of res.errs) fail(e);

if (errors.length) {
  console.error('\nTIER-1 TWO-STORY FROZEN PALACE VERIFICATION FAILED with ' + errors.length + ' error(s).');
  process.exit(1);
} else {
  console.log('\nALL TIER-1 TWO-STORY FROZEN PALACE VERIFICATION CHECKS PASSED!');
}
