// Aura Clash UI · all twelve controls · MIT · https://github.com/finktheartist/aura-clash-ui
// Built from src/ by tools/build.mjs. Edit src/, not this file.
var Yt=`#version 300 es
in vec2 aPos;
out vec2 vUv;
void main() {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}`,Do=`#version 300 es
precision highp float;

uniform vec2 uRes;
uniform float uTime;
uniform float uDpr;
uniform float uDark;     // 0.0 = warm paper light, 1.0 = midnight dojo dark
uniform int uMode;       // 0=flameBar, 1=spectralRing, 2=kiAura, 3=beamClash, 4=sealVortex, 5=burstFlare
uniform vec4 uBox;       // cx, cy, hw, hh (CSS px, y-down)
uniform float uRad;      // corner radius (CSS px)
uniform float uLit;      // global visibility 0..1
uniform float uLevel;    // intensity / progress 0..3
uniform float uHeight;   // flame/aura reach (CSS px)
uniform float uSpeed;    // animation speed multiplier
uniform float uParam1;   // mode-specific
uniform float uParam2;   // mode-specific
uniform float uParam3;   // mode-specific
uniform vec3 uOuter;
uniform vec3 uMid;
uniform vec3 uCore;
uniform vec3 uRim;

layout(location = 0) out vec4 outColor;
layout(location = 1) out vec4 outBloom;

// --- Clean isotropic 2D Simplex Noise ---
vec3 mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec2 mod289(vec2 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec3 permute(vec3 x) { return mod289(((x * 34.0) + 1.0) * x); }

float snoise(vec2 v) {
  const vec4 C = vec4(0.211324865405187, 0.366025403784439,
                     -0.577350269189626, 0.024390243902439);
  vec2 i  = floor(v + dot(v, C.yy));
  vec2 x0 = v - i + dot(i, C.xx);
  vec2 i1 = (x0.x > x0.y) ? vec2(1.0, 0.0) : vec2(0.0, 1.0);
  vec4 x12 = x0.xyxy + C.xxzz;
  x12.xy -= i1;
  i = mod289(i);
  vec3 p = permute(permute(i.y + vec3(0.0, i1.y, 1.0)) + i.x + vec3(0.0, i1.x, 1.0));
  vec3 m = max(0.5 - vec3(dot(x0, x0), dot(x12.xy, x12.xy), dot(x12.zw, x12.zw)), 0.0);
  m = m * m;
  m = m * m;
  vec3 x = 2.0 * fract(p * C.www) - 1.0;
  vec3 h = abs(x) - 0.5;
  vec3 ox = floor(x + 0.5);
  vec3 a0 = x - ox;
  m *= 1.79284291400159 - 0.85373472095314 * (a0 * a0 + h * h);
  vec3 g;
  g.x = a0.x * x0.x + h.x * x0.y;
  g.yz = a0.yz * x12.xz + h.yz * x12.yw;
  return 130.0 * dot(m, g);
}

const mat2 ROT = mat2(0.80, 0.60, -0.60, 0.80);

// Smooth 2-octave painterly noise (sculptural anime silhouettes, ZERO pixel grit!)
float fbm2(vec2 p) {
  float f = 0.64 * (snoise(p) * 0.5 + 0.5);
  p = ROT * p * 2.02 + vec2(11.3, 7.1);
  f += 0.36 * (snoise(p) * 0.5 + 0.5);
  return f;
}

// 3-octave fluid noise for internal flow & beam plasma
float fbm3(vec2 p) {
  float f = 0.56 * (snoise(p) * 0.5 + 0.5);
  p = ROT * p * 2.04 + vec2(17.3, 9.2);
  f += 0.29 * (snoise(p) * 0.5 + 0.5);
  p = ROT * p * 2.08 + vec2(5.7, 13.4);
  f += 0.15 * (snoise(p) * 0.5 + 0.5);
  return f;
}

float ridged2(vec2 p) {
  float n1 = 1.0 - abs(snoise(p));
  p = ROT * p * 2.05 + vec2(6.1, 14.3);
  float n2 = 1.0 - abs(snoise(p));
  return 0.68 * n1 * n1 + 0.32 * n2 * n2;
}

float hash21(vec2 p) {
  p = fract(p * vec2(234.34, 435.345));
  p += dot(p, p + 34.23);
  return fract(p.x * p.y);
}

vec2 hash22(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.xx + p3.yz) * p3.zy);
}

// Fast 2D Voronoi cellular F1 distance (drives Stylized-Sword-Aura & Godot-style cel flame erosion)
float voronoiF1(vec2 x) {
  vec2 n = floor(x);
  vec2 f = fract(x);
  float md = 8.0;
  for (int j = -1; j <= 1; j++) {
    for (int i = -1; i <= 1; i++) {
      vec2 g = vec2(float(i), float(j));
      vec2 o = hash22(n + g);
      vec2 r = g + o - f;
      md = min(md, dot(r, r));
    }
  }
  return sqrt(md);
}

float sdRR(vec2 p, vec2 b, float r) {
  vec2 q = abs(p) - b + r;
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

// Unified cel-fire compositing shader language across ALL 12 controls!):
// Razor-sharp 3-band stepped cel tiers + deep shadow-tip curl + bold dark-ink calligraphic outline
// on BOTH Warm Paper and Midnight Dojo + selective optical outer halo strictly outside the ink contour.
vec4 shadeSakuga(float field, float temp, float distFromCore, float glowReach) {
  float aa = 0.032;
  float body = smoothstep(-aa, aa, field);

  // Crisp calligraphic anime dark-ink contour tracing every flame tongue on BOTH Paper & Dark!
  float inkW = mix(0.115, 0.095, uDark);
  float innerBody = smoothstep(inkW - aa, inkW + aa, field);
  vec3 cInk   = mix(uRim * 0.72, uRim * 0.34, uDark);
  vec3 cDeep  = mix(uOuter * 0.62, mix(uRim * 0.85, uOuter * 0.72, 0.5), uDark);
  vec3 cOuter = mix(uOuter * 0.94, uOuter * 1.12, uDark);
  vec3 cHot   = mix(uCore, vec3(1.0, 0.996, 0.98), 0.86);

  // Razor-sharp stepped anime luminance ladder (shadow curl -> primary -> neon mid -> white-hot heart!)
  float bandPri  = smoothstep(0.14, 0.19, temp);
  float bandMid  = smoothstep(0.38, 0.43, temp);
  float bandCore = smoothstep(0.66, 0.71, temp);
  float bandHot  = smoothstep(0.84, 0.88, temp);

  vec3 col = mix(cDeep, cOuter, bandPri);
  col = mix(col, uMid, bandMid);
  col = mix(col, uCore, bandCore);
  col = mix(col, cHot, bandHot);
  col = mix(cInk, col, innerBody);

  // Selective luminous optical bloom strictly behind the crisp dark-ink silhouette
  float outside = max(0.0, -field);
  float haloFall = exp(-outside * mix(6.8, 3.6, uDark)) * (1.0 - smoothstep(0.0, glowReach, distFromCore));
  float haloA = (1.0 - body) * haloFall * mix(0.16, 0.48, uDark);
  vec3 haloCol = mix(uOuter, uMid, 0.52);

  float a = clamp(body + haloA * (1.0 - body), 0.0, 1.0);
  vec3 rgb = (col * body + haloCol * haloA * (1.0 - body)) / max(a, 0.0001);
  return vec4(rgb, a);
}

// =========================================================================
// MODE 0: SCULPTED CALLIGRAPHIC SAKUGA FIRE ON SUPER METER & TOAST
// Escalates dramatically from calm LV.1 edge lick -> LV.2 billowing plumes
// -> LV.3 MAX OVERDRIVE (double-layer overdrive aura shroud, side plasma
// jets, vertical ki wind-streaks, incandescent reactor core, detached wisps).
// =========================================================================
vec4 modeFlameBar(vec2 px, vec2 sizeCss) {
  vec2 rel = px - uBox.xy;
  float d = sdRR(rel, uBox.zw, uRad);
  float dOut = max(0.0, d);

  // Smooth boundary safety margin so flames NEVER crop at the canvas edge
  float mFade = smoothstep(0.0, 38.0, px.x) * smoothstep(sizeCss.x, sizeCss.x - 38.0, px.x)
              * smoothstep(0.0, 48.0, px.y) * smoothstep(sizeCss.y, sizeCss.y - 28.0, px.y);

  // Escalation kicks into overdrive EARLY \u2014 starting right at the 2nd notch (LV.2)!
  float od2 = smoothstep(1.35, 2.05, uLevel); // 0 at LV.1, 1.0 at LV.2+
  float od3 = smoothstep(2.25, 3.00, uLevel); // ramps into ULTRA GOD MODE at LV.3!
  float od  = clamp(od2 * 0.52 + od3 * 0.68, 0.0, 1.2);

  float xLeft = uBox.x - uBox.z;
  float xHot = uParam1;
  float sideReachPad = 24.0 + od2 * 44.0 + od3 * 64.0;
  float xMask = smoothstep(xLeft - sideReachPad, xLeft + 2.0, px.x)
              * smoothstep(xHot + sideReachPad, xHot - 4.0, px.x);
  if (xMask < 0.002) return vec4(0.0);

  float above = max(0.0, -rel.y - uBox.w);
  float below = max(0.0, rel.y - uBox.w);
  float topFace = smoothstep(uBox.w * 0.45, -uBox.w * 0.55, rel.y);
  float t = uTime * uSpeed;

  // Fluid S-curve curl warp: strictly capped so flames stay razor-graphic \u2014 ZERO woodgrain marbling!
  float hotDist = abs(px.x - xHot);
  float hotBoost = exp(-(hotDist * hotDist) / (1050.0 + uLevel * 380.0)) * (0.45 + 0.25 * uParam3);
  float wind = uParam2 * (0.26 + 0.24 * hotBoost);

  float xNorm = clamp(rel.x / max(uBox.z, 1.0), -1.6, 1.6);
  float fanOut = (od2 * 0.10 + od3 * 0.14) * xNorm * above;

  float curlAmp = min(22.0 + 4.0 * od3, 9.0 + above * 0.16);
  float curlX = snoise(vec2(px.x * 0.016, px.y * 0.011 + t * 1.75)) * curlAmp;
  float curlY = snoise(vec2(px.x * 0.017 + 13.7, px.y * 0.012 + t * 1.55)) * min(9.0, 4.5 + above * 0.05);
  vec2 q = vec2(px.x + curlX - above * wind - fanOut, px.y + curlY);

  // Sculptural rolling flame billows (2-octave smooth noise -> sweeping anime tongues!)
  float macroBillow = fbm2(vec2(q.x * 0.013 - t * 0.48, t * 0.85));
  float lickShape   = fbm2(vec2(q.x * 0.031, q.y * 0.014 + t * 2.35));
  float sharpTip    = pow(clamp(fbm2(vec2(q.x * 0.045 + 4.2, q.y * 0.019 + t * 3.0)), 0.0, 1.0), 1.45);

  float fullBarMix = smoothstep(0.85, 1.55, uLevel);
  float leadFocus = mix(exp(-pow(max(0.0, xHot - px.x) / 105.0, 1.5)), 1.0, fullBarMix);
  float edgeTaper = smoothstep(xLeft - (16.0 * od2 + 34.0 * od3), xLeft + 18.0, px.x)
                  * smoothstep(xHot + 16.0 + (22.0 * od2 + 44.0 * od3), xHot - 12.0, px.x);
  float arch = 1.0 - (0.14 * od2 + 0.16 * od3) * clamp(xNorm * xNorm, 0.0, 1.3);

  // Furious reactor throb at LV.2 -> LV.3 ULTRA!
  float pulse = 1.0 + od2 * (0.08 * sin(t * 14.0)) + od3 * (0.15 * sin(t * 19.0) + 0.09 * sin(t * 31.0));

  float localH = uHeight * arch * (0.40 + 0.74 * macroBillow) * (0.50 + 0.90 * lickShape)
               * (1.0 + hotBoost) * pulse * (0.36 + 0.64 * edgeTaper) * (0.30 + 0.70 * leadFocus);

  // MASSIVE blazing wing-jets blasting horizontally & diagonally outward off BOTH rounded caps!
  float capSide = smoothstep(uBox.z - 16.0, uBox.z + 10.0, abs(rel.x));
  float capBand = exp(-pow((rel.y + 4.0 * od3) / (26.0 + 18.0 * od3), 2.0));
  float jetStream = fbm2(vec2(abs(rel.x) * 0.030 - t * (3.6 + 2.2 * od3), rel.y * 0.055 + sign(rel.x) * 4.3));
  float jetTip    = fbm2(vec2(abs(rel.x) * 0.052 - t * 5.2, rel.y * 0.085));
  float capJet = capSide * capBand * ((28.0 + 26.0 * jetStream) * od2 + (46.0 + 44.0 * jetStream * (0.6 + 0.6 * jetTip)) * od3) * pulse;

  // Under-bar blazing flames hugging & licking violently around the underside at LV.2 -> LV.3!
  float underNoise = fbm2(vec2(q.x * 0.044, q.y * 0.035 - t * 3.2));
  float rimBot = (2.6 + uLevel * 1.4 + od2 * 8.0 * underNoise + od3 * 16.0 * underNoise)
               * smoothstep(uBox.w + 8.0 + od2 * 14.0 + od3 * 22.0, -uBox.w * 0.2, rel.y);
  float flameReach = max(rimBot, max(capJet, localH * topFace));

  float rawField = (flameReach - dOut) / max(flameReach, 1.0);
  float tipCarve = smoothstep(0.16, 0.92, above / max(uHeight, 1.0));
  // Voronoi crescent anime flame erosion (matches fire!)
  float vorBar = voronoiF1(vec2(q.x * 0.025, (q.y + t * (82.0 + 48.0 * od)) * 0.021));
  float vorCarve = ((1.0 - vorBar) - 0.52) * (0.42 + 0.38 * tipCarve);
  float field = rawField + ((sharpTip - 0.38) * 0.32 + vorCarve) * max(topFace, capSide * od2);

  // Detached calligraphic teardrop flame droplets flying high out of the inferno
  vec2 dq = vec2(q.x * 0.040, (q.y + t * (62.0 + 45.0 * od)) * 0.025);
  float dropN = snoise(dq);
  float dropZone = (1.0 - smoothstep(uHeight * 0.44, uHeight * 1.65, above))
                 * smoothstep(10.0, 26.0, above) * edgeTaper * topFace;
  if (dropZone > 0.02) {
    float dropField = (dropN - (0.65 - 0.08 * od)) * 3.9;
    field = max(field, mix(-2.0, dropField, dropZone));
  }

  // Internal temperature: white-hot ionized reactor core -> electric neon mid -> saturated primary -> shadow curl tips!
  float contact = exp(-dOut / (8.0 + uLevel * 3.0 + od3 * 8.0)) * (0.44 + 0.56 * topFace + 0.30 * od);
  float innerFlow = fbm2(vec2(q.x * 0.036, q.y * 0.017 + t * 2.9));
  float temp = clamp(field * 0.52 + contact * (0.58 + 0.22 * od) + (innerFlow - 0.46) * 0.28, 0.0, 1.0);

  vec4 res = shadeSakuga(field, temp, dOut, uHeight * (1.35 + 0.45 * od));

  // --- OVERDRIVE VERTICAL KI SPIRES (STARTS AT LV.2, GOES NUCLEAR AT LV.3 ULTRA!) ---
  if (od > 0.02) {
    float sx = (rel.x - fanOut * 0.55) * 0.035 + sin(above * 0.028 + t * 5.8) * 0.24;
    float s1 = pow(clamp(1.0 - abs(snoise(vec2(sx, (px.y + t * (145.0 + 75.0 * od3)) * 0.0042))), 0.0, 1.0), 2.2);
    float s2 = pow(clamp(1.0 - abs(snoise(vec2(sx * 1.95 + 8.7, (px.y + t * (215.0 + 95.0 * od3)) * 0.0062))), 0.0, 1.0), 2.5);
    float spires = max(s1, s2 * 0.88);

    float spireMaxH = uHeight * (1.30 + 0.42 * od3) * arch * (0.52 + 0.68 * s1) * pulse;
    float hMask = smoothstep(spireMaxH, 6.0, above) * smoothstep(2.0, 16.0, above)
                * smoothstep(uBox.z + 32.0 + 36.0 * od3, uBox.z * 0.45, abs(rel.x)) * topFace;

    float spireBody = smoothstep(0.24, 0.50, spires * (0.50 + 0.98 * hMask)) * hMask;
    float spireCore = smoothstep(0.52, 0.76, spires * (0.58 + 0.98 * hMask)) * hMask;
    // Element-reactive overdrive spires (Arcane violet / Thunder cyan-gold / Solar crimson-gold!)
    vec3 spireLow = mix(uOuter, uOuter * 1.18, uDark);
    vec3 spireMid = mix(uMid, mix(uMid, uCore, 0.35), uDark);
    vec3 spireCol = mix(spireLow, spireMid, smoothstep(0.20, 0.56, spires));
    vec3 hotTip   = mix(uCore, vec3(1.0, 0.99, 0.96), 0.55 + od3 * 0.30);
    spireCol = mix(spireCol, hotTip, spireCore * mix(0.75, 1.0, uDark));

    float backGlow = exp(-dOut / (38.0 + 22.0 * od3 + 18.0 * uDark)) * smoothstep(uBox.w + 20.0, -uBox.w, rel.y)
                   * edgeTaper * od * mix(0.28, 0.52, uDark);
    float spireA = clamp(spireBody * mix(0.84, 0.92, uDark) * clamp(od * 1.1, 0.0, 1.0) + backGlow, 0.0, 1.0);
    vec3 backCol = mix(uMid, spireCol, clamp(spireBody * 1.5, 0.0, 1.0));

    float outA = clamp(res.a + spireA * (1.0 - res.a), 0.0, 1.0);
    res.rgb = (res.rgb * res.a + backCol * spireA * (1.0 - res.a)) / max(outA, 0.0001);
    res.a = outA;
  }

  // Rising glowing ember streaks (dense blazing storm from LV.2 -> LV.3!)
  vec2 spGrid = vec2(px.x / (22.0 - 7.0 * clamp(od, 0.0, 1.0)), (px.y + t * (58.0 + 62.0 * od)) / 26.0);
  vec2 si = floor(spGrid), sf = fract(spGrid) - 0.5;
  float sh = hash21(si + vec2(3.1, 7.7));
  if (sh > (0.85 - 0.14 * clamp(od, 0.0, 1.0))) {
    vec2 dp = sf - (vec2(hash21(si + 1.3), hash21(si + 9.1)) - 0.5) * 0.45;
    dp.x += dp.y * (0.20 - 0.14 * clamp(od, 0.0, 1.0));
    float sd = length(vec2(dp.x * 3.2, dp.y * 0.9));
    float sLife = smoothstep(uHeight * (2.0 + 0.6 * od), 8.0, above) * smoothstep(3.0, 14.0, above) * edgeTaper;
    float sp = (1.0 - smoothstep(0.05, 0.15, sd)) * sLife;
    res.rgb = mix(res.rgb, mix(uCore, vec3(1.0), 0.85), sp);
    res.a = max(res.a, sp * 0.98);
  }

  float outsidePill = smoothstep(-1.5, 1.0, d);
  res.a *= outsidePill * xMask * mFade;
  return res;
}

// =========================================================================
// MODE 1: SLEEK SPECTRAL GHOST-FLAME PERIMETER (CHECKBOX OVERDRIVE)
// =========================================================================
vec4 modeSpectralRing(vec2 px, vec2 sizeCss) {
  vec2 rel = px - uBox.xy;
  float d = sdRR(rel, uBox.zw, uRad);
  float dOut = max(0.0, d);
  float mFade = smoothstep(0.0, 12.0, px.x) * smoothstep(sizeCss.x, sizeCss.x - 12.0, px.x)
              * smoothstep(0.0, 14.0, px.y) * smoothstep(sizeCss.y, sizeCss.y - 10.0, px.y);

  float t = uTime * uSpeed;
  float above = max(0.0, -rel.y - uBox.w);
  float topBias = smoothstep(uBox.w * 0.45, -uBox.w * 0.85, rel.y);

  // Smooth calligraphic sway for ghost-flame crest (zero speckled noise!)
  float swayX = snoise(vec2(rel.x * 0.032, rel.y * 0.025 + t * 1.7)) * (7.0 + above * 0.32);
  vec2 q = vec2(rel.x + swayX, rel.y);

  float crestWave = fbm2(vec2(q.x * 0.052, q.y * 0.030 + t * 2.1));
  float centerTaper = exp(-(rel.x * rel.x) / (uBox.z * uBox.z * 1.35));
  float topReach = uHeight * (0.42 + 0.82 * centerTaper) * (0.55 + 0.75 * crestWave);

  // Crisp glowing aura rim hugging all 4 sides, licking slightly upward on sides, clean bottom!
  float rimWob = fbm2(vec2(q.x * 0.06 + q.y * 0.05, t * 2.3));
  float rimWidth = (3.8 + 3.4 * rimWob) * (0.62 + 0.48 * topBias);

  float onSide = smoothstep(uBox.z - 4.0, uBox.z + 2.0, abs(rel.x)) * smoothstep(uBox.w * 0.55, -uBox.w * 0.4, rel.y);
  float sideLick = fbm2(vec2(sign(rel.x) * 2.5, (rel.y + t * 40.0) * 0.055));
  float sideReach = onSide * (4.5 + 8.5 * sideLick);

  float topZone = smoothstep(uBox.z + 10.0, uBox.z * 0.3, abs(rel.x)) * smoothstep(4.0, -uBox.w * 0.5, rel.y);
  float reach = max(rimWidth, max(sideReach, topReach * topZone));

  float field = (reach - dOut) / max(reach, 1.0);
  // Smooth sharp tip pinch on top ghost tongue
  float tipPinch = fbm2(vec2(q.x * 0.068 + 3.1, q.y * 0.036 + t * 2.6));
  field += (tipPinch - 0.46) * (0.24 + 0.28 * smoothstep(4.0, uHeight, above));

  // Clean detached soul teardrop rising cleanly off the crest
  float wispZone = smoothstep(uHeight * 1.75, uHeight * 0.55, above)
                 * smoothstep(10.0, 22.0, above)
                 * smoothstep(uBox.z + 8.0, 0.0, abs(rel.x));
  float wn = snoise(vec2(q.x * 0.068, (q.y + t * 48.0) * 0.048));
  field = max(field, (wn - 0.68) * 3.8 * wispZone - (1.0 - wispZone) * 2.0);

  float contact = exp(-dOut / 5.5);
  float temp = clamp(field * 0.72 + contact * 0.56 + (crestWave - 0.45) * 0.24, 0.0, 1.0);

  vec4 res = shadeSakuga(field, temp, dOut, uHeight * 1.4);
  res.a *= smoothstep(-1.4, 1.0, d) * mFade;
  return res;
}

// =========================================================================
// MODE 2: VERTICAL KI POWER-CHARGE SHROUD (TEXT INPUT & ACTIVE TAB)
// =========================================================================
vec4 modeKiAura(vec2 px, vec2 sizeCss) {
  vec2 rel = px - uBox.xy;
  float d = sdRR(rel, uBox.zw, uRad);
  float dOut = max(0.0, d);
  float mFade = smoothstep(0.0, 14.0, px.x) * smoothstep(sizeCss.x, sizeCss.x - 14.0, px.x)
              * smoothstep(0.0, 18.0, px.y) * smoothstep(sizeCss.y, sizeCss.y - 10.0, px.y);

  float t = uTime * uSpeed;
  float above = max(0.0, -rel.y - uBox.w);
  float topBias = smoothstep(uBox.w * 0.45, -uBox.w * 0.85, rel.y);

  // Smooth calligraphic upward-sweeping ki curtains (arched naturally, ZERO flat top ceiling!)
  float sway = snoise(vec2(rel.x * 0.022, rel.y * 0.014 + t * 1.8)) * (8.0 + above * 0.24);
  vec2 q = vec2(rel.x + sway, rel.y);

  // Natural hero arch: taller irregular pillars across the width, gracefully tapering toward corners
  float xNorm = clamp(rel.x / max(uBox.z + 8.0, 1.0), -1.0, 1.0);
  float arch = 0.52 + 0.48 * (1.0 - xNorm * xNorm * 0.68);
  float pillars = fbm2(vec2(q.x * 0.036, q.y * 0.013 + t * 2.2));
  float streaks = fbm2(vec2(q.x * 0.062 + 7.1, q.y * 0.016 + t * 2.9));

  float topReach = uHeight * arch * (0.42 + 0.88 * pillars) * (0.65 + 0.55 * streaks) * topBias;
  float rimReach = (3.4 + 3.0 * pillars) * (1.0 - smoothstep(-uBox.w * 0.4, uBox.w + 8.0, rel.y));
  float reach = max(rimReach, topReach);

  // Voronoi crescent cel flame carving (matches Tabs & Command Input!)
  float vorKi = voronoiF1(vec2(q.x * 0.032, (q.y + t * 78.0) * 0.024));
  float field = (reach - dOut) / max(reach, 1.0)
              + ((streaks - 0.48) * 0.26 + ((1.0 - vorKi) - 0.52) * 0.44) * topBias;
  float contact = exp(-dOut / 6.0);
  float temp = clamp(field * 0.54 + contact * 0.62 + (streaks - 0.48) * 0.24, 0.0, 1.0);

  vec4 res = shadeSakuga(field, temp, dOut, uHeight * 1.4);

  // Floating ink-rimmed 4-point anime diamond mana sparks rising off the cel ki shroud!
  vec2 spK = vec2(q.x / 26.0, (-rel.y - t * 48.0) / 28.0);
  vec2 ki = floor(spK), kf = fract(spK) - 0.5;
  if (hash21(ki + vec2(5.1, 8.7)) > 0.78) {
    vec2 dp = kf - (hash22(ki + 2.7) - 0.5) * 0.44;
    float dDia = abs(dp.x) * 2.1 + abs(dp.y) * 1.15;
    float sZone = smoothstep(6.0, 22.0, above) * (1.0 - smoothstep(uHeight * 1.0, uHeight * 1.65, above))
                * (1.0 - smoothstep(uBox.z * 0.82, uBox.z * 1.18, abs(rel.x)));
    if (sZone > 0.02) {
      float diaOut = (1.0 - smoothstep(0.14, 0.19, dDia)) * sZone;
      float diaIn  = (1.0 - smoothstep(0.07, 0.11, dDia)) * sZone;
      vec3 cInkK = mix(uRim * 0.72, uRim * 0.34, uDark);
      vec3 dCol = mix(cInkK, mix(uMid, vec3(1.0), 0.72), diaIn);
      res.rgb = mix(res.rgb, dCol, diaOut);
      res.a = clamp(res.a + diaOut * (1.0 - res.a), 0.0, 1.0);
    }
  }

  res.a *= smoothstep(-1.2, 1.1, d) * mFade;
  return res;
}

// =========================================================================
// MODE 3: REAL-TIME DUAL ENERGY BEAM CLASH (SLIDER)
// =========================================================================
// =========================================================================
// MODE 3: REAL-TIME DUAL ENERGY BEAM CLASH (CONCEPT A \xB7 SLIDER)
// Left = Electric Cyan-Blue beam flowing RIGHTWARD
// Right = Blazing Solar Crimson-Gold beam flowing LEFTWARD
// uLevel: 0.0 (Deadlock) -> 1.0 (Overpowering) -> 2.0 (Beam Break Finish!)
// uParam1: clash X (CSS px), uParam2: push (-1..1), uParam3: surge (0..1.6)
// =========================================================================
vec4 modeBeamClash(vec2 px, vec2 sizeCss) {
  float cx = uParam1;
  float cy = uBox.y;
  float x0 = uBox.x - uBox.z;
  float x1 = uBox.x + uBox.z;
  float push = clamp(uParam2, -1.0, 1.0);
  float surge = clamp(uParam3, 0.0, 1.6);
  float ovp = smoothstep(0.18, 0.95, uLevel); // 0->1 overpowering
  float brk = smoothstep(1.15, 2.00, uLevel); // 0->1 BEAM BREAK FINISH!
  float t = uTime * uSpeed;

  // Generous self-contained feather so beams & explosions NEVER crop on canvas edges
  float mFade = smoothstep(0.0, 44.0, px.x) * smoothstep(sizeCss.x, sizeCss.x - 44.0, px.x)
              * smoothstep(0.0, 38.0, px.y) * smoothstep(sizeCss.y, sizeCss.y - 38.0, px.y);

  float dy = px.y - cy;
  float ady = abs(dy);
  float dx = px.x - cx;

  // Parabolic bow-shock curve bending violently away from the overpowering beam
  float bowOffset = (dy * dy) * (-0.011 * push * (1.0 + 0.5 * ovp) + 0.002 * sin(t * 16.0));
  float seamDx = dx - bowOffset;
  float nearCore = exp(-(seamDx * seamDx) / (1550.0 + 900.0 * ovp));
  float pulse = 1.0 + ovp * 0.07 * sin(t * 18.0) + brk * (0.14 * sin(t * 25.0) + 0.08 * sin(t * 39.0));

  float cyanWin = smoothstep(0.05, 0.45, push);
  float redWin  = smoothstep(-0.05, -0.45, push);

  // When BEAM BREAK hits at right cap (cyanWin) or left cap (redWin), super-beam blasts PAST the rail!
  float blastReachR = 118.0 * brk * cyanWin;
  float blastReachL = 118.0 * brk * redWin;

  // --- LEFT BEAM: Electric Cyan-Blue flowing RIGHTWARD (tapered aerodynamic anime spear tips!) ---
  float tipLx = x0 - 44.0;
  float uTipL = clamp((px.x - tipLx) / 92.0, 0.0, 1.0);
  float pointL = pow(uTipL, 0.72); // smooth pointed spear cone from 0px tip to full beam body!
  float uBlastR = clamp((x1 + blastReachR - px.x) / max(42.0, blastReachR * 0.92), 0.0, 1.0);
  float pointBlastR = mix(1.0, pow(uBlastR, 0.72), brk * cyanWin);
  float endTaperL = pointL * pointBlastR;

  float leftActive = smoothstep(tipLx - 2.0, tipLx + 4.0, px.x)
                   * mix(1.0 - smoothstep(-5.0, 10.0, seamDx), 1.0 - smoothstep(x1 + blastReachR - 4.0, x1 + blastReachR + 4.0, px.x), brk * cyanWin);
  float nL1 = fbm2(vec2(px.x * 0.022 - t * (6.2 + 3.8 * ovp + 2.8 * brk), dy * 0.055));
  float nL2 = fbm2(vec2(px.x * 0.042 - t * (9.5 + 4.5 * brk), dy * 0.088 + (nL1 - 0.5) * 0.85));
  float baseL = (11.5 + 3.5 * surge + 6.8 * ovp * cyanWin + 12.0 * brk * cyanWin + 6.5 * nearCore * (1.0 - brk * 0.5)) * pulse;
  float halfHL = baseL * (0.76 + 0.44 * nL1) * endTaperL;
  halfHL += exp(-pow(max(0.0, -seamDx) / 34.0, 1.5)) * (8.0 + 8.0 * surge + 6.0 * ovp) * nL2 * (1.0 - brk * 0.5) * endTaperL;
  // Crisp contained cap flare where the beam blows out the endcap!
  float capFlareR = exp(-pow((px.x - x1) / 36.0, 2.0)) * exp(-ady / 44.0) * brk * cyanWin * (18.0 + 12.0 * nL2) * pointBlastR;
  halfHL += capFlareR;
  float safeHL = max(halfHL, 0.35);
  float fieldL = (halfHL - ady) / safeHL + (nL2 - 0.48) * (0.22 + 0.10 * ovp) * smoothstep(0.08, 0.45, endTaperL);
  // Keep pointed spear tips razor-clean with crisp outline
  float tipCleanL = smoothstep(0.02, 0.12, endTaperL);
  float maskL = smoothstep(-0.05, 0.05, fieldL) * leftActive * tipCleanL;
  float coreL = smoothstep(0.30, 0.70, fieldL + (1.0 - ady / max(safeHL * 0.58, 0.35)) * 0.48) * leftActive * tipCleanL;
  float hotL  = smoothstep(0.66, 0.90, fieldL + exp(-ady / (4.4 + 3.6 * brk * cyanWin)) * 0.62) * leftActive * tipCleanL;

  vec3 colL = mix(vec3(0.08, 0.34, 0.98), vec3(0.14, 0.88, 1.0), smoothstep(0.16, 0.52, fieldL + nL1 * 0.22));
  // At BEAM BREAK, add incandescent golden-white energy edge inside the cyan energy blast!
  colL = mix(colL, vec3(1.0, 0.86, 0.32), brk * cyanWin * smoothstep(x1 - 22.0, x1 + 48.0, px.x) * (1.0 - coreL) * 0.55);
  colL = mix(colL, vec3(0.78, 0.98, 1.0), coreL);
  colL = mix(colL, vec3(1.0, 1.0, 1.0), hotL);
  colL = mix(colL, vec3(0.05, 0.10, 0.34), maskL * (1.0 - smoothstep(0.03, 0.13, fieldL)) * mix(0.62, 0.34, uDark));
  float haloL = (1.0 - maskL) * exp(-max(0.0, -fieldL) * mix(5.4, 3.2, uDark)) * exp(-ady / 54.0) * leftActive * endTaperL * mix(0.24 + 0.12 * brk, 0.64, uDark);

  // --- RIGHT BEAM: Blazing Solar Crimson-Gold flowing LEFTWARD (tapered aerodynamic anime spear tips!) ---
  float tipRx = x1 + 44.0;
  float uTipR = clamp((tipRx - px.x) / 92.0, 0.0, 1.0);
  float pointR = pow(uTipR, 0.72);
  float uBlastL = clamp((px.x - (x0 - blastReachL)) / max(42.0, blastReachL * 0.92), 0.0, 1.0);
  float pointBlastL = mix(1.0, pow(uBlastL, 0.72), brk * redWin);
  float endTaperR = pointR * pointBlastL;

  float rightActive = (1.0 - smoothstep(tipRx - 4.0, tipRx + 2.0, px.x))
                    * mix(smoothstep(-10.0, 5.0, seamDx), smoothstep(x0 - blastReachL - 4.0, x0 - blastReachL + 4.0, px.x), brk * redWin);
  // Suppress losing beam completely during opponent's BEAM BREAK
  leftActive  *= (1.0 - brk * redWin);
  rightActive *= (1.0 - brk * cyanWin);

  float nR1 = fbm2(vec2(px.x * 0.022 + t * (6.2 + 3.8 * ovp + 2.8 * brk), dy * 0.055 + 7.3));
  float nR2 = fbm2(vec2(px.x * 0.042 + t * (9.5 + 4.5 * brk), dy * 0.088 + (nR1 - 0.5) * 0.85));
  float baseR = (11.5 + 3.5 * surge + 6.8 * ovp * redWin + 12.0 * brk * redWin + 6.5 * nearCore * (1.0 - brk * 0.5)) * pulse;
  float halfHR = baseR * (0.76 + 0.44 * nR1) * endTaperR;
  halfHR += exp(-pow(max(0.0, seamDx) / 34.0, 1.5)) * (8.0 + 8.0 * surge + 6.0 * ovp) * nR2 * (1.0 - brk * 0.5) * endTaperR;
  float capFlareL = exp(-pow((px.x - x0) / 36.0, 2.0)) * exp(-ady / 44.0) * brk * redWin * (18.0 + 12.0 * nR2) * pointBlastL;
  halfHR += capFlareL;
  float safeHR = max(halfHR, 0.35);
  float fieldR = (halfHR - ady) / safeHR + (nR2 - 0.48) * (0.22 + 0.10 * ovp) * smoothstep(0.08, 0.45, endTaperR);
  float tipCleanR = smoothstep(0.02, 0.12, endTaperR);
  float maskR = smoothstep(-0.05, 0.05, fieldR) * rightActive * tipCleanR;
  float coreR = smoothstep(0.30, 0.70, fieldR + (1.0 - ady / max(safeHR * 0.58, 0.35)) * 0.48) * rightActive * tipCleanR;
  float hotR  = smoothstep(0.66, 0.90, fieldR + exp(-ady / (4.4 + 3.6 * brk * redWin)) * 0.62) * rightActive * tipCleanR;

  vec3 colR = mix(vec3(0.92, 0.09, 0.32), vec3(1.0, 0.70, 0.12), smoothstep(0.16, 0.52, fieldR + nR1 * 0.22));
  colR = mix(colR, vec3(1.0, 0.95, 0.58), coreR);
  colR = mix(colR, vec3(1.0, 0.995, 0.96), hotR);
  colR = mix(colR, vec3(0.30, 0.04, 0.12), maskR * (1.0 - smoothstep(0.03, 0.13, fieldR)) * mix(0.62, 0.34, uDark));
  float haloR = (1.0 - maskR) * exp(-max(0.0, -fieldR) * mix(5.4, 3.2, uDark)) * exp(-ady / 54.0) * rightActive * endTaperR * mix(0.24 + 0.12 * brk, 0.64, uDark);

  // --- CLASH CORE REACTOR ORB / SHATTERED CAP EXPLOSION CORE ---
  float orbX = mix(cx, cyanWin > 0.5 ? x1 + 2.0 : x0 - 2.0, brk);
  vec2 cRel = px - vec2(orbX, cy);
  float r = length(cRel);
  float ang = atan(cRel.y, cRel.x);
  float spikes = ridged2(vec2(cos(ang) * 2.2 + t * 2.6, sin(ang) * 2.2 - t * 2.2));
  float clashR = (18.0 + 5.5 * surge + 7.5 * ovp + 18.0 * brk) * (0.78 + 0.46 * spikes) * pulse;
  float coreField = (clashR - r) / max(clashR, 1.0);
  float coreBody = smoothstep(-0.05, 0.05, coreField);
  float coreWhite = smoothstep(0.24, 0.60, coreField);
  float sideMix = smoothstep(-6.0, 6.0, seamDx);
  vec3 clashCyan = vec3(0.18, 0.86, 1.0);
  vec3 clashGold = vec3(1.0, 0.62, 0.14);
  vec3 sphereEdge = mix(mix(clashCyan, clashGold, sideMix), cyanWin > 0.5 ? vec3(1.0, 0.78, 0.22) : vec3(1.0, 0.34, 0.18), brk);
  vec3 sphereCol = mix(sphereEdge, vec3(1.0, 0.995, 0.95), coreWhite);
  sphereCol = mix(sphereCol, mix(vec3(0.07, 0.16, 0.45), vec3(0.36, 0.05, 0.18), sideMix),
                  coreBody * (1.0 - smoothstep(0.04, 0.14, coreField)) * mix(0.44, 0.08, uDark));
  float sphereHalo = (1.0 - coreBody) * exp(-max(0.0, -coreField) * mix(4.8, 2.8, uDark)) * exp(-r / 68.0) * mix(0.32 + 0.16 * brk, 0.74, uDark);

  float aL = clamp(maskL + haloL, 0.0, 1.0);
  vec3 rgbL = (colL * maskL + vec3(0.16, 0.72, 1.0) * haloL) / max(aL, 0.0001);
  float aR = clamp(maskR + haloR, 0.0, 1.0);
  vec3 rgbR = (colR * maskR + vec3(1.0, 0.48, 0.16) * haloR) / max(aR, 0.0001);

  float wL = aL * (1.0 - sideMix * 0.5 * (1.0 - brk));
  float wR = aR * (0.5 + sideMix * 0.5);
  float beamA = clamp(aL + aR * (1.0 - aL * 0.6), 0.0, 1.0);
  vec3 beamRgb = (rgbL * wL + rgbR * wR) / max(wL + wR, 0.0001);

  float aS = clamp(coreBody + sphereHalo, 0.0, 1.0);
  vec3 rgbS = (sphereCol * coreBody + sphereEdge * sphereHalo) / max(aS, 0.0001);

  float outA = clamp(aS + beamA * (1.0 - coreBody), 0.0, 1.0);
  vec3 outRgb = mix(beamRgb, rgbS, clamp(coreBody + sphereHalo * (1.0 - beamA * 0.5), 0.0, 1.0));
  return vec4(outRgb, outA * mFade);
}

// =========================================================================
// MODE 4: CONCEPT B \xB7 SINGULARITY HOLD (SELF-CONTAINED ZERO-CROP VORTEX & FLAME RING)
// uLevel: hold progress 0..1 (0..0.36 Awakening golden-crimson flames -> 0.36..1.0 Gravity Implosion)
// uParam1: blast 0..1 (Domain Detonation starburst & dome)
// =========================================================================
vec4 modeSealVortex(vec2 px, vec2 sizeCss) {
  vec2 rel = px - uBox.xy;
  float r = length(rel);
  float maxR = min(sizeCss.x, sizeCss.y) * 0.45;
  float ringR = uBox.z; // ~66px golden arcane ring radius
  float prog = clamp(uLevel, 0.0, 1.0);
  float blast = clamp(uParam1, 0.0, 1.0);
  float t = uTime * uSpeed;

  // Strict radial safety feather so ZERO glow or flame ever touches the canvas edge
  float env = smoothstep(maxR, maxR * 0.62, r);
  if (env < 0.002) return vec4(0.0);

  vec4 res = vec4(0.0);

  if (prog > 0.005 && blast < 0.85) {
    float chargeVis = smoothstep(0.0, 0.08, prog) * (1.0 - blast);
    float imp = smoothstep(0.32, 0.56, prog); // 0 = Awakening flame ring, 1 = Gravity Implosion
    float pinch = smoothstep(0.88, 1.0, prog);
    float ang = atan(rel.y, rel.x);

    // --- STAGE 1: ELEMENT-SYNCED VORONOI CEL CURLING FLAMES AROUND THE RUNES ---
    float flameFade = (1.0 - imp * 0.72) * chargeVis;
    if (flameFade > 0.01) {
      float swirlDist = r - ringR;
      float curlA = ang - t * 1.35 - max(0.0, swirlDist) * 0.026;
      float lick1 = fbm2(vec2(cos(curlA) * 1.85 + t * 0.65, sin(curlA) * 1.85 - t * 0.72));
      float lick2 = fbm2(vec2(cos(curlA * 2.0 + 2.4) * 2.1 - t * 1.05, sin(curlA * 2.0) * 2.1 + t * 0.85));
      float vorS = voronoiF1(vec2(cos(curlA) * 3.1 + t * 0.9, sin(curlA) * 3.1 - t * 0.9));
      float flameReach = (28.0 + 20.0 * smoothstep(0.0, 0.35, prog)) * (0.44 + 0.96 * lick1 * lick2);
      float outerBand = (flameReach - max(0.0, swirlDist)) / max(flameReach, 1.0);
      float innerCut = smoothstep(ringR - 12.0, ringR - 2.0, r);
      float fField = (outerBand + (lick2 - 0.44) * 0.36 + ((1.0 - vorS) - 0.52) * 0.44) * innerCut - (1.0 - innerCut) * 1.8;
      float fTemp = clamp(fField * 0.56 + exp(-abs(swirlDist) / 10.0) * 0.68, 0.0, 1.0);
      vec4 fRes = shadeSakuga(fField, fTemp, max(0.0, swirlDist), 56.0);
      fRes.a *= flameFade * env;
      res = fRes;
    }

    // --- STAGE 2: SELF-CONTAINED INWARD GRAVITY SINGULARITY VORTEX (Element-Synced!) ---
    if (imp > 0.01) {
      vec2 pillRel = rel / vec2(1.56, 0.84);
      float pr = length(pillRel);
      float swirlAng = atan(pillRel.y, pillRel.x) + log(max(pr, 16.0)) * (2.6 + imp * 1.6) + t * (4.4 + imp * 3.8);
      vec2 sp = vec2(cos(swirlAng), sin(swirlAng)) * (2.2 + (pr / maxR) * 3.0);
      float wisp = fbm2(sp + vec2(t * 1.2, -t * 0.9));
      float reach = mix(ringR * 1.56, ringR * 0.98, pinch);
      float band = smoothstep(ringR * 0.44, ringR * 0.84, pr) * (1.0 - smoothstep(ringR * 0.78, reach, pr));
      float vField = (band * (0.58 + 0.88 * wisp) - 0.32) * 2.5;
      float vBody = smoothstep(-0.06, 0.06, vField);
      float armPhase = sin(swirlAng * 2.0);
      vec3 vCol = mix(uOuter, uMid, smoothstep(-0.25, 0.25, armPhase));
      vCol = mix(uRim * 1.25, vCol, smoothstep(0.18, 0.72, vField));
      vCol = mix(vCol, mix(uCore, vec3(1.0), 0.75), smoothstep(0.68, 0.96, vField) * 0.60 + pinch * 0.45);
      float vHalo = exp(-abs(pr - ringR * 0.86) / (14.0 + 8.0 * imp)) * (0.24 + 0.30 * imp) * mix(0.30, 0.72, uDark);
      float va = clamp((vBody * mix(0.46, 0.62, uDark) + vHalo) * imp * chargeVis * env, 0.0, 0.90);
      vec3 vrgb = mix(uOuter, vCol, clamp(vBody + 0.35, 0.0, 1.0));
      res.rgb = mix(res.rgb, vrgb, va);
      res.a = clamp(res.a + va * (1.0 - res.a * 0.50), 0.0, 1.0);
    }
  }

  // --- STAGE 3: SELF-CONTAINED DOMAIN DETONATION STARBURST & ENERGY DOME (Element-Synced!) ---
  if (blast > 0.001) {
    float ease = 1.0 - pow(1.0 - blast, 3.0);
    float domeR = mix(ringR * 0.72, maxR * 0.86, ease);
    float fade = 1.0 - smoothstep(0.38, 1.0, blast);
    float ang = atan(rel.y, rel.x);
    float edgeNoise = snoise(vec2(cos(ang) * 3.6, sin(ang) * 3.6 + t * 5.0)) * 3.5 * (1.0 - blast * 0.5);
    float rd = r + edgeNoise;

    float shell = exp(-abs(rd - domeR) / (7.0 + 9.0 * (1.0 - blast)));
    float innerGlow = exp(-r / (52.0 * (1.0 - blast * 0.45))) * (1.0 - blast * 0.7);
    vec3 domeCol = mix(uOuter, uMid, smoothstep(0.25, 0.75, shell + innerGlow));
    domeCol = mix(domeCol, mix(uCore, vec3(1.0), 0.85), smoothstep(0.45, 0.88, shell + innerGlow));
    float domeA = clamp((shell * 0.92 + innerGlow * 0.78) * fade * env, 0.0, 1.0);

    res.rgb = mix(res.rgb, domeCol, domeA);
    res.a = clamp(res.a + domeA * (1.0 - res.a * 0.35), 0.0, 1.0);
  }
  return res;
}

// =========================================================================
// MODE 5: RADIAL FINISHING-BLOW KI FLARE BURST (UNLEASH PRIMARY BUTTON)
// =========================================================================
vec4 modeBurstFlare(vec2 px, vec2 sizeCss) {
  vec2 rel = px - uBox.xy;
  float r = length(rel);
  float maxR = min(sizeCss.x, sizeCss.y) * 0.48;
  float k = clamp(uParam1, 0.0, 1.0);
  float t = uTime * uSpeed;

  float env = smoothstep(maxR, maxR * 0.65, r);
  if (env < 0.002 || k <= 0.001 || k >= 0.999) return vec4(0.0);

  float ang = atan(rel.y, rel.x);
  float easeOut = 1.0 - pow(1.0 - k, 3.0);
  float fade = 1.0 - smoothstep(0.48, 1.0, k);

  float petals = ridged2(vec2(cos(ang) * 3.4, sin(ang) * 3.4) + vec2(r * 0.014 - k * 3.2, t * 0.4));
  float sub    = fbm2(vec2(cos(ang) * 5.2 + 4.1, sin(ang) * 5.2) - vec2(k * 3.6));

  float outerR = mix(26.0, maxR * 0.96, easeOut) * (0.64 + 0.62 * petals);
  float innerHole = mix(0.0, maxR * 0.56, smoothstep(0.18, 0.95, k)) * (0.80 + 0.32 * sub);

  float field = min((outerR - r) / max(outerR, 1.0), (r - innerHole) / max(outerR * 0.4, 1.0));
  field += (petals - 0.5) * 0.38;

  float temp = clamp(field * 0.72 + (1.0 - k) * 0.52 + (sub - 0.45) * 0.28, 0.0, 1.0);
  vec4 res = shadeSakuga(field, temp, max(0.0, r - outerR * 0.5), maxR * 0.5);
  res.a *= fade * env;
  return res;
}

// =========================================================================
// MODE 6: UPGRADE 01 \xB7 RISING 3-BAND STEPPED CEL-ERODED KI AURA (CONTROL 01)
// Inspired by IRCSS/Stylized-Sword-Aura & GDQuest/godot-shaders:
// Voronoi-eroded organic rising anime flame tongues with crisp 3-band stepped
// cel shading, bold dark-ink calligraphic outline, and detached diamond sparks.
// =========================================================================
vec4 modeCelKiFlame(vec2 px, vec2 sizeCss) {
  vec2 rel = px - uBox.xy;
  float dPill = sdRR(rel, uBox.zw, uRad);
  float t = uTime * uSpeed;
  float lvl = clamp(uLevel, 0.25, 1.65);

  // Soft canvas margin fade so curling tips never clip cleanly
  float mFade = smoothstep(0.0, 18.0, px.x) * (1.0 - smoothstep(sizeCss.x - 18.0, sizeCss.x, px.x))
              * smoothstep(0.0, 22.0, px.y) * (1.0 - smoothstep(sizeCss.y - 12.0, sizeCss.y, px.y));
  if (mFade < 0.002) return vec4(0.0);

  // Coordinate measured upward from the pill top lip (yUp = 0 at pill center, > hh above pill)
  float yUp = -rel.y;
  float above = max(0.0, yUp - uBox.w * 0.45);
  float flameH = uHeight * (0.72 + 0.46 * lvl);
  float hNorm = above / max(flameH, 1.0);

  // Sculptural multi-fingered S-curve flame sway + curling tips (closer to
  float sway = snoise(vec2(rel.x * 0.017, yUp * 0.015 - t * 2.2)) * (13.0 + above * 0.28)
             + sin(yUp * 0.055 - t * 4.9) * (4.5 + above * 0.10);
  float xTaper = 1.0 + hNorm * 0.68;
  vec2 q = vec2((rel.x + sway) * xTaper, yUp);

  // Hero multi-tongue flame crown: tall curling central spire + twin flanking curling hook tongues!
  float xHalf = uBox.z * (0.96 + 0.08 * lvl);
  float xEnv = 1.0 - pow(abs(q.x) / max(xHalf, 1.0), 1.85);
  float centralArch = exp(-pow(q.x / (xHalf * 0.42), 2.0)) * 0.56;
  float sideTongues = exp(-pow((abs(q.x) - xHalf * 0.58) / (xHalf * 0.22), 2.0)) * 0.40;

  // Dual-scale Voronoi + scrolling FBM cel erosion (carves dramatic concave anime flame bites & curling fingers!)
  float vor1 = voronoiF1(vec2(q.x * 0.026, (yUp - t * 82.0) * 0.020));
  float vor2 = voronoiF1(vec2(q.x * 0.044 + 4.3, (yUp - t * 116.0) * 0.032));
  float fbm  = fbm2(vec2(q.x * 0.030 + 3.1, (yUp - t * 94.0) * 0.023));
  float erode = (1.0 - vor1) * 0.52 + (1.0 - vor2) * 0.24 + fbm * 0.42;

  // Smooth vertical reach profile (ZERO hard box cutoff, ZERO side horizontal smudge!)
  float horizEnv = 1.0 - smoothstep(xHalf * 0.78, xHalf * 1.08, abs(rel.x));
  float maxReach = flameH * clamp(xEnv * 0.58 + centralArch + sideTongues, 0.0, 1.36) * horizEnv;
  float baseField = (maxReach - above) / max(flameH * 0.44, 1.0);
  float erodeMask = smoothstep(0.05, 0.30, hNorm);
  float field = baseField + (erode - 0.55) * (0.58 + 0.56 * erodeMask) * horizEnv;
  // Pull far-side pixels cleanly negative so no horizontal ink smudge ever appears off-shoulder!
  field = mix(-2.2, field, smoothstep(0.02, 0.22, horizEnv));

  // Crisp bottom hug so flame wraps around pill shoulders without spilling below bottom edge
  float belowCut = smoothstep(-uBox.w * 0.25, uBox.w * 0.62, yUp);
  field = mix(-2.2, field, belowCut);

  // Detached curling upper flame wisp tongue floating cleanly above the peak!
  float wispMask = (1.0 - smoothstep(flameH * 0.72, flameH * 1.55, above)) * horizEnv * belowCut;
  if (wispMask > 0.01) {
    float wispY = yUp - (uBox.w + flameH * 0.98);
    float wispX = rel.x + sin(t * 2.8) * 9.0 + sway * 0.55;
    float wispR = length(vec2(wispX * 1.55, wispY * 0.66));
    float wispN = snoise(vec2(wispX * 0.05, (wispY - t * 55.0) * 0.04));
    float wispField = (16.0 * lvl - wispR) / 14.0 + wispN * 0.45;
    field = max(field, mix(-2.2, wispField, wispMask));
  }

  // --- RAZOR-SHARP 4-TIER STEPPED CEL SHADING + DEEP SHADOW CURL + BOLD DARK-INK OUTLINE ---
  float aa = 0.028;
  float outerMask = smoothstep(-aa, aa, field);
  // Crisp anime sumi/deep-indigo ink outline around the outer silhouette!
  float inkWidth = mix(0.115, 0.10, uDark);
  float innerBody = smoothstep(inkWidth - aa, inkWidth + aa, field);

  // Stepped internal temperature (deep shadow outer curl tips -> royal primary -> vivid neon mid -> jagged white mini-flame!)
  float lipHeat = exp(-above / max(flameH * 0.26, 1.0)) * (1.0 - smoothstep(xHalf * 0.10, xHalf * 0.84, abs(rel.x)));
  float coreCurl = fbm2(vec2(q.x * 0.040 + 7.4, (yUp - t * 124.0) * 0.032));
  float temp = clamp(field * 0.36 + lipHeat * 0.78 + (coreCurl - 0.48) * 0.28, 0.0, 1.0);

  float bandPri = smoothstep(0.16, 0.21, temp);
  float bandMid = smoothstep(0.42, 0.47, temp);
  float bandHot = smoothstep(0.76, 0.81, temp);

  vec3 cDeep  = mix(uOuter * 0.58, mix(uRim * 0.90, uOuter * 0.62, 0.55), uDark);
  vec3 cOuter = mix(uOuter * 0.94, uOuter * 1.12, uDark);
  vec3 cMid   = uMid;
  vec3 cHot   = mix(uCore, vec3(1.0, 0.996, 0.99), 0.90);
  vec3 cInk   = mix(uRim * 0.72, uRim * 0.32, uDark);

  vec3 bodyCol = mix(cDeep, cOuter, bandPri);
  bodyCol = mix(bodyCol, cMid, bandMid);
  bodyCol = mix(bodyCol, cHot, bandHot);
  vec3 fillCol = mix(cInk, bodyCol, innerBody);

  // Subtle luminous optical outer aura ONLY behind the dark-ink contour (strictly bounded horizontally!)
  float outside = max(0.0, -field);
  float glowFall = exp(-outside * mix(6.2, 3.4, uDark)) * (1.0 - smoothstep(0.0, flameH * 1.45, above)) * belowCut * horizEnv;
  float glowA = (1.0 - outerMask) * glowFall * mix(0.18, 0.56, uDark);
  vec3 glowCol = mix(uOuter, uMid, 0.55);

  float a = clamp(outerMask + glowA * (1.0 - outerMask), 0.0, 1.0);
  vec3 rgb = (fillCol * outerMask + glowCol * glowA * (1.0 - outerMask)) / max(a, 0.0001);

  // --- DETACHED 4-POINT ANIME DIAMOND MANA SPARKS FLOATING AROUND THE FLAME! ---
  vec2 spGrid = vec2((rel.x + sway * 0.35) / 28.0, (yUp - t * 52.0) / 30.0);
  vec2 si = floor(spGrid), sf = fract(spGrid) - 0.5;
  float sh = hash21(si + vec2(4.7, 9.3));
  if (sh > 0.76) {
    vec2 jitter = (hash22(si + vec2(1.9, 6.1)) - 0.5) * 0.46;
    vec2 dp = sf - jitter;
    float dDia = abs(dp.x) * 2.15 + abs(dp.y) * 1.12;
    float sR = 0.14 + 0.10 * hash21(si + vec2(2.3, 5.1));
    float sZone = smoothstep(8.0, 28.0, above) * (1.0 - smoothstep(flameH * 1.15, flameH * 1.65, above))
                * (1.0 - smoothstep(xHalf * 0.85, xHalf * 1.42, abs(rel.x)));
    if (sZone > 0.02) {
      float diaOut = (1.0 - smoothstep(sR - 0.025, sR + 0.025, dDia)) * sZone;
      float diaIn  = (1.0 - smoothstep(sR * 0.58 - 0.02, sR * 0.58 + 0.02, dDia)) * sZone;
      vec3 diaCol  = mix(cInk, mix(uMid, vec3(1.0), 0.65), diaIn);
      float outA = clamp(a + diaOut * (1.0 - a), 0.0, 1.0);
      rgb = mix(rgb, diaCol, diaOut);
      a = outA;
    }
  }

  // Cleanly mask out the pill interior so the flame emerges seamlessly from behind the Obsidian rim
  float outPill = smoothstep(-2.0, 1.2, dPill);
  a *= outPill * mFade;
  return vec4(rgb, a);
}

// =========================================================================
// MODE 8: UPGRADE 03 \xB7 TAPERED UV-SCROLLED ELEMENTAL BRUSH RIBBONS
// Inspired by AvatarCastingAbilitiesThreeJS & stylized-components:
// Sweeping tilted elliptical calligraphic brushstroke wrapping around Obsidian UI
// pills (02 Slider, 05 Toggle, 06 Tabs) with Arcane Void Swirl (0), Thunder
// Zigzag Lightning Vein (1), or Solar Fire Tongues (2) + sumi ink rim.
// uParam1 = sweep phase/intensity (0..1), uParam2 = style (0=arcane,1=thunder,2=solar),
// uParam3 = depth pass (0=full with pill-front cut, -1=back, +1=front)
// =========================================================================
vec4 modeBrushRibbon(vec2 px, vec2 sizeCss) {
  vec2 rel = px - uBox.xy;
  float dPill = sdRR(rel, uBox.zw, uRad);
  float t = uTime * uSpeed;
  float lvl = clamp(uLevel, 0.0, 1.5);
  float style = uParam2;

  float mFade = smoothstep(0.0, 16.0, px.x) * (1.0 - smoothstep(sizeCss.x - 16.0, sizeCss.x, px.x))
              * smoothstep(0.0, 16.0, px.y) * (1.0 - smoothstep(sizeCss.y - 16.0, sizeCss.y, px.y));
  if (mFade < 0.002 || lvl < 0.01) return vec4(0.0);

  // Tilted 3D elliptical brushstroke orbit wrapping organically around the Obsidian Glass pill
  float tilt = -0.26;
  float ct = cos(tilt), st = sin(tilt);
  vec2 rp = vec2(rel.x * ct - rel.y * st, rel.x * st + rel.y * ct);

  float rx = max(uBox.z + 24.0, 48.0);
  float ry = max(uBox.w + 26.0, 34.0);
  vec2 ep = vec2(rp.x / rx, rp.y / ry);
  float eRad = length(ep);
  float ang = atan(ep.y, ep.x); // -PI..PI

  // Quick reject far from orbital band
  if (eRad < 0.35 || eRad > 1.72) return vec4(0.0);

  // Continuous sweeping arc head rotating smoothly (or surging faster on interaction uParam1!)
  float sweepHead = -t * (1.55 + uParam1 * 2.2);
  // Arc coordinate uArc in [0..1] along the 285-degree calligraphic stroke
  float dAng = mod(ang - sweepHead + 6.2831853, 6.2831853);
  float arcSpan = 4.95; // ~284 deg open calligraphic C-sweep (leaving a dramatic breathing gap!)
  float uArc = dAng / arcSpan;
  float inArc = smoothstep(0.0, 0.05, uArc) * (1.0 - smoothstep(0.95, 1.0, uArc));

  // Tapered calligraphic brush width: needle tail -> sweeping crest -> razor-whip leading tip!
  float taper = pow(sin(clamp(uArc, 0.0, 1.0) * 3.14159265), 0.70) * inArc;

  // Approximate Euclidean distance to ellipse curve (strictly bounded by eRad!)
  vec2 grad = vec2(ep.x / rx, ep.y / ry);
  float distToArc = (eRad - 1.0) / max(length(grad), 1e-4);

  // Organic calligraphic edge modulation per element style!
  float scrollU = uArc * 5.2 - t * 2.6;
  float edgeNoise = fbm2(vec2(scrollU * 1.4, distToArc * 0.05 + 2.3));
  float lick = 0.0;
  if (style > 1.5) {
    // Solar: curling stepped fire tongues licking off outer edge!
    float flameLick = fbm2(vec2(scrollU * 2.2, (distToArc - t * 22.0) * 0.055));
    lick = smoothstep(0.42, 0.85, flameLick) * 9.5 * smoothstep(-2.0, 8.0, distToArc);
  } else if (style > 0.5) {
    // Thunder: sharp angular electric notch spurs!
    float jag = abs(snoise(vec2(scrollU * 3.6, 1.7)));
    lick = smoothstep(0.55, 0.92, jag) * 5.2;
  } else {
    // Arcane Void: silky trailing speed-whip split strands!
    float silk = fbm2(vec2(scrollU * 1.9, distToArc * 0.08));
    lick = (silk - 0.45) * 6.5;
  }

  float halfW = (11.5 * lvl) * taper + lick * taper;
  float ribField = (halfW - abs(distToArc)) / max(halfW + 3.0, 1.0);

  // Secondary delicate trailing whip filament offset cleanly outside the main brush sweep!
  float distWhip = distToArc - (7.5 + 3.5 * sin(scrollU * 2.2));
  float whipW = (2.8 * lvl) * pow(sin(clamp(uArc * 1.08 - 0.04, 0.0, 1.0) * 3.14159265), 0.9) * inArc;
  float whipField = (whipW - abs(distWhip)) / max(whipW + 2.0, 1.0);
  float field = max(ribField, whipField * 0.85);

  float aa = 0.05;
  float outerMask = smoothstep(-aa, aa, field);
  // Bold Japanese calligraphy sumi-ink outline on EVERY ribbon edge (crisp on Paper & Dark!)
  float inkT = mix(0.20, 0.14, uDark);
  float innerBody = smoothstep(inkT - aa, inkT + aa, field);
  vec3 cInk = mix(vec3(0.08, 0.06, 0.12), uRim * 0.45, uDark);

  // Normalized cross-ribbon coordinate vRib in [-1..1]
  float vRib = clamp(distToArc / max(halfW, 1.0), -1.0, 1.0);
  vec3 ribCol = uOuter;

  if (style > 1.5) {
    // SOLAR: vermilion outer -> blazing gold mid -> incandescent core + black sumi inner swirl!
    float fireBand = fbm2(vec2(scrollU * 2.6, vRib * 1.8));
    float midStep = smoothstep(0.35, 0.45, (1.0 - abs(vRib)) * 0.72 + fireBand * 0.45);
    float hotStep = smoothstep(0.72, 0.80, (1.0 - abs(vRib)) * 0.88 + fireBand * 0.25);
    ribCol = mix(uOuter, uMid, midStep);
    ribCol = mix(ribCol, mix(uCore, vec3(1.0), 0.70), hotStep);
    // Crisp dark sumi calligraphic swirl line weaving inside the fire ribbon
    float sumiLine = (1.0 - smoothstep(0.04, 0.14, abs(vRib - 0.34 * sin(scrollU * 2.4)))) * smoothstep(0.25, 0.75, taper);
    ribCol = mix(ribCol, cInk, sumiLine * mix(0.82, 0.55, uDark));
  } else if (style > 0.5) {
    // THUNDER BREATHING: turquoise cyan body + RAZOR-SHARP GOLDEN-WHITE ZIGZAG LIGHTNING VEIN!
    float zig = sin(scrollU * 5.5) * 0.38 + (fract(scrollU * 2.1) - 0.5) * 0.42;
    float dVein = abs(vRib - zig * 0.65);
    float veinMask = 1.0 - smoothstep(0.12, 0.24, dVein);
    float veinCore = 1.0 - smoothstep(0.03, 0.10, dVein);
    float cyanBand = smoothstep(-0.3, 0.45, 0.55 - abs(vRib) + edgeNoise * 0.25);
    ribCol = mix(uOuter, mix(uMid, vec3(0.20, 0.94, 1.0), 0.5), cyanBand);
    ribCol = mix(ribCol, vec3(1.0, 0.84, 0.22), veinMask);
    ribCol = mix(ribCol, vec3(1.0, 1.0, 0.94), veinCore);
  } else {
    // ARCANE VOID: stepped royal violet -> orchid magenta -> razor white silk speed-streaks!
    float streak1 = 1.0 - smoothstep(0.10, 0.22, abs(vRib + 0.16 * sin(scrollU * 2.0)));
    float streak2 = 1.0 - smoothstep(0.05, 0.14, abs(vRib - 0.42));
    float midBand = smoothstep(0.26, 0.36, (1.0 - abs(vRib)) * 0.72 + edgeNoise * 0.34);
    ribCol = mix(uOuter, uMid, midBand);
    ribCol = mix(ribCol, mix(uCore, vec3(1.0), 0.88), max(streak1 * 0.85, streak2 * 0.55));
  }

  vec3 fillCol = mix(cInk, ribCol, innerBody);

  // Subtle luminous glow behind the ribbon on Midnight Dojo
  float outside = max(0.0, -field);
  float haloFall = exp(-outside * mix(7.0, 3.4, uDark)) * inArc;
  float haloA = (1.0 - outerMask) * haloFall * mix(0.14, 0.52, uDark);
  vec3 haloCol = mix(uOuter, uMid, 0.5);

  float a = clamp(outerMask + haloA * (1.0 - outerMask), 0.0, 1.0);
  vec3 rgb = (fillCol * outerMask + haloCol * haloA * (1.0 - outerMask)) / max(a, 0.0001);

  // Floating 4-point diamond sparks / embers orbiting just outside the brush ribbon!
  vec2 spP = vec2(uArc * 10.0 - t * 1.4, (distToArc + 14.0) / 14.0);
  vec2 si = floor(spP), sf = fract(spP) - 0.5;
  if (hash21(si + vec2(3.7, 8.1)) > 0.74 && inArc > 0.2) {
    vec2 dp = sf - (hash22(si + 2.1) - 0.5) * 0.45;
    float dDia = abs(dp.x) * 1.8 + abs(dp.y) * 1.8;
    float sM = (1.0 - smoothstep(0.12, 0.20, dDia)) * inArc;
    vec3 sCol = style > 0.5 ? vec3(1.0, 0.86, 0.28) : mix(uMid, vec3(1.0), 0.75);
    rgb = mix(rgb, sCol, sM);
    a = max(a, sM * 0.95);
  }

  // True 3D wrap illusion: keep pill interior text crisp while front lower sweep hugs outer rim cleanly!
  // (When uParam3 == -1 back half; when +1 front half; when 0 duck behind pill interior!)
  float isFrontHalf = smoothstep(-0.08, 0.14, rp.y);
  if (uParam3 < -0.5) {
    a *= (1.0 - isFrontHalf) * smoothstep(-2.0, 1.5, dPill);
  } else if (uParam3 > 0.5) {
    a *= isFrontHalf;
  } else {
    float insidePill = 1.0 - smoothstep(-1.5, 1.5, dPill);
    float hideBehind = mix(insidePill, insidePill * 0.82, isFrontHalf);
    a *= (1.0 - hideBehind);
  }

  a *= clamp(lvl, 0.0, 1.0) * mFade;
  return vec4(rgb, a);
}

void main() {
  vec2 sizeCss = uRes / uDpr;
  vec2 px = vec2(gl_FragCoord.x, uRes.y - gl_FragCoord.y) / uDpr;

  vec4 c = vec4(0.0);
  if (uMode == 0)      c = modeFlameBar(px, sizeCss);
  else if (uMode == 1) c = modeSpectralRing(px, sizeCss);
  else if (uMode == 2) c = modeKiAura(px, sizeCss);
  else if (uMode == 3) c = modeBeamClash(px, sizeCss);
  else if (uMode == 4) c = modeSealVortex(px, sizeCss);
  else if (uMode == 5) c = modeBurstFlare(px, sizeCss);
  else if (uMode == 6) c = modeCelKiFlame(px, sizeCss);
  else if (uMode == 8) c = modeBrushRibbon(px, sizeCss);

  float alpha = clamp(c.a * uLit, 0.0, 1.0);
  outColor = vec4(c.rgb * alpha, alpha);

  // Selective HDR bloom extraction: incandescent cores & neon inner energy ONLY (never dark ink outlines!)
  float peak = max(c.r, max(c.g, c.b));
  float bMask = smoothstep(0.54, 0.94, peak) * alpha;
  float boost = 0.90 + 0.95 * smoothstep(0.84, 1.0, peak);
  outBloom = vec4(c.rgb * bMask * boost, bMask);
}`,Bo=`#version 300 es
precision highp float;
in vec2 vUv;
uniform sampler2D uTex;
uniform vec2 uTexel;
uniform vec2 uUvMax;
uniform float uOff;
out vec4 fragColor;
vec2 cl(vec2 uv) {
  return clamp(uv, uTexel * 0.5, max(uTexel * 0.5, uUvMax - uTexel * 0.5));
}
void main() {
  vec2 uv = vUv * uUvMax;
  vec2 d = uTexel * uOff;
  vec4 c = texture(uTex, cl(uv)) * 0.25;
  c += texture(uTex, cl(uv + vec2( d.x,  d.y))) * 0.1875;
  c += texture(uTex, cl(uv + vec2(-d.x,  d.y))) * 0.1875;
  c += texture(uTex, cl(uv + vec2( d.x, -d.y))) * 0.1875;
  c += texture(uTex, cl(uv + vec2(-d.x, -d.y))) * 0.1875;
  fragColor = c;
}`,Io=`#version 300 es
precision highp float;
in vec2 vUv;
uniform sampler2D uScene;
uniform sampler2D uB1;
uniform sampler2D uB2;
uniform vec2 uScMax;
uniform vec2 uB1Max;
uniform vec2 uB2Max;
uniform vec2 uScTexel;
uniform vec2 uB1Texel;
uniform vec2 uB2Texel;
uniform float uDark;
out vec4 fragColor;

vec3 aces(vec3 x) {
  const float a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;
  return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
}

void main() {
  vec2 uvSc = clamp(vUv * uScMax, uScTexel * 0.5, max(uScTexel * 0.5, uScMax - uScTexel * 0.5));
  vec2 uvB1 = clamp(vUv * uB1Max, uB1Texel * 0.5, max(uB1Texel * 0.5, uB1Max - uB1Texel * 0.5));
  vec2 uvB2 = clamp(vUv * uB2Max, uB2Texel * 0.5, max(uB2Texel * 0.5, uB2Max - uB2Texel * 0.5));

  vec4 sc = texture(uScene, uvSc);
  vec3 b1 = texture(uB1, uvB1).rgb;
  vec3 b2 = texture(uB2, uvB2).rgb;
  vec3 bloom = b1 * 0.44 + b2 * 0.62;

  if (uDark > 0.5) {
    // Theatrical selective Dual-Kawase HDR bloom + ACES tone-mapping while preserving razor-sharp dark-ink strokes!
    vec3 straight = sc.a > 0.002 ? (sc.rgb / sc.a) : vec3(0.0);
    float darkInk = (1.0 - smoothstep(0.08, 0.24, max(straight.r, max(straight.g, straight.b)))) * sc.a;
    vec3 bloomAdd = bloom * 0.72 * (1.0 - darkInk * 0.85);
    vec3 hdrPremul = sc.rgb + bloomAdd;
    float bLum = max(bloomAdd.r, max(bloomAdd.g, bloomAdd.b));
    float outA = clamp(max(sc.a, bLum * 0.86), 0.0, 1.0);
    vec3 unpremul = outA > 0.002 ? (hdrPremul / outA) : vec3(0.0);
    vec3 mapped = mix(aces(unpremul * 1.12), straight, darkInk);
    fragColor = vec4(mapped * outA, outA);
  } else {
    // Warm Paper: ultra-crisp cel art + subtle incandescent core gleam (zero muddy bloom halo!)
    vec3 gleam = bloom * 0.20 * sc.a;
    vec3 rgb = clamp(sc.rgb + gleam, 0.0, sc.a);
    fragColor = vec4(rgb, sc.a);
  }
}`,Ft=ge=>[parseInt(ge.slice(1,3),16)/255,parseInt(ge.slice(3,5),16)/255,parseInt(ge.slice(5,7),16)/255],Fo={solar:{outer:"#e8194a",mid:"#ff9e18",core:"#fff5b8",rim:"#2a0610"},overdrive:{outer:"#ff2442",mid:"#ffb420",core:"#fff5a8",rim:"#2e0812"},spectral:{outer:"#7b4dff",mid:"#14e09e",core:"#e6fff6",rim:"#160d34"},volt:{outer:"#0ea5e9",mid:"#28f2ff",core:"#fffad0",rim:"#07182c"},arcane:{outer:"#6e24f4",mid:"#e84aff",core:"#fff2ff",rim:"#16072c"},gale:{outer:"#0fa880",mid:"#48f2b8",core:"#ecfff8",rim:"#092a22"},plasma:{outer:"#7e3aff",mid:"#1ad8ff",core:"#ecfeff",rim:"#140b34"},parryGold:{outer:"#14bfff",mid:"#ffcb30",core:"#fffbe0",rim:"#140e28"}},zo={flameBar:0,spectralRing:1,kiAura:2,beamClash:3,sealVortex:4,burstFlare:5,celKiFlame:6,brushRibbon:8},jt=class{constructor(){if(this.cv=document.createElement("canvas"),this.gl=this.cv.getContext("webgl2",{alpha:!0,premultipliedAlpha:!0,antialias:!1,depth:!1,stencil:!1,powerPreference:"high-performance"}),!this.gl)return;let e=this.gl;this.halfFloat=!!e.getExtension("EXT_color_buffer_float"),this.internalFmt=this.halfFloat?e.RGBA16F:e.RGBA8,this.texType=this.halfFloat?e.HALF_FLOAT:e.UNSIGNED_BYTE;let s=(i,k)=>{let u=e.createShader(i);if(e.shaderSource(u,k),e.compileShader(u),!e.getShaderParameter(u,e.COMPILE_STATUS))throw new Error("AuraGL shader error: "+e.getShaderInfoLog(u));return u},t=(i,k)=>{let u=e.createProgram();if(e.attachShader(u,s(e.VERTEX_SHADER,i)),e.attachShader(u,s(e.FRAGMENT_SHADER,k)),e.linkProgram(u),!e.getProgramParameter(u,e.LINK_STATUS))throw new Error("AuraGL link error: "+e.getProgramInfoLog(u));return u};this.pr=t(Yt,Do),this.prKawase=t(Yt,Bo),this.prComp=t(Yt,Io);let r=e.createBuffer();e.bindBuffer(e.ARRAY_BUFFER,r),e.bufferData(e.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),e.STATIC_DRAW),e.enableVertexAttribArray(0),e.vertexAttribPointer(0,2,e.FLOAT,!1,0,0);let p=(i,k)=>{let u={};for(let f of k)u[f]=e.getUniformLocation(i,f);return u};this.u=p(this.pr,["uRes","uTime","uDpr","uDark","uMode","uBox","uRad","uLit","uLevel","uHeight","uSpeed","uParam1","uParam2","uParam3","uOuter","uMid","uCore","uRim"]),this.uKawase=p(this.prKawase,["uTex","uTexel","uUvMax","uOff"]),this.uComp=p(this.prComp,["uScene","uB1","uB2","uScMax","uB1Max","uB2Max","uScTexel","uB1Texel","uB2Texel","uDark"]),this.w=0,this.h=0,this.targets=null}_makeTex(e,s){let t=this.gl,r=t.createTexture();return t.bindTexture(t.TEXTURE_2D,r),t.texImage2D(t.TEXTURE_2D,0,this.internalFmt,e,s,0,t.RGBA,this.texType,null),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_MIN_FILTER,t.LINEAR),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_MAG_FILTER,t.LINEAR),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_WRAP_S,t.CLAMP_TO_EDGE),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_WRAP_T,t.CLAMP_TO_EDGE),r}_makeFbo(e){let s=this.gl,t=s.createFramebuffer();s.bindFramebuffer(s.FRAMEBUFFER,t);let r=[];return e.forEach((p,i)=>{s.framebufferTexture2D(s.FRAMEBUFFER,s.COLOR_ATTACHMENT0+i,s.TEXTURE_2D,p,0),r.push(s.COLOR_ATTACHMENT0+i)}),s.drawBuffers(r),s.bindFramebuffer(s.FRAMEBUFFER,null),t}_ensureTargets(e,s){if(this.w>=e&&this.h>=s&&this.targets)return;let t=this.gl;if(this.targets)for(let l of Object.keys(this.targets)){let v=this.targets[l];v.fbo&&t.deleteFramebuffer(v.fbo),v.tex&&t.deleteTexture(v.tex),v.tex2&&t.deleteTexture(v.tex2)}this.w=Math.max(this.w,e),this.h=Math.max(this.h,s),this.cv.width=this.w,this.cv.height=this.h;let r=this._makeTex(this.w,this.h),p=this._makeTex(this.w,this.h),i=Math.max(4,this.w>>1),k=Math.max(4,this.h>>1),u=Math.max(4,this.w>>2),f=Math.max(4,this.h>>2),me=this._makeTex(i,k),ie=this._makeTex(u,f);this.targets={scene:{fbo:this._makeFbo([r,p]),tex:r,tex2:p,w:this.w,h:this.h},b1:{fbo:this._makeFbo([me]),tex:me,w:i,h:k},b2:{fbo:this._makeFbo([ie]),tex:ie,w:u,h:f}}}renderTo(e,s,t,r,p){let i=this.gl;if(!i)return;this._ensureTargets(s,t);let k=this.targets,u=Math.max(2,s>>1),f=Math.max(2,t>>1),me=Math.max(2,s>>2),ie=Math.max(2,t>>2);i.disable(i.BLEND),i.enable(i.SCISSOR_TEST),i.bindFramebuffer(i.FRAMEBUFFER,k.scene.fbo),i.viewport(0,0,s,t),i.scissor(0,0,s,t),i.clearColor(0,0,0,0),i.clear(i.COLOR_BUFFER_BIT),i.useProgram(this.pr);let l=this.u;i.uniform2f(l.uRes,s,t),i.uniform1f(l.uTime,p.time),i.uniform1f(l.uDpr,r),i.uniform1f(l.uDark,p.dark?1:0),i.uniform1i(l.uMode,p.mode),i.uniform4f(l.uBox,p.box.cx,p.box.cy,p.box.hw,p.box.hh),i.uniform1f(l.uRad,p.box.r??12),i.uniform1f(l.uLit,p.lit),i.uniform1f(l.uLevel,p.level),i.uniform1f(l.uHeight,p.height),i.uniform1f(l.uSpeed,p.speed),i.uniform1f(l.uParam1,p.p1??0),i.uniform1f(l.uParam2,p.p2??0),i.uniform1f(l.uParam3,p.p3??0),i.uniform3fv(l.uOuter,p.pal.outer),i.uniform3fv(l.uMid,p.pal.mid),i.uniform3fv(l.uCore,p.pal.core),i.uniform3fv(l.uRim,p.pal.rim),i.drawArrays(i.TRIANGLES,0,3),i.bindFramebuffer(i.FRAMEBUFFER,k.b1.fbo),i.viewport(0,0,u,f),i.scissor(0,0,u,f),i.useProgram(this.prKawase),i.activeTexture(i.TEXTURE0),i.bindTexture(i.TEXTURE_2D,k.scene.tex2),i.uniform1i(this.uKawase.uTex,0),i.uniform2f(this.uKawase.uTexel,1/k.scene.w,1/k.scene.h),i.uniform2f(this.uKawase.uUvMax,s/k.scene.w,t/k.scene.h),i.uniform1f(this.uKawase.uOff,1.35),i.drawArrays(i.TRIANGLES,0,3),i.bindFramebuffer(i.FRAMEBUFFER,k.b2.fbo),i.viewport(0,0,me,ie),i.scissor(0,0,me,ie),i.activeTexture(i.TEXTURE0),i.bindTexture(i.TEXTURE_2D,k.b1.tex),i.uniform2f(this.uKawase.uTexel,1/k.b1.w,1/k.b1.h),i.uniform2f(this.uKawase.uUvMax,u/k.b1.w,f/k.b1.h),i.uniform1f(this.uKawase.uOff,1.95),i.drawArrays(i.TRIANGLES,0,3),i.bindFramebuffer(i.FRAMEBUFFER,null),i.viewport(0,0,s,t),i.scissor(0,0,s,t),i.clearColor(0,0,0,0),i.clear(i.COLOR_BUFFER_BIT),i.useProgram(this.prComp),i.activeTexture(i.TEXTURE0),i.bindTexture(i.TEXTURE_2D,k.scene.tex),i.uniform1i(this.uComp.uScene,0),i.activeTexture(i.TEXTURE1),i.bindTexture(i.TEXTURE_2D,k.b1.tex),i.uniform1i(this.uComp.uB1,1),i.activeTexture(i.TEXTURE2),i.bindTexture(i.TEXTURE_2D,k.b2.tex),i.uniform1i(this.uComp.uB2,2),i.uniform2f(this.uComp.uScMax,s/k.scene.w,t/k.scene.h),i.uniform2f(this.uComp.uB1Max,u/k.b1.w,f/k.b1.h),i.uniform2f(this.uComp.uB2Max,me/k.b2.w,ie/k.b2.h),i.uniform2f(this.uComp.uScTexel,1/k.scene.w,1/k.scene.h),i.uniform2f(this.uComp.uB1Texel,1/k.b1.w,1/k.b1.h),i.uniform2f(this.uComp.uB2Texel,1/k.b2.w,1/k.b2.h),i.uniform1f(this.uComp.uDark,p.dark?1:0),i.drawArrays(i.TRIANGLES,0,3),i.disable(i.SCISSOR_TEST),e.clearRect(0,0,s,t),e.drawImage(this.cv,0,this.h-t,s,t,0,0,s,t)}},Oo=null,_o=()=>Oo||=new jt,zt=class{constructor(e,{mode:s="flameBar",palette:t="solar",height:r=34,speed:p=1.15,z:i=1,quality:k=1}={}){this.cv=document.createElement("canvas"),Object.assign(this.cv.style,{position:"absolute",pointerEvents:"none",zIndex:String(i),opacity:"0"}),e.appendChild(this.cv),this.ctx=this.cv.getContext("2d"),this.mode=typeof s=="number"?s:zo[s],this.height=r,this.speed=p,this.quality=k,this.setPalette(t),this.x=0,this.y=0,this.w=0,this.h=0,this.box=null,this.lit=0,this.target=0,this.level=1,this.p1=0,this.p2=0,this.p3=0,this.visible=!0,this.dirty=!1,this.t0=performance.now(),this.stepped=!1,this.dark=!1,typeof IntersectionObserver<"u"&&new IntersectionObserver(u=>{this.visible=u[0]?.isIntersecting??!0},{rootMargin:"80px"}).observe(this.cv)}setPalette(e){let s=typeof e=="string"?Fo[e]:e;this.pal={outer:Ft(s.outer),mid:Ft(s.mid),core:Ft(s.core),rim:Ft(s.rim)}}place(e,s,t,r,p){this.x=e,this.y=s,this.w=t,this.h=r,this.box=p,Object.assign(this.cv.style,{left:e+"px",top:s+"px",width:t+"px",height:r+"px"})}set on(e){this.target=e?1:0}snap(e){this.lit=this.target=e}render(e,s){if(!this.box||this.w<2||this.h<2)return;let t=Math.min(1,s*10.5);if(this.lit+=(this.target-this.lit)*t,this.lit<.008&&this.target===0){this.lit=0,this.dirty&&(this.cv.style.opacity="0",this.ctx.clearRect(0,0,this.cv.width,this.cv.height),this.dirty=!1);return}if(!this.visible)return;this.cv.style.opacity="1",this.dirty=!0;let r=_o(),p=Math.min(2,(window.devicePixelRatio||1)*this.quality),i=Math.max(2,Math.round(this.w*p)),k=Math.max(2,Math.round(this.h*p));(this.cv.width!==i||this.cv.height!==k)&&(this.cv.width=i,this.cv.height=k);let u=(e-this.t0)/1e3;this.stepped&&(u=Math.floor(u*12)/12),r.renderTo(this.ctx,i,k,p,{time:u,dark:this.dark,mode:this.mode,box:this.box,lit:Math.min(1,this.lit),level:this.level,height:this.height,speed:this.speed,p1:this.p1,p2:this.p2,p3:this.p3,pal:this.pal})}},mo=new Set,Kt=performance.now(),uo=!1;function xo(ge){let e=Math.min(.05,Math.max(.001,(ge-Kt)/1e3));Kt=ge;for(let s of mo)s.render(ge,e);requestAnimationFrame(xo)}function bo(ge){return mo.add(ge),uo||(uo=!0,Kt=performance.now(),requestAnimationFrame(xo)),ge}var ft=(ge,e)=>ge+Math.random()*(e-ge),Mt=(ge,e,s)=>Math.max(e,Math.min(s,ge));function It(ge,e,s,t,r,p=0){ge.save(),ge.translate(e,s),ge.rotate(p),ge.beginPath(),ge.moveTo(0,-t),ge.quadraticCurveTo(0,0,r,0),ge.quadraticCurveTo(0,0,0,t),ge.quadraticCurveTo(0,0,-r,0),ge.quadraticCurveTo(0,0,0,-t),ge.closePath(),ge.restore()}function go(ge,e,s,t,r=.24,p=5){let i=Math.hypot(s-ge,t-e)||1,k=[],u=0;function f(ie,l,v,Y,_,pe,le,G){if(pe<=0){le.push([v,Y]);return}let R=v-ie,we=Y-l,c=Math.hypot(R,we)||1,n=-we/c,D=R/c,A=(Math.random()-.5)*_,C=.42+Math.random()*.16,g=ie+R*C+n*A,O=l+we*C+D*A;if(f(ie,l,g,O,_*.54,pe-1,le,G),G<2&&pe>=2&&u<p&&Math.random()<(G===0?.34:.22)){u++;let $=Math.atan2(Y-l,v-ie)+(Math.random()<.5?-1:1)*ft(.32,.88),X=c*ft(.55,1.05)*(G===0?.85:.65),Ce=g+Math.cos($)*X,ce=O+Math.sin($)*X,Ve=[[g,O]];f(g,O,Ce,ce,_*.58,Math.max(2,pe-1),Ve,G+1),k.push({pts:Ve,level:G+1})}f(g,O,v,Y,_*.54,pe-1,le,G)}let me=[[ge,e]];return f(ge,e,s,t,i*r*1.15,5,me,0),[{pts:me,level:0},...k]}var yo=new Set,vo=!1;function wo(ge){for(let e of yo)e.frame(ge);requestAnimationFrame(wo)}var Ot=class{constructor(e,{z:s=6,bleed:t=0}={}){this.host=e,this.bleed=t,this.cv=document.createElement("canvas"),Object.assign(this.cv.style,{position:"absolute",left:-t+"px",top:-t+"px",pointerEvents:"none",zIndex:String(s)}),e.appendChild(this.cv),this.ctx=this.cv.getContext("2d"),this.items=[],this.persistent=[],this.stepped=!1,this.dark=!1,this.dirty=!1,this.visible=!0,typeof IntersectionObserver<"u"&&new IntersectionObserver(r=>{this.visible=r[0]?.isIntersecting??!0},{rootMargin:"120px"}).observe(this.cv),yo.add(this),vo||(vo=!0,requestAnimationFrame(wo))}size(){let e=this.host.clientWidth+this.bleed*2,s=this.host.clientHeight+this.bleed*2,t=Math.min(2,window.devicePixelRatio||1),r=Math.max(2,Math.round(e*t)),p=Math.max(2,Math.round(s*t));(this.cv.width!==r||this.cv.height!==p)&&(this.cv.width=r,this.cv.height=p,this.cv.style.width=e+"px",this.cv.style.height=s+"px"),this.ctx.setTransform(t,0,0,t,this.bleed*t,this.bleed*t)}add(e){return e.t0=performance.now()+(e.delay||0),this.items.push(e),e}addPersistent(e){return this.persistent.push(e),()=>{let s=this.persistent.indexOf(e);s>=0&&this.persistent.splice(s,1)}}clear(){this.items.length=0,this.dirty=!0}frame(e){if(!(this.items.length>0||this.persistent.length>0)){this.dirty&&(this.size(),this.ctx.clearRect(-this.bleed,-this.bleed,this.host.clientWidth+this.bleed*2,this.host.clientHeight+this.bleed*2),this.dirty=!1);return}if(!this.visible&&this.items.length===0)return;this.size(),this.dirty=!0;let t=this.ctx;t.clearRect(-this.bleed,-this.bleed,this.host.clientWidth+this.bleed*2,this.host.clientHeight+this.bleed*2);let r=this.stepped?Math.floor(e/83.33)*83.33:e;for(let p of this.persistent)p(t,r,this.dark);this.items=this.items.filter(p=>{let i=(r-p.t0)/p.dur;return i>=1?(p.onDone&&!p._done&&(p._done=!0,p.onDone()),!1):(i>=0&&(t.save(),p.draw(t,Mt(i,0,1),r,this.dark),t.restore()),!0)})}bolt(e,s,t,r,{dur:p=270,width:i=2.6,jag:k=.22,coreColor:u="#ffffff",midColor:f="#66e4ff",outerColor:me="#2542e8",outerColorDark:ie="#3a86ff",anchorFlare:l=!0,taper:v="both",delay:Y=0}={}){let _=go(e,s,t,r,k,5),pe=0,le=G=>G<.14?1:G<.25?.28:G<.4?.96:G<.56?.42:G<.66?.78:Math.max(0,(1-(G-.66)/.34)*.72);return this.add({dur:p,delay:Y,draw(G,R,we,c){we-pe>72&&R>.22&&R<.72&&Math.random()<.65&&(_=go(e,s,t,r,k*1.08,4),pe=we);let n=le(R);if(n<=.01)return;G.lineCap="round",G.lineJoin="round";let D=(A,C,g,O="source-over")=>{G.save(),G.globalCompositeOperation=O,G.strokeStyle=A;for(let{pts:B,level:$}of _){let X=B.length-1,Ce=$===0?1:$===1?.52:.3;for(let ce=0;ce<X;ce++){let Ve=(ce+.5)/X,Ae=1;$>0||v==="tip"?Ae=Math.max(.18,1-Ve*.85):v==="both"&&(Ae=.58+.52*Math.sin(Ve*Math.PI));let ae=Math.max(.45,i*Ce*Ae*C);G.globalAlpha=Mt(n*g*($===0?1:.82),0,1),G.lineWidth=ae,G.beginPath(),G.moveTo(B[ce][0],B[ce][1]),G.lineTo(B[ce+1][0],B[ce+1][1]),G.stroke()}}G.restore()};if(c?(D(ie,4.6,.17,"lighter"),D(f,2,.56,"lighter"),D(u,.72,1,"lighter")):(D(me,3.6,.11,"source-over"),D(me,1.65,.72,"source-over"),D(f,1.05,.94,"source-over"),D(u,.48,1,"source-over")),l&&R<.65){let A=(1-R/.65)*n,C=[[e,s],[t,r]];for(let[g,O]of C)G.save(),G.globalCompositeOperation=c?"lighter":"source-over",G.globalAlpha=A*.65,G.fillStyle=c?f:me,It(G,g,O,9*A+3,2.2*A+.8,.2),G.fill(),G.globalAlpha=A,G.fillStyle="#ffffff",It(G,g,O,5.5*A+2,1.3*A+.5,.2),G.fill(),G.restore()}}})}slash(e,s,t,r,{dur:p=280,bend:i=-28,width:k=16,color:u="#e8194a",midColor:f="#ffbe2e",coreColor:me="#ffffff",inkColor:ie="#2a0918",delay:l=0}={}){let v=(e+t)/2,Y=(s+r)/2,_=t-e,pe=r-s,le=Math.hypot(_,pe)||1,G=-pe/le,R=_/le,we=v+G*i,c=Y+R*i,n=C=>{let g=1-C;return[g*g*e+2*g*C*we+C*C*t,g*g*s+2*g*C*c+C*C*r]},D=C=>{let g=2*(1-C)*(we-e)+2*C*(t-we),O=2*(1-C)*(c-s)+2*C*(r-c),B=Math.hypot(g,O)||1;return[-O/B,g/B]},A=(C,g,O,B,$)=>{let Ce=[],ce=[];for(let Ve=0;Ve<=18;Ve++){let Ae=Ve/18,ae=g+(O-g)*Ae,[ot,q]=n(ae),[j,S]=D(ae),F=Math.pow(Math.sin(Ae*Math.PI),.72)*(.65+.55*Ae),J=B*F*.5;Ce.push([ot+j*J,q+S*J]),ce.push([ot-j*J,q-S*J])}C.beginPath(),C.moveTo(Ce[0][0],Ce[0][1]);for(let Ve=1;Ve<Ce.length;Ve++)C.lineTo(Ce[Ve][0],Ce[Ve][1]);for(let Ve=ce.length-1;Ve>=0;Ve--)C.lineTo(ce[Ve][0],ce[Ve][1]);C.closePath(),C.fillStyle=$,C.fill()};return this.add({dur:p,delay:l,draw(C,g,O,B){let $=Mt(Math.pow(g*1.45,.55),0,1),X=Mt((g-.16)/.84,0,1),Ce=g<.6?1:1-(g-.6)/.4;if($-X<.02)return;let ce=k*(1-g*.45);C.save(),B?(C.globalCompositeOperation="lighter",C.globalAlpha=Ce*.35,A(C,X,$,ce*2.1,u)):(C.globalAlpha=Ce*.25,A(C,X,$,ce*1.75,u),C.globalAlpha=Ce*.75,A(C,X,$,ce*1.15,ie)),C.globalAlpha=Ce*.96,A(C,X,$,ce,u),C.globalAlpha=Ce,A(C,X,$,ce*.62,f),A(C,X,$,ce*.32,me),C.restore()}})}hexShatter(e,s,t=34,{dur:r=580,delay:p=0}={}){let i=[];for(let f=0;f<14;f++){let me=f/14*Math.PI*2+ft(-.1,.1),ie=me+ft(.28,.56),l=ft(.15,.48)*t,v=ft(.75,1.12)*t,Y=(me+ie)/2,_=(l+v)*.5,pe=Math.cos(Y)*_,le=Math.sin(Y)*_,G=[[Math.cos(me)*l-pe,Math.sin(me)*l-le],[Math.cos(me)*v-pe,Math.sin(me)*v-le],[Math.cos(ie)*v-pe,Math.sin(ie)*v-le],[Math.cos(ie)*l-pe,Math.sin(ie)*l-le]];i.push({px0:pe,py0:le,poly:G,vx:Math.cos(Y)*ft(110,235),vy:Math.sin(Y)*ft(110,235)-ft(20,65),rotSpd:ft(-11,11),flipSpd:ft(5,13),tint:f%3===0?"#a8f8ff":f%3===1?"#3ee0ff":"#c4a8ff"})}let u=[...Array(7)].map((f,me)=>{let ie=me/7*Math.PI*2+ft(-.2,.2),l=[[0,0]],v=0;for(let Y=1;Y<=3;Y++){v=Y/3*t;let _=ie+ft(-.22,.22);l.push([Math.cos(_)*v,Math.sin(_)*v])}return l});return this.add({dur:r,delay:p,draw(f,me,ie,l){if(me<.24){let le=me/.24;f.save(),f.translate(e,s),f.beginPath();for(let G=0;G<6;G++){let R=G/6*Math.PI*2-Math.PI/6,we=Math.cos(R)*t*(.94+.1*le),c=Math.sin(R)*t*(.94+.1*le);G===0?f.moveTo(we,c):f.lineTo(we,c)}f.closePath(),f.fillStyle=l?"rgba(56, 224, 255, 0.24)":"rgba(32, 190, 240, 0.22)",f.fill(),f.strokeStyle=l?"#7ef4ff":"#1680c8",f.lineWidth=2.6,f.stroke(),f.strokeStyle="#ffffff",f.lineWidth=2.2;for(let G of u){f.beginPath(),f.moveTo(G[0][0],G[0][1]);for(let R=1;R<G.length;R++)f.lineTo(G[R][0]*(.4+.65*le),G[R][1]*(.4+.65*le));f.stroke()}f.restore();return}let v=(me-.24)/.76,Y=v*(r*.76)/1e3,_=v<.55?1:1-(v-.55)/.45,pe=(1-Math.exp(-Y*3.8))/3.8;for(let le of i){let G=e+le.px0+le.vx*pe,R=s+le.py0+le.vy*pe+220*Y*Y,we=le.rotSpd*Y,c=.28+.72*Math.abs(Math.cos(le.flipSpd*Y));f.save(),f.translate(G,R),f.rotate(we),f.scale(1,c),f.globalAlpha=_*.92,f.beginPath(),f.moveTo(le.poly[0][0],le.poly[0][1]);for(let n=1;n<le.poly.length;n++)f.lineTo(le.poly[n][0],le.poly[n][1]);f.closePath(),f.fillStyle=le.tint,f.fill(),f.strokeStyle=l?"#ffffff":"#1b3b72",f.lineWidth=1.4,f.stroke(),f.restore()}}})}impactFrame(e,s,{rMax:t=136,spikes:r=28,dur:p=480,colors:i=["#24f0ff","#a84dff","#ffca2c","#ffffff"],delay:k=0}={}){let u=[...Array(r)].map((l,v)=>({a:v/r*Math.PI*2+ft(-.08,.08),len:ft(.56,1.06),w:ft(.028,.074),col:i[v%i.length]})),f=[...Array(56)].map((l,v)=>({a:v/56*Math.PI*2+ft(-.025,.025),inR:ft(.32,.62),w:ft(.01,.036)})),me=[...Array(4)].map((l,v)=>{let Y=v*(Math.PI*.5)+ft(-.35,.35),_=[];for(let pe=0;pe<=6;pe++){let le=pe/6,G=Y+(pe>0&&pe<6?ft(-.22,.22):0);_.push({a:G,r:le*.96})}return _}),ie=[...Array(14)].map(()=>({a:ft(0,Math.PI*2),dist0:ft(.28,.62),dist1:ft(.88,1.28),sz:ft(2.2,5.2),col:i[Math.floor(ft(0,i.length))]}));return this.add({dur:p,delay:k,draw(l,v,Y,_){let pe=i[0]||"#24f0ff",le=i[1]||"#a84dff",G=i[2]||"#ffca2c";if(v<.24){let A=v<.12,C=.84+.2*(v/.24),g=t*C;l.save(),l.translate(e,s),l.beginPath(),l.arc(0,0,g,0,Math.PI*2),l.clip(),l.fillStyle=A?"#ffffff":"#0b0a14",l.fillRect(-g,-g,g*2,g*2),l.fillStyle=A?"#090812":"#ffffff";for(let O of f){let B=g*O.inR;l.beginPath(),l.moveTo(Math.cos(O.a-O.w)*(g*1.05),Math.sin(O.a-O.w)*(g*1.05)),l.lineTo(Math.cos(O.a)*B,Math.sin(O.a)*B),l.lineTo(Math.cos(O.a+O.w)*(g*1.05),Math.sin(O.a+O.w)*(g*1.05)),l.closePath(),l.fill()}l.beginPath();for(let O=0;O<r;O++){let B=u[O],$=g*B.len*.88,X=g*(O%2===0?.24:.34),Ce=B.a+Math.PI/r,ce=Math.cos(B.a)*$,Ve=Math.sin(B.a)*$,Ae=Math.cos(Ce)*X,ae=Math.sin(Ce)*X;O===0?l.moveTo(ce,Ve):l.lineTo(ce,Ve),l.lineTo(Ae,ae)}l.closePath(),l.fillStyle=A?"#090812":"#ffffff",l.fill(),l.beginPath(),l.arc(0,0,g*(A?.28:.22),0,Math.PI*2),l.fillStyle=A?"#ffffff":"#090812",l.fill(),l.save(),l.strokeStyle=pe,l.lineWidth=6.5,l.shadowColor=pe,l.shadowBlur=22,l.beginPath(),l.arc(0,0,g*.62,0,Math.PI*2),l.stroke(),l.strokeStyle="#ffffff",l.lineWidth=2,l.stroke(),l.restore(),l.save(),l.strokeStyle="#ffffff",l.shadowColor=pe,l.shadowBlur=12,l.lineWidth=2.6,l.lineJoin="miter";for(let O of me){l.beginPath();for(let B=0;B<O.length;B++){let $=Math.cos(O[B].a)*g*O[B].r,X=Math.sin(O[B].a)*g*O[B].r;B===0?l.moveTo($,X):l.lineTo($,X)}l.stroke()}l.restore(),l.restore();return}let R=(v-.24)/.76,we=1-Math.pow(1-R,3),c=Math.pow(1-R,1.25),n=t*(.44+.72*we);if(l.save(),l.translate(e,s),c>.08){l.save(),l.beginPath(),l.arc(0,0,n,0,Math.PI*2),l.clip();let A=l.createRadialGradient(0,0,n*.52,0,0,n);A.addColorStop(0,"rgba(255,255,255,0)"),A.addColorStop(.76,_?"rgba(255,255,255,0.03)":"rgba(20,16,38,0.02)"),A.addColorStop(.94,pe),A.addColorStop(1,"rgba(255,255,255,0)"),l.globalAlpha=c*(_?.24:.14),l.fillStyle=A,l.fillRect(-n,-n,n*2,n*2),l.strokeStyle=_?"rgba(180, 232, 255, 0.22)":"rgba(40, 32, 68, 0.12)",l.lineWidth=1,l.globalAlpha=c*(1-R*.5);let C=Math.max(18,n*.26);for(let O=-n;O<=n;O+=C){let B=O/n*n*.22*(1-R*.4);l.beginPath(),l.moveTo(-n,O),l.quadraticCurveTo(0,O+B,n,O),l.stroke(),l.beginPath(),l.moveTo(O,-n),l.quadraticCurveTo(O+B,0,O,n),l.stroke()}l.save(),l.rotate(-.62);let g=l.createLinearGradient(-n,0,n,0);g.addColorStop(0,"rgba(255,255,255,0)"),g.addColorStop(.5,_?"rgba(220,235,255,0.28)":"rgba(60,55,88,0.14)"),g.addColorStop(1,"rgba(255,255,255,0)"),l.globalAlpha=c*.65,l.fillStyle=g,l.beginPath(),l.ellipse(n*.15*R,-n*.08,n*.85,11*(1-R*.4),0,0,Math.PI*2),l.fill(),l.restore(),l.restore()}_&&(l.globalCompositeOperation="lighter");let D=Math.max(1.2,7.5-5.5*R);if(l.globalAlpha=c*(_?.72:.48),l.strokeStyle=le,l.lineWidth=D*.85,l.beginPath(),l.arc(2.4*(1-R*.5),1.6*(1-R*.5),Math.max(2,n-2.2),0,Math.PI*2),l.stroke(),l.globalAlpha=c*(_?.92:.72),l.strokeStyle=pe,l.lineWidth=D,_&&(l.shadowColor=pe,l.shadowBlur=14),l.beginPath(),l.arc(0,0,n,0,Math.PI*2),l.stroke(),l.shadowBlur=0,l.globalAlpha=c*.88,l.strokeStyle="#ffffff",l.lineWidth=Math.max(1,D*.36),l.beginPath(),l.arc(0,0,n-.5,-Math.PI*.82,-Math.PI*.24),l.stroke(),l.beginPath(),l.arc(0,0,n-.5,Math.PI*.16,Math.PI*.64),l.stroke(),R<.55){let A=R/.55;for(let C=0;C<u.length;C+=2){let g=u[C],O=t*(.22+.48*A),B=t*g.len*(.68+.38*A),$=g.w*(1-A*.75);l.globalAlpha=(1-A)*.68,l.beginPath(),l.moveTo(Math.cos(g.a-$)*O,Math.sin(g.a-$)*O),l.lineTo(Math.cos(g.a)*B,Math.sin(g.a)*B),l.lineTo(Math.cos(g.a+$)*O,Math.sin(g.a+$)*O),l.closePath(),l.fillStyle=g.col,l.fill()}}for(let A of ie){let C=t*(A.dist0+(A.dist1-A.dist0)*we),g=Math.cos(A.a)*C,O=Math.sin(A.a)*C-R*14;l.save(),l.translate(g,O),l.rotate(A.a),l.globalAlpha=c*.92,l.fillStyle=A.col,l.beginPath(),l.ellipse(0,0,A.sz*1.45,A.sz*.58,0,0,Math.PI*2),l.fill(),l.fillStyle="#ffffff",l.beginPath(),l.ellipse(0,0,A.sz*.65,A.sz*.25,0,0,Math.PI*2),l.fill(),l.restore()}l.restore()}})}compressRings(e,s,{hw:t=74,hh:r=26,dur:p=360,pri:i="#24f0ff",sec:k="#a84dff",delay:u=0}={}){return this.add({dur:p,delay:u,draw(f,me,ie,l){let v=1-Math.pow(me,1.5),Y=Math.sin(me*Math.PI)*(l?.82:.62);if(!(Y<=.01)){f.save(),f.translate(e,s),l&&(f.globalCompositeOperation="lighter");for(let _=0;_<3;_++){let pe=(12+_*16)*(.28+.72*v),le=t+pe,G=r+pe*.85;f.globalAlpha=Y*(1-_*.25),f.strokeStyle=_%2===0?i:k,f.lineWidth=Math.max(1.1,2.4-_*.5),f.beginPath(),f.ellipse(0,0,le,G,0,Math.PI*.64,Math.PI*1.36),f.stroke(),f.beginPath(),f.ellipse(0,0,le,G,0,-Math.PI*.36,Math.PI*.36),f.stroke()}f.restore()}}})}ring(e,s,{r0:t=12,r1:r=96,dur:p=380,color:i="#ffbe2e",outerColor:k="#e8194a",width:u=8,aspect:f=1,tilt:me=0,delay:ie=0}={}){return this.add({dur:p,delay:ie,draw(l,v,Y,_){let pe=1-Math.pow(1-v,3),le=t+(r-t)*pe,G=Math.max(.8,u*(1-v*.88)),R=1-v*v;l.save(),l.translate(e,s),l.rotate(me),l.scale(1,f),_&&(l.globalCompositeOperation="lighter"),l.beginPath(),l.arc(0,0,le,0,Math.PI*2);let we=_?1:.68;l.strokeStyle=k,l.globalAlpha=R*(_?.34:.2),l.lineWidth=G*2.4*we,l.stroke(),l.strokeStyle=i,l.globalAlpha=R*(_?.94:.85),l.lineWidth=G*1.05*we,l.stroke(),l.strokeStyle="#ffffff",l.globalAlpha=R,l.lineWidth=Math.max(.8,G*.36*we),l.stroke(),l.restore()}})}sparks(e,s,{n:t=16,speed:r=240,dur:p=520,colors:i=["#ffbe2e","#ff2855","#34d8ff","#ffffff"],dir:k=0,spread:u=Math.PI*2,size:f=4.5,gravity:me=190,debris:ie=!1,delay:l=0}={}){let v=[...Array(t)].map((Y,_)=>{let pe=k+ft(-u/2,u/2),le=r*ft(.38,1.15);return{vx:Math.cos(pe)*le,vy:Math.sin(pe)*le,col:i[_%i.length],sz:f*ft(.65,1.35),rot:ft(0,Math.PI*2),rotV:ft(-10,10),isCube:ie&&_%3===0}});return this.add({dur:p,delay:l,draw(Y,_,pe,le){let G=_*p/1e3,R=3.4,we=(1-Math.exp(-G*R))/R,c=Math.exp(-G*R),n=_<.55?1:1-(_-.55)/.45;Y.save();for(let D of v){let A=e+D.vx*we,C=s+D.vy*we+.5*me*G*G;if(D.isCube){let Ce=D.sz*1.45*(1-_*.55);Y.save(),Y.translate(A,C),Y.rotate(D.rot+D.rotV*G),Y.globalAlpha=n,Y.fillStyle=le?"#2a3048":"#262033",Y.fillRect(-Ce*.5,-Ce*.5,Ce,Ce*.72),Y.fillStyle=D.col,Y.fillRect(-Ce*.5,-Ce*.5,Ce,Ce*.26),Y.restore();continue}let g=D.vx*c,O=D.vy*c+me*G,B=.042,$=A-g*B,X=C-O*B;Y.save(),le&&(Y.globalCompositeOperation="lighter"),Y.lineCap="round",Y.strokeStyle=D.col,Y.globalAlpha=n*(le?.5:.4),Y.lineWidth=D.sz*1.65*(1-_*.5),Y.beginPath(),Y.moveTo($,X),Y.lineTo(A,C),Y.stroke(),Y.globalAlpha=n*.95,Y.lineWidth=D.sz*.85*(1-_*.5),Y.stroke(),Y.strokeStyle="#ffffff",Y.globalAlpha=n,Y.lineWidth=Math.max(.8,D.sz*.38*(1-_*.5)),Y.beginPath(),Y.moveTo(($+A)*.5,(X+C)*.5),Y.lineTo(A,C),Y.stroke(),Y.restore()}Y.restore()}})}smoke(e,s,{n:t=8,dur:r=760,r:p=14,spread:i=24,rise:k=44,tint:u="cool",delay:f=0}={}){let me=[...Array(t)].map((ie,l)=>{let v=l/t*Math.PI*2+ft(-.35,.35);return{ox:Math.cos(v)*ft(.25,1)*i,oy:Math.sin(v)*ft(.2,.8)*i*.6,vx:Math.cos(v)*ft(18,52),vy:-ft(k*.55,k*1.25),r:p*ft(.75,1.38),phase:ft(0,6.28)}});return this.add({dur:r,delay:f,draw(ie,l,v,Y){let _=l*r/1e3,pe=l<.28?.45+l/.28*.72:1.17+(l-.28)*.32,le=l<.32?l/.32:Math.pow(1-(l-.32)/.68,1.35);for(let G of me){let R=e+G.ox+G.vx*_*.75+Math.sin(_*4+G.phase)*3,we=s+G.oy+G.vy*_,c=G.r*pe,n=ie.createRadialGradient(R-c*.25,we-c*.28,c*.08,R,we,c);if(Y){let D=u==="spectral"?`rgba(180, 245, 225, ${.55*le})`:`rgba(210, 206, 232, ${.52*le})`,A=u==="spectral"?`rgba(92, 74, 155, ${.28*le})`:`rgba(108, 102, 134, ${.26*le})`;n.addColorStop(0,D),n.addColorStop(.62,A),n.addColorStop(1,"rgba(80, 76, 110, 0)")}else{let D=u==="spectral"?`rgba(145, 210, 194, ${.65*le})`:`rgba(220, 214, 228, ${.72*le})`,A=u==="spectral"?`rgba(96, 84, 136, ${.42*le})`:`rgba(132, 124, 148, ${.42*le})`;n.addColorStop(0,D),n.addColorStop(.65,A),n.addColorStop(1,"rgba(120, 112, 138, 0)")}ie.fillStyle=n,ie.beginPath(),ie.arc(R,we,c,0,Math.PI*2),ie.fill()}}})}homingBolt(e,s,t,r,{dur:p=300,bend:i=55,color:k="#ff2454",midColor:u="#ffbe2e",onHit:f=null,delay:me=0}={}){let ie=t-e,l=r-s,v=Math.hypot(ie,l)||1,Y=-l/v,_=ie/v,pe=e+ie*.28+Y*i,le=s+l*.28+_*i,G=e+ie*.72+Y*(i*.55),R=s+l*.72+_*(i*.55),we=c=>{let n=1-c;return[n*n*n*e+3*n*n*c*pe+3*n*c*c*G+c*c*c*t,n*n*n*s+3*n*n*c*le+3*n*c*c*R+c*c*c*r]};return this.add({dur:p,delay:me,onDone:f,draw(c,n,D,A){let C=Mt(Math.pow(n,.78),0,1),g=Mt(C-.44,0,1),O=16;c.save(),A&&(c.globalCompositeOperation="lighter"),c.lineCap="round";for(let X=0;X<O;X++){let Ce=g+(C-g)*X/O,ce=g+(C-g)*(X+1)/O,Ve=we(Ce),Ae=we(ce),ae=(X+1)/O;c.strokeStyle=k,c.globalAlpha=ae*(A?.55:.42),c.lineWidth=ae*12,c.beginPath(),c.moveTo(Ve[0],Ve[1]),c.lineTo(Ae[0],Ae[1]),c.stroke(),c.strokeStyle=u,c.globalAlpha=ae*.95,c.lineWidth=ae*5.5,c.stroke(),c.strokeStyle="#ffffff",c.globalAlpha=ae,c.lineWidth=Math.max(1,ae*2.4),c.stroke()}let[B,$]=we(C);c.fillStyle="#ffffff",c.globalAlpha=1,It(c,B,$,11,3.4,C*4),c.fill(),c.restore()}})}speedLines(e,s,t,r,{n:p=9,spreadY:i=22,dur:k=240,color:u="#24d8ff",delay:f=0}={}){let me=[...Array(p)].map(()=>({oy:ft(-i,i),s0:ft(0,.25),s1:ft(.75,1.08),w:ft(1.2,2.8)}));return this.add({dur:k,delay:f,draw(ie,l,v,Y){let _=1-l;ie.save(),Y&&(ie.globalCompositeOperation="lighter");for(let pe of me){let le=pe.s0+(pe.s1-pe.s0)*Mt(l*.9,0,1),G=Mt(pe.s1+l*.15,0,1.15),R=e+(t-e)*le,we=s+(r-s)*le+pe.oy,c=e+(t-e)*G,n=s+(r-s)*G+pe.oy,D=ie.createLinearGradient(R,we,c,n);D.addColorStop(0,"rgba(36, 216, 255, 0)"),D.addColorStop(.6,u),D.addColorStop(1,"#ffffff"),ie.strokeStyle=D,ie.globalAlpha=_*(Y?.95:.85),ie.lineWidth=pe.w*(1-l*.4),ie.beginPath(),ie.moveTo(R,we),ie.lineTo(c,n),ie.stroke()}ie.restore()}})}glint(e,s,{r:t=24,dur:r=240,color:p="#ffbe2e",rot:i=.25,delay:k=0}={}){return this.add({dur:r,delay:k,draw(u,f,me,ie){let l=f<.35?f/.35:1-(f-.35)/.65;u.save(),ie&&(u.globalCompositeOperation="lighter"),u.globalAlpha=l*.85,u.fillStyle=p,It(u,e,s,t*l*1.25,t*.22*l,i+f*.35),u.fill(),u.globalAlpha=l,u.fillStyle="#ffffff",It(u,e,s,t*l*.85,t*.12*l,i+f*.35),u.fill(),u.restore()}})}drawPentagram(e,s,t,r,p,i,k){if(p<=.01)return;let u=Mt(p,0,1);e.save(),e.translate(s,t),k&&(e.globalCompositeOperation="lighter");let f=k?"#7c3aed":"#4a26d4",me=k?"#c084fc":"#8b3dff",ie="#eefaff",l=(pe,le)=>{e.lineCap="round",e.lineJoin="round",e.strokeStyle=f,e.globalAlpha=(k?.32:.24)*Math.min(1,u*2.2),e.lineWidth=le*4.2,e.beginPath(),pe(),e.stroke(),e.strokeStyle=me,e.globalAlpha=.88*Math.min(1,u*2),e.lineWidth=le*1.7,e.beginPath(),pe(),e.stroke(),e.strokeStyle=ie,e.globalAlpha=.96*Math.min(1,u*2),e.lineWidth=Math.max(1,le*.68),e.beginPath(),pe(),e.stroke()},v=Math.PI*2*Mt(u*1.25,0,1),Y=i*(.45+u*.9);if(l(()=>{e.arc(0,0,r,-Math.PI/2+Y*.35,-Math.PI/2+Y*.35+v)},2.4),u>.12){let pe=Math.PI*2*Mt((u-.12)*1.3,0,1);l(()=>{e.arc(0,0,r*.86,Math.PI/2-Y*.5,Math.PI/2-Y*.5+pe)},1.5)}if(u>.22){let le=Math.floor(24*Mt((u-.22)/.68,0,1));e.save(),e.rotate(Y*.25),l(()=>{for(let G=0;G<le;G++){let R=G/24*Math.PI*2,we=r*(G%4===0?.82:.87),c=r*(G%4===0?1.03:.98);e.moveTo(Math.cos(R)*we,Math.sin(R)*we),e.lineTo(Math.cos(R)*c,Math.sin(R)*c)}},1.2),e.restore()}let _=Mt((u-.15)/.8,0,1);if(_>0){let pe=[0,2,4,1,3,0],le=[...Array(5)].map((we,c)=>{let n=-Math.PI/2+c*Math.PI*2/5+Y*.15;return[Math.cos(n)*r*.84,Math.sin(n)*r*.84]}),G=5,R=_*G;l(()=>{for(let we=0;we<G;we++){let c=Mt(R-we,0,1);if(c<=0)break;let n=le[pe[we]],D=le[pe[we+1]];e.moveTo(n[0],n[1]),e.lineTo(n[0]+(D[0]-n[0])*c,n[1]+(D[1]-n[1])*c)}},2.6);for(let we=0;we<5;we++)if(R>=we+.25){let[c,n]=le[pe[we]];e.save(),e.globalAlpha=.95,e.fillStyle="#ffffff",It(e,c,n,9+u*6,2.5+u*1.5,i*2),e.fill(),e.restore()}}e.restore()}drawCrater(e,s,t,r,p,i){if(p<=.01)return;e.save(),e.translate(s,t),e.globalAlpha=p;let k=e.createRadialGradient(0,0,r*.35,0,0,r*1.12);i?(k.addColorStop(0,"rgba(6, 5, 14, 0.8)"),k.addColorStop(.58,"rgba(34, 26, 62, 0.42)"),k.addColorStop(1,"rgba(18, 14, 34, 0)")):(k.addColorStop(0,"rgba(36, 28, 48, 0.32)"),k.addColorStop(.55,"rgba(72, 62, 86, 0.16)"),k.addColorStop(1,"rgba(72, 62, 86, 0)")),e.fillStyle=k,e.beginPath(),e.arc(0,0,r*1.12,0,Math.PI*2),e.fill();let u=[{a:.18,len:1.02,w:5,kinks:[.06,-.09,.07,-.04],fork:.42},{a:.92,len:.88,w:4.2,kinks:[-.08,.11,-.05,.03],fork:-.48},{a:1.62,len:1.08,w:5.4,kinks:[.09,-.07,.08,-.06],fork:.38},{a:2.38,len:.82,w:3.8,kinks:[-.07,-.05,.1,-.03],fork:0},{a:3.04,len:1.04,w:4.8,kinks:[.05,.09,-.1,.05],fork:-.4},{a:3.82,len:.9,w:4.2,kinks:[-.09,.06,-.08,.04],fork:.46},{a:4.62,len:1,w:5,kinks:[.08,-.1,.06,-.05],fork:-.44},{a:5.42,len:.86,w:3.6,kinks:[-.06,.08,-.04,.03],fork:0}],f=i?"#7e76a8":"#241c30",me=i?"rgba(180,170,230,0.35)":"rgba(255,250,242,0.55)";for(let l of u){let v=r*.46,Y=r*l.len*.68,_=[[Math.cos(l.a)*v,Math.sin(l.a)*v]],pe=l.a;for(let R=0;R<l.kinks.length;R++){pe+=l.kinks[R];let we=v+Y*(R+1)/l.kinks.length;_.push([Math.cos(pe)*we,Math.sin(pe)*we])}let le=[],G=[];for(let R=0;R<_.length;R++){let we=R/(_.length-1),c=l.w*Math.pow(1-we,1.35)*.5,n=_[R],D=_[Math.min(_.length-1,R+1)],A=_[Math.max(0,R-1)],C=D[0]-A[0],g=D[1]-A[1],O=Math.hypot(C,g)||1,B=-g/O,$=C/O;le.push([n[0]+B*c,n[1]+$*c]),G.push([n[0]-B*c,n[1]-$*c])}e.strokeStyle=me,e.lineWidth=1.1,e.beginPath(),e.moveTo(le[0][0]+.8,le[0][1]+.8);for(let R=1;R<le.length;R++)e.lineTo(le[R][0]+.8,le[R][1]+.8);e.stroke(),e.fillStyle=f,e.beginPath(),e.moveTo(le[0][0],le[0][1]);for(let R=1;R<le.length;R++)e.lineTo(le[R][0],le[R][1]);for(let R=G.length-1;R>=0;R--)e.lineTo(G[R][0],G[R][1]);if(e.closePath(),e.fill(),l.fork){let R=_[2],we=l.a+l.fork,c=r*.24,n=R[0]+Math.cos(we+.08)*c*.5,D=R[1]+Math.sin(we+.08)*c*.5,A=R[0]+Math.cos(we-.06)*c,C=R[1]+Math.sin(we-.06)*c,g=-Math.sin(we),O=Math.cos(we);e.beginPath(),e.moveTo(R[0]+g*1.4,R[1]+O*1.4),e.lineTo(n+g*.7,D+O*.7),e.lineTo(A,C),e.lineTo(n-g*.7,D-O*.7),e.lineTo(R[0]-g*1.4,R[1]-O*1.4),e.closePath(),e.fill()}}e.strokeStyle=i?"rgba(130, 118, 172, 0.45)":"rgba(32, 24, 44, 0.5)",e.lineWidth=2;for(let l=0;l<5;l++){let v=l*1.26+.15;e.beginPath(),e.arc(0,0,r*.68,v,v+.65),e.stroke()}let ie=[[.78,-.32,11,7,.4],[-.76,.36,12,8,-.5],[.4,.8,10,7,1.1],[-.52,-.72,11,7,.8],[.68,.58,8,5,-.2],[-.82,-.2,8,5,.5],[.14,-.82,9,6,-.9],[-.22,.82,8,5,.3]];for(let[l,v,Y,_,pe]of ie)e.save(),e.translate(l*r*.9,v*r*.9),e.rotate(pe),e.fillStyle=i?"#383254":"#554c66",e.strokeStyle=i?"#110e1c":"#1b1526",e.lineWidth=1.5,e.beginPath(),e.moveTo(-Y*.55,_*.32),e.lineTo(-Y*.22,-_*.58),e.lineTo(Y*.52,-_*.22),e.lineTo(Y*.36,_*.52),e.closePath(),e.fill(),e.fillStyle=i?"#5b5282":"#857b98",e.beginPath(),e.moveTo(-Y*.52,_*.1),e.lineTo(-Y*.22,-_*.56),e.lineTo(Y*.48,-_*.22),e.lineTo(0,-_*.05),e.closePath(),e.fill(),e.stroke(),e.restore();e.restore()}};var $t=`#version 300 es
in vec2 aPos;
out vec2 vUv;
void main() {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}`,Ho=`#version 300 es
precision highp float;

in vec2 vUv;
uniform vec2 uRes;
uniform float uTime;
uniform float uDark;
uniform float uSolo;
uniform vec3 uElPri;
uniform vec3 uElSec;
uniform vec3 uElDeep;
uniform vec3 uElHot;
uniform float uWaveU;
uniform vec3 uPrevPri;
uniform vec3 uPrevSec;
uniform vec3 uPrevDeep;
uniform int uPillCount;
uniform vec4 uPills[16];     // cx, cy, hw, hh (CSS px, y-down)
uniform vec4 uPillMeta[16];  // radius, energy, active, pad

layout(location = 0) out vec4 outColor;
layout(location = 1) out vec4 outBloom;

vec3 mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec2 mod289(vec2 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec3 permute(vec3 x) { return mod289(((x * 34.0) + 1.0) * x); }

float snoise(vec2 v) {
  const vec4 C = vec4(0.211324865405187, 0.366025403784439,
                     -0.577350269189626, 0.024390243902439);
  vec2 i  = floor(v + dot(v, C.yy));
  vec2 x0 = v - i + dot(i, C.xx);
  vec2 i1 = (x0.x > x0.y) ? vec2(1.0, 0.0) : vec2(0.0, 1.0);
  vec4 x12 = x0.xyxy + C.xxzz;
  x12.xy -= i1;
  i = mod289(i);
  vec3 p = permute(permute(i.y + vec3(0.0, i1.y, 1.0)) + i.x + vec3(0.0, i1.x, 1.0));
  vec3 m = max(0.5 - vec3(dot(x0, x0), dot(x12.xy, x12.xy), dot(x12.zw, x12.zw)), 0.0);
  m = m * m;
  m = m * m;
  vec3 x = 2.0 * fract(p * C.www) - 1.0;
  vec3 h = abs(x) - 0.5;
  vec3 ox = floor(x + 0.5);
  vec3 a0 = x - ox;
  m *= 1.79284291400159 - 0.85373472095314 * (a0 * a0 + h * h);
  vec3 g;
  g.x = a0.x * x0.x + h.x * x0.y;
  g.yz = a0.yz * x12.xz + h.yz * x12.yw;
  return 130.0 * dot(m, g);
}

const mat2 ROT = mat2(0.80, 0.60, -0.60, 0.80);

float fbm2(vec2 p) {
  float f = 0.64 * (snoise(p) * 0.5 + 0.5);
  p = ROT * p * 2.02 + vec2(13.1, 7.7);
  f += 0.36 * (snoise(p) * 0.5 + 0.5);
  return f;
}

float sdRR(vec2 p, vec2 b, float r) {
  vec2 q = abs(p) - b + r;
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

// Flowing multi-ribbon anime ki energy currents sweeping diagonally across the viewport
vec4 evalKiStreams(vec2 uv, float t, vec3 pri, vec3 sec, vec3 deep) {
  // Diagonal flow coordinate (bottom-left -> top-right, sweeping gently behind controls)
  vec2 p = vec2(uv.x * 1.45 - 0.22, uv.y * 1.15 - 0.08);
  float warpA = snoise(vec2(p.x * 1.35 - t * 0.16, p.y * 1.55 + t * 0.11));
  float warpB = fbm2(vec2(p.x * 2.4 - t * 0.28 + warpA * 0.45, p.y * 2.1 + t * 0.19));

  // Stream 1: Broad hero primary silk ribbon sweeping lower-left to upper-right
  float y1 = 0.72 - p.x * 0.46 + 0.13 * sin(p.x * 3.6 - t * 0.45) + (warpA * 0.09);
  float d1 = abs(p.y - y1);
  float w1 = 0.055 + 0.045 * warpB;
  float s1Body = exp(-pow(d1 / max(0.015, w1), 1.65));
  float s1Silk = pow(clamp(1.0 - abs(sin((p.y - y1) * 44.0 + warpB * 4.5 - t * 1.6)), 0.0, 1.0), 3.2) * s1Body;

  // Stream 2: Secondary accent ribbon weaving gracefully across mid-screen
  float y2 = 0.34 + p.x * 0.26 + 0.11 * cos(p.x * 4.2 + t * 0.38) - (warpA * 0.08);
  float d2 = abs(p.y - y2);
  float w2 = 0.044 + 0.036 * (1.0 - warpB);
  float s2Body = exp(-pow(d2 / max(0.015, w2), 1.75));
  float s2Silk = pow(clamp(1.0 - abs(sin((p.y - y2) * 52.0 - warpB * 3.8 + t * 1.9)), 0.0, 1.0), 3.5) * s2Body;

  // Stream 3: Lower sweeping luminous counter-ribbon near bottom cards
  float y3 = 0.88 - p.x * 0.20 + 0.08 * sin(p.x * 5.0 - t * 0.52 + 1.4) + (warpB - 0.5) * 0.09;
  float d3 = abs(p.y - y3);
  float w3 = 0.038 + 0.028 * warpB;
  float s3Body = exp(-pow(d3 / max(0.014, w3), 1.8));
  float s3Silk = pow(clamp(1.0 - abs(sin((p.y - y3) * 58.0 + warpA * 4.2 - t * 2.1)), 0.0, 1.0), 3.6) * s3Body;

  // Rich elemental silk color ramp (never flat noise, pure luminous silk)
  vec3 c1 = mix(deep, pri, smoothstep(0.10, 0.72, s1Body)) + sec * (s1Silk * 0.72) + uElHot * (s1Silk * s1Silk * 0.85);
  vec3 c2 = mix(pri, sec, smoothstep(0.15, 0.80, s2Body)) + uElHot * (s2Silk * 0.92);
  vec3 c3 = mix(sec, pri, 0.55) * (0.75 + 0.45 * warpB) + uElHot * (s3Silk * 0.80);

  vec3 col = c1 * (s1Body * 0.62 + s1Silk * 0.55)
           + c2 * (s2Body * 0.48 + s2Silk * 0.52)
           + c3 * (s3Body * 0.36 + s3Silk * 0.42);
  float density = clamp(s1Body * 0.62 + s2Body * 0.46 + s3Body * 0.34 + (s1Silk + s2Silk + s3Silk) * 0.45, 0.0, 1.0);
  return vec4(col, density);
}

void main() {
  vec2 px = vec2(vUv.x * uRes.x, (1.0 - vUv.y) * uRes.y);
  vec2 uv = vec2(vUv.x, 1.0 - vUv.y);
  float t = uTime;

  float soloAtten = mix(1.0, 0.45, uSolo);

  // Diagonal Elemental Shockwave Transition Curtain (0..1 sweep across viewport)
  bool waveActive = (uWaveU >= 0.0 && uWaveU <= 1.0);
  float diag = uv.x * 0.78 + uv.y * 0.42;
  float waveFront = -10.0;
  float waveDelta = -10.0;
  float waveEnv = 0.0;
  vec3 curPri = uElPri;
  vec3 curSec = uElSec;
  vec3 curDeep = uElDeep;

  if (waveActive) {
    float ripple = snoise(vec2(uv.y * 5.6 - uWaveU * 3.8, uv.x * 3.4 + t * 1.4)) * 0.032;
    waveFront = mix(-0.18, 1.38, uWaveU) + ripple;
    waveDelta = diag - waveFront; // < 0: behind slash (NEW element), > 0: ahead (PREV element)
    waveEnv = sin(clamp(uWaveU, 0.0, 1.0) * 3.14159265);
    float side = smoothstep(-0.025, 0.025, waveDelta);
    curPri = mix(uElPri, uPrevPri, side);
    curSec = mix(uElSec, uPrevSec, side);
    curDeep = mix(uElDeep, uPrevDeep, side);
  }

  vec4 stream = evalKiStreams(uv, t, curPri, curSec, curDeep);

  // Balanced ambient energy visibility (silky luminous currents on Midnight Dojo that never wash out captions;
  // ultra-clean pure pastel tinted ribbons on Warm Paper with ZERO grey muddiness!)
  float baseStrength = mix(0.18, 0.34, uDark) * soloAtten;
  vec3 paperTint = mix(curPri, curSec, 0.45);
  vec3 scRgb = uDark > 0.5 ? (stream.rgb * baseStrength) : (paperTint * 0.92);
  float scA = uDark > 0.5
    ? clamp(stream.a * 0.48 * soloAtten, 0.0, 0.72)
    : clamp(smoothstep(0.28, 0.92, stream.a) * 0.13 * soloAtten, 0.0, 0.15);
  vec3 bloomRgb = stream.rgb * max(0.0, stream.a - 0.42) * mix(0.08, 0.58, uDark) * soloAtten;

  // Blazing 3-Band Sakuga Diagonal Energy Shockwave Slash + Turbulent Elemental Plasma Wake!
  if (waveActive && waveEnv > 0.01) {
    float wakeN = fbm2(vec2(uv.x * 11.5 - uWaveU * 9.0, uv.y * 11.5 + t * 2.8));
    // Razor-thin hot blade core + vivid colored elemental plasma edge + silky trailing wake (never foggy white!)
    float leadCore = exp(-pow(waveDelta / 0.0042, 2.0)) * waveEnv;
    float midBlade = exp(-pow((waveDelta + 0.011) / 0.016, 2.0)) * waveEnv;
    float backDist = max(0.0, -waveDelta);
    float wakeBand = (1.0 - smoothstep(0.0, 0.13, backDist)) * (1.0 - smoothstep(-0.006, 0.010, waveDelta)) * (0.35 + 0.65 * wakeN) * waveEnv;
    float streakLine = pow(clamp(1.0 - abs(sin((uv.y - uv.x * 0.48) * 72.0 + wakeN * 4.5 - uWaveU * 20.0)), 0.0, 1.0), 4.5) * wakeBand;

    vec3 slashCol = mix(uElSec, uElHot, 0.72) * (leadCore * mix(1.05, 1.55, uDark))
                  + mix(uElPri, uElSec, 0.55) * (midBlade * mix(0.85, 1.45, uDark))
                  + mix(uElDeep, uElPri, wakeN) * ((wakeBand * 0.62 + streakLine * 0.95) * mix(0.55, 1.15, uDark));
    float slashA = clamp(leadCore * 0.94 + midBlade * 0.76 + wakeBand * 0.44 + streakLine * 0.48, 0.0, 0.92);

    scRgb = mix(scRgb, slashCol, clamp(slashA * mix(0.52, 0.88, uDark), 0.0, 0.90)) + uElHot * (leadCore * mix(0.20, 0.45, uDark));
    scA = max(scA, slashA * mix(0.42, 0.90, uDark));
    bloomRgb += (mix(uElSec, uElHot, 0.45) * (leadCore * 1.05) + mix(uElPri, uElSec, 0.45) * (midBlade * 1.15 + wakeBand * 0.48 + streakLine * 0.72)) * mix(0.28, 0.95, uDark);
  }

  // --- DOM-SYNCED PRISMATIC OBSIDIAN GLASS BEVEL REFRACTION ---
  // For every visible Obsidian Glass pill, compute smooth rounded-box SDF bevel normal
  // and refract the underlying WebGL2 ki stream prismatically (R/G/B dispersion!) along the bevel!
  for (int i = 0; i < 16; i++) {
    if (i >= uPillCount) break;
    vec4 box = uPills[i];
    vec4 meta = uPillMeta[i];
    vec2 rel = px - box.xy;
    float d = sdRR(rel, box.zw, meta.x);

    // Quick reject far outside pill influence halo
    if (d > 38.0) continue;

    // Bevel band right along the glass perimeter (-7px inside to +4px outside)
    float bevelMask = exp(-pow((d + 1.2) / 4.2, 2.0));
    // Soft exterior Fresnel spill aura hugging the pill
    float outerAura = (1.0 - smoothstep(0.0, 32.0, max(0.0, d))) * smoothstep(-2.0, 2.0, d);

    if (bevelMask > 0.015 || outerAura > 0.015) {
      // Analytic rounded-box outward normal for prismatic refraction
      vec2 q = abs(rel) - box.zw + meta.x;
      vec2 g = (q.x > 0.0 || q.y > 0.0)
        ? normalize(max(q, 0.0) + 1e-5) * sign(rel)
        : (q.x > q.y ? vec2(sign(rel.x), 0.0) : vec2(0.0, sign(rel.y)));

      // Prismatic RGB chromatic dispersion sampling the live ki streams through the glass bevel!
      vec2 offR = g * (0.012);
      vec2 offG = g * (0.004);
      vec2 offB = g * (-0.010);
      float sR = evalKiStreams(uv + offR, t, curPri, curSec, curDeep).r;
      float sG = evalKiStreams(uv + offG, t, curPri, curSec, curDeep).g;
      float sB = evalKiStreams(uv + offB, t, curPri, curSec, curDeep).b;
      vec3 refrCol = vec3(sR, sG, sB) * 1.45;

      // Extra incandescent bezel ignition right as the diagonal elemental wave hits this pill!
      float waveHit = waveActive ? exp(-pow(waveDelta / 0.065, 2.0)) * waveEnv : 0.0;

      // Top-edge specular glass glint + chromatic Fresnel corner highlight
      float topSpec = (1.0 - smoothstep(-0.85, 0.35, g.y)) * (0.55 + 0.45 * meta.y);
      vec3 fresCol = mix(curPri, curSec, 0.5 + 0.5 * g.x) * (0.65 + 0.55 * meta.y + waveHit * 1.1)
                   + refrCol * (0.75 + 0.5 * uDark)
                   + uElHot * (topSpec * 0.42 + waveHit * 0.95);

      float bAmt = bevelMask * mix(0.24, 0.92, uDark) * (0.65 + 0.55 * meta.y + waveHit * 0.85);
      float aAmt = outerAura * (0.14 + 0.34 * stream.a + 0.24 * meta.y + waveHit * 0.65) * mix(0.18, 0.65, uDark);

      scRgb += fresCol * bAmt + mix(curPri, curSec, 0.35) * aAmt;
      scA = clamp(scA + bAmt * 0.72 + aAmt * 0.55, 0.0, 0.96);

      // Selective HDR Bloom feeds ONLY the luminous glass rim refraction & active corner highlights!
      bloomRgb += fresCol * (bAmt * mix(0.18, 1.15, uDark)) + mix(curPri, curSec, 0.4) * (aAmt * mix(0.10, 0.68, uDark));
    }
  }

  // On Warm Paper, keep strictly non-muddy tinted color without dark premultiply halos
  outColor = vec4(scRgb, scA);
  outBloom = vec4(bloomRgb, clamp(max(bloomRgb.r, max(bloomRgb.g, bloomRgb.b)), 0.0, 1.0));
}`,No=`#version 300 es
precision highp float;
in vec2 vUv;
uniform sampler2D uTex;
uniform vec2 uTexel;
uniform float uOff;
out vec4 fragColor;
void main() {
  vec2 d = uTexel * uOff;
  vec4 c = texture(uTex, vUv) * 0.25;
  c += texture(uTex, vUv + vec2( d.x,  d.y)) * 0.1875;
  c += texture(uTex, vUv + vec2(-d.x,  d.y)) * 0.1875;
  c += texture(uTex, vUv + vec2( d.x, -d.y)) * 0.1875;
  c += texture(uTex, vUv + vec2(-d.x, -d.y)) * 0.1875;
  fragColor = c;
}`,Uo=`#version 300 es
precision highp float;
in vec2 vUv;
uniform sampler2D uScene;
uniform sampler2D uB1;
uniform sampler2D uB2;
uniform sampler2D uB3;
uniform float uDark;
out vec4 fragColor;

vec3 aces(vec3 x) {
  const float a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;
  return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
}

void main() {
  vec4 sc = texture(uScene, vUv);
  vec3 b1 = texture(uB1, vUv).rgb;
  vec3 b2 = texture(uB2, vUv).rgb;
  vec3 b3 = texture(uB3, vUv).rgb;
  vec3 bloom = b1 * 0.42 + b2 * 0.55 + b3 * 0.65;

  if (uDark > 0.5) {
    vec3 hdr = sc.rgb + bloom * 0.85;
    vec3 col = aces(hdr);
    float bLum = max(bloom.r, max(bloom.g, bloom.b));
    float a = clamp(max(sc.a, bLum * 0.78), 0.0, 1.0);
    fragColor = vec4(col * a, a);
  } else {
    // Warm Paper: ultra-clean tinted editorial silk (zero grey muddiness!)
    vec3 rgb = clamp(sc.rgb, 0.0, 1.0);
    float a = clamp(sc.a, 0.0, 0.22);
    fragColor = vec4(rgb * a, a);
  }
}`,_t=class{constructor(){if(this.cv=document.createElement("canvas"),this.cv.id="glass-field-gl",this.cv.setAttribute("aria-hidden","true"),Object.assign(this.cv.style,{position:"fixed",inset:"0",width:"100vw",height:"100vh",pointerEvents:"none",zIndex:"0"}),document.body.prepend(this.cv),this.gl=this.cv.getContext("webgl2",{alpha:!0,premultipliedAlpha:!0,antialias:!1,depth:!1,stencil:!1,powerPreference:"high-performance"}),this.ok=!1,!this.gl)return;let e=this.gl;this.halfFloat=!!e.getExtension("EXT_color_buffer_float"),this.internalFmt=this.halfFloat?e.RGBA16F:e.RGBA8,this.texType=this.halfFloat?e.HALF_FLOAT:e.UNSIGNED_BYTE;let s=(i,k)=>{let u=e.createShader(i);if(e.shaderSource(u,k),e.compileShader(u),!e.getShaderParameter(u,e.COMPILE_STATUS))throw new Error("GlassFieldGL shader error: "+e.getShaderInfoLog(u));return u},t=(i,k)=>{let u=e.createProgram();if(e.attachShader(u,s(e.VERTEX_SHADER,i)),e.attachShader(u,s(e.FRAGMENT_SHADER,k)),e.linkProgram(u),!e.getProgramParameter(u,e.LINK_STATUS))throw new Error("GlassFieldGL link error: "+e.getProgramInfoLog(u));return u};this.prScene=t($t,Ho),this.prKawase=t($t,No),this.prComp=t($t,Uo),this.vao=e.createVertexArray(),e.bindVertexArray(this.vao);let r=e.createBuffer();e.bindBuffer(e.ARRAY_BUFFER,r),e.bufferData(e.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),e.STATIC_DRAW),e.enableVertexAttribArray(0),e.vertexAttribPointer(0,2,e.FLOAT,!1,0,0),e.bindVertexArray(null);let p=(i,k)=>{let u={};for(let f of k)u[f]=e.getUniformLocation(i,f);return u};this.uScene=p(this.prScene,["uRes","uTime","uDark","uSolo","uElPri","uElSec","uElDeep","uElHot","uWaveU","uPrevPri","uPrevSec","uPrevDeep","uPillCount"]),this.uScene.uPills=e.getUniformLocation(this.prScene,"uPills[0]"),this.uScene.uPillMeta=e.getUniformLocation(this.prScene,"uPillMeta[0]"),this.uKawase=p(this.prKawase,["uTex","uTexel","uOff"]),this.uComp=p(this.prComp,["uScene","uB1","uB2","uB3","uDark"]),this.dark=!1,this.solo=!1,this.stepped=!1,this.el={id:"arcane",pri:[.64,.22,1],sec:[.95,.34,1],deep:[.3,.06,.64],hot:[1,.94,1]},this.prevEl={pri:[...this.el.pri],sec:[...this.el.sec],deep:[...this.el.deep]},this.waveStart=-1,this.waveDur=580,this.waveFreeze=null,this.pillData=new Float32Array(16*4),this.pillMeta=new Float32Array(16*4),this.pillCount=0,this.pillNodes=[],this.rectsDirty=!0,this.w=0,this.h=0,this.cssW=1,this.cssH=1,this.targets=null,this.t0=performance.now(),this.ok=!0,this._bindEvents(),this._resize(),this._start()}_bindEvents(){let e=()=>{this.rectsDirty=!0};window.addEventListener("scroll",e,{passive:!0}),window.addEventListener("resize",()=>{this._resize(),this.rectsDirty=!0},{passive:!0})}trackPills(e){this.pillNodes=[...e].filter(Boolean),this.rectsDirty=!0}setElement(e,{wave:s=!1}={}){e&&(s&&this.el&&e.id!==this.el.id&&(this.prevEl={pri:[...this.el.pri],sec:[...this.el.sec],deep:[...this.el.deep]},this.waveStart=performance.now(),this.waveFreeze=null,this.rectsDirty=!0),this.el=e)}triggerWave(e=null,s=null){e&&(this.prevEl={pri:[...e.pri],sec:[...e.sec],deep:[...e.deep]}),this.waveFreeze=typeof s=="number"?s:null,this.waveStart=performance.now(),this.rectsDirty=!0}setTheme(e){this.dark=!!e}setSolo(e){this.solo=!!e}_makeTex(e,s){let t=this.gl,r=t.createTexture();return t.bindTexture(t.TEXTURE_2D,r),t.texImage2D(t.TEXTURE_2D,0,this.internalFmt,e,s,0,t.RGBA,this.texType,null),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_MIN_FILTER,t.LINEAR),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_MAG_FILTER,t.LINEAR),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_WRAP_S,t.CLAMP_TO_EDGE),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_WRAP_T,t.CLAMP_TO_EDGE),r}_makeFbo(e){let s=this.gl,t=s.createFramebuffer();s.bindFramebuffer(s.FRAMEBUFFER,t);let r=[];return e.forEach((p,i)=>{s.framebufferTexture2D(s.FRAMEBUFFER,s.COLOR_ATTACHMENT0+i,s.TEXTURE_2D,p,0),r.push(s.COLOR_ATTACHMENT0+i)}),s.drawBuffers(r),s.bindFramebuffer(s.FRAMEBUFFER,null),t}_destroyTargets(){if(!this.targets)return;let e=this.gl;for(let s of Object.keys(this.targets)){let t=this.targets[s];t.fbo&&e.deleteFramebuffer(t.fbo),t.tex&&e.deleteTexture(t.tex),t.tex2&&e.deleteTexture(t.tex2)}this.targets=null}_resize(){if(!this.ok)return;this.cssW=Math.max(1,window.innerWidth),this.cssH=Math.max(1,window.innerHeight);let e=Math.min(1,window.devicePixelRatio||1),s=Math.max(64,Math.round(this.cssW*e)),t=Math.max(64,Math.round(this.cssH*e));if(s===this.w&&t===this.h&&this.targets)return;this.w=s,this.h=t,this.cv.width=s,this.cv.height=t,this._destroyTargets();let r=this._makeTex(s,t),p=this._makeTex(s,t),i=Math.max(16,s>>1),k=Math.max(16,t>>1),u=Math.max(8,s>>2),f=Math.max(8,t>>2),me=Math.max(4,s>>3),ie=Math.max(4,t>>3),l=this._makeTex(i,k),v=this._makeTex(u,f),Y=this._makeTex(me,ie);this.targets={scene:{fbo:this._makeFbo([r,p]),tex:r,tex2:p,w:s,h:t},b1:{fbo:this._makeFbo([l]),tex:l,w:i,h:k},b2:{fbo:this._makeFbo([v]),tex:v,w:u,h:f},b3:{fbo:this._makeFbo([Y]),tex:Y,w:me,h:ie}}}_syncPills(){if(!this.rectsDirty)return;this.rectsDirty=!1;let e=0,s=this.cssH,t=this.cssW;for(let r=0;r<this.pillNodes.length&&e<16;r++){let p=this.pillNodes[r];if(!p||!p.isConnected)continue;let i=p.getBoundingClientRect();if(i.width<12||i.height<10||i.bottom<-40||i.top>s+40||i.right<-40||i.left>t+40)continue;let k=e*4;this.pillData[k]=i.left+i.width*.5,this.pillData[k+1]=i.top+i.height*.5,this.pillData[k+2]=i.width*.5,this.pillData[k+3]=i.height*.5;let u=Math.min(i.height*.5,Number(p.dataset.glassRad)||18),f=p.classList.contains("on")||p.classList.contains("lit")||p.classList.contains("checked")||p.classList.contains("charging")?1:.45;this.pillMeta[k]=u,this.pillMeta[k+1]=f,this.pillMeta[k+2]=1,this.pillMeta[k+3]=0,e++}this.pillCount=e}_kawasePass(e,s,t,r,p){let i=this.gl;i.bindFramebuffer(i.FRAMEBUFFER,s.fbo),i.viewport(0,0,s.w,s.h),i.useProgram(this.prKawase),i.activeTexture(i.TEXTURE0),i.bindTexture(i.TEXTURE_2D,e),i.uniform1i(this.uKawase.uTex,0),i.uniform2f(this.uKawase.uTexel,1/t,1/r),i.uniform1f(this.uKawase.uOff,p),i.drawArrays(i.TRIANGLES,0,3)}_render(e){if(!this.ok||!this.targets||document.hidden)return;this._syncPills();let s=this.gl,t=this.targets,r=(e-this.t0)*.001;this.stepped&&(r=Math.floor(r*12)/12),s.bindVertexArray(this.vao),s.disable(s.BLEND),s.bindFramebuffer(s.FRAMEBUFFER,t.scene.fbo),s.viewport(0,0,t.scene.w,t.scene.h),s.useProgram(this.prScene);let p=this.uScene;s.uniform2f(p.uRes,this.cssW,this.cssH),s.uniform1f(p.uTime,r),s.uniform1f(p.uDark,this.dark?1:0),s.uniform1f(p.uSolo,this.solo?1:0),s.uniform3fv(p.uElPri,this.el.pri),s.uniform3fv(p.uElSec,this.el.sec),s.uniform3fv(p.uElDeep,this.el.deep),s.uniform3fv(p.uElHot,this.el.hot);let i=-1;if(typeof this.waveFreeze=="number")i=this.waveFreeze;else if(this.waveStart>=0){let k=(e-this.waveStart)/this.waveDur;k>=1?this.waveStart=-1:k>=0&&(i=1-Math.pow(1-k,2.2))}s.uniform1f(p.uWaveU,i),s.uniform3fv(p.uPrevPri,this.prevEl.pri),s.uniform3fv(p.uPrevSec,this.prevEl.sec),s.uniform3fv(p.uPrevDeep,this.prevEl.deep),s.uniform1i(p.uPillCount,this.pillCount),s.uniform4fv(p.uPills,this.pillData),s.uniform4fv(p.uPillMeta,this.pillMeta),s.drawArrays(s.TRIANGLES,0,3),this._kawasePass(t.scene.tex2,t.b1,t.scene.w,t.scene.h,1.25),this._kawasePass(t.b1.tex,t.b2,t.b1.w,t.b1.h,1.75),this._kawasePass(t.b2.tex,t.b3,t.b2.w,t.b2.h,2.25),s.bindFramebuffer(s.FRAMEBUFFER,null),s.viewport(0,0,this.w,this.h),s.clearColor(0,0,0,0),s.clear(s.COLOR_BUFFER_BIT),s.useProgram(this.prComp),s.activeTexture(s.TEXTURE0),s.bindTexture(s.TEXTURE_2D,t.scene.tex),s.uniform1i(this.uComp.uScene,0),s.activeTexture(s.TEXTURE1),s.bindTexture(s.TEXTURE_2D,t.b1.tex),s.uniform1i(this.uComp.uB1,1),s.activeTexture(s.TEXTURE2),s.bindTexture(s.TEXTURE_2D,t.b2.tex),s.uniform1i(this.uComp.uB2,2),s.activeTexture(s.TEXTURE3),s.bindTexture(s.TEXTURE_2D,t.b3.tex),s.uniform1i(this.uComp.uB3,3),s.uniform1f(this.uComp.uDark,this.dark?1:0),s.drawArrays(s.TRIANGLES,0,3),s.bindVertexArray(null)}_start(){let e=0,s=t=>{t-e>450&&(this.rectsDirty=!0,e=t),this._render(t),requestAnimationFrame(s)};requestAnimationFrame(s)}};var Pt={arcane:{id:"arcane",label:"Arcane",aura:"arcane",sfx:"arcane",pri:[.64,.22,1],sec:[.95,.34,1],deep:[.3,.06,.64],hot:[1,.94,1],ink:[.16,.05,.28],hex:{pri:"#a84dff",sec:"#f056ff",light:"#f0c4ff",deep:"#4c129e",darkInk:"#18082e",sparks:["#a84dff","#f056ff","#e4b6ff","#ffffff"],ring:"#f0c4ff",ringOut:"#9c2eff",boltMid:"#e8b6ff",boltOut:"#7e22ff",boltDark:"#d874ff",slash:"#a83dff",slashMid:"#f486ff",cubeRim:"#d874ff",crest0:"#f2c4ff",crest1:"#a83dff",crest2:"#5812b8"},crystal:{f0D:"#df8cff",f0L:"#cc66ff",f1D:"#9a36f0",f1L:"#8020d8",f2D:"#4c1288",f2L:"#3a0c6e",f3D:"#2d0a56",f3L:"#240748",f4D:"#6e20c4",f4L:"#5814a8",f5D:"#f8dcff",f5L:"#efc6ff",t0D:"#fff2ff",t0L:"#f7d8ff",t1D:"#b850ff",t1L:"#9c34f2",t2D:"#4c1494",t2L:"#400e7e",glow:"#d45cff",glint:"#e69cff",runeD:"rgba(238, 198, 255, 0.78)",runeL:"rgba(138, 52, 214, 0.62)",lineD:"rgba(212, 152, 255, 0.54)",lineL:"rgba(148, 62, 224, 0.46)",innerD:"rgba(196, 128, 255, 0.36)",innerL:"rgba(156, 76, 228, 0.34)",nodeD:"rgba(236, 196, 255, 0.70)",nodeL:"rgba(154, 62, 232, 0.60)"},zCleave:{g0:"#9c28ff",g1:"#f062ff",g2:"#6a12d8",glow:"#d454ff",ink:"#1a062c",whipD:"#f8d2ff",whipL:"#a838ff"}},thunder:{id:"thunder",label:"Thunder",aura:"volt",sfx:"cyan",pri:[.08,.9,.96],sec:[1,.76,.16],deep:[.05,.32,.56],hot:[1,.99,.88],ink:[.05,.18,.24],hex:{pri:"#24f0ff",sec:"#ffca2c",light:"#c2fcff",deep:"#0e4c86",darkInk:"#091826",sparks:["#24f0ff","#ffca2c","#98f8ff","#ffffff"],ring:"#b8fcff",ringOut:"#1698ff",boltMid:"#c4fbff",boltOut:"#1688ff",boltDark:"#38f2ff",slash:"#1698ff",slashMid:"#ffcf38",cubeRim:"#38f2ff",crest0:"#e2ffff",crest1:"#24dcff",crest2:"#0e58b8"},crystal:{f0D:"#9efcff",f0L:"#62e8ff",f1D:"#18a8f0",f1L:"#1084d8",f2D:"#0d4488",f2L:"#0a3670",f3D:"#07224d",f3L:"#051a3c",f4D:"#1c78c8",f4L:"#1462b0",f5D:"#fff6c4",f5L:"#ffe68c",t0D:"#ffffff",t0L:"#e6fcff",t1D:"#38dcff",t1L:"#18b4f0",t2D:"#0d4288",t2L:"#0a3674",glow:"#28f0ff",glint:"#9ef8ff",runeD:"rgba(196, 250, 255, 0.82)",runeL:"rgba(14, 124, 178, 0.68)",lineD:"rgba(92, 236, 255, 0.56)",lineL:"rgba(14, 148, 198, 0.48)",innerD:"rgba(255, 212, 92, 0.40)",innerL:"rgba(218, 148, 18, 0.38)",nodeD:"rgba(255, 224, 120, 0.78)",nodeL:"rgba(20, 148, 198, 0.65)"},zCleave:{g0:"#ff8c12",g1:"#ffd838",g2:"#ff5c10",glow:"#ffaa18",ink:"#1a0c04",whipD:"#fff6ba",whipL:"#ffae18"}},solar:{id:"solar",label:"Solar",aura:"solar",sfx:"solar",pri:[1,.22,.3],sec:[1,.72,.14],deep:[.48,.04,.14],hot:[1,.96,.84],ink:[.22,.04,.08],hex:{pri:"#ff3454",sec:"#ffbe2e",light:"#ffe0a8",deep:"#7a0c26",darkInk:"#240810",sparks:["#ff3454","#ffbe2e","#ff8c42","#ffffff"],ring:"#ffe0a8",ringOut:"#e8194a",boltMid:"#ffe294",boltOut:"#e8194a",boltDark:"#ff6438",slash:"#e8194a",slashMid:"#ffbe2e",cubeRim:"#ff7040",crest0:"#fff0b8",crest1:"#ff5a30",crest2:"#a80c30"},crystal:{f0D:"#ffcf70",f0L:"#ffb048",f1D:"#ff3856",f1L:"#e62044",f2D:"#8a0e2c",f2L:"#6e0a22",f3D:"#4a0618",f3L:"#3a0412",f4D:"#c81c40",f4L:"#a61432",f5D:"#fff0c2",f5L:"#ffe09a",t0D:"#fff6dc",t0L:"#ffedd0",t1D:"#ff5a3c",t1L:"#e83828",t2D:"#7a0a24",t2L:"#62081c",glow:"#ff4258",glint:"#ffd888",runeD:"rgba(255, 224, 174, 0.82)",runeL:"rgba(196, 32, 64, 0.66)",lineD:"rgba(255, 134, 112, 0.56)",lineL:"rgba(214, 42, 74, 0.48)",innerD:"rgba(255, 198, 78, 0.40)",innerL:"rgba(222, 128, 22, 0.36)",nodeD:"rgba(255, 218, 124, 0.78)",nodeL:"rgba(214, 42, 74, 0.64)"},zCleave:{g0:"#e8194a",g1:"#ffbe2e",g2:"#ff4a18",glow:"#ff5432",ink:"#22060c",whipD:"#ffe8a2",whipL:"#e82848"}}},ko=["arcane","thunder","solar"],So="arcane",Go=new Set;function Mo(){return Pt[So]||Pt.arcane}function Zt(ge){let e=Pt[ge]?ge:"arcane";So=e;let s=Pt[e];for(let t of Go)t(s,e);return s}var Eo={solar:{top:"#fffef2",mid:"#ffcf33",bot:"#ff2b55",stroke:"#171122",shadow:"#e5134d"},cyan:{top:"#ffffff",mid:"#78f2ff",bot:"#1e78ff",stroke:"#0c1830",shadow:"#1b85f0"},thunder:{top:"#ffffff",mid:"#ffdf5c",bot:"#18c8ff",stroke:"#0d162c",shadow:"#e89614"},spectral:{top:"#f4fffb",mid:"#3cf0b4",bot:"#7b4dff",stroke:"#151930",shadow:"#7b4dff"},arcane:{top:"#ffffff",mid:"#f08cff",bot:"#7822e8",stroke:"#160a2a",shadow:"#c434ff"},impact:{top:"#ffffff",mid:"#ffe478",bot:"#ff1f4a",stroke:"#110c1c",shadow:"#110c1c"},overdrive:{top:"#ffffff",mid:"#fff08a",bot:"#ff2442",stroke:"#120b1c",shadow:"#ff9618"}},qo=0;function To(ge,{x:e="50%",y:s="14%",palette:t="solar",size:r=30,tilt:p=-11,zIndex:i=20}={}){let k=Eo[t]||Eo.solar,u="sfx-g-"+ ++qo,f=[...ge],me=Math.max(130,f.length*r*1.12+56),ie=r*2.2,l=document.createElement("div");l.className="sfx-pop",Object.assign(l.style,{position:"absolute",left:typeof e=="number"?e+"px":e,top:typeof s=="number"?s+"px":s,width:me+"px",height:ie+"px",marginLeft:-me/2+"px",marginTop:-ie/2+"px",pointerEvents:"none",zIndex:String(i),transformOrigin:"50% 60%"});let v=f.map((le,G)=>{let R="\u30A1\u30A3\u30A5\u30A7\u30A9\u30C3\u30E3\u30E5\u30E7\u30FB".includes(le),we=le==="!"||le==="\uFF01",c=(G%2===0?-2:2.2)+(R?3.2:0)-(we?2.5:0),n=R?r*.78:we?r*1.16:r*(1+(G===0?.14:0));return`<tspan dx="${(G===0?0:-r*.05).toFixed(1)}" dy="${c.toFixed(1)}" font-size="${n.toFixed(1)}">${le}</tspan>`}).join(""),Y=me/2,_=ie*.62,pe=`font-family="'Noto Sans CJK JP Black', 'Noto Sans CJK JP', 'Noto Sans JP', 'Hiragino Kaku Gothic StdN', ui-sans-serif, system-ui, sans-serif" font-weight="900" font-style="italic" text-anchor="middle"`;return l.innerHTML=`<svg width="${me}" height="${ie}" viewBox="0 0 ${me} ${ie}" overflow="visible" aria-hidden="true">
    <defs>
      <linearGradient id="${u}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="${k.top}"/>
        <stop offset="50%" stop-color="${k.mid}"/>
        <stop offset="100%" stop-color="${k.bot}"/>
      </linearGradient>
    </defs>
    <g transform="translate(${Y}, ${_}) skewX(-12) rotate(${p})">
      <text x="5" y="6" ${pe} fill="${k.shadow}" stroke="${k.stroke}" stroke-width="${(r*.26).toFixed(1)}" stroke-linejoin="round" paint-order="stroke fill" opacity="0.94">${v}</text>
      <text x="0" y="0" ${pe} fill="url(#${u})" stroke="${k.stroke}" stroke-width="${(r*.22).toFixed(1)}" stroke-linejoin="round" paint-order="stroke fill">${v}</text>
    </g>
  </svg>`,l}function Co(ge,e,s={}){let{dur:t=780,scale:r=1}=s,p=To(e,s);ge.appendChild(p);let i=p.animate([{opacity:0,transform:`scale(${.35*r}, ${1.55*r}) translateY(10px)`},{opacity:1,transform:`scale(${1.18*r}, ${.88*r}) translateY(-4px)`,offset:.14},{opacity:1,transform:`scale(${.98*r}, ${1.03*r}) translate(-2px, -2px)`,offset:.28},{opacity:1,transform:`scale(${1.02*r}, ${.99*r}) translate(2px, -4px)`,offset:.48},{opacity:1,transform:`scale(${1*r}) translateY(-6px)`,offset:.72},{opacity:0,transform:`scale(${1.12*r}, ${.86*r}) translateY(-16px)`}],{duration:t,easing:"cubic-bezier(0.16, 1, 0.3, 1)",fill:"forwards"});return i.onfinish=()=>p.remove(),p}function Ao(ge,e,s={}){let{tremble:t=2.2,scale:r=1}=s,p=To(e,{zIndex:14,...s});ge.appendChild(p),p.animate([{opacity:0,transform:`scale(${.4*r}, ${1.5*r}) translateY(12px)`},{opacity:1,transform:`scale(${1.15*r}, ${.92*r}) translateY(-3px)`,offset:.55},{opacity:1,transform:`scale(${r}) translateY(0)`}],{duration:240,easing:"cubic-bezier(0.16, 1, 0.3, 1)",fill:"forwards"});let i=p.animate([{transform:`scale(${r}) translate(${-t}px, ${-t*.6}px)`},{transform:`scale(${r*1.04}) translate(${t}px, ${t*.5}px)`},{transform:`scale(${r*.99}) translate(${-t*.6}px, ${t*.7}px)`},{transform:`scale(${r*1.03}) translate(${t*.8}px, ${-t*.5}px)`}],{duration:190,iterations:1/0,delay:230,easing:"steps(2)"});return{el:p,remove(){i.cancel(),p.remove()}}}var Wo={lv1:"sounds/lv1-ignite.wav",lv2:"sounds/lv2-overclock.wav",lv3:"sounds/lv3-max.wav",lv3Alt:"sounds/lv3-max-alt.wav",aura:"sounds/aura-storm.wav",bolt1:"sounds/bolt-1.wav",bolt2:"sounds/bolt-2.wav",bolt3:"sounds/bolt-3.wav",flash:"sounds/flash-step.wav",beamDeadlock:"sounds/beam-deadlock.wav",beamSweep:"sounds/beam-sweep.wav",beamPush:"sounds/beam-push.wav",beamBreak:"sounds/beam-break.wav",beamBreakAlt:"sounds/beam-break-alt.wav",sealAwake:"sounds/seal-awake.wav",sealImplode:"sounds/seal-implode.wav",sealDetonate:"sounds/seal-detonate.wav",sealEmbers:"sounds/seal-embers.wav",toggleFlashStep:"sounds/toggle-flashstep.wav",toggleBoom:"sounds/toggle-boom.wav",toggleLock:"sounds/toggle-lock.wav",toggleOff:"sounds/toggle-off.wav",parryClang:"sounds/parry-clang.wav",parryCrush:"sounds/parry-crush.wav",parryChain:"sounds/parry-chain.wav",dropHover:"sounds/drop-hover.wav",dropImpact:"sounds/drop-impact.wav",dropVerify:"sounds/drop-verify.wav"},Jt=class{constructor(){this.ctx=null,this.muted=!1,this.noiseBuf=null,this.onEvent=null,this.buffers=new Map,this._loading=!1,this._boltIdx=0}_emit(e,...s){this.onEvent&&this.onEvent(e,...s)}_loadSamples(e){if(!(this._loading||!e||typeof fetch!="function")){this._loading=!0;for(let[s,t]of Object.entries(Wo))fetch(new URL(t.replace(/^sounds\//,""),this.base||new URL("sounds/",document.baseURI))).then(r=>r.ok?r.arrayBuffer():null).then(r=>r?e.decodeAudioData(r):null).then(r=>{r&&this.buffers.set(s,r)}).catch(()=>{})}}_playSample(e,{vol:s=.72,rate:t=1}={}){let r=this.ensure();if(!r)return!1;let p=this.buffers.get(e);if(!p)return!1;let i=r.createBufferSource();i.buffer=p,i.playbackRate.value=t;let k=r.createGain();return k.gain.value=s,i.connect(k).connect(r.destination),i.start(r.currentTime),!0}ensure(){if(this.muted)return null;if(!this.ctx){let e=window.AudioContext||window.webkitAudioContext;if(!e)return null;this.ctx=new e,this._loadSamples(this.ctx)}if(this.ctx.state==="suspended"&&this.ctx.resume().catch(()=>{}),!this.noiseBuf&&this.ctx){let e=this.ctx.sampleRate,s=this.ctx.createBuffer(1,e*1.2,e),t=s.getChannelData(0);for(let r=0;r<t.length;r++)t[r]=Math.random()*2-1;this.noiseBuf=s}return this.ctx}unleash(){if(this._emit("unleash"),this._playSample("lv3Alt",{vol:.72,rate:1.04}))return;let e=this.ensure();if(!e)return;let s=e.currentTime,t=e.createOscillator(),r=e.createGain();t.type="sawtooth",t.frequency.setValueAtTime(175,s),t.frequency.exponentialRampToValueAtTime(34,s+.34),r.gain.setValueAtTime(.28,s),r.gain.exponentialRampToValueAtTime(.001,s+.38);let p=e.createBiquadFilter();p.type="lowpass",p.frequency.setValueAtTime(420,s),t.connect(p).connect(r).connect(e.destination),t.start(s),t.stop(s+.4);let i=e.createBufferSource();i.buffer=this.noiseBuf;let k=e.createBiquadFilter();k.type="bandpass",k.frequency.setValueAtTime(1800,s),k.frequency.exponentialRampToValueAtTime(280,s+.25);let u=e.createGain();u.gain.setValueAtTime(.24,s),u.gain.exponentialRampToValueAtTime(.001,s+.28),i.connect(k).connect(u).connect(e.destination),i.start(s),i.stop(s+.3)}crackle(e=1){this._emit("crackle",e);let s=["bolt1","bolt2","bolt3"],t=s[this._boltIdx++%s.length];if(this._playSample(t,{vol:.36,rate:.94+Math.random()*.14*e}))return;let r=this.ensure();if(!r)return;let p=r.currentTime,i=r.createBufferSource();i.buffer=this.noiseBuf;let k=r.createBiquadFilter();k.type="bandpass",k.frequency.setValueAtTime(2400*e,p),k.Q.value=3.2;let u=r.createGain();u.gain.setValueAtTime(.08,p),u.gain.exponentialRampToValueAtTime(.001,p+.065),i.connect(k).connect(u).connect(r.destination),i.start(p),i.stop(p+.07)}beamSweep(e=1){this._emit("beamSweep",e),!this._playSample("beamSweep",{vol:.44,rate:.92+e*.16})&&this.crackle(e)}beamPush(){this._emit("beamPush"),!this._playSample("beamPush",{vol:.78})&&this.levelUp(2)}beamBreak(){this._emit("beamBreak"),!this._playSample("beamBreak",{vol:.92})&&this.levelUp(3)}sealAwake(){this._emit("sealAwake"),!this._playSample("sealAwake",{vol:.72})&&this.levelUp(1)}sealImplode(){this._emit("sealImplode"),!this._playSample("sealImplode",{vol:.78})&&this.sealPulse(.75)}sealDetonate(){this._emit("sealDetonate"),!this._playSample("sealDetonate",{vol:.94})&&this.unleash()}toggleFlashStep(){this._emit("toggleFlashStep"),!this._playSample("toggleFlashStep",{vol:.78})&&this.flashStep(!0)}toggleBoom(){this._emit("toggleBoom"),!this._playSample("toggleBoom",{vol:.88})&&this.levelUp(2)}toggleOff(){this._emit("toggleOff"),!this._playSample("toggleOff",{vol:.72})&&this.flashStep(!1)}parryClang(){this._emit("parryClang"),!this._playSample("parryClang",{vol:.84})&&this.crackle(1.5)}parryCrush(){this._emit("parryCrush"),!this._playSample("parryCrush",{vol:.9})&&this.shatter()}parryChain(){this._emit("parryChain"),!this._playSample("parryChain",{vol:.94})&&this.levelUp(3)}dropHover(){this._emit("dropHover"),!this._playSample("dropHover",{vol:.78})&&this.sealImplode()}dropImpact(){this._emit("dropImpact"),!this._playSample("dropImpact",{vol:.95})&&this.unleash()}dropVerify(){this._emit("dropVerify"),!this._playSample("dropVerify",{vol:.86})&&this.parryClang()}levelUp(e){if(this._emit("levelUp",e),e===1&&this._playSample("lv1",{vol:.72})||e===2&&this._playSample("lv2",{vol:.8})||e===3&&this._playSample("lv3",{vol:.9}))return;let s=this.ensure();if(!s)return;let t=s.currentTime;(e===1?[523.25,659.25]:e===2?[659.25,880]:[587.33,880,1174.66,1760]).forEach((p,i)=>{let k=s.createOscillator(),u=s.createGain();k.type=e===3?"triangle":"sine",k.frequency.setValueAtTime(p,t+i*.035),e===3&&k.frequency.exponentialRampToValueAtTime(p*1.015,t+.45),u.gain.setValueAtTime(e===3?.12:.09,t+i*.035),u.gain.exponentialRampToValueAtTime(.001,t+(e===3?.55:.22)+i*.035),k.connect(u).connect(s.destination),k.start(t+i*.035),k.stop(t+.65)}),e===3&&this.unleash()}shatter(){let e=this.ensure();if(!e)return;let s=e.currentTime;[1920,2640,3380,4120].forEach((t,r)=>{let p=e.createOscillator(),i=e.createGain();p.type="sine",p.frequency.setValueAtTime(t,s+r*.018),p.frequency.exponentialRampToValueAtTime(t*.72,s+.18+r*.018),i.gain.setValueAtTime(.07,s+r*.018),i.gain.exponentialRampToValueAtTime(.001,s+.2+r*.018),p.connect(i).connect(e.destination),p.start(s+r*.018),p.stop(s+.24)}),this.slash(1.15)}puff(){let e=this.ensure();if(!e)return;let s=e.currentTime,t=e.createBufferSource();t.buffer=this.noiseBuf;let r=e.createBiquadFilter();r.type="lowpass",r.frequency.setValueAtTime(900,s),r.frequency.exponentialRampToValueAtTime(220,s+.22);let p=e.createGain();p.gain.setValueAtTime(.11,s),p.gain.exponentialRampToValueAtTime(.001,s+.24),t.connect(r).connect(p).connect(e.destination),t.start(s),t.stop(s+.25)}flashStep(e){if(this._emit("flashStep",e),this._playSample("flash",{vol:.72,rate:e?1.04:.92}))return;let s=this.ensure();if(!s)return;let t=s.currentTime,r=s.createOscillator(),p=s.createGain();r.type="sine",r.frequency.setValueAtTime(e?540:1280,t),r.frequency.exponentialRampToValueAtTime(e?1960:420,t+.085),p.gain.setValueAtTime(.13,t),p.gain.exponentialRampToValueAtTime(.001,t+.11),r.connect(p).connect(s.destination),r.start(t),r.stop(t+.12),this.crackle(1.4)}slash(e=1){let s=this.ensure();if(!s)return;let t=s.currentTime,r=s.createBufferSource();r.buffer=this.noiseBuf;let p=s.createBiquadFilter();p.type="bandpass",p.Q.value=2.4,p.frequency.setValueAtTime(3600*e,t),p.frequency.exponentialRampToValueAtTime(620*e,t+.14);let i=s.createGain();i.gain.setValueAtTime(.16,t),i.gain.exponentialRampToValueAtTime(.001,t+.16),r.connect(p).connect(i).connect(s.destination),r.start(t),r.stop(t+.18)}homing(){let e=this.ensure();if(!e)return;let s=e.currentTime,t=e.createOscillator(),r=e.createGain();t.type="triangle",t.frequency.setValueAtTime(920,s),t.frequency.exponentialRampToValueAtTime(1640,s+.24),r.gain.setValueAtTime(.08,s),r.gain.exponentialRampToValueAtTime(.001,s+.27),t.connect(r).connect(e.destination),t.start(s),t.stop(s+.28)}jab(){let e=this.ensure();if(!e)return;let s=e.currentTime,t=e.createOscillator(),r=e.createGain();t.type="triangle",t.frequency.setValueAtTime(480+Math.random()*240,s),t.frequency.exponentialRampToValueAtTime(160,s+.04),r.gain.setValueAtTime(.06,s),r.gain.exponentialRampToValueAtTime(.001,s+.045),t.connect(r).connect(e.destination),t.start(s),t.stop(s+.05)}sealPulse(e){let s=this.ensure();if(!s)return;let t=s.currentTime,r=s.createOscillator(),p=s.createGain();r.type="sine";let i=220+e*540;r.frequency.setValueAtTime(i,t),r.frequency.exponentialRampToValueAtTime(i*1.18,t+.09),p.gain.setValueAtTime(.06+e*.05,t),p.gain.exponentialRampToValueAtTime(.001,t+.11),r.connect(p).connect(s.destination),r.start(t),r.stop(t+.12)}cutIn(){let e=this.ensure();if(!e)return;let s=e.currentTime;[440,659.25,1108.73,1760].forEach((t,r)=>{let p=e.createOscillator(),i=e.createGain();p.type="sawtooth";let k=e.createBiquadFilter();k.type="lowpass",k.frequency.value=2600,p.frequency.setValueAtTime(t,s+r*.015),i.gain.setValueAtTime(.055,s+r*.015),i.gain.exponentialRampToValueAtTime(.001,s+.34),p.connect(k).connect(i).connect(e.destination),p.start(s+r*.015),p.stop(s+.36)})}elementShift(e="arcane"){this._emit("elementShift",e);let s=this.ensure();if(!s)return;let t=s.currentTime;if(e==="thunder"){let i=s.createOscillator(),k=s.createGain();i.type="sawtooth";let u=s.createBiquadFilter();u.type="bandpass",u.Q.value=3.2,u.frequency.setValueAtTime(2800,t),u.frequency.exponentialRampToValueAtTime(720,t+.14),i.frequency.setValueAtTime(2180,t),i.frequency.exponentialRampToValueAtTime(340,t+.09),i.frequency.exponentialRampToValueAtTime(1640,t+.22),k.gain.setValueAtTime(.14,t),k.gain.exponentialRampToValueAtTime(.001,t+.26),i.connect(u).connect(k).connect(s.destination),i.start(t),i.stop(t+.28),this.crackle(1.65),setTimeout(()=>this.crackle(1.25),70);return}if(e==="solar"){let i=s.createBufferSource();i.buffer=this.noiseBuf;let k=s.createBiquadFilter();k.type="bandpass",k.Q.value=1.6,k.frequency.setValueAtTime(340,t),k.frequency.exponentialRampToValueAtTime(2150,t+.14),k.frequency.exponentialRampToValueAtTime(520,t+.42);let u=s.createGain();u.gain.setValueAtTime(.001,t),u.gain.linearRampToValueAtTime(.22,t+.07),u.gain.exponentialRampToValueAtTime(.001,t+.44),i.connect(k).connect(u).connect(s.destination),i.start(t),i.stop(t+.46);let f=s.createOscillator(),me=s.createGain();f.type="sine",f.frequency.setValueAtTime(132,t),f.frequency.exponentialRampToValueAtTime(42,t+.3),me.gain.setValueAtTime(.26,t),me.gain.exponentialRampToValueAtTime(.001,t+.34),f.connect(me).connect(s.destination),f.start(t),f.stop(t+.36);return}[587.33,880,1318.51,1760].forEach((i,k)=>{let u=s.createOscillator(),f=s.createGain();u.type=k%2===0?"sine":"triangle",u.frequency.setValueAtTime(i*.996,t+k*.022),u.frequency.exponentialRampToValueAtTime(i*1.012,t+.36),f.gain.setValueAtTime(.001,t+k*.022),f.gain.linearRampToValueAtTime(.068-k*.01,t+k*.022+.035),f.gain.exponentialRampToValueAtTime(.001,t+.44),u.connect(f).connect(s.destination),u.start(t+k*.022),u.stop(t+.46)});let r=s.createOscillator(),p=s.createGain();r.type="sine",r.frequency.setValueAtTime(155,t),r.frequency.exponentialRampToValueAtTime(56,t+.32),p.gain.setValueAtTime(.18,t),p.gain.exponentialRampToValueAtTime(.001,t+.36),r.connect(p).connect(s.destination),r.start(t),r.stop(t+.38)}comboTick(e=1){let s=this.ensure();if(!s)return;let t=s.currentTime,r=[0,2,4,7,9,12,14,16,19,21,24],p=r[Math.min(r.length-1,Math.max(0,(e-1)%r.length))],i=e>11?1.25:1,k=440*Math.pow(2,p/12)*i,u=s.createOscillator(),f=s.createGain();if(u.type="triangle",u.frequency.setValueAtTime(k,t),u.frequency.exponentialRampToValueAtTime(k*1.12,t+.055),f.gain.setValueAtTime(.075,t),f.gain.exponentialRampToValueAtTime(.001,t+.085),u.connect(f).connect(s.destination),u.start(t),u.stop(t+.095),e>0&&e%5===0){let me=s.createOscillator(),ie=s.createGain();me.type="sine",me.frequency.setValueAtTime(k*2,t),ie.gain.setValueAtTime(.055,t),ie.gain.exponentialRampToValueAtTime(.001,t+.16),me.connect(ie).connect(s.destination),me.start(t),me.stop(t+.18)}}},Tt=new Jt;var Qt=`/* Aura Clash UI: the stylesheet every control's shadow root adopts.
   Made once from the original showcase page. .ac-body stands in for the page's <body>, so
   ".ac-body.dark" is Midnight theme and ".ac-body[data-el=thunder]" is the Thunder element. */
:host { display: block; position: relative; }
:host([hidden]) { display: none; }
.ac-body {
  font: 15px/1.45 ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, "Noto Sans JP", sans-serif;
  color: var(--ink);
  -webkit-font-smoothing: antialiased;
}
.ac-body *, .ac-body *::before, .ac-body *::after { box-sizing: border-box; }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.ac-body {
    --bg: #f6f1e7;
    --bg-grid: rgba(23, 18, 31, 0.035);
    --surface: #ffffff;
    --surface-sub: #efe8da;
    --ink: #17121f;
    --muted: #686074;
    --line: rgba(23, 18, 31, 0.14);
    --crimson: #e8194a;
    --gold: #ffbe2e;
    --gold-hi: #ffe98a;
    --cyan: #1fc8f0;
    --violet: #7b4dff;
    --emerald: #14d898;
    --pill-bg: #171c36;
    --shadow-ink: #17121f;
  }

  .ac-body.dark {
    --bg: #0b0d17;
    --bg-grid: rgba(145, 165, 255, 0.04);
    --surface: #15192b;
    --surface-sub: #101322;
    --ink: #f4f2fc;
    --muted: #9894b2;
    --line: rgba(255, 255, 255, 0.12);
    --pill-bg: #0d1020;
    --shadow-ink: #05060c;
  }

  * { box-sizing: border-box; }

  /* Header */

  /* Main showcase grid */

  .cell {
    position: relative;
    padding: 18px 0 16px;
    min-height: 340px;
    display: flex;
    flex-direction: column;
  }
  .cell.hot { z-index: 6; }
  .cell-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 12px;
  }
  .cell h2 {
    margin: 0;
    font-size: 14px;
    font-weight: 800;
    color: var(--ink);
  }
  .cell .move-tag {
    font-size: 11.5px;
    font-weight: 700;
    color: var(--muted);
    letter-spacing: 0.02em;
  }
  .stage {
    position: relative;
    flex: 1;
    display: grid;
    place-items: center;
    min-height: 245px;
  }
  .line {
    margin: 4px 0 0;
    min-height: 2.85em;
    line-height: 1.4;
    font-size: 13.5px;
    color: var(--muted);
    text-align: center;
  }

  /* =====================================================================
     01 \xB7 PRIMARY BUTTON (UNLEASH \u2014 FINISHING IMPACT FLASH)
     ===================================================================== */
  .unleash {
    position: relative;
    z-index: 3;
    font: inherit;
    font-size: 22px;
    font-weight: 900;
    font-style: italic;
    letter-spacing: 0.03em;
    color: #fff;
    background: linear-gradient(180deg, #ff335f 0%, #e5134d 58%, #bd0b3d 100%);
    border: 3px solid var(--shadow-ink);
    border-radius: 14px;
    padding: 14px 40px;
    box-shadow: 0 6px 0 var(--shadow-ink), inset 0 3px 0 rgba(255, 255, 255, 0.34), inset 0 -5px 0 rgba(0, 0, 0, 0.2);
    cursor: pointer;
    overflow: hidden;
    user-select: none;
    transition: transform 95ms cubic-bezier(.2, 1.6, .4, 1), box-shadow 95ms ease;
  }
  .unleash::after {
    content: "";
    position: absolute;
    inset: 0;
    background: linear-gradient(112deg, transparent 20%, rgba(255,255,255,0.45) 48%, transparent 70%);
    transform: translateX(-130%);
    pointer-events: none;
  }
  .unleash.sheen::after {
    animation: btn-sheen 420ms ease-out forwards;
  }
  @keyframes btn-sheen {
    from { transform: translateX(-120%); }
    to   { transform: translateX(130%); }
  }
  .unleash.down {
    transform: translateY(5px) scale(1.06, 0.91);
    box-shadow: 0 1px 0 var(--shadow-ink), inset 0 -4px 0 rgba(0, 0, 0, 0.25);
  }
  .unleash.rebound {
    transform: translateY(-3px) scale(0.97, 1.05);
  }
  .unleash:focus-visible { outline: 3px solid var(--cyan); outline-offset: 5px; }

  /* =====================================================================
     02 \xB7 SLIDER (CONCEPT A \xB7 ESCALATING DUAL ENERGY BEAM CLASH)
     ===================================================================== */
  .clash-wrap {
    position: relative;
    width: min(440px, 88vw);
    display: flex;
    flex-direction: column;
    align-items: center;
  }
  .clash {
    position: relative;
    width: 100%;
    height: 196px;
    user-select: none;
  }
  .clash .rail {
    position: absolute;
    left: 16px;
    right: 16px;
    top: 98px;
    height: 28px;
    border: 3px solid var(--shadow-ink);
    border-radius: 999px;
    background: var(--pill-bg);
    box-shadow: 0 4.5px 0 var(--shadow-ink);
    z-index: 3;
    transition: box-shadow 160ms ease, border-color 160ms ease;
  }
  .ac-body.dark .clash .rail {
    border-color: rgba(255, 255, 255, 0.28);
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.7);
  }
  .clash.ovp-cyan .rail {
    border-color: #78f2ff;
    box-shadow: 0 0 0 2.5px var(--shadow-ink), 0 4.5px 0 var(--shadow-ink), 0 0 26px rgba(40, 224, 255, 0.72);
    animation: clash-hum 0.10s steps(2) infinite;
  }
  .clash.ovp-red .rail {
    border-color: #ffe588;
    box-shadow: 0 0 0 2.5px var(--shadow-ink), 0 4.5px 0 var(--shadow-ink), 0 0 26px rgba(255, 148, 24, 0.75);
    animation: clash-hum 0.10s steps(2) infinite;
  }
  .clash.brk-cyan .rail {
    border-color: #ffffff;
    box-shadow: 0 0 0 3px var(--shadow-ink), 0 5px 0 var(--shadow-ink), 0 0 38px rgba(56, 228, 255, 0.96), 0 0 72px rgba(255, 200, 46, 0.65);
    animation: clash-hum-max 0.065s steps(2) infinite;
  }
  .clash.brk-red .rail {
    border-color: #ffffff;
    box-shadow: 0 0 0 3px var(--shadow-ink), 0 5px 0 var(--shadow-ink), 0 0 38px rgba(255, 190, 46, 0.96), 0 0 72px rgba(232, 25, 74, 0.75);
    animation: clash-hum-max 0.065s steps(2) infinite;
  }
  @keyframes clash-hum {
    0%   { transform: translate(-0.8px, -0.5px); }
    50%  { transform: translate(0.9px, 0.5px); }
    100% { transform: translate(-0.4px, 0.6px); }
  }
  @keyframes clash-hum-max {
    0%   { transform: translate(-1.9px, -1.1px) scale(1.005, 0.995); }
    50%  { transform: translate(1.9px, 1.1px) scale(0.995, 1.006); }
    100% { transform: translate(-1.0px, 1.2px) scale(1.004, 0.996); }
  }
  .clash .thumb {
    position: absolute;
    top: 89px;
    left: 50%;
    width: 15px;
    height: 46px;
    margin-left: -7.5px;
    border-radius: 8px;
    background: linear-gradient(180deg, #323c6e 0%, #171c36 55%, #0c1022 100%);
    border: 3px solid var(--shadow-ink);
    box-shadow: 0 3px 0 var(--shadow-ink), inset 0 2px 0 rgba(255, 255, 255, 0.28);
    z-index: 6;
    pointer-events: none;
    transition: opacity 140ms ease, border-color 140ms ease, box-shadow 140ms ease;
  }
  .ac-body.dark .clash .thumb {
    border-color: rgba(255, 255, 255, 0.45);
    box-shadow: 0 0 12px rgba(56, 228, 255, 0.45);
  }
  .clash.brk-cyan .thumb,
  .clash.brk-red .thumb {
    opacity: 0;
  }
  .clash .val {
    position: absolute;
    z-index: 16;
    top: 28px;
    font-family: "Noto Sans CJK JP Black", "Noto Sans CJK JP", ui-sans-serif, system-ui, sans-serif;
    font-weight: 900;
    font-style: italic;
    font-size: 16px;
    letter-spacing: 0.02em;
    background: var(--surface);
    color: var(--ink);
    border: 2.5px solid var(--shadow-ink);
    border-radius: 9px;
    padding: 2px 10px;
    transform: translateX(-50%) skewX(-10deg);
    box-shadow: 3px 3px 0 var(--cyan);
    pointer-events: none;
    white-space: nowrap;
    transition: box-shadow 120ms ease, background-color 140ms ease, color 140ms ease, font-size 140ms ease;
  }
  .clash .val.red-lead { box-shadow: 3px 3px 0 var(--crimson); }
  .clash.brk-cyan .val,
  .clash.brk-red .val {
    font-size: 20px;
    background: #17121f;
    color: #fff6b8;
    border-color: #ffffff;
    box-shadow: 3px 3px 0 var(--crimson), 0 0 22px rgba(255, 200, 46, 0.9);
  }
  .clash.brk-cyan .val {
    box-shadow: 3px 3px 0 #24dcff, 0 0 24px rgba(56, 228, 255, 0.95);
  }
  .clash input[type="range"] {
    position: absolute;
    left: 6px;
    right: 6px;
    top: 72px;
    height: 78px;
    width: calc(100% - 12px);
    margin: 0;
    opacity: 0;
    cursor: ew-resize;
    touch-action: pan-y;
    z-index: 14;
  }
  .clash:focus-within .rail { outline: 3px solid var(--cyan); outline-offset: 5px; }
  .clash-chips {
    position: relative;
    display: flex;
    gap: 6px;
    margin-top: 2px;
    z-index: 12;
  }

  /* =====================================================================
     03 \xB7 LOADING BAR (SUPER METER \xB7 LV.0 \u2192 LV.3)
     ===================================================================== */
  .meter-wrap {
    position: relative;
    width: min(440px, 88vw);
    display: flex;
    flex-direction: column;
    align-items: center;
  }
  .meter {
    position: relative;
    width: 100%;
    height: 220px;
    cursor: pointer;
    user-select: none;
  }
  .meter:focus-visible { outline: 3px solid var(--cyan); outline-offset: 6px; border-radius: 12px; }
  .meter .lv {
    position: absolute;
    left: 6px;
    top: 74px;
    font-family: "Noto Sans CJK JP Black", "Noto Sans CJK JP", "Noto Sans JP", ui-sans-serif, system-ui, sans-serif;
    font-weight: 900;
    font-style: italic;
    font-size: 21px;
    letter-spacing: 0.03em;
    z-index: 11;
    transform-origin: left center;
    paint-order: stroke fill;
    -webkit-text-stroke: 4px var(--bg);
    transition: transform 140ms cubic-bezier(.2, 1.7, .4, 1), color 140ms;
  }
  .meter.l1 .lv {
    font-size: 22px;
    color: #fff2b2;
    -webkit-text-stroke: 4.5px #17121f;
    text-shadow: 2px 2px 0 #d95d00;
  }
  .meter.l2 .lv {
    font-size: 25px;
    color: #fff2a8;
    -webkit-text-stroke: 5px #17121f;
    text-shadow: 2.5px 2.5px 0 #e8194a, 0 0 16px rgba(255, 165, 24, 0.9);
    animation: lv2-pulse 0.32s ease-in-out infinite alternate;
  }
  @keyframes lv2-pulse {
    from { transform: scale(1.0) rotate(-2deg); }
    to   { transform: scale(1.07) rotate(-4.5deg); }
  }
  .meter.l3 .lv {
    font-size: 28px;
    color: #fff8cc;
    -webkit-text-stroke: 6px #17121f;
    text-shadow: 3px 3px 0 #e8194a, 0 0 24px rgba(255, 200, 60, 1), 0 0 44px rgba(56, 228, 255, 0.8);
    animation: lv3-pulse 0.19s ease-in-out infinite alternate;
  }
  @keyframes lv3-pulse {
    from { transform: scale(1.0) rotate(-3deg); }
    to   { transform: scale(1.13) rotate(-6deg); }
  }
  .meter .lv.pop { transform: scale(1.52) rotate(-8deg); }

  .meter .pill {
    position: absolute;
    left: 0;
    right: 0;
    top: 140px;
    height: 36px;
    border: 3px solid var(--shadow-ink);
    border-radius: 18px;
    background: var(--pill-bg);
    overflow: hidden;
    z-index: 3;
    box-shadow: 0 4.5px 0 var(--shadow-ink);
    transition: box-shadow 180ms ease, right 260ms cubic-bezier(.2, 1.2, .35, 1);
  }
  .meter.has-dragon .pill {
    right: 112px;
  }
  .chip.active {
    border-color: var(--crimson);
    color: var(--crimson);
    background: rgba(232, 25, 74, 0.08);
  }
  .ac-body.dark .chip.active {
    border-color: var(--gold);
    color: var(--gold);
    background: rgba(255, 190, 46, 0.12);
  }
  .ac-body.dark .meter .pill {
    border-color: rgba(255, 255, 255, 0.25);
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.65);
  }
  .meter.l2 .pill {
    border-color: #ffe588;
    box-shadow:
      0 0 0 2.5px var(--shadow-ink),
      0 4.5px 0 var(--shadow-ink),
      0 0 24px rgba(255, 148, 24, 0.72),
      0 0 44px rgba(232, 25, 74, 0.38);
    animation: pill-hum-l2 0.11s steps(2) infinite;
  }
  @keyframes pill-hum-l2 {
    0%   { transform: translate(-0.9px, -0.5px); }
    50%  { transform: translate(0.9px, 0.5px); }
    100% { transform: translate(-0.4px, 0.6px); }
  }
  .meter.l3 .pill {
    border-color: #ffffff;
    box-shadow:
      0 0 0 3px var(--shadow-ink),
      0 5px 0 var(--shadow-ink),
      0 0 36px rgba(255, 200, 46, 0.98),
      0 0 68px rgba(232, 25, 74, 0.72),
      0 0 96px rgba(56, 228, 255, 0.45);
    animation: pill-hum 0.065s steps(2) infinite;
  }
  @keyframes pill-hum {
    0%   { transform: translate(-2.0px, -1.2px) scale(1.006, 0.994); }
    50%  { transform: translate(2.0px, 1.1px) scale(0.995, 1.008); }
    100% { transform: translate(-1.1px, 1.4px) scale(1.004, 0.996); }
  }

  .meter .fill {
    position: absolute;
    left: 0;
    top: 0;
    bottom: 0;
    width: 0%;
    border-right: 2.5px solid var(--shadow-ink);
    background:
      linear-gradient(108deg, transparent 0 38%, rgba(255, 255, 255, 0.65) 47%, rgba(255, 255, 255, 0) 56%) 0 0 / 160px 100% repeat-x,
      linear-gradient(180deg, #fff09e 0%, #ffc42c 44%, #f2880a 100%);
    box-shadow: inset 0 6px 0 rgba(255, 255, 230, 0.62), inset 0 -5px 0 rgba(205, 74, 0, 0.45);
    animation: meter-sheen 1.1s linear infinite;
  }
  @keyframes meter-sheen {
    from { background-position: 0 0, 0 0; }
    to   { background-position: 160px 0, 0 0; }
  }
  .meter.l2 .fill {
    background:
      linear-gradient(108deg, transparent 0 34%, rgba(255, 255, 255, 0.78) 46%, rgba(255, 255, 255, 0) 58%) 0 0 / 135px 100% repeat-x,
      linear-gradient(180deg, #fff7c2 0%, #ffd23a 42%, #ff7d14 100%);
  }
  .meter.l3 .fill {
    border-right: 0;
    background:
      linear-gradient(108deg, transparent 0 30%, rgba(255, 255, 255, 0.9) 45%, rgba(255, 255, 255, 0) 58%) 0 0 / 110px 100% repeat-x,
      linear-gradient(180deg, #ffffff 0%, #ffef8a 34%, #ffaa1e 76%, #ff4e26 100%);
    animation-duration: 0.65s;
  }
  .meter .seg {
    position: absolute;
    top: 0;
    bottom: 0;
    width: 2.5px;
    background: var(--shadow-ink);
    opacity: 0.6;
    z-index: 2;
  }
  .meter .num {
    position: absolute;
    top: 50%;
    transform: translate(-50%, -50%);
    font-size: 13px;
    font-weight: 900;
    font-style: italic;
    color: #eef0ff;
    mix-blend-mode: difference;
    z-index: 3;
    pointer-events: none;
  }
  .meter-chips {
    position: relative;
    display: flex;
    gap: 6px;
    margin-top: 2px;
    z-index: 12;
  }
  .chip {
    font: inherit;
    font-size: 11px;
    font-weight: 800;
    padding: 3px 9px;
    border-radius: 999px;
    border: 2px solid var(--line);
    background: var(--surface);
    color: var(--muted);
    cursor: pointer;
    transition: border-color 140ms, color 140ms, transform 90ms;
  }
  .chip:hover { border-color: var(--ink); color: var(--ink); transform: translateY(-1px); }

  /* =====================================================================
     04 \xB7 CHECKBOXES (CONCEPT F \xB7 PERFECT PARRY / GUARD CRUSH / 3x CHAIN)
     ===================================================================== */
  .parry-wrap {
    position: relative;
    width: min(372px, 86vw);
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 34px 18px 18px;
  }
  .parry-list {
    position: relative;
    z-index: 4;
    width: 100%;
    display: flex;
    flex-direction: column;
    gap: 11px;
  }
  .parry-row {
    position: relative;
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 10px 16px 10px 12px;
    border-radius: 14px;
    background: linear-gradient(180deg, #1b243f 0%, #101628 100%);
    border: 2.5px solid #0b0e18;
    box-shadow: 0 4px 0 rgba(14, 10, 24, 0.85), inset 0 1px 0 rgba(160, 210, 255, 0.16);
    color: #eef5ff;
    cursor: pointer;
    user-select: none;
    transition: transform 130ms cubic-bezier(.2, 1.6, .4, 1), border-color 180ms, box-shadow 180ms;
  }
  .ac-body.dark .parry-row {
    background: linear-gradient(180deg, #19213c 0%, #0d1224 100%);
    border-color: rgba(118, 178, 255, 0.28);
    box-shadow: 0 8px 22px rgba(0, 0, 0, 0.55), inset 0 1px 0 rgba(180, 232, 255, 0.18);
  }
  .parry-row:hover {
    border-color: #38e4ff;
    box-shadow: 0 4px 0 rgba(14, 10, 24, 0.85), 0 0 16px rgba(56, 228, 255, 0.35);
  }
  .parry-row.checked {
    border-color: #38e4ff;
    box-shadow: 0 4px 0 rgba(14, 10, 24, 0.85), 0 0 18px rgba(56, 228, 255, 0.32), inset 0 0 18px rgba(56, 228, 255, 0.12);
  }
  .parry-row.crushed.checked {
    border-color: #ffcf38;
    box-shadow: 0 4px 0 rgba(14, 10, 24, 0.85), 0 0 20px rgba(255, 207, 56, 0.38), inset 0 0 18px rgba(255, 190, 46, 0.14);
  }
  .parry-row.chained {
    border-color: #ffe278;
    box-shadow: 0 4px 0 rgba(14, 10, 24, 0.85), 0 0 24px rgba(56, 228, 255, 0.45), 0 0 12px rgba(255, 207, 56, 0.42);
  }
  .parry-row input { position: absolute; opacity: 0; width: 1px; height: 1px; }
  .parry-row .box {
    position: relative;
    z-index: 4;
    width: 30px;
    height: 30px;
    border-radius: 8px;
    border: 2.5px solid rgba(118, 220, 255, 0.62);
    background: #0b1020;
    box-shadow: inset 0 2px 6px rgba(0, 0, 0, 0.7);
    flex: none;
    transition: transform 130ms cubic-bezier(.2, 1.7, .4, 1), border-color 160ms, background-color 160ms, box-shadow 160ms;
  }
  .parry-row .box.on {
    background: #102438;
    border-color: #58ecff;
    box-shadow: 0 0 14px rgba(56, 228, 255, 0.65), inset 0 0 10px rgba(56, 228, 255, 0.25);
  }
  .parry-row.crushed .box.on {
    background: #221c14;
    border-color: #ffcf38;
    box-shadow: 0 0 16px rgba(255, 207, 56, 0.72), inset 0 0 10px rgba(255, 207, 56, 0.28);
  }
  .parry-row .box.punch { transform: scale(1.28) rotate(-5deg); }
  .parry-row input:focus-visible + .box { outline: 3px solid var(--cyan); outline-offset: 4px; }
  .parry-row .box svg {
    position: absolute;
    left: -7px;
    top: -12px;
    width: 44px;
    height: 44px;
    overflow: visible;
    pointer-events: none;
    filter: drop-shadow(0 0 6px rgba(56, 232, 255, 0.75));
  }
  .parry-row.crushed .box svg {
    left: -9px;
    top: -16px;
    width: 52px;
    height: 52px;
    filter: drop-shadow(0 0 8px rgba(255, 207, 56, 0.85)) drop-shadow(0 0 14px rgba(232, 25, 74, 0.55));
  }
  .parry-row .box path {
    fill: none;
    stroke-linecap: round;
    stroke-linejoin: round;
    stroke-dasharray: 76;
    stroke-dashoffset: 76;
  }
  .parry-row .box .ink  { stroke: #0d0a16; stroke-width: 9.2; }
  .parry-row .box .hot  { stroke: #24dcff; stroke-width: 5.8; }
  .parry-row .box .core { stroke: #f2ffff; stroke-width: 2.2; }
  .parry-row.crushed .box .hot  { stroke: #ffbe2e; stroke-width: 6.4; }
  .parry-row.crushed .box .core { stroke: #fffde6; stroke-width: 2.6; }
  .parry-row .word {
    position: relative;
    z-index: 3;
    font-size: 16.5px;
    font-weight: 800;
    letter-spacing: -0.005em;
    color: #f3f7ff;
    white-space: nowrap;
  }
  .parry-row.checked .word {
    color: #ffffff;
    text-shadow: 0 0 10px rgba(88, 236, 255, 0.35);
  }
  .parry-tag {
    margin-left: auto;
    font-size: 10px;
    font-weight: 900;
    letter-spacing: 0.11em;
    text-transform: uppercase;
    padding: 3px 8px;
    border-radius: 999px;
    opacity: 0;
    transform: scale(0.75) translateX(6px);
    transition: opacity 140ms ease, transform 180ms cubic-bezier(.2, 1.8, .4, 1);
    pointer-events: none;
    white-space: nowrap;
  }
  .parry-tag.show { opacity: 1; transform: scale(1) translateX(0); }
  .parry-tag.t-parry {
    background: linear-gradient(135deg, #18d4ff, #2660ff);
    color: #ffffff;
    border: 1.5px solid #0b0e18;
    box-shadow: 0 0 12px rgba(36, 220, 255, 0.65);
  }
  .parry-tag.t-crush {
    background: linear-gradient(135deg, #ffbe2e, #e8194a);
    color: #ffffff;
    border: 1.5px solid #0b0e18;
    box-shadow: 0 0 14px rgba(255, 160, 32, 0.7);
  }
  .parry-tag.t-chain {
    background: linear-gradient(135deg, #ffe268, #24dcff);
    color: #0b0e18;
    border: 1.5px solid #0b0e18;
    box-shadow: 0 0 16px rgba(255, 224, 104, 0.78);
  }
  .all-clear-pill {
    position: absolute;
    top: -6px;
    right: 12px;
    z-index: 14;
    padding: 5px 13px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 900;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    background: linear-gradient(135deg, #fff4a8 0%, #ffbe2e 48%, #24dcff 100%);
    color: #0d0c18;
    border: 2.5px solid #0e0b18;
    box-shadow: 0 4px 18px rgba(255, 196, 46, 0.62), 0 0 18px rgba(36, 220, 255, 0.55);
    opacity: 0;
    transform: scale(0.6) rotate(-4deg);
    pointer-events: none;
    transition: opacity 180ms ease, transform 240ms cubic-bezier(.2, 1.85, .4, 1);
  }
  .all-clear-pill.show { opacity: 1; transform: scale(1) rotate(-3deg); }
  .parry-chips {
    position: relative;
    z-index: 8;
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 6px;
    margin-top: 16px;
  }

  /* =====================================================================
     05 \xB7 TOGGLE SWITCH (CONCEPT E \xB7 FLASH-STEP & SONIC BOOM)
     ===================================================================== */
  .tp-wrap {
    position: relative;
    width: min(360px, 86vw);
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 36px 24px 16px;
  }
  .tp-row {
    position: relative;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 10px;
    padding: 28px 54px;
  }
  .tp-cap {
    position: relative;
    z-index: 5;
    font-size: 12px;
    font-weight: 900;
    letter-spacing: 0.20em;
    text-transform: uppercase;
    color: var(--ink);
    opacity: 0.72;
    transition: color 180ms, opacity 180ms, text-shadow 180ms;
  }
  .ac-body.dark .tp-cap { color: #b8c6ea; }
  .tp-row.on .tp-cap {
    opacity: 0;
  }
  .tp-row.dashing .tp-cap {
    opacity: 0.85;
    transform: translateY(0);
    color: #1698d8;
  }
  .ac-body.dark .tp-row.dashing .tp-cap {
    color: #66f0ff;
    text-shadow: 0 0 12px rgba(56, 232, 255, 0.65);
  }
  .tp {
    position: relative;
    z-index: 4;
    width: 148px;
    height: 68px;
    border-radius: 999px;
    border: 2.5px solid #161d36;
    background: linear-gradient(180deg, #19213c 0%, #0d1224 100%);
    box-shadow: inset 0 2px 8px rgba(0, 0, 0, 0.72), inset 0 -1.5px 0 rgba(130, 185, 255, 0.16);
    cursor: pointer;
    padding: 0;
    transition: background 160ms ease, border-color 160ms ease, box-shadow 160ms ease;
  }
  .ac-body.dark .tp {
    border-color: rgba(140, 198, 255, 0.34);
    box-shadow: inset 0 2px 10px rgba(0, 0, 0, 0.85), inset 0 -1px 0 rgba(160, 220, 255, 0.22);
  }
  .tp[aria-checked="true"]:not(.dashing) {
    background: linear-gradient(100deg, #0ea5e9 0%, #2a48d8 48%, #7b35ff 100%);
    border-color: #54ecff;
    box-shadow:
      0 0 24px rgba(36, 220, 255, 0.65),
      0 0 44px rgba(126, 58, 255, 0.45),
      inset 0 2px 10px rgba(205, 250, 255, 0.48);
  }
  .tp:focus-visible { outline: 3px solid var(--cyan); outline-offset: 6px; }
  .tp-on-txt {
    position: absolute;
    left: 22px;
    top: 50%;
    transform: translateY(-50%) scale(0.8);
    font-size: 20px;
    font-weight: 900;
    letter-spacing: 0.08em;
    color: #ffffff;
    text-shadow: 0 0 12px rgba(255, 255, 255, 0.85), 0 0 22px rgba(56, 232, 255, 0.9);
    opacity: 0;
    pointer-events: none;
    transition: opacity 140ms ease, transform 200ms cubic-bezier(.2, 1.7, .4, 1);
  }
  .tp[aria-checked="true"]:not(.dashing) .tp-on-txt { opacity: 1; transform: translateY(-50%) scale(1); }
  .tp .k,
  .tp .ghost {
    position: absolute;
    top: 6px;
    width: 51px;
    height: 51px;
    border-radius: 50%;
    pointer-events: none;
  }
  .tp .k {
    left: 7px;
    z-index: 4;
    border: 2.5px solid #16182c;
    background: radial-gradient(circle at 38% 34%, #ffffff 0%, #f0f9ff 62%, #bfeaff 100%);
    box-shadow: 0 0 14px rgba(200, 245, 255, 0.7);
  }
  .tp[aria-checked="true"] .k {
    left: 84px;
    border-color: #e8fcff;
    box-shadow: 0 0 22px #ffffff, 0 0 36px rgba(56, 232, 255, 0.98);
  }
  .tp .ghost {
    display: none;
    z-index: 2;
    background: rgba(56, 232, 255, 0.55);
    border: 2.5px solid rgba(56, 232, 255, 0.85);
  }
  .tp-chips {
    position: relative;
    z-index: 8;
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 6px;
    margin-top: 12px;
  }

  /* =====================================================================
     06 \xB7 TABS (TAG-IN ENERGY SLASH + STANCE KI AURA)
     ===================================================================== */
  .tabs-wrap {
    position: relative;
    padding: 46px 20px 12px;
    display: flex;
    flex-direction: column;
    align-items: center;
  }
  .tabs {
    position: relative;
    z-index: 3;
    display: flex;
    border-bottom: 3px solid var(--shadow-ink);
  }
  .ac-body.dark .tabs { border-bottom-color: rgba(255, 255, 255, 0.28); }
  .tabs button {
    position: relative;
    z-index: 2;
    font: inherit;
    font-weight: 900;
    font-size: 16px;
    padding: 10px 22px;
    min-width: 108px;
    background: var(--surface);
    color: var(--muted);
    border: 3px solid var(--shadow-ink);
    border-bottom: 0;
    margin-right: -3px;
    border-radius: 11px 11px 0 0;
    cursor: pointer;
    transition: transform 150ms cubic-bezier(.2, 1.6, .4, 1), background-color 140ms, color 140ms;
  }
  .ac-body.dark .tabs button { border-color: rgba(255, 255, 255, 0.25); }
  .tabs button[aria-selected="true"] {
    z-index: 4;
    color: var(--ink);
    background: #fff8df;
    transform: translateY(-5px);
    box-shadow: inset 0 -4px 0 var(--gold);
  }
  .ac-body.dark .tabs button[aria-selected="true"] {
    background: #222842;
    color: #fff;
  }
  .tabs button[data-stance="volt"][aria-selected="true"] {
    box-shadow: inset 0 -4px 0 var(--cyan);
  }
  .tabs button[data-stance="void"][aria-selected="true"] {
    box-shadow: inset 0 -4px 0 var(--violet);
  }
  .tabs button:focus-visible { outline: 3px solid var(--cyan); outline-offset: 2px; }
  .tabpanel {
    margin-top: 14px;
    font-weight: 800;
    font-size: 14.5px;
    text-align: center;
    min-height: 1.4em;
  }

  /* =====================================================================
     07 \xB7 TEXT INPUT (KI AURA POWER CHARGE + LEVITATING PEBBLES)
     ===================================================================== */
  .ki {
    position: relative;
    width: min(350px, 84vw);
    padding: 44px 18px 22px;
  }
  .ki input {
    position: relative;
    z-index: 4;
    width: 100%;
    font: inherit;
    font-size: 17px;
    font-weight: 700;
    padding: 13px 16px;
    border: 3px solid var(--shadow-ink);
    border-radius: 12px;
    background: var(--surface);
    color: var(--ink);
    box-shadow: 0 4.5px 0 var(--shadow-ink);
    caret-color: var(--crimson);
    transition: border-color 160ms, box-shadow 160ms;
  }
  .ac-body.dark .ki input { border-color: rgba(255, 255, 255, 0.28); }
  .ki input:focus {
    outline: none;
    border-color: #d97800;
    box-shadow: 0 4.5px 0 var(--shadow-ink), 0 0 18px rgba(255, 190, 46, 0.42);
  }
  .ac-body.dark .ki input:focus {
    border-color: var(--gold);
    box-shadow: 0 0 22px rgba(255, 190, 46, 0.55);
  }
  .ki input::placeholder { color: var(--muted); opacity: 0.72; }

  /* =====================================================================
     08 \xB7 RADIO GROUP (HOMING KI-BOLT LOCK-ON)
     ===================================================================== */
  .radio-wrap {
    position: relative;
    width: min(320px, 84vw);
    padding: 20px 10px 20px 88px;
  }
  .radio {
    position: relative;
    z-index: 3;
    border: 0;
    padding: 0;
    margin: 0;
    display: grid;
    gap: 15px;
  }
  .radio label {
    position: relative;
    display: flex;
    align-items: center;
    gap: 14px;
    font-size: 20px;
    font-weight: 900;
    cursor: pointer;
    user-select: none;
  }
  .radio input { position: absolute; opacity: 0; width: 1px; height: 1px; }
  .radio .dot {
    position: relative;
    z-index: 3;
    width: 30px;
    height: 30px;
    border-radius: 50%;
    border: 3px solid var(--shadow-ink);
    background: var(--surface);
    box-shadow: 2.5px 2.5px 0 var(--shadow-ink);
    flex: none;
    transition: transform 140ms cubic-bezier(.2, 1.7, .4, 1);
  }
  .ac-body.dark .radio .dot { border-color: rgba(255, 255, 255, 0.34); }
  .radio .dot::after {
    content: "";
    position: absolute;
    inset: 4.5px;
    border-radius: 50%;
    background: var(--crimson);
    transform: scale(0);
    transition: transform 180ms cubic-bezier(.2, 1.8, .4, 1);
  }
  .radio label[data-el="Volt"] .dot::after { background: #1e7eff; }
  .radio label[data-el="Gale"] .dot::after { background: #12c48c; }
  .radio label.lit .dot::after { transform: scale(1); }
  .radio label.hit .dot { transform: scale(1.24); }
  .radio input:focus-visible + .dot { outline: 3px solid var(--cyan); outline-offset: 4px; }

  /* =====================================================================
     09 \xB7 HOLD TO CONFIRM (CONCEPT B \xB7 SELF-CONTAINED SINGULARITY HOLD)
     ===================================================================== */
  .seal-wrap {
    position: relative;
    width: min(440px, 88vw);
    display: flex;
    flex-direction: column;
    align-items: center;
  }
  .seal {
    position: relative;
    width: 100%;
    height: 316px;
    display: flex;
    align-items: center;
    justify-content: center;
    touch-action: none;
    user-select: none;
  }
  .seal-btn {
    position: relative;
    z-index: 5;
    width: 230px;
    height: 56px;
    border-radius: 999px;
    border: 3px solid var(--shadow-ink);
    background: linear-gradient(180deg, #2d3766 0%, #171c36 52%, #0c1022 100%);
    color: #ffffff;
    box-shadow:
      0 5px 0 var(--shadow-ink),
      inset 0 2px 0 rgba(210, 228, 255, 0.25),
      inset 0 -4px 8px rgba(0, 0, 0, 0.55);
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    margin-top: -16px;
    overflow: hidden;
    transition: transform 110ms ease, box-shadow 160ms ease, border-color 160ms ease;
    -webkit-tap-highlight-color: transparent;
  }
  .ac-body.dark .seal-btn {
    border-color: rgba(185, 200, 255, 0.42);
    box-shadow: 0 6px 24px rgba(0, 0, 0, 0.78), inset 0 2px 0 rgba(210, 228, 255, 0.24);
  }
  .seal-btn:focus-visible { outline: 3px solid var(--cyan); outline-offset: 6px; }
  .seal-btn .seal-fill {
    position: absolute;
    inset: 0;
    width: 0%;
    background: linear-gradient(90deg, rgba(255, 190, 46, 0.24) 0%, rgba(168, 85, 247, 0.36) 58%, rgba(56, 228, 255, 0.56) 94%, rgba(255, 255, 255, 0.85) 100%);
    box-shadow: 0 0 14px rgba(100, 232, 255, 0.55);
    pointer-events: none;
    z-index: 0;
    transition: opacity 260ms ease;
  }
  .seal-btn.done .seal-fill { opacity: 0; }
  .seal-btn .en {
    position: relative;
    z-index: 2;
    font-family: ui-sans-serif, system-ui, -apple-system, sans-serif;
    font-size: 16px;
    font-weight: 900;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    text-shadow: 0 2px 0 #090a16;
    white-space: nowrap;
  }
  .seal-btn.charging {
    border-color: #ffcf48;
    box-shadow: 0 3px 0 var(--shadow-ink), 0 0 22px rgba(255, 180, 46, 0.65);
  }
  .seal-btn.imploding {
    border-color: #78f2ff;
    box-shadow:
      0 0 0 2.5px var(--shadow-ink),
      0 3px 0 var(--shadow-ink),
      0 0 28px rgba(155, 86, 255, 0.85),
      0 0 48px rgba(56, 228, 255, 0.55);
  }
  .seal-btn.done {
    background: linear-gradient(180deg, #283058 0%, #151932 55%, #0c1022 100%);
    border-color: #58ecff;
    transform: translateY(-5px);
    box-shadow:
      0 5px 0 var(--shadow-ink),
      0 0 22px rgba(56, 228, 255, 0.45),
      inset 0 2px 0 rgba(160, 245, 255, 0.32);
  }
  .seal-btn.done .en {
    color: #d6fbff;
    text-shadow: 0 0 12px rgba(56, 228, 255, 0.65);
  }
  .seal-chips {
    position: relative;
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 6px;
    margin-top: -10px;
    z-index: 12;
  }

  /* =====================================================================
     10 \xB7 NOTIFICATION (SUPER CUT-IN & KATANA BISECT DISMISS)
     ===================================================================== */
  .nm-outer {
    display: flex;
    flex-direction: column;
    align-items: center;
    width: min(440px, 88vw);
  }
  .nm {
    position: relative;
    width: 100%;
    height: 268px;
    border: 3px solid var(--shadow-ink);
    border-radius: 18px;
    background: var(--surface-sub);
    overflow: hidden;
    box-shadow: inset 0 2px 10px rgba(0,0,0,0.06);
  }
  .ac-body.dark .nm {
    border-color: rgba(255, 255, 255, 0.22);
    background: #0f1221;
  }
  .nm .dim {
    position: absolute;
    inset: 0;
    background: #0c0f22;
    opacity: 0;
    pointer-events: none;
    z-index: 3;
  }
  /* Slanted Super Cut-In Strip (pure crisp CSS + SVG vector art) */
  .nm .cutin {
    position: absolute;
    left: -18%;
    right: -18%;
    top: 34%;
    height: 76px;
    background: linear-gradient(90deg, #0b0e20 0%, #1d1545 45%, #e8194a 85%, #ffbe2e 100%);
    border-top: 3px solid #fff;
    border-bottom: 3px solid #34d8ff;
    transform: rotate(-7deg) translateX(-115%);
    opacity: 0;
    z-index: 5;
    pointer-events: none;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
    box-shadow: 0 0 28px rgba(232, 25, 74, 0.65);
  }
  .nm .cutin svg {
    width: 100%;
    height: 100%;
  }

  .nm .toast-slot {
    position: absolute;
    left: 18px;
    right: 18px;
    top: 66px;
    z-index: 7;
  }
  .nm .toast {
    position: relative;
    display: flex;
    gap: 12px;
    align-items: center;
    padding: 13px 42px 13px 14px;
    background: linear-gradient(180deg, #1f2547 0%, #141831 100%);
    color: #fff;
    border: 3px solid #090b18;
    border-radius: 14px;
    box-shadow: 0 0 0 2px var(--crimson), 0 6px 0 #090b18;
    opacity: 0;
    pointer-events: none;
  }
  .nm .toast.up { pointer-events: auto; }
  .nm .toast .ico {
    flex: none;
    width: 36px;
    height: 36px;
    border-radius: 50%;
    background: linear-gradient(180deg, #ff3860, #cf1042);
    border: 2.5px solid #090b18;
    display: grid;
    place-items: center;
    font-weight: 900;
    font-size: 18px;
    box-shadow: 0 0 12px rgba(232, 25, 74, 0.6);
  }
  .nm .toast b {
    display: block;
    font-size: 16px;
    font-style: italic;
    font-weight: 900;
    letter-spacing: 0.04em;
    transform: skewX(-8deg);
    text-shadow: 2px 2px 0 var(--crimson);
  }
  .nm .toast .msg {
    display: block;
    font-size: 13.5px;
    color: #d7dcf5;
  }
  .nm .toast .x {
    position: absolute;
    right: 8px;
    top: 8px;
    width: 30px;
    height: 30px;
    border: 0;
    border-radius: 8px;
    background: rgba(255, 255, 255, 0.08);
    color: #fff;
    font-size: 19px;
    font-weight: 800;
    cursor: pointer;
    transition: background-color 120ms, transform 120ms;
  }
  .nm .toast .x:hover { background: var(--crimson); transform: scale(1.08); }
  .nm .toast .x:focus-visible { outline: 3px solid var(--cyan); outline-offset: 2px; }

  .nm .half {
    position: absolute;
    inset: 0;
    pointer-events: none;
    z-index: 8;
  }
  .nm-send {
    margin-top: 14px;
    font: inherit;
    font-weight: 900;
    font-size: 14px;
    padding: 9px 18px;
    border: 3px solid var(--shadow-ink);
    border-radius: 11px;
    background: var(--surface);
    color: var(--ink);
    box-shadow: 0 3.5px 0 var(--shadow-ink);
    cursor: pointer;
    transition: transform 90ms, box-shadow 90ms;
  }
  .ac-body.dark .nm-send { border-color: rgba(255, 255, 255, 0.3); }
  .nm-send:hover { transform: translateY(-1px); box-shadow: 0 4.5px 0 var(--shadow-ink); }
  .nm-send:active { transform: translateY(2px); box-shadow: 0 1px 0 var(--shadow-ink); }
  .nm-send:focus-visible { outline: 3px solid var(--cyan); outline-offset: 3px; }

  /* Solo inspection mode (?only=meter etc.) */

  /* Studio X-video showcase stage (?only=meter&x=1) \u2014 clean 16:9 hero framing */

  /* =====================================================================
     11 \xB7 METEOR FILE DROPZONE (CONCEPT G \xB7 INK FLAME HOVER, CEL SMOKE & PILLAR)
     ===================================================================== */
  .drop-wrap {
    position: relative;
    width: min(400px, 88vw);
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 58px 20px 18px;
  }
  .drop-stage {
    position: relative;
    width: 260px;
    height: 172px;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .drop-zone {
    position: relative;
    z-index: 4;
    width: 242px;
    height: 152px;
    border-radius: 18px;
    background: linear-gradient(155deg, #1b223d 0%, #0e1326 100%);
    border: 2.5px solid #12172c;
    box-shadow: inset 0 2px 10px rgba(0, 0, 0, 0.72), inset 0 1px 0 rgba(160, 198, 255, 0.14);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 10px;
    color: #eef4ff;
    cursor: pointer;
    user-select: none;
    transition: transform 220ms cubic-bezier(.2, 1.45, .35, 1), border-color 180ms ease, box-shadow 180ms ease, opacity 160ms ease;
  }
  .ac-body.dark .drop-zone {
    border-color: rgba(145, 185, 255, 0.28);
    box-shadow: inset 0 2px 14px rgba(0, 0, 0, 0.84), inset 0 1px 0 rgba(180, 220, 255, 0.18);
  }
  .drop-zone::before {
    content: "";
    position: absolute;
    inset: 8px;
    border-radius: 12px;
    border: 1.8px dashed rgba(168, 134, 255, 0.45);
    pointer-events: none;
    transition: border-color 180ms ease;
  }
  .drop-zone:hover,
  .drop-zone.hover {
    border-color: #b458ff;
    box-shadow: 0 0 26px rgba(168, 72, 255, 0.52), inset 0 0 22px rgba(152, 58, 255, 0.24);
  }
  .drop-zone.hover {
    transform: rotate(-5deg) scale(1.02);
  }
  .drop-zone.locking {
    border-color: #e478ff;
    box-shadow: 0 0 38px rgba(196, 76, 255, 0.78), inset 0 0 32px rgba(176, 62, 255, 0.44);
    transform: scale(0.98);
  }
  .drop-zone.hover::before { border-color: rgba(212, 160, 255, 0.85); }
  .drop-zone.locking::before { border-color: rgba(255, 220, 255, 0.95); }
  .drop-zone.hidden {
    opacity: 0;
    transform: scale(0.76);
    pointer-events: none;
  }
  .drop-zone svg {
    width: 28px;
    height: 28px;
    stroke: #9b82ff;
    fill: none;
    stroke-width: 2.2;
    stroke-linecap: round;
    stroke-linejoin: round;
    transition: stroke 180ms, transform 180ms, opacity 160ms ease;
  }
  .drop-zone.hover svg {
    stroke: #e4b4ff;
    transform: translateY(-2px);
  }
  .drop-zone .dz-lbl {
    font-size: 15px;
    font-weight: 800;
    letter-spacing: 0.01em;
    color: rgba(238, 244, 255, 0.88);
    transition: opacity 160ms ease;
  }
  .drop-zone.hover .dz-lbl,
  .drop-zone.hover svg,
  .drop-zone.locking .dz-lbl,
  .drop-zone.locking svg {
    opacity: 0;
  }
  .drop-file {
    position: absolute;
    z-index: 12;
    top: 50%;
    left: 50%;
    width: 86px;
    height: 98px;
    margin-left: -43px;
    margin-top: -49px;
    border-radius: 6px 15px 6px 15px;
    background: linear-gradient(155deg, #273156 0%, #11172c 100%);
    border: 2.2px solid #b86eff;
    box-shadow: 0 0 18px rgba(164, 72, 255, 0.44), inset 0 1px 0 rgba(255, 255, 255, 0.22);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 5px;
    padding: 8px 6px;
    color: #ffffff;
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.01em;
    cursor: grab;
    user-select: none;
    touch-action: none;
    opacity: 1;
    transform: translate(var(--fx, -142px), var(--fy, -118px)) rotate(var(--frot, -7deg)) scale(var(--fsc, 1));
    transition: box-shadow 180ms ease, border-color 180ms ease, opacity 140ms ease;
  }
  .drop-file:hover {
    border-color: #df9eff;
    box-shadow: 0 0 26px rgba(196, 86, 255, 0.72), inset 0 1px 0 rgba(255, 255, 255, 0.28);
  }
  .drop-file.dragging {
    cursor: grabbing;
    border-color: #eebcff;
    box-shadow: 0 0 32px rgba(208, 92, 255, 0.88), inset 0 0 16px rgba(186, 72, 255, 0.35);
  }
  .drop-file.dissolving {
    pointer-events: none;
    border-color: #ffffff;
    background: linear-gradient(155deg, #d878ff 0%, #6c1eff 100%);
    box-shadow: 0 0 42px rgba(216, 98, 255, 0.96), inset 0 0 22px rgba(255, 255, 255, 0.85);
  }
  .drop-file.gone {
    opacity: 0;
    pointer-events: none;
  }
  .drop-file .df-ico {
    width: 22px;
    height: 22px;
    stroke: #d2a4ff;
    fill: none;
    stroke-width: 2;
    margin-bottom: 2px;
  }
  .drop-file .df-hint {
    font-size: 8.5px;
    font-weight: 900;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: #c692ff;
    opacity: 0.9;
  }
  .drop-file.dragging .df-hint,
  .drop-file.dissolving .df-hint { opacity: 0; }
  .drop-file::after {
    content: "";
    position: absolute;
    left: 12px;
    right: 12px;
    top: 6px;
    height: 2.5px;
    border-radius: 99px;
    background: var(--el-grad);
    opacity: 0.85;
    box-shadow: 0 0 8px var(--el-glow);
    pointer-events: none;
  }
  .drop-cursor {
    position: absolute;
    z-index: 18;
    top: 50%;
    left: 50%;
    width: 26px;
    height: 26px;
    margin-left: -4px;
    margin-top: -4px;
    pointer-events: none;
    opacity: 0;
    transform: translate(var(--cx, -142px), var(--cy, -118px));
    transition: opacity 150ms ease;
    filter: drop-shadow(0 2px 6px rgba(10, 6, 22, 0.55));
  }
  .drop-cursor.show { opacity: 1; }
  .drop-verified {
    position: absolute;
    z-index: 10;
    display: inline-flex;
    align-items: center;
    gap: 11px;
    padding: 11px 22px 11px 13px;
    border-radius: 999px;
    background: linear-gradient(180deg, #1b1631 0%, #0d0a1a 100%);
    border: 2px solid #9d5cff;
    box-shadow: 0 0 24px rgba(164, 72, 255, 0.48), inset 0 1px 0 rgba(236, 206, 255, 0.24);
    color: #f8f4ff;
    font-size: 15.5px;
    font-weight: 800;
    letter-spacing: 0.01em;
    white-space: nowrap;
    opacity: 0;
    pointer-events: none;
    cursor: pointer;
    transform: scale(0.72);
    transition: opacity 220ms ease, transform 280ms cubic-bezier(.2, 1.7, .4, 1);
  }
  .drop-verified.show {
    opacity: 1;
    pointer-events: auto;
    transform: scale(1);
  }
  .drop-verified .dv-crest {
    width: 28px;
    height: 28px;
    flex-shrink: 0;
    display: block;
    filter: drop-shadow(0 0 8px rgba(196, 98, 255, 0.85));
  }
  .drop-verified .dv-meta {
    color: rgba(206, 184, 240, 0.78);
    font-weight: 700;
  }
  .drop-chips {
    position: relative;
    z-index: 8;
    margin-top: 26px;
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 6px;
    margin-top: 16px;
  }

  /* =====================================================================
     12 \xB7 THUNDERCLAP COPY BAR (CONCEPT H \xB7 GROUND ARCS + LIGHTNING FLASH)
     ===================================================================== */
  .copy-wrap {
    position: relative;
    width: min(420px, 90vw);
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 58px 14px 20px;
  }
  .copy-stage {
    position: relative;
    width: min(392px, 86vw);
    height: 62px;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .copy-bar {
    position: relative;
    z-index: 5;
    width: 100%;
    height: 60px;
    padding: 0 9px 0 22px;
    border-radius: 15px;
    background: linear-gradient(155deg, #171f38 0%, #0d1224 100%);
    border: 2px solid #243054;
    box-shadow: inset 0 1px 0 rgba(168, 212, 255, 0.14), inset 0 -2px 8px rgba(0, 0, 0, 0.52);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    transition: transform 150ms cubic-bezier(.2, 1.5, .4, 1), border-color 180ms ease, box-shadow 180ms ease;
  }
  .ac-body.dark .copy-bar {
    background: linear-gradient(155deg, rgba(22, 30, 56, 0.92) 0%, rgba(12, 16, 32, 0.94) 100%);
    border-color: rgba(132, 178, 240, 0.28);
  }
  .copy-bar.stance {
    border-color: #2ceeff;
    transform: translateY(1.5px) scale(0.994);
    box-shadow: 0 0 24px rgba(36, 236, 255, 0.36), inset 0 0 18px rgba(36, 236, 255, 0.14);
  }
  .copy-bar.cleaving {
    border-color: #ffe26a;
    transform: scale(1.015);
    box-shadow: 0 0 34px rgba(255, 198, 42, 0.65), 0 0 20px rgba(36, 244, 255, 0.55);
  }
  .copy-bar.copied {
    border-color: rgba(96, 236, 224, 0.48);
    box-shadow: 0 0 18px rgba(72, 232, 218, 0.22), inset 0 1px 0 rgba(196, 255, 244, 0.16);
  }
  .copy-code {
    font-family: 'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 14.5px;
    font-weight: 700;
    letter-spacing: 0.01em;
    color: #eef5ff;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    user-select: all;
  }
  .copy-code .cc-cmd { color: #54e8d4; }
  .copy-code .cc-pkg { color: #f6fbff; }
  .copy-code .cc-arg { color: #b8c9ee; }
  .copy-btn {
    position: relative;
    flex-shrink: 0;
    min-width: 102px;
    height: 40px;
    padding: 0 16px;
    border-radius: 999px;
    border: 1.8px solid rgba(154, 188, 244, 0.34);
    background: linear-gradient(180deg, #253055 0%, #141b33 100%);
    color: #f4f8ff;
    font-family: inherit;
    font-size: 12.5px;
    font-weight: 900;
    letter-spacing: 0.10em;
    text-transform: uppercase;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    cursor: pointer;
    transition: transform 140ms cubic-bezier(.2, 1.6, .4, 1), background 180ms ease, border-color 180ms ease, color 180ms ease, box-shadow 180ms ease;
  }
  .copy-btn:hover,
  .copy-bar.stance .copy-btn {
    border-color: #46f6ff;
    background: linear-gradient(180deg, #1b3656 0%, #10203a 100%);
    color: #ffffff;
    box-shadow: 0 0 18px rgba(56, 244, 255, 0.48), inset 0 0 12px rgba(64, 244, 255, 0.22);
  }
  .copy-btn.copied {
    border-color: #ffe28a;
    background: linear-gradient(180deg, #d8fff8 0%, #98f2e8 100%);
    color: #0b1929;
    box-shadow: 0 0 22px rgba(130, 255, 236, 0.65), 0 0 14px rgba(255, 214, 102, 0.55);
  }
  .ac-body.dark .copy-btn.copied {
    border-color: #ffe89a;
    background: linear-gradient(180deg, rgba(64, 148, 152, 0.82) 0%, rgba(34, 86, 98, 0.88) 100%);
    color: #ffffff;
    box-shadow: 0 0 24px rgba(84, 248, 236, 0.58), 0 0 14px rgba(255, 224, 128, 0.50), inset 0 0 12px rgba(176, 255, 246, 0.28);
  }
  .copy-btn .cb-chk {
    display: none;
    font-size: 14px;
    font-weight: 900;
  }
  .copy-btn.copied .cb-chk { display: inline; }
  .copy-cursor {
    position: absolute;
    z-index: 18;
    top: 50%;
    left: 50%;
    width: 24px;
    height: 24px;
    margin-left: -4px;
    margin-top: -4px;
    pointer-events: none;
    opacity: 0;
    transform: translate(var(--cx, 180px), var(--cy, 38px));
    transition: opacity 150ms ease;
    filter: drop-shadow(0 2px 6px rgba(10, 6, 22, 0.55));
  }
  .copy-cursor.show { opacity: 1; }
  .copy-chips {
    position: relative;
    z-index: 8;
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 6px;
    margin-top: 18px;
  }
  .ac-body.dark .x-top .x-theme {
    background: rgba(255, 255, 255, 0.05);
    border-color: rgba(255, 255, 255, 0.14);
    color: #b8b6d4;
  }
  .ac-body.dark .x-steps span.on[data-st="2"] {
    color: var(--el-sec);
  }
  .ac-body.dark .x-steps span.on[data-st="3"] {
    color: var(--el-pri);
  }

  /* =====================================================================
     UNIFIED DESIGN SYSTEM \xB7 OBSIDIAN GLASS + GLOBAL ELEMENT SWITCHER
    
     ===================================================================== */
  .ac-body,
  .ac-body[data-el="arcane"] {
    --el-pri: #a84dff;
    --el-sec: #f056ff;
    --el-deep: #4c129e;
    --el-hot: #fae8ff;
    --el-glow: rgba(176, 84, 255, 0.52);
    --el-glow-soft: rgba(168, 72, 255, 0.24);
    --el-grad: linear-gradient(100deg, #6e22e8 0%, #a83dff 52%, #e852ff 100%);
    --el-pill-bg: linear-gradient(180deg, #ecd2ff 0%, #c88eff 100%);
    --el-pill-fg: #18082e;
    --el-pill-bg-dark: linear-gradient(180deg, rgba(134, 62, 224, 0.85) 0%, rgba(74, 24, 148, 0.90) 100%);
    --el-tint: #d8a4ff;
    --shell-bg: linear-gradient(155deg, #1a203a 0%, #0d1122 100%);
    --shell-bg-dark: linear-gradient(155deg, rgba(22, 28, 52, 0.94) 0%, rgba(11, 14, 28, 0.96) 100%);
    --shell-border: rgba(154, 178, 236, 0.26);
    --shell-spec: inset 0 1px 0 rgba(226, 236, 255, 0.16), inset 0 -2px 10px rgba(0, 0, 0, 0.56);
  }
  .ac-body[data-el="thunder"] {
    --el-pri: #24f0ff;
    --el-sec: #ffca2c;
    --el-deep: #0e4c86;
    --el-hot: #fffee8;
    --el-glow: rgba(40, 240, 255, 0.48);
    --el-glow-soft: rgba(40, 236, 255, 0.22);
    --el-grad: linear-gradient(100deg, #0ea5e9 0%, #24e4ff 52%, #ffca2c 100%);
    --el-pill-bg: linear-gradient(180deg, #d8fff8 0%, #98f2e8 100%);
    --el-pill-fg: #0b1929;
    --el-pill-bg-dark: linear-gradient(180deg, rgba(58, 146, 154, 0.84) 0%, rgba(30, 82, 98, 0.90) 100%);
    --el-tint: #54f0e0;
  }
  .ac-body[data-el="solar"] {
    --el-pri: #ff3454;
    --el-sec: #ffbe2e;
    --el-deep: #7a0c26;
    --el-hot: #fff6dc;
    --el-glow: rgba(255, 62, 86, 0.50);
    --el-glow-soft: rgba(255, 118, 46, 0.24);
    --el-grad: linear-gradient(100deg, #cf1240 0%, #ff3856 50%, #ffbe2e 100%);
    --el-pill-bg: linear-gradient(180deg, #ffefc2 0%, #ffba66 100%);
    --el-pill-fg: #240810;
    --el-pill-bg-dark: linear-gradient(180deg, rgba(196, 42, 66, 0.86) 0%, rgba(114, 18, 38, 0.92) 100%);
    --el-tint: #ffae68;
  }

  /* Refined Header & Global Element Switcher Pill Rail */

  /* Unified stage jump chips (sleek, zero clunky offset shadows) */
  .chip {
    border: 1.5px solid var(--line);
    box-shadow: none;
    background: var(--surface);
    color: var(--muted);
    transition: border-color 140ms ease, color 140ms ease, box-shadow 140ms ease, transform 100ms ease;
  }
  .chip:hover {
    color: var(--ink);
    border-color: var(--el-pri);
    box-shadow: 0 0 12px var(--el-glow-soft);
    transform: translateY(-1px);
  }
  .chip:active { transform: translateY(0); }

  /* 01 \xB7 Primary Button -> Unified Obsidian Glass Pill with Luminous Element Rim */
  .unleash {
    background: var(--shell-bg);
    border: 2px solid var(--el-pri);
    border-radius: 999px;
    padding: 13px 40px;
    font-size: 18px;
    font-style: normal;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: #ffffff;
    box-shadow: 0 0 24px var(--el-glow), var(--shell-spec);
    transition: transform 110ms cubic-bezier(.2, 1.6, .4, 1), box-shadow 160ms ease, border-color 160ms ease;
  }
  .unleash:hover {
    border-color: var(--el-sec);
    box-shadow: 0 0 32px var(--el-glow), inset 0 0 16px var(--el-glow-soft);
    transform: translateY(-1px);
  }
  .unleash.down {
    transform: translateY(2px) scale(0.97);
    box-shadow: 0 0 38px var(--el-glow), inset 0 0 22px var(--el-glow-soft);
  }

  /* 02 \xB7 Beam Clash Slider -> Unified Obsidian Glass Rail & Badge */
  .clash .rail {
    border: 2px solid var(--shell-border);
    background: var(--shell-bg);
    box-shadow: var(--shell-spec);
  }
  .clash .thumb {
    border: 2px solid var(--el-pri);
    box-shadow: 0 0 14px var(--el-glow), inset 0 1px 0 rgba(255, 255, 255, 0.28);
  }
  .clash .val {
    background: var(--shell-bg);
    color: #ffffff;
    border: 1.8px solid var(--el-pri);
    border-radius: 999px;
    padding: 3px 12px;
    font-style: normal;
    font-size: 14px;
    transform: translateX(-50%);
    box-shadow: 0 0 16px var(--el-glow);
  }
  .clash .val.red-lead {
    border-color: var(--el-sec);
    box-shadow: 0 0 18px var(--el-glow);
  }

  /* 04 \xB7 Parry Checkboxes -> Element-Reactive Luminous Rim & Check */
  .parry-row {
    background: var(--shell-bg);
    border: 2px solid var(--shell-border);
    box-shadow: var(--shell-spec);
  }
  .parry-row.checked {
    border-color: var(--el-pri);
    box-shadow: 0 0 22px var(--el-glow-soft), var(--shell-spec);
  }
  .parry-row.crushed {
    border-color: var(--el-sec);
    box-shadow: 0 0 26px var(--el-glow), var(--shell-spec);
  }
  .parry-row .box .hot { stroke: var(--el-pri); }
  .parry-row.crushed .box .hot { stroke: var(--el-sec); }
  .parry-row .box svg { filter: drop-shadow(0 0 7px var(--el-glow)); }
  .parry-tag.t-parry { background: var(--el-grad); border-color: rgba(255, 255, 255, 0.22); box-shadow: 0 0 12px var(--el-glow); }
  .parry-tag.t-crush,
  .parry-tag.t-chain { background: var(--el-pill-bg); color: var(--el-pill-fg); border-color: rgba(255, 255, 255, 0.28); box-shadow: 0 0 14px var(--el-glow); }

  /* 05 \xB7 Flash-Step Toggle -> Element-Reactive Active Track & Thumb */
  .tp {
    border: 2px solid var(--shell-border);
    background: var(--shell-bg);
    box-shadow: var(--shell-spec);
  }
  .tp[aria-checked="true"]:not(.dashing) {
    background: var(--el-grad);
    border-color: var(--el-pri);
    box-shadow: 0 0 26px var(--el-glow), inset 0 1px 10px rgba(255, 255, 255, 0.35);
  }
  .tp[aria-checked="true"] .k {
    box-shadow: 0 0 18px #ffffff, 0 0 30px var(--el-glow);
  }

  /* 06 \xB7 Stance Tabs -> Unified Sleek Obsidian Segmented Rail */
  .tabs {
    border: 2px solid var(--shell-border);
    border-radius: 16px;
    padding: 5px;
    gap: 5px;
    background: var(--shell-bg);
    box-shadow: var(--shell-spec);
  }
  .tabs button {
    font-size: 13.5px;
    font-weight: 800;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    padding: 9px 20px;
    min-width: 102px;
    background: transparent;
    color: rgba(214, 224, 248, 0.65);
    border: 1.5px solid transparent;
    margin-right: 0;
    border-radius: 11px;
    transition: transform 140ms ease, background 160ms ease, color 160ms ease, border-color 160ms ease, box-shadow 160ms ease;
  }
  .tabs button:hover { color: #ffffff; }
  .tabs button[aria-selected="true"],
  .ac-body.dark .tabs button[aria-selected="true"],
  .tabs button[data-stance="volt"][aria-selected="true"],
  .tabs button[data-stance="void"][aria-selected="true"] {
    color: #ffffff;
    background: rgba(255, 255, 255, 0.09);
    border-color: var(--el-pri);
    transform: translateY(0);
    box-shadow: 0 0 20px var(--el-glow), inset 0 0 12px var(--el-glow-soft);
  }

  /* 07 \xB7 Command Input -> Unified Obsidian Command Bar */
  .ki input {
    font-size: 15.5px;
    font-weight: 700;
    padding: 14px 18px;
    border: 2px solid var(--shell-border);
    border-radius: 15px;
    background: var(--shell-bg);
    color: #f4f7ff;
    box-shadow: var(--shell-spec);
    caret-color: var(--el-pri);
  }
  .ki input::placeholder { color: rgba(186, 198, 232, 0.56); opacity: 1; }
  .ki input:focus,
  .ac-body.dark .ki input:focus {
    outline: none;
    border-color: var(--el-pri);
    box-shadow: 0 0 24px var(--el-glow), inset 0 0 14px var(--el-glow-soft), var(--shell-spec);
  }

  /* 08 \xB7 Radio Group -> Unified Obsidian Lock-On Option Pills */
  .radio-wrap {
    width: min(350px, 88vw);
    padding: 16px 12px 16px 46px;
  }
  .radio { gap: 10px; }
  .radio label {
    padding: 10px 16px;
    border-radius: 14px;
    background: var(--shell-bg);
    border: 2px solid var(--shell-border);
    box-shadow: var(--shell-spec);
    color: rgba(232, 238, 255, 0.85);
    font-size: 15.5px;
    font-weight: 800;
    transition: border-color 160ms ease, box-shadow 160ms ease, color 160ms ease, transform 120ms ease;
  }
  .radio label.lit {
    border-color: var(--el-pri);
    color: #ffffff;
    box-shadow: 0 0 20px var(--el-glow-soft), var(--shell-spec);
  }
  .radio .dot {
    width: 24px;
    height: 24px;
    border: 2px solid rgba(186, 204, 245, 0.42);
    background: rgba(12, 16, 30, 0.85);
    box-shadow: none;
  }
  .radio label.lit .dot {
    border-color: var(--el-pri);
    box-shadow: 0 0 12px var(--el-glow);
  }
  .radio .dot::after,
  .radio label[data-el="Volt"] .dot::after,
  .radio label[data-el="Gale"] .dot::after {
    inset: 4px;
    background: var(--el-pri);
    box-shadow: 0 0 10px var(--el-glow);
  }

  /* 09 \xB7 Singularity Hold -> Unified Obsidian Pill (zero offset shadow, element rim!) */
  .seal-btn {
    border: 2px solid var(--shell-border);
    background: var(--shell-bg);
    box-shadow: var(--shell-spec);
  }
  .seal-btn .seal-fill {
    background: var(--el-grad);
    opacity: 0.42;
    box-shadow: 0 0 16px var(--el-glow);
  }
  .seal-btn.charging,
  .seal-btn.imploding,
  .seal-btn.done {
    border-color: var(--el-pri);
    box-shadow: 0 0 28px var(--el-glow), var(--shell-spec);
    transform: translateY(-2px);
  }
  .seal-btn.done .en {
    color: var(--el-hot);
    text-shadow: 0 0 12px var(--el-glow);
  }

  /* 10 \xB7 Cut-In Alert -> Unified Obsidian Glass Stage & Toast */
  .nm {
    border: 1.5px solid var(--line);
    border-radius: 18px;
    background: rgba(14, 18, 34, 0.04);
    box-shadow: none;
  }
  .ac-body.dark .nm {
    background: rgba(16, 20, 38, 0.42);
    border-color: rgba(255, 255, 255, 0.10);
  }
  .nm .cutin {
    background: var(--el-grad);
    border-top-color: #ffffff;
    border-bottom-color: var(--el-sec);
    box-shadow: 0 0 28px var(--el-glow);
  }
  .nm .toast {
    background: var(--shell-bg);
    border: 2px solid var(--el-pri);
    border-radius: 16px;
    box-shadow: 0 0 24px var(--el-glow), var(--shell-spec);
  }
  .nm .toast .ico {
    background: var(--el-grad);
    border: 1.5px solid rgba(255, 255, 255, 0.45);
    box-shadow: 0 0 14px var(--el-glow);
  }
  .nm .toast b {
    font-style: normal;
    transform: none;
    text-shadow: 0 0 12px var(--el-glow);
  }
  .nm .toast .x:hover { background: var(--el-pri); }
  .nm-send {
    border: 1.5px solid var(--shell-border);
    border-radius: 999px;
    background: var(--shell-bg);
    color: #f4f7ff;
    padding: 8px 18px;
    font-size: 12.5px;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    box-shadow: var(--shell-spec);
  }
  .nm-send:hover {
    border-color: var(--el-pri);
    box-shadow: 0 0 16px var(--el-glow-soft), var(--shell-spec);
    transform: translateY(-1px);
  }

  /* 11 \xB7 Dropzone -> Dynamic Global Element Bindings */
  .drop-zone {
    background: var(--shell-bg);
    border-color: var(--shell-border);
    box-shadow: var(--shell-spec);
  }
  .drop-zone::before { border-color: var(--el-glow-soft); }
  .drop-zone svg { stroke: var(--el-tint); }
  .drop-zone:hover,
  .drop-zone.hover {
    border-color: var(--el-pri);
    box-shadow: 0 0 26px var(--el-glow), inset 0 0 20px var(--el-glow-soft);
  }
  .drop-zone.hover::before { border-color: var(--el-pri); }
  .drop-zone.locking {
    border-color: var(--el-sec);
    box-shadow: 0 0 38px var(--el-glow), inset 0 0 30px var(--el-glow-soft);
  }
  .drop-file {
    background: var(--shell-bg);
    border-color: var(--el-pri);
    box-shadow: 0 0 18px var(--el-glow-soft), var(--shell-spec);
  }
  .drop-file .df-ico { stroke: var(--el-tint); }
  .drop-file .df-hint { color: var(--el-tint); }
  .drop-file.dragging {
    border-color: var(--el-sec);
    box-shadow: 0 0 30px var(--el-glow), inset 0 0 14px var(--el-glow-soft);
  }
  .drop-file.dissolving {
    background: var(--el-grad);
    box-shadow: 0 0 42px var(--el-glow), inset 0 0 22px rgba(255, 255, 255, 0.85);
  }
  .drop-verified {
    background: var(--shell-bg);
    border-color: var(--el-pri);
    box-shadow: 0 0 24px var(--el-glow), var(--shell-spec);
  }
  .drop-verified .dv-crest {
    filter: drop-shadow(0 0 8px var(--el-glow));
  }

  /* 12 \xB7 Copy Bar -> Dynamic Global Element Bindings */
  .copy-bar {
    background: var(--shell-bg);
    border-color: var(--shell-border);
    box-shadow: var(--shell-spec);
  }
  .copy-code .cc-cmd { color: var(--el-tint); }
  .copy-bar.stance {
    border-color: var(--el-pri);
    box-shadow: 0 0 24px var(--el-glow), inset 0 0 16px var(--el-glow-soft);
  }
  .copy-bar.cleaving {
    border-color: var(--el-sec);
    box-shadow: 0 0 34px var(--el-glow);
  }
  .copy-bar.copied {
    border-color: var(--el-pri);
    box-shadow: 0 0 18px var(--el-glow-soft), var(--shell-spec);
  }
  .copy-btn:hover,
  .copy-bar.stance .copy-btn {
    border-color: var(--el-pri);
    box-shadow: 0 0 18px var(--el-glow), inset 0 0 12px var(--el-glow-soft);
  }
  .copy-btn.copied {
    border-color: var(--el-sec);
    background: var(--el-pill-bg);
    color: var(--el-pill-fg);
    box-shadow: 0 0 22px var(--el-glow);
  }
  .ac-body.dark .copy-btn.copied {
    border-color: var(--el-sec);
    background: var(--el-pill-bg-dark);
    color: #ffffff;
    box-shadow: 0 0 24px var(--el-glow), inset 0 0 12px var(--el-glow-soft);
  }

  /* =====================================================================
     UPGRADE 04 \xB7 UNIFIED WEBGL2 FIELD + REFRACTIVE SMOKED OBSIDIAN GLASS
     ===================================================================== */
  .ac-body.dark {
    --shell-bg: linear-gradient(155deg, rgba(20, 26, 52, 0.68) 0%, rgba(10, 13, 28, 0.78) 100%);
    --shell-border: rgba(186, 206, 255, 0.30);
    --shell-spec: inset 0 1px 0 rgba(242, 248, 255, 0.24), inset 0 -1px 0 rgba(255, 255, 255, 0.06), inset 0 -4px 14px rgba(0, 0, 0, 0.52);
  }
  .unleash,
  .clash .rail,
  .meter .pill,
  .parry-row,
  .tp,
  .tabs,
  .ki input,
  .radio label,
  .seal-btn,
  .nm .toast,
  .drop-zone,
  .drop-verified,
  .copy-bar {
    backdrop-filter: blur(14px) saturate(1.45);
    -webkit-backdrop-filter: blur(14px) saturate(1.45);
  }
  .ac-body.dark .meter .pill {
    background: var(--shell-bg);
    border-color: var(--shell-border);
    box-shadow: var(--shell-spec), 0 0 22px var(--el-glow-soft);
  }
  .meter .fill,
  .meter.l2 .fill,
  .meter.l3 .fill {
    background:
      linear-gradient(108deg, transparent 0 32%, rgba(255, 255, 255, 0.72) 46%, rgba(255, 255, 255, 0) 58%) 0 0 / 128px 100% repeat-x,
      var(--el-grad);
    box-shadow: inset 0 2px 0 rgba(255, 255, 255, 0.36), 0 0 20px var(--el-glow);
  }
  .meter .lv {
    color: var(--el-hot);
    text-shadow: 0 2px 0 var(--shadow-ink), 0 0 18px var(--el-glow);
  }
  .meter .num {
    mix-blend-mode: normal;
    font-family: var(--font-anime);
    color: #ffffff;
    text-shadow: var(--ink-stroke-sm), 0 0 8px rgba(0, 0, 0, 0.65);
  }
  .tabs-wrap [role="tabpanel"] {
    position: relative;
    z-index: 4;
    margin-top: 26px;
  }

  /* =====================================================================
     ANIME-EXPRESSIVE KINETIC BLADE SHAPES & DISPLAY TYPOGRAPHY
     Angled fighting-game blade geometry
     + heavy italic outlined arcade lettering fused with Obsidian Glass!
     ===================================================================== */
  .ac-body {
    --font-anime: "Noto Sans CJK JP Black", "Noto Sans JP", "Arial Black", "Impact", ui-sans-serif, system-ui, sans-serif;
    --ink-stroke: -1.5px -1.5px 0 #090612, 1.5px -1.5px 0 #090612, -1.5px 1.5px 0 #090612, 2px 2.5px 0 #090612;
    --ink-stroke-sm: -1px -1px 0 #090612, 1px -1px 0 #090612, -1px 1px 0 #090612, 1.5px 1.8px 0 #090612;
  }

  /* 01 \xB7 UNLEASH \u2014 Sculpted Kinetic Katana-Bevel Super Trigger */
  .unleash {
    font-family: var(--font-anime);
    font-size: 22px;
    font-weight: 900;
    font-style: italic;
    letter-spacing: 0.09em;
    padding: 13px 46px 13px 40px;
    border-radius: 5px 22px 5px 22px;
    transform: skewX(-10deg);
    text-shadow: var(--ink-stroke), 0 0 14px var(--el-glow);
    box-shadow: 0 0 26px var(--el-glow), inset 0 1px 0 rgba(255, 255, 255, 0.34), inset 0 -4px 14px rgba(0, 0, 0, 0.62);
  }
  .unleash::before {
    content: "";
    position: absolute;
    left: 7px;
    top: 7px;
    bottom: 7px;
    width: 4.5px;
    border-radius: 2px;
    background: var(--el-grad);
    box-shadow: 0 0 12px var(--el-glow), 0 0 4px #ffffff;
    pointer-events: none;
  }
  .unleash:hover {
    transform: skewX(-12deg) translateY(-2px) scale(1.03);
    border-color: var(--el-sec);
    box-shadow: 0 0 34px var(--el-glow), inset 0 0 18px var(--el-glow-soft);
  }
  .unleash.down {
    transform: skewX(-14deg) translateY(2px) scale(0.96, 0.92);
    box-shadow: 0 0 42px var(--el-glow), inset 0 0 24px var(--el-glow-soft);
  }
  .unleash.rebound {
    transform: skewX(-7deg) translateY(-4px) scale(1.04, 1.07);
  }

  /* 02 \xB7 Beam Clash Rail \u2014 Recessed Slim Track so Pointed Power Beams Never Show Cropped Bar Behind */
  .clash .rail {
    left: 38px;
    right: 38px;
    top: 107px;
    height: 10px;
    border: 1px solid rgba(154, 178, 236, 0.16);
    background: rgba(10, 14, 28, 0.34);
    box-shadow: none;
    opacity: 0.45;
    transition: opacity 180ms ease;
  }
  .clash.ovp-cyan .rail,
  .clash.ovp-red .rail,
  .clash.brk-cyan .rail,
  .clash.brk-red .rail {
    opacity: 0;
    border-color: transparent;
    box-shadow: none;
    animation: none;
  }

  /* 02 \xB7 Beam Clash Badge \u2014 Kinetic Chamfered Arcade Readout */
  .clash .val {
    font-family: var(--font-anime);
    font-size: 16px;
    font-weight: 900;
    font-style: italic;
    letter-spacing: 0.05em;
    padding: 4px 18px 4px 13px;
    border-radius: 4px 14px 4px 14px;
    border: 2px solid var(--el-pri);
    text-shadow: var(--ink-stroke-sm), 0 0 10px var(--el-glow);
    box-shadow: 0 0 18px var(--el-glow), inset 0 1px 0 rgba(255, 255, 255, 0.28);
  }

  /* 04 \xB7 Checkboxes \u2014 Expressive Fighting-Game Combat Badges & Blade Rows */
  .parry-wrap {
    width: min(418px, 92vw);
    padding: 42px 18px 18px;
  }
  .parry-row {
    border-radius: 4px 16px 4px 16px;
    gap: 12px;
    padding: 10px 16px 10px 13px;
    overflow: hidden;
  }
  .parry-row::before {
    content: "";
    position: absolute;
    left: 0;
    top: 0;
    bottom: 0;
    width: 3.5px;
    background: var(--el-grad);
    opacity: 0;
    transition: opacity 160ms ease;
    pointer-events: none;
  }
  .parry-row.checked::before,
  .parry-row.crushed::before {
    opacity: 1;
    box-shadow: 0 0 10px var(--el-glow);
  }
  .parry-row .box {
    border-radius: 4px 9px 4px 9px;
    transform: skewX(-6deg);
  }
  .parry-row .box.punch {
    transform: skewX(-10deg) scale(1.28) rotate(-4deg);
  }
  .parry-row .word {
    font-weight: 850;
    letter-spacing: 0.01em;
    transition: transform 140ms ease, text-shadow 140ms ease;
  }
  .parry-row.checked .word {
    font-style: italic;
    text-shadow: 0 1px 0 #090612, 0 0 12px var(--el-glow-soft);
  }

  /* Expressive Skewed Katana-Slash Combat Callouts: PARRY! / GUARD CRUSH! / 3x CHAIN (balanced italic padding, zero clipping!) */
  .parry-tag {
    position: relative;
    flex: none;
    overflow: hidden;
    font-family: var(--font-anime);
    font-size: 11px;
    font-weight: 900;
    font-style: italic;
    letter-spacing: 0.07em;
    padding: 4px 16px 4px 13px;
    border-radius: 3px 11px 3px 11px;
    border: 2px solid #0b0816;
    transform: skewX(-12deg) scale(0.75) translateX(8px);
    text-shadow: var(--ink-stroke-sm);
    box-shadow: inset 0 1.5px 0 rgba(255, 255, 255, 0.45), 0 0 14px var(--el-glow);
  }
  .parry-tag::after {
    content: "";
    position: absolute;
    top: -4px;
    bottom: -4px;
    left: -35%;
    width: 34%;
    background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.55), transparent);
    transform: skewX(-22deg);
    pointer-events: none;
  }
  .parry-tag.show {
    opacity: 1;
    transform: skewX(-12deg) scale(1) translateX(0);
  }
  .parry-tag.show::after {
    animation: tag-sheen 620ms ease-out 1;
  }
  @keyframes tag-sheen {
    from { left: -40%; }
    to   { left: 125%; }
  }
  .parry-tag.t-parry {
    background: var(--el-grad);
    color: #ffffff;
    border-color: rgba(255, 255, 255, 0.55);
    text-shadow: var(--ink-stroke-sm), 0 0 8px var(--el-glow);
  }
  .parry-tag.t-crush {
    background: linear-gradient(125deg, #ffe670 0%, #ff9818 52%, #e8194a 100%);
    color: #ffffff;
    border-color: #fff2b2;
    text-shadow: var(--ink-stroke-sm);
    box-shadow: inset 0 1.5px 0 rgba(255, 255, 255, 0.55), 0 0 16px rgba(255, 168, 34, 0.72);
  }
  .parry-tag.t-chain {
    background: linear-gradient(125deg, #ffffff 0%, var(--el-sec) 52%, var(--el-pri) 100%);
    color: #ffffff;
    border-color: #ffffff;
    text-shadow: var(--ink-stroke-sm), 0 0 10px var(--el-glow);
    box-shadow: inset 0 1.5px 0 rgba(255, 255, 255, 0.72), 0 0 18px var(--el-glow);
  }

  /* Expressive Fighting-Game KO Banner: ALL CLEAR \xB7 3\xD7 CHAIN (Zero header overlap!) */
  .all-clear-pill {
    top: 4px;
    right: 20px;
    padding: 5px 19px 5px 15px;
    border-radius: 3px 13px 3px 13px;
    font-family: var(--font-anime);
    font-size: 12.5px;
    font-weight: 900;
    font-style: italic;
    letter-spacing: 0.10em;
    color: #ffffff;
    background: linear-gradient(115deg, var(--el-deep) 0%, var(--el-pri) 46%, var(--el-sec) 100%);
    border: 2px solid #ffffff;
    text-shadow: var(--ink-stroke-sm), 0 0 10px var(--el-glow);
    box-shadow: inset 0 2px 0 rgba(255, 255, 255, 0.50), 0 0 22px var(--el-glow), 0 0 8px rgba(255, 255, 255, 0.45);
    transform: skewX(-13deg) scale(0.65) rotate(-2deg);
  }
  .all-clear-pill::before {
    content: "\u25B8 ";
    color: var(--el-hot);
  }
  .all-clear-pill::after {
    content: " \u25C2";
    color: var(--el-hot);
  }
  .all-clear-pill.show {
    opacity: 1;
    transform: skewX(-13deg) scale(1) rotate(-2deg);
  }

  /* 06 \xB7 Stance Tabs \u2014 Chamfered Kinetic Stance Blade Rail */
  .tabs {
    border-radius: 6px 18px 6px 18px;
    transform: skewX(-5deg);
  }
  .tabs button {
    font-family: var(--font-anime);
    font-size: 13.5px;
    font-weight: 900;
    font-style: italic;
    letter-spacing: 0.08em;
    border-radius: 4px 12px 4px 12px;
  }
  .tabs button[aria-selected="true"],
  .ac-body.dark .tabs button[aria-selected="true"],
  .tabs button[data-stance="volt"][aria-selected="true"],
  .tabs button[data-stance="void"][aria-selected="true"] {
    text-shadow: var(--ink-stroke-sm), 0 0 12px var(--el-glow);
  }

  /* 08 \xB7 Lock-On Radio \u2014 Chamfered Kinetic Option Blades */
  .radio label {
    border-radius: 4px 16px 4px 16px;
    font-family: var(--font-anime);
    font-style: italic;
    font-weight: 900;
    letter-spacing: 0.04em;
  }
  .radio label.lit {
    transform: skewX(-4deg) translateX(3px);
    text-shadow: var(--ink-stroke-sm), 0 0 10px var(--el-glow);
  }

  /* 09 \xB7 Singularity Hold \u2014 Kinetic Katana Trigger */
  .seal-btn {
    border-radius: 6px 22px 6px 22px;
    transform: skewX(-7deg);
  }
  .seal-btn .en {
    font-family: var(--font-anime);
    font-style: italic;
    font-weight: 900;
    letter-spacing: 0.08em;
    text-shadow: var(--ink-stroke-sm), 0 0 10px var(--el-glow);
  }
  .seal-btn.charging,
  .seal-btn.imploding,
  .seal-btn.done {
    transform: skewX(-10deg) translateY(-2px);
  }

  /* 10 \xB7 Cut-In Trigger & 12 \xB7 Copy Button + Header CTA \u2014 Matching Blade Geometry & Optical Italic Spacing */
  .nm-send {
    font-family: var(--font-anime);
    font-style: italic;
    font-weight: 900;
    letter-spacing: 0.07em;
    padding-left: 16px;
    padding-right: 20px;
    border-radius: 4px 14px 4px 14px;
    transform: skewX(-9deg);
    text-shadow: var(--ink-stroke-sm);
  }
  .nm-send:hover {
    transform: skewX(-11deg) translateY(-1px);
  }
  .copy-btn {
    font-family: var(--font-anime);
    font-style: italic;
    font-weight: 900;
    letter-spacing: 0.09em;
    padding-left: 15px;
    padding-right: 19px;
    border-radius: 4px 12px 4px 12px;
    transform: skewX(-9deg);
    text-shadow: var(--ink-stroke-sm);
  }
  .copy-btn:hover {
    transform: skewX(-11deg) translateY(-1px);
  }
  .copy-btn.copied {
    color: #ffffff;
    background: var(--el-grad);
    border-color: #ffffff;
    text-shadow: var(--ink-stroke-sm), 0 0 10px var(--el-glow);
  }

  /* =====================================================================
     AAA WOW-FACTOR UPGRADE SUITE:
     1) Localized 125ms Chromatic Aberration Impact Recoil (.rgb-hit)
     2) Pointer-Tracked 3D Obsidian Glass Parallax & Live Specular Spotlight
     3) Control 06 Sliding Blade Indicator & flash-step Ghost Afterimages
     4) Control 07 Fighting-Game Typing Combo Counter (.ki-combo)
     5) Control 10 Glowing 14-deg Katana Bisect Seam (.bisect-seam)
     ===================================================================== */
  @keyframes sakuga-rgb-hit {
    0%   { filter: drop-shadow(-3.4px 0 0 rgba(255, 34, 96, 0.94)) drop-shadow(3.4px 0 0 rgba(46, 240, 255, 0.94)) brightness(1.20); }
    38%  { filter: drop-shadow(2.2px -1px 0 rgba(255, 34, 96, 0.75)) drop-shadow(-2.2px 1px 0 rgba(46, 240, 255, 0.75)) brightness(1.08); }
    72%  { filter: drop-shadow(-1.1px 0 0 rgba(255, 34, 96, 0.42)) drop-shadow(1.1px 0 0 rgba(46, 240, 255, 0.42)); }
    100% { filter: none; }
  }
  .rgb-hit {
    animation: sakuga-rgb-hit 130ms steps(3, end) 1;
  }
  .cell {
    transform-style: preserve-3d;
    transform: rotateX(var(--rx, 0deg)) rotateY(var(--ry, 0deg));
    transition: transform 240ms cubic-bezier(0.2, 0.85, 0.3, 1), border-color 180ms ease, box-shadow 220ms ease;
    will-change: transform;
  }
  .cell::after {
    content: "";
    position: absolute;
    inset: 0;
    border-radius: inherit;
    pointer-events: none;
    z-index: 1;
    opacity: var(--glint, 0);
    background: radial-gradient(
      290px circle at var(--mx, 50%) var(--my, 50%),
      rgba(255, 255, 255, 0.14) 0%,
      var(--el-glow-soft) 28%,
      transparent 66%
    );
    transition: opacity 220ms ease;
  }
  .ac-body:not(.dark) .cell::after {
    background: radial-gradient(
      270px circle at var(--mx, 50%) var(--my, 50%),
      rgba(255, 255, 255, 0.52) 0%,
      var(--el-glow-soft) 26%,
      transparent 64%
    );
  }
  .cell > * {
    position: relative;
    z-index: 2;
  }

  /* 06 \xB7 Stance Tabs \u2014 Sliding Glowing Blade Slider & Chromatic Afterimages */
  .tabs {
    position: relative;
    overflow: visible;
  }
  .tabs .tab-slider {
    position: absolute;
    top: 4px;
    bottom: 4px;
    left: 4px;
    width: 96px;
    z-index: 1;
    border-radius: 4px 12px 4px 12px;
    background: var(--el-grad);
    border: 1.5px solid rgba(255, 255, 255, 0.72);
    box-shadow: 0 0 22px var(--el-glow), inset 0 1.5px 0 rgba(255, 255, 255, 0.55);
    pointer-events: none;
    transition:
      left 240ms cubic-bezier(0.18, 1.48, 0.34, 1),
      width 240ms cubic-bezier(0.18, 1.48, 0.34, 1),
      box-shadow 180ms ease;
  }
  .tabs .tab-ghost {
    position: absolute;
    top: 4px;
    bottom: 4px;
    z-index: 0;
    border-radius: 4px 12px 4px 12px;
    pointer-events: none;
    mix-blend-mode: screen;
  }
  .tabs button {
    position: relative;
    z-index: 3;
    background: transparent !important;
    border-color: transparent !important;
    box-shadow: none !important;
  }
  .tabs button[aria-selected="true"],
  .ac-body.dark .tabs button[aria-selected="true"],
  .tabs button[data-stance="volt"][aria-selected="true"],
  .tabs button[data-stance="void"][aria-selected="true"] {
    background: transparent !important;
    color: #ffffff !important;
    transform: translateY(-1px);
    box-shadow: none !important;
    text-shadow: var(--ink-stroke-sm), 0 0 14px var(--el-glow);
  }

  /* 07 \xB7 Command Input \u2014 Slanted Arcade Fighting-Game Typing Combo Counter */
  .ki-combo {
    position: absolute;
    top: -4px;
    right: 16px;
    z-index: 10;
    display: flex;
    align-items: baseline;
    gap: 5px;
    padding: 4px 17px 4px 12px;
    border-radius: 3px 12px 3px 12px;
    background: linear-gradient(125deg, rgba(16, 14, 34, 0.90) 0%, var(--el-deep) 65%, var(--el-pri) 100%);
    border: 2px solid rgba(255, 255, 255, 0.72);
    box-shadow: 0 0 20px var(--el-glow), inset 0 1px 0 rgba(255, 255, 255, 0.45);
    transform: skewX(-13deg) scale(0.55) translateY(8px);
    opacity: 0;
    pointer-events: none;
    transition: opacity 150ms ease, transform 180ms cubic-bezier(0.2, 1.85, 0.35, 1), box-shadow 180ms ease;
  }
  .ki-combo.show {
    opacity: 1;
    transform: skewX(-13deg) scale(1) translateY(0);
  }
  .ki-combo.pop {
    transform: skewX(-16deg) scale(1.22, 0.90) translateY(-3px);
    box-shadow: 0 0 32px var(--el-glow), 0 0 12px #ffffff;
  }
  .ki-combo.finisher {
    background: linear-gradient(120deg, #ffffff 0%, var(--el-hot) 28%, var(--el-sec) 72%, var(--el-pri) 100%);
    border-color: #ffffff;
    box-shadow: 0 0 36px var(--el-glow), 0 0 18px #ffffff;
  }
  .ki-combo .kc-lbl {
    font-family: var(--font-anime);
    font-style: italic;
    font-size: 10px;
    font-weight: 900;
    letter-spacing: 0.12em;
    color: var(--el-hot);
    text-shadow: var(--ink-stroke-sm);
  }
  .ki-combo .kc-num {
    font-family: var(--font-anime);
    font-style: italic;
    font-size: 24px;
    line-height: 1;
    font-weight: 900;
    color: #ffffff;
    text-shadow: var(--ink-stroke), 0 0 14px var(--el-glow);
  }
  .ki-combo .kc-hits {
    font-family: var(--font-anime);
    font-style: italic;
    font-size: 11px;
    font-weight: 900;
    letter-spacing: 0.08em;
    color: #ffffff;
    text-shadow: var(--ink-stroke-sm);
  }

  /* 10 \xB7 Cut-In Alert \u2014 Molten 14-deg Diagonal Katana Bisect Seam Flash */
  .nm .bisect-seam {
    position: absolute;
    left: -14%;
    right: -14%;
    top: 50%;
    height: 5px;
    z-index: 12;
    pointer-events: none;
    border-radius: 999px;
    background: linear-gradient(90deg, transparent 0%, var(--el-pri) 12%, #ffffff 48%, var(--el-sec) 86%, transparent 100%);
    box-shadow: 0 0 16px #ffffff, 0 0 30px var(--el-glow), 0 0 48px var(--el-pri);
    transform: translateY(-50%) rotate(-10.5deg) scaleX(0);
    opacity: 0;
  }
  .nm .toast.half {
    box-shadow: 0 0 22px var(--el-glow), inset 0 1px 0 rgba(255, 255, 255, 0.36);
  }

/* \u2500\u2500 drop-in overrides: a control is just its stage, no gallery card \u2500\u2500 */
.ac-body .cell { padding: 0; min-height: 0; transform: none; will-change: auto; }
.ac-body .cell::after { display: none; }
.ac-body .cell-head { display: none; }
.ac-body .line { display: none; }
:host([status]) .ac-body .line { display: block; }

/* demo-only parts: the gallery's preset buttons, and the dropzone's pretend file */
:host(:not([demo])) .ac-body :is(.meter-chips, .clash-chips, .seal-chips, .tp-chips, .parry-chips, .drop-chips, .copy-chips) { display: none !important; }
:host(:not([demo])) .ac-body .drop-file { visibility: hidden; pointer-events: none; }
:host(:not([demo])) .ac-body .nm-send { display: none; }
`;var Vo="sounds/";function Yo(){let ge=document.documentElement,e={dark:ge.dataset.auraTheme==="dark",stepped:ge.dataset.auraMotion==="twos",el:Pt[ge.dataset.auraElement]?ge.dataset.auraElement:"arcane"},s=new Set,t=new Set,r=null;Tt.base=new URL(Vo,import.meta.url),Zt(e.el),document.head.append(Object.assign(document.createElement("style"),{textContent:":where(html, body){overflow-x:clip}"}));let p=null,i=_=>{_.adoptedStyleSheets!==void 0&&typeof CSSStyleSheet=="function"&&"replaceSync"in CSSStyleSheet.prototype?(p||(p=new CSSStyleSheet,p.replaceSync(Qt)),_.adoptedStyleSheets=[p]):_.prepend(Object.assign(document.createElement("style"),{textContent:Qt}))},k=_=>_==="thunder"?1:_==="solar"?2:0,u=()=>{for(let _ of t)_({...e})};function f(_){e.dark=_==="dark"||_===!0;for(let pe of s)pe._applyTheme();r?.setTheme(e.dark),u()}function me(_){e.stepped=_==="twos"||_===!0;for(let pe of s)pe._applyMotion();r&&(r.stepped=e.stepped),u()}function ie(_,{wave:pe=!1}={}){let le=Pt[e.el],G=Zt(_);e.el=G.id;for(let R of s)R._applyElement(G);return r?.setElement(G,{wave:pe&&le.id!==G.id}),le.id!==G.id&&Tt.elementShift?.(G.id),u(),G.id}let l=".unleash, .meter .pill, .tp, .tabs, .ki input, .seal-btn, .toast, .drop-zone, .drop-verified, .copy-bar";function v(){r&&r.trackPills([...s].flatMap(_=>[..._.shadowRoot.querySelectorAll(l)]))}function Y(_=!0){return _&&!r?(r=new _t,r.setSolo(!1),r.setTheme(e.dark),r.stepped=e.stepped,r.setElement(Pt[e.el]),v()):!_&&r&&(r.cv?.remove(),r.ok=!1,r=null),!!r}return addEventListener("resize",()=>{for(let _ of s)_._layout();r&&(r.rectsDirty=!0)}),{version:"1.0.0",ELEMENTS:Pt,ELEMENT_KEYS:ko,state:e,sound:Tt,instances:s,adopt:i,elStyleIdx:k,trackPills:v,setTheme:f,setMotion:me,setElement:ie,get theme(){return e.dark?"dark":"paper"},get motion(){return e.stepped?"twos":"smooth"},get element(){return e.el},get muted(){return Tt.muted},set muted(_){Tt.muted=!!_,u()},field:Y,get fieldOn(){return!!r},get glass(){return r},sounds(_){Tt.base=new URL(_,document.baseURI),Tt._loading=!1,Tt.buffers?.clear?.(),Tt.ctx&&Tt._loadSamples(Tt.ctx)},on(_){return t.add(_),()=>t.delete(_)},AuraLayer:zt,registerAura:bo,VfxCanvas:Ot,spawnSfx:Co,mountLiveSfx:Ao,getElement:Mo}}var dt=window.AuraClash||=Yo();function jo(ge){return new Proxy(document,{get(e,s){if(s==="getElementById")return r=>ge.getElementById(r);if(s==="querySelector")return r=>ge.querySelector(r);if(s==="querySelectorAll")return r=>ge.querySelectorAll(r);let t=Reflect.get(e,s);return typeof t=="function"?t.bind(e):t}})}var xt=class extends HTMLElement{connectedCallback(){if(this._built){dt.instances.add(this),dt.trackPills();return}this._built=!0;let e=this.constructor,s=this.attachShadow({mode:"open"});dt.adopt(s);let t=this._body=document.createElement("div");t.className="ac-body",t.innerHTML=`<section class="cell" data-k="${e.key}">${e.markup}</section><p class="sr" aria-live="polite"></p>`,s.append(t),this._cell=t.firstElementChild,this._live=t.lastElementChild,this._auras=[],this._fxs=[],this._layouts=[],dt.instances.add(this),this._applyTheme(),this._applyMotion(),t.dataset.el=dt.state.el;let r={},p=this,i={root:s,body:t,cell:this._cell,host:this,document:jo(s),soloKey:this.hasAttribute("featured")?e.key:null,state:dt.state,ELEMENTS:dt.ELEMENTS,getElement:dt.getElement,elStyleIdx:dt.elStyleIdx,sound:dt.sound,spawnSfx:dt.spawnSfx,mountLiveSfx:dt.mountLiveSfx,layoutCallbacks:this._layouts,api:new Proxy(r,{set(u,f,me){u[f]=me;for(let[ie,l]of Object.entries(Object.getOwnPropertyDescriptors(me)))ie in e.prototype&&!(ie in HTMLElement.prototype)||ie in HTMLElement.prototype&&ie!=="focus"&&ie!=="blur"||Object.defineProperty(p,ie,{...l,configurable:!0});return!0}}),makeAura:(u,f)=>{let me=dt.registerAura(new dt.AuraLayer(u,f));return me.dark=dt.state.dark,me.stepped=dt.state.stepped,me._followEl=f?.followElement!==!1,me._followEl&&dt.ELEMENTS[dt.state.el]&&me.setPalette(dt.ELEMENTS[dt.state.el].aura),f?.mode==="brushRibbon"&&(me.p2=dt.elStyleIdx(dt.state.el)),this._auras.push(me),me},makeFx:(u,f)=>{let me=new dt.VfxCanvas(u,f);return me.dark=dt.state.dark,me.stepped=dt.state.stepped,this._fxs.push(me),me},shake(u,f=6,me=260){u?.animate([{transform:`translate(${f}px, ${-f*.7}px)`},{transform:`translate(${-f*.9}px, ${f*.6}px)`},{transform:`translate(${f*.65}px, ${f*.4}px)`},{transform:`translate(${-f*.4}px, ${-f*.3}px)`},{transform:"translate(0, 0)"}],{duration:me,easing:"linear"})},flashHot:(u,f=900)=>{u?.classList.add("hot"),this.classList.add("aura-hot"),this.style.zIndex="6",clearTimeout(this._hotTimer),this._hotTimer=setTimeout(()=>{u?.classList.remove("hot"),this.classList.remove("aura-hot"),this.style.zIndex=""},f)},rgbRecoil(u){u&&(u.classList.remove("rgb-hit"),u.offsetWidth,u.classList.add("rgb-hit"),clearTimeout(u._rgbTimer),u._rgbTimer=setTimeout(()=>u.classList.remove("rgb-hit"),155))},emit:(u,f)=>this.dispatchEvent(new CustomEvent(u,{detail:f,bubbles:!0,composed:!0})),announce:u=>{this._live.textContent="",requestAnimationFrame(()=>{this._live.textContent=u})}};this._ctx=i;let k=this._cell.querySelector(".line");k&&new MutationObserver(()=>this.dispatchEvent(new CustomEvent("aura-status",{detail:k.textContent,bubbles:!0,composed:!0}))).observe(k,{childList:!0,characterData:!0,subtree:!0}),this.setup(i),this.bridge?.(i),new ResizeObserver(()=>this._layout()).observe(this),dt.trackPills()}disconnectedCallback(){dt.instances.delete(this),dt.trackPills()}_layout(){cancelAnimationFrame(this._lr),this._lr=requestAnimationFrame(()=>{for(let e of this._layouts)e();dt.glass&&(dt.glass.rectsDirty=!0)})}_applyTheme(){this._body?.classList.toggle("dark",dt.state.dark);for(let e of this._auras||[])e.dark=dt.state.dark;for(let e of this._fxs||[])e.dark=dt.state.dark}_applyMotion(){for(let e of this._auras||[])e.stepped=dt.state.stepped;for(let e of this._fxs||[])e.stepped=dt.state.stepped}_applyElement(e){if(!this._body)return;this._body.dataset.el=e.id;for(let t of this._auras)t._followEl!==!1&&t.setPalette(e.aura),t.mode===8&&(t.p2=dt.elStyleIdx(e.id));let s=["dv-cr-0","dv-cr-1","dv-cr-2"].map(t=>this.shadowRoot.getElementById(t));[e.hex.crest0,e.hex.crest1,e.hex.crest2].forEach((t,r)=>s[r]?.setAttribute("stop-color",t)),this.onElement?.(e)}};function bt(ge,e){return customElements.get(ge)||customElements.define(ge,e),e}var Ko=`
<div class="stage" id="s-button">
  <button class="unleash" type="button">Unleash</button>
</div>
<p class="line" id="l-button">Hold to build pressure, release for a 2-frame impact burst.</p>
`,eo=class extends xt{static key="button";static markup=Ko;setup(e){let{document:s,soloKey:t,state:r,ELEMENTS:p,getElement:i,elStyleIdx:k,sound:u,spawnSfx:f,mountLiveSfx:me,layoutCallbacks:ie,api:l,makeAura:v,makeFx:Y,shake:_,flashHot:pe,rgbRecoil:le,announce:G}=e;(()=>{let R=s.getElementById("s-button"),we=R.closest(".cell"),c=R.querySelector(".unleash"),n=s.getElementById("l-button"),D=Y(R,{z:8,bleed:32}),A=v(R,{mode:"celKiFlame",palette:"arcane",height:92,speed:1.35,z:1}),C=v(R,{mode:"burstFlare",palette:"solar",speed:1.5,z:2}),g=-1,O=480,B=null,$=!1,X=!1,Ce=0,ce=.78;function Ve(){let q=R.clientWidth,j=R.clientHeight,S=Math.min(340,Math.max(250,Math.min(q,j)*1.15));C.place((q-S)/2,(j-S)/2,S,S,{cx:S/2,cy:S/2,hw:70,hh:26,r:14});let F=c.offsetWidth||168,J=c.offsetHeight||52,Le=Math.max(280,F+120),Ue=228,We=(q-Le)/2,Oe=j/2-Ue+J/2+24;A.place(We,Oe,Le,Ue,{cx:Le/2,cy:Ue-J/2-24,hw:F/2-2,hh:J/2-2,r:J/2})}ie.push(Ve),Ve(),A.level=ce,A.snap(1),function q(j){requestAnimationFrame(q);let F=$?1.12+Ce*.36:X?1.14:t?.78:.56;if(ce+=(F-ce)*.14,A.level=ce,A.speed=$?2.1:X?1.62:t?1.28:1.12,g>=0){let J=(j-g)/O;J>=1?(g=-1,C.snap(0)):(C.p1=J,C.snap(1))}}(performance.now()),c.addEventListener("pointerenter",()=>{X=!0}),c.addEventListener("pointerleave",()=>{X=!1});function Ae(q=1){pe(we,950),Ve();let j=R.clientWidth/2,S=R.clientHeight/2,F=.92+q*.24;c.classList.remove("down"),c.classList.remove("sheen"),c.offsetWidth;let J=i();u.unleash(),D.impactFrame(j,S,{rMax:126*F,spikes:28,dur:370,colors:J.hex.sparks}),g=performance.now(),O=460+q*100,C.p1=.01,C.snap(1),setTimeout(()=>{c.classList.add("rebound","sheen"),_(R,7*F,260),le(c),D.ring(j,S,{r0:26,r1:125*F,dur:400,color:J.hex.sec,outerColor:J.hex.pri,width:9}),D.ring(j,S,{r0:22,r1:112*F,dur:360,color:J.hex.ring,outerColor:J.hex.ringOut,width:6,aspect:.44,tilt:-.26}),D.sparks(j,S,{n:Math.round(24*F),speed:300*F,dur:580,debris:!0,size:4.8,colors:J.hex.sparks});for(let Le=0;Le<2;Le++){let Ue=(Le===0?-.45:2.65)+(Math.random()-.5)*.4;D.bolt(j+Math.cos(Ue)*32,S+Math.sin(Ue)*18,j+Math.cos(Ue)*116*F,S+Math.sin(Ue)*86*F,{dur:240,width:2.4,jag:.26,midColor:J.hex.boltMid,outerColor:J.hex.boltOut,outerColorDark:J.hex.boltDark})}f(R,"\u30C9\u30B4\u30A9\u30F3!",{x:j+26,y:S-66,palette:J.sfx,size:30,tilt:-12,dur:760}),setTimeout(()=>c.classList.remove("rebound"),160)},45),n.textContent=q>1.2?"OVERCHARGED FINISHER! Full impact frame + debris scatter.":"FINISHING BLOW! 2-frame B&W impact burst + ki flare.",G("Unleash finishing blow triggered")}function ae(){if($)return;$=!0,Ce=.7,c.classList.add("down"),n.textContent="Building pressure\u2026 release to detonate!";let q=R.clientWidth/2,j=R.clientHeight/2,S=i();D.compressRings(q,j,{hw:(c.offsetWidth||168)/2,hh:(c.offsetHeight||52)/2,dur:380,pri:S.hex.pri,sec:S.hex.sec}),B=setInterval(()=>{Ce=Math.min(1.55,Ce+.16);let F=R.clientWidth/2,J=R.clientHeight/2,Le=i();D.compressRings(F,J,{hw:(c.offsetWidth||168)/2,hh:(c.offsetHeight||52)/2,dur:320,pri:Le.hex.pri,sec:Le.hex.sec}),D.sparks(F,J,{n:5,speed:95,dur:240,colors:Le.hex.sparks,gravity:-20,size:3}),u.crackle(1.2+Ce*.4)},150)}function ot(){$&&($=!1,clearInterval(B),Ae(Ce))}c.addEventListener("pointerdown",q=>{q.button===0&&(c.setPointerCapture?.(q.pointerId),ae())}),c.addEventListener("pointerup",ot),c.addEventListener("pointercancel",()=>{$=!1,clearInterval(B),c.classList.remove("down")}),c.addEventListener("keydown",q=>{(q.key==="Enter"||q.key===" ")&&!q.repeat&&(q.preventDefault(),c.classList.add("down"),setTimeout(()=>Ae(1),90))}),l.button={fire:Ae}})()}bridge({root:e}){let s=this._btn=e.querySelector(".unleash"),t=this.getAttribute("label")||this.textContent.trim();t&&(s.textContent=t),s.disabled=this.hasAttribute("disabled")}get disabled(){return this.hasAttribute("disabled")}set disabled(e){this.toggleAttribute("disabled",!!e),this._btn&&(this._btn.disabled=!!e)}};bt("aura-button",eo);var $o=`
<div class="stage" id="s-slider">
  <div class="clash-wrap">
    <div class="clash" id="clash-box">
      <div class="rail"></div>
      <div class="thumb" id="clash-thumb"></div>
      <div class="val" id="clash-val">50%</div>
      <input type="range" min="0" max="100" value="50" aria-label="Beam clash power balance">
    </div>
    <div class="clash-chips" aria-label="Jump to beam clash stage">
      <button class="chip" type="button" data-cs="demo">Demo Clash</button>
      <button class="chip" type="button" data-cs="50">50% Deadlock</button>
      <button class="chip" type="button" data-cs="82">82% Overpower</button>
      <button class="chip" type="button" data-cs="100">100% Break</button>
    </div>
  </div>
</div>
<p class="line" id="l-slider">Deadlock. Drag right or left to overpower and break the opposing beam.</p>
`,to=class extends xt{static key="slider";static markup=$o;setup(e){let{document:s,soloKey:t,state:r,ELEMENTS:p,getElement:i,elStyleIdx:k,sound:u,spawnSfx:f,mountLiveSfx:me,layoutCallbacks:ie,api:l,makeAura:v,makeFx:Y,shake:_,flashHot:pe,rgbRecoil:le,announce:G}=e;(()=>{let R=s.getElementById("s-slider"),we=R.closest(".cell"),c=s.getElementById("clash-box"),n=s.getElementById("clash-thumb"),D=c.querySelector("input"),A=s.getElementById("clash-val"),C=s.getElementById("l-slider"),g=112,O=16,B=165,$=120,X=v(c,{mode:"beamClash",palette:"solar",speed:1.1,z:4}),Ce=v(c,{mode:"brushRibbon",palette:"arcane",speed:1.45,z:8}),ce=Y(c,{z:2,bleed:175}),Ve=Y(c,{z:7,bleed:195}),Ae=50,ae=50,ot=0,q=0,j=!1,S=0,F=1,J=0,Le=0,Ue=0,We=0,Oe=0,Ee=0,ue=0,st=0,rt=null,at=-1;function d(m,L){rt&&(rt.remove(),rt=null),m&&(rt=me(c,m,L))}let je=[{a:-2.55,len:68,w:4.4,kinks:[.14,-.18,.12]},{a:-1.9,len:56,w:3.8,kinks:[-.12,.16,-.1]},{a:-.95,len:64,w:4.2,kinks:[.16,-.14,.11]},{a:-.35,len:74,w:4.8,kinks:[-.11,.15,-.09]},{a:.42,len:76,w:4.8,kinks:[.12,-.16,.1]},{a:1.05,len:62,w:4.2,kinks:[-.14,.12,-.08]},{a:1.95,len:58,w:4,kinks:[.11,-.13,.09]},{a:2.55,len:70,w:4.6,kinks:[-.15,.14,-.1]}],h=[...Array(26)].map((m,L)=>({u:Math.random(),yOff:(Math.random()-.5)*92,spd:.45+Math.random()*.85,sz:3.4+Math.random()*5.6,rot:Math.random()*6.28,rv:(Math.random()-.5)*9.5,isStreak:L%3===0,alpha:0})),ve=[];function Ie(m,L,{rx:U=14,ry:Q=44,col:be="#38e4ff",outer:Te="#1c56ff",dur:Z=420}={}){ve.push({x:m,dir:L,rx:U,ry:Q,col:be,outer:Te,dur:Z,t0:performance.now()})}function $e(m,L,U,Q,be,Te,{phase:Z,speed:Re,color:te,core:qe,ampY:De,width:a,alpha:M,dir:N}){if(M<=.02||Math.abs(U-L)<24)return;let se=44,ye=Q*.001*Re+Z,K=2.1;m.save(),be&&(m.globalCompositeOperation="lighter");let de=[],Pe=()=>{if(de.length<3){de=[];return}let _e=(ze,V,Ge)=>{let He=[],Xe=[];for(let Ye=0;Ye<de.length;Ye++){let lt=Ye/(de.length-1),tt=Math.pow(Math.sin(lt*Math.PI),.72),ke=ze*tt*.5,Ne=de[Math.max(0,Ye-1)],Qe=de[Math.min(de.length-1,Ye+1)],Be=Qe[0]-Ne[0],et=Qe[1]-Ne[1],Ze=Math.hypot(Be,et)||1,ct=-et/Ze,pt=Be/Ze;He.push([de[Ye][0]+ct*ke,de[Ye][1]+pt*ke]),Xe.push([de[Ye][0]-ct*ke,de[Ye][1]-pt*ke])}m.beginPath(),m.moveTo(He[0][0],He[0][1]);for(let Ye=1;Ye<He.length;Ye++)m.lineTo(He[Ye][0],He[Ye][1]);for(let Ye=Xe.length-1;Ye>=0;Ye--)m.lineTo(Xe[Ye][0],Xe[Ye][1]);m.closePath(),m.globalAlpha=Ge*M,m.fillStyle=V,m.fill()};_e(a*(be?3:2),te,.24),_e(a*1.15,te,.88),_e(a*.42,qe,.98),de=[]};for(let _e=0;_e<=se;_e++){let ze=_e/se,V=Math.sin(ze*Math.PI),Ge=ze*Math.PI*2*K-ye*7.2*N,He=Math.cos(Ge);if(Te==="front"?He>=-.06:He<=.06){let Ye=L+(U-L)*ze,lt=Math.sin(ze*15-ye*13*N)*4.2*V,tt=g+Math.sin(Ge)*De*(.38+.72*V)+lt;de.push([Ye,tt])}else Pe()}Pe(),m.restore()}ce.addPersistent((m,L,U)=>{let Q=c.clientWidth,be=O,Te=Q-O,Z=be+(Te-be)*(ae/100),Re=Math.min(1,Math.max(0,J)),te=Math.min(1,Math.max(0,J-1)),qe=F>=0,De=te>.1?1:Re>.1?.78*Re:0;if(Le+=(De-Le)*.14,Le>.02){let N=te>.2?qe?Te-4:be+4:Z+(qe?18:-18),se=.74+.26*Math.sin(L*.015);if(m.save(),te>.05){let ye=m.createRadialGradient(N,g,6,N,g,76);ye.addColorStop(0,U?`rgba(255, 190, 46, ${.34*te*se})`:`rgba(26, 20, 38, ${.28*te})`),ye.addColorStop(.55,qe?`rgba(40, 210, 255, ${.14*te})`:`rgba(232, 25, 74, ${.14*te})`),ye.addColorStop(1,"rgba(0,0,0,0)"),m.fillStyle=ye,m.beginPath(),m.ellipse(N,g,76,56,0,0,Math.PI*2),m.fill()}for(let ye of je){let K=.65+.55*te,de=[[N,g]],Pe=ye.a;for(let V=0;V<ye.kinks.length;V++){Pe+=ye.kinks[V];let Ge=ye.len*K*(V+1)/ye.kinks.length;de.push([N+Math.cos(Pe)*Ge,g+Math.sin(Pe)*Ge*.76])}let _e=[],ze=[];for(let V=0;V<de.length;V++){let Ge=V/(de.length-1),He=ye.w*(.85+.35*te)*Math.pow(1-Ge,1.3)*.5,Xe=de[V],Ye=de[Math.min(de.length-1,V+1)],lt=de[Math.max(0,V-1)],tt=Ye[0]-lt[0],ke=Ye[1]-lt[1],Ne=Math.hypot(tt,ke)||1,Qe=-ke/Ne,Be=tt/Ne;_e.push([Xe[0]+Qe*He,Xe[1]+Be*He]),ze.push([Xe[0]-Qe*He,Xe[1]-Be*He])}m.globalAlpha=Le,m.fillStyle=U?"#181326":"#21182c",m.beginPath(),m.moveTo(_e[0][0],_e[0][1]);for(let V=1;V<_e.length;V++)m.lineTo(_e[V][0],_e[V][1]);for(let V=ze.length-1;V>=0;V--)m.lineTo(ze[V][0],ze[V][1]);m.closePath(),m.fill(),m.strokeStyle=qe?"#58ecff":"#ffcb38",m.lineWidth=1.2+.7*te,m.globalAlpha=Le*se*(.65+.35*te),m.beginPath(),m.moveTo(de[0][0],de[0][1]);for(let V=1;V<de.length-1;V++)m.lineTo(de[V][0],de[V][1]);m.stroke()}m.restore()}if(Re>.15){let N=Math.floor(L/65),se=te>.2?22:12;m.save(),U&&(m.globalCompositeOperation="lighter");for(let ye=0;ye<se;ye++){let K=Math.sin(ye*19.13+N*71.7)*43758.5453,de=K-Math.floor(K),Pe=(ye/(se-1)-.5)*(te>.2?128:82)+(de-.5)*14,_e=(42+de*64)*(.7+.5*te),ze=Math.min(Q+78,Te+92),V=Math.max(-78,be-92),Ge=qe?Math.min(ze-_e,be+48+de*(Q-95+te*52)):Math.max(V+_e,Te-48-de*(Q-95+te*52)),He=Ge+(qe?_e:-_e),Xe=m.createLinearGradient(Ge,g+Pe,He,g+Pe),Ye=ye%3===0?qe?"#38e4ff":"#ffbe2e":U?"#ffffff":"#251a34";Xe.addColorStop(0,"rgba(0,0,0,0)"),Xe.addColorStop(.5,Ye),Xe.addColorStop(1,"rgba(0,0,0,0)"),m.strokeStyle=Xe,m.globalAlpha=(Re*.32+te*.34)*(.4+.6*de),m.lineWidth=1.1+de*1.8,m.beginPath(),m.moveTo(Ge,g+Pe),m.lineTo(He,g+Pe),m.stroke()}m.restore()}if(Re>.08){let N=qe?be+6:Te-6,se=qe?te>.2?Te+118*te:Z:te>.2?be-118*te:Z;$e(m,N,se,L,U,"back",{phase:0,speed:1.35+te*.65,color:qe?"#1472ff":"#e8194a",core:qe?"#d8fbff":"#fff2a8",ampY:26+18*te,width:4.8+1.6*te,alpha:Math.min(.92,Re*.85+te*.2),dir:F}),(te>.1||Re>.55)&&$e(m,N,se,L,U,"back",{phase:Math.PI,speed:1.55+te*.7,color:qe?"#38e4ff":"#ffbe2e",core:"#ffffff",ampY:32+22*te,width:3.6+1.4*te,alpha:Math.min(.88,Re*.65+te*.35),dir:F})}let a=te>.1?1:Re>.1?.82*Re:.16,M=.016;for(let N of h){if(N.alpha+=(a-N.alpha)*.12,N.alpha<.02)continue;N.u+=N.spd*(.55+Re*.9+te*1.1)*M,N.u>1&&(N.u=0,N.yOff=(Math.random()-.5)*(66+te*52)),N.rot+=N.rv*M;let se=(110+te*115)*N.u,K=(te>.2?qe?Te-36:be+36:Z-F*38)+F*se,de=g+N.yOff*(.65+.55*N.u)-Math.sin(N.u*Math.PI)*18,Pe=Math.sin(N.u*Math.PI)*N.alpha,_e=N.sz*(.85+.35*te);if(m.save(),m.translate(K,de),m.globalAlpha=Pe*.92,N.isStreak){U&&(m.globalCompositeOperation="lighter");let ze=_e*(3.2+2.8*te);m.fillStyle=qe?"#58ecff":"#ffcf38",m.beginPath(),m.moveTo(F*ze,0),m.lineTo(0,_e*.36),m.lineTo(-F*ze*.45,0),m.lineTo(0,-_e*.36),m.closePath(),m.fill()}else m.rotate(N.rot),m.fillStyle=U?"#3c3458":"#2e263f",m.strokeStyle=qe?"#66e4ff":"#ffcf38",m.lineWidth=1.4,m.beginPath(),m.moveTo(-_e,_e*.3),m.lineTo(-_e*.28,-_e*.85),m.lineTo(_e*.92,-_e*.24),m.lineTo(_e*.44,_e*.78),m.closePath(),m.fill(),m.stroke();m.restore()}}),Ve.addPersistent((m,L,U)=>{let Q=c.clientWidth,be=O,Te=Q-O,Z=be+(Te-be)*(ae/100),Re=Math.min(1,Math.max(0,J)),te=Math.min(1,Math.max(0,J-1)),qe=F>=0;if(Re>.08){let De=qe?be+6:Te-6,a=qe?te>.2?Te+118*te:Z:te>.2?be-118*te:Z;$e(m,De,a,L,U,"front",{phase:0,speed:1.35+te*.65,color:qe?"#1472ff":"#e8194a",core:qe?"#d8fbff":"#fff2a8",ampY:26+18*te,width:4.8+1.6*te,alpha:Math.min(.96,Re*.9+te*.15),dir:F}),(te>.1||Re>.55)&&$e(m,De,a,L,U,"front",{phase:Math.PI,speed:1.55+te*.7,color:qe?"#38e4ff":"#ffbe2e",core:"#ffffff",ampY:32+22*te,width:3.6+1.4*te,alpha:Math.min(.94,Re*.72+te*.3),dir:F})}for(let De=ve.length-1;De>=0;De--){let a=ve[De],M=(L-a.t0)/a.dur;if(M<0)continue;if(M>=1){ve.splice(De,1);continue}let N=1-Math.pow(1-M,2.4),se=a.rx*(.55+N*1.15),ye=a.ry*(.55+N*1.15),K=a.x+a.dir*N*68,de=(1-M)*.95;m.save(),U&&(m.globalCompositeOperation="lighter"),m.globalAlpha=de,m.strokeStyle=a.outer,m.lineWidth=6.5*(1-M*.65),m.beginPath(),m.ellipse(K,g,se,ye,0,0,Math.PI*2),m.stroke(),m.strokeStyle=a.col,m.lineWidth=2.8*(1-M*.55),m.beginPath(),m.ellipse(K,g,se,ye,0,0,Math.PI*2),m.stroke(),m.restore()}});function z(){let m=c.clientWidth,L=c.clientHeight;X.place(-B,-$,m+B*2,L+$*2,{cx:B+m/2,cy:$+g,hw:m/2-O,hh:14,r:14})}ie.push(z),z(),X.snap(1);function w(m,L){let U=c.clientWidth,Q=O,be=U-O,Te=Q+(be-Q)*(ae/100),Z=F>=0;for(let Re=0;Re<m;Re++){let te,qe,De,a,M=2,N=210,se=.28;if(L==="break"){let K=Z?be:Q;if(Math.random()<.45)te=Z?Q+Math.random()*(U*.55):be-Math.random()*(U*.55),De=K+F*(30+Math.random()*115),qe=g+(Math.random()-.5)*44,a=g+(Math.random()-.5)*96,M=2.8+Math.random()*.9,N=250;else{let Pe=(Math.random()-.5)*2.4+(Z?0:Math.PI),_e=72+Math.random()*110;te=K,qe=g,De=K+Math.cos(Pe)*_e,a=g+Math.sin(Pe)*_e*.78,M=2.5,N=240,se=.31}}else if(L==="ovp")te=Te-F*(18+Math.random()*90),De=Te+F*(28+Math.random()*95),qe=g+(Math.random()-.5)*52,a=g+(Math.random()-.5)*68,M=2.3,N=220;else{let K=26+q*24,de=24+q*18;te=Te-K*(.4+Math.random()*.7),De=Te+K*(.4+Math.random()*.7),qe=g+(Math.random()-.5)*de*1.4,a=g+(Math.random()-.5)*de*1.4}let ye=(L==="break"||L==="ovp")&&Math.random()<.36;Ve.bolt(te,qe,De,a,{dur:N,width:M,jag:se,midColor:ye?"#ffe878":Z?"#78f2ff":"#ffd86b",outerColor:ye?"#e8194a":Z?"#1c4eff":"#d9224a",outerColorDark:ye?"#ff9824":Z?"#38b6ff":"#ff6a2b"})}}function y(m,L,U=!1){S=m,F=L;let Q=F>=0;if(c.classList.toggle("ovp-cyan",S===1&&Q),c.classList.toggle("ovp-red",S===1&&!Q),c.classList.toggle("brk-cyan",S===2&&Q),c.classList.toggle("brk-red",S===2&&!Q),t==="slider"){let te=s.getElementById("x-steps");te&&te.querySelectorAll("span[data-st]").forEach(qe=>{qe.classList.toggle("on",Number(qe.dataset.st)===S)})}let be=c.clientWidth,Te=O,Z=be-O,Re=Te+(Z-Te)*(Ae/100);if(S===0){d("\u30AE\u30AE\u30AE\u30C3!",{x:be*.5+78,y:g-62,palette:"cyan",size:20,tilt:-10,tremble:1.5}),C.textContent="Deadlock. Drag right or left to overpower and break the opposing beam.";return}if(S===1)d("\u62BC\u305B\u30C3!!",{x:Q?be*.36:be*.64,y:g-66,palette:Q?"cyan":"solar",size:25,tilt:Q?-10:10,tremble:2}),U||(u.beamPush(),_(R,8,260),pe(we,1100),w(4,"ovp"),Ie(Re,F,{rx:14,ry:48,col:Q?"#78f2ff":"#ffe478",outer:Q?"#1458ff":"#e8194a",dur:420}),Ve.sparks(Re,g,{n:26,speed:290,dur:480,debris:!0,size:4.4,colors:Q?["#38e4ff","#1c64ff","#ffffff","#ffbe2e"]:["#ffbe2e","#e8194a","#ffffff"]}),f(c,"\u30D0\u30C1\u30D0\u30C1\u30C3!!",{x:Math.max(92,Math.min(be-92,Re)),y:g+66,palette:Q?"cyan":"solar",size:27,tilt:Q?-11:11,dur:780})),C.textContent=Q?"OVERPOWERING \u2014 Cyan beam surging with helical ribbons & rail fractures!":"OVERPOWERING \u2014 Solar Crimson beam crushing the opposing beam!";else if(S===2){let te=Q?Z:Te;d("\u5B8C\u5168\u6483\u7834!!",{x:Q?be*.36:be*.64,y:g-74,palette:Q?"cyan":"overdrive",size:28,tilt:Q?-10:10,tremble:2.7}),ue=performance.now()-450,U||(u.beamBreak(),_(R,16,440),le(c),pe(we,1600),Ve.impactFrame(te,g,{rMax:185,spikes:34,dur:430,colors:Q?["#38e4ff","#ffbe2e","#ffffff","#1c56ff"]:["#ffbe2e","#ff244e","#ffffff","#38e4ff"]}),Ie(te-F*62,F,{rx:14,ry:44,col:"#ffe878",outer:"#ff8a18",dur:520}),Ie(te-F*26,F,{rx:18,ry:60,col:"#78f2ff",outer:"#1462ff",dur:560}),Ie(te+F*2,F,{rx:20,ry:68,col:"#ffffff",outer:Q?"#24dcff":"#e8194a",dur:600}),Ve.ring(te,g,{r0:20,r1:172,dur:480,color:"#ffe478",outerColor:Q?"#1c64ff":"#e8194a",width:10}),w(9,"break"),Ve.sparks(te,g,{n:52,speed:370,dur:660,debris:!0,size:5.2,colors:Q?["#38e4ff","#ffbe2e","#ffffff","#1c56ff"]:["#ffbe2e","#ff2450","#ffffff","#38e4ff"]}),f(c,"\u30C9\u30A9\u30A9\u30A9\u30F3!!",{x:Q?be*.8:be*.2,y:g+72,palette:"impact",size:36,tilt:Q?-11:11,dur:1080})),C.textContent=Q?"100% MAX \u2014 BEAM BREAK FINISH! Right endcap obliterated!":"0% BREAK \u2014 SOLAR BEAM FINISH! Left endcap obliterated!",G(Q?"Beam Clash 100 percent Beam Break Finish":"Beam Clash 0 percent Solar Finish")}}function T(m){let L=c.clientWidth,U=O,Q=L-O,be=U+(Q-U)*(m/100);n&&(n.style.left=be+"px");let Te=Math.max(66,Math.min(L-72,be));A.style.left=Te+"px",S===2?A.textContent=F>=0?"100% MAX!":"0% BREAK!":A.textContent=Math.round(m)+"%",A.classList.toggle("red-lead",m<48);let Z=Math.max(-18,Math.min(18,-10-ot*.42));return A.style.transform=`translateX(-50%) skewX(${Z.toFixed(1)}deg) scale(${(1+q*.08).toFixed(3)})`,be}function b(m,L=!0,U=!1){let Q=Math.max(0,Math.min(100,m)),be=Q-Ae;Ae=Q,D.value=String(Math.round(Q)),ot=ot*.42+be*.85,q=Math.min(1.5,q+Math.abs(be)*.08+.35),U||pe(we,750);let Te=c.clientWidth,Z=O+(Te-O*2)*(Ae/100),Re=performance.now(),te=Math.abs(Ae-50),qe=Ae>=50?1:-1,De=te>=46?2:te>=18?1:0;if((De!==S||De>0&&qe!==F)&&y(De,qe,U),!U&&L&&Math.abs(be)>=2&&Re-Oe>45){Oe=Re;let a=be>0?0:Math.PI;Ve.sparks(Z,g,{n:8,speed:205+Math.abs(be)*9,dur:360,dir:a+(Math.random()<.5?-1.15:1.15),spread:1.4,colors:be>0?["#38e4ff","#1c64ff","#ffffff"]:["#ffbe2e","#ff2450","#ffffff"],gravity:85,size:3.6}),Math.abs(be)>=5&&Re-Ue>380&&(Ue=Re,u.beamSweep(Ae/100))}}function E(){at=performance.now(),S=-1,J=0,Le=0,b(50,!1,!0),ae=50,y(0,1,!0)}function I(m){let L=[[0,50],[.45,46],[.85,55],[1.2,49],[1.55,63],[1.95,76],[2.45,84],[2.95,79],[3.35,92],[3.65,100],[6.3,100]];for(let U=0;U<L.length-1;U++){let[Q,be]=L[U],[Te,Z]=L[U+1];if(m<=Te){let Re=Math.max(0,Math.min(1,(m-Q)/Math.max(.001,Te-Q))),te=Re*Re*(3-2*Re);return be+(Z-be)*te}}return 100}D.addEventListener("pointerdown",()=>{at=-1,j=!0,q=Math.max(q,.75)}),window.addEventListener("pointerup",()=>{j=!1}),D.addEventListener("input",()=>{at=-1,b(+D.value,!0,!1)}),R.querySelectorAll(".clash-chips .chip[data-cs]").forEach(m=>{m.addEventListener("click",()=>{let L=m.dataset.cs;L==="demo"?E():(at=-1,b(+L,!0,!1))})});let H=[{txt:"\u30D0\u30EA\u30D0\u30EA\u30C3!",pal:"cyan"},{txt:"\u30B4\u30B4\u30B4\u30B4!!",pal:"solar"},{txt:"\u30D0\u30C1\u30C3!",pal:"cyan"}];y(0,1,!0),function m(L){if(requestAnimationFrame(m),at>=0){let qe=(L-at)/1e3,De=I(qe);b(De,!1,!1),qe>6.35&&(at=-1)}ae+=(Ae-ae)*(r.stepped?.36:.24),ot*=.86;let U=Math.abs(ae-50),Q=S===2?2:S===1?Math.min(1,(U-14)/26):0;J+=(Q-J)*.16,q=Math.max(S===2?1.35:S===1?.85:j?.6:.18,q*.92);let Te=T(ae);X.p1=B+Te,X.p2=Math.max(-1,Math.min(1,ot*.08+(ae-50)/42)),X.p3=q,X.level=J,X.speed=1.15+J*.55;let Z=260,Re=160;Ce.place(Te-Z*.5,g-Re*.5,Z,Re,{cx:Z*.5,cy:Re*.5,hw:66,hh:14,r:14});let te=t?.84:S>0||j?.88:.58;if(Ce.level=te+Math.min(.58,J*.28+q*.18),Ce.p1=Math.min(1,q*.65),Ce.p2=k(r.el),Ce.snap(1),S===0&&rt?.el){let qe=c.clientWidth;rt.el.style.left=Math.min(qe-52,Te+82)+"px"}if(X.visible){let qe=S===2?115:S===1?210:j?160:760;if(L-We>qe+Math.random()*(S===2?85:180)&&(We=L,S===2?w(Math.random()<.5?3:4,"break"):S===1?w(2,"ovp"):w(1,"deadlock")),S>=1){let De=S===2?320:680;if(L-Ee>De){Ee=L;let a=c.clientWidth,M=F>=0,N=O,se=a-O,ye=S===2?M?se-44:N+44:Te-F*34,K=Math.random()<.45;Ie(ye,F,{rx:S===2?16:11,ry:S===2?56:36,col:K?"#ffe878":"#78f2ff",outer:K?"#ff8a18":"#1462ff",dur:S===2?480:420})}}if(S===2&&L-ue>1250){ue=L;let De=c.clientWidth,a=H[st++%H.length],M=st%2===0;f(c,a.txt,{x:F>=0?M?De*.24:De*.84:M?De*.76:De*.16,y:M?g-74:g+58,palette:a.pal,size:21,tilt:F>=0?-12:12,dur:740})}}}(performance.now()),l.slider={get value(){return Ae},get stage(){return S},demo:E,set(m){at=-1,b(m,!0,!1)}}})()}bridge({root:e,emit:s}){let t=this._input=e.querySelector("input[type=range]");t.addEventListener("change",()=>s("change",this.value)),this.getAttribute("label")&&t.setAttribute("aria-label",this.getAttribute("label")),this.hasAttribute("value")&&this.set(+this.getAttribute("value"))}get value(){return+this._input.value}set value(e){this.set(Math.max(0,Math.min(100,+e)))}};bt("aura-slider",to);var Zo=`
<div class="stage" id="s-meter">
  <div class="meter-wrap">
    <div class="meter" role="progressbar" aria-label="Super meter" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" tabindex="0">
      <div class="lv">LV.0</div>
      <div class="pill">
        <div class="fill"></div>
        <i class="seg" style="left:33.33%"></i>
        <i class="seg" style="left:66.66%"></i>
        <b class="num" style="left:16.66%">1</b>
        <b class="num" style="left:50%">2</b>
        <b class="num" style="left:83.33%">3</b>
      </div>
    </div>
    <div class="meter-chips" aria-label="Jump to meter level">
      <button class="chip" type="button" data-lv="replay">Replay</button>
      <button class="chip" type="button" data-lv="1">LV.1</button>
      <button class="chip" type="button" data-lv="2">LV.2</button>
      <button class="chip" type="button" data-lv="3">LV.3 Max</button>
    </div>
  </div>
</div>
<p class="line" id="l-meter">Charging super gauge. Click bar or pick a stage.</p>
`,oo=class extends xt{static key="meter";static markup=Zo;setup(e){let{document:s,soloKey:t,state:r,ELEMENTS:p,getElement:i,elStyleIdx:k,sound:u,spawnSfx:f,mountLiveSfx:me,layoutCallbacks:ie,api:l,makeAura:v,makeFx:Y,shake:_,flashHot:pe,rgbRecoil:le,announce:G}=e;(()=>{let R=s.getElementById("s-meter"),we=R.closest(".cell"),c=R.querySelector(".meter"),n=c.querySelector(".pill"),D=c.querySelector(".fill"),A=c.querySelector(".lv"),C=s.getElementById("l-meter"),g=140,O=36,B=g+O/2,$=136,X=104,Ce=92,ce=v(c,{mode:"flameBar",palette:"solar",height:20,speed:1.3,z:4}),Ve=Y(c,{z:2,bleed:140}),Ae=Y(c,{z:7,bleed:160}),ae=0,ot=100,q=0,j=e.host.hasAttribute("demo")&&(!t||t==="meter"),S=0,F=0,J=0,Le=0,Ue=0,We=0,Oe=0,Ee=null,ue=()=>Math.max(120,n.offsetWidth||c.clientWidth);function st(b,E){Ee&&(Ee.remove(),Ee=null),b&&(Ee=me(c,b,E))}let rt=[{ox:.14,a:2.32,len:84,w:5,minLv:2,kinks:[.1,-.14,.08]},{ox:.34,a:1.92,len:74,w:4.5,minLv:2,kinks:[-.09,.12,-.07]},{ox:.52,a:1.54,len:92,w:5.6,minLv:2,kinks:[.08,-.11,.1]},{ox:.68,a:1.18,len:78,w:4.8,minLv:2,kinks:[-.11,.09,-.08]},{ox:.86,a:.78,len:88,w:5.2,minLv:2,kinks:[.09,.12,-.1]},{ox:.04,a:2.75,len:105,w:6,minLv:3,kinks:[-.08,.14,-.1]},{ox:.96,a:.38,len:108,w:6,minLv:3,kinks:[.08,-.14,.1]},{ox:.24,a:2.08,len:66,w:4.2,minLv:3,kinks:[.12,-.08,.06]},{ox:.78,a:.96,len:72,w:4.4,minLv:3,kinks:[-.12,.08,-.06]},{ox:.44,a:1.72,len:64,w:4,minLv:3,kinks:[-.07,-.11,.09]},{ox:.6,a:1.34,len:68,w:4.2,minLv:3,kinks:[.07,.11,-.09]}],at=[...Array(30)].map((b,E)=>({x:-.12+E/29*1.24+(Math.random()-.5)*.04,y:Math.random(),vy:.38+Math.random()*.65,sz:3.8+Math.random()*6.2,rot:Math.random()*6.28,rv:(Math.random()-.5)*8.5,isShard:E%3===0,col:E%3===0?"#ffdf58":E%2===0?"#ff3358":"#38e4ff",alpha:0}));function d(b,E,I,H,m,{phase:L,speed:U,color:Q,core:be,ampY:Te,width:Z,alpha:Re}){if(Re<=.01)return;let te=48,qe=I*.001*U+L,De=42,a=E+De*2,M=2.4;b.save(),H&&(b.globalCompositeOperation="lighter");let N=[],se=()=>{if(N.length<3){N=[];return}let ye=(K,de,Pe)=>{let _e=[],ze=[];for(let V=0;V<N.length;V++){let Ge=V/(N.length-1),He=Math.pow(Math.sin(Ge*Math.PI),.78),Xe=K*He*.5,Ye=N[Math.max(0,V-1)],lt=N[Math.min(N.length-1,V+1)],tt=lt[0]-Ye[0],ke=lt[1]-Ye[1],Ne=Math.hypot(tt,ke)||1,Qe=-ke/Ne,Be=tt/Ne;_e.push([N[V][0]+Qe*Xe,N[V][1]+Be*Xe]),ze.push([N[V][0]-Qe*Xe,N[V][1]-Be*Xe])}b.beginPath(),b.moveTo(_e[0][0],_e[0][1]);for(let V=1;V<_e.length;V++)b.lineTo(_e[V][0],_e[V][1]);for(let V=ze.length-1;V>=0;V--)b.lineTo(ze[V][0],ze[V][1]);b.closePath(),b.globalAlpha=Pe*Re,b.fillStyle=de,b.fill()};ye(Z*(H?3.2:2.1),Q,H?.24:.22),ye(Z*1.15,Q,.86),ye(Z*.42,be,.98),N=[]};for(let ye=0;ye<=te;ye++){let K=ye/te,de=Math.sin(K*Math.PI),Pe=K*Math.PI*2*M-qe*6.5,_e=Math.cos(Pe);if(m==="front"?_e>=-.06:_e<=.06){let V=-De+K*a,Ge=Math.sin(K*17-qe*14)*5.2*de,He=B+Math.sin(Pe)*Te*(.42+.68*de)-de*12+Ge;N.push([V,He])}else se()}se(),b.restore()}Ve.addPersistent((b,E,I)=>{let H=ue(),m=q>=3?1:q===2?.72:0;if(S+=(m-S)*.1,S>.02){let Z=.72+.28*Math.sin(E*.012);b.save();let Re=b.createRadialGradient(H*.5,B+14,16,H*.5,B+24,H*.64);Re.addColorStop(0,I?`rgba(255, 110, 24, ${.28*S*Z})`:`rgba(38, 22, 48, ${.24*S})`),Re.addColorStop(.55,I?`rgba(232, 25, 74, ${.12*S})`:`rgba(232, 60, 24, ${.08*S})`),Re.addColorStop(1,"rgba(0,0,0,0)"),b.fillStyle=Re,b.beginPath(),b.ellipse(H*.5,B+24,H*.66,56,0,0,Math.PI*2),b.fill();for(let te of rt){if(q<te.minLv)continue;let qe=te.ox*H,De=g+O-2,a=q>=3?1.12:.76,M=[[qe,De]],N=te.a;for(let K=0;K<te.kinks.length;K++){N+=te.kinks[K];let de=te.len*a*(K+1)/te.kinks.length;M.push([qe+Math.cos(N)*de,De+Math.sin(N)*de*.72])}let se=[],ye=[];for(let K=0;K<M.length;K++){let de=K/(M.length-1),Pe=te.w*(q>=3?1.18:.9)*Math.pow(1-de,1.3)*.5,_e=M[K],ze=M[Math.min(M.length-1,K+1)],V=M[Math.max(0,K-1)],Ge=ze[0]-V[0],He=ze[1]-V[1],Xe=Math.hypot(Ge,He)||1,Ye=-He/Xe,lt=Ge/Xe;se.push([_e[0]+Ye*Pe,_e[1]+lt*Pe]),ye.push([_e[0]-Ye*Pe,_e[1]-lt*Pe])}b.globalAlpha=S,b.fillStyle=I?"#1a1226":"#21182c",b.beginPath(),b.moveTo(se[0][0],se[0][1]);for(let K=1;K<se.length;K++)b.lineTo(se[K][0],se[K][1]);for(let K=ye.length-1;K>=0;K--)b.lineTo(ye[K][0],ye[K][1]);b.closePath(),b.fill(),b.strokeStyle=q>=3?"#ffcb38":"#ff6a22",b.lineWidth=q>=3?1.8:1.1,b.globalAlpha=S*Z*(q>=3?.95:.65),b.beginPath(),b.moveTo(M[0][0],M[0][1]);for(let K=1;K<M.length-1;K++)b.lineTo(M[K][0],M[K][1]);b.stroke()}b.restore()}let L=q>=3?1:q===2?.45:0;if(F+=(L-F)*.1,F>.02){let Z=H*.5,Re=B-12,te=q>=3?28:16,qe=Math.floor(E/70);b.save(),I&&(b.globalCompositeOperation="lighter");for(let De=0;De<te;De++){let a=Math.sin(De*12.9898+qe*78.233)*43758.5453,M=a-Math.floor(a),N=De/te*Math.PI*2+(M-.5)*.14,se=(148+M*48)*(Math.abs(Math.cos(N))*.76+.54),ye=se+(44+M*54)*(q>=3?1.15:.75),de=De%4===0?"#38e4ff":De%2===0?"#ffbe2e":I?"#ff2a55":"#261b34";b.strokeStyle=de,b.globalAlpha=F*(.28+.4*M)*(I?.85:.58),b.lineWidth=1.2+M*2,b.beginPath(),b.moveTo(Z+Math.cos(N)*se,Re+Math.sin(N)*se*.54),b.lineTo(Z+Math.cos(N)*ye,Re+Math.sin(N)*ye*.54),b.stroke()}b.restore()}let U=i();q>=2&&d(b,H,E,I,"back",{phase:0,speed:q>=3?1.45:.9,color:U.hex.pri,core:U.hex.light,ampY:q>=3?52:34,width:q>=3?6.2:4.2,alpha:q>=3?.9:.65}),q>=3&&d(b,H,E,I,"back",{phase:Math.PI,speed:-1.65,color:U.hex.sec,core:"#ffffff",ampY:58,width:5.2,alpha:.88});let Q=q>=3?1:q===2?.85:q===1?.35:0,be=.016,Te=q>=3?2.35:q===2?1.45:.75;for(let Z of at){if(Z.alpha+=(Q-Z.alpha)*.1,Z.alpha<.02)continue;Z.y+=Z.vy*Te*be,Z.y>1&&(Z.y=0,Z.x=-.14+Math.random()*1.28),Z.rot+=Z.rv*Te*be;let Re=Z.x*H+Math.sin(E*.007+Z.rot)*(q>=3?11:6),te=B+58-Z.y*(q>=3?240:q===2?175:100),qe=Math.sin(Z.y*Math.PI)*Z.alpha,De=Z.sz*(q>=3?1.25:q===2?1.05:.75);if(b.save(),b.translate(Re,te),b.globalAlpha=qe*(Z.isShard?.96:.92),Z.isShard){I&&(b.globalCompositeOperation="lighter");let a=De*(q>=3?6.2:4),M=b.createLinearGradient(0,-a,0,a*.4);M.addColorStop(0,"#ffffff"),M.addColorStop(.45,Z.col),M.addColorStop(1,"rgba(255,200,50,0)"),b.fillStyle=M,b.beginPath(),b.moveTo(0,-a),b.lineTo(De*.42,0),b.lineTo(0,a*.45),b.lineTo(-De*.42,0),b.closePath(),b.fill()}else b.rotate(Z.rot),b.fillStyle=I?"#3c3458":"#352c48",b.strokeStyle=q>=3?"#ffda48":q===2?"#ff8828":"#17121f",b.lineWidth=q>=3?1.8:1.35,b.beginPath(),b.moveTo(-De,De*.35),b.lineTo(-De*.3,-De*.85),b.lineTo(De*.9,-De*.3),b.lineTo(De*.48,De*.75),b.closePath(),b.fill(),b.stroke();b.restore()}}),Ae.addPersistent((b,E,I)=>{let H=ue(),m=i();q>=2&&d(b,H,E,I,"front",{phase:0,speed:q>=3?1.45:.9,color:m.hex.pri,core:m.hex.light,ampY:q>=3?52:34,width:q>=3?6.2:4.2,alpha:q>=3?.94:.72}),q>=3&&d(b,H,E,I,"front",{phase:Math.PI,speed:-1.65,color:m.hex.sec,core:"#ffffff",ampY:58,width:5.2,alpha:.92})});function je(){let b=ue();ce.place(-$,-X,b+$*2,g+O+X+Ce,{cx:$+b/2,cy:X+B,hw:b/2,hh:O/2,r:O/2}),ce.p1=$+ae/100*b}ie.push(je),je();function h(b=1,E="normal"){let I=ue(),H=Math.max(40,ae/100*I);for(let m=0;m<b;m++){let L,U,Q,be,Te=2.2,Z=230,Re=.26;if(E==="ultra"||E==="wild"){let De=E==="ultra",a=Math.random();if(a<.34)L=-34+Math.random()*(I*.36),Q=I*.6+Math.random()*(I*.54),U=B+(Math.random()-.5)*(De?88:60),be=B+(Math.random()-.5)*(De?96:66),Te=De?2.9+Math.random()*1:2.4,Z=270,Re=.28;else if(a<.62)L=12+Math.random()*(I-24),Q=L+(Math.random()-.5)*145,U=B+(Math.random()-.5)*24,be=g-(De?76+Math.random()*88:54+Math.random()*54),Te=De?2.6:2.1,Z=230,Re=.31;else if(a<.84){let M=Math.random()<.5;L=M?I-6:6,Q=M?I+(De?82+Math.random()*56:48+Math.random()*38):-(De?82+Math.random()*56:48+Math.random()*38),U=B+(Math.random()-.5)*20,be=B+(Math.random()-.5)*(De?105:70),Te=De?2.8:2.2,Z=240,Re=.29}else L=24+Math.random()*(I-48),Q=L+(Math.random()-.5)*95,U=g+O,be=g+O+(De?54+Math.random()*44:38+Math.random()*28),Te=2.4,Z=220,Re=.3}else{let De=65+Math.random()*145;L=Math.max(8,Math.random()*Math.max(20,H-De*.45)),Q=Math.min(H+24,L+De),U=B-6+(Math.random()-.5)*44,be=B+(Math.random()-.5)*52}let te=i(),qe=Math.random()<.45;Ae.bolt(L,U,Q,be,{dur:Z,width:Te,jag:Re,midColor:qe?te.hex.light:te.hex.boltMid,outerColor:qe?te.hex.sec:te.hex.boltOut,outerColorDark:qe?te.hex.sec:te.hex.boltDark})}}function ve(b,E=!1){q=b;let I=["LV.0","LV.1","LV.2","LV.3 MAX!"];if(A.textContent=I[q]||"LV.3 MAX!",c.classList.toggle("l1",q===1),c.classList.toggle("l2",q===2),c.classList.toggle("l3",q===3),!t||t==="meter"){let U=s.getElementById("x-steps");U&&U.querySelectorAll("span[data-st]").forEach(Q=>{Q.classList.toggle("on",Number(Q.dataset.st)===q)})}A.classList.remove("pop"),A.offsetWidth,q>0&&(A.classList.add("pop"),setTimeout(()=>A.classList.remove("pop"),320));let H=ue(),m=ae/100*H,L=i();if(q===0){ce.setPalette(L.aura),ce.height=18,ce.level=.35,ce.speed=1.2,ce.on=!1,st(null),C.textContent="Charging super gauge. Click bar or pick a stage.";return}q===1?(ce.setPalette(L.aura),ce.height=36,ce.level=1.15,ce.speed=1.55,ce.on=!0,st(null),E||(u.levelUp(1),_(c,3.5,160),Ae.ring(m,B,{r0:10,r1:66,dur:320,color:L.hex.sec,outerColor:L.hex.pri,width:6.5}),Ae.glint(m,B,{r:26,dur:240,color:L.hex.light}),h(1,"normal"),Ae.sparks(m,B,{n:14,speed:210,dur:400,dir:-Math.PI*.72,spread:1.5,colors:L.hex.sparks}),f(c,"\u30B4\u30C3!",{x:m+18,y:g-42,palette:L.sfx,size:22,tilt:-10,dur:580})),C.textContent=`LV.1 \u2014 ${L.label} ki ignited.`):q===2?(ce.setPalette(L.aura),ce.height=74,ce.level=2.28,ce.speed=2.3,ce.on=!0,st("\u30B4\u30B4\u30B4\u30C3!",{x:H*.78,y:g-68,palette:L.sfx,size:26,tilt:-9,tremble:1.8}),E||(pe(we,1200),u.levelUp(2),u.unleash(),_(R,10,300),Ae.impactFrame(m,B,{rMax:165,spikes:28,dur:420,colors:[L.hex.pri,L.hex.sec,L.hex.light,"#ffffff"]}),Ae.ring(m,B,{r0:16,r1:156,dur:400,color:L.hex.sec,outerColor:L.hex.pri,width:9.5}),Ae.ring(m,B,{r0:20,r1:148,dur:350,color:L.hex.light,outerColor:L.hex.pri,width:6,aspect:.36,tilt:-.18}),h(5,"wild"),Ae.sparks(m,B,{n:34,speed:320,dur:560,debris:!0,size:4.8,colors:L.hex.sparks}),f(c,"\u30D0\u30C1\u30D0\u30C1\u30C3!!",{x:Math.min(H-50,m),y:g-92,palette:L.sfx,size:29,tilt:-11,dur:820})),C.textContent="LV.2 \u2014 Ground cracking, plasma ribbons & lightning storm!"):q===3&&(ce.setPalette(L.aura),ce.height=98,ce.level=3,ce.speed=3,ce.on=!0,st("\u6975\u30FB\u9650\u754C\u7A81\u7834!!",{x:H*.74,y:g-74,palette:L.id==="solar"?"overdrive":L.sfx,size:29,tilt:-10,tremble:2.8}),Oe=performance.now()-480,E||(pe(we,1600),u.levelUp(3),_(R,16,440),le(c),Ae.impactFrame(H*.5,B,{rMax:250,spikes:36,dur:500,colors:[L.hex.pri,L.hex.sec,L.hex.light,"#ffffff"]}),Ae.ring(H*.5,B,{r0:24,r1:238,dur:520,color:L.hex.sec,outerColor:L.hex.pri,width:13}),Ae.ring(H*.5,B,{r0:28,r1:228,dur:470,color:L.hex.light,outerColor:L.hex.pri,width:8.5,aspect:.3,tilt:-.16}),Ae.ring(H*.5,B,{r0:22,r1:205,dur:420,color:"#ffffff",outerColor:"#ff9618",width:6.5,aspect:.32,tilt:.2}),Ae.ring(H*.5,B,{r0:14,r1:165,dur:340,color:"#d09eff",outerColor:"#622ae8",width:5,aspect:.45,tilt:0}),h(10,"ultra"),Ae.sparks(H*.5,B,{n:58,speed:425,dur:720,debris:!0,size:5.6}),f(c,"\u30AD\u30A3\u30A3\u30A3\u30F3!!",{x:H*.52,y:18,palette:"impact",size:38,tilt:-12,dur:1050})),C.textContent="LV.3 MAX \u2014 Full overdrive aura, plasma storm & shockwaves!",G("Super meter reached Level 3 Maximum Overdrive"))}function Ie(b,E=!1){ae=Math.max(0,Math.min(100,b)),D.style.width=ae.toFixed(2)+"%",c.setAttribute("aria-valuenow",String(Math.round(ae)));let I=ue();if(ce.p1=$+ae/100*I,ce.p2=j&&ae<99.5?.65:q>=2?.05:.14,ce.p3=j&&ae<99.5?1.25:q>=3?1.5:q===2?1.05:.35,ae>5&&!ce.target&&(ce.on=!0),ae>=66.6&&ae<99.8){let m=(ae-66.6)/33.2;ce.height=74+m*24,ce.level=2.28+m*.7,ce.speed=2.3+m*.68}else if(ae>=33.3&&ae<66.6){let m=(ae-33.3)/33.3;ce.height=36+m*28,ce.level=1.15+m*.85,ce.speed=1.55+m*.55}let H=ae>=99.8?3:ae>=66.6?2:ae>=33.3?1:0;H!==q&&ve(H,E)}function $e(){j=!0,ot=100,q=-1,S=0,F=0,st(null),Ie(0,!0),ve(0,!0),ce.snap(0)}function z(b){j=!1;let I={1:42,2:78,3:100}[b]??100;ot=I,q=b-1,Ie(I,!1)}c.addEventListener("click",$e),c.addEventListener("keydown",b=>{(b.key==="Enter"||b.key===" ")&&(b.preventDefault(),$e())}),R.querySelectorAll(".meter-chips .chip[data-lv]").forEach(b=>{b.addEventListener("click",()=>{let E=b.dataset.lv;E==="replay"?$e():z(+E)})});let w=[{txt:"\u30D0\u30EA\u30D0\u30EA\u30C3!",pal:"cyan"},{txt:"\u30B4\u30B4\u30B4\u30B4!!",pal:"solar"},{txt:"\u30D0\u30C1\u30C3!",pal:"cyan"},{txt:"\u30C9\u30C9\u30C9\u30C3!",pal:"overdrive"}],y=0,T=performance.now();(function b(E){requestAnimationFrame(b);let I=Math.min(.05,(E-T)/1e3);T=E;let H=ue();if(j&&ae<ot){let m=ae<33||ae<66?28:26;if(Ie(ae+m*I,!1),ae>=100&&(j=!1),ae>58&&ae<99.5&&E-We>140){We=E;let L=ae/100*H;Ae.ring(L,B,{r0:82,r1:14,dur:200,color:"#ffdf6b",outerColor:"#e8194a",width:4}),h(ae>72?2:1,ae>72?"wild":"normal")}}if(ce.visible&&q>=1){let m=q>=3?115:q===2?230:950;if(E-J>m+Math.random()*(q>=3?95:q===2?190:450)&&(J=E,q>=3?h(Math.random()<.5?3:4,"ultra"):q===2?h(2,"wild"):h(1,"normal")),q>=2&&E-Le>(q>=3?75:150)){Le=E;let U=ae/100*H;Ae.sparks(8+Math.random()*Math.max(40,U-16),g+6,{n:q>=3?6:3,speed:q>=3?250:175,dur:520,dir:-Math.PI/2,spread:1.55,colors:["#ffffff","#ffdf6b","#ff2855","#38e4ff"],gravity:-95,size:q>=3?3.5:2.8})}if(q>=3&&E-Oe>1350){Oe=E;let U=w[y++%w.length],Q=y%2===0;f(c,U.txt,{x:Q?H*.14:H*.9,y:Q?g-94:g-32,palette:U.pal,size:21,tilt:Q?-13:9,dur:760})}let L=q>=3?660:1150;if(q>=2&&E-Ue>L){Ue=E;let U=H*(.2+Math.random()*.6);Ae.ring(U,B,{r0:26,r1:q>=3?190:122,dur:440,color:q>=3&&Math.random()<.4?"#66e4ff":"#ffdf6b",outerColor:q>=3?"#e8194a":"#ff8c18",width:q>=3?6:4.2,aspect:.34,tilt:(Math.random()-.5)*.24}),Ae.glint(U,g,{r:q>=3?34:24,dur:240,color:"#66e4ff"})}}})(performance.now()),l.meter={get progress(){return ae},get level(){return q},replay:$e,setLevel:z,set(b){j=!1,ot=b*100,Ie(ot,!1)}},l.sound=u})()}bridge({root:e}){let s=e.querySelector(".meter");this.getAttribute("label")&&s.setAttribute("aria-label",this.getAttribute("label")),this.hasAttribute("value")&&this.set(+this.getAttribute("value")/100)}get value(){return this.progress??0}set value(e){this.set(Math.max(0,Math.min(100,+e))/100)}};bt("aura-meter",oo);var Jo=`
<div class="stage" id="s-guard">
  <div class="parry-wrap">
    <span class="all-clear-pill" aria-hidden="true">ALL CLEAR \xB7 3\xD7 CHAIN</span>
    <div class="parry-list">
      <label class="parry-row guard" data-role="parry">
        <input type="checkbox">
        <span class="box">
          <svg viewBox="0 0 54 54" aria-hidden="true">
            <path class="ink"  d="M11 29 L22 41 L47 6"/>
            <path class="hot"  d="M11 29 L22 41 L47 6"/>
            <path class="core" d="M11 29 L22 41 L47 6"/>
          </svg>
        </span>
        <span class="word">Deploy to production</span>
        <span class="parry-tag t-parry">PARRY!</span>
      </label>
      <label class="parry-row crushed" data-role="crush">
        <input type="checkbox">
        <span class="box">
          <svg viewBox="0 0 54 54" aria-hidden="true">
            <path class="ink"  d="M11 29 L22 41 L47 6"/>
            <path class="hot"  d="M11 29 L22 41 L47 6"/>
            <path class="core" d="M11 29 L22 41 L47 6"/>
          </svg>
        </span>
        <span class="word">Ship v2 release</span>
        <span class="parry-tag t-crush">GUARD CRUSH!</span>
      </label>
      <label class="parry-row" data-role="chain">
        <input type="checkbox">
        <span class="box">
          <svg viewBox="0 0 54 54" aria-hidden="true">
            <path class="ink"  d="M11 29 L22 41 L47 6"/>
            <path class="hot"  d="M11 29 L22 41 L47 6"/>
            <path class="core" d="M11 29 L22 41 L47 6"/>
          </svg>
        </span>
        <span class="word">Shipped live</span>
        <span class="parry-tag t-chain">3\xD7 CHAIN</span>
      </label>
    </div>
    <div class="parry-chips" aria-label="Jump to parry checkbox stage">
      <button class="chip" type="button" data-pr="demo">Demo 3\xD7 Chain</button>
      <button class="chip" type="button" data-pr="parry">01 Parry</button>
      <button class="chip" type="button" data-pr="crush">02 Guard Crush</button>
      <button class="chip" type="button" data-pr="chain">03 All-Clear</button>
      <button class="chip" type="button" data-pr="reset">Reset</button>
    </div>
  </div>
</div>
<p class="line" id="l-guard">Click any row: Perfect Parry \u2192 Hex Guard Crush \u2192 3\xD7 Chain All-Clear.</p>
`,ao=class extends xt{static key="guard";static markup=Jo;setup(e){let{document:s,soloKey:t,state:r,ELEMENTS:p,getElement:i,elStyleIdx:k,sound:u,spawnSfx:f,mountLiveSfx:me,layoutCallbacks:ie,api:l,makeAura:v,makeFx:Y,shake:_,flashHot:pe,rgbRecoil:le,announce:G}=e;(()=>{let R=s.getElementById("s-guard"),we=R.closest(".cell"),c=R.querySelector(".parry-wrap"),n=c.querySelector(".parry-list"),D=[...c.querySelectorAll(".parry-row")],A=c.querySelector(".all-clear-pill"),C=s.getElementById("l-guard"),g=v(c,{mode:"spectralRing",palette:"parryGold",height:40,speed:1.55,z:2}),O=Y(c,{z:3,bleed:130}),B=Y(c,{z:11,bleed:130}),$=D.map((d,je)=>({idx:je,el:d,role:d.dataset.role||"parry",input:d.querySelector("input"),box:d.querySelector(".box"),paths:[...d.querySelectorAll(".box path")],tag:d.querySelector(".parry-tag"),seq:0})),X=[],Ce=[],ce=[],Ve=[],Ae=[],ae=!1,ot=0,q=[...Array(16)].map((d,je)=>({x:(Math.random()-.5)*320,y:Math.random(),vy:.25+Math.random()*.4,sway:6+Math.random()*12,phase:Math.random()*6.28,sz:2+Math.random()*2.5,cyan:je%2===0}));function j(d){if(t==="guard"){let je=s.getElementById("x-steps");je&&je.querySelectorAll("span[data-st]").forEach(h=>{h.classList.toggle("on",Number(h.dataset.st)===d)})}}function S(d){let je=c.getBoundingClientRect(),h=d.box.getBoundingClientRect();if(!je.width||!h.width)return[d.el.offsetLeft+27,n.offsetTop+d.el.offsetTop+d.el.offsetHeight/2];let ve=je.width/(c.offsetWidth||je.width);return[(h.left-je.left+h.width/2)/ve,(h.top-je.top+h.height/2)/ve]}function F(){let ve=n.offsetWidth||336,Ie=n.offsetHeight||180;g.place(n.offsetLeft-28,n.offsetTop-58,ve+28*2,Ie+58+24,{cx:28+ve/2,cy:58+Ie/2,hw:ve/2,hh:Ie/2,r:16})}ie.push(F),F();function J(d,je,h=!0){d.paths.forEach((ve,Ie)=>{if(ve.getAnimations().forEach($e=>$e.cancel()),!h){ve.style.strokeDashoffset=je?"0":"76";return}je?ve.animate([{strokeDashoffset:76},{strokeDashoffset:0}],{duration:185,delay:Ie*14,easing:"cubic-bezier(0.18, 0.9, 0.25, 1)",fill:"forwards"}):ve.style.strokeDashoffset="76"})}function Le(d,je,h,ve,Ie){let $e=ve*.001,z=24+Math.sin($e*3.8)*1.1,w=.78+.22*Math.sin($e*5.2);d.save(),d.translate(je,h);let y=d.createRadialGradient(0,0,2,0,0,z*1.45);y.addColorStop(0,"rgba(72, 238, 255, 0.42)"),y.addColorStop(.65,"rgba(38, 128, 255, 0.22)"),y.addColorStop(1,"rgba(38, 128, 255, 0)"),d.fillStyle=y,d.beginPath(),d.arc(0,0,z*1.45,0,Math.PI*2),d.fill();let T=[];for(let E=0;E<6;E++){let I=-Math.PI/2+E/6*Math.PI*2;T.push([Math.cos(I)*z,Math.sin(I)*z])}d.beginPath(),T.forEach(([E,I],H)=>H===0?d.moveTo(E,I):d.lineTo(E,I)),d.closePath();let b=d.createLinearGradient(-z,-z,z,z);b.addColorStop(0,"rgba(186, 250, 255, 0.56)"),b.addColorStop(.45,"rgba(42, 206, 255, 0.34)"),b.addColorStop(1,"rgba(66, 78, 232, 0.46)"),d.fillStyle=b,d.fill(),d.strokeStyle=Ie?"#8cf8ff":"#161224",d.lineWidth=Ie?2.2:2.6,d.stroke(),d.strokeStyle=`rgba(218, 252, 255, ${.55+.35*w})`,d.lineWidth=1.4,d.beginPath();for(let E=0;E<6;E++)d.moveTo(0,0),d.lineTo(T[E][0]*.88,T[E][1]*.88);d.stroke(),d.beginPath();for(let E=0;E<6;E++){let I=T[E][0]*.56,H=T[E][1]*.56;E===0?d.moveTo(I,H):d.lineTo(I,H)}d.closePath(),d.strokeStyle="#ffffff",d.globalAlpha=.72*w,d.stroke(),d.restore()}function Ue(d,je){let h=performance.now();for(let ve=0;ve<14;ve++){let Ie=ve/14*Math.PI*2+(Math.random()-.5)*.35,$e=42+Math.random()*68;Ce.push({t0:h,dur:620+Math.random()*180,cx:d,cy:je,a:Ie,dist:$e,sz:9+Math.random()*11,rot0:Math.random()*6.28,rv:(Math.random()-.5)*10,tone:ve%3})}}O.addPersistent((d,je,h)=>{if(!ae)return;let ve=je*.001,Ie=n.offsetLeft+n.offsetWidth/2,$e=n.offsetTop+n.offsetHeight/2,z=.78+.22*Math.sin(ve*6.5);d.save(),h&&(d.globalCompositeOperation="lighter");let w=d.createRadialGradient(Ie,$e,18,Ie,$e,210);w.addColorStop(0,h?`rgba(56, 228, 255, ${.22*z})`:`rgba(255, 206, 56, ${.2*z})`),w.addColorStop(.58,h?`rgba(128, 72, 255, ${.12*z})`:`rgba(42, 212, 255, ${.1*z})`),w.addColorStop(1,"rgba(0, 0, 0, 0)"),d.fillStyle=w,d.beginPath(),d.arc(Ie,$e,210,0,Math.PI*2),d.fill(),d.restore()}),B.addPersistent((d,je,h)=>{let Ie=je*.001,$e=$[1];if($e&&!$e.input.checked){let[z,w]=S($e);Le(d,z,w,je,h)}for(let z=X.length-1;z>=0;z--){let w=X[z],y=(je-w.t0)/w.dur;if(y>=1){X.splice(z,1);continue}let T=y<.16?y/.16:1-Math.pow((y-.16)/.84,1.55),b=.55+Math.sin(Math.min(1,y*1.4)*Math.PI*.5)*.65;d.save(),d.translate(w.x,w.y),h&&(d.globalCompositeOperation="lighter");let E=(18+y*48)*w.scale;d.globalAlpha=(1-y)*.94,d.strokeStyle="#38ecff",d.lineWidth=6.5*(1-y*.6),d.beginPath(),d.arc(0,0,E,0,Math.PI*2),d.stroke(),d.strokeStyle="#ffffff",d.lineWidth=2,d.beginPath(),d.arc(0,0,E,0,Math.PI*2),d.stroke(),d.globalAlpha=T*.95;for(let H=0;H<14;H++){let m=H/14*Math.PI*2+w.rot,L=(14+y*24)*w.scale,U=(44+H%2*20+y*34)*w.scale,Q=(H%2===0?3.2:2.1)*(1-y*.5);d.save(),d.rotate(m),d.fillStyle=h?"#ffdf6b":"#d68800",d.strokeStyle="#17121f",d.lineWidth=1,d.beginPath(),d.moveTo(L,-Q*.45),d.lineTo(U,0),d.lineTo(L,Q*.45),d.closePath(),d.fill(),h||d.stroke(),d.restore()}let I=(H,m,L,U)=>{d.globalAlpha=T*U,d.fillStyle=L,d.beginPath();for(let Q=0;Q<8;Q++){let be=Q/8*Math.PI*2,Te=Q%2===0?H*b:m*b,Z=Math.cos(be)*Te,Re=Math.sin(be)*Te;Q===0?d.moveTo(Z,Re):d.lineTo(Z,Re)}d.closePath(),d.fill()};I(52*w.scale,10*w.scale,"#ffbe2e",.92),I(38*w.scale,6.5*w.scale,"#ffffff",.98),d.restore()}for(let z=Ce.length-1;z>=0;z--){let w=Ce[z],y=(je-w.t0)/w.dur;if(y>=1){Ce.splice(z,1);continue}let T=1-Math.pow(1-y,2.7),b=w.cx+Math.cos(w.a)*w.dist*T,E=w.cy+Math.sin(w.a)*w.dist*T+y*y*26,I=1-Math.pow(y,2.1),H=w.sz*(1-y*.22);d.save(),d.translate(b,E),d.rotate(w.rot0+w.rv*y),d.globalAlpha=I,d.fillStyle=w.tone===0?"rgba(92, 240, 255, 0.88)":w.tone===1?"rgba(84, 96, 240, 0.85)":"rgba(220, 252, 255, 0.92)",d.strokeStyle=h?"#e0fcff":"#141022",d.lineWidth=1.9,d.beginPath(),d.moveTo(0,-H),d.lineTo(H*.78,H*.22),d.lineTo(-H*.25,H*.82),d.lineTo(-H*.72,-H*.1),d.closePath(),d.fill(),d.stroke(),d.strokeStyle="#ffffff",d.lineWidth=1.3,d.beginPath(),d.moveTo(-H*.28,-H*.55),d.lineTo(H*.35,0),d.stroke(),d.restore()}for(let z=ce.length-1;z>=0;z--){let w=ce[z],y=(je-w.t0)/w.dur;if(y>=1){ce.splice(z,1);continue}let T=Math.min(1,y*2.4),b=Math.max(0,(y-.35)/.65),E=1-Math.pow(y,2.2),I=[],H=26;for(let m=0;m<=H;m++){let L=b+(T-b)*(m/H),U=(1-L)*(1-L)*w.x0+2*(1-L)*L*w.cx+L*L*w.x1+Math.sin(L*8+w.phase)*14,Q=(1-L)*(1-L)*w.y0+2*(1-L)*L*w.cy+L*L*w.y1;I.push([U,Q])}if(I.length>=3){d.save(),h&&(d.globalCompositeOperation="lighter");let m=(L,U,Q)=>{let be=[],Te=[];for(let Z=0;Z<I.length;Z++){let Re=Z/(I.length-1),te=L*Math.sin(Re*Math.PI)*.5,qe=I[Math.max(0,Z-1)],De=I[Math.min(I.length-1,Z+1)],a=De[0]-qe[0],M=De[1]-qe[1],N=Math.hypot(a,M)||1,se=-M/N,ye=a/N;be.push([I[Z][0]+se*te,I[Z][1]+ye*te]),Te.push([I[Z][0]-se*te,I[Z][1]-ye*te])}d.beginPath(),d.moveTo(be[0][0],be[0][1]);for(let Z=1;Z<be.length;Z++)d.lineTo(be[Z][0],be[Z][1]);for(let Z=Te.length-1;Z>=0;Z--)d.lineTo(Te[Z][0],Te[Z][1]);d.closePath(),d.globalAlpha=E*Q,d.fillStyle=U,d.fill()};h||m(w.w*1.28,"#17121f",.8),m(w.w,w.col,.94),m(w.w*.38,"#ffffff",.98),d.restore()}}for(let z=Ve.length-1;z>=0;z--){let w=Ve[z],y=(je-w.t0)/w.dur;if(y>=1){Ve.splice(z,1);continue}let T=Math.sin(Math.min(1,y*1.15)*Math.PI)*(1-y*.35),b=.6+.55*Math.sin(Math.min(1,y*1.4)*Math.PI*.5);d.save(),d.translate(w.x,w.y),d.rotate(y*.4),h&&(d.globalCompositeOperation="lighter");for(let E=0;E<8;E++){d.save(),d.rotate(E/8*Math.PI*2);let I=(E%2===0?58:38)*b,H=(E%2===0?11:7)*b;d.globalAlpha=T*.88,d.fillStyle="#ffcf38",d.beginPath(),d.moveTo(0,-I),d.lineTo(H,0),d.lineTo(0,I),d.lineTo(-H,0),d.closePath(),d.fill(),d.globalAlpha=T*.96,d.fillStyle="#ffffff",d.beginPath(),d.moveTo(0,-I*.72),d.lineTo(H*.45,0),d.lineTo(0,I*.72),d.lineTo(-H*.45,0),d.closePath(),d.fill(),d.restore()}d.restore()}if(ae){let z=n.offsetLeft+n.offsetWidth/2,w=n.offsetTop+n.offsetHeight;for(let y of q){y.y=(y.y+y.vy*.016)%1;let T=Math.sin(y.y*Math.PI)*.92,b=z+y.x+Math.sin(Ie*4+y.phase)*y.sway,E=w-y.y*(n.offsetHeight+84),I=y.sz*(1-y.y*.4);d.save(),h&&(d.globalCompositeOperation="lighter"),d.globalAlpha=T,d.fillStyle=y.cyan?"#48ecff":"#ffcf38",d.beginPath(),d.moveTo(b,E-I*1.45),d.lineTo(b+I,E),d.lineTo(b,E+I*1.45),d.lineTo(b-I,E),d.closePath(),d.fill(),d.restore()}if(B.visible&&je-ot>780){ot=je;let[y,T]=S($[2]),[b,E]=S($[0]);B.bolt(y,T,b,E,{dur:170,width:1.8,jag:.26,midColor:"#fff4b0",outerColor:"#18c8ff",outerColorDark:"#38ecff"})}}});function We(){ae=!0,j(3),F(),g.on=!0,A.classList.add("show"),$.forEach(T=>T.el.classList.add("chained")),pe(we,1300),_(c,6.5,280),u.parryChain();let[d,je]=S($[2]),[h,ve]=S($[1]),[Ie,$e]=S($[0]),z=n.offsetLeft+n.offsetWidth-78,w=n.offsetTop-24;B.bolt(d,je,h,ve,{dur:340,width:3.4,jag:.26,midColor:"#fff5b8",outerColor:"#18c8ff",outerColorDark:"#38ecff"}),B.bolt(h,ve,Ie,$e,{dur:360,width:3.6,jag:.26,midColor:"#fff5b8",outerColor:"#ff9618",outerColorDark:"#ffcf38"}),B.bolt(Ie,$e,z,w,{dur:390,width:3.4,jag:.24,midColor:"#ffffff",outerColor:"#24dcff",outerColorDark:"#58f0ff"});let y=performance.now();ce.push({t0:y,dur:780,x0:d,y0:je,cx:Ie-44,cy:$e-38,x1:z,y1:w,w:12.5,col:"#18d4ff",phase:0},{t0:y+35,dur:800,x0:d+4,y0:je,cx:Ie-24,cy:$e-54,x1:z,y1:w,w:9.8,col:"#ffbe2e",phase:1.9}),Ve.push({t0:y+60,dur:940,x:z,y:w}),B.sparks(z,w,{n:28,speed:240,dur:580,colors:["#ffcf38","#38ecff","#ffffff"],debris:!0,size:4.2}),f(c,"\u5B8C\u5168\u5236\u8987!!",{x:n.offsetLeft+102,y:n.offsetTop-52,palette:"solar",size:30,tilt:-7,dur:1240}),C.textContent="ALL CLEAR \xB7 3\xD7 CHAIN! Every task parried & guard-crushed.",G("All three tasks completed \u2014 3x chain clear")}function Oe(){ae=!1,A.classList.remove("show"),$.forEach(d=>d.el.classList.remove("chained")),g.on=!1}function Ee(d,je){let h=++d.seq,[ve,Ie]=S(d);if(je){if(d.el.classList.add("checked"),d.box.classList.add("on","punch"),setTimeout(()=>d.box.classList.remove("punch"),190),J(d,!0,!0),d.tag?.classList.add("show"),pe(we,950),d.role==="crush"){j(2),u.parryCrush(),_(c,5.5,240),Ue(ve,Ie),B.ring(ve,Ie,{r0:10,r1:68,dur:340,color:"#ffcf38",outerColor:"#e8194a",width:7}),B.slash(ve-30,Ie+18,ve+48,Ie-34,{dur:270,bend:-16,width:15,color:"#ffbe2e",midColor:"#ffffff"});for(let $e=0;$e<4;$e++){let z=$e/4*Math.PI*2+.55,w=58+Math.random()*24,y=$e%2===0;B.bolt(ve,Ie,ve+Math.cos(z)*w,Ie+Math.sin(z)*w,{dur:250,width:2.4,jag:.28,midColor:y?"#ffdf80":"#80f4ff",outerColor:y?"#e8194a":"#2458ff",outerColorDark:y?"#ff3a6e":"#38ecff"})}B.sparks(ve,Ie,{n:20,speed:230,dur:480,colors:["#58ecff","#ffbe2e","#ff3a6e","#ffffff"],size:3.8}),f(c,"\u30D1\u30EA\u30F3\u30C3!!",{x:n.offsetLeft+102,y:n.offsetTop-44,palette:"solar",size:28,tilt:-10,dur:880}),C.textContent="02 GUARD CRUSH! Hex crystal barrier shattered \u2014 golden check carved!",G("Ship v2 release guard crushed and checked")}else d.role==="parry"&&j(1),u.parryClang(),_(c,3.8,170),X.push({t0:performance.now(),dur:520,x:ve,y:Ie,scale:1.05,rot:Math.random()*.4}),B.sparks(ve,Ie,{n:18,speed:215,dur:420,colors:["#ffcf38","#38ecff","#ffffff"],size:3.4}),d.role==="parry"&&(f(c,"\u30AC\u30AD\u30F3\u30C3!!",{x:n.offsetLeft+92,y:n.offsetTop-44,palette:"cyan",size:28,tilt:-11,dur:860}),C.textContent="01 PERFECT PARRY! Metallic Sekiro/SF3 clang locked Deploy to production.",G("Deploy to production parried and checked"));$.every($e=>$e.input.checked)&&setTimeout(()=>{h===d.seq&&$.every($e=>$e.input.checked)&&We()},145)}else d.el.classList.remove("checked"),d.box.classList.remove("on","punch"),d.tag?.classList.remove("show"),J(d,!1,!1),Oe(),u.puff(),B.sparks(ve,Ie,{n:8,speed:95,dur:360,colors:["#38ecff","#a855f7"],gravity:-35,size:2.6}),$.every($e=>!$e.input.checked)&&j(0),C.textContent="Task unchecked \u2014 barrier re-armed.",G("Task unchecked")}function ue(){Ae.forEach(d=>clearTimeout(d)),Ae=[]}function st(){ue(),Oe(),g.snap(0),X=[],Ce=[],ce=[],Ve=[],$.forEach(d=>{d.seq++,d.input.checked=!1,d.el.classList.remove("checked","chained"),d.box.classList.remove("on","punch"),d.tag?.classList.remove("show"),J(d,!1,!1)}),j(0),C.textContent="Click any row: Perfect Parry \u2192 Hex Guard Crush \u2192 3\xD7 Chain All-Clear."}function rt(d,je){let h=$[d];!h||h.input.checked===!!je||(h.input.checked=!!je,Ee(h,h.input.checked))}function at(){st(),Ae.push(setTimeout(()=>rt(0,!0),550)),Ae.push(setTimeout(()=>rt(1,!0),2050)),Ae.push(setTimeout(()=>rt(2,!0),3550))}$.forEach(d=>{d.input.addEventListener("change",()=>{ue(),Ee(d,d.input.checked)})}),R.querySelectorAll(".parry-chips .chip[data-pr]").forEach(d=>{d.addEventListener("click",()=>{let je=d.dataset.pr;je==="demo"?at():je==="reset"?st():je==="parry"?(st(),rt(0,!0)):je==="crush"?(st(),rt(0,!0),setTimeout(()=>rt(1,!0),120)):je==="chain"&&(st(),rt(0,!0),rt(1,!0),setTimeout(()=>rt(2,!0),160))})}),l.guard={set(d){rt(0,d)},setRow:rt,demo:at,reset:st}})()}bridge({root:e,emit:s}){let t=this._rows=[...e.querySelectorAll(".parry-row")],r=(this.getAttribute("items")||"").split("|").map(p=>p.trim()).filter(Boolean);t.forEach((p,i)=>{r[i]&&(p.querySelector(".word").textContent=r[i]);let k=p.querySelector("input");k.addEventListener("change",()=>s("change",{index:i,checked:k.checked}))})}get checked(){return this._rows.map(e=>e.querySelector("input").checked)}set checked(e){[].concat(e).forEach((s,t)=>this.setRow(t,!!s))}};bt("aura-checkbox",ao);var Qo=`
<div class="stage" id="s-tp">
  <div class="tp-wrap">
    <div class="tp-row">
      <span class="tp-cap">TURBO</span>
      <button class="tp" role="switch" aria-checked="false" aria-label="Turbo flash step">
        <span class="tp-on-txt" aria-hidden="true">ON</span>
        <span class="ghost"></span>
        <span class="k"></span>
      </button>
    </div>
    <div class="tp-chips" aria-label="Jump to flash-step toggle stage">
      <button class="chip" type="button" data-tp="demo">Demo Flash-Step</button>
      <button class="chip" type="button" data-tp="on">Toggle ON</button>
      <button class="chip" type="button" data-tp="off">Toggle OFF</button>
    </div>
  </div>
</div>
<p class="line" id="l-tp">Standby. Flip to flash-step with afterimages and sonic boom.</p>
`,so=class extends xt{static key="tp";static markup=Qo;setup(e){let{document:s,soloKey:t,state:r,ELEMENTS:p,getElement:i,elStyleIdx:k,sound:u,spawnSfx:f,mountLiveSfx:me,layoutCallbacks:ie,api:l,makeAura:v,makeFx:Y,shake:_,flashHot:pe,rgbRecoil:le,announce:G}=e;(()=>{let R=s.getElementById("s-tp"),we=R.closest(".cell"),n=R.querySelector(".tp-wrap").querySelector(".tp-row"),D=n.querySelector(".tp"),A=D.querySelector(".k"),C=s.getElementById("l-tp"),g=v(n,{mode:"brushRibbon",palette:"arcane",height:66,speed:1.85,z:6}),O=Y(n,{z:3,bleed:195}),B=Y(n,{z:9,bleed:195}),$=[],X=[],Ce=[],ce=[],Ve=[],Ae=[],ae=[],ot=[],q=[],j=[],S=!1,F=0,J=0,Le=[...Array(24)].map((h,ve)=>({x:(Math.random()-.5)*168,y:Math.random(),vy:.36+Math.random()*.48,sway:6+Math.random()*11,phase:Math.random()*6.28,sz:1.8+Math.random()*2.5,cyan:ve%3===0,diamond:ve%2===0}));function Ue(h){if(t==="tp"){let ve=s.getElementById("x-steps");ve&&ve.querySelectorAll("span[data-st]").forEach(Ie=>{Ie.classList.toggle("on",Number(Ie.dataset.st)===h)})}}function We(){let $e=D.offsetWidth||148,z=D.offsetHeight||68;g.place(D.offsetLeft-56,D.offsetTop-98,$e+56*2,z+98+46,{cx:56+$e/2,cy:98+z/2,hw:$e/2-2,hh:z/2-2,r:z/2})}ie.push(We),We();function Oe(){let h=D.offsetLeft,ve=D.offsetTop,Ie=D.offsetWidth||148,$e=D.offsetHeight||68,z=ve+$e/2;return{bx:h,by:ve,bw:Ie,bh:$e,cy:z,leftX:h+35,rightX:h+Ie-35,midX:h+Ie/2}}function Ee(h,ve,Ie,$e,z,w,y,T=!0){if(ve.length<3||w<=.02)return;let b=E=>{let I=[],H=[];for(let m=0;m<ve.length;m++){let L=m/(ve.length-1),U=Math.pow(Math.sin(L*Math.PI),.72)*(.58+.52*Math.sin(L*Math.PI*.75)),Q=Ie*E*U*.5,be=ve[Math.max(0,m-1)],Te=ve[Math.min(ve.length-1,m+1)],Z=Te[0]-be[0],Re=Te[1]-be[1],te=Math.hypot(Z,Re)||1,qe=-Re/te,De=Z/te;I.push([ve[m][0]+qe*Q,ve[m][1]+De*Q]),H.push([ve[m][0]-qe*Q,ve[m][1]-De*Q])}h.beginPath(),h.moveTo(I[0][0],I[0][1]);for(let m=1;m<I.length;m++)h.lineTo(I[m][0],I[m][1]);for(let m=H.length-1;m>=0;m--)h.lineTo(H[m][0],H[m][1]);h.closePath()};y?(b(2),h.globalAlpha=w*.24,h.fillStyle=$e,h.fill()):T&&(b(1.26),h.globalAlpha=w*.86,h.fillStyle="#151024",h.fill()),b(1),h.globalAlpha=w*.96,h.fillStyle=$e,h.fill(),z&&(b(.38),h.globalAlpha=w,h.fillStyle=z,h.fill())}function ue(h,ve,Ie,$e,z){}O.addPersistent((h,ve,Ie)=>{let $e=Oe();F+=((S?1:0)-F)*.12;for(let z=$.length-1;z>=0;z--){let w=$[z],y=(ve-w.t0)/w.dur;if(y<0)continue;if(y>=1){$.splice(z,1);continue}let T=1-Math.pow(1-y,2.2),b=(1-Math.pow(y,1.45))*w.maxA,E=w.x+w.driftX*T,I=1.12+(1-y)*.22,H=.94-(1-y)*.08;h.save(),h.translate(E,w.y),h.scale(I,H),Ie&&(h.globalCompositeOperation="lighter"),h.globalAlpha=b,h.fillStyle=w.fill,h.strokeStyle=w.stroke,h.lineWidth=2.6,h.beginPath(),h.arc(0,0,w.r,0,Math.PI*2),h.fill(),h.stroke(),h.restore()}for(let z=ot.length-1;z>=0;z--){let w=ot[z],y=(ve-w.t0)/w.dur;if(y<0)continue;if(y>=1){ot.splice(z,1);continue}let T=Math.sin(y*Math.PI),b=w.dir*y*54;h.save(),Ie&&(h.globalCompositeOperation="lighter"),h.globalAlpha=T*(Ie?.9:.92),h.fillStyle=Ie?w.colDark:w.colLight;let E=w.x0+b,I=w.x1+b,H=w.w*.5*(1-y*.35);h.beginPath(),h.moveTo(E,w.y),h.lineTo(E+(I-E)*.64,w.y-H),h.lineTo(I,w.y),h.lineTo(E+(I-E)*.64,w.y+H),h.closePath(),h.fill(),h.restore()}}),B.addPersistent((h,ve,Ie)=>{let z=ve*.001,w=Oe();for(let y=X.length-1;y>=0;y--){let T=X[y],b=(ve-T.t0)/T.dur;if(b<0)continue;if(b>=1){X.splice(y,1);continue}let E=b<.12?b/.12:1-Math.pow((b-.12)/.88,1.45),I=T.pts,H=(m,L,U)=>{let Q=[],be=[];for(let Te=0;Te<I.length;Te++){let Z=Te/(I.length-1),Re=Math.pow(Math.sin(Z*Math.PI),.52),te=T.w*m*Re*.5,qe=I[Math.max(0,Te-1)],De=I[Math.min(I.length-1,Te+1)],a=De[0]-qe[0],M=De[1]-qe[1],N=Math.hypot(a,M)||1,se=-M/N,ye=a/N;Q.push([I[Te][0]+se*te,I[Te][1]+ye*te]),be.push([I[Te][0]-se*te,I[Te][1]-ye*te])}h.beginPath(),h.moveTo(Q[0][0],Q[0][1]);for(let Te=1;Te<Q.length;Te++)h.lineTo(Q[Te][0],Q[Te][1]);for(let Te=be.length-1;Te>=0;Te--)h.lineTo(be[Te][0],be[Te][1]);h.closePath(),h.globalAlpha=E*U,h.fillStyle=L,h.fill()};h.save(),Ie&&(h.globalCompositeOperation="lighter"),Ie?H(2.1,T.midCol,.25):H(1.36,"#141022",.92),H(1.16,T.rimCol,.94),H(.84,T.midCol,.98),H(.36,"#ffffff",1),h.restore()}for(let y=Ce.length-1;y>=0;y--){let T=Ce[y],b=(ve-T.t0)/T.dur;if(b<0)continue;if(b>=1){Ce.splice(y,1);continue}let E=1-Math.pow(1-b,2.7),I=1-Math.pow(b,1.5),H=Math.max(1,T.rx0+(T.rx1-T.rx0)*E),m=Math.max(1,T.ry0+(T.ry1-T.ry0)*E),L=T.x+T.shiftX*E;h.save(),h.translate(L,T.y),h.rotate(T.tilt),Ie&&(h.globalCompositeOperation="lighter"),Ie||(h.globalAlpha=I*.72,h.strokeStyle="#161124",h.lineWidth=(T.w+7.5)*(1-b*.42),h.beginPath(),h.ellipse(0,0,H+4,m+6,0,0,Math.PI*2),h.stroke()),h.globalAlpha=I*.8,h.strokeStyle=T.outerCol,h.lineWidth=(T.w+4.5)*(1-b*.42),h.beginPath(),h.ellipse(0,0,H+4,m+6,0,0,Math.PI*2),h.stroke(),h.globalAlpha=I*.96,h.strokeStyle=T.midCol,h.lineWidth=T.w*(1-b*.42),h.beginPath(),h.ellipse(0,0,H,m,0,0,Math.PI*2),h.stroke(),h.globalAlpha=I,h.strokeStyle="#ffffff",h.lineWidth=2.2,h.beginPath(),h.ellipse(0,0,H,m,0,0,Math.PI*2),h.stroke(),h.restore()}for(let y=ce.length-1;y>=0;y--){let T=ce[y],b=(ve-T.t0)/T.dur;if(b<0)continue;if(b>=1){ce.splice(y,1);continue}let E=1-Math.pow(1-b,2.5),I=1-Math.pow(b,1.65),H=T.rx0+(T.rx1-T.rx0)*E,m=T.ry0+(T.ry1-T.ry0)*E,L=T.a0+T.dir*b*1.45,U=[];for(let Q=0;Q<=18;Q++){let be=L+Q/18*T.span*T.dir;U.push([T.x+Math.cos(be)*H,T.y+Math.sin(be)*m])}h.save(),Ie&&(h.globalCompositeOperation="lighter"),Ee(h,U,T.w*(1-b*.35),T.col,T.core,I,Ie,!0),h.restore()}for(let y=Ve.length-1;y>=0;y--){let T=Ve[y],b=(ve-T.t0)/T.dur;if(b<0)continue;if(b>=1){Ve.splice(y,1);continue}let E=b<.12?b/.12:1-Math.pow((b-.12)/.88,1.42),I=.6+.72*Math.sin(Math.min(1,b*1.4)*Math.PI*.5);h.save(),h.translate(T.x,T.y),h.rotate(b*.18),Ie&&(h.globalCompositeOperation="lighter"),h.beginPath();for(let m=0;m<32;m++){let L=m/32*Math.PI*2+T.rot,U=m%2===0,Q=m%4===0,be=(U?Q?96:64:22)*I,Te=Math.cos(L)*be,Z=Math.sin(L)*be;m===0?h.moveTo(Te,Z):h.lineTo(Te,Z)}h.closePath(),h.globalAlpha=E*.94,h.fillStyle="#ffcf38",h.fill(),Ie||(h.strokeStyle="#181024",h.lineWidth=1.6,h.stroke());let H=h.createRadialGradient(0,0,5,0,0,52*I);H.addColorStop(0,"#ffffff"),H.addColorStop(.54,"#fff8cc"),H.addColorStop(.82,"rgba(56, 232, 255, 0.45)"),H.addColorStop(1,"rgba(255, 208, 56, 0)"),h.globalAlpha=E,h.fillStyle=H,h.beginPath(),h.arc(0,0,52*I,0,Math.PI*2),h.fill(),h.restore()}for(let y=Ae.length-1;y>=0;y--){let T=Ae[y],b=(ve-T.t0)/T.dur;if(b>=1){Ae.splice(y,1);continue}let E=1-Math.pow(1-b,2.5),I=T.x+Math.cos(T.a)*T.dist*E,H=T.y+Math.sin(T.a)*T.dist*E,m=1-Math.pow(b,2),L=T.sz*(1-b*.25);h.save(),h.translate(I,H),h.rotate(T.a),h.globalAlpha=m,h.fillStyle=T.col,h.strokeStyle=Ie?"#ffffff":"#141022",h.lineWidth=1.5,h.beginPath(),h.moveTo(L*1.55,0),h.lineTo(0,-L*.56),h.lineTo(-L*1.15,0),h.lineTo(0,L*.56),h.closePath(),h.fill(),h.stroke(),h.restore()}for(let y=ae.length-1;y>=0;y--){let T=ae[y],b=(ve-T.t0)/T.dur;if(b>=1){ae.splice(y,1);continue}let E=1-Math.pow(1-b,2.9),I=T.x+Math.cos(T.a)*T.dist*E,H=T.y+Math.sin(T.a)*T.dist*E-Math.sin(b*Math.PI)*14,m=1-Math.pow(b,2.1),L=T.sz*(1-b*.22);h.save(),h.translate(I,H),h.rotate(T.rot0+T.rv*b),h.globalAlpha=m,h.fillStyle=T.isBlue?"#4ab4ff":"#2c2544",h.strokeStyle=Ie?"#dffbff":"#141022",h.lineWidth=1.6,h.fillRect(-L/2,-L/2,L,L),h.strokeRect(-L/2,-L/2,L,L),h.fillStyle=T.isBlue?"#e4fbff":"#ffcf38",h.fillRect(-L/2+1,-L/2+1,L*.45,L*.36),h.restore()}if(S){for(let y of Le){y.y=(y.y+y.vy*.016)%1;let T=Math.sin(y.y*Math.PI)*.94,b=w.midX+y.x+Math.sin(z*4.5+y.phase)*y.sway,E=w.by+16-y.y*108,I=y.sz*(1-y.y*.42);h.save(),Ie&&(h.globalCompositeOperation="lighter"),h.globalAlpha=T,h.fillStyle=y.cyan?"#58ecff":"#ffcf38",h.beginPath(),y.diamond?(h.moveTo(b,E-I*1.45),h.lineTo(b+I,E),h.lineTo(b,E+I*1.45),h.lineTo(b-I,E),h.closePath()):h.arc(b,E,I,0,Math.PI*2),h.fill(),h.restore()}if(B.visible&&ve-J>340){J=ve;let y=Math.random()<.55,T=y?w.by+2:w.by+w.bh-2,b=y?w.by-22:w.by+w.bh+18,E=w.bx+14+Math.random()*(w.bw-28),I=w.bx+14+Math.random()*(w.bw-28);B.bolt(E,T,I,b,{dur:210,width:1.9,jag:.32,midColor:"#c4f8ff",outerColor:"#7b3aff",outerColorDark:"#38ecff"})}}});function st(){j.forEach(h=>clearTimeout(h)),j=[]}function rt(){q.forEach(h=>clearTimeout(h)),q=[]}function at(h,{cinematic:ve=!1}={}){let Ie=typeof h=="boolean"?h:D.getAttribute("aria-checked")!=="true",$e=D.getAttribute("aria-checked")==="true";if(Ie===$e)return;st(),We(),pe(we,1300);let z=Oe(),w=$e?z.rightX:z.leftX,y=Ie?z.rightX:z.leftX,T=performance.now();if(Ie){Ue(1),S=!1,g.on=!1,u.toggleFlashStep(),$.push({t0:T,dur:620,x:w-76,y:z.cy,r:24,driftX:-14,fill:"rgba(56, 232, 255, 0.24)",stroke:"rgba(36, 216, 255, 0.72)",maxA:.86},{t0:T+14,dur:600,x:w-56,y:z.cy,r:25,driftX:-10,fill:"rgba(138, 68, 255, 0.32)",stroke:"rgba(168, 96, 255, 0.84)",maxA:.9},{t0:T+28,dur:580,x:w-36,y:z.cy,r:26,driftX:-6,fill:"rgba(232, 25, 86, 0.40)",stroke:"rgba(255, 58, 110, 0.90)",maxA:.95},{t0:T+42,dur:550,x:w-18,y:z.cy,r:26,driftX:-2,fill:"rgba(56, 232, 255, 0.46)",stroke:"rgba(140, 246, 255, 0.95)",maxA:.96},{t0:T+56,dur:510,x:w-2,y:z.cy,r:26,driftX:8,fill:"rgba(255, 255, 255, 0.52)",stroke:"rgba(255, 255, 255, 0.95)",maxA:.98}),X.push({t0:T,dur:520,w:14.5,rimCol:"#e8195a",midCol:"#18d8ff",pts:[[z.bx-48,z.by+z.bh+56],[z.midX-8,z.cy+14],[z.midX-28,z.cy-2],[z.midX+24,z.cy-6],[z.midX+4,z.cy-22],[z.bx+z.bw+54,z.by-52]]},{t0:T+28,dur:460,w:7.5,rimCol:"#8b4dff",midCol:"#ffcf38",pts:[[z.bx-64,z.cy+18],[z.midX-22,z.cy+6],[z.midX+12,z.cy-12],[z.bx+z.bw+66,z.cy-24]]}),B.bolt(z.bx-48,z.cy+12,z.bx+z.bw+38,z.cy-14,{dur:290,width:2.6,jag:.28,midColor:"#d0faff",outerColor:"#18c8ff",outerColorDark:"#38ecff"}),B.bolt(z.bx-30,z.cy-24,z.bx+z.bw+24,z.cy+20,{dur:270,width:2.2,jag:.3,midColor:"#ffe0f0",outerColor:"#e8195a",outerColorDark:"#ff3a6e"}),B.bolt(z.bx-16,z.by+z.bh+18,z.bx+z.bw+44,z.by-20,{dur:250,width:2,jag:.28,midColor:"#e6d8ff",outerColor:"#7b3aff",outerColorDark:"#a855f7"});for(let E=0;E<14;E++){let I=z.by-24+E/13*(z.bh+48),H=130+E%4*46;ot.push({t0:T+E*10,dur:380,x0:z.bx-96+E%3*24,x1:z.bx-96+E%3*24+H,y:I,w:E%3===0?5.2:E%2===0?3.4:2.2,dir:1,colLight:E%4===0?"#18c8ff":E%5===0?"#e8194a":"#161024",colDark:E%3===0?"#58ecff":E%3===1?"#ff3a6e":"#ffcf38"})}f(n,"\u30B7\u30E5\u30C3!",{x:z.bx+8,y:z.by-58,palette:"cyan",size:28,tilt:-10,dur:780}),f(n,"\u77AC\u6B69!",{x:z.bx+z.bw+10,y:z.by-44,palette:"cyan",size:29,tilt:-7,dur:800}),D.setAttribute("aria-checked","true"),D.classList.add("dashing"),n.classList.add("on","dashing"),A.getAnimations().forEach(E=>E.cancel());let b=ve?740:125;ve?A.animate([{transform:"translateX(-77px) scaleX(0.80) scaleY(1.22)",offset:0},{transform:"translateX(-68px) scaleX(1.48) scaleY(0.72)",offset:.72},{transform:"translateX(0px) scaleX(1.30) scaleY(0.80)",offset:.92},{transform:"translateX(0px) scale(1)",offset:1}],{duration:b+90,easing:"cubic-bezier(0.2, 0.9, 0.25, 1)"}):A.animate([{transform:"translateX(-77px) scaleX(1.48) scaleY(0.72)"},{transform:"translateX(5px) scaleX(1.24) scaleY(0.82)",offset:.72},{transform:"translateX(0px) scale(1)"}],{duration:190,easing:"cubic-bezier(0.18, 0.95, 0.25, 1)"}),j.push(setTimeout(()=>{Ue(2),D.classList.remove("dashing"),n.classList.remove("dashing"),u.toggleBoom(),_(n,10.5,340),D.animate([{transform:"translateX(0px) scaleX(1) scaleY(1)"},{transform:"translateX(12px) scaleX(1.07) scaleY(0.93)",offset:.18},{transform:"translateX(-4px) scaleX(0.98) scaleY(1.02)",offset:.54},{transform:"translateX(0px) scale(1)"}],{duration:310,easing:"cubic-bezier(0.16, 1, 0.3, 1)"});let E=performance.now();Ce.push({t0:E,dur:680,x:y-30,y:z.cy,shiftX:-14,rx0:16,rx1:48,ry0:32,ry1:118,w:9.5,tilt:-.11,midCol:"#24dcff",outerCol:"#ffcf38"},{t0:E+45,dur:620,x:y-10,y:z.cy,shiftX:-6,rx0:12,rx1:36,ry0:26,ry1:92,w:6.5,tilt:-.09,midCol:"#58f0ff",outerCol:"#e8195a"},{t0:E+95,dur:560,x:y+8,y:z.cy,shiftX:4,rx0:10,rx1:28,ry0:20,ry1:68,w:4.5,tilt:-.06,midCol:"#ffdf6b",outerCol:"#38ecff"}),ce.push({t0:E,dur:560,x:y-6,y:z.cy,rx0:46,rx1:126,ry0:42,ry1:106,a0:-2.15,span:2.35,dir:1,w:12.5,col:"#18d8ff",core:"#f2ffff"},{t0:E+28,dur:540,x:y-6,y:z.cy,rx0:42,rx1:118,ry0:38,ry1:98,a0:1.05,span:2.25,dir:-1,w:11,col:"#e8195a",core:"#fff2a8"}),Ve.push({t0:E,dur:560,x:y,y:z.cy,rot:.12});for(let I=0;I<6;I++){let H=I/6*Math.PI*2+.25,m=82+Math.random()*44,L=I%2===0;B.bolt(y,z.cy,y+Math.cos(H)*m,z.cy+Math.sin(H)*m*.85,{dur:280,width:2.4,jag:.28,midColor:L?"#fff4b0":"#80f4ff",outerColor:L?"#e8194a":"#2458ff",outerColorDark:L?"#ffae24":"#38ecff"})}for(let I=0;I<24;I++){let H=I/24*Math.PI*2+(Math.random()-.5)*.22;Ae.push({t0:E,dur:560+Math.random()*180,x:y,y:z.cy,a:H,dist:56+Math.random()*88,sz:4.5+Math.random()*5.2,col:I%4===0?"#ffcf38":I%5===0?"#ff3a6e":"#48ecff"})}for(let I=0;I<8;I++){let H=-1.2+I/7*2.4+(Math.random()-.5)*.25;ae.push({t0:E,dur:640+Math.random()*180,x:y,y:z.cy,a:H,dist:66+Math.random()*76,sz:7.5+Math.random()*5.5,rot0:Math.random()*6.28,rv:(Math.random()-.5)*9,isBlue:I%2===0})}B.sparks(y,z.cy,{n:32,speed:290,dur:520,colors:["#38ecff","#ffcf38","#ff3a6e","#ffffff"],size:4}),f(n,"\u30C9\u30F3\u30C3!!",{x:y+26,y:z.by-58,palette:"solar",size:34,tilt:-8,dur:940}),C.textContent="02 MACH SONIC BOOM! Triple shock-cone + plasma crescents on impact!"},b)),j.push(setTimeout(()=>{Ue(3),S=!0,We(),g.on=!0,f(n,"\u30E1\u30E9\u30E1\u30E9\u30C3!!",{x:z.midX+6,y:z.by-94,palette:"arcane",size:28,tilt:-5,dur:1320}),C.textContent="03 OVERDRIVE LOCKED ON \u2014 roaring cyan-violet plasma flames & orbiting ribbons."},b+(ve?980:320))),G("Turbo flash step enabled")}else S=!1,g.on=!1,Ue(0),D.setAttribute("aria-checked","false"),D.classList.remove("dashing"),n.classList.remove("on","dashing"),u.toggleOff(),$.push({t0:T,dur:460,x:w+36,y:z.cy,r:24,driftX:12,fill:"rgba(134, 68, 255, 0.30)",stroke:"rgba(168, 96, 255, 0.78)",maxA:.85},{t0:T+18,dur:430,x:w+16,y:z.cy,r:25,driftX:6,fill:"rgba(56, 232, 255, 0.38)",stroke:"rgba(88, 240, 255, 0.86)",maxA:.9},{t0:T+36,dur:390,x:w-2,y:z.cy,r:25,driftX:0,fill:"rgba(255, 255, 255, 0.42)",stroke:"rgba(180, 246, 255, 0.92)",maxA:.92}),ce.push({t0:T,dur:420,x:y+8,y:z.cy,rx0:36,rx1:88,ry0:32,ry1:72,a0:1.4,span:2.1,dir:1,w:8.5,col:"#38ecff",core:"#ffffff"}),B.bolt(w+12,z.cy,y-10,z.cy,{dur:210,width:2.4,jag:.25,midColor:"#b8f4ff",outerColor:"#2660ff",outerColorDark:"#38ecff"}),B.ring(y,z.cy,{r0:8,r1:48,dur:300,color:"#58ecff",outerColor:"#6b38ff",width:5.5}),f(n,"\u30B7\u30E5\u30F3\u30C3!",{x:y-20,y:z.by-48,palette:"cyan",size:24,tilt:9,dur:660}),C.textContent="Vanished back to standby stance.",G("Turbo flash step disabled")}function d(){rt(),st(),S=!1,F=0,g.snap(0),$=[],X=[],Ce=[],ce=[],Ve=[],Ae=[],ae=[],ot=[],D.setAttribute("aria-checked","false"),D.classList.remove("dashing"),n.classList.remove("on","dashing"),A.getAnimations().forEach(h=>h.cancel()),D.getAnimations().forEach(h=>h.cancel()),Ue(0),C.textContent="Standby. Flip to flash-step with afterimages and sonic boom."}function je(){d(),q.push(setTimeout(()=>at(!0,{cinematic:!0}),550)),q.push(setTimeout(()=>at(!1),4650))}D.addEventListener("click",()=>{rt(),at()}),R.querySelectorAll(".tp-chips .chip[data-tp]").forEach(h=>{h.addEventListener("click",()=>{let ve=h.dataset.tp;ve==="demo"?je():ve==="on"?(rt(),at(!0)):ve==="off"&&(rt(),at(!1))})}),l.tp={set:(h,ve)=>at(!!h,ve),demo:je,reset:d}})()}bridge({root:e,emit:s}){let t=this._sw=e.querySelector(".tp"),r=this.getAttribute("label");r&&(e.querySelector(".tp-cap").textContent=r,t.setAttribute("aria-label",r)),new MutationObserver(()=>s("change",this.checked)).observe(t,{attributes:!0,attributeFilter:["aria-checked"]}),this.hasAttribute("checked")&&this.set(!0)}get checked(){return this._sw.getAttribute("aria-checked")==="true"}set checked(e){!!e!==this.checked&&this.set(!!e)}};bt("aura-toggle",so);var ea=`
<div class="stage" id="s-tabs">
  <div class="tabs-wrap">
    <div class="tabs" role="tablist" aria-label="Battle stance">
      <span class="tab-slider" aria-hidden="true"></span>
      <button role="tab" aria-selected="true" id="tab-1" data-stance="flame">Form 1</button>
      <button role="tab" aria-selected="false" tabindex="-1" id="tab-2" data-stance="volt">Form 2</button>
      <button role="tab" aria-selected="false" tabindex="-1" id="tab-3" data-stance="void">Form 3</button>
    </div>
    <div class="tabpanel" role="tabpanel" aria-labelledby="tab-1">Flame Stance \u2014 relentless solar pressure.</div>
  </div>
</div>
<p class="line" id="l-tabs">Switch forms to launch a tag-in crescent slash.</p>
`,ro=class extends xt{static key="tabs";static markup=ea;setup(e){let{document:s,soloKey:t,state:r,ELEMENTS:p,getElement:i,elStyleIdx:k,sound:u,spawnSfx:f,mountLiveSfx:me,layoutCallbacks:ie,api:l,makeAura:v,makeFx:Y,shake:_,flashHot:pe,rgbRecoil:le,announce:G}=e;(()=>{let R=s.getElementById("s-tabs"),we=R.closest(".cell"),c=R.querySelector(".tabs-wrap"),n=c.querySelector(".tabs"),D=n?.querySelector(".tab-slider"),A=[...c.querySelectorAll('[role="tab"]')],C=c.querySelector('[role="tabpanel"]'),g=s.getElementById("l-tabs"),O=v(c,{mode:"kiAura",palette:"solar",height:34,speed:1.4,z:1}),B=v(c,{mode:"brushRibbon",palette:"arcane",speed:1.55,z:2}),$=Y(c,{z:8,bleed:32}),X=.2,Ce={flame:{pal:"solar",col:"#e8194a",mid:"#ffbe2e",sfx:"solar",copy:"Flame Stance \u2014 relentless solar pressure."},volt:{pal:"volt",col:"#2542e8",mid:"#38e4ff",sfx:"cyan",copy:"Volt Stance \u2014 hyper-velocity counter frames."},void:{pal:"arcane",col:"#5b2ae6",mid:"#c878ff",sfx:"arcane",copy:"Void Stance \u2014 phantom guard-break mixups."}},ce=0;function Ve(j){!D||!j||(D.style.left=`${j.offsetLeft}px`,D.style.width=`${j.offsetWidth}px`)}function Ae(j,S,F){if(!n||!j||!S||j===S)return;let J=j.offsetLeft,Le=j.offsetWidth,Ue=S.offsetLeft,We=S.offsetWidth,Oe=[F.hex.pri,F.hex.sec,"#38ecff"];for(let Ee=0;Ee<3;Ee++){let ue=(Ee+1)/4,st=J+(Ue-J)*ue,rt=Le+(We-Le)*ue,at=s.createElement("span");at.className="tab-ghost",at.style.left=`${st}px`,at.style.width=`${rt}px`,at.style.background=Oe[Ee%Oe.length],at.style.boxShadow=`0 0 18px ${Oe[Ee%Oe.length]}`,n.appendChild(at);let d=at.animate([{opacity:.72-Ee*.14,transform:`scaleX(1.08) translateX(${(Ue>J?-6:6)*(3-Ee)}px)`},{opacity:0,transform:"scaleX(0.92) translateX(0px)"}],{duration:280+Ee*55,delay:Ee*24,easing:"cubic-bezier(0.2, 0.85, 0.35, 1)",fill:"forwards"});d.onfinish=()=>at.remove()}}function ae(j){let S=c.getBoundingClientRect(),F=j.getBoundingClientRect();return{x:F.left-S.left+F.width/2,y:F.top-S.top+F.height/2,w:F.width,h:F.height,left:F.left-S.left,top:F.top-S.top}}function ot(){let j=A[ce];Ve(j);let S=ae(j),F=32,J=68;if(O.place(S.left-F,S.top-J,S.w+F*2,S.h+J+14,{cx:F+S.w/2,cy:J+S.h/2,hw:S.w/2-2,hh:S.h/2-2,r:10}),n){let Ue=ae(n),We=64,Oe=58;B.place(Ue.left-We,Ue.top-Oe,Ue.w+We*2,Ue.h+Oe*2,{cx:We+Ue.w/2,cy:Oe+Ue.h/2,hw:Ue.w/2-2,hh:Ue.h/2-2,r:16})}}ie.push(ot),ot(),O.snap(1),B.level=t?.8:.56,B.p2=k(r.el),B.snap(1),function j(){requestAnimationFrame(j),X*=.92,B.p1=X;let S=t?.8:.56;B.level=S+X*.62}();function q(j,S=!0){if(j===ce&&S)return;let F=A[ce],J=A[j],Le=Ce[J.dataset.stance]||Ce.flame;A.forEach((Ee,ue)=>{Ee.setAttribute("aria-selected",String(ue===j)),Ee.tabIndex=ue===j?0:-1}),C.textContent=e.host._panels?.[j]??Le.copy,C.setAttribute("aria-labelledby",J.id);let Ue=ae(F),We=i();ce=j,O.setPalette(We.aura),ot();let Oe=ae(J);if(S){X=1,pe(we,750),le(n),Ae(F,J,We),u.slash(j===1?1.2:j===2?.9:1.05);let Ee=Oe.x>=Ue.x;$.slash(Ue.x,Ue.y+4,Oe.x,Oe.y-4,{dur:290,bend:Ee?-34:34,width:18,color:We.hex.slash,midColor:We.hex.slashMid}),$.glint(Oe.x,Oe.y-8,{r:26,dur:260,color:We.hex.sec,delay:75}),$.sparks(Oe.x,Oe.y-4,{n:16,speed:215,dur:420,colors:We.hex.sparks,delay:70}),(J.dataset.stance==="volt"||We.id==="thunder")&&$.bolt(Ue.x,Ue.y,Oe.x,Oe.y,{dur:220,width:2.2,midColor:We.hex.boltMid,outerColor:We.hex.boltOut,outerColorDark:We.hex.boltDark}),f(c,"\u30B6\u30F3\u30C3!",{x:Oe.x,y:Oe.y-46,palette:We.sfx,size:23,tilt:Ee?-10:9,dur:640}),g.textContent=`Tagged into ${J.textContent} (${We.label.toUpperCase()} stance active).`,G(`${J.textContent} selected`)}}A.forEach((j,S)=>{j.addEventListener("click",()=>q(S,!0)),j.addEventListener("keydown",F=>{if(F.key==="ArrowRight"){F.preventDefault();let J=(S+1)%A.length;A[J].focus(),q(J,!0)}if(F.key==="ArrowLeft"){F.preventDefault();let J=(S+A.length-1)%A.length;A[J].focus(),q(J,!0)}})}),l.tabs={select:j=>q(j,!0)}})()}bridge({root:e,emit:s}){let t=this._tabs=[...e.querySelectorAll("[role=tab]")],r=(this.getAttribute("tabs")||"").split("|").map(i=>i.trim());t.forEach((i,k)=>{r[k]&&(i.textContent=r[k])});let p=this.getAttribute("panels");p&&(this._panels=p.split("|").map(i=>i.trim()),e.querySelector("[role=tabpanel]").textContent=this._panels[0]);for(let i of t)new MutationObserver(()=>{i.getAttribute("aria-selected")==="true"&&s("change",this.selected)}).observe(i,{attributes:!0,attributeFilter:["aria-selected"]})}get selected(){return this._tabs.findIndex(e=>e.getAttribute("aria-selected")==="true")}set selected(e){this.select(+e)}};bt("aura-tabs",ro);var ta=`
<div class="stage" id="s-ki">
  <div class="ki">
    <div class="ki-combo" aria-hidden="true">
      <span class="kc-lbl">COMBO</span>
      <b class="kc-num">00</b>
      <span class="kc-hits">HITS!</span>
    </div>
    <input type="text" placeholder="Enter command (press Enter)" aria-label="Battle command" autocomplete="off" spellcheck="false">
  </div>
</div>
<p class="line" id="l-ki">Focus to ignite ki aura &amp; levitate debris; type for caret sparks.</p>
`,io=class extends xt{static key="ki";static markup=ta;setup(e){let{document:s,soloKey:t,state:r,ELEMENTS:p,getElement:i,elStyleIdx:k,sound:u,spawnSfx:f,mountLiveSfx:me,layoutCallbacks:ie,api:l,makeAura:v,makeFx:Y,shake:_,flashHot:pe,rgbRecoil:le,announce:G}=e;(()=>{let R=s.getElementById("s-ki"),we=R.closest(".cell"),c=R.querySelector(".ki"),n=c.querySelector("input"),D=c.querySelector(".ki-combo"),A=D?.querySelector(".kc-num"),C=s.getElementById("l-ki"),g=v(c,{mode:"kiAura",palette:"solar",height:54,speed:1.5,z:2}),O=Y(c,{z:3,bleed:32}),B=Y(c,{z:7,bleed:96}),$=s.createElement("canvas").getContext("2d"),X=!1,Ce=0,ce=0,Ve=null;function Ae(j,{pop:S=!0,finisher:F=!1}={}){if(ce=Math.max(0,Math.min(99,j)),!(!D||!A)){if(ce<=0){D.classList.remove("show","pop","finisher"),g.level=X?.82:.4;return}A.textContent=String(ce).padStart(2,"0"),D.classList.add("show"),D.classList.toggle("finisher",F),g.level=Math.min(1.85,.85+ce*.085),g.speed=1.45+Math.min(1.1,ce*.08),S&&(D.classList.remove("pop"),D.offsetWidth,D.classList.add("pop"),clearTimeout(D._popTimer),D._popTimer=setTimeout(()=>D.classList.remove("pop"),140))}}let ae=[...Array(11)].map((j,S)=>({x:-.04+S/10*1.08+(Math.random()-.5)*.05,y:Math.random(),vy:.24+Math.random()*.28,sz:3.5+Math.random()*4.2,rot:Math.random()*6.28,rv:(Math.random()-.5)*3.5,alpha:0}));O.addPersistent((j,S,F)=>{let Le=n.offsetWidth,Ue=n.offsetLeft,We=n.offsetTop,Oe=n.offsetHeight,Ee=!1;for(let ue of ae){if(ue.alpha+=((X?1:0)-ue.alpha)*.1,ue.alpha<.02)continue;Ee=!0,ue.y+=ue.vy*.016,ue.y>1&&(ue.y=0),ue.rot+=ue.rv*.016;let st=Ue+ue.x*Le+Math.sin(S*.004+ue.rot)*4,rt=We+Oe+10-ue.y*(Oe+74),at=Math.sin(ue.y*Math.PI)*ue.alpha,d=ue.sz;j.save(),j.translate(st,rt),j.rotate(ue.rot),j.globalAlpha=at*.9,j.fillStyle=F?"#4c4668":"#352e45",j.strokeStyle=F?"#ffbe2e":"#17121f",j.lineWidth=1.2,j.beginPath(),j.moveTo(-d,d*.4),j.lineTo(-d*.3,-d*.75),j.lineTo(d*.85,-d*.35),j.lineTo(d*.5,d*.7),j.closePath(),j.fill(),j.stroke(),j.restore()}if(X&&S-Ce>520+Math.random()*500){Ce=S;let ue=Math.random()<.5?Ue+4:Ue+Le-4;B.bolt(ue,We+Oe-4,ue+(ue<Ue+Le/2?-18:18),We-28,{dur:200,width:1.7,jag:.28,anchorFlare:!1})}});function ot(){g.place(n.offsetLeft-28,n.offsetTop-82,n.offsetWidth+28*2,n.offsetHeight+82+20,{cx:28+n.offsetWidth/2,cy:82+n.offsetHeight/2,hw:n.offsetWidth/2,hh:n.offsetHeight/2,r:12})}ie.push(ot),ot();function q(){let j=getComputedStyle(n);$.font=`${j.fontWeight} ${j.fontSize} ${j.fontFamily}`;let S=n.value.slice(0,n.selectionStart??n.value.length),F=$.measureText(S).width;return n.offsetLeft+Math.min(n.offsetWidth-18,16+F)}n.addEventListener("focus",()=>{X=!0,ot(),g.level=Math.max(.85,.85+ce*.08),g.on=!0,pe(we,900);let j=n.offsetLeft+n.offsetWidth/2,S=n.offsetTop+n.offsetHeight/2,F=i();B.ring(j,S,{r0:28,r1:112,dur:320,color:F.hex.sec,outerColor:F.hex.pri,width:5.5,aspect:.34}),u.crackle(.95),C.textContent="KI CHARGING \u2014 type to build combo hits, press Enter for Finisher!"}),n.addEventListener("blur",()=>{X=!1,g.on=!1,C.textContent="Power lowered. Focus again to ignite ki."}),n.addEventListener("input",()=>{let j=q(),S=n.offsetTop+n.offsetHeight/2,F=i(),J=n.value.length;if(clearTimeout(Ve),J===0)Ae(0,{pop:!1});else{let Le=Math.max(ce+1,J);Ae(Le,{pop:!0,finisher:!1}),u.comboTick(Le),B.glint(j,S,{r:17,dur:185,color:F.hex.sec}),B.sparks(j,S,{n:7,speed:145,dur:270,colors:F.hex.sparks,gravity:55,size:2.8}),Le>=5&&Le%5===0&&B.ring(j,S,{r0:6,r1:38,dur:240,color:F.hex.sec,outerColor:F.hex.pri,width:4.5}),C.textContent=`${String(Le).padStart(2,"0")} HIT COMBO! Press Enter to detonate Finisher.`,Ve=setTimeout(()=>{X||Ae(0,{pop:!1})},4500)}}),n.addEventListener("keydown",j=>{if(j.key==="Enter"){e.emit("aura-submit",n.value);let S=n.value.trim()||"FINISHER",F=n.offsetLeft+n.offsetWidth/2,J=n.offsetTop+n.offsetHeight/2,Le=i(),Ue=Math.max(1,ce||S.length);Ae(Ue,{pop:!0,finisher:!0}),pe(we,1200),u.unleash(),_(c,8,280),le(c),B.impactFrame(F,J,{rMax:118,spikes:26,dur:390,colors:Le.hex.sparks}),B.ring(F,J,{r0:24,r1:152,dur:400,color:Le.hex.sec,outerColor:Le.hex.pri,width:8.5,aspect:.36}),B.slash(n.offsetLeft-14,J+8,n.offsetLeft+n.offsetWidth+14,J-10,{dur:280,bend:-16,width:15,color:Le.hex.slash,midColor:Le.hex.slashMid}),B.sparks(F,J,{n:24,speed:270,dur:480,debris:!0,colors:Le.hex.sparks}),f(c,Ue>=5?"\u6975\u30FB\u767A\u52D5!!":"\u30B4\u30B4\u30B4\u30C3!",{x:F-32,y:n.offsetTop-26,palette:Le.sfx,size:25,tilt:-9,dur:820}),C.textContent=`COMBO FINISHER (${Ue} HITS) \xB7 "${S}"!`,G(`Combo finisher executed ${S} with ${Ue} hits`)}}),l.ki={focus:()=>n.focus(),blur:()=>n.blur(),type:(j,{finish:S=!1}={})=>{n.focus(),ce=0,n.value="";for(let F=0;F<j.length;F++)n.value=j.slice(0,F+1),n.dispatchEvent(new Event("input"));S&&n.dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",bubbles:!0}))},execute:j=>{n.focus(),ce=Math.max(0,(j?.length||1)-1),n.value=j,n.dispatchEvent(new Event("input")),n.dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",bubbles:!0}))}}})()}bridge({root:e}){let s=this._input=e.querySelector("input");this.hasAttribute("placeholder")&&(s.placeholder=this.getAttribute("placeholder")),this.getAttribute("label")&&s.setAttribute("aria-label",this.getAttribute("label")),this.hasAttribute("value")&&(s.value=this.getAttribute("value"))}get value(){return this._input.value}set value(e){this._input.value=String(e??"")}};bt("aura-input",io);var oa=`
<div class="stage" id="s-radio">
  <div class="radio-wrap">
    <fieldset class="radio">
      <legend class="sr">Elemental affinity</legend>
      <label data-el="Flame"><input type="radio" name="el" value="Flame"><span class="dot"></span>Flame</label>
      <label data-el="Volt" class="lit"><input type="radio" name="el" value="Volt" checked><span class="dot"></span>Volt</label>
      <label data-el="Gale"><input type="radio" name="el" value="Gale"><span class="dot"></span>Gale</label>
    </fieldset>
  </div>
</div>
<p class="line" id="l-radio">Volt locked on. Pick another element to fire homing bolts.</p>
`,lo=class extends xt{static key="radio";static markup=oa;setup(e){let{document:s,soloKey:t,state:r,ELEMENTS:p,getElement:i,elStyleIdx:k,sound:u,spawnSfx:f,mountLiveSfx:me,layoutCallbacks:ie,api:l,makeAura:v,makeFx:Y,shake:_,flashHot:pe,rgbRecoil:le,announce:G}=e;(()=>{let R=s.getElementById("s-radio"),we=R.closest(".cell"),c=R.querySelector(".radio-wrap"),n=[...c.querySelectorAll("label")],D=s.getElementById("l-radio"),A=Y(c,{z:7,bleed:36}),C=v(c,{mode:"brushRibbon",palette:"arcane",speed:1.45,z:2}),g=n.find(S=>S.classList.contains("lit"))||n[1]||n[0],O=.25,B=0,$=0,X=0,Ce=0,ce=!1,Ve=16,Ae=0;function ae(S){let F=S?.querySelector(".dot");if(!F)return null;let J=c.getBoundingClientRect(),Le=F.getBoundingClientRect();return Le.width<4?null:[Le.left-J.left+Le.width*.5,Le.top-J.top+Le.height*.5]}function ot(S=!1){let F=ae(g);F&&(X=F[0],Ce=F[1],(S||!ce)&&(B=X,$=Ce,ce=!0))}A.addPersistent((S,F,J)=>{if(ce||ot(!0),!ce)return;B+=(X-B)*.24,$+=(Ce-$)*.24,Ve+=(16.5-Ve)*.16,Ae*=.88;let Le=F*.001,Ue=i(),We=Ue.hex.pri,Oe=Ue.hex.sec,Ee=Ue.hex.light||"#ffffff";S.save(),S.translate(B,$),J&&(S.globalCompositeOperation="lighter"),S.save(),S.rotate(Le*1.15),S.strokeStyle=J?Oe:We,S.globalAlpha=.58+Ae*.38,S.lineWidth=1.5,S.setLineDash([7,6]),S.beginPath(),S.arc(0,0,Ve+6.5,0,Math.PI*2),S.stroke(),S.setLineDash([]),S.restore(),S.save(),S.rotate(-Le*1.65+Math.PI*.25);let ue=11.5+Ae*4.5;S.strokeStyle=Ae>.25?"#ffffff":J?Ee:We,S.globalAlpha=.78+Ae*.22,S.lineWidth=1.8+Ae*1,S.strokeRect(-ue,-ue,ue*2,ue*2),S.restore();let st=Ve+1.5,rt=7.5;S.strokeStyle=Ae>.3?"#ffffff":J?Oe:We,S.lineWidth=2.3+Ae*1.1,S.lineCap="square",S.globalAlpha=.9+Ae*.1;let at=[[-1,-1],[1,-1],[1,1],[-1,1]];for(let[d,je]of at)S.beginPath(),S.moveTo(d*st,je*(st-rt)),S.lineTo(d*st,je*st),S.lineTo(d*(st-rt),je*st),S.stroke();S.strokeStyle="#ffffff",S.lineWidth=1.6,S.globalAlpha=.72+Ae*.28;for(let d=0;d<4;d++){let je=d*Math.PI*.5;S.beginPath(),S.moveTo(Math.cos(je)*(st+2),Math.sin(je)*(st+2)),S.lineTo(Math.cos(je)*(st+7),Math.sin(je)*(st+7)),S.stroke()}S.restore()});function q(){if(!g)return;ot(!1);let S=c.getBoundingClientRect(),F=g.getBoundingClientRect();if(F.width<10)return;let J=F.left-S.left,Le=F.top-S.top,Ue=52,We=44;C.place(J-Ue,Le-We,F.width+Ue*2,F.height+We*2,{cx:Ue+F.width/2,cy:We+F.height/2,hw:F.width/2-2,hh:F.height/2-2,r:14})}ie.push(()=>{ot(!0),q()}),q(),ot(!0),C.level=t?.78:.56,C.p2=k(r.el),C.snap(1),function S(){requestAnimationFrame(S),O*=.91,C.p1=O;let F=t?.78:.56;C.level=F+O*.62}();function j(S){let F=S.dataset.el||"Volt",J=i();g=S,O=1,Ve=29,Ae=1,q();let Le=S.querySelector(".dot"),Ue=c.getBoundingClientRect(),We=Le.getBoundingClientRect(),Oe=We.left-Ue.left+We.width/2,Ee=We.top-Ue.top+We.height/2;X=Oe,Ce=Ee,pe(we,800),n.forEach(rt=>rt.classList.remove("lit","hit")),u.homing();let ue=!1,st=()=>{ue||(ue=!0,Ae=1,Ve=12.5,S.classList.add("lit","hit"),le(S),setTimeout(()=>S.classList.remove("hit"),200),u.crackle(1.3),A.ring(Oe,Ee,{r0:6,r1:46,dur:320,color:J.hex.sec,outerColor:J.hex.pri,width:6.5}),A.ring(Oe,Ee,{r0:14,r1:32,dur:240,color:"#ffffff",outerColor:J.hex.sec,width:3}),A.glint(Oe,Ee,{r:24,dur:240,color:J.hex.sec}),A.sparks(Oe,Ee,{n:16,speed:205,dur:420,colors:J.hex.sparks,size:3.4}),(F==="Volt"||J.id==="thunder")&&A.bolt(Oe-32,Ee-22,Oe+24,Ee+24,{dur:220,width:2,midColor:J.hex.boltMid,outerColor:J.hex.boltOut,outerColorDark:J.hex.boltDark}),f(c,"\u30C9\u30B7\u30E5\u30C3!",{x:Oe+52,y:Ee-34,palette:J.sfx,size:21,tilt:-9,dur:600}),D.textContent=`${F} locked on with Tactical Reticle + homing ki bolts!`,G(`${F} selected`))};A.homingBolt(8,Ee-42,Oe,Ee,{dur:240,bend:-46,color:J.hex.pri,midColor:J.hex.sec,onHit:st}),A.homingBolt(10,Ee+44,Oe,Ee,{dur:265,bend:48,color:J.hex.pri,midColor:J.hex.sec})}n.forEach(S=>{let F=S.querySelector("input");F.addEventListener("change",()=>{F.checked&&j(S)})}),l.radio={pick(S){let F=n.find(Le=>Le.dataset.el===S);if(!F)return;let J=F.querySelector("input");J.checked=!0,j(F)}}})()}bridge({root:e,emit:s}){let t=this._inputs=[...e.querySelectorAll("input[type=radio]")];for(let r of t)r.addEventListener("change",()=>{r.checked&&s("change",r.value)});this.getAttribute("label")&&(e.querySelector("legend").textContent=this.getAttribute("label")),this.hasAttribute("value")&&this.pick(this.getAttribute("value"))}get value(){return this._inputs.find(e=>e.checked)?.value??null}set value(e){this.pick(e)}};bt("aura-radio",lo);var aa=`
<div class="stage" id="s-seal">
  <div class="seal-wrap">
    <div class="seal">
      <button class="seal-btn" type="button" aria-label="Hold to confirm singularity seal">
        <span class="seal-fill"></span>
        <span class="en">HOLD TO CONFIRM</span>
      </button>
    </div>
    <div class="seal-chips" aria-label="Jump to singularity hold stage">
      <button class="chip" type="button" data-sl="demo">Demo Hold</button>
      <button class="chip" type="button" data-sl="awake">01 Awake</button>
      <button class="chip" type="button" data-sl="implode">02 Implode</button>
      <button class="chip" type="button" data-sl="detonate">03 Detonate</button>
      <button class="chip" type="button" data-sl="reset">Reset</button>
    </div>
  </div>
</div>
<p class="line" id="l-seal">Press and hold to awaken the seal, implode gravity, and detonate.</p>
`,no=class extends xt{static key="seal";static markup=aa;setup(e){let{document:s,soloKey:t,state:r,ELEMENTS:p,getElement:i,elStyleIdx:k,sound:u,spawnSfx:f,mountLiveSfx:me,layoutCallbacks:ie,api:l,makeAura:v,makeFx:Y,shake:_,flashHot:pe,rgbRecoil:le,announce:G}=e;(()=>{let R=s.getElementById("s-seal"),we=R.closest(".cell"),c=R.querySelector(".seal"),n=c.querySelector(".seal-btn"),D=n.querySelector(".seal-fill"),A=n.querySelector(".en"),C=s.getElementById("l-seal"),g=v(c,{mode:"sealVortex",palette:"arcane",speed:1.25,z:3}),O=Y(c,{z:2,bleed:120}),B=Y(c,{z:7,bleed:140}),$="rest",X=0,Ce=0,ce=0,Ve=0,Ae=!1,ae=!1,ot=0,q=0,j=0,S=0,F=0,J=!1,Le=null,Ue=230,We=56,Oe=()=>[c.clientWidth/2,c.clientHeight/2-8];function Ee(a,M){Le&&(Le.remove(),Le=null),a&&(Le=me(c,a,M))}function ue(a){if(q=a,t==="seal"){let M=s.getElementById("x-steps");M&&M.querySelectorAll("span[data-st]").forEach(N=>{N.classList.toggle("on",Number(N.dataset.st)===a)})}}let st=[{a:-2.92,len:54,w:4.4,kinks:[.08,-.1]},{a:-2.42,len:42,w:3.6,kinks:[-.09,.08]},{a:-1.8,len:32,w:3,kinks:[.07,-.06]},{a:-1.32,len:32,w:3,kinks:[-.07,.06]},{a:-.72,len:44,w:3.6,kinks:[.09,-.08]},{a:-.22,len:56,w:4.4,kinks:[-.08,.1]},{a:.26,len:54,w:4.4,kinks:[.09,-.1]},{a:.84,len:48,w:4,kinks:[-.08,.09]},{a:1.56,len:42,w:3.8,kinks:[.07,-.08]},{a:2.28,len:48,w:4,kinks:[.08,-.09]},{a:2.86,len:54,w:4.4,kinks:[-.09,.1]}],rt=[...Array(28)].map((a,M)=>({ang:M/28*Math.PI*2+(Math.random()-.5)*.25,rad:.35+Math.random()*.65,vAng:(1.5+Math.random()*1.4)*(M%2===0?1:-1),vIn:.42+Math.random()*.45,sz:3.4+Math.random()*5.2,rot:Math.random()*6.28,rv:(Math.random()-.5)*8,alpha:0})),at=[];function d(a,M){at.length=0;for(let N=0;N<14;N++){let se=N/14*Math.PI*2+(Math.random()-.5)*.35,ye=68+Math.random()*68;at.push({cx:a,cy:M,a:se,dist:ye,sz:5.5+Math.random()*6.5,rot0:Math.random()*6.28,rv:(Math.random()-.5)*7.5,t0:performance.now(),dur:760+Math.random()*280,isBlue:N%2===0})}}let je=[];function h(a,M){je.push({cx:a-74,cy:M+8,tilt:-.62,rx:22,ry:58,t0:performance.now(),dur:760},{cx:a+76,cy:M-10,tilt:.62,rx:24,ry:64,t0:performance.now(),dur:820},{cx:a,cy:M,tilt:0,rx:110,ry:42,t0:performance.now(),dur:640})}function ve(){let[a,M]=Oe(),N=320;g.place(a-N/2,M-N/2,N,N,{cx:N/2,cy:N/2,hw:68,hh:68,r:68})}ie.push(ve),ve();function Ie(a,M,N,se,ye,K){if(se<=.01)return;let de=ye*.001,Pe=74,_e=57;a.save(),a.translate(M,N),a.globalAlpha=se;let ze=a.createRadialGradient(0,0,_e*.65,0,0,Pe+24);ze.addColorStop(0,"rgba(255, 224, 96, 0.16)"),ze.addColorStop(.65,K?"rgba(255, 190, 46, 0.42)":"rgba(255, 196, 54, 0.34)"),ze.addColorStop(1,"rgba(255, 170, 20, 0)"),a.fillStyle=ze,a.beginPath(),a.arc(0,0,Pe+24,0,Math.PI*2),a.fill(),a.rotate(de*.55),a.fillStyle="rgba(255, 232, 130, 0.24)",a.beginPath(),a.arc(0,0,Pe,0,Math.PI*2),a.arc(0,0,_e,0,Math.PI*2,!0),a.fill(),a.strokeStyle=K?"#ffe680":"#f29f05",a.lineWidth=2.6,a.beginPath(),a.arc(0,0,Pe,0,Math.PI*2),a.stroke(),a.lineWidth=2,a.beginPath(),a.arc(0,0,_e,0,Math.PI*2),a.stroke();let V=24;a.strokeStyle=K?"#fff8cc":"#d67e00",a.lineWidth=1.6;for(let Ge=0;Ge<V;Ge++){let He=Ge/V*Math.PI*2,Xe=(_e+Pe)*.5;a.save(),a.rotate(He),a.beginPath(),Ge%3===0?(a.moveTo(_e+3,0),a.lineTo(Pe-3,0),a.moveTo(Xe,-4.5),a.lineTo(Xe+4,0),a.lineTo(Xe,4.5)):Ge%3===1?(a.moveTo(_e+4,-3.5),a.lineTo(Pe-4,3.5),a.moveTo(Xe-2,3.5),a.lineTo(Xe+3,-3.5)):a.arc(Xe,0,3.2,0,Math.PI*2),a.stroke(),a.restore()}a.restore()}function $e(a,M,N,se,ye,K){if(se<=.01)return;let de=N+78,Pe=86,_e=28,ze=ye*.001,V=.78+.22*Math.sin(ye*.014);a.save(),a.globalAlpha=se;for(let Xe of st){let Ye=M+Math.cos(Xe.a)*(Pe*.88),lt=de+Math.sin(Xe.a)*(_e*.88),tt=[[Ye,lt]],ke=Xe.a;for(let Be=0;Be<Xe.kinks.length;Be++){ke+=Xe.kinks[Be];let et=Xe.len*(Be+1)/Xe.kinks.length;tt.push([Ye+Math.cos(ke)*et,lt+Math.sin(ke)*et*.45])}let Ne=[],Qe=[];for(let Be=0;Be<tt.length;Be++){let et=Be/(tt.length-1),Ze=Xe.w*Math.pow(1-et,1.35)*.5,ct=tt[Be],pt=tt[Math.min(tt.length-1,Be+1)],o=tt[Math.max(0,Be-1)],x=pt[0]-o[0],W=pt[1]-o[1],Fe=Math.hypot(x,W)||1,he=-W/Fe,ne=x/Fe;Ne.push([ct[0]+he*Ze,ct[1]+ne*Ze]),Qe.push([ct[0]-he*Ze,ct[1]-ne*Ze])}a.fillStyle=K?"#1a1228":"#2a1d35",a.beginPath(),a.moveTo(Ne[0][0],Ne[0][1]);for(let Be=1;Be<Ne.length;Be++)a.lineTo(Ne[Be][0],Ne[Be][1]);for(let Be=Qe.length-1;Be>=0;Be--)a.lineTo(Qe[Be][0],Qe[Be][1]);a.closePath(),a.fill(),a.strokeStyle="#ffcf38",a.lineWidth=1.6,a.globalAlpha=se*V,a.beginPath(),a.moveTo(tt[0][0],tt[0][1]);for(let Be=1;Be<tt.length;Be++)a.lineTo(tt[Be][0],tt[Be][1]);a.stroke(),a.globalAlpha=se}a.translate(M,de),a.scale(1,_e/Pe);let Ge=a.createRadialGradient(0,0,8,0,0,Pe+18);Ge.addColorStop(0,"rgba(182, 92, 255, 0.72)"),Ge.addColorStop(.72,"rgba(138, 48, 232, 0.55)"),Ge.addColorStop(.92,"rgba(120, 42, 224, 0.16)"),Ge.addColorStop(1,"rgba(120, 42, 224, 0)"),a.fillStyle=Ge,a.beginPath(),a.arc(0,0,Pe+18,0,Math.PI*2),a.fill(),a.rotate(ze*1.15),a.strokeStyle="#ffe878",a.lineWidth=3.2,a.beginPath(),a.arc(0,0,Pe*.94,0,Math.PI*2),a.stroke(),a.lineWidth=2,a.beginPath(),a.arc(0,0,Pe*.74,0,Math.PI*2),a.stroke();let He=Xe=>{a.beginPath();for(let Ye=0;Ye<3;Ye++){let lt=Xe+Ye/3*Math.PI*2,tt=Math.cos(lt)*Pe*.72,ke=Math.sin(lt)*Pe*.72;Ye===0?a.moveTo(tt,ke):a.lineTo(tt,ke)}a.closePath(),a.stroke()};a.strokeStyle="#fff3a8",a.lineWidth=2.2,He(0),He(Math.PI/3),a.beginPath(),a.arc(0,0,Pe*.34,0,Math.PI*2),a.stroke(),a.restore()}let z=[...Array(36)].map((a,M)=>{let N=M/36*Math.PI*2,ye=1+(Math.sin(M*3.7+.4)*.09+Math.cos(M*7.3)*.06)+(M%3===0?.05:-.03);return{a:N,jag:ye}}),w=[{a:-2.85,w:28,h:11,tilt:-.22,dist:.96},{a:-2.25,w:32,h:12,tilt:-.14,dist:.94},{a:-1.6,w:26,h:10,tilt:.04,dist:.93},{a:-.95,w:34,h:12,tilt:.16,dist:.95},{a:-.32,w:30,h:11,tilt:.24,dist:.97},{a:.3,w:32,h:13,tilt:.2,dist:.98},{a:.9,w:36,h:14,tilt:.12,dist:.96},{a:1.52,w:34,h:13,tilt:-.02,dist:.95},{a:2.14,w:36,h:14,tilt:-.12,dist:.96},{a:2.76,w:30,h:12,tilt:-.22,dist:.97}],y=[{a:-2.95,len:76,w:5.4,kinks:[.12,-.16,.1],fork:{at:1,da:-.45,len:34}},{a:-2.42,len:62,w:4.6,kinks:[-.11,.14,-.08],fork:{at:1,da:.42,len:28}},{a:-1.92,len:48,w:3.8,kinks:[.09,-.11]},{a:-1.24,len:48,w:3.8,kinks:[-.09,.11]},{a:-.68,len:66,w:4.8,kinks:[.12,-.14,.09],fork:{at:1,da:-.44,len:30}},{a:-.18,len:82,w:5.6,kinks:[-.1,.16,-.11],fork:{at:1,da:.38,len:36}},{a:.24,len:78,w:5.4,kinks:[.11,-.15,.09],fork:{at:1,da:-.42,len:34}},{a:.74,len:68,w:5,kinks:[-.12,.13,-.09],fork:{at:1,da:.46,len:32}},{a:1.26,len:56,w:4.4,kinks:[.1,-.12,.08]},{a:1.86,len:58,w:4.4,kinks:[-.1,.12,-.08],fork:{at:1,da:-.4,len:26}},{a:2.38,len:68,w:5,kinks:[.11,-.13,.1],fork:{at:1,da:.44,len:32}},{a:2.88,len:78,w:5.4,kinks:[-.12,.15,-.09],fork:{at:1,da:-.38,len:34}}],T=[{a:-2.92,d:1.24,sz:7.5,rot:.4},{a:-2.48,d:1.19,sz:6,rot:-.6},{a:-1.96,d:1.18,sz:5.5,rot:.9},{a:-1.16,d:1.18,sz:6.2,rot:-.3},{a:-.58,d:1.22,sz:7.2,rot:.5},{a:-.14,d:1.29,sz:8.2,rot:-.8},{a:.22,d:1.27,sz:7.4,rot:.3},{a:.64,d:1.22,sz:6.5,rot:1.1},{a:1.14,d:1.19,sz:5.8,rot:-.5},{a:1.68,d:1.21,sz:6.8,rot:.7},{a:2.22,d:1.23,sz:7.6,rot:-.4},{a:2.72,d:1.28,sz:7.8,rot:.8},{a:3.04,d:1.34,sz:5.6,rot:-.9},{a:-.02,d:1.36,sz:5.2,rot:.2}],b=[...Array(14)].map((a,M)=>({a0:M/14*Math.PI*2+M%2*.14,phase:M*.19%1,spd:.68+M%4*.16,span:.58+M%3*.24,rxMul:1.02+M%3*.18,ryMul:.94+M%4*.14,w:4.2+M%3*1.6,dir:M%5===0?-1:1,tilt:(M%3-1)*.11,kind:M%4})),E=[...Array(22)].map((a,M)=>({x:(Math.random()-.5)*210,y:Math.random(),vy:.26+Math.random()*.44,sway:6+Math.random()*14,phase:Math.random()*6.28,sz:1.8+Math.random()*2.6,cyan:M%3===0,diamond:M%4===0})),I=[...Array(6)].map((a,M)=>({ox:-82+M*33+(M%2*6-3),oy:M%2===0?-6:12,phase:M*.17,spd:.28+M%3*.07,amp:10+M%2*6,h:58+M%3*16,w:5.5+M%2*2}));function H(a,M,N,se,ye,K){if(se<=.01)return;let de=N+88,Pe=122,_e=43,ze=.7+.3*Math.sin(ye*.006);a.save(),a.globalAlpha=se,a.save(),a.translate(M,de),a.scale(1,_e/Pe);let V=a.createRadialGradient(0,0,Pe*.42,0,0,Pe*1.78);V.addColorStop(0,K?"rgba(4, 6, 16, 0.96)":"rgba(26, 18, 30, 0.82)"),V.addColorStop(.5,K?"rgba(56, 30, 110, 0.38)":"rgba(46, 30, 38, 0.34)"),V.addColorStop(.76,K?"rgba(20, 110, 185, 0.16)":"rgba(180, 72, 22, 0.10)"),V.addColorStop(1,"rgba(0, 0, 0, 0)"),a.fillStyle=V,a.beginPath(),a.arc(0,0,Pe*1.78,0,Math.PI*2),a.fill(),a.restore();let Ge=(ke,Ne,Qe)=>{let Be=[],et=[];for(let Ze=0;Ze<ke.length;Ze++){let ct=Ze/(ke.length-1),pt=Ne*Math.pow(1-ct,1.32)*.5,o=ke[Ze],x=ke[Math.min(ke.length-1,Ze+1)],W=ke[Math.max(0,Ze-1)],Fe=x[0]-W[0],he=x[1]-W[1],ne=Math.hypot(Fe,he)||1,re=-he/ne,fe=Fe/ne;Be.push([o[0]+re*pt,o[1]+fe*pt]),et.push([o[0]-re*pt,o[1]-fe*pt])}a.fillStyle=K?"#0b0e1c":"#1b1420",a.beginPath(),a.moveTo(Be[0][0],Be[0][1]);for(let Ze=1;Ze<Be.length;Ze++)a.lineTo(Be[Ze][0],Be[Ze][1]);for(let Ze=et.length-1;Ze>=0;Ze--)a.lineTo(et[Ze][0],et[Ze][1]);a.closePath(),a.fill(),a.strokeStyle=Qe,a.lineWidth=Math.max(1.1,Ne*.3),a.globalAlpha=se*(.58+.42*ze),a.beginPath(),a.moveTo(ke[0][0],ke[0][1]);for(let Ze=1;Ze<ke.length-1;Ze++)a.lineTo(ke[Ze][0],ke[Ze][1]);a.stroke(),a.globalAlpha=se};for(let ke=0;ke<y.length;ke++){let Ne=y[ke],Qe=M+Math.cos(Ne.a)*(Pe*.86),Be=de+Math.sin(Ne.a)*(_e*.86),et=[[Qe,Be]],Ze=Ne.a;for(let pt=0;pt<Ne.kinks.length;pt++){Ze+=Ne.kinks[pt];let o=Ne.len*1.08*(pt+1)/Ne.kinks.length;et.push([Qe+Math.cos(Ze)*o,Be+Math.sin(Ze)*o*.42])}let ct=ke%3===0?K?"#58ecff":"#18a8e8":K?"#ffcb38":"#ff7a18";if(Ge(et,Ne.w*1.06,ct),Ne.fork&&et[Ne.fork.at]){let pt=et[Ne.fork.at],o=Ne.a+Ne.fork.da,x=[pt[0]+Math.cos(o)*Ne.fork.len*.56,pt[1]+Math.sin(o)*Ne.fork.len*.26],W=[x[0]+Math.cos(o+.14)*Ne.fork.len*.56,x[1]+Math.sin(o+.14)*Ne.fork.len*.24];Ge([pt,x,W],Ne.w*.66,ct)}}let He=(ke,Ne,Qe=0)=>{a.beginPath();for(let Be=0;Be<z.length;Be++){let et=z[Be],Ze=M+Math.cos(et.a)*Pe*ke*et.jag,ct=de+Qe+Math.sin(et.a)*_e*Ne*et.jag;Be===0?a.moveTo(Ze,ct):a.lineTo(Ze,ct)}a.closePath()};He(1.07,1.09,2),a.fillStyle=K?"#242b48":"#4a4052",a.strokeStyle=K?"#080a14":"#17121f",a.lineWidth=2.8,a.fill(),a.stroke(),He(.91,.89,1);let Xe=a.createRadialGradient(M,de-4,8,M,de+4,Pe*.96);Xe.addColorStop(0,K?"#1f1d48":"#2f2034"),Xe.addColorStop(.54,K?"#0d1024":"#1a1220"),Xe.addColorStop(1,K?"#05060e":"#0c0912"),a.fillStyle=Xe,a.fill(),a.strokeStyle=K?"rgba(92, 234, 255, 0.72)":"#17121f",a.lineWidth=2.5,a.stroke(),a.save(),He(.91,.89,1),a.clip(),He(.91,.89,7),a.strokeStyle=K?"rgba(120, 232, 255, 0.30)":"rgba(255, 224, 168, 0.28)",a.lineWidth=5,a.stroke(),a.save(),K&&(a.globalCompositeOperation="lighter");for(let ke=0;ke<8;ke++){let Ne=ke/8*Math.PI*2+.25,Qe=M+Math.cos(Ne)*Pe*.26,Be=de+Math.sin(Ne)*_e*.26,et=M+Math.cos(Ne+.1)*Pe*.58,Ze=de+Math.sin(Ne+.1)*_e*.58,ct=M+Math.cos(Ne-.08)*Pe*.9,pt=de+Math.sin(Ne-.08)*_e*.9;a.globalAlpha=se*(.34+.28*ze),a.strokeStyle=ke%2===0?K?"#48e6ff":"#ff9f2e":K?"#b86cff":"#e83858",a.lineWidth=1.9,a.beginPath(),a.moveTo(Qe,Be),a.lineTo(et,Ze),a.lineTo(ct,pt),a.stroke()}a.restore(),a.save(),a.translate(M,de+2),a.scale(1,_e/Pe),a.globalAlpha=se*(.38+.26*ze),a.strokeStyle=K?"#48e6ff":"#ff9f2e",a.lineWidth=2.4,a.setLineDash([28,10,16,8]),a.beginPath(),a.arc(0,0,Pe*.78,0,Math.PI*2),a.stroke(),a.setLineDash([18,12]),a.strokeStyle=K?"#b86cff":"#e83858",a.lineWidth=1.8,a.beginPath(),a.arc(0,0,Pe*.58,0,Math.PI*2),a.stroke(),a.setLineDash([]),a.globalAlpha=se*(.28+.18*ze),a.strokeStyle=K?"#ffd86b":"#ffbe2e",a.lineWidth=1.8;for(let ke of[0,Math.PI/3]){a.beginPath();for(let Ne=0;Ne<3;Ne++){let Qe=ke+Ne/3*Math.PI*2,Be=Math.cos(Qe)*Pe*.72,et=Math.sin(Qe)*Pe*.72;Ne===0?a.moveTo(Be,et):a.lineTo(Be,et)}a.closePath(),a.stroke()}a.restore(),a.restore();for(let ke of w){let Ne=M+Math.cos(ke.a)*Pe*ke.dist,Qe=de+Math.sin(ke.a)*_e*ke.dist,Be=Math.sin(ke.a)<0,et=ke.w*1.08,Ze=ke.h*1.12;a.save(),a.translate(Ne,Qe),a.rotate(ke.tilt),a.fillStyle=K?"#06070f":"#16111c",a.beginPath(),a.moveTo(-et*.52,4),a.lineTo(-et*.34,-Ze*.72),a.lineTo(et*.22,-Ze*.92),a.lineTo(et*.54,3),a.closePath(),a.fill(),a.fillStyle=K?Be?"#2c365c":"#3d4a7a":Be?"#574c62":"#70637d",a.strokeStyle=K?"#0b0e1c":"#17121f",a.lineWidth=2.1,a.beginPath(),a.moveTo(-et*.48,1),a.lineTo(-et*.3,-Ze*.85),a.lineTo(et*.24,-Ze*.98),a.lineTo(et*.48,0),a.lineTo(et*.1,3),a.closePath(),a.fill(),a.stroke(),a.strokeStyle=K?"rgba(120, 232, 255, 0.72)":"rgba(255, 240, 200, 0.60)",a.lineWidth=1.4,a.beginPath(),a.moveTo(-et*.28,-Ze*.78),a.lineTo(et*.22,-Ze*.9),a.stroke(),a.restore()}for(let ke of T){let Ne=M+Math.cos(ke.a)*Pe*ke.d,Qe=de+Math.sin(ke.a)*_e*ke.d,Be=ke.sz;a.save(),a.translate(Ne,Qe),a.rotate(ke.rot),a.fillStyle=K?"#343f6b":"#5e526b",a.strokeStyle=K?"#080a14":"#17121f",a.lineWidth=1.6,a.beginPath(),a.moveTo(-Be,Be*.28),a.lineTo(-Be*.2,-Be*.72),a.lineTo(Be*.88,-Be*.18),a.lineTo(Be*.42,Be*.56),a.closePath(),a.fill(),a.stroke(),a.restore()}a.save(),a.translate(M,de+2),a.font='italic 900 21px "Noto Sans CJK JP Black", ui-sans-serif, system-ui, sans-serif',a.textAlign="center",a.textBaseline="middle",a.shadowColor=K?"rgba(56, 228, 255, 0.95)":"rgba(255, 168, 36, 0.88)",a.shadowBlur=K?18:11,a.lineWidth=4.8,a.strokeStyle="#0d0914",a.strokeText("CONFIRMED",0,0);let Ye=a.createLinearGradient(0,-10,0,10);Ye.addColorStop(0,"#ffffff"),Ye.addColorStop(.55,K?"#b8f6ff":"#fff3b8"),Ye.addColorStop(1,K?"#48d4ff":"#ffb838"),a.fillStyle=Ye,a.fillText("CONFIRMED",0,0),a.shadowBlur=9,a.strokeStyle=K?"#58ecff":"#ffbe2e",a.lineWidth=2.1,a.beginPath(),a.moveTo(-50,14),a.lineTo(50,14),a.stroke(),a.fillStyle="#ffffff";for(let ke of[-54,54])a.beginPath(),a.moveTo(ke,11),a.lineTo(ke+3,14),a.lineTo(ke,17),a.lineTo(ke-3,14),a.closePath(),a.fill();a.restore();let lt=.016,tt=ye*.001;for(let ke of I){let Ne=(tt*ke.spd+ke.phase)%1,Qe=Math.sin(Ne*Math.PI)*.56*se;if(Qe<.03)continue;let Be=M+ke.ox,et=de+ke.oy-Ne*ke.h,Ze=10,ct=[],pt=[];for(let o=0;o<=Ze;o++){let x=o/Ze,W=Be+Math.sin(x*4.4+Ne*5.2+ke.phase)*ke.amp*(.45+x*.65),Fe=et+18-x*38,he=ke.w*Math.sin(x*Math.PI)*(1-Ne*.45)*.5;ct.push([W-he,Fe]),pt.push([W+he,Fe])}a.save(),a.globalAlpha=Qe,a.fillStyle=K?"rgba(136, 218, 255, 0.55)":"rgba(54, 44, 68, 0.46)",a.beginPath(),a.moveTo(ct[0][0],ct[0][1]);for(let o=1;o<ct.length;o++)a.lineTo(ct[o][0],ct[o][1]);for(let o=pt.length-1;o>=0;o--)a.lineTo(pt[o][0],pt[o][1]);a.closePath(),a.fill(),a.restore()}for(let ke of E){ke.y=(ke.y+ke.vy*lt)%1;let Ne=Math.sin(ke.y*Math.PI)*se;if(Ne<.03)continue;let Qe=M+ke.x*(1-ke.y*.25)+Math.sin(tt*4+ke.phase)*ke.sway,Be=de+8-ke.y*102,et=ke.sz*(1-ke.y*.42);a.save(),K&&(a.globalCompositeOperation="lighter"),a.globalAlpha=Ne*.94,a.fillStyle=ke.cyan?"#58ecff":"#ffcf38",a.beginPath(),ke.diamond?(a.moveTo(Qe,Be-et*1.4),a.lineTo(Qe+et,Be),a.lineTo(Qe,Be+et*1.4),a.lineTo(Qe-et,Be),a.closePath()):a.arc(Qe,Be,et,0,Math.PI*2),a.fill(),a.restore()}a.restore()}function m(a,M,N,se,ye,K,de,Pe=!0){if(M.length<3)return;let _e=ze=>{let V=[],Ge=[];for(let He=0;He<M.length;He++){let Xe=He/(M.length-1),Ye=Math.pow(Math.sin(Xe*Math.PI),.72)*(.55+.55*Math.sin(Xe*Math.PI*.75)),lt=N*ze*Ye*.5,tt=M[Math.max(0,He-1)],ke=M[Math.min(M.length-1,He+1)],Ne=ke[0]-tt[0],Qe=ke[1]-tt[1],Be=Math.hypot(Ne,Qe)||1,et=-Qe/Be,Ze=Ne/Be;V.push([M[He][0]+et*lt,M[He][1]+Ze*lt]),Ge.push([M[He][0]-et*lt,M[He][1]-Ze*lt])}a.beginPath(),a.moveTo(V[0][0],V[0][1]);for(let He=1;He<V.length;He++)a.lineTo(V[He][0],V[He][1]);for(let He=Ge.length-1;He>=0;He--)a.lineTo(Ge[He][0],Ge[He][1]);a.closePath()};de?(_e(2.15),a.globalAlpha=K*.24,a.fillStyle=se,a.fill()):Pe&&(_e(1.24),a.globalAlpha=K*.84,a.fillStyle="#181124",a.fill()),_e(1),a.globalAlpha=K*.94,a.fillStyle=se,a.fill(),ye&&(_e(.36),a.globalAlpha=K*.98,a.fillStyle=ye,a.fill())}function L(a,M,N,se,ye,K,de,Pe){if(se<=.02)return;let _e=K*.001,ze=1-ye*.34,V=(172-se*16)*ze,Ge=(84-se*8)*ze,He=[{off:0,col:"#18d4ff",core:"#f0ffff",w:12.8,dir:1,tilt:-.07,span:4,r0:1.24,r1:.74,ink:!0},{off:Math.PI,col:"#e8194a",core:"#ffefa8",w:11.6,dir:1,tilt:.08,span:3.8,r0:1.2,r1:.76,ink:!0},{off:1.45,col:"#8b4dff",core:"#e6d8ff",w:9.4,dir:1,tilt:-.15,span:3.4,r0:1.16,r1:.78,ink:!0},{off:2.3,col:"#48ecff",core:"#ffffff",w:5.8,dir:-1,tilt:.12,span:3,r0:1.12,r1:.76,ink:!1},{off:4.9,col:"#ffcf38",core:"#ffffff",w:4.8,dir:1,tilt:-.1,span:2.7,r0:1.06,r1:.74,ink:!1}];a.save(),de&&(a.globalCompositeOperation="lighter");for(let Xe of He){let lt=Math.cos(Xe.tilt),tt=Math.sin(Xe.tilt),ke=[],Ne=()=>{ke.length>=3&&m(a,ke,Xe.w,Xe.col,Xe.core,se,de,Xe.ink),ke=[]};for(let Qe=0;Qe<=42;Qe++){let Be=Qe/42,et=Xe.r0+(Xe.r1-Xe.r0)*Math.pow(Be,.88),Ze=Xe.off+(Be*Xe.span+_e*(2.6+se*2.1))*Xe.dir,ct=Math.sin(Ze);if(Pe==="front"?ct>=-.04:ct<=.04){let o=Math.cos(Ze)*V*et,x=Math.sin(Ze)*Ge*et,W=M+o*lt-x*tt,Fe=N+o*tt+x*lt;ke.push([W,Fe])}else Ne()}Ne()}a.restore()}function U(a,M,N,se,ye,K){if(se<=.01)return;a.save(),a.translate(M,N),K&&(a.globalCompositeOperation="lighter"),a.globalAlpha=se;let de=(_e,ze,V,Ge,He)=>{a.save(),a.rotate(_e),a.globalAlpha=se*He,a.fillStyle=Ge,a.beginPath(),a.moveTo(0,-ze),a.lineTo(V,0),a.lineTo(0,ze),a.lineTo(-V,0),a.closePath(),a.fill(),a.restore()},Pe=1+.06*Math.sin(ye*.025);de(0,102*Pe,22,"#ffcf38",.86),de(Math.PI/2,118*Pe,18,"#ffcf38",.8),de(.72,78*Pe,13,"#ffe478",.72),de(-.72,78*Pe,13,"#ffe478",.72),de(0,84*Pe,10,"#ffffff",.96),de(Math.PI/2,96*Pe,8,"#ffffff",.94),a.restore()}function Q(a,M,N,se,ye,K,de,Pe){if(se<=.04)return;let _e=K*.001,ze=1-ye*.3,V=N+78;a.save(),de&&(a.globalCompositeOperation="lighter");for(let Ge=0;Ge<3;Ge++){let He=_e*2.7+Ge*(Math.PI*2/3),Xe=Ge===0?"#a855f7":Ge===1?"#18d4ff":"#ff3868",Ye=Ge===2?"#ffeaa8":"#f2ffff",lt=20,tt=[],ke=()=>{tt.length>=3&&m(a,tt,6.6,Xe,Ye,se*.88,de,!1),tt=[]};for(let Ne=0;Ne<=lt;Ne++){let Qe=Ne/lt,Be=He+Qe*2.15,et=(86+Qe*78)*ze,Ze=(24+Qe*18)*ze,ct=V*(1-Qe)+(N+26)*Qe+Math.sin(Be)*Ze*(1-Qe*.35),pt=M+Math.cos(Be)*et,o=Math.sin(Be)>=0&&ct>N+20;(Pe==="front"?o:!o)?tt.push([pt,ct]):ke()}ke()}a.restore()}function be(a,M,N,se,ye,K,de,Pe){if(se<=.04)return;let _e=K*.001,ze=1-ye*.3;a.save(),de&&(a.globalCompositeOperation="lighter");for(let V of b){let Ge=(V.phase+_e*V.spd*(.9+se*.65))%1,He=Math.sin(Ge*Math.PI)*se;if(He<.05)continue;let Xe=1.28-Ge*.4,Ye=158*V.rxMul*Xe*ze,lt=76*V.ryMul*Xe*ze,tt=V.a0+(_e*2.9+Ge*2)*V.dir,ke=Math.cos(V.tilt),Ne=Math.sin(V.tilt),Qe=tt+V.span*.5*V.dir,Be=Math.sin(Qe)>=.08;if(Pe==="front"!==Be)continue;let et=[],Ze=14;for(let o=0;o<=Ze;o++){let x=o/Ze,W=tt+x*V.span*V.dir,Fe=1-x*.14,he=Math.cos(W)*Ye*Fe,ne=Math.sin(W)*lt*Fe;et.push([M+he*ke-ne*Ne,N+he*Ne+ne*ke])}let ct="#18d4ff",pt="#efffff";V.kind===1?(ct=de?"#d8f8ff":"#181124",pt=de?"#ffffff":null):V.kind===2?(ct=de?"#ff3a6e":"#e8194a",pt="#ffefa8"):V.kind===3&&(ct=de?"#ffcf38":"#7b3fe4",pt="#ffffff"),m(a,et,V.w,ct,pt,He*.92,de,!1)}a.restore()}O.addPersistent((a,M,N)=>{let[se,ye]=Oe(),K=$==="charge"?Math.min(1,X/.14)*Math.max(0,1-Math.max(0,X-.34)/.2):0,de=$==="charge"?Math.min(1,Math.max(0,(X-.32)/.2)):$==="blast"?Math.max(0,1-Ce*3.5):0,Pe=$==="charge"?Math.min(1,Math.max(0,(X-.88)/.12)):0;Ie(a,se,ye,K,M,N),$e(a,se,ye,de,M,N),H(a,se,ye,ce,M,N),Q(a,se,ye,de,Pe,M,N,"back"),be(a,se,ye,de,Pe,M,N,"back"),L(a,se,ye,de,Pe,M,N,"back"),U(a,se,ye,Ve,M,N)}),B.addPersistent((a,M,N)=>{let[se,ye]=Oe(),K=$==="charge"?Math.min(1,Math.max(0,(X-.32)/.2)):$==="blast"?Math.max(0,1-Ce*3.5):0,de=$==="charge"?Math.min(1,Math.max(0,(X-.88)/.12)):0;if(Q(a,se,ye,K,de,M,N,"front"),be(a,se,ye,K,de,M,N,"front"),K>.04){let ze=M*.001,V=1-de*.3;a.save(),N&&(a.globalCompositeOperation="lighter");let Ge=6;for(let He=0;He<Ge;He++){let Xe=(ze*3.8+He*.61)%1,Ye=Math.sin(Xe*Math.PI)*K;if(Ye<.08)continue;let lt=He%2===0?-1:1,tt=He%3-1,ke=se+lt*(tt===0?Ue*.51:Ue*.34+He%3*14)*V,Ne=ye+tt*(We*.56)*V,Qe=Math.atan2(Ne-ye,ke-se)+Math.sin(ze*14+He)*.24,Be=(24+26*(1-Xe))*(.75+.5*K),et=ke+Math.cos(Qe)*Be,Ze=Ne+Math.sin(Qe)*Be*.72,ct=(ke+et)*.5+Math.cos(Qe+1.57)*7*lt,pt=(Ne+Ze)*.5+Math.sin(Qe+1.57)*7*lt;m(a,[[et,Ze],[ct,pt],[ke,Ne]],4.4,He%2===0?"#38ecff":"#ffcf38","#ffffff",Ye*.95,N,!1)}a.restore()}L(a,se,ye,K,de,M,N,"front");let Pe=.016,_e=$==="charge"?K:0;for(let ze of rt){if(ze.alpha+=(_e-ze.alpha)*.14,ze.alpha<.02)continue;ze.ang+=ze.vAng*(1+K*1.4)*Pe,ze.rad-=ze.vIn*(.65+K*.85)*Pe,ze.rad<.06&&(ze.rad=.82+Math.random()*.24,ze.ang=Math.random()*Math.PI*2),ze.rot+=ze.rv*Pe;let V=1-de*.34,Ge=se+Math.cos(ze.ang)*(58+ze.rad*102)*V,He=ye+Math.sin(ze.ang)*(32+ze.rad*56)*V+6,Xe=Math.sin(Math.min(1,ze.rad)*Math.PI)*ze.alpha,Ye=ze.sz*(.7+.4*ze.rad);a.save(),a.translate(Ge,He),a.rotate(ze.rot),a.globalAlpha=Xe*.94,a.fillStyle=N?"#3e385c":"#2a2438",a.strokeStyle=N?"#66e4ff":"#17121f",a.lineWidth=1.4,a.beginPath(),a.moveTo(-Ye,Ye*.32),a.lineTo(-Ye*.25,-Ye*.85),a.lineTo(Ye*.9,-Ye*.2),a.lineTo(Ye*.45,Ye*.78),a.closePath(),a.fill(),a.stroke(),a.restore()}for(let ze=je.length-1;ze>=0;ze--){let V=je[ze],Ge=(M-V.t0)/V.dur;if(Ge>=1){je.splice(ze,1);continue}let He=1-Math.pow(1-Ge,2.6),Xe=(1-Math.pow(Ge,1.5))*.95,Ye=V.rx*(.52+He*.95),lt=V.ry*(.52+He*.95);a.save(),a.translate(V.cx,V.cy),a.rotate(V.tilt),N&&(a.globalCompositeOperation="lighter"),a.globalAlpha=Xe,a.strokeStyle="#38e4ff",a.lineWidth=9*(1-Ge*.55),a.beginPath(),a.ellipse(0,0,Ye,lt,0,0,Math.PI*2),a.stroke(),a.strokeStyle="#ffcf38",a.lineWidth=4.6*(1-Ge*.5),a.beginPath(),a.ellipse(0,0,Ye,lt,0,0,Math.PI*2),a.stroke(),a.strokeStyle="#ffffff",a.lineWidth=1.8,a.beginPath(),a.ellipse(0,0,Ye,lt,0,0,Math.PI*2),a.stroke(),a.restore()}for(let ze=at.length-1;ze>=0;ze--){let V=at[ze],Ge=(M-V.t0)/V.dur;if(Ge>=1){at.splice(ze,1);continue}let He=1-Math.pow(1-Ge,3),Xe=V.cx+Math.cos(V.a)*V.dist*He,Ye=V.cy+Math.sin(V.a)*V.dist*.72*He-Math.sin(Ge*Math.PI)*16,lt=1-Math.pow(Ge,2.2),tt=V.sz*(1-Ge*.25);a.save(),a.translate(Xe,Ye),a.rotate(V.rot0+V.rv*Ge),a.globalAlpha=lt,a.fillStyle=V.isBlue?"#6ab8ff":"#322b48",a.strokeStyle=N?"#d8fbff":"#17121f",a.lineWidth=1.6,a.fillRect(-tt/2,-tt/2,tt,tt),a.strokeRect(-tt/2,-tt/2,tt,tt),a.fillStyle=V.isBlue?"#d4f3ff":"#ffcf38",a.fillRect(-tt/2+1,-tt/2+1,tt*.45,tt*.35),a.restore()}});function Te(){e.emit("aura-confirm"),$="blast",Ae=!1,ae=!1,Ce=0,Ve=1,n.classList.remove("charging","imploding"),n.style.transform="",D&&(D.style.width="100%"),pe(we,1400),Ee(null),ue(3);let[a,M]=Oe(),N=i();u.sealDetonate(),_(c,13,380),le(n),B.impactFrame(a,M,{rMax:162,spikes:32,dur:520,colors:[N.hex.pri,N.hex.sec,N.hex.light,"#ffffff"]}),h(a,M),d(a,M),B.sparks(a,M,{n:38,speed:300,dur:640,colors:N.hex.sparks,debris:!0,size:4.8});for(let se=0;se<6;se++){let ye=se/6*Math.PI*2+.35,K=105+Math.random()*35,de=se%2===0;B.bolt(a,M,a+Math.cos(ye)*K,M+Math.sin(ye)*K*.72,{dur:300,width:2.5,midColor:de?"#ffe878":"#78f2ff",outerColor:de?"#e8194a":"#1854ff",outerColorDark:de?"#ff9824":"#38c0ff"})}B.smoke(a,M+72,{n:10,dur:980,r:20,spread:64,rise:44,tint:"cool",delay:110}),f(c,"\u7834\u30A1\u30A1\u30C3!!",{x:a,y:M-98,palette:"impact",size:35,tilt:-9,dur:1100}),n.classList.add("done"),A.textContent="HOLD TO CONFIRM",C.textContent="DOMAIN DETONATED! Scorched crater stamped CONFIRMED. Click to re-arm.",G("Singularity seal confirmed and detonated")}function Z(){$="rest",X=0,Ce=0,ce=0,Ve=0,Ae=!1,ae=!1,ot=0,J=!1,Ee(null),ue(0),n.classList.remove("charging","imploding","done"),n.style.transform="",D&&(D.style.width="0%"),A.textContent="HOLD TO CONFIRM",g.p1=0,g.level=0,g.snap(0),C.textContent="Press and hold to awaken the seal, implode gravity, and detonate."}function Re(a=!1){if($==="done"){Z();return}if($==="blast")return;Ae=!0,$="charge",J=!1,n.classList.add("charging"),g.on=!0,ue(1),pe(we,2800);let[M,N]=Oe();a||(u.sealAwake(),f(c,"\u30B4\u30C3!",{x:M+98,y:N-66,palette:"solar",size:25,tilt:-10,dur:1050})),C.textContent="01 AWAKENING \u2014 Golden arcane seal & flames ignited\u2026 keep holding!"}function te(){Z(),ae=!0,ot=.25}function qe(){if(Ae&&(Ae=!1,ae=!1,n.classList.remove("charging","imploding"),n.style.transform="",Ee(null),$==="charge"&&X<1)){let[a,M]=Oe();B.sparks(a,M,{n:10,speed:120,dur:380,colors:["#a855f7","#38e4ff"],gravity:70,size:2.8}),C.textContent="Released early \u2014 singularity seal draining back to standby."}}n.addEventListener("pointerdown",a=>{a.button===0&&(ae=!1,n.setPointerCapture?.(a.pointerId),Re())}),n.addEventListener("pointerup",qe),n.addEventListener("pointercancel",qe),n.addEventListener("keydown",a=>{(a.key===" "||a.key==="Enter")&&!a.repeat&&(a.preventDefault(),ae=!1,Re())}),n.addEventListener("keyup",a=>{(a.key===" "||a.key==="Enter")&&qe()}),R.querySelectorAll(".seal-chips .chip[data-sl]").forEach(a=>{a.addEventListener("click",()=>{let M=a.dataset.sl;M==="demo"?te():M==="reset"?Z():M==="awake"?(Z(),l.seal.setProgress(.24)):M==="implode"?(Z(),l.seal.setProgress(.76)):M==="detonate"&&(Z(),l.seal.setProgress(.98),Te())})});let De=performance.now();(function a(M){requestAnimationFrame(a);let N=Math.min(.05,(M-De)/1e3);if(De=M,ae&&$==="rest"&&(ot-=N,ot<=0&&Re(!1)),$==="charge")if(Ae){X=Math.min(1,X+N/3.15),g.level=X,g.p1=0,g.on=!0,D&&(D.style.width=(X*100).toFixed(1)+"%");let[se,ye]=Oe();X>=.38&&q<2&&(ue(2),n.classList.add("imploding"),u.sealImplode(),_(c,6,220),Ee("\u30B4\u30B4\u30B4\u30B4!!",{x:se,y:ye-96,palette:"arcane",size:28,tilt:-8,tremble:2.3}),C.textContent="02 GRAVITY IMPLOSION \u2014 Local floor fracturing, debris pulling inward!"),X>=.68&&!J&&(J=!0,f(c,"\u30E1\u30AD\u30E1\u30AD\u30C3!",{x:se-126,y:ye+44,palette:"solar",size:22,tilt:9,dur:720}));let K=X<.38?X*2.2:(X-.3)*5.2;if(n.style.transform=`translate(${(Math.random()-.5)*K}px, ${(Math.random()-.5)*K}px) scale(${1-X*.035})`,M-j>Math.max(130,320-X*180)&&(j=M,X<.38&&u.sealPulse(X)),X>.42&&M-S>Math.max(125,310-X*170)){S=M;let de=Math.random()*Math.PI*2,Pe=108+Math.random()*26;B.bolt(se+Math.cos(de)*Pe,ye+Math.sin(de)*Pe*.58,se+(Math.random()-.5)*90,ye+(Math.random()-.5)*18,{dur:175,width:1.7+X*.9,jag:.27,midColor:"#78f2ff",outerColor:"#5b2ae6",outerColorDark:"#38c0ff"})}X>=1&&Te()}else X=Math.max(0,X-N*1.45),g.level=X,D&&(D.style.width=(X*100).toFixed(1)+"%"),X<=.005&&($="rest",X=0,g.on=!1,ue(0));else $==="blast"?(Ce+=N/.72,ce=Math.min(1,Ce*2),Ve=Math.max(0,1-Math.pow(Ce,1.35)),g.p1=Math.min(1,Ce),g.snap(1),Ce>=1&&($="done",X=0,Ve=0,g.p1=0,g.snap(0))):$==="done"&&(ce=1)})(performance.now()),l.seal={get state(){return $},get progress(){return X},demo:te,hold:Re,release:qe,setProgress(a){ae=!1,$="charge",Ae=!0,X=a,g.level=a,g.snap(1),D&&(D.style.width=(a*100).toFixed(1)+"%"),n.classList.add("charging");let[M,N]=Oe();a>=.38?(ue(2),n.classList.add("imploding"),Ee("\u30B4\u30B4\u30B4\u30B4!!",{x:M,y:N-96,palette:"arcane",size:28,tilt:-8,tremble:2.3})):(ue(1),Ee(null))},detonate:Te,reset:Z}})()}bridge({root:e}){let s=this.getAttribute("label");s&&(e.querySelector(".seal-btn .en").textContent=s,e.querySelector(".seal-btn").setAttribute("aria-label",s))}};bt("aura-hold",no);var sa=`
<div class="stage" id="s-nm">
  <div class="nm-outer">
    <div class="nm">
      <div class="dim"></div>
      <div class="cutin" aria-hidden="true">
        <svg viewBox="0 0 600 90" preserveAspectRatio="none">
          <!-- Radiating high-speed manga speedlines -->
          <g stroke="#ffffff" stroke-opacity="0.32" stroke-width="2">
            <line x1="0" y1="12" x2="600" y2="12"/><line x1="0" y1="24" x2="600" y2="24"/>
            <line x1="0" y1="68" x2="600" y2="68"/><line x1="0" y1="79" x2="600" y2="79"/>
          </g>
          <g stroke="#34d8ff" stroke-opacity="0.55" stroke-width="3">
            <line x1="40" y1="36" x2="580" y2="32"/><line x1="10" y1="56" x2="550" y2="59"/>
          </g>
          <!-- Fierce stylized anime power-eye glint (pure abstract graphic silhouette) -->
          <g transform="translate(260, 45)">
            <path d="M-86 4 Q-22 -24 72 -12 Q24 14 -86 4 Z" fill="#090b18" stroke="#34d8ff" stroke-width="2.5"/>
            <path d="M-46 0 Q-6 -14 42 -6 Q6 10 -46 0 Z" fill="#ffffff"/>
            <circle cx="0" cy="-2" r="9" fill="#ffbe2e"/>
            <circle cx="0" cy="-2" r="4.5" fill="#e8194a"/>
            <circle cx="2" cy="-4" r="2" fill="#ffffff"/>
            <!-- Blazing horizontal eye-glint flare -->
            <path d="M-160 -2 L0 -6 L190 -2 L0 2 Z" fill="#ffffff" opacity="0.92"/>
            <path d="M-4 -36 L0 -2 L4 34 L-4 -2 Z" fill="#34d8ff" opacity="0.88"/>
          </g>
        </svg>
      </div>
      <div class="toast-slot">
        <div class="toast" role="status" aria-live="polite">
          <div class="ico">!</div>
          <div>
            <b>NEW MESSAGE</b>
            <span class="msg"></span>
          </div>
          <button class="x" type="button" aria-label="Dismiss notification">\xD7</button>
        </div>
      </div>
    </div>
    <button class="nm-send" type="button">Send cut-in alert</button>
  </div>
</div>
<p class="line" id="l-nm">Trigger a super cut-in alert, then click \xD7 to bisect it.</p>
`,fo=class extends xt{static key="nm";static markup=sa;setup(e){let{document:s,soloKey:t,state:r,ELEMENTS:p,getElement:i,elStyleIdx:k,sound:u,spawnSfx:f,mountLiveSfx:me,layoutCallbacks:ie,api:l,makeAura:v,makeFx:Y,shake:_,flashHot:pe,rgbRecoil:le,announce:G}=e;(()=>{let R=s.getElementById("s-nm"),we=R.closest(".cell"),c=R.querySelector(".nm"),n=c.querySelector(".dim"),D=c.querySelector(".cutin"),A=c.querySelector(".toast-slot"),C=c.querySelector(".toast"),g=C.querySelector(".msg"),O=C.querySelector(".x"),B=R.querySelector(".nm-send"),$=s.getElementById("l-nm"),X=v(c,{mode:"flameBar",palette:"solar",height:22,speed:1.5,z:6}),Ce=Y(c,{z:9,bleed:0}),ce=["Challenger approaching \u2014 lobby match ready in 5s.","Combo rank S++ achieved! Replay saved to gallery.","Super gauge full \u2014 Overdrive deployment unlocked.","Frame data updated: zero dropped frames on GPU."],Ve=0,Ae=!1,ae=!1,ot=0;function q(){let We=A.offsetLeft,Oe=A.offsetTop,Ee=C.offsetWidth||c.clientWidth-36,ue=C.offsetHeight||68;X.place(We-16,Oe-48,Ee+16*2,ue+48+14,{cx:16+Ee/2,cy:48+ue/2,hw:Ee/2,hh:ue/2,r:14}),X.p1=16+Ee,X.level=1.6}ie.push(q);function j(J){if(ae)return;S=typeof J=="string"?J:null,ae=!0,Ae=!1,X.snap(0),C.classList.remove("up"),C.style.opacity="0",g.textContent=S??e.host.getAttribute("message")??ce[Ve++%ce.length],pe(we,1700),u.cutIn(),$.textContent="SUPER CUT-IN INTERRUPT!";let Le=c.clientWidth,Ue=c.clientHeight;n.animate([{opacity:0},{opacity:.72,offset:.14},{opacity:.65,offset:.74},{opacity:0}],{duration:920,fill:"forwards"}),D.animate([{opacity:1,transform:"rotate(-7deg) translateX(-110%) scaleY(0.45)"},{opacity:1,transform:"rotate(-7deg) translateX(0%) scaleY(1.06)",offset:.15},{opacity:1,transform:"rotate(-7deg) translateX(2%) scaleY(1.0)",offset:.74},{opacity:0,transform:"rotate(-7deg) translateX(110%) scaleY(0.35)"}],{duration:820,easing:"cubic-bezier(0.14, 0.9, 0.25, 1)",fill:"forwards"}),Ce.speedLines(0,Ue*.45,Le,Ue*.45,{n:18,spreadY:56,dur:640,color:"#38e4ff"}),f(c,"\u30AB\u30C3!!",{x:Le*.76,y:Ue*.28,palette:"cyan",size:32,tilt:-14,dur:760}),setTimeout(()=>{q(),C.classList.add("up"),C.animate([{opacity:0,transform:"translateY(-38px) scale(1.08, 0.88)"},{opacity:1,transform:"translateY(4px) scale(0.98, 1.04)",offset:.52},{opacity:1,transform:"translateY(0) scale(1)"}],{duration:280,easing:"cubic-bezier(0.2, 1.5, 0.35, 1)",fill:"forwards"}),_(c,5,220),le(C);let We=i(),Oe=A.offsetLeft+C.offsetWidth/2,Ee=A.offsetTop+C.offsetHeight/2;Ce.ring(Oe,Ee,{r0:26,r1:155,dur:360,color:We.hex.sec,outerColor:We.hex.pri,width:7,aspect:.32}),Ce.bolt(A.offsetLeft+10,A.offsetTop+6,A.offsetLeft+C.offsetWidth-10,A.offsetTop+C.offsetHeight-6,{dur:280,width:2.2,midColor:We.hex.boltMid,outerColor:We.hex.boltOut,outerColorDark:We.hex.boltDark}),Ce.sparks(Oe,Ee,{n:18,speed:230,dur:440,colors:We.hex.sparks}),X.on=!0,Ae=!0,ae=!1,$.textContent="Alert landed with live HDR flame border. Click \xD7 to katana-bisect it.",G(`New message: ${g.textContent}`)},580)}let S=null;function F({holdMs:J=0}={}){if(!Ae||ae)return;e.emit("aura-dismiss"),Ae=!1,ae=!0,X.snap(0),C.classList.remove("up");let Le=i(),Ue=A.offsetLeft,We=A.offsetTop,Oe=C.offsetWidth,Ee=C.offsetHeight;C.getAnimations().forEach(ve=>ve.cancel());let ue=C.cloneNode(!0),st=C.cloneNode(!0);ue.className="toast half",st.className="toast half",ue.style.opacity="1",st.style.opacity="1",ue.style.clipPath="polygon(0 0, 100% 0, 100% 24%, 0 76%)",st.style.clipPath="polygon(0 76%, 100% 24%, 100% 100%, 0 100%)";let rt=s.createElement("div");rt.className="bisect-seam",C.style.opacity="0",A.append(ue,st,rt),u.slash(1.28),_(c,7,260),le(c),Ce.slash(Ue+Oe+16,We+Ee*.14,Ue-16,We+Ee*.86,{dur:340,bend:-10,width:18,color:Le.hex.slash,midColor:Le.hex.slashMid});for(let ve of[.22,.5,.78]){let Ie=Ue+Oe*ve,$e=We+Ee*(.76-ve*.52);Ce.sparks(Ie,$e,{n:10,speed:235,dur:460,colors:Le.hex.sparks,size:3.4})}Ce.glint(Ue+Oe*.52,We+Ee*.49,{r:30,dur:280,color:"#ffffff"}),f(c,"\u4E00\u5200\u4E21\u65AD!!",{x:Ue+Oe*.54,y:We+Ee+38,palette:Le.sfx,size:26,tilt:-11,dur:740});let at=540+J,d=J>0?.18:.2,je=J>0?.78:.22;rt.animate([{opacity:0,transform:"translateY(-50%) rotate(-10.5deg) scaleX(0.08) scaleY(1.8)"},{opacity:1,transform:"translateY(-50%) rotate(-10.5deg) scaleX(1.06) scaleY(1.25)",offset:.14},{opacity:.95,transform:"translateY(-50%) rotate(-10.5deg) scaleX(1.02) scaleY(0.95)",offset:je},{opacity:0,transform:"translateY(-50%) rotate(-10.5deg) scaleX(1.12) scaleY(0.15)"}],{duration:at,easing:"cubic-bezier(0.18, 0.9, 0.3, 1)",fill:"forwards"});let h=ue.animate([{transform:"translate(0, 0) rotate(0deg)",opacity:1},{transform:"translate(-2px, -1px) rotate(0deg)",opacity:1,offset:d},{transform:"translate(-22px, -14px) rotate(-2.4deg)",opacity:J>0?.96:.45,offset:je},{transform:"translate(-34px, -22px) rotate(-4deg)",opacity:0}],{duration:at,easing:"cubic-bezier(0.22, 0.85, 0.35, 1)",fill:"forwards"});st.animate([{transform:"translate(0, 0) rotate(0deg)",opacity:1},{transform:"translate(2px, 1px) rotate(0deg)",opacity:1,offset:d},{transform:"translate(24px, 15px) rotate(2.6deg)",opacity:J>0?.96:.45,offset:je},{transform:"translate(38px, 24px) rotate(4.2deg)",opacity:0}],{duration:at,easing:"cubic-bezier(0.22, 0.85, 0.35, 1)",fill:"forwards"}),h.onfinish=()=>{ue.remove(),st.remove(),rt.remove(),ae=!1,$.textContent='Clean 14\xB0 katana bisect! Press "Send cut-in alert" to fire again.',G("Notification dismissed")}}(function J(Le){if(requestAnimationFrame(J),Ae&&Ce.visible&&Le-ot>1100+Math.random()*700){ot=Le;let Ue=A.offsetLeft,We=A.offsetTop,Oe=C.offsetWidth,Ee=Ue+20+Math.random()*(Oe-60);Ce.bolt(Ee,We,Ee+42,We-6,{dur:170,width:1.5,jag:.25,anchorFlare:!1})}})(performance.now()),B.addEventListener("click",j),O.addEventListener("click",()=>F()),l.nm={get up(){return Ae},arrive:j,dismiss:F}})()}bridge({root:e}){this.hasAttribute("heading")&&(e.querySelector(".toast b").textContent=this.getAttribute("heading"))}get open(){return this.up}};bt("aura-toast",fo);var Ht=`#version 300 es
in vec2 aPos;
out vec2 vUv;
void main() {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}`,ra=`#version 300 es
precision highp float;

in vec2 vUv;
layout(location = 0) out vec4 oScene;
layout(location = 1) out vec4 oGlow;

uniform vec2 uRes;           // CSS pixels of GL canvas
uniform float uTime;         // seconds
uniform float uDark;         // 0.0 = Warm Paper, 1.0 = Midnight Dojo
uniform float uHoverA;       // 0..1 Stage 01 Drag-Over Glyph Activation
uniform float uLockU;        // -1 or 0..1 Stage 02A Purple Laser Lock & File Dissolve
uniform float uImpactU;      // -1 or 0..1 Stage 02B Purple Spell-Cast Blast & Flames
uniform float uVerifyA;      // 0..1 Stage 03 Uploaded & Verified
uniform vec4 uGlyphA;        // glyph 0..3 lit intensities (0..1)
uniform float uGlyph4;       // glyph 4 lit intensity (0..1)
uniform int uBoltCount;      // active lightning + laser segments in uBoltTex
uniform int uFlareCount;     // active electric/laser node flares in uFlareTex
uniform sampler2D uBoltTex;  // 96x2 RGBA32F: y=0 (ax,ay,bx,by), y=1 (wA,wB,inten,layer)
uniform sampler2D uFlareTex; // 16x1 RGBA32F: (x,y,r,inten)
uniform vec3 uBoltCore;
uniform vec3 uBoltOut;
uniform vec3 uBoltGlow;
uniform vec3 uElPri;
uniform vec3 uElSec;
uniform vec3 uElDeep;
uniform vec3 uElHot;
uniform vec3 uElInk;
uniform vec2 uMouse;

// --- Clean 2D Simplex Noise ---
vec3 mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec2 mod289(vec2 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec3 permute(vec3 x) { return mod289(((x * 34.0) + 1.0) * x); }

float snoise(vec2 v) {
  const vec4 C = vec4(0.211324865405187, 0.366025403784439,
                     -0.577350269189626, 0.024390243902439);
  vec2 i  = floor(v + dot(v, C.yy));
  vec2 x0 = v - i + dot(i, C.xx);
  vec2 i1 = (x0.x > x0.y) ? vec2(1.0, 0.0) : vec2(0.0, 1.0);
  vec4 x12 = x0.xyxy + C.xxzz;
  x12.xy -= i1;
  i = mod289(i);
  vec3 p = permute(permute(i.y + vec3(0.0, i1.y, 1.0)) + i.x + vec3(0.0, i1.x, 1.0));
  vec3 m = max(0.5 - vec3(dot(x0, x0), dot(x12.xy, x12.xy), dot(x12.zw, x12.zw)), 0.0);
  m = m * m;
  m = m * m;
  vec3 x = 2.0 * fract(p * C.www) - 1.0;
  vec3 h = abs(x) - 0.5;
  vec3 ox = floor(x + 0.5);
  vec3 a0 = x - ox;
  m *= 1.79284291400159 - 0.85373472095314 * (a0 * a0 + h * h);
  vec3 g;
  g.x  = a0.x  * x0.x  + h.x  * x0.y;
  g.yz = a0.yz * x12.xz + h.yz * x12.yw;
  return 130.0 * dot(m, g);
}

const mat2 M2 = mat2(0.80, 0.60, -0.60, 0.80);

float fbm2(vec2 p) {
  float f = 0.62 * (snoise(p) * 0.5 + 0.5);
  p = M2 * p * 2.03 + vec2(13.1, 7.7);
  f += 0.38 * (snoise(p) * 0.5 + 0.5);
  return f;
}

float fbm3(vec2 p) {
  float f = 0.54 * (snoise(p) * 0.5 + 0.5);
  p = M2 * p * 2.04 + vec2(17.3, 9.2);
  f += 0.30 * (snoise(p) * 0.5 + 0.5);
  p = M2 * p * 2.08 + vec2(5.7, 13.4);
  f += 0.16 * (snoise(p) * 0.5 + 0.5);
  return f;
}

float sdRoundBox(vec2 p, vec2 b, float r) {
  vec2 q = abs(p) - b + r;
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

float sdSegment(vec2 p, vec2 a, vec2 b) {
  vec2 pa = p - a, ba = b - a;
  float h = clamp(dot(pa, ba) / max(dot(ba, ba), 0.0001), 0.0, 1.0);
  return length(pa - ba * h);
}

vec2 rot2(vec2 p, float a) {
  float c = cos(a), s = sin(a);
  return vec2(c * p.x - s * p.y, s * p.x + c * p.y);
}

float hash11(float p) {
  p = fract(p * 0.1031);
  p *= p + 33.33;
  p *= p + p;
  return fract(p);
}

vec2 hash22(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.xx + p3.yz) * p3.zy);
}

// Delaunay / Voronoi crystal facet generator returning vec3(f1, edgeDist, cellHash)
// Inspired by CJT-Jackton/URP-Anime-Crystal-Shader
vec3 voronoiCrystal(vec2 x) {
  vec2 n = floor(x);
  vec2 f = fract(x);
  vec2 mg = vec2(0.0), mr = vec2(0.0);
  float md = 8.0;
  float cid = 0.0;
  for (int j = -1; j <= 1; j++) {
    for (int i = -1; i <= 1; i++) {
      vec2 g = vec2(float(i), float(j));
      vec2 o = hash22(n + g);
      vec2 r = g + o - f;
      float d = dot(r, r);
      if (d < md) {
        md = d;
        mr = r;
        mg = g;
        cid = fract(o.x * 13.7 + o.y * 29.3);
      }
    }
  }
  float edge = 8.0;
  for (int j = -1; j <= 1; j++) {
    for (int i = -1; i <= 1; i++) {
      vec2 g = mg + vec2(float(i), float(j));
      vec2 o = hash22(n + g);
      vec2 r = g + o - f;
      if (dot(mr - r, mr - r) > 0.0001) {
        edge = min(edge, dot(0.5 * (mr + r), normalize(r - mr)));
      }
    }
  }
  return vec3(sqrt(md), edge, cid);
}

// Signed distance to a 6-vertex convex polygon (CCW or CW auto-handled via edge normals)
float sdCrystalPoly(vec2 p, vec2 v0, vec2 v1, vec2 v2, vec2 v3, vec2 v4, vec2 v5) {
  vec2 pts[6];
  pts[0] = v0; pts[1] = v1; pts[2] = v2; pts[3] = v3; pts[4] = v4; pts[5] = v5;
  float d = dot(p - pts[0], p - pts[0]);
  float s = 1.0;
  for (int i = 0; i < 6; i++) {
    vec2 a = pts[i];
    vec2 b = pts[(i + 1) % 6];
    vec2 e = b - a;
    vec2 w = p - a;
    vec2 q = w - e * clamp(dot(w, e) / max(dot(e, e), 1e-5), 0.0, 1.0);
    d = min(d, dot(q, q));
    bvec3 cond = bvec3(p.y >= a.y, p.y < b.y, e.x * w.y > e.y * w.x);
    if (all(cond) || all(not(cond))) s *= -1.0;
  }
  return s * sqrt(d);
}

float smin(float a, float b, float k) {
  float h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0);
  return mix(b, a, h) - k * h * (1.0 - h);
}

// 5 exact pentagon glyph vertex coordinates around the dropbox (centered CSS px, Y-down!)
vec2 pentVertex(int k) {
  if (k == 0) return vec2(   0.0, -144.0);
  if (k == 1) return vec2( 166.0,  -46.0);
  if (k == 2) return vec2( 104.0,  122.0);
  if (k == 3) return vec2(-104.0,  122.0);
  return vec2(-166.0, -46.0);
}

float glyphVal(int k) {
  if (k == 0) return uGlyphA.x;
  if (k == 1) return uGlyphA.y;
  if (k == 2) return uGlyphA.z;
  if (k == 3) return uGlyphA.w;
  return uGlyph4;
}

// Sculpted pointed translucent lotus spellfire petal ring SDF (Concept 1 \xB7 Arcane Alchemy Transmutation!)
// Returns vec3(dPetal, contourRim, centerVein)
vec3 lotusPetalLayer(vec2 q, float nPetals, float rMax, float rMin, float swirlAmt, float twist) {
  float rad = length(q);
  float ang = atan(q.y, q.x) + twist + swirlAmt * pow(min(1.2, rad / max(1.0, rMax)), 1.35);
  float sector = 6.2831853 / nPetals;
  float a = mod(ang + sector * 0.5, sector) - sector * 0.5;
  float uA = abs(a) / (sector * 0.5); // 0 along petal ridge, 1 at crease between petals
  // Elegant pointed ogive lotus petal silhouette (crisp tip at uA=0, tucked valley at uA=1)
  float ogive = pow(max(0.0, 1.0 - pow(uA, 1.15)), 0.62);
  float belly = sin(clamp((rad - rMin * 0.6) / max(1.0, rMax - rMin * 0.6), 0.0, 1.0) * 3.14159);
  float petalR = mix(rMin, rMax, ogive) + belly * 7.5 * (1.0 - uA);
  float d = rad - petalR;
  float rim = smoothstep(2.6, 0.35, abs(d)) * smoothstep(rMin * 0.55, rMin * 0.95, rad);
  float vein = exp(-pow(uA * 8.0, 2.0)) * smoothstep(rMax, rMin * 0.65, rad) * smoothstep(rMin * 0.5, rMin * 0.9, rad);
  return vec3(d, rim, vein);
}

// Smooth crisp 4-point anime star sparkle SDF (zero bounding-box clipping!)
float starSparkle(vec2 q, float r) {
  float dist = length(q);
  if (dist > r * 3.6) return 0.0;
  float fade = 1.0 - smoothstep(r * 0.85, r * 3.4, dist);
  float h = exp(-abs(q.y) / (r * 0.12 + 0.35)) * exp(-abs(q.x) / (r * 0.92));
  float v = exp(-abs(q.x) / (r * 0.12 + 0.35)) * exp(-abs(q.y) / (r * 0.92));
  float c = exp(-(dist * dist) / (r * r * 0.18));
  return clamp((h + v) * 0.92 + c * 1.15, 0.0, 1.6) * fade;
}

// =========================================================================
// TRUE ANALYTICAL 3D RAYTRACED 18-FACET PRISMATIC ANIME CRYSTAL
// Exact convex hexagonal brilliant-cut double-bipyramid polyhedron:
//  - 6 upper crown spire planes + 6 staggered diamond waist planes + 6 lower pavilion planes
//  - Real Snell internal refraction tracing back-wall facets + refracted inner star core
//  - True Beer-Lambert jewel depth absorption + fiery RGB rainbow diamond dispersion
//  - Exact 3D facet bevel ridge detection + razor hand-inked outer anime silhouette
//  - 4 depth-sorted orbiting mini 3D crystal shards!
// =========================================================================
void crystalPlane(int i, out vec3 n, out float d) {
  if (i < 6) {
    float a = float(i) * 1.04719755;
    n = vec3(cos(a) * 0.892, 0.452, sin(a) * 0.892);
    d = 0.56;
  } else if (i < 12) {
    float a = float(i - 6) * 1.04719755 + 0.52359878;
    n = vec3(cos(a) * 0.9968, 0.080, sin(a) * 0.9968);
    d = 0.525;
  } else {
    float a = float(i - 12) * 1.04719755;
    n = vec3(cos(a) * 0.864, -0.503, sin(a) * 0.864);
    d = 0.54;
  }
}

void traceCrystal18(
  vec3 ro, vec3 rd,
  out float tNear, out float tFar,
  out vec3 nNear, out vec3 nFar,
  out int idNear, out int idFar
) {
  tNear = -1e5;
  tFar = 1e5;
  nNear = vec3(0.0, 0.0, 1.0);
  nFar = vec3(0.0, 0.0, -1.0);
  idNear = 0;
  idFar = 0;
  for (int i = 0; i < 18; i++) {
    vec3 pn;
    float pd;
    crystalPlane(i, pn, pd);
    float denom = dot(rd, pn);
    float dist = dot(ro, pn) - pd;
    if (abs(denom) < 1e-6) {
      if (dist > 0.0) { tNear = 1e5; tFar = -1e5; return; }
    } else {
      float th = -dist / denom;
      if (denom < 0.0) {
        if (th > tNear) { tNear = th; nNear = pn; idNear = i; }
      } else {
        if (th < tFar) { tFar = th; nFar = pn; idFar = i; }
      }
    }
  }
}

float crystalEdgeDist(vec3 p3, int skipId) {
  float maxSd = -1e5;
  for (int i = 0; i < 18; i++) {
    if (i == skipId) continue;
    vec3 pn;
    float pd;
    crystalPlane(i, pn, pd);
    maxSd = max(maxSd, dot(p3, pn) - pd);
  }
  return max(0.0, -maxSd);
}

mat3 crystalRot(float yaw, float pitch, float roll) {
  float cy = cos(yaw), sy = sin(yaw);
  float cp = cos(pitch), sp = sin(pitch);
  float cr = cos(roll), sr = sin(roll);
  mat3 my = mat3(cy, 0.0, sy, 0.0, 1.0, 0.0, -sy, 0.0, cy);
  mat3 mx = mat3(1.0, 0.0, 0.0, 0.0, cp, -sp, 0.0, sp, cp);
  mat3 mz = mat3(cr, -sr, 0.0, sr, cr, 0.0, 0.0, 0.0, 1.0);
  return mz * mx * my;
}

void drawMiniShard(vec2 q, vec2 pos, float sz, float rotA, float alpha, inout vec4 sc, inout vec3 glw) {
  vec2 d = rot2(q - pos, rotA);
  // Crisp faceted kite-diamond crystal shard SDF
  vec2 s = vec2(abs(d.x) / (sz * 0.56), (d.y < 0.0 ? -d.y / (sz * 1.15) : d.y / (sz * 0.85)));
  float dist = (s.x + s.y - 1.0) * sz * 0.48;
  float mask = (1.0 - smoothstep(-0.015, 0.015, dist)) * alpha;
  if (mask <= 0.005) return;
  float leftFacet = smoothstep(-0.01, 0.01, d.x);
  float topFacet = 1.0 - smoothstep(-0.01, 0.01, d.y);
  vec3 col = mix(uElDeep * 0.72, uElPri * 1.12, leftFacet);
  col = mix(col, mix(uElSec, uElHot, 0.65), topFacet * (0.45 + 0.55 * (1.0 - leftFacet)));
  float ridge = 1.0 - smoothstep(0.005, 0.025, abs(d.x));
  col = mix(col, vec3(1.0), ridge * 0.65);
  float rim = 1.0 - smoothstep(0.012, 0.036, abs(dist));
  col = mix(col, mix(uElInk * 0.35, vec3(0.05, 0.02, 0.10), uDark), rim * 0.90);
  sc.rgb = mix(sc.a > 0.001 ? sc.rgb : col, col, mask);
  sc.a = max(sc.a, mask);
  glw += mix(uElSec, uElHot, 0.5) * (mask * (0.35 + 0.65 * topFacet) * mix(0.28, 0.85, uDark));
}

void renderPrismaticCrystal3D(vec2 qPx, float scalePx, float alpha, float t, float darkBackdrop, inout vec4 sc, inout vec3 glw) {
  if (alpha <= 0.01 || scalePx < 4.0) return;
  vec2 q = qPx / scalePx;
  float qLen = length(q);
  if (qLen > 2.35) return;

  // 1. Deep velvet jewel-box contrast pool behind crystal so shadow facets & rainbow fire POP
  if (darkBackdrop > 0.01 && uDark > 0.5) {
    float vig = exp(-dot(q * vec2(0.95, 0.72), q * vec2(0.95, 0.72)) * 1.15) * alpha * darkBackdrop;
    sc.rgb = mix(sc.rgb, uElInk * 0.14, vig * 0.86);
    sc.a = max(sc.a, vig * 0.65);
    glw *= (1.0 - vig * 0.92);
  }

  // 2. Orbiting mini 3D crystal shards \u2014 REAR PASS (behind main crystal)
  for (int k = 0; k < 4; k++) {
    float fk = float(k);
    float oa = fk * 1.5708 + 0.45 + t * (0.85 + 0.14 * fk);
    float zOrb = sin(oa);
    if (zOrb < 0.0) {
      vec2 sp = vec2(cos(oa) * (0.94 + 0.16 * mod(fk, 2.0)), sin(oa) * 0.28 + (fk - 1.5) * 0.30);
      drawMiniShard(q, sp, 0.15 + 0.04 * mod(fk, 2.0), sin(t * 2.2 + fk) * 0.35, alpha * 0.90, sc, glw);
    }
  }

  // 3. Exact 18-Plane Analytical Raytracing of Hero Brilliant-Cut Anime Crystal!
  if (qLen < 1.62) {
    float yaw   = t * 0.58 + uMouse.x * 0.85 + 0.36;
    float pitch = 0.15 + uMouse.y * 0.42 + sin(t * 1.4) * 0.05;
    float roll  = -0.05 + cos(t * 1.1) * 0.04;
    mat3 R = crystalRot(yaw, pitch, roll);

    // Camera ray (CSS Y-down -> 3D +Y up so tall crown spire points UP!)
    vec3 roW = vec3(q.x * 0.96, -q.y * 0.96, 3.65);
    vec3 rdW = normalize(vec3(q.x * 0.20, -q.y * 0.20, -1.0));
    vec3 ro = R * roW;
    vec3 rd = R * rdW;

    float tNear, tFar;
    vec3 nNear, nFar;
    int idNear, idFar;
    traceCrystal18(ro, rd, tNear, tFar, nNear, nFar, idNear, idFar);

    if (tNear < tFar && tFar > 0.0) {
      vec3 P = ro + rd * tNear;
      vec3 N = nNear;
      float thickness = max(0.0, tFar - tNear);

      // Exact 3D front bevel ridge edge distance
      float fEdge = crystalEdgeDist(P, idNear);
      float ridgeLine = 1.0 - smoothstep(0.006, 0.026, fEdge);

      // Real Snell Internal Refraction -> exact 3D back-wall exit facet & refracted internal ridges!
      vec3 rdIn = refract(rd, N, 1.0 / 1.62);
      if (length(rdIn) < 0.01) rdIn = rd;
      float tIn0, tExit;
      vec3 nIn0, nBack;
      int idIn0, idBack;
      traceCrystal18(P + rdIn * 0.004, rdIn, tIn0, tExit, nIn0, nBack, idIn0, idBack);
      vec3 Pback = P + rdIn * max(0.01, tExit);
      float bEdge = crystalEdgeDist(Pback, idBack);
      float backRidge = (1.0 - smoothstep(0.007, 0.032, bEdge)) * 0.58;

      // Internal Delaunay crystalline micro-facets refracted across back facets!
      vec2 vorUv1 = Pback.xy * 3.1 + Pback.zy * 2.0 + uMouse * 0.35 + vec2(t * 0.06, -t * 0.05);
      vec2 vorUv2 = rot2(Pback.xy * 4.6 - Pback.xz * 2.5, 0.55) + vec2(-t * 0.04, t * 0.06);
      vec3 vor1 = voronoiCrystal(vorUv1);
      vec3 vor2 = voronoiCrystal(vorUv2);
      float facetStep = floor(vor1.z * 5.0) / 4.0;
      float subStep   = floor(vor2.z * 4.0) / 3.0;
      float causticNet = (1.0 - smoothstep(0.015, 0.080, vor1.y)) * 0.45
                       + (1.0 - smoothstep(0.012, 0.068, vor2.y)) * 0.30;

      // Per-facet distinct jewel identity so adjacent flat planes SNAP with dramatic anime contrast!
      float fIdRand = hash11(float(idNear) * 17.3 + 2.1);
      float bIdRand = hash11(float(idBack) * 23.7 + 4.3);

      // World key & rim lights transformed into crystal local space (tracking uMouse live!)
      vec3 L1 = R * normalize(vec3(-0.56 + uMouse.x * 0.32, 0.72 - uMouse.y * 0.25, 0.56));
      vec3 L2 = R * normalize(vec3( 0.72, -0.45, 0.38));
      float ndl = dot(N, L1) * 0.5 + 0.5;
      float ndl2 = dot(N, L2) * 0.5 + 0.5;
      float celBand = smoothstep(0.38, 0.43, ndl) * 0.46 + smoothstep(0.70, 0.75, ndl) * 0.54;
      float backLit = clamp(dot(-nBack, L1) * 0.5 + 0.5, 0.0, 1.0);
      float fres = pow(1.0 - clamp(dot(-rd, N), 0.0, 1.0), 2.35);
      float absorb = exp(-max(0.0, tExit) * 0.78);

      // RICH DEEP-JEWEL HIGH-CONTRAST ANIME PALETTE (deep saturated amethyst/sapphire/ruby facets vs diamond fire!)
      vec3 abyssal   = mix(uElInk * 0.16, uElDeep * 0.34, 0.52);
      vec3 richGem   = mix(uElDeep * 0.96, uElPri * 1.18, 0.35 + 0.65 * fIdRand);
      vec3 vividGem  = mix(uElPri * 1.12, uElSec * 1.05, 0.30 + 0.70 * bIdRand);
      vec3 gem = mix(abyssal, richGem, clamp(celBand * 0.58 + facetStep * 0.28 + backLit * 0.16 * absorb, 0.0, 1.0));
      gem = mix(gem, vividGem, smoothstep(0.54, 0.88, celBand * 0.52 + subStep * 0.34 + bIdRand * 0.28) * 0.68);
      // Translucent jewel sparkle toward upper spire & lower point
      gem += uElPri * (smoothstep(0.58, 1.24, abs(P.y)) * 0.36 * absorb);

      // Fiery Saturated Prismatic RGB Spectral Dispersion (iconic rainbow cyan/emerald/magenta/gold fire!)
      float dispPhase = dot(rdIn, nBack) * 7.2 + Pback.x * 5.6 - Pback.y * 4.8 + vor1.z * 4.2 + uMouse.x * 1.6;
      vec3 rainbow = vec3(
        0.50 + 0.50 * sin(dispPhase),
        0.50 + 0.50 * sin(dispPhase + 2.094),
        0.50 + 0.50 * sin(dispPhase + 4.188)
      );
      rainbow = pow(clamp(rainbow, 0.0, 1.0), vec3(1.85)) * 1.55;
      float dispZone = clamp(
        smoothstep(-0.18, 0.62, -P.y * 0.82 + P.x * 0.50 + fres * 0.70) * (0.45 + 0.55 * fres),
        0.0, 1.0
      );
      gem = mix(gem, rainbow, clamp(dispZone * mix(0.48, 0.78, uDark), 0.0, 0.82));

      // Tight, Piercing 3D Refracted Inner Star Heart (pinpoint diamond heart \u2014 preserves vivid jewel facet colors!)
      vec3 toHeart = vec3(0.0, 0.05, 0.0) - P;
      float hProj = dot(toHeart, rdIn);
      float heartD = length(toHeart - rdIn * hProj);
      float coreTight = exp(-heartD * heartD * 96.0);
      float coreMid   = exp(-heartD * heartD * 24.0);
      gem += mix(uElPri, uElSec, 0.62) * (coreMid * 0.55) + vec3(1.0, 0.98, 1.0) * (coreTight * mix(0.90, 1.45, uDark));

      // Razor Diamond Mirror Specular ONLY on tightly angled facing planes + subtle rim catchlight
      float spec1 = pow(max(0.0, dot(reflect(rd, N), L1)), 54.0);
      float spec2 = pow(max(0.0, dot(reflect(rd, N), L2)), 24.0);
      gem += vec3(1.0, 0.99, 1.0) * (spec1 * 1.15) + mix(uElSec, vec3(1.0), 0.35) * (spec2 * 0.42);

      // Crisp 3D Front Facet Ridges + Refracted Back-Wall Wireframe + Subtle Caustic Net!
      vec3 ridgeCol = mix(uElHot, vec3(1.0), 0.72);
      gem = mix(gem, ridgeCol, clamp(ridgeLine * 0.78 + backRidge * 0.42 + causticNet * 0.20, 0.0, 0.86));

      // Crisp Inner White Rim Highlight on lit silhouette edge + Bold Dark-Ink Anime Silhouette!
      float innerRim = (1.0 - smoothstep(0.06, 0.18, thickness)) * smoothstep(0.36, 0.80, ndl + ndl2 * 0.35);
      gem = mix(gem, vec3(1.0), innerRim * 0.70);
      float outerEdge = 1.0 - smoothstep(0.0, 0.12, thickness);
      vec3 inkCol = mix(uElInk * 0.32, vec3(0.03, 0.01, 0.08), uDark);
      gem = mix(gem, inkCol, outerEdge * 0.96);

      sc.rgb = mix(sc.a > 0.001 ? sc.rgb : gem, gem, alpha);
      sc.a = max(sc.a, alpha);
      // Completely clear background bloom under the crystal + emit selective HDR sparkle ONLY on heart, speculars & rainbow!
      glw *= (1.0 - alpha * 0.98);
      glw += (mix(uElPri, uElSec, 0.55) * (coreMid * 0.36 + ridgeLine * 0.18 + fres * 0.22)
           + rainbow * (dispZone * 0.34)
           + uElHot * (coreTight * 0.92 + spec1 * 0.72)) * alpha * mix(0.24, 0.65, uDark);
    } else {
      // Bold Hand-Inked Outer Anime Silhouette Contour + Subtle Elemental Rim Aura right outside the crystal!
      float missGap = tNear - tFar;
      float inkMask = (1.0 - smoothstep(0.0, 0.105, missGap)) * alpha;
      float auraRim = (1.0 - smoothstep(0.02, 0.34, missGap)) * alpha;
      if (auraRim > 0.005) {
        vec3 rimC = mix(uElPri, uElSec, 0.55);
        sc.rgb += rimC * (auraRim * mix(0.16, 0.36, uDark));
        sc.a = max(sc.a, auraRim * mix(0.18, 0.40, uDark));
        glw += rimC * (auraRim * mix(0.22, 0.65, uDark));
      }
      if (inkMask > 0.005) {
        vec3 inkCol = mix(uElInk * 0.38, vec3(0.04, 0.015, 0.09), uDark);
        sc.rgb = mix(sc.a > 0.001 ? sc.rgb : inkCol, inkCol, inkMask * 0.95);
        sc.a = max(sc.a, inkMask * 0.96);
      }
    }
  }

  // 4. Orbiting mini 3D crystal shards \u2014 FRONT PASS (in front of main crystal!)
  for (int k = 0; k < 4; k++) {
    float fk = float(k);
    float oa = fk * 1.5708 + 0.45 + t * (0.85 + 0.14 * fk);
    float zOrb = sin(oa);
    if (zOrb >= 0.0) {
      vec2 sp = vec2(cos(oa) * (0.94 + 0.16 * mod(fk, 2.0)), sin(oa) * 0.28 + (fk - 1.5) * 0.30);
      drawMiniShard(q, sp, 0.16 + 0.04 * mod(fk, 2.0), sin(t * 2.2 + fk) * 0.35, alpha * 0.96, sc, glw);
    }
  }

  // 5. Crisp 4-Point Gem Sparkles on Crown Shoulder & Lower Pavilion Facet!
  float twA = 0.72 + 0.28 * sin(t * 7.8);
  float twB = 0.65 + 0.35 * cos(t * 6.5 + 1.4);
  float glA = starSparkle(qPx - vec2(-0.34, -0.64) * scalePx, scalePx * 0.18 * twA) * alpha;
  float glB = starSparkle(qPx - vec2( 0.34,  0.46) * scalePx, scalePx * 0.14 * twB) * alpha;
  float glTot = clamp(glA + glB, 0.0, 1.0);
  if (glTot > 0.01) {
    vec3 gCol = uDark > 0.5 ? (vec3(1.0) * 1.9) : vec3(1.0);
    sc.rgb = mix(sc.rgb, gCol, glTot);
    sc.a = max(sc.a, glTot);
    glw += mix(uElSec, uElHot, 0.6) * (glTot * mix(0.35, 0.92, uDark));
  }
}

// Evaluate GPU HDR SDF Lightning (layer 0, 1: turbulent electric plasma) OR Laser Beams (layer 2: razor-straight!)
vec3 evalEnergySegments(vec2 p, float layerFilter, float tStep, bool includeFlares) {
  if (uBoltCount <= 0 && (!includeFlares || uFlareCount <= 0)) return vec3(0.0);
  vec2 warp = vec2(
    snoise(p * 0.068 + vec2(tStep * 3.7, tStep * 1.9)),
    snoise(p * 0.068 + vec2(-tStep * 2.9 + 19.3, tStep * 4.1))
  );
  vec2 pw = p + warp * 1.45;

  float coreAcc = 0.0;
  float sheathAcc = 0.0;
  float auraAcc = 0.0;

  for (int i = 0; i < 96; i++) {
    if (i >= uBoltCount) break;
    vec4 ab = texelFetch(uBoltTex, ivec2(i, 0), 0);
    vec4 pr = texelFetch(uBoltTex, ivec2(i, 1), 0);
    if (layerFilter >= 0.0 && abs(pr.w - layerFilter) > 0.25) continue;

    vec2 a = ab.xy;
    vec2 b = ab.zw;
    vec2 lo = min(a, b) - 96.0;
    vec2 hi = max(a, b) + 96.0;
    if (p.x < lo.x || p.x > hi.x || p.y < lo.y || p.y > hi.y) continue;

    bool isLaser = (pr.w > 1.5);
    vec2 ba = b - a;
    float ba2 = max(dot(ba, ba), 0.001);
    float hu = clamp(dot(p - a, ba) / ba2, 0.0, 1.0);
    float du = length((p - a) - ba * hu);

    float w = mix(pr.x, pr.y, hu);
    float df = du;
    if (!isLaser) {
      float hw0 = clamp(dot(pw - a, ba) / ba2, 0.0, 1.0);
      float dw = length((pw - a) - ba * hw0);
      float tipPin = smoothstep(0.0, 1.3, w);
      df = mix(du, dw, tipPin * 0.68);
    }
    float inten = pr.z;

    float hw = max(0.20, w * 0.5);
    float cVal = smoothstep(hw * 0.98 + 0.42, hw * 0.14, df) * inten * smoothstep(0.04, 0.55, w + 0.12);
    float sRad = hw * (isLaser ? 1.35 : 1.12) + mix(isLaser ? 2.4 : 2.05, isLaser ? 3.2 : 2.55, uDark);
    float sVal = smoothstep(sRad + 1.15, hw * 0.55, df) * inten;
    float radFade = smoothstep(88.0, 16.0, df);
    float aVal = (1.0 / (1.0 + pow(df / (hw * 1.35 + (isLaser ? 4.4 : 3.2)), 1.8))) * radFade * inten * smoothstep(0.04, 1.0, w + 0.35);

    coreAcc += cVal * (isLaser ? 1.25 : 1.0);
    sheathAcc = max(sheathAcc, sVal) + sVal * (isLaser ? 0.20 : 0.14);
    auraAcc += aVal * (isLaser ? 0.62 : 0.48);
  }

  if (includeFlares) {
    for (int j = 0; j < 16; j++) {
      if (j >= uFlareCount) break;
      vec4 fl = texelFetch(uFlareTex, ivec2(j, 0), 0);
      if (fl.w <= 0.01) continue;
      vec2 q = p - fl.xy;
      float r = max(2.0, fl.z);
      float dist = length(q);
      if (dist > r * 4.5) continue;
      float fFade = smoothstep(r * 4.2, r * 1.15, dist);
      float starH = exp(-abs(q.y) / (r * 0.085 + 0.35)) * exp(-abs(q.x) / (r * 0.88));
      float starV = exp(-abs(q.x) / (r * 0.085 + 0.35)) * exp(-abs(q.y) / (r * 0.88));
      float orb = exp(-(dist * dist) / (r * r * 0.25));
      coreAcc += (orb * 1.15 + (starH + starV) * 0.56) * fFade * fl.w;
      sheathAcc += (orb * 0.95 + (starH + starV) * 0.88) * fFade * fl.w;
      auraAcc += exp(-dist / (r * 0.72)) * fFade * fl.w * 0.74;
    }
  }

  return vec3(coreAcc, sheathAcc, auraAcc);
}

void addEnergyToOut(vec3 lf, vec3 coreCol, vec3 outCol, vec3 glowCol, float alphaMask, inout vec4 sc, inout vec3 glw) {
  if (alphaMask <= 0.005) return;
  float cE = lf.x * alphaMask;
  float sE = lf.y * alphaMask;
  float aE = lf.z * alphaMask;
  if (cE + sE + aE < 0.004) return;

  if (uDark > 0.5) {
    vec3 hdr = coreCol * (cE * 4.1) + outCol * (sE * 2.15) + glowCol * (aE * 0.98);
    float cov = clamp(max(cE * 1.35, sE * 0.96) + aE * 0.28, 0.0, 1.0);
    sc.rgb = mix(sc.rgb, hdr, clamp(cov, 0.0, 1.0)) + hdr * 0.42 * alphaMask;
    sc.a = max(sc.a, cov);
    glw += coreCol * (cE * 1.9) + outCol * (sE * 1.4) + glowCol * (aE * 0.96);
  } else {
    float outCov = clamp(sE * 1.14, 0.0, 1.0);
    float coreCov = clamp(cE * 1.32, 0.0, 1.0);
    float auraCov = clamp(aE * 0.38, 0.0, 0.56);
    sc.rgb = mix(sc.rgb, glowCol * 1.12, auraCov * (1.0 - outCov));
    sc.a = max(sc.a, auraCov * 0.68);
    sc.rgb = mix(sc.rgb, outCol * 1.16, outCov);
    sc.a = max(sc.a, outCov);
    sc.rgb = mix(sc.rgb, vec3(1.48), coreCov);
    sc.a = max(sc.a, coreCov);
    glw += outCol * (sE * 0.88 + aE * 0.52) + coreCol * (cE * 0.40);
  }
}

void main() {
  vec2 p = (vUv - 0.5) * uRes;
  p.y = -p.y;

  vec2 edgeD = (uRes * 0.5 - abs(p)) / 38.0;
  float edgeMask = smoothstep(0.0, 1.0, min(edgeD.x, edgeD.y));

  vec4 sc = vec4(0.0);
  vec3 glw = vec3(0.0);
  float t = uTime;
  float tStep = floor(t * 14.0);

  // =========================================================================
  // PENTAGON GLYPH HDR AURA HALOS (Active whenever ANY of the 5 glyphs are lit!)
  // =========================================================================
  float maxGlyph = max(max(uGlyphA.x, uGlyphA.y), max(max(uGlyphA.z, uGlyphA.w), uGlyph4));
  if (maxGlyph > 0.01) {
    for (int k = 0; k < 5; k++) {
      float gv = glyphVal(k);
      if (gv <= 0.01) continue;
      vec2 vp = p - pentVertex(k);
      float d = length(vp);
      if (d > 82.0) continue;
      // Glowing outer arcane aura + crisp HDR magic ring behind each glyph medallion!
      float hFade = smoothstep(78.0, 22.0, d);
      float halo = exp(-d / 22.0) * hFade * gv;
      float ring = smoothstep(2.4, 0.4, abs(d - 23.0)) * gv;
      float inner = exp(-(d * d) / 280.0) * gv;
      vec3 gCol = mix(uElPri, mix(uElPri, uElSec, 0.50), uDark);
      vec3 cCol = uElHot;
      if (uDark > 0.5) {
        sc.rgb += gCol * (halo * 0.65 + ring * 2.2) + cCol * (ring * 1.4 + inner * 0.75);
        sc.a = max(sc.a, clamp(ring * 0.95 + halo * 0.52, 0.0, 1.0));
        glw += gCol * (halo * 1.15 + ring * 2.1 + inner * 0.95);
      } else {
        sc.rgb = mix(sc.a > 0.001 ? sc.rgb : gCol * 1.08, gCol * 1.08, clamp(halo * 0.42 + ring * 0.92, 0.0, 0.95));
        sc.a = max(sc.a, clamp(halo * 0.42 + ring * 0.92, 0.0, 0.95));
        glw += gCol * (halo * 0.55 + ring * 0.95);
      }
    }
  }

  // =========================================================================
  // STAGE 01 & 02A \xB7 INK FLAME / SPELL CHARGE FLAMES + PENTAGON LASER LOCK & DISSOLVE!
  // =========================================================================
  float chargeA = max(uHoverA, uLockU >= 0.0 ? 1.0 : 0.0);
  if (chargeA > 0.01) {
    float tiltRad = uLockU >= 0.0 ? 0.0 : 0.087; // slight -5deg hover tilt, straightens on laser lock!
    vec2 pDrop = rot2(p, tiltRad);
    float dBox = sdRoundBox(pDrop, vec2(121.0, 76.0), 18.0);
    float behindMask = smoothstep(-1.5, 2.0, dBox);

    // Sculpted Voronoi-eroded 3-band stepped cel flames hugging the dropbox fire language!)
    float lockBoost = uLockU >= 0.0 ? (1.0 + uLockU * 0.55) : 1.0;
    float rise = clamp((-p.y + 72.0) / 185.0, 0.0, 1.0);
    vec2 curlUv = vec2(p.x * 0.020, p.y * 0.016 + t * (1.85 * lockBoost));
    vec2 cWarp = vec2(
      snoise(curlUv + vec2(3.1, 0.0)),
      snoise(curlUv * 1.25 + vec2(17.4, -t * 1.0))
    );
    float fNoise = fbm3(vec2(p.x * 0.029, p.y * 0.019 + t * 2.45) + cWarp * 0.72);
    float fVor = voronoiCrystal(vec2(p.x * 0.028 + cWarp.x * 0.5, (p.y + t * 88.0 * lockBoost) * 0.022)).x;
    float tongueLick = 0.5 + 0.5 * sin(p.x * 0.072 + cWarp.x * 2.4);

    float reach = mix(16.0, 46.0 * lockBoost, 1.0 - smoothstep(-90.0, 52.0, p.y)) * (0.65 + 0.55 * tongueLick);
    float topCap = smoothstep(-190.0, -125.0, p.y);
    float flameField = (((reach * (0.44 + 0.56 * fNoise + 0.34 * (1.0 - fVor)) - dBox) / max(16.0, reach)) - 0.05) * topCap;

    // Bold dark-ink outer cel silhouette + 3-band stepped element fire interior!
    float outerM = smoothstep(0.03, 0.09, flameField) * behindMask * chargeA;
    float bodyM  = smoothstep(0.13, 0.19, flameField) * behindMask * chargeA;
    float midM   = smoothstep(0.36, 0.42, flameField + (1.0 - rise) * 0.24) * bodyM;
    float hotM   = smoothstep(0.66, 0.72, flameField + exp(-max(0.0, dBox) / 10.0) * 0.42) * bodyM;

    vec3 inkCol  = mix(uElInk * 0.48, uElInk * 0.24, uDark);
    vec3 fCol    = mix(uElPri, uElSec, midM);
    fCol         = mix(fCol, mix(uElHot, vec3(1.0), 0.75), hotM);
    vec3 finalF  = mix(inkCol, fCol * mix(1.06, 1.38, uDark), bodyM);

    sc.rgb = mix(sc.a > 0.001 ? sc.rgb : finalF, finalF, outerM);
    sc.a = max(sc.a, outerM);
    float edgeFire = max(0.0, midM * 0.85 + hotM * 1.15);
    glw += fCol * (edgeFire * mix(0.62, 1.25, uDark) * lockBoost);

    // Stage 02A \xB7 File Dissolve Arcane Vortex & Burning Element Flame Wisps right at the center of the dropbox!
    if (uLockU >= 0.0) {
      float lu = uLockU;
      float dCent = length(p);
      float vortAng = atan(p.y, p.x) + dCent * 0.028 - lu * 7.5;
      float vNoise = fbm2(vec2(vortAng * 2.2, dCent * 0.04 - lu * 4.0));
      float vortR = mix(72.0, 26.0, lu * lu);
      float vMask = smoothstep(vortR + 28.0, vortR * 0.2, dCent) * (0.45 + 0.65 * vNoise) * smoothstep(0.0, 0.22, lu);
      float coreSing = exp(-(dCent * dCent) / (mix(900.0, 260.0, lu))) * pow(lu, 1.4);

      vec3 vCol = mix(uElPri, uElSec, vNoise);
      if (uDark > 0.5) {
        sc.rgb += vCol * (vMask * 1.45) + (uElHot * 4.4) * coreSing;
        sc.a = max(sc.a, clamp(vMask * 0.85 + coreSing, 0.0, 1.0));
        glw += vCol * (vMask * 1.85) + (uElSec * 3.4) * coreSing;
      } else {
        sc.rgb = mix(sc.rgb, vCol * 1.15, clamp(vMask * 0.72, 0.0, 0.82));
        sc.rgb = mix(sc.rgb, uElHot * 1.38, clamp(coreSing * 1.1, 0.0, 1.0));
        sc.a = max(sc.a, clamp(vMask * 0.75 + coreSing, 0.0, 1.0));
        glw += vCol * (vMask * 0.85 + coreSing * 1.5);
      }

      // 26 dissolving element ember sparks tearing upward off the dissolving file card!
      for (int e = 0; e < 26; e++) {
        float fe = float(e);
        float ex0 = (hash11(fe * 13.7 + 1.2) - 0.5) * 82.0;
        float ey0 = (hash11(fe * 19.3 + 2.4) - 0.5) * 90.0;
        float eLag = hash11(fe * 29.1) * 0.35;
        float eu = clamp((lu - eLag) / max(0.25, 1.0 - eLag), 0.0, 1.0);
        if (eu <= 0.01) continue;
        vec2 ep = vec2(
          mix(ex0, ex0 * 0.35 + sin(fe * 4.1 + eu * 8.0) * 18.0, eu),
          ey0 - eu * (58.0 + hash11(fe * 7.7) * 52.0)
        );
        float er = (3.8 + hash11(fe * 37.3) * 4.5) * (1.0 - eu * 0.65);
        float ed = length(p - ep);
        if (ed > er * 2.2) continue;
        float em = exp(-(ed * ed) / (er * er * 0.35)) * sin(eu * 3.14159);
        vec3 ec = mix(uElSec, uElHot * 1.4, exp(-(ed * ed) / (er * er * 0.12)));
        sc.rgb = mix(sc.rgb, ec * mix(1.1, 2.6, uDark), clamp(em, 0.0, 1.0));
        sc.a = max(sc.a, clamp(em * 0.95, 0.0, 1.0));
        glw += uElPri * (em * mix(0.85, 2.0, uDark));
      }
    }

    // Layer 0: Turbulent element ink lightning crackling around dropbox & glyphs
    vec3 lfInk = evalEnergySegments(p, 0.0, tStep, uLockU < 0.0);
    addEnergyToOut(lfInk, uBoltCore, uBoltOut, uBoltGlow, chargeA, sc, glw);

    // Layer 2: RAZOR-STRAIGHT HDR ELEMENT LASER BEAMS connecting the 5 pentagon points + pentagram star!
    if (uLockU >= 0.0) {
      vec3 lfLaser = evalEnergySegments(p, 2.0, tStep, true);
      vec3 lCore = uElHot;
      vec3 lOut  = uDark > 0.5 ? mix(uElPri, uElSec, 0.55) : uElPri * 0.92;
      vec3 lGlow = uDark > 0.5 ? uElPri : mix(uElPri, uElSec, 0.35);
      addEnergyToOut(lfLaser, lCore, lOut, lGlow, 1.0, sc, glw);
    }
  }

  // =========================================================================
  // STAGE 02B \xB7 CONCEPT 1 \xB7 ARCANE ALCHEMY FORGE (LOTUS SPELLFIRE MANDALA + INWARD VORTEX!)
  // (Zero crater smoke cloud! Layered 10-petal translucent violet-magenta lotus spellfire,
  //  swirling inward logarithmic alchemy ribbons, spinning concentric HDR magic circles,
  //  drifting luminous petals & 4-point star sparkles forging the central amethyst crystal!)
  // =========================================================================
  if (uImpactU >= 0.0 && uImpactU < 1.0) {
    float u = uImpactU;
    float rad = length(p);
    float ang = atan(p.y, p.x);

    // Snappy elastic lotus bloom open (0.0 -> 0.24), luminous forge hold, then graceful fold inward (0.76 -> 1.0)!
    float openE  = 1.0 - pow(1.0 - min(1.0, u / 0.24), 3.0);
    float closeE = smoothstep(1.0, 0.72, u);
    float fScale = mix(0.42, 1.03, openE) * mix(0.62, 1.0, closeE);
    float fAlpha = smoothstep(0.0, 0.055, u) * smoothstep(1.0, 0.80, u);
    vec2 qp = p / max(0.05, fScale);
    float qRad = length(qp);

    // --- PASS 0: OPENING TRANSMUTATION 8-POINT RADIANT FLASH & EXPANDING ALCHEMY PULSE RING ---
    if (u < 0.14) {
      float fu = 1.0 - u / 0.14;
      float spk = pow(abs(cos(ang * 4.0)), 6.0);
      float burstR = mix(42.0, 178.0, spk) * (0.65 + 0.55 * (u / 0.14));
      float bM = smoothstep(burstR + 8.0, burstR * 0.25, rad) * fu * fu;
      vec3 fCol = uDark > 0.5 ? (uElHot * 3.8) : mix(uElPri, uElSec, 0.65);
      sc.rgb = mix(sc.rgb, fCol, clamp(bM * 0.85, 0.0, 0.95));
      sc.a = max(sc.a, clamp(bM * 0.85, 0.0, 0.95));
      glw += mix(uElPri, uElSec, 0.5) * bM * mix(0.75, 1.95, uDark);
    }
    if (u < 0.36) {
      float ru = u / 0.36;
      float ringR = mix(36.0, 178.0, 1.0 - pow(1.0 - ru, 2.5));
      float dR = abs(rad - ringR);
      float rFade = (1.0 - ru) * (1.0 - ru);
      float rLine = smoothstep(3.2, 0.5, dR) * rFade;
      if (rLine > 0.005) {
        vec3 rCol = uDark > 0.5 ? mix(uElPri, uElHot, 0.45) * 2.1 : mix(uElPri, uElSec, 0.4);
        float aR = clamp(rLine * 0.85, 0.0, 0.92);
        sc.rgb = mix(sc.a > 0.001 ? sc.rgb : rCol, rCol, aR);
        sc.a = max(sc.a, aR);
        glw += uElPri * (rLine * mix(0.65, 1.45, uDark));
      }
    }

    // --- PASS 1: LAYERED 10-PETAL TRANSLUCENT ELEMENT LOTUS SPELLFIRE MANDALA! ---
    if (fAlpha > 0.01 && qRad < 196.0) {
      float auraW = exp(-max(0.0, qRad - 110.0) / 28.0) * smoothstep(192.0, 118.0, qRad) * fAlpha;
      vec3 auraCol = mix(mix(uElPri, uElHot, 0.28), uElPri, uDark);
      if (uDark > 0.5) {
        sc.rgb += auraCol * (auraW * 0.24);
        sc.a = max(sc.a, clamp(auraW * 0.30, 0.0, 1.0));
        glw += auraCol * (auraW * 0.58);
      } else {
        float aA = clamp(auraW * 0.22, 0.0, 0.26);
        sc.rgb = mix(sc.a > 0.001 ? sc.rgb : auraCol, auraCol, aA);
        sc.a = max(sc.a, aA);
        glw += auraCol * (auraW * 0.24);
      }

      // Layer 1A: Outer 10-petal pointed lotus flower
      float outerSwirl = mix(0.14, 0.44, uDark) + 0.06 * sin(t * 2.8);
      vec3 lpOut = lotusPetalLayer(qp, 10.0, 146.0, 90.0, outerSwirl, t * 0.34);
      float mOut = smoothstep(2.0, -1.5, lpOut.x) * fAlpha;
      if (mOut > 0.005 || lpOut.y > 0.01) {
        float tipGrad = smoothstep(72.0, 144.0, qRad);
        vec3 baseC = mix(uElPri, uElDeep, uDark * 0.72);
        vec3 tipC  = mix(mix(uElPri, uElSec, 0.68), uElSec, uDark);
        vec3 pCol = mix(baseC, tipC, tipGrad) + uElHot * (0.18 * lpOut.z);
        if (uDark > 0.5) {
          sc.rgb = mix(sc.rgb, pCol * 0.96, mOut * 0.68);
          sc.rgb += mix(uElSec, uElHot, 0.30) * (lpOut.y * fAlpha * 0.88);
          sc.a = max(sc.a, clamp(mOut * 0.76 + lpOut.y * fAlpha * 0.72, 0.0, 1.0));
          glw += mix(baseC, tipC, tipGrad) * (mOut * 0.52 + lpOut.y * fAlpha * 0.88);
        } else {
          sc.rgb = mix(sc.a > 0.001 ? sc.rgb : pCol, pCol, mOut * 0.76);
          sc.a = max(sc.a, mOut * 0.78);
          float edgeM = lpOut.y * fAlpha;
          sc.rgb = mix(sc.rgb, uElDeep * 1.15, edgeM * 0.88);
          sc.a = max(sc.a, edgeM * 0.88);
          glw += tipC * (mOut * 0.20 + edgeM * 0.32);
        }
      }

      // Layer 1B: Offset inner 10-petal lotus flower
      float innerSwirl = mix(-0.12, -0.54, uDark) - 0.05 * cos(t * 3.1);
      vec3 lpIn = lotusPetalLayer(qp, 10.0, 120.0, 70.0, innerSwirl, 0.31416 - t * 0.46);
      float mIn = smoothstep(2.0, -1.5, lpIn.x) * fAlpha;
      if (mIn > 0.005 || lpIn.y > 0.01) {
        float tipGrad2 = smoothstep(56.0, 118.0, qRad);
        vec3 inBase = mix(uElPri, uElDeep * 1.25, uDark * 0.45);
        vec3 inTip  = mix(mix(uElSec, uElHot, 0.22), uElSec * 1.08, uDark);
        vec3 pCol2 = mix(inBase, inTip, tipGrad2) + uElHot * (0.22 * lpIn.z);
        if (uDark > 0.5) {
          sc.rgb = mix(sc.rgb, pCol2 * 1.04, mIn * 0.68);
          sc.rgb += mix(uElSec, uElHot, 0.42) * (lpIn.y * fAlpha * 0.92);
          sc.a = max(sc.a, clamp(mIn * 0.80 + lpIn.y * fAlpha * 0.76, 0.0, 1.0));
          glw += inTip * (mIn * 0.56 + lpIn.y * fAlpha * 0.92);
        } else {
          sc.rgb = mix(sc.a > 0.001 ? sc.rgb : pCol2, pCol2, mIn * 0.70);
          sc.a = max(sc.a, mIn * 0.80);
          float edgeM2 = lpIn.y * fAlpha;
          sc.rgb = mix(sc.rgb, uElDeep * 1.35, edgeM2 * 0.82);
          sc.a = max(sc.a, edgeM2 * 0.82);
          glw += inTip * (mIn * 0.24 + edgeM2 * 0.34);
        }
      }
    }

    // --- PASS 2: SWIRLING INWARD LOGARITHMIC ALCHEMY SPELLFIRE VORTEX RIBBONS (r < 112) ---
    if (fAlpha > 0.01 && qRad < 118.0) {
      float vEnv = smoothstep(112.0, 76.0, qRad) * smoothstep(10.0, 32.0, qRad);
      float discM = smoothstep(104.0, 88.0, qRad) * fAlpha;
      vec3 crucCol = uDark > 0.5 ? (uElDeep * 0.24) : (uElDeep * 1.10);
      sc.rgb = mix(sc.rgb, crucCol, discM * mix(0.56, 0.88, uDark));
      sc.a = max(sc.a, discM * mix(0.64, 0.92, uDark));
      if (uDark > 0.5) glw *= (1.0 - discM * 0.55);

      float logR = log(max(12.0, qRad));
      float nW = fbm2(vec2(ang * 2.2 + t * 1.4, qRad * 0.038 - t * 2.6));
      float s1 = pow(0.5 + 0.5 * sin(ang * 5.0 + logR * 5.6 - t * 5.4 + nW * 1.5), 2.5);
      float s2 = pow(0.5 + 0.5 * sin(ang * 3.0 + logR * 4.2 - t * 4.1 - nW * 1.2 + 1.8), 2.9);
      float swirl = clamp((s1 * 0.78 + s2 * 0.56) * vEnv, 0.0, 1.0) * fAlpha;
      vec3 swCol = mix(uElPri, uElSec, clamp(s1 * 0.8 + nW * 0.25, 0.0, 1.0));
      if (uDark > 0.5) {
        sc.rgb += swCol * (swirl * 0.72);
        sc.a = max(sc.a, clamp(swirl * 0.80, 0.0, 1.0));
        glw += swCol * (swirl * 0.42);
      } else {
        sc.rgb = mix(sc.rgb, mix(swCol, uElHot, s2 * 0.5), clamp(swirl * 0.78, 0.0, 0.85));
        sc.a = max(sc.a, clamp(swirl * 0.82, 0.0, 0.92));
        glw += swCol * (swirl * 0.35);
      }
    }

    // --- PASS 3: GLOWING CONCENTRIC HDR ALCHEMY CIRCLES BEHIND CRYSTAL (zero center washout!) ---
    if (fAlpha > 0.01) {
      float cRing1 = smoothstep(2.3, 0.45, abs(qRad - 106.0));
      float cRing2 = smoothstep(1.9, 0.45, abs(qRad - 88.0));
      float ringsM = clamp(max(cRing1, cRing2 * 0.85), 0.0, 1.0) * fAlpha;
      if (ringsM > 0.01) {
        vec3 rCore = uDark > 0.5 ? mix(uElPri, uElHot, 0.55) * 1.45 : uElHot * 1.15;
        sc.rgb = mix(sc.rgb, rCore, clamp(ringsM * 0.86, 0.0, 1.0));
        sc.a = max(sc.a, clamp(ringsM * 0.92, 0.0, 1.0));
        glw += mix(uElPri, uElSec, 0.45) * (ringsM * mix(0.45, 0.72, uDark));
      }
    }

    // --- PASS 4: 12 ORBITING LUMINOUS PETALS + 10 CRISP 4-POINT STAR SPARKLES! ---
    if (fAlpha > 0.01) {
      for (int k = 0; k < 12; k++) {
        float fk = float(k);
        float pAng = fk * 0.5236 + t * (0.62 + hash11(fk * 11.3) * 0.35) * (mod(fk, 2.0) < 0.5 ? 1.0 : -1.0);
        float pDist = (114.0 + hash11(fk * 19.7) * 56.0) * fScale;
        vec2 pp = vec2(cos(pAng), sin(pAng)) * pDist;
        vec2 dq = rot2(p - pp, -pAng - 0.55);
        float pLen = 10.0 + hash11(fk * 29.3) * 7.0;
        float pWid = 4.2 + hash11(fk * 37.1) * 2.4;
        if (abs(dq.x) > pLen * 1.6 || abs(dq.y) > pWid * 2.4) continue;
        float lx = dq.x / pLen;
        float ly = dq.y / (pWid * max(0.08, 1.0 - lx * lx));
        float pm = smoothstep(1.15, 0.45, length(vec2(lx, ly))) * step(abs(lx), 1.0) * fAlpha;
        if (pm > 0.01) {
          vec3 pc = mix(uElSec, uElHot * 1.15, clamp(0.5 - lx * 0.5, 0.0, 1.0));
          sc.rgb = mix(sc.a > 0.001 ? sc.rgb : pc, pc * mix(1.06, 1.75, uDark), pm * 0.90);
          sc.a = max(sc.a, pm * 0.92);
          glw += uElSec * (pm * mix(0.42, 1.35, uDark));
        }
      }

      for (int s = 0; s < 10; s++) {
        float fs = float(s);
        float sAng = fs * 0.6283 + 0.3 + t * 0.25;
        float sDist = (s < 4 ? (34.0 + fs * 7.5) : (102.0 + hash11(fs * 23.1) * 62.0)) * fScale;
        vec2 sp = vec2(cos(sAng), sin(sAng)) * sDist;
        float tw = 0.55 + 0.45 * sin(t * 6.5 + fs * 2.3);
        float sr = (s < 4 ? 11.0 : 8.5) * (0.75 + 0.35 * tw);
        float sm = starSparkle(p - sp, sr) * tw * fAlpha;
        if (sm > 0.01) {
          vec3 sCol = uDark > 0.5 ? (uElHot * 2.8) : mix(uElSec, uElHot, 0.55) * 1.18;
          sc.rgb = mix(sc.a > 0.001 ? sc.rgb : sCol, sCol, clamp(sm, 0.0, 1.0));
          sc.a = max(sc.a, clamp(sm, 0.0, 1.0));
          glw += mix(uElPri, uElSec, 0.5) * (sm * mix(0.48, 1.45, uDark));
        }
      }
    }

    // --- PASS 5: TRUE ANALYTICAL 3D RAYTRACED 18-FACET PRISMATIC ANIME CRYSTAL! ---
    {
      float crysPop = clamp((u - 0.04) / 0.22, 0.0, 1.0);
      float crysEase = crysPop < 1.0
        ? (1.0 - pow(1.0 - crysPop, 3.0) + sin(crysPop * 3.14159265) * 0.14)
        : 1.0;
      float crysFold = u > 0.78 ? max(0.28, 1.0 - (u - 0.78) / 0.22) : 1.0;
      float cSc = crysEase * crysFold * fScale;
      float hoverY = sin(t * 4.4) * 3.8 * fScale;
      renderPrismaticCrystal3D(p - vec2(0.0, hoverY), 108.0 * cSc, fAlpha, t, 1.0, sc, glw);
    }
  }

  // =========================================================================
  // STAGE 03 \xB7 VERIFIED RELIC (COHESIVE GLOBAL ELEMENT AURA!)
  // =========================================================================
  if (uVerifyA > 0.01) {
    float vRad = length(p);

    float ringAura = exp(-abs(vRad - 96.0) / 16.0) * smoothstep(168.0, 108.0, vRad) * uVerifyA;
    float centerGlow = exp(-(vRad * vRad) / 9200.0) * smoothstep(165.0, 75.0, vRad) * uVerifyA;
    vec3 rGlowC = mix(mix(uElPri, uElHot, 0.25), uElPri, uDark);
    if (uDark > 0.5) {
      sc.rgb += rGlowC * (ringAura * 0.24 + centerGlow * 0.26);
      sc.a = max(sc.a, clamp((ringAura * 0.28 + centerGlow * 0.26), 0.0, 1.0));
      glw += rGlowC * (ringAura * 0.65 + centerGlow * 0.55);
    } else {
      float aRg = clamp((ringAura * 0.16 + centerGlow * 0.14), 0.0, 0.24);
      if (aRg > 0.002) {
        sc.rgb = mix(sc.a > 0.001 ? sc.rgb : rGlowC, rGlowC, aRg);
        sc.a = max(sc.a, aRg);
        glw += rGlowC * (ringAura * 0.22);
      }
    }

    if (vRad < 182.0) {
      vec2 wp = vec2(p.x * 0.012 - t * 0.28, p.y * 0.022);
      float wn = fbm2(wp + vec2(fbm2(wp * 1.4 + vec2(0.0, t * 0.22)), 0.0) * 0.85);
      float ribbon1 = exp(-pow((p.y + sin(p.x * 0.019 + t * 1.1) * 26.0 - 6.0) / 22.0, 2.0));
      float ribbon2 = exp(-pow((p.y - cos(p.x * 0.016 - t * 0.9) * 28.0 + 10.0) / 24.0, 2.0));
      float xFade = smoothstep(178.0, 86.0, abs(p.x)) * smoothstep(115.0, 42.0, abs(p.y));
      float wisp = max(ribbon1, ribbon2 * 0.85) * smoothstep(0.34, 0.74, wn) * xFade * uVerifyA;
      if (wisp > 0.005) {
        vec3 wCol = mix(mix(uElPri, uElHot, 0.22), mix(uElSec, uElHot, 0.32), wn);
        if (uDark > 0.5) {
          sc.rgb += wCol * (wisp * 0.52);
          sc.a = max(sc.a, clamp(wisp * 0.54, 0.0, 1.0));
          glw += wCol * (wisp * 0.72);
        } else {
          float aW = clamp(wisp * 0.26, 0.0, 0.30);
          sc.rgb = mix(sc.a > 0.001 ? sc.rgb : wCol, wCol, aW);
          sc.a = max(sc.a, aW);
          glw += wCol * (wisp * 0.20);
        }
      }
    }

    for (int i = 0; i < 24; i++) {
      float fi = float(i);
      float a0 = hash11(fi * 17.3 + 1.1) * 6.283185 + t * (0.08 + hash11(fi * 7.1) * 0.09) * (mod(fi, 2.0) < 0.5 ? 1.0 : -1.0);
      float rBase = 62.0 + hash11(fi * 29.7 + 2.3) * 86.0;
      float lift = fract(hash11(fi * 31.1 + 3.7) + t * (0.08 + hash11(fi * 13.7) * 0.10));
      vec2 bp = vec2(cos(a0) * rBase * 1.18, sin(a0) * rBase * 0.84 - (lift - 0.5) * 34.0);
      float br = (4.0 + hash11(fi * 41.9) * 10.5) * (0.72 + 0.36 * sin(lift * 3.14159));
      float bd = length(p - bp);
      if (bd > br * 2.4) continue;
      float bFade = smoothstep(br * 2.3, br * 0.6, bd);
      float lifeF = sin(lift * 3.14159) * uVerifyA * bFade;
      float kind = mod(fi, 3.0);
      float softDisc = exp(-(bd * bd) / (br * br * 0.55));
      float hotCore  = exp(-(bd * bd) / (br * br * 0.14));
      float orb = (softDisc * 0.68 + hotCore * 0.54) * lifeF;
      vec3 bCol = kind < 1.0 ? uElPri : (kind < 2.0 ? uElSec : mix(uElPri, uElHot, 0.52));
      vec3 bHot = uElHot * 1.32;
      vec3 orbCol = mix(bCol, bHot, hotCore);
      if (uDark > 0.5) {
        sc.rgb += orbCol * (orb * 0.72);
        sc.a = max(sc.a, clamp(orb * 0.74, 0.0, 1.0));
        glw += bCol * (orb * 0.88);
      } else {
        float aO = clamp(orb * 0.58, 0.0, 0.76);
        if (aO > 0.002) {
          sc.rgb = mix(sc.a > 0.001 ? sc.rgb : orbCol, orbCol, aO);
          sc.a = max(sc.a, aO);
          glw += bCol * (orb * 0.28);
        }
      }
    }

    for (int s = 0; s < 10; s++) {
      float fs = float(s);
      float sa = fs * 0.6283 + 0.45 + t * 0.12;
      float sr0 = 84.0 + hash11(fs * 19.3) * 58.0;
      vec2 sp = vec2(cos(sa) * sr0 * 1.15, sin(sa) * sr0 * 0.88);
      float tw = 0.40 + 0.60 * pow(0.5 + 0.5 * sin(t * 3.6 + fs * 2.1), 1.8);
      float sz = (6.5 + hash11(fs * 43.7) * 5.0) * (0.75 + 0.35 * tw);
      float sm = starSparkle(p - sp, sz) * tw * uVerifyA;
      if (sm > 0.01) {
        vec3 sCol = uDark > 0.5 ? (uElHot * 2.4) : mix(uElPri, uElSec, 0.55);
        float aS = clamp(sm * 0.92, 0.0, 1.0);
        sc.rgb = mix(sc.a > 0.001 ? sc.rgb : sCol, sCol, aS);
        sc.a = max(sc.a, aS);
        glw += mix(uElPri, uElSec, 0.5) * (sm * mix(0.42, 1.25, uDark));
      }
    }

    // Living Floating 3D Raytraced Transmuted Relic Crystal hovering cleanly above the Verified Pill!
    if (uImpactU < 0.0 || uImpactU >= 1.0) {
      float relY = -98.0 + sin(t * 2.9) * 4.2;
      renderPrismaticCrystal3D(p - vec2(0.0, relY), 54.0, uVerifyA, t, 0.70, sc, glw);
    }
  }

  sc *= edgeMask;
  glw *= edgeMask;

  oScene = vec4(sc.rgb * sc.a, sc.a);
  oGlow = vec4(glw, 1.0);
}`,ia=`#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;
uniform sampler2D uTex;
uniform vec2 uTexel;
uniform float uOff;
void main() {
  vec2 o = uTexel * uOff;
  vec4 c = texture(uTex, vUv) * 0.36;
  c += texture(uTex, vUv + vec2( o.x,  o.y)) * 0.16;
  c += texture(uTex, vUv + vec2(-o.x,  o.y)) * 0.16;
  c += texture(uTex, vUv + vec2( o.x, -o.y)) * 0.16;
  c += texture(uTex, vUv + vec2(-o.x, -o.y)) * 0.16;
  fragColor = c;
}`,la=`#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;
uniform sampler2D uTex;
uniform vec2 uTexel;
vec3 hotSample(vec2 uv) {
  vec3 c = texture(uTex, uv).rgb;
  float peak = max(c.r, max(c.g, c.b));
  float keep = smoothstep(1.35, 2.6, peak);
  return c * keep;
}
void main() {
  vec3 acc = hotSample(vUv) * 0.22;
  float w[6] = float[6](0.17, 0.13, 0.09, 0.055, 0.03, 0.015);
  for (int i = 1; i <= 6; i++) {
    float dx = float(i) * 3.0 * uTexel.x;
    acc += (hotSample(vUv + vec2(dx, 0.0)) + hotSample(vUv - vec2(dx, 0.0))) * w[i - 1];
  }
  fragColor = vec4(acc, 1.0);
}`,na=`#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;

uniform sampler2D uScene;
uniform sampler2D uBloom1;
uniform sampler2D uBloom2;
uniform sampler2D uBloom3;
uniform sampler2D uBloom4;
uniform sampler2D uStreak;
uniform vec2 uRes;
uniform float uDark;
uniform float uHoverA;
uniform float uLockA;
uniform float uVerifyA;
uniform float uShockU;

vec3 aces(vec3 x) {
  const float a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;
  return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
}

float sdRoundBox(vec2 p, vec2 b, float r) {
  vec2 q = abs(p) - b + r;
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

vec2 rot2(vec2 p, float a) {
  float c = cos(a), s = sin(a);
  return vec2(c * p.x - s * p.y, s * p.x + c * p.y);
}

void main() {
  vec2 uv = vUv;
  vec2 dCenter = uv - 0.5;
  float r = length(dCenter);
  vec2 dir = r > 0.0001 ? dCenter / r : vec2(0.0);

  float ca = 0.0;
  if (uShockU > 0.001 && uShockU < 1.0) {
    float waveR = uShockU * 0.46;
    float band = exp(-pow((r - waveR) / 0.065, 2.0)) * (1.0 - uShockU);
    uv -= dir * band * 0.011;
    ca = band * 0.0065;
  }

  vec4 sc;
  if (ca > 0.0002) {
    vec4 scR = texture(uScene, uv + dir * ca);
    vec4 scG = texture(uScene, uv);
    vec4 scB = texture(uScene, uv - dir * ca);
    sc = vec4(scR.r, scG.g, scB.b, max(scG.a, max(scR.a, scB.a)));
  } else {
    sc = texture(uScene, uv);
  }

  vec3 b1 = texture(uBloom1, uv).rgb;
  vec3 b2 = texture(uBloom2, uv).rgb;
  vec3 b3 = texture(uBloom3, uv).rgb;
  vec3 b4 = texture(uBloom4, uv).rgb;
  vec3 st = texture(uStreak, uv).rgb;

  vec3 bloom = uDark > 0.5
    ? (b1 * 0.50 + b2 * 0.38 + b3 * 0.26 + b4 * 0.16 + st * 0.26)
    : (b1 * 0.44 + b2 * 0.26 + b3 * 0.14 + b4 * 0.06 + st * 0.16);

  // Protect DOM card interiors from bloom washout during hover & verified (allow full bloom during laser-lock!)
  vec2 p = (vUv - 0.5) * uRes;
  p.y = -p.y;
  float bloomKeep = 1.0;
  if (uHoverA > 0.02 && uLockA < 0.02) {
    float dBox = sdRoundBox(rot2(p, 0.087), vec2(118.0, 73.0), 16.0);
    float insideCard = smoothstep(8.0, -14.0, dBox);
    bloomKeep *= mix(1.0, 0.12, insideCard * uHoverA);
  }
  if (uVerifyA > 0.02) {
    float dPill = sdRoundBox(p, vec2(106.0, 22.0), 22.0);
    float insidePill = smoothstep(6.0, -10.0, dPill);
    bloomKeep *= mix(1.0, 0.14, insidePill * uVerifyA);
  }
  bloom *= bloomKeep;

  vec2 eDist = (0.5 - abs(vUv - 0.5)) / 0.11;
  float eFade = smoothstep(0.0, 1.0, min(eDist.x, eDist.y));
  bloom *= eFade;

  if (uDark > 0.5) {
    vec3 hdr = sc.rgb + bloom * 0.90;
    float bLum = max(bloom.r, max(bloom.g, bloom.b));
    float outA = clamp(max(sc.a, 1.0 - exp(-bLum * 1.12)), 0.0, 1.0);
    vec3 col = aces(hdr);
    fragColor = vec4(col, outA);
  } else {
    vec3 unpre = sc.a > 0.001 ? sc.rgb / sc.a : vec3(0.0);
    vec3 scTone = clamp(unpre / (1.0 + max(vec3(0.0), unpre - 1.0) * 0.55), 0.0, 1.0);
    float bPeak = max(bloom.r, max(bloom.g, bloom.b));
    vec3 bNorm = bPeak > 0.001 ? bloom / bPeak : vec3(0.0);
    float bAlpha = clamp(1.0 - exp(-bPeak * 0.62), 0.0, 0.66) * (1.0 - sc.a * 0.80);
    vec3 bTone = clamp(bNorm * 1.06, 0.0, 1.0);
    vec3 premul = scTone * sc.a + bTone * bAlpha * (1.0 - sc.a);
    float outA = clamp(sc.a + bAlpha * (1.0 - sc.a), 0.0, 1.0);
    float hot = max(0.0, max(unpre.r, max(unpre.g, unpre.b)) - 1.12) * sc.a;
    premul = mix(premul, vec3(outA), clamp(hot * 0.50, 0.0, 0.72));
    fragColor = vec4(clamp(premul, 0.0, 1.0), outA);
  }
}`;function Ro(ge,e,s){let t=ge.createShader(e);if(ge.shaderSource(t,s),ge.compileShader(t),!ge.getShaderParameter(t,ge.COMPILE_STATUS))throw new Error("SakugaGL shader error: "+ge.getShaderInfoLog(t));return t}function Nt(ge,e,s){let t=ge.createProgram();if(ge.attachShader(t,Ro(ge,ge.VERTEX_SHADER,e)),ge.attachShader(t,Ro(ge,ge.FRAGMENT_SHADER,s)),ge.linkProgram(t),!ge.getProgramParameter(t,ge.LINK_STATUS))throw new Error("SakugaGL link error: "+ge.getProgramInfoLog(t));return t}var Ut=class{constructor(e,{z:s=9,bleed:t=220}={}){this.host=e,this.bleed=t,this.cv=document.createElement("canvas"),Object.assign(this.cv.style,{position:"absolute",left:-t+"px",top:-t+"px",pointerEvents:"none",zIndex:String(s)}),e.appendChild(this.cv);let r=this.cv.getContext("webgl2",{alpha:!0,premultipliedAlpha:!0,antialias:!1,depth:!1,stencil:!1,powerPreference:"high-performance"});if(this.gl=r,!r){this.ok=!1;return}this.hasFloatFBO=!!r.getExtension("EXT_color_buffer_float"),r.getExtension("OES_texture_float_linear"),this.ok=!0,this.progScene=Nt(r,Ht,ra),this.progKawase=Nt(r,Ht,ia),this.progStreak=Nt(r,Ht,la),this.progComp=Nt(r,Ht,na),this.uS=this._uniforms(this.progScene,["uRes","uTime","uDark","uHoverA","uLockU","uImpactU","uVerifyA","uGlyphA","uGlyph4","uBoltCount","uFlareCount","uBoltTex","uFlareTex","uBoltCore","uBoltOut","uBoltGlow","uElPri","uElSec","uElDeep","uElHot","uElInk","uMouse"]),this.uK=this._uniforms(this.progKawase,["uTex","uTexel","uOff"]),this.uSt=this._uniforms(this.progStreak,["uTex","uTexel"]),this.uC=this._uniforms(this.progComp,["uScene","uBloom1","uBloom2","uBloom3","uBloom4","uStreak","uRes","uDark","uHoverA","uLockA","uVerifyA","uShockU"]),this.vao=r.createVertexArray(),r.bindVertexArray(this.vao);let p=r.createBuffer();r.bindBuffer(r.ARRAY_BUFFER,p),r.bufferData(r.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,1,1]),r.STATIC_DRAW);let i=r.getAttribLocation(this.progScene,"aPos");r.enableVertexAttribArray(i),r.vertexAttribPointer(i,2,r.FLOAT,!1,0,0),r.bindVertexArray(null),this.boltData=new Float32Array(96*2*4),this.flareData=new Float32Array(16*4),this.boltTex=this._makeDataTex(96,2),this.flareTex=this._makeDataTex(16,1),this.fbos=null,this.cssW=0,this.cssH=0,this.pixW=0,this.pixH=0}_uniforms(e,s){let t={};for(let r of s)t[r]=this.gl.getUniformLocation(e,r);return t}_makeDataTex(e,s){let t=this.gl,r=t.createTexture();return t.bindTexture(t.TEXTURE_2D,r),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_MIN_FILTER,t.NEAREST),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_MAG_FILTER,t.NEAREST),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_WRAP_S,t.CLAMP_TO_EDGE),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_WRAP_T,t.CLAMP_TO_EDGE),t.texImage2D(t.TEXTURE_2D,0,t.RGBA32F,e,s,0,t.RGBA,t.FLOAT,null),r}_makeColorTex(e,s){let t=this.gl,r=t.createTexture();return t.bindTexture(t.TEXTURE_2D,r),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_MIN_FILTER,t.LINEAR),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_MAG_FILTER,t.LINEAR),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_WRAP_S,t.CLAMP_TO_EDGE),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_WRAP_T,t.CLAMP_TO_EDGE),this.hasFloatFBO?t.texImage2D(t.TEXTURE_2D,0,t.RGBA16F,e,s,0,t.RGBA,t.HALF_FLOAT,null):t.texImage2D(t.TEXTURE_2D,0,t.RGBA8,e,s,0,t.RGBA,t.UNSIGNED_BYTE,null),r}_makeFBO(e,s,t=!1){let r=this.gl,p=r.createFramebuffer();r.bindFramebuffer(r.FRAMEBUFFER,p);let i=this._makeColorTex(e,s);r.framebufferTexture2D(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,i,0);let k=null;return t?(k=this._makeColorTex(e,s),r.framebufferTexture2D(r.FRAMEBUFFER,r.COLOR_ATTACHMENT1,r.TEXTURE_2D,k,0),r.drawBuffers([r.COLOR_ATTACHMENT0,r.COLOR_ATTACHMENT1])):r.drawBuffers([r.COLOR_ATTACHMENT0]),r.bindFramebuffer(r.FRAMEBUFFER,null),{fbo:p,tex0:i,tex1:k,w:e,h:s}}_destroyFBOs(){if(!this.fbos)return;let e=this.gl;for(let s of Object.keys(this.fbos)){let t=this.fbos[s];t.tex0&&e.deleteTexture(t.tex0),t.tex1&&e.deleteTexture(t.tex1),t.fbo&&e.deleteFramebuffer(t.fbo)}this.fbos=null}resize(){if(!this.ok)return;let e=Math.max(64,(this.host.clientWidth||260)+this.bleed*2),s=Math.max(64,(this.host.clientHeight||172)+this.bleed*2),t=Math.min(2,window.devicePixelRatio||1),r=Math.round(e*t),p=Math.round(s*t);r===this.pixW&&p===this.pixH||(this.cssW=e,this.cssH=s,this.pixW=r,this.pixH=p,this.cv.width=r,this.cv.height=p,this.cv.style.width=e+"px",this.cv.style.height=s+"px",this._destroyFBOs(),this.fbos={scene:this._makeFBO(r,p,!0),b1:this._makeFBO(Math.max(16,r>>1),Math.max(16,p>>1)),b2:this._makeFBO(Math.max(16,r>>2),Math.max(16,p>>2)),b3:this._makeFBO(Math.max(8,r>>3),Math.max(8,p>>3)),b4:this._makeFBO(Math.max(8,r>>4),Math.max(8,p>>4)),streak:this._makeFBO(Math.max(16,r>>2),Math.max(8,p>>3))})}render({timeSec:e,dark:s,hoverA:t,lockU:r,impactU:p,verifyA:i,glyphs:k,segments:u,flares:f,boltColors:me,el:ie,mouse:l}){if(!this.ok)return;this.resize();let v=this.gl;if(!this.fbos)return;let Y=k?.[0]||0,_=k?.[1]||0,pe=k?.[2]||0,le=k?.[3]||0,G=k?.[4]||0,R=Math.max(Y,_,pe,le,G)>.005;if(t<.005&&i<.005&&r<0&&(p<0||p>=1)&&!R){v.bindFramebuffer(v.FRAMEBUFFER,null),v.viewport(0,0,this.pixW,this.pixH),v.clearColor(0,0,0,0),v.clear(v.COLOR_BUFFER_BIT);return}let we=Math.min(96,u?u.length:0);for(let g=0;g<we;g++){let O=u[g],B=g*4,$=(96+g)*4;this.boltData[B]=O.ax,this.boltData[B+1]=O.ay,this.boltData[B+2]=O.bx,this.boltData[B+3]=O.by,this.boltData[$]=O.wA,this.boltData[$+1]=O.wB,this.boltData[$+2]=O.inten,this.boltData[$+3]=O.layer||0}v.bindTexture(v.TEXTURE_2D,this.boltTex),v.texSubImage2D(v.TEXTURE_2D,0,0,0,96,2,v.RGBA,v.FLOAT,this.boltData);let c=Math.min(16,f?f.length:0);for(let g=0;g<c;g++){let O=f[g],B=g*4;this.flareData[B]=O.x,this.flareData[B+1]=O.y,this.flareData[B+2]=O.r,this.flareData[B+3]=O.inten}v.bindTexture(v.TEXTURE_2D,this.flareTex),v.texSubImage2D(v.TEXTURE_2D,0,0,0,16,1,v.RGBA,v.FLOAT,this.flareData),v.bindVertexArray(this.vao),v.disable(v.BLEND);let n=this.fbos;v.bindFramebuffer(v.FRAMEBUFFER,n.scene.fbo),v.viewport(0,0,n.scene.w,n.scene.h),v.useProgram(this.progScene),v.uniform2f(this.uS.uRes,this.cssW,this.cssH),v.uniform1f(this.uS.uTime,e),v.uniform1f(this.uS.uDark,s?1:0),v.uniform1f(this.uS.uHoverA,t),v.uniform1f(this.uS.uLockU,r),v.uniform1f(this.uS.uImpactU,p),v.uniform1f(this.uS.uVerifyA,i),v.uniform4f(this.uS.uGlyphA,Y,_,pe,le),v.uniform1f(this.uS.uGlyph4,G),v.uniform1i(this.uS.uBoltCount,we),v.uniform1i(this.uS.uFlareCount,c),v.uniform3fv(this.uS.uBoltCore,me.core),v.uniform3fv(this.uS.uBoltOut,me.out),v.uniform3fv(this.uS.uBoltGlow,me.glow),v.uniform3fv(this.uS.uElPri,ie?.pri||[.64,.22,1]),v.uniform3fv(this.uS.uElSec,ie?.sec||[.95,.34,1]),v.uniform3fv(this.uS.uElDeep,ie?.deep||[.3,.06,.64]),v.uniform3fv(this.uS.uElHot,ie?.hot||[1,.94,1]),v.uniform3fv(this.uS.uElInk,ie?.ink||[.16,.05,.28]),v.uniform2f(this.uS.uMouse,l?l[0]:0,l?l[1]:0),v.activeTexture(v.TEXTURE0),v.bindTexture(v.TEXTURE_2D,this.boltTex),v.uniform1i(this.uS.uBoltTex,0),v.activeTexture(v.TEXTURE1),v.bindTexture(v.TEXTURE_2D,this.flareTex),v.uniform1i(this.uS.uFlareTex,1),v.drawArrays(v.TRIANGLE_STRIP,0,4),v.useProgram(this.progKawase);let D=(g,O,B,$,X)=>{v.bindFramebuffer(v.FRAMEBUFFER,$.fbo),v.viewport(0,0,$.w,$.h),v.activeTexture(v.TEXTURE0),v.bindTexture(v.TEXTURE_2D,g),v.uniform1i(this.uK.uTex,0),v.uniform2f(this.uK.uTexel,1/O,1/B),v.uniform1f(this.uK.uOff,X),v.drawArrays(v.TRIANGLE_STRIP,0,4)};D(n.scene.tex1,n.scene.w,n.scene.h,n.b1,1.25),D(n.b1.tex0,n.b1.w,n.b1.h,n.b2,1.85),D(n.b2.tex0,n.b2.w,n.b2.h,n.b3,2.35),D(n.b3.tex0,n.b3.w,n.b3.h,n.b4,2.85),v.bindFramebuffer(v.FRAMEBUFFER,n.streak.fbo),v.viewport(0,0,n.streak.w,n.streak.h),v.useProgram(this.progStreak),v.activeTexture(v.TEXTURE0),v.bindTexture(v.TEXTURE_2D,n.b2.tex0),v.uniform1i(this.uSt.uTex,0),v.uniform2f(this.uSt.uTexel,1/n.b2.w,1/n.b2.h),v.drawArrays(v.TRIANGLE_STRIP,0,4),v.bindFramebuffer(v.FRAMEBUFFER,null),v.viewport(0,0,this.pixW,this.pixH),v.useProgram(this.progComp);let A=(g,O,B)=>{v.activeTexture(v.TEXTURE0+g),v.bindTexture(v.TEXTURE_2D,O),v.uniform1i(B,g)};A(0,n.scene.tex0,this.uC.uScene),A(1,n.b1.tex0,this.uC.uBloom1),A(2,n.b2.tex0,this.uC.uBloom2),A(3,n.b3.tex0,this.uC.uBloom3),A(4,n.b4.tex0,this.uC.uBloom4),A(5,n.streak.tex0,this.uC.uStreak),v.uniform2f(this.uC.uRes,this.cssW,this.cssH),v.uniform1f(this.uC.uDark,s?1:0),v.uniform1f(this.uC.uHoverA,t),v.uniform1f(this.uC.uLockA,r>=0?1:0),v.uniform1f(this.uC.uVerifyA,i);let C=p>=0&&p<.28?p/.28:0;v.uniform1f(this.uC.uShockU,C),v.drawArrays(v.TRIANGLE_STRIP,0,4),v.bindVertexArray(null)}};var fa=`
<div class="stage" id="s-dropzone">
  <div class="drop-wrap">
    <div class="drop-stage">
      <div class="drop-file" role="button" tabindex="0" aria-label="Drag build-v2.zip into the dropbox">
        <svg class="df-ico" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/>
          <polyline points="13 2 13 9 20 9"/>
        </svg>
        <span>build-v2.zip</span>
        <em class="df-hint">DRAG ME</em>
      </div>
      <svg class="drop-cursor" viewBox="0 0 28 28" aria-hidden="true">
        <path d="M5 3 L5 21 L10.2 16.2 L14 24 L16.8 22.6 L13.1 15 L19.8 15 Z" fill="#ffffff" stroke="#160d28" stroke-width="2" stroke-linejoin="round"/>
      </svg>
      <div class="drop-zone" role="button" tabindex="0" aria-label="Drop file to cast transmutation spell">
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 16V4m0 0l-4.5 4.5M12 4l4.5 4.5"/>
          <path d="M4 17v1.5A2.5 2.5 0 0 0 6.5 21h11a2.5 2.5 0 0 0 2.5-2.5V17"/>
        </svg>
        <span class="dz-lbl">Drop file to deploy</span>
      </div>
      <button class="drop-verified" type="button" aria-label="Transmuted build-v2.zip verified relic \u2014 click to re-arm">
        <svg class="dv-crest" viewBox="0 0 32 32" aria-hidden="true">
          <defs>
            <linearGradient id="dvAmethyst" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop id="dv-cr-0" offset="0%" stop-color="#f2c4ff"/>
              <stop id="dv-cr-1" offset="48%" stop-color="#a83dff"/>
              <stop id="dv-cr-2" offset="100%" stop-color="#5812b8"/>
            </linearGradient>
          </defs>
          <polygon points="16,2.2 29,11.6 24.1,27.2 7.9,27.2 3,11.6" fill="url(#dvAmethyst)" stroke="#f6ddff" stroke-width="1.8" stroke-linejoin="round"/>
          <polygon points="16,5.8 25.4,12.6 21.8,23.8 10.2,23.8 6.6,12.6" fill="none" stroke="rgba(255,255,255,0.34)" stroke-width="1"/>
          <path d="M10.8 16.4 L14.5 20.1 L21.6 12.6" fill="none" stroke="#ffffff" stroke-width="2.7" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>
        <span class="dv-name">build-v2.zip</span>
        <span class="dv-meta">\xB7 4.2 MB</span>
      </button>
    </div>
    <div class="drop-chips" aria-label="Jump to arcane alchemy dropzone stage">
      <button class="chip" type="button" data-dz="demo">Replay Spell</button>
      <button class="chip" type="button" data-dz="hover">01 Pentagon Glyphs</button>
      <button class="chip" type="button" data-dz="lock">02 Alchemy Forge</button>
      <button class="chip" type="button" data-dz="verified">03 Verified Relic</button>
      <button class="chip" type="button" data-dz="reset">Reset</button>
    </div>
  </div>
</div>
<p class="line" id="l-dropzone">Grab build-v2.zip and drag it over the dropbox to ignite the pentagon glyphs, then release to transmute!</p>
`,co=class extends xt{static key="dropzone";static markup=fa;setup(e){let{document:s,soloKey:t,state:r,ELEMENTS:p,getElement:i,elStyleIdx:k,sound:u,spawnSfx:f,mountLiveSfx:me,layoutCallbacks:ie,api:l,makeAura:v,makeFx:Y,shake:_,flashHot:pe,rgbRecoil:le,announce:G}=e,R={dropMouse:[0,0],dropTarget:[0,0]};addEventListener("pointermove",we=>{let c=s.getElementById("s-dropzone");if(!c)return;let n=c.getBoundingClientRect();R.dropTarget[0]=Math.max(-1,Math.min(1,(we.clientX-(n.left+n.width*.5))/Math.max(120,n.width*.5))),R.dropTarget[1]=Math.max(-1,Math.min(1,(we.clientY-(n.top+n.height*.5))/Math.max(120,n.height*.5)))},{passive:!0}),s.documentElement.addEventListener("pointerleave",()=>{R.dropTarget[0]=0,R.dropTarget[1]=0},{passive:!0}),(()=>{let we=s.getElementById("s-dropzone");if(!we)return;let c=we.closest(".cell"),n=we.querySelector(".drop-wrap"),D=n.querySelector(".drop-stage"),A=D.querySelector(".drop-zone"),C=D.querySelector(".drop-file"),g=C.querySelector("span"),O=D.querySelector(".drop-cursor"),B=D.querySelector(".drop-verified"),$=B.querySelector(".dv-name"),X=B.querySelector(".dv-meta"),Ce=s.getElementById("l-dropzone"),ce=Y(D,{z:2,bleed:220}),Ve=new Ut(D,{z:9,bleed:220}),Ae=Y(D,{z:11,bleed:220});Ve.ok&&ie.push(()=>Ve.resize());let ae="rest",ot=0,q=-1,j=-1,S=480,F=-1,J=1900,Le=0,Ue=null,We=[],Oe=[],Ee={x:-146,y:-116,rot:-7},ue={x:Ee.x,y:Ee.y,rot:Ee.rot,sc:1},st={x:Ee.x,y:Ee.y,rot:Ee.rot},rt=!1,at={x:0,y:0,fx:0,fy:0},d=-1,je=640,h=[{x:0,y:-144,kanji:"\u5C01",delay:0},{x:166,y:-46,kanji:"\u96F7",delay:.08},{x:104,y:122,kanji:"\u7114",delay:.16},{x:-104,y:122,kanji:"\u865A",delay:.24},{x:-166,y:-46,kanji:"\u9663",delay:.32}],ve=[0,0,0,0,0],Ie=[!1,!1,!1,!1,!1],$e=[{ox:-46,oy:-48,len:92,w:38,lean:-16,curl:22,ph:.2,spd:4.8},{ox:-12,oy:-60,len:122,w:46,lean:8,curl:-26,ph:1.3,spd:4.4},{ox:22,oy:-58,len:112,w:42,lean:18,curl:-20,ph:2.5,spd:5},{ox:54,oy:-46,len:86,w:34,lean:28,curl:-22,ph:3.6,spd:4.7},{ox:-102,oy:-24,len:88,w:36,lean:-34,curl:26,ph:.9,spd:4.6},{ox:-120,oy:16,len:92,w:38,lean:-44,curl:32,ph:2.1,spd:5.2},{ox:-112,oy:54,len:76,w:34,lean:-40,curl:30,ph:3.3,spd:4.9},{ox:-78,oy:74,len:52,w:28,lean:-28,curl:20,ph:4.4,spd:5.3},{ox:102,oy:-22,len:90,w:36,lean:34,curl:-26,ph:1.7,spd:4.5},{ox:120,oy:18,len:94,w:38,lean:46,curl:-34,ph:2.9,spd:5.3},{ox:110,oy:56,len:78,w:34,lean:40,curl:-28,ph:4.1,spd:4.8},{ox:74,oy:72,len:52,w:28,lean:28,curl:-20,ph:.6,spd:5.1},{ox:-78,oy:-42,len:74,w:34,lean:-24,curl:18,ph:3.9,spd:4.9},{ox:78,oy:-40,len:76,w:34,lean:26,curl:-18,ph:5,spd:5},{ox:0,oy:76,len:38,w:40,lean:0,curl:12,ph:2.2,spd:4.6}],z=[{ox:-102,oy:64,len:42,w:20,lean:-14,curl:16,ph:1.2,spd:5.4},{ox:94,oy:54,len:46,w:22,lean:16,curl:-18,ph:3.1,spd:5.1}],w=[{x:-136,y:-38,sz:19,rot:-.25,ph:.3},{x:-146,y:34,sz:12,rot:.4,ph:1.4},{x:132,y:-44,sz:20,rot:.22,ph:2.5},{x:144,y:14,sz:12,rot:-.45,ph:3.6},{x:-74,y:-96,sz:13,rot:.32,ph:4.2},{x:78,y:-88,sz:15,rot:-.18,ph:5.1},{x:-92,y:88,sz:11,rot:.55,ph:1.9},{x:96,y:82,sz:12,rot:-.35,ph:.8}],y=[{ox:-78,oy:42,r:34,tier:0},{ox:-42,oy:56,r:39,tier:0},{ox:2,oy:62,r:42,tier:0},{ox:46,oy:54,r:38,tier:0},{ox:78,oy:40,r:33,tier:0},{ox:-96,oy:16,r:34,tier:1},{ox:-62,oy:20,r:44,tier:1},{ox:-16,oy:28,r:46,tier:1},{ox:22,oy:26,r:45,tier:1},{ox:64,oy:16,r:43,tier:1},{ox:96,oy:14,r:33,tier:1},{ox:-102,oy:-4,r:24,tier:1},{ox:102,oy:-4,r:24,tier:1},{ox:-52,oy:42,r:26,tier:0},{ox:54,oy:42,r:26,tier:0},{ox:-72,oy:-18,r:35,tier:2},{ox:-34,oy:-28,r:42,tier:2},{ox:34,oy:-26,r:42,tier:2},{ox:74,oy:-16,r:33,tier:2}],T=[{a:-2.82,d:138,sz:23,rot0:.3,rv:-4.2,up:28},{a:-2.42,d:122,sz:14,rot0:1.1,rv:5.4,up:38},{a:-2.12,d:158,sz:18,rot0:.6,rv:-5,up:54},{a:-1.04,d:162,sz:20,rot0:2.1,rv:4.6,up:54},{a:-.76,d:128,sz:15,rot0:.4,rv:-4.8,up:36},{a:-.4,d:142,sz:24,rot0:1.5,rv:3.8,up:26},{a:.16,d:134,sz:13,rot0:2.4,rv:-6.1,up:14},{a:.74,d:128,sz:21,rot0:.8,rv:4.4,up:10},{a:2.36,d:122,sz:16,rot0:1.8,rv:-5.2,up:12},{a:2.9,d:132,sz:12,rot0:.2,rv:5.8,up:18},{a:-1.9,d:104,sz:15,rot0:1.2,rv:-3.5,up:42},{a:-1.24,d:102,sz:19,rot0:2.7,rv:3.9,up:40},{a:-.14,d:114,sz:17,rot0:.9,rv:-4.6,up:22},{a:-2.98,d:116,sz:11,rot0:1.6,rv:6.4,up:20}],b=[...Array(30)].map((o,x)=>({x:(Math.random()-.5)*280,y:Math.random(),vy:.14+Math.random()*.24,sway:6+Math.random()*14,ph:Math.random()*6.28,r:4.5+Math.random()*11.5,gold:x%2===0,soft:x%3!==0}));function E(o){if(t==="dropzone"){let x=s.getElementById("x-steps");x&&x.querySelectorAll("span[data-st]").forEach(W=>{W.classList.toggle("on",Number(W.dataset.st)===o)})}}function I(o,x){Ue&&(Ue.remove(),Ue=null),o&&(Ue=me(D,o,x))}function H(){return[(D.offsetWidth||260)/2,(D.offsetHeight||172)/2]}function m(o,x,W,Fe,he,ne,re,fe=1){o.save(),o.translate(x,W),o.rotate(he),o.globalAlpha=fe;let xe=Fe*.52,P=Fe*.56;o.fillStyle=re?"#343248":"#4a455a",o.beginPath(),o.moveTo(0,-xe*1.15),o.lineTo(P,-xe*.42),o.lineTo(0,xe*.22),o.lineTo(-P,-xe*.42),o.closePath(),o.fill(),o.fillStyle=re?"#1a1928":"#262232",o.beginPath(),o.moveTo(-P,-xe*.42),o.lineTo(0,xe*.22),o.lineTo(0,xe*1.15),o.lineTo(-P,xe*.48),o.closePath(),o.fill(),o.fillStyle=re?"#100f1b":"#191522",o.beginPath(),o.moveTo(P,-xe*.42),o.lineTo(0,xe*.22),o.lineTo(0,xe*1.15),o.lineTo(P,xe*.48),o.closePath(),o.fill(),o.strokeStyle=re?ne:"#0e0b16",o.lineWidth=re?1.5:1.8,o.beginPath(),o.moveTo(0,-xe*1.15),o.lineTo(P,-xe*.42),o.lineTo(P,xe*.48),o.lineTo(0,xe*1.15),o.lineTo(-P,xe*.48),o.lineTo(-P,-xe*.42),o.closePath(),o.stroke(),o.strokeStyle=ne,o.globalAlpha=fe*(re?.85:.45),o.lineWidth=1.1,o.beginPath(),o.moveTo(-P*.86,-xe*.36),o.lineTo(0,xe*.18),o.lineTo(P*.86,-xe*.36),o.stroke(),o.restore()}function L(o,x,W,Fe,he,ne,re=$e){if(Fe<=.02)return;let fe=he*.001;o.save(),o.globalAlpha=Fe;let xe=(ee,Se)=>{let oe=x+ee.ox,Me=W+ee.oy,Je=.9+.14*Math.sin(fe*ee.spd+ee.ph),Ke=ee.len*Je+Se*1.4,it=ee.w*.5+Se,ht=Math.sin(fe*(ee.spd*1.15)+ee.ph)*10,nt=ee.lean+ht*.6,ut=ee.curl+Math.cos(fe*(ee.spd*.9)+ee.ph)*8,St=oe+nt+ut*.48,vt=Me-Ke,gt=oe-it*1.28+nt*.22,yt=Me-Ke*.36,mt=oe-it*.18+nt*.78-ut*.42,wt=Me-Ke*.74,kt=oe+it*1.24+nt*.24,Et=Me-Ke*.34,Ct=oe+it*.22+nt*.82-ut*.28,At=Me-Ke*.72;o.beginPath(),o.moveTo(oe-it*.92,Me+it*.24),o.bezierCurveTo(gt,yt,mt,wt,St,vt),o.bezierCurveTo(Ct,At,kt,Et,oe+it*.92,Me+it*.24),o.quadraticCurveTo(oe,Me+it*.62,oe-it*.92,Me+it*.24),o.closePath()};o.save(),ne&&(o.globalCompositeOperation="lighter"),o.shadowColor="#c43eff",o.shadowBlur=ne?24:13,o.fillStyle=ne?"rgba(184, 52, 255, 0.72)":"rgba(170, 52, 248, 0.50)";for(let ee of re)xe(ee,6.2),o.fill();o.restore();let P=o.createLinearGradient(x,W+80,x,W-170);P.addColorStop(0,"#962eff"),P.addColorStop(.52,"#d845ff"),P.addColorStop(1,"#ff7cf8"),o.fillStyle=P;for(let ee of re)xe(ee,3.8),o.fill();o.fillStyle=ne?"#080612":"#120c1e";for(let ee of re)xe(ee,-1.2),o.fill();o.restore()}function U(o){let x=Math.sin(o*127.1+311.7)*43758.5453123;return x-Math.floor(x)}function Q(o,x,W=0,Fe=0){let he=o.length;if(he<2)return null;let ne=o;if(Fe>0){if(ne=o.map(([P,ee])=>[P,ee]),(x[0]??0)<=.16){let P=o[0][0]-o[1][0],ee=o[0][1]-o[1][1],Se=Math.hypot(P,ee)||1;ne[0]=[o[0][0]+P/Se*Fe,o[0][1]+ee/Se*Fe]}if((x[he-1]??0)<=.16){let P=o[he-1][0]-o[he-2][0],ee=o[he-1][1]-o[he-2][1],Se=Math.hypot(P,ee)||1;ne[he-1]=[o[he-1][0]+P/Se*Fe,o[he-1][1]+ee/Se*Fe]}}let re=[];for(let P=0;P<he-1;P++){let ee=ne[P+1][0]-ne[P][0],Se=ne[P+1][1]-ne[P][1],oe=Math.hypot(ee,Se)||1;re.push([-Se/oe,ee/oe])}let fe=[],xe=[];for(let P=0;P<he;P++){let ee=x[P]??0;if((P===0||P===he-1)&&ee<=.16){fe.push([ne[P][0],ne[P][1]]);continue}let Se=(ee+W)*.5,oe,Me,Je=1;if(P===0)oe=re[0][0],Me=re[0][1];else if(P===he-1)oe=re[he-2][0],Me=re[he-2][1];else{let Ke=re[P-1],it=re[P];oe=Ke[0]+it[0],Me=Ke[1]+it[1];let ht=Math.hypot(oe,Me);if(ht<.02)oe=it[0],Me=it[1];else{oe/=ht,Me/=ht;let nt=oe*it[0]+Me*it[1];Je=Math.min(2.05,1/Math.max(.44,Math.abs(nt)))}}fe.push([ne[P][0]+oe*Se*Je,ne[P][1]+Me*Se*Je]),xe.push([ne[P][0]-oe*Se*Je,ne[P][1]-Me*Se*Je])}return[...fe,...xe.reverse()]}function be(o,x,W){x&&x.length>=2&&o.push({pts:x,widths:W})}function Te(o,x,W,{seed:Fe,step:he,depth:ne=3,jagAmp:re=.24,grow:fe=1}){let xe=oe=>{let Me=oe*fe,Je=1-Me;return[Je*Je*o[0]+2*Je*Me*x[0]+Me*Me*W[0],Je*Je*o[1]+2*Je*Me*x[1]+Me*Me*W[1]]},P=[xe(0)],ee=0;function Se(oe,Me,Je,Ke,it,ht){if(it<=0){P.push(Ke);return}ee++;let nt=.36+U(Fe*13.7+ee*7.3)*.28,ut=oe+(Me-oe)*nt,St=xe(ut),vt=Ke[0]-Je[0],gt=Ke[1]-Je[1],yt=Math.hypot(vt,gt)||1,mt=-gt/yt,wt=vt/yt,kt=it>=ne?Fe*29.3+ee*11.7:Fe*29.3+he*17.1+ee*11.7,Et=U(kt)*2-1,At=(Et>=0?1:-1)*(.32+Math.abs(Et)*.68)*yt*ht,Lt=Je[0]+vt*nt+(St[0]-(Je[0]+vt*nt))*.65+mt*At,Dt=Je[1]+gt*nt+(St[1]-(Je[1]+gt*nt))*.65+wt*At,Rt=[Lt,Dt];Se(oe,ut,Je,Rt,it-1,ht*.56),Se(ut,Me,Rt,Ke,it-1,ht*.56)}return Se(0,1,xe(0),xe(1),ne,re),P}function Z(o,x,W,Fe,he,{seed:ne,microStep:re,u:fe,depth:xe=3,jagAmp:P=.24,peakW:ee=7.4,taperStart:Se=!0,taperEnd:oe=!0,forks:Me=1,splitLoop:Je=!1}){if(fe<0||fe>=1)return;let Ke=fe<.14?1-Math.pow(1-fe/.14,2.4):1,it=fe>.7?(fe-.7)/.3:0,ht=(fe<.09?.45+.55*(fe/.09):1)*(1-it*.82);if(ht<=.1)return;let nt=Te(W,Fe,he,{seed:ne,step:re,depth:xe,jagAmp:P,grow:Ke}),ut=nt.length,St=.24+U(ne*9.1)*.32,vt=nt.map((gt,yt)=>{let mt=yt/(ut-1);if(yt===0&&Se||yt===ut-1&&oe)return 0;let wt=Math.exp(-Math.pow((mt-St)/.28,2)),kt=.35+.45*U(ne*41.3+yt*7.1),Et=(Se?Math.min(1,mt*4.2):1)*(oe?Math.pow(Math.max(0,1-mt),.85):1);return(1.2+ee*(.28+.72*wt)*kt)*Et*ht});if(fe<.24&&x.push({x:W[0],y:W[1],r:(8+ee*1.1)*(1-fe/.24)}),it>.18&&ut>=7){let gt=Math.floor(ut*(.42+U(ne*5.7)*.18)),yt=nt.slice(0,Math.max(3,gt-1)),mt=vt.slice(0,yt.length);mt[0]=0,mt[mt.length-1]=0,be(o,yt,mt);let wt=nt.slice(Math.min(ut-3,gt+1)),kt=vt.slice(ut-wt.length);kt[0]=0,kt[kt.length-1]=0,be(o,wt,kt)}else be(o,nt,vt);if(Je&&it<.2&&ut>=8){let yt=ut-3,mt=nt[2],wt=nt[yt],kt=wt[0]-mt[0],Et=wt[1]-mt[1],Ct=Math.hypot(kt,Et)||1,At=-Et/Ct,Lt=kt/Ct,Dt=U(ne*33.7)<.5?1:-1,Rt=[(mt[0]+wt[0])*.5+At*Dt*(22+U(ne*39.1)*14),(mt[1]+wt[1])*.5+Lt*Dt*(22+U(ne*39.1)*14)],Bt=Te(mt,Rt,wt,{seed:ne+77.7,step:re,depth:2,jagAmp:.22,grow:1}),ho=Bt.map((Xt,Vt)=>{let Lo=Vt/(Bt.length-1);return Vt===0||Vt===Bt.length-1?1.6*ht:(1.2+ee*.42*Math.sin(Lo*Math.PI))*ht});be(o,Bt,ho)}if(Me>0&&it<.45&&ut>=6)for(let gt=0;gt<Me;gt++){let yt=Math.min(ut-3,Math.max(2,Math.floor(ut*(.34+gt*.28)))),mt=nt[yt],wt=nt[yt-1],kt=Math.atan2(mt[1]-wt[1],mt[0]-wt[0]),Et=(gt+Math.floor(ne))%2===0?1:-1,Ct=kt+Et*(.48+U(ne*53.1+gt*7.7)*.46),At=(28+U(ne*61.3+gt*9.3)*32)*Ke,Lt=[mt[0]+Math.cos(Ct)*At,mt[1]+Math.sin(Ct)*At],Dt=[(mt[0]+Lt[0])*.5-Math.sin(Ct)*Et*12,(mt[1]+Lt[1])*.5+Math.cos(Ct)*Et*12],Rt=Te(mt,Dt,Lt,{seed:ne+41+gt*19,step:re,depth:2,jagAmp:.24,grow:1}),Bt=Rt.map((ho,Xt)=>Xt===Rt.length-1?0:Math.max(.8,ee*.4*(1-Xt/(Rt.length-1))*ht));be(o,Rt,Bt)}}function Re(o,x,W,Fe,he,ne){let re=Math.cos(Fe),fe=Math.sin(Fe),xe=-fe,P=re,ee=[[x-re*he*.55,W-fe*he*.55],[x-re*he*.08+xe*(he*.26),W-fe*he*.08+P*(he*.26)],[x+re*he*.22-xe*(he*.14),W+fe*he*.22-P*(he*.14)],[x+re*he*.6,W+fe*he*.6]];be(o,ee,[0,ne,ne*.65,0])}function te(o,x,W,{coreCol:Fe,outlineCol:he,glowCol:ne,outlineW:re},fe,xe){if(!x.length&&!W.length||xe<=.02)return;let P=(ee,Se)=>{for(let oe of x){let Me=Q(oe.pts,oe.widths,ee,Se);if(!(!Me||Me.length<3)){o.beginPath(),o.moveTo(Me[0][0],Me[0][1]);for(let Je=1;Je<Me.length;Je++)o.lineTo(Me[Je][0],Me[Je][1]);o.closePath(),o.fill()}}};if(o.save(),o.save(),fe&&(o.globalCompositeOperation="lighter"),o.globalAlpha=xe*(fe?.85:.52),o.shadowColor=ne,o.shadowBlur=fe?28:14,o.fillStyle=ne,P(re*2.2+(fe?3:1.6),fe?9:6),o.restore(),o.save(),o.globalAlpha=xe*.98,o.shadowColor=he,o.shadowBlur=fe?11:5.5,o.fillStyle=he,P(re*1.45,4.5),o.restore(),o.globalAlpha=xe,o.shadowBlur=0,o.fillStyle=Fe,P(0,0),W.length){o.save(),fe&&(o.globalCompositeOperation="lighter");for(let ee of W){let Se=o.createRadialGradient(ee.x,ee.y,.5,ee.x,ee.y,ee.r*1.45);Se.addColorStop(0,`rgba(255, 255, 255, ${.95*xe})`),Se.addColorStop(.42,ne),Se.addColorStop(1,"rgba(0, 0, 0, 0)"),o.globalAlpha=xe*(fe?.95:.72),o.fillStyle=Se,o.beginPath(),o.arc(ee.x,ee.y,ee.r*1.45,0,Math.PI*2),o.fill()}o.restore()}o.restore()}function qe(o,x,W,Fe,he,ne){if(Fe<=.02)return;let re=Math.floor(he/74),fe=[],xe=[],P=[{per:480,ph:30,p0:[x+96,W+4],ctrl:[x+128,W-68],p1:[x+188,W-144],jag:.22,w:8.2,forks:1,split:!0},{per:520,ph:210,p0:[x-88,W+58],ctrl:[x-148,W+42],p1:[x-188,W+98],jag:.23,w:7.4,forks:1,split:!1},{per:430,ph:115,p0:[x-110,W+32],ctrl:[x-160,W-28],p1:[x-102,W-110],jag:.21,w:6.2,forks:1,split:!1},{per:450,ph:300,p0:[x+62,W+74],ctrl:[x+144,W+74],p1:[x+168,W+16],jag:.22,w:6,forks:1,split:!1}];for(let ee=0;ee<P.length;ee++){let Se=P[ee],oe=Math.floor((he+Se.ph)/Se.per),Me=(he+Se.ph)%Se.per/Se.per,Je=(ee+1)*19.7+oe*7.3,Ke=(U(Je+1.1)-.5)*32,it=(U(Je+2.3)-.5)*32,ht=(U(Je+3.7)-.5)*28,nt=(U(Je+4.9)-.5)*28;Z(fe,xe,Se.p0,[Se.ctrl[0]+ht,Se.ctrl[1]+nt],[Se.p1[0]+Ke,Se.p1[1]+it],{seed:Je,microStep:re,u:Me,depth:3,jagAmp:Se.jag,peakW:Se.w,forks:Se.forks,splitLoop:Se.split})}Re(fe,x+158+(U(re*3.1)-.5)*22,W-64+(U(re*5.3)-.5)*18,-.7,22,3),Re(fe,x-156+(U(re*7.1)-.5)*20,W+14+(U(re*9.3)-.5)*22,2.2,20,2.8),te(o,fe,xe,{coreCol:"#ffffff",outlineCol:ne?"#dc54ff":"#9420ff",glowCol:ne?"#b82eff":"#b83eff",outlineW:ne?3.2:2.6},ne,Fe)}function De(o,x,W,Fe,he,ne){let re=Fe<.08?Fe/.08:1-Math.pow(Math.max(0,(Fe-.56)/.44),1.6);if(re<=.02)return;let fe=1-Math.pow(1-Math.min(1,Fe*1.45),3),xe=[{y:W-8,rx:76+fe*72,ry:20+fe*19,w:4.8},{y:W+36,rx:96+fe*96,ry:25+fe*25,w:6.2}],P=ne==="back"?Math.PI:0,ee=ne==="back"?Math.PI*2:Math.PI,Se=ne==="back"?Math.PI-.05:-.05,oe=ne==="back"?Math.PI*2+.05:Math.PI+.05;o.save(),o.globalAlpha=re;for(let Me of xe)he?(o.save(),o.globalCompositeOperation="lighter",o.shadowColor="#ffffff",o.shadowBlur=18,o.lineCap="round",o.strokeStyle="rgba(214, 244, 255, 0.86)",o.lineWidth=Me.w*1.55,o.beginPath(),o.ellipse(x,Me.y,Me.rx,Me.ry,0,Se,oe),o.stroke(),o.restore()):(o.lineCap="butt",o.strokeStyle="#181224",o.lineWidth=Me.w+2.8,o.beginPath(),o.ellipse(x,Me.y,Me.rx,Me.ry,0,P,ee),o.stroke()),o.lineCap="round",o.strokeStyle="#ffffff",o.lineWidth=Me.w,o.beginPath(),o.ellipse(x,Me.y,Me.rx,Me.ry,0,Se,oe),o.stroke();o.restore()}function a(o,x,W,Fe,he){let ne=Fe<.06?Fe/.06:1-Math.pow(Math.max(0,(Fe-.62)/.38),1.65);if(ne<=.02)return;let re=.42+.72*(1-Math.pow(1-Math.min(1,Fe*1.5),2.8)),fe=-Fe*10;o.save(),o.globalAlpha=ne,o.fillStyle=he?"#080912":"#16111e";for(let P of y){let ee=x+P.ox*re,Se=W+16+P.oy*re+fe,oe=P.r*re+3.2;o.beginPath(),o.arc(ee,Se,oe,0,Math.PI*2),o.fill()}o.fillStyle=he?"#2a2d3e":"#70685d";for(let P of y){let ee=x+P.ox*re,Se=W+16+P.oy*re+fe,oe=P.r*re;o.beginPath(),o.arc(ee,Se,oe,0,Math.PI*2),o.fill()}o.fillStyle=he?"#64687a":"#cfc5ad";for(let P of y){if(P.tier===0)continue;let ee=x+P.ox*re,Se=W+12+P.oy*re+fe,oe=P.r*re*.94;o.beginPath(),o.arc(ee,Se,oe,0,Math.PI*2),o.fill()}o.fillStyle=he?"#eae2d2":"#f7f2df";for(let P of y){if(P.tier<1)continue;let ee=x+P.ox*re*.94,Se=W+(P.tier===2?7:10)+P.oy*re*.92+fe,oe=P.r*re*(P.tier===2?.86:.62);o.beginPath(),o.arc(ee,Se,oe,0,Math.PI*2),o.fill()}let xe=o.createRadialGradient(x,W+4+fe,6,x,W+4+fe,62*re);xe.addColorStop(0,"rgba(255, 42, 86, 0.36)"),xe.addColorStop(1,"rgba(255, 42, 86, 0)"),o.fillStyle=xe,o.beginPath(),o.arc(x,W+4+fe,62*re,0,Math.PI*2),o.fill(),o.strokeStyle=he?"#161826":"#241d28",o.lineWidth=2,o.lineCap="round";for(let P=5;P<y.length;P++){let ee=y[P],Se=x+ee.ox*re,oe=W+14+ee.oy*re+fe,Me=ee.r*re*.78,Je=ee.ox<0?.35:1.75;o.beginPath(),o.arc(Se,oe,Me,Je,Je+1.05),o.stroke()}o.restore()}function M(o,x,W,Fe,he){let ne=Fe<.05?Fe/.05:1-Math.pow(Math.max(0,(Fe-.5)/.5),1.45);if(ne<=.02)return;let fe=224*Math.min(1,Fe*4.5)*(1-Math.max(0,Fe-.55)*.3),xe=42*(1-Fe*.28)*(.82+.18*Math.sin(Fe*46)),P=W+32,ee=P-fe;o.save(),o.globalAlpha=ne,he&&(o.globalCompositeOperation="lighter");let Se=o.createRadialGradient(x,P-fe*.52,8,x,P-fe*.52,108);Se.addColorStop(0,"rgba(255, 24, 68, 0.56)"),Se.addColorStop(.55,"rgba(255, 20, 62, 0.18)"),Se.addColorStop(1,"rgba(255, 20, 62, 0)"),o.fillStyle=Se,o.beginPath(),o.arc(x,P-fe*.52,108,0,Math.PI*2),o.fill();let oe=(it,ht)=>{let nt=xe*it*.5;o.fillStyle=ht,o.beginPath(),o.moveTo(x,ee),o.quadraticCurveTo(x+nt*.72,P-fe*.42,x+nt,P),o.lineTo(x-nt,P),o.quadraticCurveTo(x-nt*.72,P-fe*.42,x,ee),o.closePath(),o.fill()};oe(1.48,"rgba(255, 24, 72, 0.40)"),oe(1.06,"#ff1848"),oe(.62,"#ff7c9c"),oe(.36,"#ffffff"),o.fillStyle="#ff2a58";for(let it=-1;it<=1;it+=2){let ht=x+it*(xe*.42),nt=fe*(.42+.1*Math.sin(Fe*38+it));o.beginPath(),o.moveTo(ht,P),o.quadraticCurveTo(ht+it*10,P-nt*.5,ht+it*4,P-nt),o.quadraticCurveTo(ht+it*2,P-nt*.45,ht-it*4,P),o.closePath(),o.fill()}let Me=ee+fe*.25,Je=104*ne,Ke=38*ne;o.fillStyle="rgba(255, 110, 148, 0.45)",o.beginPath(),o.moveTo(x-Je*1.15,Me),o.quadraticCurveTo(x,Me-8,x+Je*1.15,Me),o.quadraticCurveTo(x,Me+8,x-Je*1.15,Me),o.closePath(),o.fill(),o.fillStyle="#ffffff",o.beginPath(),o.moveTo(x-Je,Me),o.quadraticCurveTo(x,Me-4.5,x+Je,Me),o.quadraticCurveTo(x,Me+4.5,x-Je,Me),o.closePath(),o.fill(),o.beginPath(),o.moveTo(x,Me-Ke),o.quadraticCurveTo(x+4,Me,x,Me+Ke),o.quadraticCurveTo(x-4,Me,x,Me-Ke),o.closePath(),o.fill(),o.restore()}function N(o,x,W,Fe,he,ne,re="back"){if(Fe<=.02)return;let fe=Math.floor(he/70),xe=[],P=[];if(re==="back"){let ee=[{per:480,ph:25,p0:[x+76,W-10],ctrl:[x+150,W-22],p1:[x+216,W-114],jag:.22,w:8.6,forks:2,split:!0},{per:500,ph:190,p0:[x-76,W+10],ctrl:[x-150,W+24],p1:[x-216,W+112],jag:.22,w:8.4,forks:2,split:!0},{per:420,ph:110,p0:[x-48,W-24],ctrl:[x-144,W-60],p1:[x-196,W-42],jag:.19,w:6.4,forks:1,split:!1},{per:440,ph:270,p0:[x+102,W+0],ctrl:[x+166,W-18],p1:[x+188,W-68],jag:.21,w:5.8,forks:1,split:!1}];for(let Se=0;Se<ee.length;Se++){let oe=ee[Se],Me=Math.floor((he+oe.ph)/oe.per),Je=(he+oe.ph)%oe.per/oe.per,Ke=(Se+11)*23.1+Me*9.7,it=(U(Ke+1.1)-.5)*34,ht=(U(Ke+2.3)-.5)*30,nt=(U(Ke+3.7)-.5)*30,ut=(U(Ke+4.9)-.5)*26;Z(xe,P,oe.p0,[oe.ctrl[0]+nt,oe.ctrl[1]+ut],[oe.p1[0]+it,oe.p1[1]+ht],{seed:Ke,microStep:fe,u:Je,depth:3,jagAmp:oe.jag,peakW:oe.w,forks:oe.forks,splitLoop:oe.split})}Re(xe,x+174+(U(fe*4.1)-.5)*24,W-36+(U(fe*6.3)-.5)*22,-.6,22,3),Re(xe,x-172+(U(fe*8.1)-.5)*24,W+32+(U(fe*10.3)-.5)*22,2.4,21,2.8),Re(xe,x-142+(U(fe*12.1)-.5)*22,W-64+(U(fe*14.3)-.5)*18,-2.5,17,2.4)}else{let ee=[{per:340,ph:60,p0:[x-72,W-29],ctrl:[x+2,W-58],p1:[x+76,W-28],jag:.16,w:3},{per:310,ph:195,p0:[x-102,W-18],ctrl:[x-134,W+4],p1:[x-98,W+24],jag:.16,w:2.8}];for(let Se=0;Se<ee.length;Se++){let oe=ee[Se],Me=Math.floor((he+oe.ph)/oe.per),Je=(he+oe.ph)%oe.per/oe.per,Ke=(Se+31)*29.3+Me*11.1;Z(xe,P,oe.p0,[oe.ctrl[0]+(U(Ke+1.5)-.5)*14,oe.ctrl[1]+(U(Ke+2.7)-.5)*12],oe.p1,{seed:Ke,microStep:fe,u:Je,depth:2,jagAmp:oe.jag,peakW:oe.w,forks:0,splitLoop:!1})}}te(o,xe,P,{coreCol:"#ffffff",outlineCol:ne?"#20f2ff":"#00b4ea",glowCol:ne?"#00d4ff":"#18deff",outlineW:re==="back"?ne?3.2:2.6:ne?2.2:1.9},ne,Fe)}function se(o,x,W,Fe,he){for(let ne of o){let re=ne.pts,fe=ne.widths;for(let xe=0;xe<re.length-1;xe++){if(he.length>=96)return;he.push({ax:re[xe][0]-x,ay:re[xe][1]-W,bx:re[xe+1][0]-x,by:re[xe+1][1]-W,wA:fe[xe]??0,wB:fe[xe+1]??0,inten:1,layer:Fe})}}}function ye(o,x,W,Fe){let he=[],ne=[],re=fe=>{for(let xe of fe){if(ne.length>=16)break;ne.push({x:xe.x-o,y:xe.y-x,r:xe.r,inten:1})}};if(Fe){let fe=Math.floor(W/74),xe=[],P=[],ee=[{per:480,ph:30,p0:[o+96,x+4],ctrl:[o+128,x-68],p1:[o+188,x-144],jag:.22,w:6.2,forks:1,split:!0},{per:520,ph:210,p0:[o-88,x+58],ctrl:[o-148,x+42],p1:[o-188,x+98],jag:.23,w:5.8,forks:1,split:!1},{per:430,ph:115,p0:[o-110,x+32],ctrl:[o-160,x-28],p1:[o-102,x-110],jag:.21,w:4.8,forks:1,split:!1},{per:450,ph:300,p0:[o+62,x+74],ctrl:[o+144,x+74],p1:[o+168,x+16],jag:.22,w:4.6,forks:1,split:!1}];for(let Se=0;Se<ee.length;Se++){let oe=ee[Se],Me=Math.floor((W+oe.ph)/oe.per),Je=(W+oe.ph)%oe.per/oe.per,Ke=(Se+1)*19.7+Me*7.3;Z(xe,P,oe.p0,[oe.ctrl[0]+(U(Ke+3.7)-.5)*28,oe.ctrl[1]+(U(Ke+4.9)-.5)*28],[oe.p1[0]+(U(Ke+1.1)-.5)*32,oe.p1[1]+(U(Ke+2.3)-.5)*32],{seed:Ke,microStep:fe,u:Je,depth:3,jagAmp:oe.jag,peakW:oe.w,forks:oe.forks,splitLoop:oe.split})}Re(xe,o+158+(U(fe*3.1)-.5)*22,x-64+(U(fe*5.3)-.5)*18,-.7,20,2.4),Re(xe,o-156+(U(fe*7.1)-.5)*20,x+14+(U(fe*9.3)-.5)*22,2.2,18,2.2),se(xe,o,x,0,he),re(P)}else{let fe=Math.floor(W/70),xe=[],P=[],ee=[{per:480,ph:25,p0:[o+76,x-10],ctrl:[o+150,x-22],p1:[o+216,x-114],jag:.22,w:6.4,forks:2,split:!0},{per:500,ph:190,p0:[o-76,x+10],ctrl:[o-150,x+24],p1:[o-216,x+112],jag:.22,w:6.2,forks:2,split:!0},{per:420,ph:110,p0:[o-48,x-24],ctrl:[o-144,x-60],p1:[o-196,x-42],jag:.19,w:5,forks:1,split:!1},{per:440,ph:270,p0:[o+102,x+0],ctrl:[o+166,x-18],p1:[o+188,x-68],jag:.21,w:4.6,forks:1,split:!1}];for(let Je=0;Je<ee.length;Je++){let Ke=ee[Je],it=Math.floor((W+Ke.ph)/Ke.per),ht=(W+Ke.ph)%Ke.per/Ke.per,nt=(Je+11)*23.1+it*9.7;Z(xe,P,Ke.p0,[Ke.ctrl[0]+(U(nt+3.7)-.5)*30,Ke.ctrl[1]+(U(nt+4.9)-.5)*26],[Ke.p1[0]+(U(nt+1.1)-.5)*34,Ke.p1[1]+(U(nt+2.3)-.5)*30],{seed:nt,microStep:fe,u:ht,depth:3,jagAmp:Ke.jag,peakW:Ke.w,forks:Ke.forks,splitLoop:Ke.split})}Re(xe,o+174+(U(fe*4.1)-.5)*24,x-36+(U(fe*6.3)-.5)*22,-.6,20,2.4),Re(xe,o-172+(U(fe*8.1)-.5)*24,x+32+(U(fe*10.3)-.5)*22,2.4,19,2.2),se(xe,o,x,0,he),re(P);let Se=[],oe=[],Me=[{per:340,ph:60,p0:[o-72,x-29],ctrl:[o+2,x-58],p1:[o+76,x-28],jag:.16,w:2.6},{per:310,ph:195,p0:[o-102,x-18],ctrl:[o-134,x+4],p1:[o-98,x+24],jag:.16,w:2.4}];for(let Je=0;Je<Me.length;Je++){let Ke=Me[Je],it=Math.floor((W+Ke.ph)/Ke.per),ht=(W+Ke.ph)%Ke.per/Ke.per,nt=(Je+31)*29.3+it*11.1;Z(Se,oe,Ke.p0,[Ke.ctrl[0]+(U(nt+1.5)-.5)*14,Ke.ctrl[1]+(U(nt+2.7)-.5)*12],Ke.p1,{seed:nt,microStep:fe,u:ht,depth:2,jagAmp:Ke.jag,peakW:Ke.w,forks:0,splitLoop:!1})}se(Se,o,x,1,he),re(oe)}return{segs:he,glFlares:ne}}function K(o,x,W){let Fe=.88+.18*Math.sin(W*38),he=(3.4+W*1.8)*Fe,ne=(3+W*2)*Fe;for(let re=0;re<5;re++){let fe=h[re],xe=h[(re+1)%5],P=Math.max(0,Math.min(1,(W-re*.065)/.22));if(P>.01&&o.length<96){let ee=fe.x+(xe.x-fe.x)*P,Se=fe.y+(xe.y-fe.y)*P;o.push({ax:fe.x,ay:fe.y,bx:ee,by:Se,wA:he,wB:he*(.85+.15*P),inten:1.22,layer:2}),P<.99&&x.length<16&&x.push({x:ee,y:Se,r:10,inten:1.2})}}for(let re=0;re<5;re++){let fe=h[re],xe=h[(re+2)%5],P=Math.max(0,Math.min(1,(W-.34-re*.05)/.26));if(P>.01&&o.length<96){let ee=fe.x+(xe.x-fe.x)*P,Se=fe.y+(xe.y-fe.y)*P;o.push({ax:fe.x,ay:fe.y,bx:ee,by:Se,wA:ne,wB:ne*(.85+.15*P),inten:1.3,layer:2})}}for(let re=0;re<5;re++)x.length<16&&x.push({x:h[re].x,y:h[re].y,r:10+W*6,inten:1.05+W*.45});if(W>.45&&x.length<16){let re=(W-.45)/.55;x.push({x:0,y:0,r:12+re*18,inten:1.05+re*1.25})}}function de(o,x,W,Fe,he,ne,re){if(ae==="verified"&&Le>.6)return;let fe=Fe*.001,xe=ae==="rest"||ae==="hover"||ae==="lock",P=re>=0?Math.max(0,1-re*5.2):0,ee=xe?1:P;if(!(ee<=.02)){o.save();for(let Se=0;Se<5;Se++){let oe=h[Se],Me=Math.max(ve[Se],ne>=0?1:0,P),Je=(.26+.74*Me)*ee,Ke=.88+.18*Me+(ne>=0?Math.sin(ne*28+Se)*.05:0),it=x+oe.x,ht=W+oe.y,nt=Se%2===0?1:-1;o.save(),o.translate(it,ht),o.scale(Ke,Ke),o.globalAlpha=Je,o.fillStyle=he?Me>.15?"rgba(26, 12, 48, 0.86)":"rgba(18, 16, 36, 0.55)":Me>.15?"rgba(22, 12, 40, 0.90)":"rgba(28, 22, 48, 0.12)",o.beginPath(),o.arc(0,0,19.5,0,Math.PI*2),o.fill();let ut=i();o.save(),o.rotate(fe*(.9+Me*1.9)*nt+Se*.8),o.strokeStyle=Me>.15?he?ut.hex.light:ut.hex.pri:he?ut.crystal.lineD:ut.crystal.lineL,o.lineWidth=Me>.15?2.2:1.5;for(let St=0;St<4;St++){let vt=St*(Math.PI*.5)+.14,gt=vt+Math.PI*.34;o.beginPath(),o.arc(0,0,21.5,vt,gt),o.stroke()}for(let St=0;St<4;St++){let vt=St*(Math.PI*.5);o.beginPath(),o.moveTo(Math.cos(vt)*18.5,Math.sin(vt)*18.5),o.lineTo(Math.cos(vt)*25,Math.sin(vt)*25),o.stroke()}o.restore(),o.save(),o.rotate(-fe*(.7+Me*1.3)*nt+Math.PI*.25),o.strokeStyle=Me>.15?"#ffffff":he?ut.crystal.innerD:ut.crystal.innerL,o.lineWidth=Me>.15?1.5:1.1,o.strokeRect(-11.5,-11.5,23,23),o.restore(),o.font="900 17px 'Noto Sans CJK JP Black', 'Noto Sans CJK JP', 'Noto Sans JP', sans-serif",o.textAlign="center",o.textBaseline="middle",Me>.15?(o.shadowColor=ut.hex.pri,o.shadowBlur=he?14:6,o.fillStyle="#ffffff"):o.fillStyle=he?ut.crystal.runeD:ut.crystal.runeL,o.fillText(oe.kanji,0,1),o.restore()}o.restore()}}let Pe=["\u5C01","\u932C","\u9663","\u7114","\u865A","\u6676","\u8EE2","\u5370","\u74B0","\u7D50","\u6D44","\u8F1D","\u9B54","\u8853","\u6838","\u7D0B"];function _e(o,x,W,Fe,he,ne){if(ne<0||ne>=1)return;let re=Fe*.001,fe=1-Math.pow(1-Math.min(1,ne/.24),3),xe=ne>.72?Math.max(0,1-(ne-.72)/.28):1,P=(.42+.61*fe)*(.62+.38*xe),ee=Math.min(1,ne/.06)*Math.min(1,(1-ne)/.18);if(ee<=.01)return;o.save(),o.translate(x,W),o.scale(P,P),o.globalAlpha=ee;let Se=i().crystal;o.save(),o.rotate(re*.36),o.strokeStyle=he?Se.runeD:"rgba(255, 250, 255, 0.88)",o.lineWidth=1.4,o.beginPath(),o.arc(0,0,102,0,Math.PI*2),o.stroke(),o.beginPath(),o.arc(0,0,84,0,Math.PI*2),o.stroke(),o.strokeStyle=he?Se.lineD:"rgba(255, 240, 255, 0.65)",o.lineWidth=1.1;for(let oe=0;oe<32;oe++){let Me=oe/32*Math.PI*2,Je=oe%2===0?102:103.5,Ke=oe%2===0?108:106;o.beginPath(),o.moveTo(Math.cos(Me)*Je,Math.sin(Me)*Je),o.lineTo(Math.cos(Me)*Ke,Math.sin(Me)*Ke),o.stroke()}o.font="800 9.5px 'Noto Sans CJK JP', 'Noto Sans JP', sans-serif",o.textAlign="center",o.textBaseline="middle",o.fillStyle=he?Se.runeD:"rgba(255, 252, 255, 0.94)";for(let oe=0;oe<Pe.length;oe++){let Me=oe/Pe.length*Math.PI*2;o.save(),o.rotate(Me+Math.PI*.5),o.translate(0,-93),o.fillText(Pe[oe],0,0),o.restore()}o.restore(),o.save(),o.rotate(-re*.58),o.strokeStyle=he?Se.runeD:"rgba(255, 248, 255, 0.88)",o.lineWidth=1.35;for(let oe=0;oe<3;oe++)o.save(),o.rotate(oe*Math.PI/3),o.beginPath(),o.ellipse(0,0,74,52,0,0,Math.PI*2),o.stroke(),o.restore();if(o.restore(),!Ve.ok){let oe=Math.min(1,Math.max(0,(ne-.05)/.22)),Me=oe<1?1-Math.pow(1-oe,3)+Math.sin(oe*Math.PI)*.14:1,Je=ne>.78?Math.max(.25,1-(ne-.78)/.22):1,Ke=Me*Je,it=Math.sin(re*5.2)*3.4;if(Ke>.04){o.save(),o.translate(0,it),o.scale(Ke,Ke);let ht=i().crystal;o.beginPath(),o.moveTo(0,-47),o.lineTo(25,-15),o.lineTo(20,18),o.lineTo(0,47),o.lineTo(-20,18),o.lineTo(-25,-15),o.closePath(),o.fillStyle=he?ht.f1D:ht.f1L,o.fill(),o.strokeStyle=he?"#ffffff":"#18082e",o.lineWidth=2,o.stroke(),o.restore()}}o.restore()}function ze(o,x,W,Fe,he,ne){if(ne<=.02)return;let re=Fe*.001,fe=.86+.14*Math.min(1,ne*1.15),xe=i().crystal;o.save(),o.translate(x,W),o.scale(fe,fe),o.globalAlpha=ne,o.save(),o.rotate(re*.14),o.strokeStyle=he?xe.lineD:xe.lineL,o.lineWidth=1.25,o.beginPath(),o.arc(0,0,108,0,Math.PI*2),o.stroke(),o.beginPath(),o.arc(0,0,92,0,Math.PI*2),o.stroke(),o.font="700 8.5px 'Noto Sans CJK JP', 'Noto Sans JP', sans-serif",o.textAlign="center",o.textBaseline="middle",o.fillStyle=he?xe.runeD:xe.runeL;for(let P=0;P<Pe.length;P++){let ee=P/Pe.length*Math.PI*2;o.save(),o.rotate(ee+Math.PI*.5),o.translate(0,-100),o.fillText(Pe[P],0,0),o.restore()}o.restore(),o.save(),o.rotate(-re*.19),o.strokeStyle=he?xe.innerD:xe.innerL,o.lineWidth=1,o.beginPath(),o.arc(0,0,82,0,Math.PI*2),o.stroke(),o.setLineDash([4,6]),o.beginPath(),o.arc(0,0,72,0,Math.PI*2),o.stroke(),o.setLineDash([]),o.fillStyle=he?xe.nodeD:xe.nodeL;for(let P=0;P<6;P++){let ee=P/6*Math.PI*2,Se=Math.cos(ee)*108,oe=Math.sin(ee)*108;o.save(),o.translate(Se,oe),o.rotate(ee+Math.PI*.25),o.fillRect(-2.4,-2.4,4.8,4.8),o.restore()}o.restore(),o.restore()}function V(){C.style.setProperty("--fx",`${ue.x.toFixed(1)}px`),C.style.setProperty("--fy",`${ue.y.toFixed(1)}px`),C.style.setProperty("--frot",`${ue.rot.toFixed(1)}deg`),C.style.setProperty("--fsc",ue.sc.toFixed(3))}ce.addPersistent((o,x,W)=>{let Fe=x*.001,[he,ne]=H();if(d>=0){let P=Math.min(1,(x-d)/je),ee=P<.5?4*P*P*P:1-Math.pow(-2*P+2,3)/2,Se=Math.sin(P*Math.PI)*-28;ue.x=Ee.x+(0-Ee.x)*ee,ue.y=Ee.y+(-4-Ee.y)*ee+Se,ue.rot=Ee.rot+(5-Ee.rot)*ee,ue.sc=1+Math.sin(P*Math.PI)*.06,V(),O&&(O.style.setProperty("--cx",`${(ue.x+12).toFixed(1)}px`),O.style.setProperty("--cy",`${(ue.y+18).toFixed(1)}px`)),P>=1&&(d=-1)}else if(!rt&&ae==="rest"){let P=Math.sin(Fe*2.8)*3.2;ue.x+=(st.x-ue.x)*.18,ue.y+=(st.y+P-ue.y)*.18,ue.rot+=(st.rot-ue.rot)*.18,ue.sc+=(1-ue.sc)*.18,V()}else if(!rt&&ae==="hover"){let P=Math.sin(Fe*4.2)*4;ue.x+=(0-ue.x)*.18,ue.y+=(-6+P-ue.y)*.18,ue.rot+=(5-ue.rot)*.18,ue.sc+=(1.03-ue.sc)*.18,V(),O&&O.classList.contains("show")&&(O.style.setProperty("--cx",`${(ue.x+12).toFixed(1)}px`),O.style.setProperty("--cy",`${(ue.y+18).toFixed(1)}px`))}let re=-1;if(j>=0){re=Math.min(1,(x-j)/S);let P=(1-re)*3.8;ue.x=Math.sin(x*.09)*P,ue.y=-2+Math.cos(x*.11)*P-re*14,ue.rot=Math.sin(x*.07)*5*(1-re),ue.sc=Math.max(.35,1.04-re*.62),V();let ee=Math.max(0,1-Math.pow(Math.max(0,(re-.22)/.72),1.4));C.style.opacity=ee.toFixed(3),C.style.filter=`brightness(${(1.2+re*1.8).toFixed(2)}) blur(${(re*2.2).toFixed(1)}px)`}let fe=q>=0?(x-q)*.001:0;for(let P=0;P<5;P++){let ee=0;ae==="lock"?ee=1:ae==="hover"&&(ee=fe>=h[P].delay?1:0,ee>.5&&!Ie[P]&&(Ie[P]=!0,Ae.ring(he+h[P].x,ne+h[P].y,{r0:10,r1:36,dur:260,color:"#f0b8ff",outerColor:"#9c28ff",width:3.4}))),ve[P]+=(ee-ve[P])*(ee>ve[P]?.26:.16)}ot+=((ae==="hover"?1:0)-ot)*.16,Le+=((ae==="verified"?1:0)-Le)*.14;let xe=-1;if(F>=0&&(xe=(x-F)/J,xe>=1&&(F=-1,xe=-1)),Le>.02&&ze(o,he,ne,x,W,Le),Ve.ok){let P=i(),ee=ot>.02&&Le<.5||re>=0,Se=[],oe=[],Me=W?{core:P.hot,out:P.sec,glow:P.pri}:{core:[1,1,1],out:P.pri,glow:P.sec};ee&&({segs:Se,glFlares:oe}=ye(he,ne,x,!0),re>=0&&K(Se,oe,re)),R.dropMouse[0]+=(R.dropTarget[0]-R.dropMouse[0])*.14,R.dropMouse[1]+=(R.dropTarget[1]-R.dropMouse[1])*.14,Ve.render({timeSec:Fe,dark:W,hoverA:ot,lockU:re,impactU:xe,verifyA:Le,glyphs:ve,segments:Se,flares:oe,boltColors:Me,el:P,mouse:R.dropMouse})}xe>=0&&xe<1&&_e(o,he,ne,x,W,xe)}),Ae.addPersistent((o,x,W)=>{let Fe=x*.001,[he,ne]=H(),re=j>=0?Math.min(1,(x-j)/S):-1,fe=F>=0?(x-F)/J:-1,xe=i();de(o,he,ne,x,W,re,fe);let P=Math.max(ot,re>=0?1:0);if(P>.03)for(let ee of w){let Se=Math.sin(Fe*3.8+ee.ph)*7;m(o,he+ee.x,ne+ee.y+Se,ee.sz,ee.rot+Math.sin(Fe*2.4+ee.ph)*.18,xe.hex.cubeRim,W,P)}});function Ge(){Oe.forEach(o=>clearTimeout(o)),Oe=[]}function He(){We.forEach(o=>clearTimeout(o)),We=[]}function Xe(){He(),Ge()}function Ye(o="build-v2.zip"){if(ae==="hover")return;Ge(),ae="hover",q=performance.now(),j=-1,F=-1;for(let he=0;he<5;he++)Ie[he]=!1;E(1),g&&(g.textContent=o),A.classList.remove("hidden","locking"),A.classList.add("hover"),C.classList.remove("dissolving","gone"),C.style.opacity="",C.style.filter="",B.classList.remove("show"),pe(c,1600),u.dropHover();let[x,W]=H(),Fe=i().sfx;I("\u30B4\u30B4\u30B4\u30C3!",{x:x-108,y:W-94,palette:Fe,size:28,tilt:-11,tremble:1.8,zIndex:20}),Ce.textContent="01 PENTAGON GLYPHS IGNITED \u2014 Release inside the dropbox to connect the purple lasers!",G("Pentagon glyphs awakened around dropbox")}function lt(o="build-v2.zip",x="4.2 MB",W=1650){Ge(),ae="lock",d=-1,rt=!1,j=performance.now(),F=-1,E(2),O&&O.classList.remove("show"),g&&(g.textContent=o),$&&($.textContent=o),X&&(X.textContent=`\xB7 ${x}`),A.classList.remove("hover","hidden"),A.classList.add("locking"),C.classList.remove("dragging","gone"),C.classList.add("dissolving"),B.classList.remove("show"),pe(c,1800),_(n,5,320),u.crackle(1.8);let[Fe,he]=H(),ne=i().sfx;I("\u9023\u6210!!",{x:Fe+92,y:he-108,palette:ne,size:29,tilt:-9,tremble:2.2,zIndex:20}),Ce.textContent="02 PENTAGON LASER SEAL \u2014 Purple laser lines locking & dissolving file into arcane flame!",G("Pentagon lasers connecting and dissolving file"),Oe.push(setTimeout(()=>{tt(o,x,W)},S))}function tt(o="build-v2.zip",x="4.2 MB",W=1650){Ge(),ae="impact",j=-1,q=-1,E(2),$&&($.textContent=o),X&&(X.textContent=`\xB7 ${x}`),A.classList.remove("hover","locking"),A.classList.add("hidden"),C.classList.remove("dragging","dissolving"),C.classList.add("gone"),C.style.opacity="",C.style.filter="",B.classList.remove("show"),F=performance.now(),pe(c,1800),_(n,7,260),u.dropImpact();let[Fe,he]=H(),ne=i().sfx;I("\u932C\u6210!!",{x:Fe+104,y:he-114,palette:ne,size:34,tilt:-7,tremble:1.8,zIndex:20}),Ce.textContent="02 ALCHEMY FORGE \u2014 Lotus spellfire & concentric rune rings transmuting file into an amethyst relic!",G("Alchemy forge transmuting file into amethyst relic"),W>0&&Oe.push(setTimeout(()=>ke(),W))}function ke(){Ge(),ae="verified",j=-1,q=-1,E(3),O&&O.classList.remove("show"),A.classList.add("hidden"),A.classList.remove("hover","locking"),C.classList.remove("dragging","dissolving"),C.classList.add("gone"),C.style.opacity="",C.style.filter="",B.classList.add("show"),pe(c,1100),u.dropVerify();let[o,x]=H(),W=i();Ae.ring(o,x,{r0:26,r1:122,dur:420,color:W.hex.ring,outerColor:W.hex.ringOut,width:4.5,aspect:.72}),I("\u5B8C\u4E86!!",{x:o+104,y:x+72,palette:W.sfx,size:30,tilt:-7,tremble:1,zIndex:20}),Ce.textContent="03 VERIFIED RELIC \u2014 Sealed with amethyst pentagon crest & rotating hairline rune rings. Click pill to re-arm.",G("File transmuted and verified")}function Ne(){Xe(),ae="rest",ot=0,q=-1,j=-1,F=-1,Le=0,rt=!1,d=-1;for(let o=0;o<5;o++)ve[o]=0,Ie[o]=!1;ue={x:Ee.x,y:Ee.y,rot:Ee.rot,sc:1},st={x:Ee.x,y:Ee.y,rot:Ee.rot},V(),I(null),E(0),O&&(O.classList.remove("show"),O.style.setProperty("--cx",`${(Ee.x+12).toFixed(1)}px`),O.style.setProperty("--cy",`${(Ee.y+18).toFixed(1)}px`)),A.classList.remove("hover","locking","hidden"),C.classList.remove("dragging","dissolving","gone"),C.style.opacity="",C.style.filter="",B.classList.remove("show"),Ce.textContent="Grab build-v2.zip and drag it over the dropbox to ignite the pentagon glyphs, then release to cast!"}function Qe(){Ne(),We.push(setTimeout(()=>{O&&O.classList.add("show"),C.classList.add("dragging"),d=performance.now()},250)),We.push(setTimeout(()=>{Ye("build-v2.zip")},500)),We.push(setTimeout(()=>{lt("build-v2.zip","4.2 MB",1670)},1850))}function Be(o,x){return Math.abs(o)<136&&Math.abs(x)<96}C.addEventListener("pointerdown",o=>{if(ae==="lock"||ae==="impact"||ae==="verified")return;o.preventDefault(),He(),d=-1,O&&O.classList.remove("show"),rt=!0,C.classList.add("dragging");try{C.setPointerCapture(o.pointerId)}catch{}let W=D.getBoundingClientRect().width/(D.offsetWidth||260);at={x:o.clientX,y:o.clientY,fx:ue.x,fy:ue.y,scale:W||1}}),C.addEventListener("pointermove",o=>{if(!rt)return;let x=at.scale||1,W=at.fx+(o.clientX-at.x)/x,Fe=at.fy+(o.clientY-at.y)/x,he=W-ue.x;if(ue.x=Math.max(-240,Math.min(240,W)),ue.y=Math.max(-190,Math.min(180,Fe)),ue.rot=Math.max(-20,Math.min(20,he*1.4)),ue.sc=1.06,V(),Be(ue.x,ue.y))ae!=="hover"&&Ye("build-v2.zip");else if(ae==="hover"){ae="rest",q=-1,E(0),I(null),A.classList.remove("hover");for(let ne=0;ne<5;ne++)Ie[ne]=!1;Ce.textContent="Drag build-v2.zip back over the dropbox to light up the pentagon glyphs!"}});let et=o=>{if(rt){rt=!1,C.classList.remove("dragging");try{C.releasePointerCapture(o.pointerId)}catch{}Be(ue.x,ue.y)?lt("build-v2.zip","4.2 MB",1650):(ae="rest",q=-1,E(0),I(null),A.classList.remove("hover"),st={x:Ee.x,y:Ee.y,rot:Ee.rot})}};C.addEventListener("pointerup",et),C.addEventListener("pointercancel",et),A.addEventListener("dragenter",o=>{o.preventDefault(),He(),ae==="rest"&&(ue={x:0,y:-6,rot:5,sc:1.03},V(),Ye("upload.zip"))}),A.addEventListener("dragover",o=>{o.preventDefault()}),A.addEventListener("dragleave",o=>{!A.contains(o.relatedTarget)&&ae==="hover"&&Ne()}),A.addEventListener("drop",o=>{o.preventDefault(),He(),pt(o.dataTransfer?.files)});let Ze=Object.assign(s.createElement("input"),{type:"file",hidden:!0,tabIndex:-1});we.append(Ze);let ct=()=>{Ze.multiple=e.host.hasAttribute("multiple"),Ze.accept=e.host.getAttribute("accept")||""};Ze.addEventListener("change",()=>{pt(Ze.files),Ze.value=""});function pt(o){let x=o?.[0],W=x?x.name:"build-v2.zip",Fe=x?`${Math.max(.1,x.size/1e6).toFixed(1)} MB`:"4.2 MB";lt(W,Fe,1650),o?.length&&(e.host.files=o,e.host.dispatchEvent(new CustomEvent("aura-files",{detail:o,bubbles:!0,composed:!0})))}A.addEventListener("click",()=>{if(He(),!e.host.hasAttribute("demo")){ae==="rest"&&(ct(),Ze.click());return}ae==="rest"?Qe():ae==="hover"&&lt("build-v2.zip","4.2 MB",1650)}),A.addEventListener("keydown",o=>{(o.key==="Enter"||o.key===" ")&&(o.preventDefault(),A.click())}),C.addEventListener("keydown",o=>{(o.key==="Enter"||o.key===" ")&&(o.preventDefault(),Qe())}),B.addEventListener("click",Ne),we.querySelectorAll(".drop-chips .chip[data-dz]").forEach(o=>{o.addEventListener("click",()=>{let x=o.dataset.dz;He(),x==="demo"?Qe():x==="hover"?(ue={x:0,y:-6,rot:5,sc:1.03},V(),Ye("build-v2.zip")):x==="lock"||x==="impact"?lt("build-v2.zip","4.2 MB",1650):x==="verified"?(Ne(),ke()):x==="reset"&&Ne()})}),Ne(),l.dropzone={demo:Qe,hover:Ye,lock:lt,impact:tt,verify:ke,reset:Ne}})()}bridge({root:e}){this.getAttribute("label")&&(e.querySelector(".dz-lbl").textContent=this.getAttribute("label"),e.querySelector(".drop-zone").setAttribute("aria-label",this.getAttribute("label"))),this.files=null}};bt("aura-dropzone",co);var Gt=`#version 300 es
precision highp float;
out vec2 vUv;
void main() {
  vec2 pos = vec2((gl_VertexID & 1) * 2 - 1, (gl_VertexID & 2) - 1);
  vUv = pos * 0.5 + 0.5;
  gl_Position = vec4(pos, 0.0, 1.0);
}`,ca=`#version 300 es
precision highp float;
in vec2 vUv;
layout(location = 0) out vec4 oScene;
layout(location = 1) out vec4 oGlow;

uniform vec2 uRes;
uniform float uTime;
uniform float uDark;
uniform float uStanceA;
uniform float uCleaveU;
uniform float uCopiedA;

uniform int uBoltCount;
uniform int uFlareCount;
uniform sampler2D uBoltTex;
uniform sampler2D uFlareTex;
uniform vec3 uElPri;
uniform vec3 uElSec;
uniform vec3 uElDeep;
uniform vec3 uElHot;
uniform vec3 uElInk;
uniform vec3 uElArc;

// --- Fast 2D Simplex Noise + FBM ---
vec3 permute(vec3 x) { return mod(((x * 34.0) + 1.0) * x, 289.0); }
float snoise(vec2 v) {
  const vec4 C = vec4(0.211324865405187, 0.366025403784439, -0.577350269189626, 0.024390243902439);
  vec2 i  = floor(v + dot(v, C.yy));
  vec2 x0 = v - i + dot(i, C.xx);
  vec2 i1 = (x0.x > x0.y) ? vec2(1.0, 0.0) : vec2(0.0, 1.0);
  vec4 x12 = x0.xyxy + C.xxzz;
  x12.xy -= i1;
  i = mod(i, 289.0);
  vec3 p = permute(permute(i.y + vec3(0.0, i1.y, 1.0)) + i.x + vec3(0.0, i1.x, 1.0));
  vec3 m = max(0.5 - vec3(dot(x0, x0), dot(x12.xy, x12.xy), dot(x12.zw, x12.zw)), 0.0);
  m = m * m;
  m = m * m;
  vec3 x = 2.0 * fract(p * C.www) - 1.0;
  vec3 h = abs(x) - 0.5;
  vec3 ox = floor(x + 0.5);
  vec3 a0 = x - ox;
  m *= 1.79284291400159 - 0.85373472095314 * (a0 * a0 + h * h);
  vec3 g;
  g.x  = a0.x  * x0.x  + h.x  * x0.y;
  g.yz = a0.yz * x12.xz + h.yz * x12.yw;
  return 130.0 * dot(m, g);
}
float fbm2(vec2 p) {
  float v = 0.0, a = 0.55;
  mat2 r = mat2(0.80, 0.60, -0.60, 0.80);
  for (int i = 0; i < 2; i++) {
    v += a * (0.5 + 0.5 * snoise(p));
    p = r * p * 2.04 + vec2(9.2, 4.7);
    a *= 0.5;
  }
  return v;
}
float hash11(float p) {
  p = fract(p * 0.1031);
  p *= p + 33.33;
  p *= p + p;
  return fract(p);
}
vec2 rot2(vec2 p, float a) {
  float c = cos(a), s = sin(a);
  return vec2(c * p.x - s * p.y, s * p.x + c * p.y);
}
float sdSegment(vec2 p, vec2 a, vec2 b) {
  vec2 pa = p - a, ba = b - a;
  float h = clamp(dot(pa, ba) / max(0.0001, dot(ba, ba)), 0.0, 1.0);
  return length(pa - ba * h);
}
float sdRoundBox(vec2 p, vec2 b, float r) {
  vec2 q = abs(p) - b + r;
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

// Porter-Duff safe blend onto sc (never darkens transparent Warm Paper toward black!)
void overMix(inout vec4 sc, vec3 col, float a) {
  if (a <= 0.001) return;
  float ac = clamp(a, 0.0, 1.0);
  sc.rgb = mix(sc.a > 0.001 ? sc.rgb : col, col, ac);
  sc.a = max(sc.a, ac);
}

// Evaluate GPU HDR SDF Lightning segments (layer 0: cyan ground-arc, layer 1: fine gold forks)
vec3 evalBolts(vec2 p, float layerFilter, float tStep, bool includeFlares) {
  if (uBoltCount <= 0 && (!includeFlares || uFlareCount <= 0)) return vec3(0.0);
  vec2 warp = vec2(
    snoise(p * 0.064 + vec2(tStep * 3.7, tStep * 1.9)),
    snoise(p * 0.064 + vec2(-tStep * 2.9 + 19.3, tStep * 4.1))
  );
  vec2 pw = p + warp * 1.5;

  float coreAcc = 0.0;
  float sheathAcc = 0.0;
  float auraAcc = 0.0;

  for (int i = 0; i < 96; i++) {
    if (i >= uBoltCount) break;
    vec4 ab = texelFetch(uBoltTex, ivec2(i, 0), 0);
    vec4 pr = texelFetch(uBoltTex, ivec2(i, 1), 0);
    if (abs(pr.w - layerFilter) > 0.25) continue;

    vec2 a = ab.xy;
    vec2 b = ab.zw;
    vec2 lo = min(a, b) - 96.0;
    vec2 hi = max(a, b) + 96.0;
    if (p.x < lo.x || p.x > hi.x || p.y < lo.y || p.y > hi.y) continue;

    vec2 ba = b - a;
    float ba2 = max(dot(ba, ba), 0.001);
    float hu = clamp(dot(p - a, ba) / ba2, 0.0, 1.0);
    float du = length((p - a) - ba * hu);
    float hw0 = clamp(dot(pw - a, ba) / ba2, 0.0, 1.0);
    float dw = length((pw - a) - ba * hw0);

    float w = mix(pr.x, pr.y, hu);
    float tipPin = smoothstep(0.0, 1.35, w);
    float df = mix(du, dw, tipPin * 0.65);
    float inten = pr.z;

    float hw = max(0.22, w * 0.5);
    float cVal = smoothstep(hw * 0.96 + 0.42, hw * 0.14, df) * inten * smoothstep(0.04, 0.55, w + 0.12);
    float sRad = hw * 1.24 + mix(2.2, 2.8, uDark);
    float sVal = smoothstep(sRad + 1.15, hw * 0.55, df) * inten;
    float radFade = smoothstep(88.0, 16.0, df);
    float aVal = (1.0 / (1.0 + pow(df / (hw * 1.4 + 3.6), 1.8))) * radFade * inten * smoothstep(0.04, 1.0, w + 0.35);

    coreAcc += cVal;
    sheathAcc = max(sheathAcc, sVal) + sVal * 0.14;
    auraAcc += aVal * 0.52;
  }

  if (includeFlares) {
    for (int j = 0; j < 16; j++) {
      if (j >= uFlareCount) break;
      vec4 fl = texelFetch(uFlareTex, ivec2(j, 0), 0);
      if (fl.w <= 0.01) continue;
      vec2 q = p - fl.xy;
      float r = max(2.0, fl.z);
      float dist = length(q);
      if (dist > r * 4.5) continue;
      float fFade = smoothstep(r * 4.2, r * 1.15, dist);
      float starH = exp(-abs(q.y) / (r * 0.09 + 0.35)) * exp(-abs(q.x) / (r * 0.88));
      float starV = exp(-abs(q.x) / (r * 0.09 + 0.35)) * exp(-abs(q.y) / (r * 0.88));
      float orb = exp(-(dist * dist) / (r * r * 0.25));
      coreAcc += (orb * 1.15 + (starH + starV) * 0.56) * fFade * fl.w;
      sheathAcc += (orb * 0.95 + (starH + starV) * 0.86) * fFade * fl.w;
      auraAcc += exp(-dist / (r * 0.72)) * fFade * fl.w * 0.74;
    }
  }

  return vec3(coreAcc, sheathAcc, auraAcc);
}

void compositeBoltLayer(vec3 lf, vec3 coreCol, vec3 outCol, vec3 glowCol, vec3 inkCol, float alphaMask, inout vec4 sc, inout vec3 glw) {
  if (alphaMask <= 0.005) return;
  float cE = lf.x * alphaMask;
  float sE = lf.y * alphaMask;
  float aE = lf.z * alphaMask;
  if (cE + sE + aE < 0.004) return;

  if (uDark > 0.5) {
    vec3 hdr = coreCol * (cE * 4.0) + outCol * (sE * 2.1) + glowCol * (aE * 0.95);
    float cov = clamp(max(cE * 1.35, sE * 0.96) + aE * 0.28, 0.0, 1.0);
    sc.rgb = mix(sc.rgb, hdr, cov) + hdr * 0.38 * alphaMask;
    sc.a = max(sc.a, cov);
    glw += coreCol * (cE * 1.8) + outCol * (sE * 1.35) + glowCol * (aE * 0.92);
  } else {
    float auraCov = clamp(aE * 0.32, 0.0, 0.44);
    float inkCov  = clamp(smoothstep(0.14, 0.42, sE), 0.0, 0.92);
    float outCov  = clamp(smoothstep(0.32, 0.76, sE) * 1.15, 0.0, 1.0);
    float coreCov = clamp(cE * 1.34, 0.0, 1.0);
    overMix(sc, glowCol * 1.06, auraCov * (1.0 - inkCov));
    overMix(sc, inkCol, inkCov * (1.0 - outCov));
    overMix(sc, outCol * 1.10, outCov);
    overMix(sc, coreCol * 1.32, coreCov);
    glw += outCol * (sE * 0.72 + aE * 0.44) + coreCol * (cE * 0.32);
  }
}

void main() {
  vec2 p = (vUv - 0.5) * uRes;
  p.y = -p.y;

  vec2 edgeD = (uRes * 0.5 - abs(p)) / 36.0;
  float edgeMask = smoothstep(0.0, 1.0, min(edgeD.x, edgeD.y));

  vec4 sc = vec4(0.0);
  vec3 glw = vec3(0.0);
  float t = uTime;
  float tStep = floor(t * 14.0);

  // =========================================================================
  // STAGE 01 \xB7 THUNDERCLAP STANCE (CONCENTRIC CYAN FLOOR RING + GROUND-ARC BOLTS!)
  // =========================================================================
  if (uStanceA > 0.01) {
    float st = uStanceA;
    vec2 fc = vec2(-22.0, 96.0);
    vec2 fq = p - fc;

    // 1. Soft upward volumetric element floor bounce tightly localized above the floor ring!
    float vUp = exp(-pow(fq.x / 88.0, 2.0)) * (1.0 - smoothstep(-8.0, 14.0, fq.y)) * smoothstep(-96.0, -10.0, fq.y) * st;
    if (vUp > 0.004) {
      vec3 bC = mix(uElPri, mix(uElPri, uElHot, 0.14), uDark);
      if (uDark > 0.5) {
        sc.rgb += bC * (vUp * 0.34);
        sc.a = max(sc.a, clamp(vUp * 0.38, 0.0, 1.0));
        glw += bC * (vUp * 0.65);
      } else {
        overMix(sc, bC, vUp * 0.14);
        glw += bC * (vUp * 0.18);
      }
    }

    // 2. Three nested 3D perspective electric floor rings (5:1 foreshortened, strictly bounded!)
    float pulse = 0.97 + 0.03 * sin(t * 12.0);
    vec2 rOuter = vec2(114.0, 22.5) * pulse;
    vec2 rMid   = vec2( 76.0, 15.0) * pulse;
    vec2 rInner = vec2( 36.0,  7.2) * (0.95 + 0.05 * cos(t * 15.0));

    float ellNorm = length(fq / rOuter);
    if (ellNorm < 1.65) {
      float ringBound = 1.0 - smoothstep(1.12, 1.60, ellNorm);
      float dR1 = abs(length(fq / rOuter) - 1.0) * (1.0 / max(0.0001, length(fq / (rOuter * rOuter))));
      float dR2 = abs(length(fq / rMid)   - 1.0) * (1.0 / max(0.0001, length(fq / (rMid * rMid))));
      float dR3 = abs(length(fq / rInner) - 1.0) * (1.0 / max(0.0001, length(fq / (rInner * rInner))));

      float r1 = (1.0 - smoothstep(1.0, 4.2, dR1)) * ringBound * st;
      float r2 = (1.0 - smoothstep(0.9, 3.4, dR2)) * ringBound * st;
      float r3 = (1.0 - smoothstep(0.7, 2.6, dR3)) * ringBound * st;
      float rCore = max(1.0 - smoothstep(0.3, 1.9, dR1), max(1.0 - smoothstep(0.25, 1.5, dR2), 1.0 - smoothstep(0.2, 1.3, dR3))) * ringBound * st;
      float rAll = max(r1, max(r2, r3));
      float dMin = min(dR1, min(dR2, dR3));
      float rHalo = exp(-dMin / 8.5) * (1.0 - smoothstep(6.0, 34.0, dMin)) * ringBound * st;

      if (rAll > 0.005 || rHalo > 0.005) {
        vec3 ringCol = mix(uElPri * 0.94, mix(uElPri, uElHot, 0.16), uDark);
        if (uDark > 0.5) {
          sc.rgb += ringCol * (rHalo * 0.65 + rAll * 1.85) + (uElHot * 3.2) * rCore;
          sc.a = max(sc.a, clamp(rAll * 0.96 + rHalo * 0.42, 0.0, 1.0));
          glw += ringCol * (rHalo * 1.15 + rAll * 1.75) + mix(uElPri, uElHot, 0.55) * (rCore * 2.1);
        } else {
          float inkRing = (1.0 - smoothstep(3.2, 5.2, dMin)) * ringBound * st * 0.62;
          overMix(sc, uElDeep * 1.1, inkRing);
          overMix(sc, ringCol * 1.08, clamp(rAll * 0.96, 0.0, 1.0));
          overMix(sc, uElHot * 1.32, clamp(rCore * 0.92, 0.0, 1.0));
          glw += ringCol * (rAll * 0.68 + rHalo * 0.32);
        }
      }
    }

    // 3. Layer 0: Hero primary lightning grounding from above into floor ring!
    vec3 lfCyan = evalBolts(p, 0.0, tStep, true);
    vec3 cCore = uElHot;
    vec3 cOut  = uDark > 0.5 ? mix(uElPri, uElHot, 0.12) : uElPri * 0.92;
    vec3 cGlow = uDark > 0.5 ? uElPri : mix(uElPri, uElHot, 0.14);
    vec3 cInk  = uElInk;
    compositeBoltLayer(lfCyan, cCore, cOut, cGlow, cInk, st, sc, glw);

    // 4. Layer 1: Secondary razor-thin accent lightning forks!
    vec3 lfGold = evalBolts(p, 1.0, tStep, false);
    vec3 gCore = uElHot;
    vec3 gOut  = uDark > 0.5 ? mix(uElSec, uElHot, 0.10) : uElSec * 0.92;
    vec3 gGlow = uElSec;
    vec3 gInk  = uElInk;
    compositeBoltLayer(lfGold, gCore, gOut, gGlow, gInk, st, sc, glw);
  }

  // =========================================================================
  // STAGE 02 \xB7 THUNDERCLAP FLASH-CLEAVE (HORIZONTAL LASER SMEAR + ORBITAL SLASH ARCS + Z-CLEAVE!)
  // =========================================================================
  if (uCleaveU >= 0.0 && uCleaveU < 1.0) {
    float u = uCleaveU;
    float env = (u < 0.06) ? (u / 0.06) : (1.0 - pow(max(0.0, (u - 0.52) / 0.48), 1.55));
    float sweepEase = 1.0 - pow(1.0 - min(1.0, u * 3.8), 3.0);

    // --- PASS 2A: BLINDING HORIZONTAL LASER SPEED-SMEAR ACROSS COPY BAR! ---
    float smEnv = (u < 0.045) ? (u / 0.045) : (1.0 - pow(max(0.0, (u - 0.36) / 0.64), 1.4));
    if (smEnv > 0.01 && abs(p.y) < 42.0) {
      float halfLen = mix(110.0, 295.0, sweepEase);
      float xNorm = abs(p.x + 12.0) / max(1.0, halfLen);
      float taper = pow(max(0.0, 1.0 - xNorm), 1.35);
      float f0 = exp(-pow(p.y / (5.2 * taper + 0.55), 2.0));
      float f1 = exp(-pow((p.y + 8.5) / (2.4 * taper + 0.35), 2.0)) * 0.72;
      float f2 = exp(-pow((p.y - 8.0) / (2.5 * taper + 0.35), 2.0)) * 0.76;
      float f3 = exp(-pow((p.y + 15.5) / (1.5 * taper + 0.28), 2.0)) * 0.46;
      float f4 = exp(-pow((p.y - 14.5) / (1.5 * taper + 0.28), 2.0)) * 0.46;
      float streak = clamp((f0 * 1.25 + f1 + f2 + f3 + f4) * taper * smEnv, 0.0, 1.4);
      float coreH = clamp(exp(-pow(p.y / (2.2 * taper + 0.3), 2.0)) * taper * smEnv, 0.0, 1.0);
      if (streak > 0.005) {
        vec3 sCol = uDark > 0.5 ? mix(uElPri, uElHot, 0.14) : uElPri * 0.94;
        if (uDark > 0.5) {
          sc.rgb += sCol * (streak * 1.95) + (uElHot * 3.8) * coreH;
          sc.a = max(sc.a, clamp(streak * 0.94, 0.0, 1.0));
          glw += sCol * (streak * 1.85) + mix(uElPri, uElHot, 0.55) * (coreH * 2.8);
        } else {
          overMix(sc, sCol * 1.08, clamp(streak * 0.90, 0.0, 0.96));
          overMix(sc, uElHot * 1.38, clamp(coreH * 0.95, 0.0, 1.0));
          glw += sCol * (streak * 0.72 + coreH * 0.45);
        }
      }
    }

    // --- PASS 2B: DUAL COUNTER-CURVED ANIME CEL-SHADED ORBITAL SLASH RIBBONS! ---
    if (env > 0.01) {
      float arcSpin = u * 0.85;
      vec2 ap = rot2(p - vec2(4.0, 2.0), 0.38 - arcSpin * 0.30);
      vec2 eR1 = vec2(196.0, 96.0) * (0.82 + 0.22 * sweepEase);
      vec2 eR2 = vec2(170.0, 74.0) * (0.84 + 0.20 * sweepEase);

      float eNorm1 = length(ap / eR1);
      float eNorm2 = length(ap / eR2);
      if (eNorm1 < 1.45 && eNorm2 > 0.55) {
        float eAng = atan(ap.y / eR1.y, ap.x / eR1.x);
        float sD1 = (eNorm1 - 1.0) / max(0.0001, length(ap / (eR1 * eR1)));
        float sD2 = (eNorm2 - 1.0) / max(0.0001, length(ap / (eR2 * eR2)));
        float flk = snoise(vec2(eAng * 5.0 + u * 6.0, 2.3)) * 2.2;

        float a1 = mod(eAng + 3.05 + 6.283185, 6.283185);
        float span1 = smoothstep(0.0, 0.55, a1) * (1.0 - smoothstep(1.95, 2.85, a1));
        float w1 = (11.0 * pow(span1, 0.72) + 0.15) * env;

        float a2 = mod(eAng - 0.12 + 6.283185, 6.283185);
        float span2 = smoothstep(0.0, 0.55, a2) * (1.0 - smoothstep(1.90, 2.80, a2));
        float w2 = (10.5 * pow(span2, 0.72) + 0.15) * env;

        float a3 = mod(eAng - 0.55 + 6.283185, 6.283185);
        float span3 = smoothstep(0.0, 0.40, a3) * (1.0 - smoothstep(1.30, 2.05, a3));
        float w3 = (4.2 * pow(span3, 0.75) + 0.15) * env;

        float d1 = abs(sD1 + flk * 0.35);
        float d2 = abs(sD2 - flk * 0.35);
        float d3 = abs(sD1 - 13.5);

        float m1 = (1.0 - smoothstep(max(0.2, w1 * 0.72), w1 + 1.2, d1)) * step(0.015, span1);
        float m2 = (1.0 - smoothstep(max(0.2, w2 * 0.72), w2 + 1.2, d2)) * step(0.015, span2);
        float m3 = (1.0 - smoothstep(max(0.2, w3 * 0.65), w3 + 1.1, d3)) * step(0.015, span3);

        float lead1 = smoothstep(w1 * 0.35, -w1 * 0.55, sD1) * m1;
        float lead2 = smoothstep(w2 * 0.35, -w2 * 0.55, sD2) * m2;
        float arcM = max(m1, max(m2, m3));
        float leadM = max(lead1, lead2);

        if (arcM > 0.005) {
          vec3 backC = uElArc;
          vec3 leadC = uElSec;
          vec3 hotC  = uElHot;
          if (uDark > 0.5) {
            vec3 aCol = mix(backC, leadC, clamp(leadM * 1.15, 0.0, 1.0));
            sc.rgb = mix(sc.rgb, aCol * 1.95, clamp(arcM * 0.92, 0.0, 1.0)) + hotC * (pow(leadM, 2.2) * 1.6);
            sc.a = max(sc.a, clamp(arcM * 0.96, 0.0, 1.0));
            glw += mix(backC, leadC, leadM) * (arcM * 1.35) + hotC * (pow(leadM, 2.0) * 0.95);
          } else {
            float backInk1 = smoothstep(w1 * 0.35, w1 * 0.75, sD1) * (1.0 - smoothstep(w1 + 0.5, w1 + 3.2, sD1)) * step(0.04, span1);
            float backInk2 = smoothstep(w2 * 0.35, w2 * 0.75, sD2) * (1.0 - smoothstep(w2 + 0.5, w2 + 3.2, sD2)) * step(0.04, span2);
            float thinIn1  = (1.0 - smoothstep(0.0, 1.5, abs(sD1 + w1 * 0.85))) * step(0.08, span1);
            float thinIn2  = (1.0 - smoothstep(0.0, 1.5, abs(sD2 + w2 * 0.85))) * step(0.08, span2);
            vec3 celFill = mix(backC, leadC, smoothstep(0.28, 0.55, leadM));
            celFill = mix(celFill, hotC * 1.18, smoothstep(0.72, 0.92, leadM));
            overMix(sc, celFill, clamp(arcM * 0.96, 0.0, 1.0));
            overMix(sc, uElInk * 0.65, clamp(max(max(backInk1, backInk2), max(thinIn1, thinIn2) * 0.75), 0.0, 0.96));
            glw += leadC * (arcM * 0.42 + leadM * 0.28);
          }
        }
      }
    }

    // --- PASS 2C: BLAZING HDR Z-LIGHTNING CLEAVE AURA & ANAMORPHIC FLARE! ---
    if (env > 0.01) {
      float zSc = 0.74 + 0.32 * sweepEase;
      vec2 z0 = vec2(-64.0, -48.0) * zSc;
      vec2 z1 = vec2( 78.0, -78.0) * zSc;
      vec2 z2 = vec2(-78.0,  78.0) * zSc;
      vec2 z3 = vec2( 62.0,  46.0) * zSc;

      float dZ1 = sdSegment(p, z0, z1);
      float dZ2 = sdSegment(p, z1, z2);
      float dZ3 = sdSegment(p, z2, z3);
      float dZ = min(dZ2 * 0.88, min(dZ1, dZ3));

      float zGlow = exp(-dZ / 15.0) * (1.0 - smoothstep(10.0, 74.0, dZ)) * env;
      float zHot  = (1.0 - smoothstep(1.5, 10.5, dZ)) * env;

      vec2 fp = p;
      float fH = exp(-abs(fp.y) / 3.0) * exp(-abs(fp.x) / (118.0 * env + 1.0)) * (1.0 - smoothstep(85.0, 260.0, abs(fp.x)));
      float fC = exp(-dot(fp, fp) / 620.0);
      float fl = (fH * 1.15 + fC * 1.30) * env;

      if (uDark > 0.5) {
        sc.rgb += uElSec * (zGlow * 1.35) + (uElHot * 3.8) * (zHot * 0.82 + fC * 0.90);
        sc.a = max(sc.a, clamp(zHot * 0.90 + zGlow * 0.50 + fl * 0.58, 0.0, 1.0));
        glw += uElSec * (zGlow * 1.70 + zHot * 2.0) + (uElHot * 2.5) * fl;
      } else {
        overMix(sc, uElSec, clamp(zGlow * 0.40, 0.0, 0.48));
        overMix(sc, uElHot * 1.32, clamp(zHot * 0.72, 0.0, 0.82));
        glw += uElSec * (zGlow * 0.58 + zHot * 0.78 + fl * 0.50);
      }
    }

    // --- PASS 2D: 16 FLYING SPARK NEEDLES BURSTING OFF THE CLEAVE! ---
    if (env > 0.02) {
      for (int k = 0; k < 16; k++) {
        float fk = float(k);
        float sa = hash11(fk * 13.7 + 1.2) * 6.283185;
        float dist0 = 32.0 + hash11(fk * 23.1) * 38.0;
        float dist1 = dist0 + (82.0 + hash11(fk * 31.7) * 76.0) * sweepEase;
        vec2 sp = vec2(cos(sa) * dist1 * 1.28, sin(sa) * dist1 * 0.58);
        vec2 dq = rot2(p - sp, -sa);
        float sLen = 8.0 + hash11(fk * 41.3) * 10.0;
        float sWid = 1.7 + hash11(fk * 19.9) * 1.1;
        if (abs(dq.x) > sLen * 1.8 || abs(dq.y) > sWid * 3.5) continue;
        float sm = exp(-pow(dq.x / sLen, 2.0)) * exp(-pow(dq.y / sWid, 2.0)) * env;
        if (sm > 0.01) {
          vec3 sCol = mix(uElArc, uElHot * 1.25, sm);
          if (uDark > 0.5) {
            sc.rgb += sCol * (sm * 2.2);
            sc.a = max(sc.a, clamp(sm * 0.95, 0.0, 1.0));
            glw += uElSec * (sm * 1.6);
          } else {
            overMix(sc, sCol, clamp(sm * 0.92, 0.0, 1.0));
            glw += uElSec * (sm * 0.55);
          }
        }
      }
    }
  }

  // =========================================================================
  // STAGE 03 \xB7 COPIED \xB7 EMBER AFTERGLOW (WHISPER-THIN HEAT-HAZE + BACKLIT ELEMENT BOKEH!)
  // =========================================================================
  if (uCopiedA > 0.01) {
    float ca = uCopiedA;

    if (p.y < -4.0 && p.y > -172.0 && abs(p.x - 24.0) < 190.0) {
      vec2 hp = vec2((p.x - 24.0) * 0.020, p.y * 0.018 + t * 0.46);
      float w1 = fbm2(hp + vec2(fbm2(hp * 1.55 + vec2(3.4, t * 0.28)), 0.0) * 1.05);
      float w2 = fbm2(hp * 1.40 - vec2(4.2, -t * 0.38));
      float hEnv = (1.0 - smoothstep(-28.0, -6.0, p.y)) * smoothstep(-168.0, -56.0, p.y) * (1.0 - smoothstep(52.0, 185.0, abs(p.x - 24.0)));
      float biasR = 0.45 + 0.55 * smoothstep(-75.0, 95.0, p.x);
      float haze = smoothstep(0.32, 0.74, w1 * 0.65 + w2 * 0.35) * hEnv * biasR * ca;
      if (haze > 0.004) {
        vec3 hCol = uDark > 0.5 ? mix(vec3(0.42, 0.46, 0.62), uElPri, 0.24) : mix(vec3(0.76, 0.66, 0.62), uElSec, 0.18);
        if (uDark > 0.5) {
          sc.rgb += hCol * (haze * 0.46);
          sc.a = max(sc.a, clamp(haze * 0.48, 0.0, 1.0));
        } else {
          overMix(sc, hCol, haze * 0.30);
        }
      }
    }

    for (int i = 0; i < 24; i++) {
      float fi = float(i);
      float x0 = (hash11(fi * 17.3 + 1.1) - 0.44) * 310.0;
      float spd = 0.12 + hash11(fi * 23.7 + 2.3) * 0.18;
      float lift = fract(hash11(fi * 31.1 + 3.7) + t * spd);
      float sway = sin(t * 2.1 + fi * 1.9) * (6.0 + hash11(fi * 11.3) * 12.0);
      vec2 bp = vec2(x0 + sway, -14.0 - lift * 150.0);
      float br = (3.4 + hash11(fi * 41.9) * 9.2) * (0.72 + 0.36 * sin(lift * 3.14159));
      float bd = length(p - bp);
      if (bd > br * 2.5) continue;
      float bFade = 1.0 - smoothstep(br * 0.55, br * 2.4, bd);
      float lifeF = sin(lift * 3.14159) * ca * bFade;
      float kind = mod(fi, 3.0);
      float softDisc = exp(-(bd * bd) / (br * br * 0.54));
      float hotCore  = exp(-(bd * bd) / (br * br * 0.14));
      float orb = (softDisc * 0.66 + hotCore * 0.62) * lifeF;
      vec3 bCol = kind < 1.0 ? uElSec : (kind < 2.0 ? uElArc : mix(uElSec, uElHot, 0.45));
      vec3 bHot = uElHot * 1.32;
      vec3 orbCol = mix(bCol, bHot, hotCore);
      if (uDark > 0.5) {
        sc.rgb += orbCol * (orb * 0.86);
        sc.a = max(sc.a, clamp(orb * 0.86, 0.0, 1.0));
        glw += bCol * (orb * 1.05);
      } else {
        overMix(sc, orbCol, clamp(orb * 0.68, 0.0, 0.84));
        glw += bCol * (orb * 0.36);
      }
    }

    for (int s = 0; s < 8; s++) {
      float fs = float(s);
      float lift = fract(hash11(fs * 29.3 + 4.1) + t * (0.28 + hash11(fs * 9.7) * 0.22));
      float sx = 64.0 + (hash11(fs * 13.1) - 0.35) * 138.0 + lift * 22.0;
      float sy = -18.0 - lift * 96.0;
      vec2 dq = rot2(p - vec2(sx, sy), -1.18);
      if (abs(dq.x) > 14.0 || abs(dq.y) > 4.0) continue;
      float sm = exp(-pow(dq.x / 7.5, 2.0)) * exp(-pow(dq.y / 1.15, 2.0)) * sin(lift * 3.14159) * ca;
      if (sm > 0.01) {
        vec3 sc2 = mix(uElSec, uElHot, 0.45) * 1.25;
        if (uDark > 0.5) {
          sc.rgb += sc2 * (sm * 1.9);
          sc.a = max(sc.a, clamp(sm * 0.92, 0.0, 1.0));
          glw += uElSec * (sm * 1.3);
        } else {
          overMix(sc, uElSec, clamp(sm * 0.85, 0.0, 0.94));
          glw += uElSec * (sm * 0.45);
        }
      }
    }
  }

  sc *= edgeMask;
  glw *= edgeMask;

  oScene = vec4(sc.rgb * sc.a, sc.a);
  oGlow = vec4(glw, 1.0);
}`,pa=`#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;
uniform sampler2D uTex;
uniform vec2 uTexel;
uniform float uOff;
void main() {
  vec2 o = uTexel * uOff;
  vec4 c = texture(uTex, vUv) * 0.36;
  c += texture(uTex, vUv + vec2( o.x,  o.y)) * 0.16;
  c += texture(uTex, vUv + vec2(-o.x,  o.y)) * 0.16;
  c += texture(uTex, vUv + vec2( o.x, -o.y)) * 0.16;
  c += texture(uTex, vUv + vec2(-o.x, -o.y)) * 0.16;
  fragColor = c;
}`,da=`#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;
uniform sampler2D uTex;
uniform vec2 uTexel;
vec3 hotSample(vec2 uv) {
  vec3 c = texture(uTex, uv).rgb;
  float peak = max(c.r, max(c.g, c.b));
  float keep = smoothstep(1.30, 2.50, peak);
  return c * keep;
}
void main() {
  vec3 acc = hotSample(vUv) * 0.22;
  float w[6] = float[6](0.17, 0.13, 0.09, 0.055, 0.03, 0.015);
  for (int i = 1; i <= 6; i++) {
    float dx = float(i) * 3.2 * uTexel.x;
    acc += (hotSample(vUv + vec2(dx, 0.0)) + hotSample(vUv - vec2(dx, 0.0))) * w[i - 1];
  }
  fragColor = vec4(acc, 1.0);
}`,ha=`#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;

uniform sampler2D uScene;
uniform sampler2D uBloom1;
uniform sampler2D uBloom2;
uniform sampler2D uBloom3;
uniform sampler2D uBloom4;
uniform sampler2D uStreak;
uniform vec2 uRes;
uniform float uDark;
uniform float uShockU;

vec3 aces(vec3 x) {
  const float a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;
  return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
}

void main() {
  vec2 uv = vUv;
  vec2 dCenter = uv - 0.5;
  float r = length(dCenter);
  vec2 dir = r > 0.0001 ? dCenter / r : vec2(0.0);

  float ca = 0.0;
  if (uShockU > 0.001 && uShockU < 1.0) {
    float waveR = uShockU * 0.44;
    float band = exp(-pow((r - waveR) / 0.06, 2.0)) * (1.0 - uShockU);
    uv -= dir * band * 0.009;
    ca = band * 0.0055;
  }

  vec4 sc;
  if (ca > 0.0002) {
    vec4 scR = texture(uScene, uv + dir * ca);
    vec4 scG = texture(uScene, uv);
    vec4 scB = texture(uScene, uv - dir * ca);
    sc = vec4(scR.r, scG.g, scB.b, max(scG.a, max(scR.a, scB.a)));
  } else {
    sc = texture(uScene, uv);
  }

  vec3 b1 = texture(uBloom1, uv).rgb;
  vec3 b2 = texture(uBloom2, uv).rgb;
  vec3 b3 = texture(uBloom3, uv).rgb;
  vec3 b4 = texture(uBloom4, uv).rgb;
  vec3 st = texture(uStreak, uv).rgb;

  vec3 bloom = uDark > 0.5
    ? (b1 * 0.48 + b2 * 0.36 + b3 * 0.24 + b4 * 0.14 + st * 0.28)
    : (b1 * 0.42 + b2 * 0.24 + b3 * 0.12 + b4 * 0.05 + st * 0.18);

  vec2 eDist = (0.5 - abs(vUv - 0.5)) / 0.10;
  float eFade = smoothstep(0.0, 1.0, min(eDist.x, eDist.y));
  bloom *= eFade;

  if (uDark > 0.5) {
    vec3 hdr = sc.rgb + bloom * 0.90;
    float bLum = max(bloom.r, max(bloom.g, bloom.b));
    float outA = clamp(max(sc.a, 1.0 - exp(-bLum * 1.12)), 0.0, 1.0);
    vec3 col = aces(hdr);
    fragColor = vec4(col, outA);
  } else {
    vec3 unpre = sc.a > 0.001 ? sc.rgb / sc.a : vec3(0.0);
    vec3 scTone = clamp(unpre / (1.0 + max(vec3(0.0), unpre - 1.0) * 0.55), 0.0, 1.0);
    float bPeak = max(bloom.r, max(bloom.g, bloom.b));
    vec3 bNorm = bPeak > 0.001 ? bloom / bPeak : vec3(0.0);
    float bAlpha = clamp(1.0 - exp(-bPeak * 0.62), 0.0, 0.66) * (1.0 - sc.a * 0.80);
    vec3 bTone = clamp(bNorm * 1.06, 0.0, 1.0);
    vec3 premul = scTone * sc.a + bTone * bAlpha * (1.0 - sc.a);
    float outA = clamp(sc.a + bAlpha * (1.0 - sc.a), 0.0, 1.0);
    float hot = max(0.0, max(unpre.r, max(unpre.g, unpre.b)) - 1.12) * sc.a;
    premul = clamp(premul + vec3(hot * 0.42), 0.0, outA);
    fragColor = vec4(premul, outA);
  }
}`;function Po(ge,e,s){let t=ge.createShader(e);if(ge.shaderSource(t,s),ge.compileShader(t),!ge.getShaderParameter(t,ge.COMPILE_STATUS))throw new Error("ThunderCopyGL shader error: "+ge.getShaderInfoLog(t));return t}function qt(ge,e,s){let t=ge.createProgram();if(ge.attachShader(t,Po(ge,ge.VERTEX_SHADER,e)),ge.attachShader(t,Po(ge,ge.FRAGMENT_SHADER,s)),ge.linkProgram(t),!ge.getProgramParameter(t,ge.LINK_STATUS))throw new Error("ThunderCopyGL link error: "+ge.getProgramInfoLog(t));return t}var Wt=class{constructor(e,{z:s=9,bleedX:t=240,bleedY:r=200}={}){this.host=e,this.bleedX=t,this.bleedY=r,this.cv=document.createElement("canvas"),Object.assign(this.cv.style,{position:"absolute",left:-t+"px",top:-r+"px",pointerEvents:"none",zIndex:String(s)}),e.appendChild(this.cv);let p=this.cv.getContext("webgl2",{alpha:!0,premultipliedAlpha:!0,antialias:!1,depth:!1,stencil:!1,powerPreference:"high-performance"});if(this.gl=p,!p){this.ok=!1;return}this.hasFloatFBO=!!p.getExtension("EXT_color_buffer_float"),p.getExtension("OES_texture_float_linear"),this.ok=!0,this.progScene=qt(p,Gt,ca),this.progKawase=qt(p,Gt,pa),this.progStreak=qt(p,Gt,da),this.progComp=qt(p,Gt,ha),this.uS=this._uniforms(this.progScene,["uRes","uTime","uDark","uStanceA","uCleaveU","uCopiedA","uBoltCount","uFlareCount","uBoltTex","uFlareTex","uElPri","uElSec","uElDeep","uElHot","uElInk","uElArc"]),this.uK=this._uniforms(this.progKawase,["uTex","uTexel","uOff"]),this.uSt=this._uniforms(this.progStreak,["uTex","uTexel"]),this.uC=this._uniforms(this.progComp,["uScene","uBloom1","uBloom2","uBloom3","uBloom4","uStreak","uRes","uDark","uShockU"]),this.vao=p.createVertexArray(),this.boltData=new Float32Array(96*2*4),this.flareData=new Float32Array(16*4),this.boltTex=this._createDataTex(96,2),this.flareTex=this._createDataTex(16,1),this.cssW=0,this.cssH=0,this.pw=0,this.ph=0,this.fbos=null,this.resize()}_uniforms(e,s){let t={};for(let r of s)t[r]=this.gl.getUniformLocation(e,r);return t}_createDataTex(e,s){let t=this.gl,r=t.createTexture();return t.bindTexture(t.TEXTURE_2D,r),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_MIN_FILTER,t.NEAREST),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_MAG_FILTER,t.NEAREST),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_WRAP_S,t.CLAMP_TO_EDGE),t.texParameteri(t.TEXTURE_2D,t.TEXTURE_WRAP_T,t.CLAMP_TO_EDGE),t.texImage2D(t.TEXTURE_2D,0,t.RGBA32F,e,s,0,t.RGBA,t.FLOAT,null),r}_createRT(e,s,t=!1){let r=this.gl,p=this.hasFloatFBO?r.RGBA16F:r.RGBA8,i=this.hasFloatFBO?r.HALF_FLOAT:r.UNSIGNED_BYTE,k=()=>{let ie=r.createTexture();return r.bindTexture(r.TEXTURE_2D,ie),r.texParameteri(r.TEXTURE_2D,r.TEXTURE_MIN_FILTER,r.LINEAR),r.texParameteri(r.TEXTURE_2D,r.TEXTURE_MAG_FILTER,r.LINEAR),r.texParameteri(r.TEXTURE_2D,r.TEXTURE_WRAP_S,r.CLAMP_TO_EDGE),r.texParameteri(r.TEXTURE_2D,r.TEXTURE_WRAP_T,r.CLAMP_TO_EDGE),r.texImage2D(r.TEXTURE_2D,0,p,e,s,0,r.RGBA,i,null),ie},u=r.createFramebuffer();r.bindFramebuffer(r.FRAMEBUFFER,u);let f=k();r.framebufferTexture2D(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,f,0);let me=null;return t?(me=k(),r.framebufferTexture2D(r.FRAMEBUFFER,r.COLOR_ATTACHMENT1,r.TEXTURE_2D,me,0),r.drawBuffers([r.COLOR_ATTACHMENT0,r.COLOR_ATTACHMENT1])):r.drawBuffers([r.COLOR_ATTACHMENT0]),r.bindFramebuffer(r.FRAMEBUFFER,null),{fbo:u,tex0:f,tex1:me,w:e,h:s}}_disposeRTs(){if(!this.fbos)return;let e=this.gl;for(let s of Object.values(this.fbos))s&&(s.tex0&&e.deleteTexture(s.tex0),s.tex1&&e.deleteTexture(s.tex1),s.fbo&&e.deleteFramebuffer(s.fbo));this.fbos=null}resize(){if(!this.ok)return;let e=(this.host.clientWidth||400)+this.bleedX*2,s=(this.host.clientHeight||64)+this.bleedY*2,t=Math.min(2,window.devicePixelRatio||1),r=Math.max(2,Math.round(e*t)),p=Math.max(2,Math.round(s*t));if(r===this.pw&&p===this.ph&&e===this.cssW&&s===this.cssH)return;this.cssW=e,this.cssH=s,this.pw=r,this.ph=p,this.cv.width=r,this.cv.height=p,this.cv.style.width=e+"px",this.cv.style.height=s+"px",this._disposeRTs();let i=Math.max(2,r>>1),k=Math.max(2,p>>1),u=Math.max(2,r>>2),f=Math.max(2,p>>2),me=Math.max(2,r>>3),ie=Math.max(2,p>>3),l=Math.max(2,r>>4),v=Math.max(2,p>>4);this.fbos={scene:this._createRT(r,p,!0),b1:this._createRT(i,k),b2:this._createRT(u,f),b3:this._createRT(me,ie),b4:this._createRT(l,v),streakA:this._createRT(u,f),streakB:this._createRT(u,f)}}render({timeSec:e,dark:s,stanceA:t,cleaveU:r,copiedA:p,segments:i,flares:k,el:u}){if(!this.ok)return;this.resize();let f=this.gl;if(!(t>.005||r>=0&&r<1||p>.005)){f.bindFramebuffer(f.FRAMEBUFFER,null),f.viewport(0,0,this.pw,this.ph),f.clearColor(0,0,0,0),f.clear(f.COLOR_BUFFER_BIT);return}let ie=Math.min(96,i?i.length:0),l=this.boltData;for(let c=0;c<ie;c++){let n=i[c],D=c*4;l[D]=n.ax,l[D+1]=n.ay,l[D+2]=n.bx,l[D+3]=n.by;let A=(96+c)*4;l[A]=n.wA,l[A+1]=n.wB,l[A+2]=n.inten,l[A+3]=n.layer}f.activeTexture(f.TEXTURE0),f.bindTexture(f.TEXTURE_2D,this.boltTex),ie>0&&f.texSubImage2D(f.TEXTURE_2D,0,0,0,96,2,f.RGBA,f.FLOAT,l);let v=Math.min(16,k?k.length:0),Y=this.flareData;for(let c=0;c<v;c++){let n=k[c],D=c*4;Y[D]=n.x,Y[D+1]=n.y,Y[D+2]=n.r,Y[D+3]=n.inten}f.activeTexture(f.TEXTURE1),f.bindTexture(f.TEXTURE_2D,this.flareTex),v>0&&f.texSubImage2D(f.TEXTURE_2D,0,0,0,16,1,f.RGBA,f.FLOAT,Y),f.bindVertexArray(this.vao),f.disable(f.BLEND);let _=this.fbos.scene;f.bindFramebuffer(f.FRAMEBUFFER,_.fbo),f.viewport(0,0,_.w,_.h),f.useProgram(this.progScene),f.uniform2f(this.uS.uRes,this.cssW,this.cssH),f.uniform1f(this.uS.uTime,e),f.uniform1f(this.uS.uDark,s?1:0),f.uniform1f(this.uS.uStanceA,t),f.uniform1f(this.uS.uCleaveU,r),f.uniform1f(this.uS.uCopiedA,p),f.uniform1i(this.uS.uBoltCount,ie),f.uniform1i(this.uS.uFlareCount,v),f.uniform1i(this.uS.uBoltTex,0),f.uniform1i(this.uS.uFlareTex,1);let pe=u?.id==="arcane"?[.58,.12,1]:u?.id==="solar"?[1,.16,.22]:[.98,.24,.06];f.uniform3fv(this.uS.uElPri,u?.pri||[.08,.9,.96]),f.uniform3fv(this.uS.uElSec,u?.sec||[1,.76,.16]),f.uniform3fv(this.uS.uElDeep,u?.deep||[.05,.32,.56]),f.uniform3fv(this.uS.uElHot,u?.hot||[1,.99,.88]),f.uniform3fv(this.uS.uElInk,u?.ink||[.05,.18,.24]),f.uniform3fv(this.uS.uElArc,pe),f.drawArrays(f.TRIANGLE_STRIP,0,4);let le=(c,n,D,A,C)=>{f.bindFramebuffer(f.FRAMEBUFFER,A.fbo),f.viewport(0,0,A.w,A.h),f.useProgram(this.progKawase),f.activeTexture(f.TEXTURE0),f.bindTexture(f.TEXTURE_2D,c),f.uniform1i(this.uK.uTex,0),f.uniform2f(this.uK.uTexel,1/n,1/D),f.uniform1f(this.uK.uOff,C),f.drawArrays(f.TRIANGLE_STRIP,0,4)};le(_.tex1,_.w,_.h,this.fbos.b1,1),le(this.fbos.b1.tex0,this.fbos.b1.w,this.fbos.b1.h,this.fbos.b2,1.5),le(this.fbos.b2.tex0,this.fbos.b2.w,this.fbos.b2.h,this.fbos.b3,2.2),le(this.fbos.b3.tex0,this.fbos.b3.w,this.fbos.b3.h,this.fbos.b4,2.8);let G=(c,n,D,A)=>{f.bindFramebuffer(f.FRAMEBUFFER,A.fbo),f.viewport(0,0,A.w,A.h),f.useProgram(this.progStreak),f.activeTexture(f.TEXTURE0),f.bindTexture(f.TEXTURE_2D,c),f.uniform1i(this.uSt.uTex,0),f.uniform2f(this.uSt.uTexel,1/n,1/D),f.drawArrays(f.TRIANGLE_STRIP,0,4)};G(this.fbos.b2.tex0,this.fbos.b2.w,this.fbos.b2.h,this.fbos.streakA),G(this.fbos.streakA.tex0,this.fbos.streakA.w,this.fbos.streakA.h,this.fbos.streakB),f.bindFramebuffer(f.FRAMEBUFFER,null),f.viewport(0,0,this.pw,this.ph),f.useProgram(this.progComp);let R=(c,n,D)=>{f.activeTexture(f.TEXTURE0+c),f.bindTexture(f.TEXTURE_2D,n),f.uniform1i(D,c)};R(0,_.tex0,this.uC.uScene),R(1,this.fbos.b1.tex0,this.uC.uBloom1),R(2,this.fbos.b2.tex0,this.uC.uBloom2),R(3,this.fbos.b3.tex0,this.uC.uBloom3),R(4,this.fbos.b4.tex0,this.uC.uBloom4),R(5,this.fbos.streakB.tex0,this.uC.uStreak),f.uniform2f(this.uC.uRes,this.cssW,this.cssH),f.uniform1f(this.uC.uDark,s?1:0);let we=r>=0&&r<.36?r/.36:0;f.uniform1f(this.uC.uShockU,we),f.drawArrays(f.TRIANGLE_STRIP,0,4)}};var ua=`
<div class="stage" id="s-copy">
  <div class="copy-wrap">
    <div class="copy-stage">
      <div class="copy-bar" data-text="gh repo clone finktheartist/aura-clash-ui">
        <code class="copy-code"><span class="cc-cmd">gh</span> <span class="cc-pkg">repo</span> <span class="cc-arg">clone finktheartist/aura-clash-ui</span></code>
        <button class="copy-btn" type="button" aria-label="Copy gh repo clone finktheartist/aura-clash-ui">
          <span class="cb-chk" aria-hidden="true">\u2713</span>
          <span class="cb-lbl">COPY</span>
        </button>
      </div>
      <svg class="copy-cursor" viewBox="0 0 28 28" aria-hidden="true">
        <path d="M5 3 L5 21 L10.2 16.2 L14 24 L16.8 22.6 L13.1 15 L19.8 15 Z" fill="#ffffff" stroke="#160d28" stroke-width="2" stroke-linejoin="round"/>
      </svg>
    </div>
    <div class="copy-chips" aria-label="Jump to thunderclap copy bar stage">
      <button class="chip" type="button" data-cp="demo">Replay Flash</button>
      <button class="chip" type="button" data-cp="stance">01 Stance</button>
      <button class="chip" type="button" data-cp="cleave">02 Flash-Cleave</button>
      <button class="chip" type="button" data-cp="copied">03 Copied</button>
      <button class="chip" type="button" data-cp="reset">Reset</button>
    </div>
  </div>
</div>
<p class="line" id="l-copy">Hover COPY to enter Thunderclap Stance, then click to cleave and copy it!</p>
`,po=class extends xt{static key="copy";static markup=ua;setup(e){let{document:s,soloKey:t,state:r,ELEMENTS:p,getElement:i,elStyleIdx:k,sound:u,spawnSfx:f,mountLiveSfx:me,layoutCallbacks:ie,api:l,makeAura:v,makeFx:Y,shake:_,flashHot:pe,rgbRecoil:le,announce:G}=e;(()=>{let R=s.getElementById("s-copy");if(!R)return;let we=R.closest(".cell"),c=R.querySelector(".copy-wrap"),n=c.querySelector(".copy-stage"),D=n.querySelector(".copy-bar"),A=n.querySelector(".copy-btn"),C=A.querySelector(".cb-lbl"),g=n.querySelector(".copy-cursor"),O=s.getElementById("l-copy"),B=new Wt(n,{z:9,bleedX:240,bleedY:200}),$=Y(n,{z:11,bleed:240});B.ok&&ie.push(()=>B.resize());let X="rest",Ce=0,ce=-1,Ve=1420,Ae=0,ae=[],ot=[],q=[],j=-1,S=360;function F(w){if(t!=="copy")return;let y=s.getElementById("x-steps");y&&y.querySelectorAll("span").forEach(T=>T.classList.toggle("on",Number(T.dataset.st)===w))}function J(){for(let w of ae)w.remove();ae=[]}function Le(w,y){ae.push(me(n,w,y))}function Ue(){return[n.clientWidth*.5,n.clientHeight*.5]}function We(w){let y=(w|0)^2654435769;return()=>{y=y+1831565813|0;let T=Math.imul(y^y>>>15,1|y);return T=T+Math.imul(T^T>>>7,61|T)^T,((T^T>>>14)>>>0)/4294967296}}function Oe(w,y,T,b,E,I,H,m){let L=(w+T)*.5,U=(y+b)*.5,Q=T-w,be=b-y,Te=Math.hypot(Q,be)||1,Z=-be/Te,Re=Q/Te,te=L+Z*E,qe=U+Re*E,De=[[w,y],[te,qe],[T,b]];for(let a=0;a<H;a++){let M=[De[0]],N=I*Math.pow(.56,a);for(let se=0;se<De.length-1;se++){let ye=De[se],K=De[se+1],de=.32+m()*.36,Pe=ye[0]+(K[0]-ye[0])*de,_e=ye[1]+(K[1]-ye[1])*de,ze=K[0]-ye[0],V=K[1]-ye[1],Ge=Math.hypot(ze,V)||1,He=-V/Ge,Xe=ze/Ge,Ye=(m()-.5)*2*Ge*N;M.push([Pe+He*Ye,_e+Xe*Ye]),M.push(K)}De=M}return De}function Ee(w,y,T,b,E,I){let H=y.length-1;for(let m=0;m<H;m++){if(w.length>=96)return;let L=m/H,U=(m+1)/H;w.push({ax:y[m][0],ay:y[m][1],bx:y[m+1][0],by:y[m+1][1],wA:T+(b-T)*L,wB:T+(b-T)*U,inten:E,layer:I})}}function ue(w){let y=[],T=[],b=Math.floor(w/86),E=We(4109+b*97),I=-24+(E()-.5)*34,H=112+(E()-.5)*24,m=-2+(E()-.5)*18,L=-22+(E()-.5)*16,U=95,Q=Oe(I,-138,H,m,-46+(E()-.5)*24,.36,3,E),be=Oe(H,m,L,U,34+(E()-.5)*20,.34,3,E),Te=Q.slice(0,3),Z=Q.slice(2);Ee(y,Te,.4,7.2,1.25,0),Ee(y,Z,7.2,5.4,1.25,0),Ee(y,be,5.8,1.8,1.25,0);let Re=Q[Math.floor(Q.length*.45)],te=Oe(Re[0],Re[1],144+(E()-.5)*20,-68+(E()-.5)*24,-18,.38,2,E);Ee(y,te,4.4,.2,1.1,0);let qe=be[Math.floor(be.length*.52)],De=Oe(qe[0],qe[1],-88+(E()-.5)*30,88+(E()-.5)*14,-22,.35,2,E);Ee(y,De,4.8,.3,1.05,0);let a=Q[Math.floor(Q.length*.28)],M=Oe(a[0],a[1],a[0]-68,a[1]-24,-16,.42,2,E);Ee(y,M,2.8,.15,1.25,1);let N=Oe(62,-44,158,22,28,.4,2,E);Ee(y,N,3,.2,1.2,1);let se=Oe(44,24,-12+(E()-.5)*26,94,-18,.38,2,E);Ee(y,se,3.2,.2,1.25,1);let ye=Oe(-44,52,48,86,18,.4,2,E);return Ee(y,ye,2.4,.15,1.15,1),T.push({x:L,y:U,r:14,inten:1.25}),T.push({x:H,y:m,r:10,inten:1.05}),{segs:y,flares:T}}function st(w,y,T,b,E,I){if(E||I<=.04)return;let H=y-22,m=T+96,L=Math.floor(b/90),U=We(733+L*31);w.save(),w.translate(H,m),w.globalAlpha=I*.72,w.strokeStyle="#121826",w.lineCap="round";for(let Q=0;Q<28;Q++){let be=Q/28*Math.PI*2+(U()-.5)*.08,Te=Math.abs(Math.cos(be))*28+(Math.sin(be)<0?18:0),Z=1.04+U()*.08,Re=1.24+U()*.38,te=Math.cos(be)*116*Z,qe=Math.sin(be)*24*Z,De=Math.cos(be)*(116*Re+Te),a=Math.sin(be)*(24*Re+Te*.42)-(Math.sin(be)<0?Te*.55:0);w.lineWidth=.8+U()*.9,w.beginPath(),w.moveTo(te,qe),w.lineTo(De,a),w.stroke()}w.restore()}function rt(w,y,T,b,E,I){if(I<0||I>=1)return;let H=I<.06?I/.06:1-Math.pow(Math.max(0,(I-.52)/.48),1.55);if(H<=.01)return;let L=.72+.34*(1-Math.pow(1-Math.min(1,I*3.8),3)),U=Math.sin(b*.09)*1.4;w.save(),w.translate(y,T),w.scale(L,L),w.globalAlpha=H;let Q=[[-68,-44],[84,-82],[56,-42],[-26,42],[66,42],[-84,82],[-56,42],[26,-42]],be=[[-50,-46],[66,-70],[44,-44],[-40,46],[48,46],[-66,70],[-44,44],[40,-46]],Te=(a,M=0,N=0)=>{w.beginPath(),w.moveTo(a[0][0]+M,a[0][1]+N);for(let se=1;se<a.length;se++)w.lineTo(a[se][0]+M,a[se][1]+N);w.closePath()},Z=i().zCleave;E&&(w.shadowColor=Z.glow,w.shadowBlur=24);let Re=w.createLinearGradient(-70,-70,70,70);Re.addColorStop(0,Z.g0),Re.addColorStop(.5,Z.g1),Re.addColorStop(1,Z.g2),Te(Q,U*.4,-U*.3),w.fillStyle=Re,w.fill(),E||(w.strokeStyle=Z.ink,w.lineWidth=2.4,w.lineJoin="miter",w.stroke()),w.shadowBlur=0,Te(be,U*.2,0),w.fillStyle="#fffef2",w.fill();let te=Math.floor(b/68),qe=We(9201+te*47);w.strokeStyle=E?Z.whipD:Z.whipL,w.lineWidth=E?2:2.2,w.lineCap="round";let De=[[88,-82,118,-104],[-88,84,-122,102],[42,-30,88,-22],[-40,28,-86,22]];for(let[a,M,N,se]of De){let ye=(a+N)*.5+(qe()-.5)*18,K=(M+se)*.5+(qe()-.5)*18;w.beginPath(),w.moveTo(a,M),w.lineTo(ye,K),w.lineTo(N,se),w.stroke()}w.restore()}$.addPersistent((w,y,T)=>{let b=y*.001,[E,I]=Ue();if(j>=0&&g){let m=Math.min(1,(y-j)/S),L=m<.5?2*m*m:1-Math.pow(-2*m+2,2)/2,U=195+-57*L,Q=52+-46*L;g.style.setProperty("--cx",`${U.toFixed(1)}px`),g.style.setProperty("--cy",`${Q.toFixed(1)}px`),m>=1&&(j=-1)}Ce+=((X==="stance"?1:0)-Ce)*.22,Ae+=((X==="copied"?1:0)-Ae)*.14;let H=-1;if(ce>=0&&(H=(y-ce)/Ve,H>=1&&(ce=-1,H=-1)),B.ok){let m=[],L=[];Ce>.02&&({segs:m,flares:L}=ue(y)),B.render({timeSec:b,dark:T,stanceA:Ce,cleaveU:H,copiedA:Ae,segments:m,flares:L,el:i()})}Ce>.04&&st(w,E,I,y,T,Ce),H>=0&&H<1&&rt(w,E,I,y,T,H)});function at(){q.forEach(w=>clearTimeout(w)),q=[]}function d(){ot.forEach(w=>clearTimeout(w)),ot=[]}function je(){d(),at()}function h(){if(X==="stance"||X==="cleave")return;at(),X="stance",ce=-1,F(1),D.classList.remove("cleaving","copied"),D.classList.add("stance"),A.classList.remove("copied"),C.textContent="COPY",pe(we,1400),u.crackle(1.25);let[w,y]=Ue(),T=i();J(),Le("\u30D4\u30AD\u30A3\u30F3!",{x:w+98,y:y-92,palette:T.sfx,size:28,tilt:-9,tremble:1.5,zIndex:20}),O.textContent="01 THUNDERCLAP STANCE \u2014 ground-arc electric ring grounding under the bar. Click COPY to flash!",G("Thunderclap stance charged")}function ve(w=1280){at(),X="cleave",ce=performance.now(),F(2),g&&g.classList.remove("show"),D.classList.remove("stance","copied"),D.classList.add("cleaving"),A.classList.remove("copied"),C.textContent="COPY";try{navigator.clipboard?.writeText(D.dataset.text)?.catch?.(()=>{})}catch{}e.emit("aura-copy",D.dataset.text),pe(we,1500),_(c,12,300),le(D),u.flashStep(!0),u.crackle(1.9);let[y,T]=Ue(),b=i(),E=b.id==="thunder"?"solar":b.sfx;$.impactFrame(y,T,{rMax:132,spikes:28,dur:460,colors:[b.hex.pri,b.hex.sec,b.hex.light,"#ffffff"]}),J(),Le("\u9739\u9742\u4E00\u9583!!",{x:y+10,y:T-102,palette:E,size:33,tilt:-7,tremble:2.2,zIndex:20}),Le("\u30BA\u30D0\u30C3!",{x:y+114,y:T+84,palette:E,size:29,tilt:-11,tremble:1.8,zIndex:20}),O.textContent="02 THUNDERCLAP FLASH-CLEAVE \u2014 Horizontal cyan smear + golden Z-bolt cleaving command to clipboard!",G("Thunderclap flash cleave executed"),w>0&&q.push(setTimeout(()=>Ie(),w))}function Ie(){at(),X="copied",ce=-1,F(3),g&&g.classList.remove("show"),D.classList.remove("stance","cleaving"),D.classList.add("copied"),A.classList.add("copied"),C.textContent="COPIED",pe(we,900),u.parryClang();let[w,y]=Ue(),T=i(),b=T.id==="thunder"?"solar":T.sfx;J(),Le("\u30B3\u30D4\u30FC\u5B8C\u4E86!",{x:w+112,y:y-82,palette:b,size:26,tilt:-7,tremble:.8,zIndex:20}),O.textContent=`03 COPIED \xB7 EMBER AFTERGLOW \u2014 ${D.dataset.text} is in your clipboard. Click \u2713 COPIED to reset.`,G(`Copied ${D.dataset.text} to the clipboard`)}function $e(){je(),X="rest",Ce=0,ce=-1,Ae=0,j=-1,F(0),J(),g&&(g.classList.remove("show"),g.style.setProperty("--cx","195px"),g.style.setProperty("--cy","52px")),D.classList.remove("stance","cleaving","copied"),A.classList.remove("copied"),C.textContent="COPY",O.textContent="Hover COPY to enter Thunderclap Stance, then click to cleave and copy it!"}function z(){$e(),ot.push(setTimeout(()=>{g&&g.classList.add("show"),j=performance.now()},120)),ot.push(setTimeout(()=>{h()},450)),ot.push(setTimeout(()=>{ve(1300)},1850))}A.addEventListener("pointerenter",()=>{X==="rest"&&(d(),h())}),A.addEventListener("pointerleave",()=>{X==="stance"&&$e()}),A.addEventListener("focus",()=>{X==="rest"&&h()}),A.addEventListener("blur",()=>{X==="stance"&&$e()}),A.addEventListener("click",()=>{d(),X==="copied"?$e():ve(1300)}),R.querySelectorAll(".copy-chips .chip[data-cp]").forEach(w=>{w.addEventListener("click",()=>{let y=w.dataset.cp;d(),y==="demo"?z():y==="stance"?h():y==="cleave"?ve(1300):y==="copied"?($e(),Ie()):y==="reset"&&$e()})}),$e(),l.copy={demo:z,stance:h,cleave:ve,copied:Ie,reset:$e}})()}bridge({root:e}){let s=this.getAttribute("text")||this.textContent.trim()||"gh repo clone finktheartist/aura-clash-ui";this.text=s}get text(){return this._text}set text(e){this._text=String(e);let s=this.shadowRoot;if(!s)return;s.querySelector(".copy-bar").dataset.text=this._text;let[t="",r="",...p]=this._text.split(" "),i=k=>k.replace(/[&<>]/g,u=>({"&":"&amp;","<":"&lt;",">":"&gt;"})[u]);s.querySelector(".copy-code").innerHTML=`<span class="cc-cmd">${i(t)}</span> <span class="cc-pkg">${i(r)}</span> <span class="cc-arg">${i(p.join(" "))}</span>`,s.querySelector(".copy-btn").setAttribute("aria-label","Copy "+this._text)}};bt("aura-copy",po);export{dt as AuraClash};
