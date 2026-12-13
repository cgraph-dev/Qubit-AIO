var je=`#version 300 es
in vec2 aPos;
out vec2 vUv;
void main() {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}`,Rt=`#version 300 es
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
}`,Lt=`#version 300 es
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
}`,Pt=`#version 300 es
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
}`,Ve=$=>[parseInt($.slice(1,3),16)/255,parseInt($.slice(3,5),16)/255,parseInt($.slice(5,7),16)/255],Bt={solar:{outer:"#e8194a",mid:"#ff9e18",core:"#fff5b8",rim:"#2a0610"},overdrive:{outer:"#ff2442",mid:"#ffb420",core:"#fff5a8",rim:"#2e0812"},spectral:{outer:"#7b4dff",mid:"#14e09e",core:"#e6fff6",rim:"#160d34"},volt:{outer:"#0ea5e9",mid:"#28f2ff",core:"#fffad0",rim:"#07182c"},arcane:{outer:"#6e24f4",mid:"#e84aff",core:"#fff2ff",rim:"#16072c"},gale:{outer:"#0fa880",mid:"#48f2b8",core:"#ecfff8",rim:"#092a22"},plasma:{outer:"#7e3aff",mid:"#1ad8ff",core:"#ecfeff",rim:"#140b34"},parryGold:{outer:"#14bfff",mid:"#ffcb30",core:"#fffbe0",rim:"#140e28"}},Dt={flameBar:0,spectralRing:1,kiAura:2,beamClash:3,sealVortex:4,burstFlare:5,celKiFlame:6,brushRibbon:8},Ze=class{constructor(){if(this.cv=document.createElement("canvas"),this.gl=this.cv.getContext("webgl2",{alpha:!0,premultipliedAlpha:!0,antialias:!1,depth:!1,stencil:!1,powerPreference:"high-performance"}),!this.gl)return;let e=this.gl;this.halfFloat=!!e.getExtension("EXT_color_buffer_float"),this.internalFmt=this.halfFloat?e.RGBA16F:e.RGBA8,this.texType=this.halfFloat?e.HALF_FLOAT:e.UNSIGNED_BYTE;let t=(a,h)=>{let f=e.createShader(a);if(e.shaderSource(f,h),e.compileShader(f),!e.getShaderParameter(f,e.COMPILE_STATUS))throw new Error("AuraGL shader error: "+e.getShaderInfoLog(f));return f},o=(a,h)=>{let f=e.createProgram();if(e.attachShader(f,t(e.VERTEX_SHADER,a)),e.attachShader(f,t(e.FRAGMENT_SHADER,h)),e.linkProgram(f),!e.getProgramParameter(f,e.LINK_STATUS))throw new Error("AuraGL link error: "+e.getProgramInfoLog(f));return f};this.pr=o(je,Rt),this.prKawase=o(je,Lt),this.prComp=o(je,Pt);let s=e.createBuffer();e.bindBuffer(e.ARRAY_BUFFER,s),e.bufferData(e.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),e.STATIC_DRAW),e.enableVertexAttribArray(0),e.vertexAttribPointer(0,2,e.FLOAT,!1,0,0);let n=(a,h)=>{let f={};for(let u of h)f[u]=e.getUniformLocation(a,u);return f};this.u=n(this.pr,["uRes","uTime","uDpr","uDark","uMode","uBox","uRad","uLit","uLevel","uHeight","uSpeed","uParam1","uParam2","uParam3","uOuter","uMid","uCore","uRim"]),this.uKawase=n(this.prKawase,["uTex","uTexel","uUvMax","uOff"]),this.uComp=n(this.prComp,["uScene","uB1","uB2","uScMax","uB1Max","uB2Max","uScTexel","uB1Texel","uB2Texel","uDark"]),this.w=0,this.h=0,this.targets=null}_makeTex(e,t){let o=this.gl,s=o.createTexture();return o.bindTexture(o.TEXTURE_2D,s),o.texImage2D(o.TEXTURE_2D,0,this.internalFmt,e,t,0,o.RGBA,this.texType,null),o.texParameteri(o.TEXTURE_2D,o.TEXTURE_MIN_FILTER,o.LINEAR),o.texParameteri(o.TEXTURE_2D,o.TEXTURE_MAG_FILTER,o.LINEAR),o.texParameteri(o.TEXTURE_2D,o.TEXTURE_WRAP_S,o.CLAMP_TO_EDGE),o.texParameteri(o.TEXTURE_2D,o.TEXTURE_WRAP_T,o.CLAMP_TO_EDGE),s}_makeFbo(e){let t=this.gl,o=t.createFramebuffer();t.bindFramebuffer(t.FRAMEBUFFER,o);let s=[];return e.forEach((n,a)=>{t.framebufferTexture2D(t.FRAMEBUFFER,t.COLOR_ATTACHMENT0+a,t.TEXTURE_2D,n,0),s.push(t.COLOR_ATTACHMENT0+a)}),t.drawBuffers(s),t.bindFramebuffer(t.FRAMEBUFFER,null),o}_ensureTargets(e,t){if(this.w>=e&&this.h>=t&&this.targets)return;let o=this.gl;if(this.targets)for(let r of Object.keys(this.targets)){let F=this.targets[r];F.fbo&&o.deleteFramebuffer(F.fbo),F.tex&&o.deleteTexture(F.tex),F.tex2&&o.deleteTexture(F.tex2)}this.w=Math.max(this.w,e),this.h=Math.max(this.h,t),this.cv.width=this.w,this.cv.height=this.h;let s=this._makeTex(this.w,this.h),n=this._makeTex(this.w,this.h),a=Math.max(4,this.w>>1),h=Math.max(4,this.h>>1),f=Math.max(4,this.w>>2),u=Math.max(4,this.h>>2),z=this._makeTex(a,h),I=this._makeTex(f,u);this.targets={scene:{fbo:this._makeFbo([s,n]),tex:s,tex2:n,w:this.w,h:this.h},b1:{fbo:this._makeFbo([z]),tex:z,w:a,h},b2:{fbo:this._makeFbo([I]),tex:I,w:f,h:u}}}renderTo(e,t,o,s,n){let a=this.gl;if(!a)return;this._ensureTargets(t,o);let h=this.targets,f=Math.max(2,t>>1),u=Math.max(2,o>>1),z=Math.max(2,t>>2),I=Math.max(2,o>>2);a.disable(a.BLEND),a.enable(a.SCISSOR_TEST),a.bindFramebuffer(a.FRAMEBUFFER,h.scene.fbo),a.viewport(0,0,t,o),a.scissor(0,0,t,o),a.clearColor(0,0,0,0),a.clear(a.COLOR_BUFFER_BIT),a.useProgram(this.pr);let r=this.u;a.uniform2f(r.uRes,t,o),a.uniform1f(r.uTime,n.time),a.uniform1f(r.uDpr,s),a.uniform1f(r.uDark,n.dark?1:0),a.uniform1i(r.uMode,n.mode),a.uniform4f(r.uBox,n.box.cx,n.box.cy,n.box.hw,n.box.hh),a.uniform1f(r.uRad,n.box.r??12),a.uniform1f(r.uLit,n.lit),a.uniform1f(r.uLevel,n.level),a.uniform1f(r.uHeight,n.height),a.uniform1f(r.uSpeed,n.speed),a.uniform1f(r.uParam1,n.p1??0),a.uniform1f(r.uParam2,n.p2??0),a.uniform1f(r.uParam3,n.p3??0),a.uniform3fv(r.uOuter,n.pal.outer),a.uniform3fv(r.uMid,n.pal.mid),a.uniform3fv(r.uCore,n.pal.core),a.uniform3fv(r.uRim,n.pal.rim),a.drawArrays(a.TRIANGLES,0,3),a.bindFramebuffer(a.FRAMEBUFFER,h.b1.fbo),a.viewport(0,0,f,u),a.scissor(0,0,f,u),a.useProgram(this.prKawase),a.activeTexture(a.TEXTURE0),a.bindTexture(a.TEXTURE_2D,h.scene.tex2),a.uniform1i(this.uKawase.uTex,0),a.uniform2f(this.uKawase.uTexel,1/h.scene.w,1/h.scene.h),a.uniform2f(this.uKawase.uUvMax,t/h.scene.w,o/h.scene.h),a.uniform1f(this.uKawase.uOff,1.35),a.drawArrays(a.TRIANGLES,0,3),a.bindFramebuffer(a.FRAMEBUFFER,h.b2.fbo),a.viewport(0,0,z,I),a.scissor(0,0,z,I),a.activeTexture(a.TEXTURE0),a.bindTexture(a.TEXTURE_2D,h.b1.tex),a.uniform2f(this.uKawase.uTexel,1/h.b1.w,1/h.b1.h),a.uniform2f(this.uKawase.uUvMax,f/h.b1.w,u/h.b1.h),a.uniform1f(this.uKawase.uOff,1.95),a.drawArrays(a.TRIANGLES,0,3),a.bindFramebuffer(a.FRAMEBUFFER,null),a.viewport(0,0,t,o),a.scissor(0,0,t,o),a.clearColor(0,0,0,0),a.clear(a.COLOR_BUFFER_BIT),a.useProgram(this.prComp),a.activeTexture(a.TEXTURE0),a.bindTexture(a.TEXTURE_2D,h.scene.tex),a.uniform1i(this.uComp.uScene,0),a.activeTexture(a.TEXTURE1),a.bindTexture(a.TEXTURE_2D,h.b1.tex),a.uniform1i(this.uComp.uB1,1),a.activeTexture(a.TEXTURE2),a.bindTexture(a.TEXTURE_2D,h.b2.tex),a.uniform1i(this.uComp.uB2,2),a.uniform2f(this.uComp.uScMax,t/h.scene.w,o/h.scene.h),a.uniform2f(this.uComp.uB1Max,f/h.b1.w,u/h.b1.h),a.uniform2f(this.uComp.uB2Max,z/h.b2.w,I/h.b2.h),a.uniform2f(this.uComp.uScTexel,1/h.scene.w,1/h.scene.h),a.uniform2f(this.uComp.uB1Texel,1/h.b1.w,1/h.b1.h),a.uniform2f(this.uComp.uB2Texel,1/h.b2.w,1/h.b2.h),a.uniform1f(this.uComp.uDark,n.dark?1:0),a.drawArrays(a.TRIANGLES,0,3),a.disable(a.SCISSOR_TEST),e.clearRect(0,0,t,o),e.drawImage(this.cv,0,this.h-o,t,o,0,0,t,o)}},zt=null,It=()=>zt||=new Ze,Ye=class{constructor(e,{mode:t="flameBar",palette:o="solar",height:s=34,speed:n=1.15,z:a=1,quality:h=1}={}){this.cv=document.createElement("canvas"),Object.assign(this.cv.style,{position:"absolute",pointerEvents:"none",zIndex:String(a),opacity:"0"}),e.appendChild(this.cv),this.ctx=this.cv.getContext("2d"),this.mode=typeof t=="number"?t:Dt[t],this.height=s,this.speed=n,this.quality=h,this.setPalette(o),this.x=0,this.y=0,this.w=0,this.h=0,this.box=null,this.lit=0,this.target=0,this.level=1,this.p1=0,this.p2=0,this.p3=0,this.visible=!0,this.dirty=!1,this.t0=performance.now(),this.stepped=!1,this.dark=!1,typeof IntersectionObserver<"u"&&new IntersectionObserver(f=>{this.visible=f[0]?.isIntersecting??!0},{rootMargin:"80px"}).observe(this.cv)}setPalette(e){let t=typeof e=="string"?Bt[e]:e;this.pal={outer:Ve(t.outer),mid:Ve(t.mid),core:Ve(t.core),rim:Ve(t.rim)}}place(e,t,o,s,n){this.x=e,this.y=t,this.w=o,this.h=s,this.box=n,Object.assign(this.cv.style,{left:e+"px",top:t+"px",width:o+"px",height:s+"px"})}set on(e){this.target=e?1:0}snap(e){this.lit=this.target=e}render(e,t){if(!this.box||this.w<2||this.h<2)return;let o=Math.min(1,t*10.5);if(this.lit+=(this.target-this.lit)*o,this.lit<.008&&this.target===0){this.lit=0,this.dirty&&(this.cv.style.opacity="0",this.ctx.clearRect(0,0,this.cv.width,this.cv.height),this.dirty=!1);return}if(!this.visible||!this.cv.isConnected)return;this.cv.style.opacity="1",this.dirty=!0;let s=It(),n=Math.min(2,(window.devicePixelRatio||1)*this.quality),a=Math.max(2,Math.round(this.w*n)),h=Math.max(2,Math.round(this.h*n));(this.cv.width!==a||this.cv.height!==h)&&(this.cv.width=a,this.cv.height=h);let f=(e-this.t0)/1e3;this.stepped&&(f=Math.floor(f*12)/12),s.renderTo(this.ctx,a,h,n,{time:f,dark:this.dark,mode:this.mode,box:this.box,lit:Math.min(1,this.lit),level:this.level,height:this.height,speed:this.speed,p1:this.p1,p2:this.p2,p3:this.p3,pal:this.pal})}},mt=new Set,Je=performance.now(),ut=!1;function xt($){let e=Math.min(.05,Math.max(.001,($-Je)/1e3));Je=$;for(let t of mt)t.render($,e);requestAnimationFrame(xt)}function bt($){return mt.add($),ut||(ut=!0,Je=performance.now(),requestAnimationFrame(xt)),$}var ce=($,e)=>$+Math.random()*(e-$),Be=($,e,t)=>Math.max(e,Math.min(t,$));function Xe($,e,t,o,s,n=0){$.save(),$.translate(e,t),$.rotate(n),$.beginPath(),$.moveTo(0,-o),$.quadraticCurveTo(0,0,s,0),$.quadraticCurveTo(0,0,0,o),$.quadraticCurveTo(0,0,-s,0),$.quadraticCurveTo(0,0,0,-o),$.closePath(),$.restore()}function gt($,e,t,o,s=.24,n=5){let a=Math.hypot(t-$,o-e)||1,h=[],f=0;function u(I,r,F,E,w,O,P,k){if(O<=0){P.push([F,E]);return}let v=F-I,G=E-r,d=Math.hypot(v,G)||1,c=-G/d,D=v/d,B=(Math.random()-.5)*w,S=.42+Math.random()*.16,M=I+v*S+c*B,U=r+G*S+D*B;if(u(I,r,M,U,w*.54,O-1,P,k),k<2&&O>=2&&f<n&&Math.random()<(k===0?.34:.22)){f++;let X=Math.atan2(E-r,F-I)+(Math.random()<.5?-1:1)*ce(.32,.88),j=d*ce(.55,1.05)*(k===0?.85:.65),Z=M+Math.cos(X)*j,_=U+Math.sin(X)*j,re=[[M,U]];u(M,U,Z,_,w*.58,Math.max(2,O-1),re,k+1),h.push({pts:re,level:k+1})}u(M,U,F,E,w*.54,O-1,P,k)}let z=[[$,e]];return u($,e,t,o,a*s*1.15,5,z,0),[{pts:z,level:0},...h]}var yt=new Set,vt=!1;function wt($){for(let e of yt)e.frame($);requestAnimationFrame(wt)}var Ke=class{constructor(e,{z:t=6,bleed:o=0}={}){this.host=e,this.bleed=o,this.cv=document.createElement("canvas"),Object.assign(this.cv.style,{position:"absolute",left:-o+"px",top:-o+"px",pointerEvents:"none",zIndex:String(t)}),e.appendChild(this.cv),this.ctx=this.cv.getContext("2d"),this.items=[],this.persistent=[],this.stepped=!1,this.dark=!1,this.dirty=!1,this.visible=!0,typeof IntersectionObserver<"u"&&new IntersectionObserver(s=>{this.visible=s[0]?.isIntersecting??!0},{rootMargin:"120px"}).observe(this.cv),yt.add(this),vt||(vt=!0,requestAnimationFrame(wt))}size(){let e=this.host.clientWidth+this.bleed*2,t=this.host.clientHeight+this.bleed*2,o=Math.min(2,window.devicePixelRatio||1),s=Math.max(2,Math.round(e*o)),n=Math.max(2,Math.round(t*o));(this.cv.width!==s||this.cv.height!==n)&&(this.cv.width=s,this.cv.height=n,this.cv.style.width=e+"px",this.cv.style.height=t+"px"),this.ctx.setTransform(o,0,0,o,this.bleed*o,this.bleed*o)}add(e){return e.t0=performance.now()+(e.delay||0),this.items.push(e),e}addPersistent(e){return this.persistent.push(e),()=>{let t=this.persistent.indexOf(e);t>=0&&this.persistent.splice(t,1)}}clear(){this.items.length=0,this.dirty=!0}frame(e){if(!(this.items.length>0||this.persistent.length>0)){this.dirty&&(this.size(),this.ctx.clearRect(-this.bleed,-this.bleed,this.host.clientWidth+this.bleed*2,this.host.clientHeight+this.bleed*2),this.dirty=!1);return}if(!this.visible&&this.items.length===0)return;this.size(),this.dirty=!0;let o=this.ctx;o.clearRect(-this.bleed,-this.bleed,this.host.clientWidth+this.bleed*2,this.host.clientHeight+this.bleed*2);let s=this.stepped?Math.floor(e/83.33)*83.33:e;for(let n of this.persistent)n(o,s,this.dark);this.items=this.items.filter(n=>{let a=(s-n.t0)/n.dur;return a>=1?(n.onDone&&!n._done&&(n._done=!0,n.onDone()),!1):(a>=0&&(o.save(),n.draw(o,Be(a,0,1),s,this.dark),o.restore()),!0)})}bolt(e,t,o,s,{dur:n=270,width:a=2.6,jag:h=.22,coreColor:f="#ffffff",midColor:u="#66e4ff",outerColor:z="#2542e8",outerColorDark:I="#3a86ff",anchorFlare:r=!0,taper:F="both",delay:E=0}={}){let w=gt(e,t,o,s,h,5),O=0,P=k=>k<.14?1:k<.25?.28:k<.4?.96:k<.56?.42:k<.66?.78:Math.max(0,(1-(k-.66)/.34)*.72);return this.add({dur:n,delay:E,draw(k,v,G,d){G-O>72&&v>.22&&v<.72&&Math.random()<.65&&(w=gt(e,t,o,s,h*1.08,4),O=G);let c=P(v);if(c<=.01)return;k.lineCap="round",k.lineJoin="round";let D=(B,S,M,U="source-over")=>{k.save(),k.globalCompositeOperation=U,k.strokeStyle=B;for(let{pts:C,level:X}of w){let j=C.length-1,Z=X===0?1:X===1?.52:.3;for(let _=0;_<j;_++){let re=(_+.5)/j,Q=1;X>0||F==="tip"?Q=Math.max(.18,1-re*.85):F==="both"&&(Q=.58+.52*Math.sin(re*Math.PI));let K=Math.max(.45,a*Z*Q*S);k.globalAlpha=Be(c*M*(X===0?1:.82),0,1),k.lineWidth=K,k.beginPath(),k.moveTo(C[_][0],C[_][1]),k.lineTo(C[_+1][0],C[_+1][1]),k.stroke()}}k.restore()};if(d?(D(I,4.6,.17,"lighter"),D(u,2,.56,"lighter"),D(f,.72,1,"lighter")):(D(z,3.6,.11,"source-over"),D(z,1.65,.72,"source-over"),D(u,1.05,.94,"source-over"),D(f,.48,1,"source-over")),r&&v<.65){let B=(1-v/.65)*c,S=[[e,t],[o,s]];for(let[M,U]of S)k.save(),k.globalCompositeOperation=d?"lighter":"source-over",k.globalAlpha=B*.65,k.fillStyle=d?u:z,Xe(k,M,U,9*B+3,2.2*B+.8,.2),k.fill(),k.globalAlpha=B,k.fillStyle="#ffffff",Xe(k,M,U,5.5*B+2,1.3*B+.5,.2),k.fill(),k.restore()}}})}slash(e,t,o,s,{dur:n=280,bend:a=-28,width:h=16,color:f="#e8194a",midColor:u="#ffbe2e",coreColor:z="#ffffff",inkColor:I="#2a0918",delay:r=0}={}){let F=(e+o)/2,E=(t+s)/2,w=o-e,O=s-t,P=Math.hypot(w,O)||1,k=-O/P,v=w/P,G=F+k*a,d=E+v*a,c=S=>{let M=1-S;return[M*M*e+2*M*S*G+S*S*o,M*M*t+2*M*S*d+S*S*s]},D=S=>{let M=2*(1-S)*(G-e)+2*S*(o-G),U=2*(1-S)*(d-t)+2*S*(s-d),C=Math.hypot(M,U)||1;return[-U/C,M/C]},B=(S,M,U,C,X)=>{let Z=[],_=[];for(let re=0;re<=18;re++){let Q=re/18,K=M+(U-M)*Q,[ke,R]=c(K),[W,V]=D(K),J=Math.pow(Math.sin(Q*Math.PI),.72)*(.65+.55*Q),ee=C*J*.5;Z.push([ke+W*ee,R+V*ee]),_.push([ke-W*ee,R-V*ee])}S.beginPath(),S.moveTo(Z[0][0],Z[0][1]);for(let re=1;re<Z.length;re++)S.lineTo(Z[re][0],Z[re][1]);for(let re=_.length-1;re>=0;re--)S.lineTo(_[re][0],_[re][1]);S.closePath(),S.fillStyle=X,S.fill()};return this.add({dur:n,delay:r,draw(S,M,U,C){let X=Be(Math.pow(M*1.45,.55),0,1),j=Be((M-.16)/.84,0,1),Z=M<.6?1:1-(M-.6)/.4;if(X-j<.02)return;let _=h*(1-M*.45);S.save(),C?(S.globalCompositeOperation="lighter",S.globalAlpha=Z*.35,B(S,j,X,_*2.1,f)):(S.globalAlpha=Z*.25,B(S,j,X,_*1.75,f),S.globalAlpha=Z*.75,B(S,j,X,_*1.15,I)),S.globalAlpha=Z*.96,B(S,j,X,_,f),S.globalAlpha=Z,B(S,j,X,_*.62,u),B(S,j,X,_*.32,z),S.restore()}})}hexShatter(e,t,o=34,{dur:s=580,delay:n=0}={}){let a=[];for(let u=0;u<14;u++){let z=u/14*Math.PI*2+ce(-.1,.1),I=z+ce(.28,.56),r=ce(.15,.48)*o,F=ce(.75,1.12)*o,E=(z+I)/2,w=(r+F)*.5,O=Math.cos(E)*w,P=Math.sin(E)*w,k=[[Math.cos(z)*r-O,Math.sin(z)*r-P],[Math.cos(z)*F-O,Math.sin(z)*F-P],[Math.cos(I)*F-O,Math.sin(I)*F-P],[Math.cos(I)*r-O,Math.sin(I)*r-P]];a.push({px0:O,py0:P,poly:k,vx:Math.cos(E)*ce(110,235),vy:Math.sin(E)*ce(110,235)-ce(20,65),rotSpd:ce(-11,11),flipSpd:ce(5,13),tint:u%3===0?"#a8f8ff":u%3===1?"#3ee0ff":"#c4a8ff"})}let f=[...Array(7)].map((u,z)=>{let I=z/7*Math.PI*2+ce(-.2,.2),r=[[0,0]],F=0;for(let E=1;E<=3;E++){F=E/3*o;let w=I+ce(-.22,.22);r.push([Math.cos(w)*F,Math.sin(w)*F])}return r});return this.add({dur:s,delay:n,draw(u,z,I,r){if(z<.24){let P=z/.24;u.save(),u.translate(e,t),u.beginPath();for(let k=0;k<6;k++){let v=k/6*Math.PI*2-Math.PI/6,G=Math.cos(v)*o*(.94+.1*P),d=Math.sin(v)*o*(.94+.1*P);k===0?u.moveTo(G,d):u.lineTo(G,d)}u.closePath(),u.fillStyle=r?"rgba(56, 224, 255, 0.24)":"rgba(32, 190, 240, 0.22)",u.fill(),u.strokeStyle=r?"#7ef4ff":"#1680c8",u.lineWidth=2.6,u.stroke(),u.strokeStyle="#ffffff",u.lineWidth=2.2;for(let k of f){u.beginPath(),u.moveTo(k[0][0],k[0][1]);for(let v=1;v<k.length;v++)u.lineTo(k[v][0]*(.4+.65*P),k[v][1]*(.4+.65*P));u.stroke()}u.restore();return}let F=(z-.24)/.76,E=F*(s*.76)/1e3,w=F<.55?1:1-(F-.55)/.45,O=(1-Math.exp(-E*3.8))/3.8;for(let P of a){let k=e+P.px0+P.vx*O,v=t+P.py0+P.vy*O+220*E*E,G=P.rotSpd*E,d=.28+.72*Math.abs(Math.cos(P.flipSpd*E));u.save(),u.translate(k,v),u.rotate(G),u.scale(1,d),u.globalAlpha=w*.92,u.beginPath(),u.moveTo(P.poly[0][0],P.poly[0][1]);for(let c=1;c<P.poly.length;c++)u.lineTo(P.poly[c][0],P.poly[c][1]);u.closePath(),u.fillStyle=P.tint,u.fill(),u.strokeStyle=r?"#ffffff":"#1b3b72",u.lineWidth=1.4,u.stroke(),u.restore()}}})}impactFrame(e,t,{rMax:o=136,spikes:s=28,dur:n=480,colors:a=["#24f0ff","#a84dff","#ffca2c","#ffffff"],delay:h=0}={}){let f=[...Array(s)].map((r,F)=>({a:F/s*Math.PI*2+ce(-.08,.08),len:ce(.56,1.06),w:ce(.028,.074),col:a[F%a.length]})),u=[...Array(56)].map((r,F)=>({a:F/56*Math.PI*2+ce(-.025,.025),inR:ce(.32,.62),w:ce(.01,.036)})),z=[...Array(4)].map((r,F)=>{let E=F*(Math.PI*.5)+ce(-.35,.35),w=[];for(let O=0;O<=6;O++){let P=O/6,k=E+(O>0&&O<6?ce(-.22,.22):0);w.push({a:k,r:P*.96})}return w}),I=[...Array(14)].map(()=>({a:ce(0,Math.PI*2),dist0:ce(.28,.62),dist1:ce(.88,1.28),sz:ce(2.2,5.2),col:a[Math.floor(ce(0,a.length))]}));return this.add({dur:n,delay:h,draw(r,F,E,w){let O=a[0]||"#24f0ff",P=a[1]||"#a84dff",k=a[2]||"#ffca2c";if(F<.24){let B=F<.12,S=.84+.2*(F/.24),M=o*S;r.save(),r.translate(e,t),r.beginPath(),r.arc(0,0,M,0,Math.PI*2),r.clip(),r.fillStyle=B?"#ffffff":"#0b0a14",r.fillRect(-M,-M,M*2,M*2),r.fillStyle=B?"#090812":"#ffffff";for(let U of u){let C=M*U.inR;r.beginPath(),r.moveTo(Math.cos(U.a-U.w)*(M*1.05),Math.sin(U.a-U.w)*(M*1.05)),r.lineTo(Math.cos(U.a)*C,Math.sin(U.a)*C),r.lineTo(Math.cos(U.a+U.w)*(M*1.05),Math.sin(U.a+U.w)*(M*1.05)),r.closePath(),r.fill()}r.beginPath();for(let U=0;U<s;U++){let C=f[U],X=M*C.len*.88,j=M*(U%2===0?.24:.34),Z=C.a+Math.PI/s,_=Math.cos(C.a)*X,re=Math.sin(C.a)*X,Q=Math.cos(Z)*j,K=Math.sin(Z)*j;U===0?r.moveTo(_,re):r.lineTo(_,re),r.lineTo(Q,K)}r.closePath(),r.fillStyle=B?"#090812":"#ffffff",r.fill(),r.beginPath(),r.arc(0,0,M*(B?.28:.22),0,Math.PI*2),r.fillStyle=B?"#ffffff":"#090812",r.fill(),r.save(),r.strokeStyle=O,r.lineWidth=6.5,r.shadowColor=O,r.shadowBlur=22,r.beginPath(),r.arc(0,0,M*.62,0,Math.PI*2),r.stroke(),r.strokeStyle="#ffffff",r.lineWidth=2,r.stroke(),r.restore(),r.save(),r.strokeStyle="#ffffff",r.shadowColor=O,r.shadowBlur=12,r.lineWidth=2.6,r.lineJoin="miter";for(let U of z){r.beginPath();for(let C=0;C<U.length;C++){let X=Math.cos(U[C].a)*M*U[C].r,j=Math.sin(U[C].a)*M*U[C].r;C===0?r.moveTo(X,j):r.lineTo(X,j)}r.stroke()}r.restore(),r.restore();return}let v=(F-.24)/.76,G=1-Math.pow(1-v,3),d=Math.pow(1-v,1.25),c=o*(.44+.72*G);if(r.save(),r.translate(e,t),d>.08){r.save(),r.beginPath(),r.arc(0,0,c,0,Math.PI*2),r.clip();let B=r.createRadialGradient(0,0,c*.52,0,0,c);B.addColorStop(0,"rgba(255,255,255,0)"),B.addColorStop(.76,w?"rgba(255,255,255,0.03)":"rgba(20,16,38,0.02)"),B.addColorStop(.94,O),B.addColorStop(1,"rgba(255,255,255,0)"),r.globalAlpha=d*(w?.24:.14),r.fillStyle=B,r.fillRect(-c,-c,c*2,c*2),r.strokeStyle=w?"rgba(180, 232, 255, 0.22)":"rgba(40, 32, 68, 0.12)",r.lineWidth=1,r.globalAlpha=d*(1-v*.5);let S=Math.max(18,c*.26);for(let U=-c;U<=c;U+=S){let C=U/c*c*.22*(1-v*.4);r.beginPath(),r.moveTo(-c,U),r.quadraticCurveTo(0,U+C,c,U),r.stroke(),r.beginPath(),r.moveTo(U,-c),r.quadraticCurveTo(U+C,0,U,c),r.stroke()}r.save(),r.rotate(-.62);let M=r.createLinearGradient(-c,0,c,0);M.addColorStop(0,"rgba(255,255,255,0)"),M.addColorStop(.5,w?"rgba(220,235,255,0.28)":"rgba(60,55,88,0.14)"),M.addColorStop(1,"rgba(255,255,255,0)"),r.globalAlpha=d*.65,r.fillStyle=M,r.beginPath(),r.ellipse(c*.15*v,-c*.08,c*.85,11*(1-v*.4),0,0,Math.PI*2),r.fill(),r.restore(),r.restore()}w&&(r.globalCompositeOperation="lighter");let D=Math.max(1.2,7.5-5.5*v);if(r.globalAlpha=d*(w?.72:.48),r.strokeStyle=P,r.lineWidth=D*.85,r.beginPath(),r.arc(2.4*(1-v*.5),1.6*(1-v*.5),Math.max(2,c-2.2),0,Math.PI*2),r.stroke(),r.globalAlpha=d*(w?.92:.72),r.strokeStyle=O,r.lineWidth=D,w&&(r.shadowColor=O,r.shadowBlur=14),r.beginPath(),r.arc(0,0,c,0,Math.PI*2),r.stroke(),r.shadowBlur=0,r.globalAlpha=d*.88,r.strokeStyle="#ffffff",r.lineWidth=Math.max(1,D*.36),r.beginPath(),r.arc(0,0,c-.5,-Math.PI*.82,-Math.PI*.24),r.stroke(),r.beginPath(),r.arc(0,0,c-.5,Math.PI*.16,Math.PI*.64),r.stroke(),v<.55){let B=v/.55;for(let S=0;S<f.length;S+=2){let M=f[S],U=o*(.22+.48*B),C=o*M.len*(.68+.38*B),X=M.w*(1-B*.75);r.globalAlpha=(1-B)*.68,r.beginPath(),r.moveTo(Math.cos(M.a-X)*U,Math.sin(M.a-X)*U),r.lineTo(Math.cos(M.a)*C,Math.sin(M.a)*C),r.lineTo(Math.cos(M.a+X)*U,Math.sin(M.a+X)*U),r.closePath(),r.fillStyle=M.col,r.fill()}}for(let B of I){let S=o*(B.dist0+(B.dist1-B.dist0)*G),M=Math.cos(B.a)*S,U=Math.sin(B.a)*S-v*14;r.save(),r.translate(M,U),r.rotate(B.a),r.globalAlpha=d*.92,r.fillStyle=B.col,r.beginPath(),r.ellipse(0,0,B.sz*1.45,B.sz*.58,0,0,Math.PI*2),r.fill(),r.fillStyle="#ffffff",r.beginPath(),r.ellipse(0,0,B.sz*.65,B.sz*.25,0,0,Math.PI*2),r.fill(),r.restore()}r.restore()}})}compressRings(e,t,{hw:o=74,hh:s=26,dur:n=360,pri:a="#24f0ff",sec:h="#a84dff",delay:f=0}={}){return this.add({dur:n,delay:f,draw(u,z,I,r){let F=1-Math.pow(z,1.5),E=Math.sin(z*Math.PI)*(r?.82:.62);if(!(E<=.01)){u.save(),u.translate(e,t),r&&(u.globalCompositeOperation="lighter");for(let w=0;w<3;w++){let O=(12+w*16)*(.28+.72*F),P=o+O,k=s+O*.85;u.globalAlpha=E*(1-w*.25),u.strokeStyle=w%2===0?a:h,u.lineWidth=Math.max(1.1,2.4-w*.5),u.beginPath(),u.ellipse(0,0,P,k,0,Math.PI*.64,Math.PI*1.36),u.stroke(),u.beginPath(),u.ellipse(0,0,P,k,0,-Math.PI*.36,Math.PI*.36),u.stroke()}u.restore()}}})}ring(e,t,{r0:o=12,r1:s=96,dur:n=380,color:a="#ffbe2e",outerColor:h="#e8194a",width:f=8,aspect:u=1,tilt:z=0,delay:I=0}={}){return this.add({dur:n,delay:I,draw(r,F,E,w){let O=1-Math.pow(1-F,3),P=o+(s-o)*O,k=Math.max(.8,f*(1-F*.88)),v=1-F*F;r.save(),r.translate(e,t),r.rotate(z),r.scale(1,u),w&&(r.globalCompositeOperation="lighter"),r.beginPath(),r.arc(0,0,P,0,Math.PI*2);let G=w?1:.68;r.strokeStyle=h,r.globalAlpha=v*(w?.34:.2),r.lineWidth=k*2.4*G,r.stroke(),r.strokeStyle=a,r.globalAlpha=v*(w?.94:.85),r.lineWidth=k*1.05*G,r.stroke(),r.strokeStyle="#ffffff",r.globalAlpha=v,r.lineWidth=Math.max(.8,k*.36*G),r.stroke(),r.restore()}})}sparks(e,t,{n:o=16,speed:s=240,dur:n=520,colors:a=["#ffbe2e","#ff2855","#34d8ff","#ffffff"],dir:h=0,spread:f=Math.PI*2,size:u=4.5,gravity:z=190,debris:I=!1,delay:r=0}={}){let F=[...Array(o)].map((E,w)=>{let O=h+ce(-f/2,f/2),P=s*ce(.38,1.15);return{vx:Math.cos(O)*P,vy:Math.sin(O)*P,col:a[w%a.length],sz:u*ce(.65,1.35),rot:ce(0,Math.PI*2),rotV:ce(-10,10),isCube:I&&w%3===0}});return this.add({dur:n,delay:r,draw(E,w,O,P){let k=w*n/1e3,v=3.4,G=(1-Math.exp(-k*v))/v,d=Math.exp(-k*v),c=w<.55?1:1-(w-.55)/.45;E.save();for(let D of F){let B=e+D.vx*G,S=t+D.vy*G+.5*z*k*k;if(D.isCube){let Z=D.sz*1.45*(1-w*.55);E.save(),E.translate(B,S),E.rotate(D.rot+D.rotV*k),E.globalAlpha=c,E.fillStyle=P?"#2a3048":"#262033",E.fillRect(-Z*.5,-Z*.5,Z,Z*.72),E.fillStyle=D.col,E.fillRect(-Z*.5,-Z*.5,Z,Z*.26),E.restore();continue}let M=D.vx*d,U=D.vy*d+z*k,C=.042,X=B-M*C,j=S-U*C;E.save(),P&&(E.globalCompositeOperation="lighter"),E.lineCap="round",E.strokeStyle=D.col,E.globalAlpha=c*(P?.5:.4),E.lineWidth=D.sz*1.65*(1-w*.5),E.beginPath(),E.moveTo(X,j),E.lineTo(B,S),E.stroke(),E.globalAlpha=c*.95,E.lineWidth=D.sz*.85*(1-w*.5),E.stroke(),E.strokeStyle="#ffffff",E.globalAlpha=c,E.lineWidth=Math.max(.8,D.sz*.38*(1-w*.5)),E.beginPath(),E.moveTo((X+B)*.5,(j+S)*.5),E.lineTo(B,S),E.stroke(),E.restore()}E.restore()}})}smoke(e,t,{n:o=8,dur:s=760,r:n=14,spread:a=24,rise:h=44,tint:f="cool",delay:u=0}={}){let z=[...Array(o)].map((I,r)=>{let F=r/o*Math.PI*2+ce(-.35,.35);return{ox:Math.cos(F)*ce(.25,1)*a,oy:Math.sin(F)*ce(.2,.8)*a*.6,vx:Math.cos(F)*ce(18,52),vy:-ce(h*.55,h*1.25),r:n*ce(.75,1.38),phase:ce(0,6.28)}});return this.add({dur:s,delay:u,draw(I,r,F,E){let w=r*s/1e3,O=r<.28?.45+r/.28*.72:1.17+(r-.28)*.32,P=r<.32?r/.32:Math.pow(1-(r-.32)/.68,1.35);for(let k of z){let v=e+k.ox+k.vx*w*.75+Math.sin(w*4+k.phase)*3,G=t+k.oy+k.vy*w,d=k.r*O,c=I.createRadialGradient(v-d*.25,G-d*.28,d*.08,v,G,d);if(E){let D=f==="spectral"?`rgba(180, 245, 225, ${.55*P})`:`rgba(210, 206, 232, ${.52*P})`,B=f==="spectral"?`rgba(92, 74, 155, ${.28*P})`:`rgba(108, 102, 134, ${.26*P})`;c.addColorStop(0,D),c.addColorStop(.62,B),c.addColorStop(1,"rgba(80, 76, 110, 0)")}else{let D=f==="spectral"?`rgba(145, 210, 194, ${.65*P})`:`rgba(220, 214, 228, ${.72*P})`,B=f==="spectral"?`rgba(96, 84, 136, ${.42*P})`:`rgba(132, 124, 148, ${.42*P})`;c.addColorStop(0,D),c.addColorStop(.65,B),c.addColorStop(1,"rgba(120, 112, 138, 0)")}I.fillStyle=c,I.beginPath(),I.arc(v,G,d,0,Math.PI*2),I.fill()}}})}homingBolt(e,t,o,s,{dur:n=300,bend:a=55,color:h="#ff2454",midColor:f="#ffbe2e",onHit:u=null,delay:z=0}={}){let I=o-e,r=s-t,F=Math.hypot(I,r)||1,E=-r/F,w=I/F,O=e+I*.28+E*a,P=t+r*.28+w*a,k=e+I*.72+E*(a*.55),v=t+r*.72+w*(a*.55),G=d=>{let c=1-d;return[c*c*c*e+3*c*c*d*O+3*c*d*d*k+d*d*d*o,c*c*c*t+3*c*c*d*P+3*c*d*d*v+d*d*d*s]};return this.add({dur:n,delay:z,onDone:u,draw(d,c,D,B){let S=Be(Math.pow(c,.78),0,1),M=Be(S-.44,0,1),U=16;d.save(),B&&(d.globalCompositeOperation="lighter"),d.lineCap="round";for(let j=0;j<U;j++){let Z=M+(S-M)*j/U,_=M+(S-M)*(j+1)/U,re=G(Z),Q=G(_),K=(j+1)/U;d.strokeStyle=h,d.globalAlpha=K*(B?.55:.42),d.lineWidth=K*12,d.beginPath(),d.moveTo(re[0],re[1]),d.lineTo(Q[0],Q[1]),d.stroke(),d.strokeStyle=f,d.globalAlpha=K*.95,d.lineWidth=K*5.5,d.stroke(),d.strokeStyle="#ffffff",d.globalAlpha=K,d.lineWidth=Math.max(1,K*2.4),d.stroke()}let[C,X]=G(S);d.fillStyle="#ffffff",d.globalAlpha=1,Xe(d,C,X,11,3.4,S*4),d.fill(),d.restore()}})}speedLines(e,t,o,s,{n=9,spreadY:a=22,dur:h=240,color:f="#24d8ff",delay:u=0}={}){let z=[...Array(n)].map(()=>({oy:ce(-a,a),s0:ce(0,.25),s1:ce(.75,1.08),w:ce(1.2,2.8)}));return this.add({dur:h,delay:u,draw(I,r,F,E){let w=1-r;I.save(),E&&(I.globalCompositeOperation="lighter");for(let O of z){let P=O.s0+(O.s1-O.s0)*Be(r*.9,0,1),k=Be(O.s1+r*.15,0,1.15),v=e+(o-e)*P,G=t+(s-t)*P+O.oy,d=e+(o-e)*k,c=t+(s-t)*k+O.oy,D=I.createLinearGradient(v,G,d,c);D.addColorStop(0,"rgba(36, 216, 255, 0)"),D.addColorStop(.6,f),D.addColorStop(1,"#ffffff"),I.strokeStyle=D,I.globalAlpha=w*(E?.95:.85),I.lineWidth=O.w*(1-r*.4),I.beginPath(),I.moveTo(v,G),I.lineTo(d,c),I.stroke()}I.restore()}})}glint(e,t,{r:o=24,dur:s=240,color:n="#ffbe2e",rot:a=.25,delay:h=0}={}){return this.add({dur:s,delay:h,draw(f,u,z,I){let r=u<.35?u/.35:1-(u-.35)/.65;f.save(),I&&(f.globalCompositeOperation="lighter"),f.globalAlpha=r*.85,f.fillStyle=n,Xe(f,e,t,o*r*1.25,o*.22*r,a+u*.35),f.fill(),f.globalAlpha=r,f.fillStyle="#ffffff",Xe(f,e,t,o*r*.85,o*.12*r,a+u*.35),f.fill(),f.restore()}})}drawPentagram(e,t,o,s,n,a,h){if(n<=.01)return;let f=Be(n,0,1);e.save(),e.translate(t,o),h&&(e.globalCompositeOperation="lighter");let u=h?"#7c3aed":"#4a26d4",z=h?"#c084fc":"#8b3dff",I="#eefaff",r=(O,P)=>{e.lineCap="round",e.lineJoin="round",e.strokeStyle=u,e.globalAlpha=(h?.32:.24)*Math.min(1,f*2.2),e.lineWidth=P*4.2,e.beginPath(),O(),e.stroke(),e.strokeStyle=z,e.globalAlpha=.88*Math.min(1,f*2),e.lineWidth=P*1.7,e.beginPath(),O(),e.stroke(),e.strokeStyle=I,e.globalAlpha=.96*Math.min(1,f*2),e.lineWidth=Math.max(1,P*.68),e.beginPath(),O(),e.stroke()},F=Math.PI*2*Be(f*1.25,0,1),E=a*(.45+f*.9);if(r(()=>{e.arc(0,0,s,-Math.PI/2+E*.35,-Math.PI/2+E*.35+F)},2.4),f>.12){let O=Math.PI*2*Be((f-.12)*1.3,0,1);r(()=>{e.arc(0,0,s*.86,Math.PI/2-E*.5,Math.PI/2-E*.5+O)},1.5)}if(f>.22){let P=Math.floor(24*Be((f-.22)/.68,0,1));e.save(),e.rotate(E*.25),r(()=>{for(let k=0;k<P;k++){let v=k/24*Math.PI*2,G=s*(k%4===0?.82:.87),d=s*(k%4===0?1.03:.98);e.moveTo(Math.cos(v)*G,Math.sin(v)*G),e.lineTo(Math.cos(v)*d,Math.sin(v)*d)}},1.2),e.restore()}let w=Be((f-.15)/.8,0,1);if(w>0){let O=[0,2,4,1,3,0],P=[...Array(5)].map((G,d)=>{let c=-Math.PI/2+d*Math.PI*2/5+E*.15;return[Math.cos(c)*s*.84,Math.sin(c)*s*.84]}),k=5,v=w*k;r(()=>{for(let G=0;G<k;G++){let d=Be(v-G,0,1);if(d<=0)break;let c=P[O[G]],D=P[O[G+1]];e.moveTo(c[0],c[1]),e.lineTo(c[0]+(D[0]-c[0])*d,c[1]+(D[1]-c[1])*d)}},2.6);for(let G=0;G<5;G++)if(v>=G+.25){let[d,c]=P[O[G]];e.save(),e.globalAlpha=.95,e.fillStyle="#ffffff",Xe(e,d,c,9+f*6,2.5+f*1.5,a*2),e.fill(),e.restore()}}e.restore()}drawCrater(e,t,o,s,n,a){if(n<=.01)return;e.save(),e.translate(t,o),e.globalAlpha=n;let h=e.createRadialGradient(0,0,s*.35,0,0,s*1.12);a?(h.addColorStop(0,"rgba(6, 5, 14, 0.8)"),h.addColorStop(.58,"rgba(34, 26, 62, 0.42)"),h.addColorStop(1,"rgba(18, 14, 34, 0)")):(h.addColorStop(0,"rgba(36, 28, 48, 0.32)"),h.addColorStop(.55,"rgba(72, 62, 86, 0.16)"),h.addColorStop(1,"rgba(72, 62, 86, 0)")),e.fillStyle=h,e.beginPath(),e.arc(0,0,s*1.12,0,Math.PI*2),e.fill();let f=[{a:.18,len:1.02,w:5,kinks:[.06,-.09,.07,-.04],fork:.42},{a:.92,len:.88,w:4.2,kinks:[-.08,.11,-.05,.03],fork:-.48},{a:1.62,len:1.08,w:5.4,kinks:[.09,-.07,.08,-.06],fork:.38},{a:2.38,len:.82,w:3.8,kinks:[-.07,-.05,.1,-.03],fork:0},{a:3.04,len:1.04,w:4.8,kinks:[.05,.09,-.1,.05],fork:-.4},{a:3.82,len:.9,w:4.2,kinks:[-.09,.06,-.08,.04],fork:.46},{a:4.62,len:1,w:5,kinks:[.08,-.1,.06,-.05],fork:-.44},{a:5.42,len:.86,w:3.6,kinks:[-.06,.08,-.04,.03],fork:0}],u=a?"#7e76a8":"#241c30",z=a?"rgba(180,170,230,0.35)":"rgba(255,250,242,0.55)";for(let r of f){let F=s*.46,E=s*r.len*.68,w=[[Math.cos(r.a)*F,Math.sin(r.a)*F]],O=r.a;for(let v=0;v<r.kinks.length;v++){O+=r.kinks[v];let G=F+E*(v+1)/r.kinks.length;w.push([Math.cos(O)*G,Math.sin(O)*G])}let P=[],k=[];for(let v=0;v<w.length;v++){let G=v/(w.length-1),d=r.w*Math.pow(1-G,1.35)*.5,c=w[v],D=w[Math.min(w.length-1,v+1)],B=w[Math.max(0,v-1)],S=D[0]-B[0],M=D[1]-B[1],U=Math.hypot(S,M)||1,C=-M/U,X=S/U;P.push([c[0]+C*d,c[1]+X*d]),k.push([c[0]-C*d,c[1]-X*d])}e.strokeStyle=z,e.lineWidth=1.1,e.beginPath(),e.moveTo(P[0][0]+.8,P[0][1]+.8);for(let v=1;v<P.length;v++)e.lineTo(P[v][0]+.8,P[v][1]+.8);e.stroke(),e.fillStyle=u,e.beginPath(),e.moveTo(P[0][0],P[0][1]);for(let v=1;v<P.length;v++)e.lineTo(P[v][0],P[v][1]);for(let v=k.length-1;v>=0;v--)e.lineTo(k[v][0],k[v][1]);if(e.closePath(),e.fill(),r.fork){let v=w[2],G=r.a+r.fork,d=s*.24,c=v[0]+Math.cos(G+.08)*d*.5,D=v[1]+Math.sin(G+.08)*d*.5,B=v[0]+Math.cos(G-.06)*d,S=v[1]+Math.sin(G-.06)*d,M=-Math.sin(G),U=Math.cos(G);e.beginPath(),e.moveTo(v[0]+M*1.4,v[1]+U*1.4),e.lineTo(c+M*.7,D+U*.7),e.lineTo(B,S),e.lineTo(c-M*.7,D-U*.7),e.lineTo(v[0]-M*1.4,v[1]-U*1.4),e.closePath(),e.fill()}}e.strokeStyle=a?"rgba(130, 118, 172, 0.45)":"rgba(32, 24, 44, 0.5)",e.lineWidth=2;for(let r=0;r<5;r++){let F=r*1.26+.15;e.beginPath(),e.arc(0,0,s*.68,F,F+.65),e.stroke()}let I=[[.78,-.32,11,7,.4],[-.76,.36,12,8,-.5],[.4,.8,10,7,1.1],[-.52,-.72,11,7,.8],[.68,.58,8,5,-.2],[-.82,-.2,8,5,.5],[.14,-.82,9,6,-.9],[-.22,.82,8,5,.3]];for(let[r,F,E,w,O]of I)e.save(),e.translate(r*s*.9,F*s*.9),e.rotate(O),e.fillStyle=a?"#383254":"#554c66",e.strokeStyle=a?"#110e1c":"#1b1526",e.lineWidth=1.5,e.beginPath(),e.moveTo(-E*.55,w*.32),e.lineTo(-E*.22,-w*.58),e.lineTo(E*.52,-w*.22),e.lineTo(E*.36,w*.52),e.closePath(),e.fill(),e.fillStyle=a?"#5b5282":"#857b98",e.beginPath(),e.moveTo(-E*.52,w*.1),e.lineTo(-E*.22,-w*.56),e.lineTo(E*.48,-w*.22),e.lineTo(0,-w*.05),e.closePath(),e.fill(),e.stroke(),e.restore();e.restore()}};var Qe=`#version 300 es
in vec2 aPos;
out vec2 vUv;
void main() {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}`,Ot=`#version 300 es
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
}`,Ft=`#version 300 es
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
}`,_t=`#version 300 es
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
}`,$e=class{constructor(){if(this.cv=document.createElement("canvas"),this.cv.id="glass-field-gl",this.cv.setAttribute("aria-hidden","true"),Object.assign(this.cv.style,{position:"fixed",inset:"0",width:"100vw",height:"100vh",pointerEvents:"none",zIndex:"0"}),document.body.prepend(this.cv),this.gl=this.cv.getContext("webgl2",{alpha:!0,premultipliedAlpha:!0,antialias:!1,depth:!1,stencil:!1,powerPreference:"high-performance"}),this.ok=!1,!this.gl)return;let e=this.gl;this.halfFloat=!!e.getExtension("EXT_color_buffer_float"),this.internalFmt=this.halfFloat?e.RGBA16F:e.RGBA8,this.texType=this.halfFloat?e.HALF_FLOAT:e.UNSIGNED_BYTE;let t=(a,h)=>{let f=e.createShader(a);if(e.shaderSource(f,h),e.compileShader(f),!e.getShaderParameter(f,e.COMPILE_STATUS))throw new Error("GlassFieldGL shader error: "+e.getShaderInfoLog(f));return f},o=(a,h)=>{let f=e.createProgram();if(e.attachShader(f,t(e.VERTEX_SHADER,a)),e.attachShader(f,t(e.FRAGMENT_SHADER,h)),e.linkProgram(f),!e.getProgramParameter(f,e.LINK_STATUS))throw new Error("GlassFieldGL link error: "+e.getProgramInfoLog(f));return f};this.prScene=o(Qe,Ot),this.prKawase=o(Qe,Ft),this.prComp=o(Qe,_t),this.vao=e.createVertexArray(),e.bindVertexArray(this.vao);let s=e.createBuffer();e.bindBuffer(e.ARRAY_BUFFER,s),e.bufferData(e.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),e.STATIC_DRAW),e.enableVertexAttribArray(0),e.vertexAttribPointer(0,2,e.FLOAT,!1,0,0),e.bindVertexArray(null);let n=(a,h)=>{let f={};for(let u of h)f[u]=e.getUniformLocation(a,u);return f};this.uScene=n(this.prScene,["uRes","uTime","uDark","uSolo","uElPri","uElSec","uElDeep","uElHot","uWaveU","uPrevPri","uPrevSec","uPrevDeep","uPillCount"]),this.uScene.uPills=e.getUniformLocation(this.prScene,"uPills[0]"),this.uScene.uPillMeta=e.getUniformLocation(this.prScene,"uPillMeta[0]"),this.uKawase=n(this.prKawase,["uTex","uTexel","uOff"]),this.uComp=n(this.prComp,["uScene","uB1","uB2","uB3","uDark"]),this.dark=!1,this.solo=!1,this.stepped=!1,this.el={id:"arcane",pri:[.64,.22,1],sec:[.95,.34,1],deep:[.3,.06,.64],hot:[1,.94,1]},this.prevEl={pri:[...this.el.pri],sec:[...this.el.sec],deep:[...this.el.deep]},this.waveStart=-1,this.waveDur=580,this.waveFreeze=null,this.pillData=new Float32Array(64),this.pillMeta=new Float32Array(64),this.pillCount=0,this.pillNodes=[],this.rectsDirty=!0,this.w=0,this.h=0,this.cssW=1,this.cssH=1,this.targets=null,this.t0=performance.now(),this.ok=!0,this._bindEvents(),this._resize(),this._start()}_bindEvents(){let e=()=>{this.rectsDirty=!0};window.addEventListener("scroll",e,{passive:!0}),window.addEventListener("resize",()=>{this._resize(),this.rectsDirty=!0},{passive:!0})}trackPills(e){this.pillNodes=[...e].filter(Boolean),this.rectsDirty=!0}setElement(e,{wave:t=!1}={}){e&&(t&&this.el&&e.id!==this.el.id&&(this.prevEl={pri:[...this.el.pri],sec:[...this.el.sec],deep:[...this.el.deep]},this.waveStart=performance.now(),this.waveFreeze=null,this.rectsDirty=!0),this.el=e)}triggerWave(e=null,t=null){e&&(this.prevEl={pri:[...e.pri],sec:[...e.sec],deep:[...e.deep]}),this.waveFreeze=typeof t=="number"?t:null,this.waveStart=performance.now(),this.rectsDirty=!0}setTheme(e){this.dark=!!e}setSolo(e){this.solo=!!e}_makeTex(e,t){let o=this.gl,s=o.createTexture();return o.bindTexture(o.TEXTURE_2D,s),o.texImage2D(o.TEXTURE_2D,0,this.internalFmt,e,t,0,o.RGBA,this.texType,null),o.texParameteri(o.TEXTURE_2D,o.TEXTURE_MIN_FILTER,o.LINEAR),o.texParameteri(o.TEXTURE_2D,o.TEXTURE_MAG_FILTER,o.LINEAR),o.texParameteri(o.TEXTURE_2D,o.TEXTURE_WRAP_S,o.CLAMP_TO_EDGE),o.texParameteri(o.TEXTURE_2D,o.TEXTURE_WRAP_T,o.CLAMP_TO_EDGE),s}_makeFbo(e){let t=this.gl,o=t.createFramebuffer();t.bindFramebuffer(t.FRAMEBUFFER,o);let s=[];return e.forEach((n,a)=>{t.framebufferTexture2D(t.FRAMEBUFFER,t.COLOR_ATTACHMENT0+a,t.TEXTURE_2D,n,0),s.push(t.COLOR_ATTACHMENT0+a)}),t.drawBuffers(s),t.bindFramebuffer(t.FRAMEBUFFER,null),o}_destroyTargets(){if(!this.targets)return;let e=this.gl;for(let t of Object.keys(this.targets)){let o=this.targets[t];o.fbo&&e.deleteFramebuffer(o.fbo),o.tex&&e.deleteTexture(o.tex),o.tex2&&e.deleteTexture(o.tex2)}this.targets=null}_resize(){if(!this.ok)return;this.cssW=Math.max(1,window.innerWidth),this.cssH=Math.max(1,window.innerHeight);let e=Math.min(1,window.devicePixelRatio||1),t=Math.max(64,Math.round(this.cssW*e)),o=Math.max(64,Math.round(this.cssH*e));if(t===this.w&&o===this.h&&this.targets)return;this.w=t,this.h=o,this.cv.width=t,this.cv.height=o,this._destroyTargets();let s=this._makeTex(t,o),n=this._makeTex(t,o),a=Math.max(16,t>>1),h=Math.max(16,o>>1),f=Math.max(8,t>>2),u=Math.max(8,o>>2),z=Math.max(4,t>>3),I=Math.max(4,o>>3),r=this._makeTex(a,h),F=this._makeTex(f,u),E=this._makeTex(z,I);this.targets={scene:{fbo:this._makeFbo([s,n]),tex:s,tex2:n,w:t,h:o},b1:{fbo:this._makeFbo([r]),tex:r,w:a,h},b2:{fbo:this._makeFbo([F]),tex:F,w:f,h:u},b3:{fbo:this._makeFbo([E]),tex:E,w:z,h:I}}}_syncPills(){if(!this.rectsDirty)return;this.rectsDirty=!1;let e=0,t=this.cssH,o=this.cssW;for(let s=0;s<this.pillNodes.length&&e<16;s++){let n=this.pillNodes[s];if(!n||!n.isConnected)continue;let a=n.getBoundingClientRect();if(a.width<12||a.height<10||a.bottom<-40||a.top>t+40||a.right<-40||a.left>o+40)continue;let h=e*4;this.pillData[h]=a.left+a.width*.5,this.pillData[h+1]=a.top+a.height*.5,this.pillData[h+2]=a.width*.5,this.pillData[h+3]=a.height*.5;let f=Math.min(a.height*.5,Number(n.dataset.glassRad)||18),u=n.classList.contains("on")||n.classList.contains("lit")||n.classList.contains("checked")||n.classList.contains("charging")?1:.45;this.pillMeta[h]=f,this.pillMeta[h+1]=u,this.pillMeta[h+2]=1,this.pillMeta[h+3]=0,e++}this.pillCount=e}_kawasePass(e,t,o,s,n){let a=this.gl;a.bindFramebuffer(a.FRAMEBUFFER,t.fbo),a.viewport(0,0,t.w,t.h),a.useProgram(this.prKawase),a.activeTexture(a.TEXTURE0),a.bindTexture(a.TEXTURE_2D,e),a.uniform1i(this.uKawase.uTex,0),a.uniform2f(this.uKawase.uTexel,1/o,1/s),a.uniform1f(this.uKawase.uOff,n),a.drawArrays(a.TRIANGLES,0,3)}_render(e){if(!this.ok||!this.targets||document.hidden)return;this._syncPills();let t=this.gl,o=this.targets,s=(e-this.t0)*.001;this.stepped&&(s=Math.floor(s*12)/12),t.bindVertexArray(this.vao),t.disable(t.BLEND),t.bindFramebuffer(t.FRAMEBUFFER,o.scene.fbo),t.viewport(0,0,o.scene.w,o.scene.h),t.useProgram(this.prScene);let n=this.uScene;t.uniform2f(n.uRes,this.cssW,this.cssH),t.uniform1f(n.uTime,s),t.uniform1f(n.uDark,this.dark?1:0),t.uniform1f(n.uSolo,this.solo?1:0),t.uniform3fv(n.uElPri,this.el.pri),t.uniform3fv(n.uElSec,this.el.sec),t.uniform3fv(n.uElDeep,this.el.deep),t.uniform3fv(n.uElHot,this.el.hot);let a=-1;if(typeof this.waveFreeze=="number")a=this.waveFreeze;else if(this.waveStart>=0){let h=(e-this.waveStart)/this.waveDur;h>=1?this.waveStart=-1:h>=0&&(a=1-Math.pow(1-h,2.2))}t.uniform1f(n.uWaveU,a),t.uniform3fv(n.uPrevPri,this.prevEl.pri),t.uniform3fv(n.uPrevSec,this.prevEl.sec),t.uniform3fv(n.uPrevDeep,this.prevEl.deep),t.uniform1i(n.uPillCount,this.pillCount),t.uniform4fv(n.uPills,this.pillData),t.uniform4fv(n.uPillMeta,this.pillMeta),t.drawArrays(t.TRIANGLES,0,3),this._kawasePass(o.scene.tex2,o.b1,o.scene.w,o.scene.h,1.25),this._kawasePass(o.b1.tex,o.b2,o.b1.w,o.b1.h,1.75),this._kawasePass(o.b2.tex,o.b3,o.b2.w,o.b2.h,2.25),t.bindFramebuffer(t.FRAMEBUFFER,null),t.viewport(0,0,this.w,this.h),t.clearColor(0,0,0,0),t.clear(t.COLOR_BUFFER_BIT),t.useProgram(this.prComp),t.activeTexture(t.TEXTURE0),t.bindTexture(t.TEXTURE_2D,o.scene.tex),t.uniform1i(this.uComp.uScene,0),t.activeTexture(t.TEXTURE1),t.bindTexture(t.TEXTURE_2D,o.b1.tex),t.uniform1i(this.uComp.uB1,1),t.activeTexture(t.TEXTURE2),t.bindTexture(t.TEXTURE_2D,o.b2.tex),t.uniform1i(this.uComp.uB2,2),t.activeTexture(t.TEXTURE3),t.bindTexture(t.TEXTURE_2D,o.b3.tex),t.uniform1i(this.uComp.uB3,3),t.uniform1f(this.uComp.uDark,this.dark?1:0),t.drawArrays(t.TRIANGLES,0,3),t.bindVertexArray(null)}_start(){let e=0,t=o=>{o-e>450&&(this.rectsDirty=!0,e=o),this._render(o),requestAnimationFrame(t)};requestAnimationFrame(t)}};var _e={arcane:{id:"arcane",label:"Arcane",aura:"arcane",sfx:"arcane",pri:[.64,.22,1],sec:[.95,.34,1],deep:[.3,.06,.64],hot:[1,.94,1],ink:[.16,.05,.28],hex:{pri:"#a84dff",sec:"#f056ff",light:"#f0c4ff",deep:"#4c129e",darkInk:"#18082e",sparks:["#a84dff","#f056ff","#e4b6ff","#ffffff"],ring:"#f0c4ff",ringOut:"#9c2eff",boltMid:"#e8b6ff",boltOut:"#7e22ff",boltDark:"#d874ff",slash:"#a83dff",slashMid:"#f486ff",cubeRim:"#d874ff",crest0:"#f2c4ff",crest1:"#a83dff",crest2:"#5812b8"},crystal:{f0D:"#df8cff",f0L:"#cc66ff",f1D:"#9a36f0",f1L:"#8020d8",f2D:"#4c1288",f2L:"#3a0c6e",f3D:"#2d0a56",f3L:"#240748",f4D:"#6e20c4",f4L:"#5814a8",f5D:"#f8dcff",f5L:"#efc6ff",t0D:"#fff2ff",t0L:"#f7d8ff",t1D:"#b850ff",t1L:"#9c34f2",t2D:"#4c1494",t2L:"#400e7e",glow:"#d45cff",glint:"#e69cff",runeD:"rgba(238, 198, 255, 0.78)",runeL:"rgba(138, 52, 214, 0.62)",lineD:"rgba(212, 152, 255, 0.54)",lineL:"rgba(148, 62, 224, 0.46)",innerD:"rgba(196, 128, 255, 0.36)",innerL:"rgba(156, 76, 228, 0.34)",nodeD:"rgba(236, 196, 255, 0.70)",nodeL:"rgba(154, 62, 232, 0.60)"},zCleave:{g0:"#9c28ff",g1:"#f062ff",g2:"#6a12d8",glow:"#d454ff",ink:"#1a062c",whipD:"#f8d2ff",whipL:"#a838ff"}},thunder:{id:"thunder",label:"Thunder",aura:"volt",sfx:"cyan",pri:[.08,.9,.96],sec:[1,.76,.16],deep:[.05,.32,.56],hot:[1,.99,.88],ink:[.05,.18,.24],hex:{pri:"#24f0ff",sec:"#ffca2c",light:"#c2fcff",deep:"#0e4c86",darkInk:"#091826",sparks:["#24f0ff","#ffca2c","#98f8ff","#ffffff"],ring:"#b8fcff",ringOut:"#1698ff",boltMid:"#c4fbff",boltOut:"#1688ff",boltDark:"#38f2ff",slash:"#1698ff",slashMid:"#ffcf38",cubeRim:"#38f2ff",crest0:"#e2ffff",crest1:"#24dcff",crest2:"#0e58b8"},crystal:{f0D:"#9efcff",f0L:"#62e8ff",f1D:"#18a8f0",f1L:"#1084d8",f2D:"#0d4488",f2L:"#0a3670",f3D:"#07224d",f3L:"#051a3c",f4D:"#1c78c8",f4L:"#1462b0",f5D:"#fff6c4",f5L:"#ffe68c",t0D:"#ffffff",t0L:"#e6fcff",t1D:"#38dcff",t1L:"#18b4f0",t2D:"#0d4288",t2L:"#0a3674",glow:"#28f0ff",glint:"#9ef8ff",runeD:"rgba(196, 250, 255, 0.82)",runeL:"rgba(14, 124, 178, 0.68)",lineD:"rgba(92, 236, 255, 0.56)",lineL:"rgba(14, 148, 198, 0.48)",innerD:"rgba(255, 212, 92, 0.40)",innerL:"rgba(218, 148, 18, 0.38)",nodeD:"rgba(255, 224, 120, 0.78)",nodeL:"rgba(20, 148, 198, 0.65)"},zCleave:{g0:"#ff8c12",g1:"#ffd838",g2:"#ff5c10",glow:"#ffaa18",ink:"#1a0c04",whipD:"#fff6ba",whipL:"#ffae18"}},solar:{id:"solar",label:"Solar",aura:"solar",sfx:"solar",pri:[1,.22,.3],sec:[1,.72,.14],deep:[.48,.04,.14],hot:[1,.96,.84],ink:[.22,.04,.08],hex:{pri:"#ff3454",sec:"#ffbe2e",light:"#ffe0a8",deep:"#7a0c26",darkInk:"#240810",sparks:["#ff3454","#ffbe2e","#ff8c42","#ffffff"],ring:"#ffe0a8",ringOut:"#e8194a",boltMid:"#ffe294",boltOut:"#e8194a",boltDark:"#ff6438",slash:"#e8194a",slashMid:"#ffbe2e",cubeRim:"#ff7040",crest0:"#fff0b8",crest1:"#ff5a30",crest2:"#a80c30"},crystal:{f0D:"#ffcf70",f0L:"#ffb048",f1D:"#ff3856",f1L:"#e62044",f2D:"#8a0e2c",f2L:"#6e0a22",f3D:"#4a0618",f3L:"#3a0412",f4D:"#c81c40",f4L:"#a61432",f5D:"#fff0c2",f5L:"#ffe09a",t0D:"#fff6dc",t0L:"#ffedd0",t1D:"#ff5a3c",t1L:"#e83828",t2D:"#7a0a24",t2L:"#62081c",glow:"#ff4258",glint:"#ffd888",runeD:"rgba(255, 224, 174, 0.82)",runeL:"rgba(196, 32, 64, 0.66)",lineD:"rgba(255, 134, 112, 0.56)",lineL:"rgba(214, 42, 74, 0.48)",innerD:"rgba(255, 198, 78, 0.40)",innerL:"rgba(222, 128, 22, 0.36)",nodeD:"rgba(255, 218, 124, 0.78)",nodeL:"rgba(214, 42, 74, 0.64)"},zCleave:{g0:"#e8194a",g1:"#ffbe2e",g2:"#ff4a18",glow:"#ff5432",ink:"#22060c",whipD:"#ffe8a2",whipL:"#e82848"}}},kt=["arcane","thunder","solar"],Tt="arcane",Ht=new Set;function St(){return _e[Tt]||_e.arcane}function et($){let e=_e[$]?$:"arcane";Tt=e;let t=_e[e];for(let o of Ht)o(t,e);return t}var Mt={solar:{top:"#fffef2",mid:"#ffcf33",bot:"#ff2b55",stroke:"#171122",shadow:"#e5134d"},cyan:{top:"#ffffff",mid:"#78f2ff",bot:"#1e78ff",stroke:"#0c1830",shadow:"#1b85f0"},thunder:{top:"#ffffff",mid:"#ffdf5c",bot:"#18c8ff",stroke:"#0d162c",shadow:"#e89614"},spectral:{top:"#f4fffb",mid:"#3cf0b4",bot:"#7b4dff",stroke:"#151930",shadow:"#7b4dff"},arcane:{top:"#ffffff",mid:"#f08cff",bot:"#7822e8",stroke:"#160a2a",shadow:"#c434ff"},impact:{top:"#ffffff",mid:"#ffe478",bot:"#ff1f4a",stroke:"#110c1c",shadow:"#110c1c"},overdrive:{top:"#ffffff",mid:"#fff08a",bot:"#ff2442",stroke:"#120b1c",shadow:"#ff9618"}},Ut=0;function At($,{x:e="50%",y:t="14%",palette:o="solar",size:s=30,tilt:n=-11,zIndex:a=20}={}){let h=Mt[o]||Mt.solar,f="sfx-g-"+ ++Ut,u=[...$],z=Math.max(130,u.length*s*1.12+56),I=s*2.2,r=document.createElement("div");r.className="sfx-pop",Object.assign(r.style,{position:"absolute",left:typeof e=="number"?e+"px":e,top:typeof t=="number"?t+"px":t,width:z+"px",height:I+"px",marginLeft:-z/2+"px",marginTop:-I/2+"px",pointerEvents:"none",zIndex:String(a),transformOrigin:"50% 60%"});let F=u.map((P,k)=>{let v="\u30A1\u30A3\u30A5\u30A7\u30A9\u30C3\u30E3\u30E5\u30E7\u30FB".includes(P),G=P==="!"||P==="\uFF01",d=(k%2===0?-2:2.2)+(v?3.2:0)-(G?2.5:0),c=v?s*.78:G?s*1.16:s*(1+(k===0?.14:0));return`<tspan dx="${(k===0?0:-s*.05).toFixed(1)}" dy="${d.toFixed(1)}" font-size="${c.toFixed(1)}">${P}</tspan>`}).join(""),E=z/2,w=I*.62,O=`font-family="'Noto Sans CJK JP Black', 'Noto Sans CJK JP', 'Noto Sans JP', 'Hiragino Kaku Gothic StdN', ui-sans-serif, system-ui, sans-serif" font-weight="900" font-style="italic" text-anchor="middle"`;return r.innerHTML=`<svg width="${z}" height="${I}" viewBox="0 0 ${z} ${I}" overflow="visible" aria-hidden="true">
    <defs>
      <linearGradient id="${f}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="${h.top}"/>
        <stop offset="50%" stop-color="${h.mid}"/>
        <stop offset="100%" stop-color="${h.bot}"/>
      </linearGradient>
    </defs>
    <g transform="translate(${E}, ${w}) skewX(-12) rotate(${n})">
      <text x="5" y="6" ${O} fill="${h.shadow}" stroke="${h.stroke}" stroke-width="${(s*.26).toFixed(1)}" stroke-linejoin="round" paint-order="stroke fill" opacity="0.94">${F}</text>
      <text x="0" y="0" ${O} fill="url(#${f})" stroke="${h.stroke}" stroke-width="${(s*.22).toFixed(1)}" stroke-linejoin="round" paint-order="stroke fill">${F}</text>
    </g>
  </svg>`,r}function Ct($,e,t={}){let{dur:o=780,scale:s=1}=t,n=At(e,t);$.appendChild(n);let a=n.animate([{opacity:0,transform:`scale(${.35*s}, ${1.55*s}) translateY(10px)`},{opacity:1,transform:`scale(${1.18*s}, ${.88*s}) translateY(-4px)`,offset:.14},{opacity:1,transform:`scale(${.98*s}, ${1.03*s}) translate(-2px, -2px)`,offset:.28},{opacity:1,transform:`scale(${1.02*s}, ${.99*s}) translate(2px, -4px)`,offset:.48},{opacity:1,transform:`scale(${1*s}) translateY(-6px)`,offset:.72},{opacity:0,transform:`scale(${1.12*s}, ${.86*s}) translateY(-16px)`}],{duration:o,easing:"cubic-bezier(0.16, 1, 0.3, 1)",fill:"forwards"});return a.onfinish=()=>n.remove(),n}function Et($,e,t={}){let{tremble:o=2.2,scale:s=1}=t,n=At(e,{zIndex:14,...t});$.appendChild(n),n.animate([{opacity:0,transform:`scale(${.4*s}, ${1.5*s}) translateY(12px)`},{opacity:1,transform:`scale(${1.15*s}, ${.92*s}) translateY(-3px)`,offset:.55},{opacity:1,transform:`scale(${s}) translateY(0)`}],{duration:240,easing:"cubic-bezier(0.16, 1, 0.3, 1)",fill:"forwards"});let a=n.animate([{transform:`scale(${s}) translate(${-o}px, ${-o*.6}px)`},{transform:`scale(${s*1.04}) translate(${o}px, ${o*.5}px)`},{transform:`scale(${s*.99}) translate(${-o*.6}px, ${o*.7}px)`},{transform:`scale(${s*1.03}) translate(${o*.8}px, ${-o*.5}px)`}],{duration:190,iterations:1/0,delay:230,easing:"steps(2)"});return{el:n,remove(){a.cancel(),n.remove()}}}var Nt={lv1:"sounds/lv1-ignite.wav",lv2:"sounds/lv2-overclock.wav",lv3:"sounds/lv3-max.wav",lv3Alt:"sounds/lv3-max-alt.wav",aura:"sounds/aura-storm.wav",bolt1:"sounds/bolt-1.wav",bolt2:"sounds/bolt-2.wav",bolt3:"sounds/bolt-3.wav",flash:"sounds/flash-step.wav",beamDeadlock:"sounds/beam-deadlock.wav",beamSweep:"sounds/beam-sweep.wav",beamPush:"sounds/beam-push.wav",beamBreak:"sounds/beam-break.wav",beamBreakAlt:"sounds/beam-break-alt.wav",sealAwake:"sounds/seal-awake.wav",sealImplode:"sounds/seal-implode.wav",sealDetonate:"sounds/seal-detonate.wav",sealEmbers:"sounds/seal-embers.wav",toggleFlashStep:"sounds/toggle-flashstep.wav",toggleBoom:"sounds/toggle-boom.wav",toggleLock:"sounds/toggle-lock.wav",toggleOff:"sounds/toggle-off.wav",parryClang:"sounds/parry-clang.wav",parryCrush:"sounds/parry-crush.wav",parryChain:"sounds/parry-chain.wav",dropHover:"sounds/drop-hover.wav",dropImpact:"sounds/drop-impact.wav",dropVerify:"sounds/drop-verify.wav"},tt=class{constructor(){this.ctx=null,this.muted=!1,this.noiseBuf=null,this.onEvent=null,this.buffers=new Map,this._loading=!1,this._boltIdx=0}_emit(e,...t){this.onEvent&&this.onEvent(e,...t)}_loadSamples(e){if(!(this._loading||!e||typeof fetch!="function")){this._loading=!0;for(let[t,o]of Object.entries(Nt))fetch(new URL(o.replace(/^sounds\//,""),this.base||new URL("sounds/",document.baseURI))).then(s=>s.ok?s.arrayBuffer():null).then(s=>s?e.decodeAudioData(s):null).then(s=>{s&&this.buffers.set(t,s)}).catch(()=>{})}}_playSample(e,{vol:t=.72,rate:o=1}={}){let s=this.ensure();if(!s)return!1;let n=this.buffers.get(e);if(!n)return!1;let a=s.createBufferSource();a.buffer=n,a.playbackRate.value=o;let h=s.createGain();return h.gain.value=t,a.connect(h).connect(s.destination),a.start(s.currentTime),!0}ensure(){if(this.muted)return null;if(!this.ctx){let e=window.AudioContext||window.webkitAudioContext;if(!e)return null;this.ctx=new e,this._loadSamples(this.ctx)}if(this.ctx.state==="suspended"&&this.ctx.resume().catch(()=>{}),!this.noiseBuf&&this.ctx){let e=this.ctx.sampleRate,t=this.ctx.createBuffer(1,e*1.2,e),o=t.getChannelData(0);for(let s=0;s<o.length;s++)o[s]=Math.random()*2-1;this.noiseBuf=t}return this.ctx}unleash(){if(this._emit("unleash"),this._playSample("lv3Alt",{vol:.72,rate:1.04}))return;let e=this.ensure();if(!e)return;let t=e.currentTime,o=e.createOscillator(),s=e.createGain();o.type="sawtooth",o.frequency.setValueAtTime(175,t),o.frequency.exponentialRampToValueAtTime(34,t+.34),s.gain.setValueAtTime(.28,t),s.gain.exponentialRampToValueAtTime(.001,t+.38);let n=e.createBiquadFilter();n.type="lowpass",n.frequency.setValueAtTime(420,t),o.connect(n).connect(s).connect(e.destination),o.start(t),o.stop(t+.4);let a=e.createBufferSource();a.buffer=this.noiseBuf;let h=e.createBiquadFilter();h.type="bandpass",h.frequency.setValueAtTime(1800,t),h.frequency.exponentialRampToValueAtTime(280,t+.25);let f=e.createGain();f.gain.setValueAtTime(.24,t),f.gain.exponentialRampToValueAtTime(.001,t+.28),a.connect(h).connect(f).connect(e.destination),a.start(t),a.stop(t+.3)}crackle(e=1){this._emit("crackle",e);let t=["bolt1","bolt2","bolt3"],o=t[this._boltIdx++%t.length];if(this._playSample(o,{vol:.36,rate:.94+Math.random()*.14*e}))return;let s=this.ensure();if(!s)return;let n=s.currentTime,a=s.createBufferSource();a.buffer=this.noiseBuf;let h=s.createBiquadFilter();h.type="bandpass",h.frequency.setValueAtTime(2400*e,n),h.Q.value=3.2;let f=s.createGain();f.gain.setValueAtTime(.08,n),f.gain.exponentialRampToValueAtTime(.001,n+.065),a.connect(h).connect(f).connect(s.destination),a.start(n),a.stop(n+.07)}beamSweep(e=1){this._emit("beamSweep",e),!this._playSample("beamSweep",{vol:.44,rate:.92+e*.16})&&this.crackle(e)}beamPush(){this._emit("beamPush"),!this._playSample("beamPush",{vol:.78})&&this.levelUp(2)}beamBreak(){this._emit("beamBreak"),!this._playSample("beamBreak",{vol:.92})&&this.levelUp(3)}sealAwake(){this._emit("sealAwake"),!this._playSample("sealAwake",{vol:.72})&&this.levelUp(1)}sealImplode(){this._emit("sealImplode"),!this._playSample("sealImplode",{vol:.78})&&this.sealPulse(.75)}sealDetonate(){this._emit("sealDetonate"),!this._playSample("sealDetonate",{vol:.94})&&this.unleash()}toggleFlashStep(){this._emit("toggleFlashStep"),!this._playSample("toggleFlashStep",{vol:.78})&&this.flashStep(!0)}toggleBoom(){this._emit("toggleBoom"),!this._playSample("toggleBoom",{vol:.88})&&this.levelUp(2)}toggleOff(){this._emit("toggleOff"),!this._playSample("toggleOff",{vol:.72})&&this.flashStep(!1)}parryClang(){this._emit("parryClang"),!this._playSample("parryClang",{vol:.84})&&this.crackle(1.5)}parryCrush(){this._emit("parryCrush"),!this._playSample("parryCrush",{vol:.9})&&this.shatter()}parryChain(){this._emit("parryChain"),!this._playSample("parryChain",{vol:.94})&&this.levelUp(3)}dropHover(){this._emit("dropHover"),!this._playSample("dropHover",{vol:.78})&&this.sealImplode()}dropImpact(){this._emit("dropImpact"),!this._playSample("dropImpact",{vol:.95})&&this.unleash()}dropVerify(){this._emit("dropVerify"),!this._playSample("dropVerify",{vol:.86})&&this.parryClang()}levelUp(e){if(this._emit("levelUp",e),e===1&&this._playSample("lv1",{vol:.72})||e===2&&this._playSample("lv2",{vol:.8})||e===3&&this._playSample("lv3",{vol:.9}))return;let t=this.ensure();if(!t)return;let o=t.currentTime;(e===1?[523.25,659.25]:e===2?[659.25,880]:[587.33,880,1174.66,1760]).forEach((n,a)=>{let h=t.createOscillator(),f=t.createGain();h.type=e===3?"triangle":"sine",h.frequency.setValueAtTime(n,o+a*.035),e===3&&h.frequency.exponentialRampToValueAtTime(n*1.015,o+.45),f.gain.setValueAtTime(e===3?.12:.09,o+a*.035),f.gain.exponentialRampToValueAtTime(.001,o+(e===3?.55:.22)+a*.035),h.connect(f).connect(t.destination),h.start(o+a*.035),h.stop(o+.65)}),e===3&&this.unleash()}shatter(){let e=this.ensure();if(!e)return;let t=e.currentTime;[1920,2640,3380,4120].forEach((o,s)=>{let n=e.createOscillator(),a=e.createGain();n.type="sine",n.frequency.setValueAtTime(o,t+s*.018),n.frequency.exponentialRampToValueAtTime(o*.72,t+.18+s*.018),a.gain.setValueAtTime(.07,t+s*.018),a.gain.exponentialRampToValueAtTime(.001,t+.2+s*.018),n.connect(a).connect(e.destination),n.start(t+s*.018),n.stop(t+.24)}),this.slash(1.15)}puff(){let e=this.ensure();if(!e)return;let t=e.currentTime,o=e.createBufferSource();o.buffer=this.noiseBuf;let s=e.createBiquadFilter();s.type="lowpass",s.frequency.setValueAtTime(900,t),s.frequency.exponentialRampToValueAtTime(220,t+.22);let n=e.createGain();n.gain.setValueAtTime(.11,t),n.gain.exponentialRampToValueAtTime(.001,t+.24),o.connect(s).connect(n).connect(e.destination),o.start(t),o.stop(t+.25)}flashStep(e){if(this._emit("flashStep",e),this._playSample("flash",{vol:.72,rate:e?1.04:.92}))return;let t=this.ensure();if(!t)return;let o=t.currentTime,s=t.createOscillator(),n=t.createGain();s.type="sine",s.frequency.setValueAtTime(e?540:1280,o),s.frequency.exponentialRampToValueAtTime(e?1960:420,o+.085),n.gain.setValueAtTime(.13,o),n.gain.exponentialRampToValueAtTime(.001,o+.11),s.connect(n).connect(t.destination),s.start(o),s.stop(o+.12),this.crackle(1.4)}slash(e=1){let t=this.ensure();if(!t)return;let o=t.currentTime,s=t.createBufferSource();s.buffer=this.noiseBuf;let n=t.createBiquadFilter();n.type="bandpass",n.Q.value=2.4,n.frequency.setValueAtTime(3600*e,o),n.frequency.exponentialRampToValueAtTime(620*e,o+.14);let a=t.createGain();a.gain.setValueAtTime(.16,o),a.gain.exponentialRampToValueAtTime(.001,o+.16),s.connect(n).connect(a).connect(t.destination),s.start(o),s.stop(o+.18)}homing(){let e=this.ensure();if(!e)return;let t=e.currentTime,o=e.createOscillator(),s=e.createGain();o.type="triangle",o.frequency.setValueAtTime(920,t),o.frequency.exponentialRampToValueAtTime(1640,t+.24),s.gain.setValueAtTime(.08,t),s.gain.exponentialRampToValueAtTime(.001,t+.27),o.connect(s).connect(e.destination),o.start(t),o.stop(t+.28)}jab(){let e=this.ensure();if(!e)return;let t=e.currentTime,o=e.createOscillator(),s=e.createGain();o.type="triangle",o.frequency.setValueAtTime(480+Math.random()*240,t),o.frequency.exponentialRampToValueAtTime(160,t+.04),s.gain.setValueAtTime(.06,t),s.gain.exponentialRampToValueAtTime(.001,t+.045),o.connect(s).connect(e.destination),o.start(t),o.stop(t+.05)}sealPulse(e){let t=this.ensure();if(!t)return;let o=t.currentTime,s=t.createOscillator(),n=t.createGain();s.type="sine";let a=220+e*540;s.frequency.setValueAtTime(a,o),s.frequency.exponentialRampToValueAtTime(a*1.18,o+.09),n.gain.setValueAtTime(.06+e*.05,o),n.gain.exponentialRampToValueAtTime(.001,o+.11),s.connect(n).connect(t.destination),s.start(o),s.stop(o+.12)}cutIn(){let e=this.ensure();if(!e)return;let t=e.currentTime;[440,659.25,1108.73,1760].forEach((o,s)=>{let n=e.createOscillator(),a=e.createGain();n.type="sawtooth";let h=e.createBiquadFilter();h.type="lowpass",h.frequency.value=2600,n.frequency.setValueAtTime(o,t+s*.015),a.gain.setValueAtTime(.055,t+s*.015),a.gain.exponentialRampToValueAtTime(.001,t+.34),n.connect(h).connect(a).connect(e.destination),n.start(t+s*.015),n.stop(t+.36)})}elementShift(e="arcane"){this._emit("elementShift",e);let t=this.ensure();if(!t)return;let o=t.currentTime;if(e==="thunder"){let a=t.createOscillator(),h=t.createGain();a.type="sawtooth";let f=t.createBiquadFilter();f.type="bandpass",f.Q.value=3.2,f.frequency.setValueAtTime(2800,o),f.frequency.exponentialRampToValueAtTime(720,o+.14),a.frequency.setValueAtTime(2180,o),a.frequency.exponentialRampToValueAtTime(340,o+.09),a.frequency.exponentialRampToValueAtTime(1640,o+.22),h.gain.setValueAtTime(.14,o),h.gain.exponentialRampToValueAtTime(.001,o+.26),a.connect(f).connect(h).connect(t.destination),a.start(o),a.stop(o+.28),this.crackle(1.65),setTimeout(()=>this.crackle(1.25),70);return}if(e==="solar"){let a=t.createBufferSource();a.buffer=this.noiseBuf;let h=t.createBiquadFilter();h.type="bandpass",h.Q.value=1.6,h.frequency.setValueAtTime(340,o),h.frequency.exponentialRampToValueAtTime(2150,o+.14),h.frequency.exponentialRampToValueAtTime(520,o+.42);let f=t.createGain();f.gain.setValueAtTime(.001,o),f.gain.linearRampToValueAtTime(.22,o+.07),f.gain.exponentialRampToValueAtTime(.001,o+.44),a.connect(h).connect(f).connect(t.destination),a.start(o),a.stop(o+.46);let u=t.createOscillator(),z=t.createGain();u.type="sine",u.frequency.setValueAtTime(132,o),u.frequency.exponentialRampToValueAtTime(42,o+.3),z.gain.setValueAtTime(.26,o),z.gain.exponentialRampToValueAtTime(.001,o+.34),u.connect(z).connect(t.destination),u.start(o),u.stop(o+.36);return}[587.33,880,1318.51,1760].forEach((a,h)=>{let f=t.createOscillator(),u=t.createGain();f.type=h%2===0?"sine":"triangle",f.frequency.setValueAtTime(a*.996,o+h*.022),f.frequency.exponentialRampToValueAtTime(a*1.012,o+.36),u.gain.setValueAtTime(.001,o+h*.022),u.gain.linearRampToValueAtTime(.068-h*.01,o+h*.022+.035),u.gain.exponentialRampToValueAtTime(.001,o+.44),f.connect(u).connect(t.destination),f.start(o+h*.022),f.stop(o+.46)});let s=t.createOscillator(),n=t.createGain();s.type="sine",s.frequency.setValueAtTime(155,o),s.frequency.exponentialRampToValueAtTime(56,o+.32),n.gain.setValueAtTime(.18,o),n.gain.exponentialRampToValueAtTime(.001,o+.36),s.connect(n).connect(t.destination),s.start(o),s.stop(o+.38)}comboTick(e=1){let t=this.ensure();if(!t)return;let o=t.currentTime,s=[0,2,4,7,9,12,14,16,19,21,24],n=s[Math.min(s.length-1,Math.max(0,(e-1)%s.length))],a=e>11?1.25:1,h=440*Math.pow(2,n/12)*a,f=t.createOscillator(),u=t.createGain();if(f.type="triangle",f.frequency.setValueAtTime(h,o),f.frequency.exponentialRampToValueAtTime(h*1.12,o+.055),u.gain.setValueAtTime(.075,o),u.gain.exponentialRampToValueAtTime(.001,o+.085),f.connect(u).connect(t.destination),f.start(o),f.stop(o+.095),e>0&&e%5===0){let z=t.createOscillator(),I=t.createGain();z.type="sine",z.frequency.setValueAtTime(h*2,o),I.gain.setValueAtTime(.055,o),I.gain.exponentialRampToValueAtTime(.001,o+.16),z.connect(I).connect(t.destination),z.start(o),z.stop(o+.18)}}},Ie=new tt;var ot=`/* Aura Clash UI: the stylesheet every control's shadow root adopts.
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
`;var Xt=typeof __SOUNDS__=="string"?__SOUNDS__:"../sounds/";function Wt(){let $=document.documentElement,e={dark:$.dataset.auraTheme==="dark",stepped:$.dataset.auraMotion==="twos",el:_e[$.dataset.auraElement]?$.dataset.auraElement:"arcane"},t=new Set,o=new Set,s=null;Ie.base=new URL(Xt,import.meta.url),et(e.el),document.head.append(Object.assign(document.createElement("style"),{textContent:":where(html, body){overflow-x:clip}"}));let n=null,a=w=>{w.adoptedStyleSheets!==void 0&&typeof CSSStyleSheet=="function"&&"replaceSync"in CSSStyleSheet.prototype?(n||(n=new CSSStyleSheet,n.replaceSync(ot)),w.adoptedStyleSheets=[n]):w.prepend(Object.assign(document.createElement("style"),{textContent:ot}))},h=w=>w==="thunder"?1:w==="solar"?2:0,f=()=>{for(let w of o)w({...e})};function u(w){e.dark=w==="dark"||w===!0;for(let O of t)O._applyTheme();s?.setTheme(e.dark),f()}function z(w){e.stepped=w==="twos"||w===!0;for(let O of t)O._applyMotion();s&&(s.stepped=e.stepped),f()}function I(w,{wave:O=!1}={}){let P=_e[e.el],k=et(w);e.el=k.id;for(let v of t)v._applyElement(k);return s?.setElement(k,{wave:O&&P.id!==k.id}),P.id!==k.id&&Ie.elementShift?.(k.id),f(),k.id}let r=".unleash, .meter .pill, .tp, .tabs, .ki input, .seal-btn, .toast, .drop-zone, .drop-verified, .copy-bar";function F(){s&&s.trackPills([...t].flatMap(w=>[...w.shadowRoot.querySelectorAll(r)]))}function E(w=!0){return w&&!s?(s=new $e,s.setSolo(!1),s.setTheme(e.dark),s.stepped=e.stepped,s.setElement(_e[e.el]),F()):!w&&s&&(s.cv?.remove(),s.ok=!1,s=null),!!s}return addEventListener("resize",()=>{for(let w of t)w._layout();s&&(s.rectsDirty=!0)}),{version:"1.0.0",ELEMENTS:_e,ELEMENT_KEYS:kt,state:e,sound:Ie,instances:t,adopt:a,elStyleIdx:h,trackPills:F,setTheme:u,setMotion:z,setElement:I,get theme(){return e.dark?"dark":"paper"},get motion(){return e.stepped?"twos":"smooth"},get element(){return e.el},get muted(){return Ie.muted},set muted(w){Ie.muted=!!w,f()},field:E,get fieldOn(){return!!s},get glass(){return s},sounds(w){Ie.base=new URL(w,document.baseURI),Ie._loading=!1,Ie.buffers?.clear?.(),Ie.ctx&&Ie._loadSamples(Ie.ctx)},on(w){return o.add(w),()=>o.delete(w)},AuraLayer:Ye,registerAura:bt,VfxCanvas:Ke,spawnSfx:Ct,mountLiveSfx:Et,getElement:St}}var de=window.AuraClash||=Wt();function qt($){return new Proxy(document,{get(e,t){if(t==="getElementById")return s=>$.getElementById(s);if(t==="querySelector")return s=>$.querySelector(s);if(t==="querySelectorAll")return s=>$.querySelectorAll(s);let o=Reflect.get(e,t);return typeof o=="function"?o.bind(e):o}})}var De=class extends HTMLElement{connectedCallback(){if(this._built){de.instances.add(this),de.trackPills();return}this._built=!0;let e=this.constructor,t=this.attachShadow({mode:"open"});de.adopt(t);let o=this._body=document.createElement("div");o.className="ac-body",o.innerHTML=`<section class="cell" data-k="${e.key}">${e.markup}</section><p class="sr" aria-live="polite"></p>`,t.append(o),this._cell=o.firstElementChild,this._live=o.lastElementChild,this._auras=[],this._fxs=[],this._layouts=[],de.instances.add(this),this._applyTheme(),this._applyMotion(),o.dataset.el=de.state.el;let s={},n=this,a={root:t,body:o,cell:this._cell,host:this,document:qt(t),soloKey:this.hasAttribute("featured")?e.key:null,state:de.state,ELEMENTS:de.ELEMENTS,getElement:de.getElement,elStyleIdx:de.elStyleIdx,sound:de.sound,spawnSfx:de.spawnSfx,mountLiveSfx:de.mountLiveSfx,layoutCallbacks:this._layouts,api:new Proxy(s,{set(f,u,z){f[u]=z;for(let[I,r]of Object.entries(Object.getOwnPropertyDescriptors(z)))I in e.prototype&&!(I in HTMLElement.prototype)||I in HTMLElement.prototype&&I!=="focus"&&I!=="blur"||Object.defineProperty(n,I,{...r,configurable:!0});return!0}}),makeAura:(f,u)=>{let z=de.registerAura(new de.AuraLayer(f,u));return z.dark=de.state.dark,z.stepped=de.state.stepped,z._followEl=u?.followElement!==!1,z._followEl&&de.ELEMENTS[de.state.el]&&z.setPalette(de.ELEMENTS[de.state.el].aura),u?.mode==="brushRibbon"&&(z.p2=de.elStyleIdx(de.state.el)),this._auras.push(z),z},makeFx:(f,u)=>{let z=new de.VfxCanvas(f,u);return z.dark=de.state.dark,z.stepped=de.state.stepped,this._fxs.push(z),z},shake(f,u=6,z=260){f?.animate([{transform:`translate(${u}px, ${-u*.7}px)`},{transform:`translate(${-u*.9}px, ${u*.6}px)`},{transform:`translate(${u*.65}px, ${u*.4}px)`},{transform:`translate(${-u*.4}px, ${-u*.3}px)`},{transform:"translate(0, 0)"}],{duration:z,easing:"linear"})},flashHot:(f,u=900)=>{f?.classList.add("hot"),this.classList.add("aura-hot"),this.style.zIndex="6",clearTimeout(this._hotTimer),this._hotTimer=setTimeout(()=>{f?.classList.remove("hot"),this.classList.remove("aura-hot"),this.style.zIndex=""},u)},rgbRecoil(f){f&&(f.classList.remove("rgb-hit"),f.offsetWidth,f.classList.add("rgb-hit"),clearTimeout(f._rgbTimer),f._rgbTimer=setTimeout(()=>f.classList.remove("rgb-hit"),155))},emit:(f,u)=>this.dispatchEvent(new CustomEvent(f,{detail:u,bubbles:!0,composed:!0})),announce:f=>{this._live.textContent="",requestAnimationFrame(()=>{this._live.textContent=f})}};this._ctx=a;let h=this._cell.querySelector(".line");h&&new MutationObserver(()=>this.dispatchEvent(new CustomEvent("aura-status",{detail:h.textContent,bubbles:!0,composed:!0}))).observe(h,{childList:!0,characterData:!0,subtree:!0}),this.setup(a),this.bridge?.(a),new ResizeObserver(()=>this._layout()).observe(this),de.trackPills()}disconnectedCallback(){de.instances.delete(this),de.trackPills()}_layout(){cancelAnimationFrame(this._lr),this._lr=requestAnimationFrame(()=>{for(let e of this._layouts)e();de.glass&&(de.glass.rectsDirty=!0)})}_applyTheme(){this._body?.classList.toggle("dark",de.state.dark);for(let e of this._auras||[])e.dark=de.state.dark;for(let e of this._fxs||[])e.dark=de.state.dark}_applyMotion(){for(let e of this._auras||[])e.stepped=de.state.stepped;for(let e of this._fxs||[])e.stepped=de.state.stepped}_applyElement(e){if(!this._body)return;this._body.dataset.el=e.id;for(let o of this._auras)o._followEl!==!1&&o.setPalette(e.aura),o.mode===8&&(o.p2=de.elStyleIdx(e.id));let t=["dv-cr-0","dv-cr-1","dv-cr-2"].map(o=>this.shadowRoot.getElementById(o));[e.hex.crest0,e.hex.crest1,e.hex.crest2].forEach((o,s)=>t[s]?.setAttribute("stop-color",o)),this.onElement?.(e)}};function Oe($,e){return customElements.get($)||customElements.define($,e),e}var Vt=`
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
`,at=class extends De{static key="meter";static markup=Vt;setup(e){let{document:t,soloKey:o,state:s,ELEMENTS:n,getElement:a,elStyleIdx:h,sound:f,spawnSfx:u,mountLiveSfx:z,layoutCallbacks:I,api:r,makeAura:F,makeFx:E,shake:w,flashHot:O,rgbRecoil:P,announce:k}=e;(()=>{let v=t.getElementById("s-meter"),G=v.closest(".cell"),d=v.querySelector(".meter"),c=d.querySelector(".pill"),D=d.querySelector(".fill"),B=d.querySelector(".lv"),S=t.getElementById("l-meter"),M=140,U=36,C=M+U/2,X=136,j=104,Z=92,_=F(d,{mode:"flameBar",palette:"solar",height:20,speed:1.3,z:4}),re=E(d,{z:2,bleed:140}),Q=E(d,{z:7,bleed:160}),K=0,ke=100,R=0,W=e.host.hasAttribute("demo")&&(!o||o==="meter"),V=0,J=0,ee=0,se=0,pe=0,be=0,we=0,ve=null,ne=()=>Math.max(120,c.offsetWidth||d.clientWidth);function Se(p,x){ve&&(ve.remove(),ve=null),p&&(ve=z(d,p,x))}let Te=[{ox:.14,a:2.32,len:84,w:5,minLv:2,kinks:[.1,-.14,.08]},{ox:.34,a:1.92,len:74,w:4.5,minLv:2,kinks:[-.09,.12,-.07]},{ox:.52,a:1.54,len:92,w:5.6,minLv:2,kinks:[.08,-.11,.1]},{ox:.68,a:1.18,len:78,w:4.8,minLv:2,kinks:[-.11,.09,-.08]},{ox:.86,a:.78,len:88,w:5.2,minLv:2,kinks:[.09,.12,-.1]},{ox:.04,a:2.75,len:105,w:6,minLv:3,kinks:[-.08,.14,-.1]},{ox:.96,a:.38,len:108,w:6,minLv:3,kinks:[.08,-.14,.1]},{ox:.24,a:2.08,len:66,w:4.2,minLv:3,kinks:[.12,-.08,.06]},{ox:.78,a:.96,len:72,w:4.4,minLv:3,kinks:[-.12,.08,-.06]},{ox:.44,a:1.72,len:64,w:4,minLv:3,kinks:[-.07,-.11,.09]},{ox:.6,a:1.34,len:68,w:4.2,minLv:3,kinks:[.07,.11,-.09]}],Le=[...Array(30)].map((p,x)=>({x:-.12+x/29*1.24+(Math.random()-.5)*.04,y:Math.random(),vy:.38+Math.random()*.65,sz:3.8+Math.random()*6.2,rot:Math.random()*6.28,rv:(Math.random()-.5)*8.5,isShard:x%3===0,col:x%3===0?"#ffdf58":x%2===0?"#ff3358":"#38e4ff",alpha:0}));function l(p,x,y,A,N,{phase:L,speed:fe,color:ae,core:he,ampY:ie,width:Y,alpha:ge}){if(ge<=.01)return;let ue=48,Ae=y*.001*fe+L,le=42,Ce=x+le*2,me=2.4;p.save(),A&&(p.globalCompositeOperation="lighter");let ye=[],Re=()=>{if(ye.length<3){ye=[];return}let Ee=(xe,ze,Fe)=>{let Pe=[],He=[];for(let Me=0;Me<ye.length;Me++){let Ne=Me/(ye.length-1),Ge=Math.pow(Math.sin(Ne*Math.PI),.78),Ue=xe*Ge*.5,We=ye[Math.max(0,Me-1)],qe=ye[Math.min(ye.length-1,Me+1)],ft=qe[0]-We[0],pt=qe[1]-We[1],ct=Math.hypot(ft,pt)||1,dt=-pt/ct,ht=ft/ct;Pe.push([ye[Me][0]+dt*Ue,ye[Me][1]+ht*Ue]),He.push([ye[Me][0]-dt*Ue,ye[Me][1]-ht*Ue])}p.beginPath(),p.moveTo(Pe[0][0],Pe[0][1]);for(let Me=1;Me<Pe.length;Me++)p.lineTo(Pe[Me][0],Pe[Me][1]);for(let Me=He.length-1;Me>=0;Me--)p.lineTo(He[Me][0],He[Me][1]);p.closePath(),p.globalAlpha=Fe*ge,p.fillStyle=ze,p.fill()};Ee(Y*(A?3.2:2.1),ae,A?.24:.22),Ee(Y*1.15,ae,.86),Ee(Y*.42,he,.98),ye=[]};for(let Ee=0;Ee<=ue;Ee++){let xe=Ee/ue,ze=Math.sin(xe*Math.PI),Fe=xe*Math.PI*2*me-Ae*6.5,Pe=Math.cos(Fe);if(N==="front"?Pe>=-.06:Pe<=.06){let Me=-le+xe*Ce,Ne=Math.sin(xe*17-Ae*14)*5.2*ze,Ge=C+Math.sin(Fe)*ie*(.42+.68*ze)-ze*12+Ne;ye.push([Me,Ge])}else Re()}Re(),p.restore()}re.addPersistent((p,x,y)=>{let A=ne(),N=R>=3?1:R===2?.72:0;if(V+=(N-V)*.1,V>.02){let Y=.72+.28*Math.sin(x*.012);p.save();let ge=p.createRadialGradient(A*.5,C+14,16,A*.5,C+24,A*.64);ge.addColorStop(0,y?`rgba(255, 110, 24, ${.28*V*Y})`:`rgba(38, 22, 48, ${.24*V})`),ge.addColorStop(.55,y?`rgba(232, 25, 74, ${.12*V})`:`rgba(232, 60, 24, ${.08*V})`),ge.addColorStop(1,"rgba(0,0,0,0)"),p.fillStyle=ge,p.beginPath(),p.ellipse(A*.5,C+24,A*.66,56,0,0,Math.PI*2),p.fill();for(let ue of Te){if(R<ue.minLv)continue;let Ae=ue.ox*A,le=M+U-2,Ce=R>=3?1.12:.76,me=[[Ae,le]],ye=ue.a;for(let xe=0;xe<ue.kinks.length;xe++){ye+=ue.kinks[xe];let ze=ue.len*Ce*(xe+1)/ue.kinks.length;me.push([Ae+Math.cos(ye)*ze,le+Math.sin(ye)*ze*.72])}let Re=[],Ee=[];for(let xe=0;xe<me.length;xe++){let ze=xe/(me.length-1),Fe=ue.w*(R>=3?1.18:.9)*Math.pow(1-ze,1.3)*.5,Pe=me[xe],He=me[Math.min(me.length-1,xe+1)],Me=me[Math.max(0,xe-1)],Ne=He[0]-Me[0],Ge=He[1]-Me[1],Ue=Math.hypot(Ne,Ge)||1,We=-Ge/Ue,qe=Ne/Ue;Re.push([Pe[0]+We*Fe,Pe[1]+qe*Fe]),Ee.push([Pe[0]-We*Fe,Pe[1]-qe*Fe])}p.globalAlpha=V,p.fillStyle=y?"#1a1226":"#21182c",p.beginPath(),p.moveTo(Re[0][0],Re[0][1]);for(let xe=1;xe<Re.length;xe++)p.lineTo(Re[xe][0],Re[xe][1]);for(let xe=Ee.length-1;xe>=0;xe--)p.lineTo(Ee[xe][0],Ee[xe][1]);p.closePath(),p.fill(),p.strokeStyle=R>=3?"#ffcb38":"#ff6a22",p.lineWidth=R>=3?1.8:1.1,p.globalAlpha=V*Y*(R>=3?.95:.65),p.beginPath(),p.moveTo(me[0][0],me[0][1]);for(let xe=1;xe<me.length-1;xe++)p.lineTo(me[xe][0],me[xe][1]);p.stroke()}p.restore()}let L=R>=3?1:R===2?.45:0;if(J+=(L-J)*.1,J>.02){let Y=A*.5,ge=C-12,ue=R>=3?28:16,Ae=Math.floor(x/70);p.save(),y&&(p.globalCompositeOperation="lighter");for(let le=0;le<ue;le++){let Ce=Math.sin(le*12.9898+Ae*78.233)*43758.5453,me=Ce-Math.floor(Ce),ye=le/ue*Math.PI*2+(me-.5)*.14,Re=(148+me*48)*(Math.abs(Math.cos(ye))*.76+.54),Ee=Re+(44+me*54)*(R>=3?1.15:.75),ze=le%4===0?"#38e4ff":le%2===0?"#ffbe2e":y?"#ff2a55":"#261b34";p.strokeStyle=ze,p.globalAlpha=J*(.28+.4*me)*(y?.85:.58),p.lineWidth=1.2+me*2,p.beginPath(),p.moveTo(Y+Math.cos(ye)*Re,ge+Math.sin(ye)*Re*.54),p.lineTo(Y+Math.cos(ye)*Ee,ge+Math.sin(ye)*Ee*.54),p.stroke()}p.restore()}let fe=a();R>=2&&l(p,A,x,y,"back",{phase:0,speed:R>=3?1.45:.9,color:fe.hex.pri,core:fe.hex.light,ampY:R>=3?52:34,width:R>=3?6.2:4.2,alpha:R>=3?.9:.65}),R>=3&&l(p,A,x,y,"back",{phase:Math.PI,speed:-1.65,color:fe.hex.sec,core:"#ffffff",ampY:58,width:5.2,alpha:.88});let ae=R>=3?1:R===2?.85:R===1?.35:0,he=.016,ie=R>=3?2.35:R===2?1.45:.75;for(let Y of Le){if(Y.alpha+=(ae-Y.alpha)*.1,Y.alpha<.02)continue;Y.y+=Y.vy*ie*he,Y.y>1&&(Y.y=0,Y.x=-.14+Math.random()*1.28),Y.rot+=Y.rv*ie*he;let ge=Y.x*A+Math.sin(x*.007+Y.rot)*(R>=3?11:6),ue=C+58-Y.y*(R>=3?240:R===2?175:100),Ae=Math.sin(Y.y*Math.PI)*Y.alpha,le=Y.sz*(R>=3?1.25:R===2?1.05:.75);if(p.save(),p.translate(ge,ue),p.globalAlpha=Ae*(Y.isShard?.96:.92),Y.isShard){y&&(p.globalCompositeOperation="lighter");let Ce=le*(R>=3?6.2:4),me=p.createLinearGradient(0,-Ce,0,Ce*.4);me.addColorStop(0,"#ffffff"),me.addColorStop(.45,Y.col),me.addColorStop(1,"rgba(255,200,50,0)"),p.fillStyle=me,p.beginPath(),p.moveTo(0,-Ce),p.lineTo(le*.42,0),p.lineTo(0,Ce*.45),p.lineTo(-le*.42,0),p.closePath(),p.fill()}else p.rotate(Y.rot),p.fillStyle=y?"#3c3458":"#352c48",p.strokeStyle=R>=3?"#ffda48":R===2?"#ff8828":"#17121f",p.lineWidth=R>=3?1.8:1.35,p.beginPath(),p.moveTo(-le,le*.35),p.lineTo(-le*.3,-le*.85),p.lineTo(le*.9,-le*.3),p.lineTo(le*.48,le*.75),p.closePath(),p.fill(),p.stroke();p.restore()}}),Q.addPersistent((p,x,y)=>{let A=ne(),N=a();R>=2&&l(p,A,x,y,"front",{phase:0,speed:R>=3?1.45:.9,color:N.hex.pri,core:N.hex.light,ampY:R>=3?52:34,width:R>=3?6.2:4.2,alpha:R>=3?.94:.72}),R>=3&&l(p,A,x,y,"front",{phase:Math.PI,speed:-1.65,color:N.hex.sec,core:"#ffffff",ampY:58,width:5.2,alpha:.92})});function te(){let p=ne();_.place(-X,-j,p+X*2,M+U+j+Z,{cx:X+p/2,cy:j+C,hw:p/2,hh:U/2,r:U/2}),_.p1=X+K/100*p}I.push(te),te();function i(p=1,x="normal"){let y=ne(),A=Math.max(40,K/100*y);for(let N=0;N<p;N++){let L,fe,ae,he,ie=2.2,Y=230,ge=.26;if(x==="ultra"||x==="wild"){let le=x==="ultra",Ce=Math.random();if(Ce<.34)L=-34+Math.random()*(y*.36),ae=y*.6+Math.random()*(y*.54),fe=C+(Math.random()-.5)*(le?88:60),he=C+(Math.random()-.5)*(le?96:66),ie=le?2.9+Math.random()*1:2.4,Y=270,ge=.28;else if(Ce<.62)L=12+Math.random()*(y-24),ae=L+(Math.random()-.5)*145,fe=C+(Math.random()-.5)*24,he=M-(le?76+Math.random()*88:54+Math.random()*54),ie=le?2.6:2.1,Y=230,ge=.31;else if(Ce<.84){let me=Math.random()<.5;L=me?y-6:6,ae=me?y+(le?82+Math.random()*56:48+Math.random()*38):-(le?82+Math.random()*56:48+Math.random()*38),fe=C+(Math.random()-.5)*20,he=C+(Math.random()-.5)*(le?105:70),ie=le?2.8:2.2,Y=240,ge=.29}else L=24+Math.random()*(y-48),ae=L+(Math.random()-.5)*95,fe=M+U,he=M+U+(le?54+Math.random()*44:38+Math.random()*28),ie=2.4,Y=220,ge=.3}else{let le=65+Math.random()*145;L=Math.max(8,Math.random()*Math.max(20,A-le*.45)),ae=Math.min(A+24,L+le),fe=C-6+(Math.random()-.5)*44,he=C+(Math.random()-.5)*52}let ue=a(),Ae=Math.random()<.45;Q.bolt(L,fe,ae,he,{dur:Y,width:ie,jag:ge,midColor:Ae?ue.hex.light:ue.hex.boltMid,outerColor:Ae?ue.hex.sec:ue.hex.boltOut,outerColorDark:Ae?ue.hex.sec:ue.hex.boltDark})}}function H(p,x=!1){R=p;let y=["LV.0","LV.1","LV.2","LV.3 MAX!"];if(B.textContent=y[R]||"LV.3 MAX!",d.classList.toggle("l1",R===1),d.classList.toggle("l2",R===2),d.classList.toggle("l3",R===3),!o||o==="meter"){let fe=t.getElementById("x-steps");fe&&fe.querySelectorAll("span[data-st]").forEach(ae=>{ae.classList.toggle("on",Number(ae.dataset.st)===R)})}B.classList.remove("pop"),B.offsetWidth,R>0&&(B.classList.add("pop"),setTimeout(()=>B.classList.remove("pop"),320));let A=ne(),N=K/100*A,L=a();if(R===0){_.setPalette(L.aura),_.height=18,_.level=.35,_.speed=1.2,_.on=!1,Se(null),S.textContent="Charging super gauge. Click bar or pick a stage.";return}R===1?(_.setPalette(L.aura),_.height=36,_.level=1.15,_.speed=1.55,_.on=!0,Se(null),x||(f.levelUp(1),w(d,3.5,160),Q.ring(N,C,{r0:10,r1:66,dur:320,color:L.hex.sec,outerColor:L.hex.pri,width:6.5}),Q.glint(N,C,{r:26,dur:240,color:L.hex.light}),i(1,"normal"),Q.sparks(N,C,{n:14,speed:210,dur:400,dir:-Math.PI*.72,spread:1.5,colors:L.hex.sparks}),u(d,"\u30B4\u30C3!",{x:N+18,y:M-42,palette:L.sfx,size:22,tilt:-10,dur:580})),S.textContent=`LV.1 \u2014 ${L.label} ki ignited.`):R===2?(_.setPalette(L.aura),_.height=74,_.level=2.28,_.speed=2.3,_.on=!0,Se("\u30B4\u30B4\u30B4\u30C3!",{x:A*.78,y:M-68,palette:L.sfx,size:26,tilt:-9,tremble:1.8}),x||(O(G,1200),f.levelUp(2),f.unleash(),w(v,10,300),Q.impactFrame(N,C,{rMax:165,spikes:28,dur:420,colors:[L.hex.pri,L.hex.sec,L.hex.light,"#ffffff"]}),Q.ring(N,C,{r0:16,r1:156,dur:400,color:L.hex.sec,outerColor:L.hex.pri,width:9.5}),Q.ring(N,C,{r0:20,r1:148,dur:350,color:L.hex.light,outerColor:L.hex.pri,width:6,aspect:.36,tilt:-.18}),i(5,"wild"),Q.sparks(N,C,{n:34,speed:320,dur:560,debris:!0,size:4.8,colors:L.hex.sparks}),u(d,"\u30D0\u30C1\u30D0\u30C1\u30C3!!",{x:Math.min(A-50,N),y:M-92,palette:L.sfx,size:29,tilt:-11,dur:820})),S.textContent="LV.2 \u2014 Ground cracking, plasma ribbons & lightning storm!"):R===3&&(_.setPalette(L.aura),_.height=98,_.level=3,_.speed=3,_.on=!0,Se("\u6975\u30FB\u9650\u754C\u7A81\u7834!!",{x:A*.74,y:M-74,palette:L.id==="solar"?"overdrive":L.sfx,size:29,tilt:-10,tremble:2.8}),we=performance.now()-480,x||(O(G,1600),f.levelUp(3),w(v,16,440),P(d),Q.impactFrame(A*.5,C,{rMax:250,spikes:36,dur:500,colors:[L.hex.pri,L.hex.sec,L.hex.light,"#ffffff"]}),Q.ring(A*.5,C,{r0:24,r1:238,dur:520,color:L.hex.sec,outerColor:L.hex.pri,width:13}),Q.ring(A*.5,C,{r0:28,r1:228,dur:470,color:L.hex.light,outerColor:L.hex.pri,width:8.5,aspect:.3,tilt:-.16}),Q.ring(A*.5,C,{r0:22,r1:205,dur:420,color:"#ffffff",outerColor:"#ff9618",width:6.5,aspect:.32,tilt:.2}),Q.ring(A*.5,C,{r0:14,r1:165,dur:340,color:"#d09eff",outerColor:"#622ae8",width:5,aspect:.45,tilt:0}),i(10,"ultra"),Q.sparks(A*.5,C,{n:58,speed:425,dur:720,debris:!0,size:5.6}),u(d,"\u30AD\u30A3\u30A3\u30A3\u30F3!!",{x:A*.52,y:18,palette:"impact",size:38,tilt:-12,dur:1050})),S.textContent="LV.3 MAX \u2014 Full overdrive aura, plasma storm & shockwaves!",k("Super meter reached Level 3 Maximum Overdrive"))}function q(p,x=!1){K=Math.max(0,Math.min(100,p)),D.style.width=K.toFixed(2)+"%",d.setAttribute("aria-valuenow",String(Math.round(K)));let y=ne();if(_.p1=X+K/100*y,_.p2=W&&K<99.5?.65:R>=2?.05:.14,_.p3=W&&K<99.5?1.25:R>=3?1.5:R===2?1.05:.35,K>5&&!_.target&&(_.on=!0),K>=66.6&&K<99.8){let N=(K-66.6)/33.2;_.height=74+N*24,_.level=2.28+N*.7,_.speed=2.3+N*.68}else if(K>=33.3&&K<66.6){let N=(K-33.3)/33.3;_.height=36+N*28,_.level=1.15+N*.85,_.speed=1.55+N*.55}let A=K>=99.8?3:K>=66.6?2:K>=33.3?1:0;A!==R&&H(A,x)}function oe(){W=!0,ke=100,R=-1,V=0,J=0,Se(null),q(0,!0),H(0,!0),_.snap(0)}function m(p){W=!1;let y={1:42,2:78,3:100}[p]??100;ke=y,R=p-1,q(y,!1)}d.addEventListener("click",oe),d.addEventListener("keydown",p=>{(p.key==="Enter"||p.key===" ")&&(p.preventDefault(),oe())}),v.querySelectorAll(".meter-chips .chip[data-lv]").forEach(p=>{p.addEventListener("click",()=>{let x=p.dataset.lv;x==="replay"?oe():m(+x)})});let T=[{txt:"\u30D0\u30EA\u30D0\u30EA\u30C3!",pal:"cyan"},{txt:"\u30B4\u30B4\u30B4\u30B4!!",pal:"solar"},{txt:"\u30D0\u30C1\u30C3!",pal:"cyan"},{txt:"\u30C9\u30C9\u30C9\u30C3!",pal:"overdrive"}],g=0,b=performance.now();(function p(x){if(requestAnimationFrame(p),!e.host.isConnected){b=x;return}let y=Math.min(.05,(x-b)/1e3);b=x;let A=ne();if(W&&K<ke){let N=K<33||K<66?28:26;if(q(K+N*y,!1),K>=100&&(W=!1),K>58&&K<99.5&&x-be>140){be=x;let L=K/100*A;Q.ring(L,C,{r0:82,r1:14,dur:200,color:"#ffdf6b",outerColor:"#e8194a",width:4}),i(K>72?2:1,K>72?"wild":"normal")}}if(_.visible&&R>=1){let N=R>=3?115:R===2?230:950;if(x-ee>N+Math.random()*(R>=3?95:R===2?190:450)&&(ee=x,R>=3?i(Math.random()<.5?3:4,"ultra"):R===2?i(2,"wild"):i(1,"normal")),R>=2&&x-se>(R>=3?75:150)){se=x;let fe=K/100*A;Q.sparks(8+Math.random()*Math.max(40,fe-16),M+6,{n:R>=3?6:3,speed:R>=3?250:175,dur:520,dir:-Math.PI/2,spread:1.55,colors:["#ffffff","#ffdf6b","#ff2855","#38e4ff"],gravity:-95,size:R>=3?3.5:2.8})}if(R>=3&&x-we>1350){we=x;let fe=T[g++%T.length],ae=g%2===0;u(d,fe.txt,{x:ae?A*.14:A*.9,y:ae?M-94:M-32,palette:fe.pal,size:21,tilt:ae?-13:9,dur:760})}let L=R>=3?660:1150;if(R>=2&&x-pe>L){pe=x;let fe=A*(.2+Math.random()*.6);Q.ring(fe,C,{r0:26,r1:R>=3?190:122,dur:440,color:R>=3&&Math.random()<.4?"#66e4ff":"#ffdf6b",outerColor:R>=3?"#e8194a":"#ff8c18",width:R>=3?6:4.2,aspect:.34,tilt:(Math.random()-.5)*.24}),Q.glint(fe,M,{r:R>=3?34:24,dur:240,color:"#66e4ff"})}}})(performance.now()),r.meter={get progress(){return K},get level(){return R},replay:oe,setLevel:m,set(p){W=!1,ke=p*100,q(ke,!1)}},r.sound=f})()}bridge({root:e}){let t=e.querySelector(".meter");this.getAttribute("label")&&t.setAttribute("aria-label",this.getAttribute("label")),this.hasAttribute("value")&&this.set(+this.getAttribute("value")/100)}get value(){return this.progress??0}set value(e){this.set(Math.max(0,Math.min(100,+e))/100)}};Oe("aura-meter",at);var Yt=`
<div class="stage" id="s-button">
  <button class="unleash" type="button">Unleash</button>
</div>
<p class="line" id="l-button">Hold to build pressure, release for a 2-frame impact burst.</p>
`,rt=class extends De{static key="button";static markup=Yt;setup(e){let{document:t,soloKey:o,state:s,ELEMENTS:n,getElement:a,elStyleIdx:h,sound:f,spawnSfx:u,mountLiveSfx:z,layoutCallbacks:I,api:r,makeAura:F,makeFx:E,shake:w,flashHot:O,rgbRecoil:P,announce:k}=e;(()=>{let v=t.getElementById("s-button"),G=v.closest(".cell"),d=v.querySelector(".unleash"),c=t.getElementById("l-button"),D=E(v,{z:8,bleed:32}),B=F(v,{mode:"celKiFlame",palette:"arcane",height:92,speed:1.35,z:1}),S=F(v,{mode:"burstFlare",palette:"solar",speed:1.5,z:2}),M=-1,U=480,C=null,X=!1,j=!1,Z=0,_=.78;function re(){let R=v.clientWidth,W=v.clientHeight,V=Math.min(340,Math.max(250,Math.min(R,W)*1.15));S.place((R-V)/2,(W-V)/2,V,V,{cx:V/2,cy:V/2,hw:70,hh:26,r:14});let J=d.offsetWidth||168,ee=d.offsetHeight||52,se=Math.max(280,J+120),pe=228,be=(R-se)/2,we=W/2-pe+ee/2+24;B.place(be,we,se,pe,{cx:se/2,cy:pe-ee/2-24,hw:J/2-2,hh:ee/2-2,r:ee/2})}I.push(re),re(),B.level=_,B.snap(1),(function R(W){if(requestAnimationFrame(R),!e.host.isConnected)return;let J=X?1.12+Z*.36:j?1.14:o?.78:.56;if(_+=(J-_)*.14,B.level=_,B.speed=X?2.1:j?1.62:o?1.28:1.12,M>=0){let ee=(W-M)/U;ee>=1?(M=-1,S.snap(0)):(S.p1=ee,S.snap(1))}})(performance.now()),d.addEventListener("pointerenter",()=>{j=!0}),d.addEventListener("pointerleave",()=>{j=!1});function Q(R=1){O(G,950),re();let W=v.clientWidth/2,V=v.clientHeight/2,J=.92+R*.24;d.classList.remove("down"),d.classList.remove("sheen"),d.offsetWidth;let ee=a();f.unleash(),D.impactFrame(W,V,{rMax:126*J,spikes:28,dur:370,colors:ee.hex.sparks}),M=performance.now(),U=460+R*100,S.p1=.01,S.snap(1),setTimeout(()=>{d.classList.add("rebound","sheen"),w(v,7*J,260),P(d),D.ring(W,V,{r0:26,r1:125*J,dur:400,color:ee.hex.sec,outerColor:ee.hex.pri,width:9}),D.ring(W,V,{r0:22,r1:112*J,dur:360,color:ee.hex.ring,outerColor:ee.hex.ringOut,width:6,aspect:.44,tilt:-.26}),D.sparks(W,V,{n:Math.round(24*J),speed:300*J,dur:580,debris:!0,size:4.8,colors:ee.hex.sparks});for(let se=0;se<2;se++){let pe=(se===0?-.45:2.65)+(Math.random()-.5)*.4;D.bolt(W+Math.cos(pe)*32,V+Math.sin(pe)*18,W+Math.cos(pe)*116*J,V+Math.sin(pe)*86*J,{dur:240,width:2.4,jag:.26,midColor:ee.hex.boltMid,outerColor:ee.hex.boltOut,outerColorDark:ee.hex.boltDark})}u(v,"\u30C9\u30B4\u30A9\u30F3!",{x:W+26,y:V-66,palette:ee.sfx,size:30,tilt:-12,dur:760}),setTimeout(()=>d.classList.remove("rebound"),160)},45),c.textContent=R>1.2?"OVERCHARGED FINISHER! Full impact frame + debris scatter.":"FINISHING BLOW! 2-frame B&W impact burst + ki flare.",k("Unleash finishing blow triggered")}function K(){if(X)return;X=!0,Z=.7,d.classList.add("down"),c.textContent="Building pressure\u2026 release to detonate!";let R=v.clientWidth/2,W=v.clientHeight/2,V=a();D.compressRings(R,W,{hw:(d.offsetWidth||168)/2,hh:(d.offsetHeight||52)/2,dur:380,pri:V.hex.pri,sec:V.hex.sec}),C=setInterval(()=>{Z=Math.min(1.55,Z+.16);let J=v.clientWidth/2,ee=v.clientHeight/2,se=a();D.compressRings(J,ee,{hw:(d.offsetWidth||168)/2,hh:(d.offsetHeight||52)/2,dur:320,pri:se.hex.pri,sec:se.hex.sec}),D.sparks(J,ee,{n:5,speed:95,dur:240,colors:se.hex.sparks,gravity:-20,size:3}),f.crackle(1.2+Z*.4)},150)}function ke(){X&&(X=!1,clearInterval(C),Q(Z))}d.addEventListener("pointerdown",R=>{R.button===0&&(d.setPointerCapture?.(R.pointerId),K())}),d.addEventListener("pointerup",ke),d.addEventListener("pointercancel",()=>{X=!1,clearInterval(C),d.classList.remove("down")}),d.addEventListener("keydown",R=>{(R.key==="Enter"||R.key===" ")&&!R.repeat&&(R.preventDefault(),d.classList.add("down"),setTimeout(()=>Q(1),90))}),r.button={fire:Q}})()}bridge({root:e}){let t=this._btn=e.querySelector(".unleash"),o=this.getAttribute("label")||this.textContent.trim();o&&(t.textContent=o),t.disabled=this.hasAttribute("disabled")}get disabled(){return this.hasAttribute("disabled")}set disabled(e){this.toggleAttribute("disabled",!!e),this._btn&&(this._btn.disabled=!!e)}};Oe("aura-button",rt);var Kt=`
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
`,st=class extends De{static key="ki";static markup=Kt;setup(e){let{document:t,soloKey:o,state:s,ELEMENTS:n,getElement:a,elStyleIdx:h,sound:f,spawnSfx:u,mountLiveSfx:z,layoutCallbacks:I,api:r,makeAura:F,makeFx:E,shake:w,flashHot:O,rgbRecoil:P,announce:k}=e;(()=>{let v=t.getElementById("s-ki"),G=v.closest(".cell"),d=v.querySelector(".ki"),c=d.querySelector("input"),D=d.querySelector(".ki-combo"),B=D?.querySelector(".kc-num"),S=t.getElementById("l-ki"),M=F(d,{mode:"kiAura",palette:"solar",height:54,speed:1.5,z:2}),U=E(d,{z:3,bleed:32}),C=E(d,{z:7,bleed:96}),X=t.createElement("canvas").getContext("2d"),j=!1,Z=0,_=0,re=null;function Q(W,{pop:V=!0,finisher:J=!1}={}){if(_=Math.max(0,Math.min(99,W)),!(!D||!B)){if(_<=0){D.classList.remove("show","pop","finisher"),M.level=j?.82:.4;return}B.textContent=String(_).padStart(2,"0"),D.classList.add("show"),D.classList.toggle("finisher",J),M.level=Math.min(1.85,.85+_*.085),M.speed=1.45+Math.min(1.1,_*.08),V&&(D.classList.remove("pop"),D.offsetWidth,D.classList.add("pop"),clearTimeout(D._popTimer),D._popTimer=setTimeout(()=>D.classList.remove("pop"),140))}}let K=[...Array(11)].map((W,V)=>({x:-.04+V/10*1.08+(Math.random()-.5)*.05,y:Math.random(),vy:.24+Math.random()*.28,sz:3.5+Math.random()*4.2,rot:Math.random()*6.28,rv:(Math.random()-.5)*3.5,alpha:0}));U.addPersistent((W,V,J)=>{let se=c.offsetWidth,pe=c.offsetLeft,be=c.offsetTop,we=c.offsetHeight,ve=!1;for(let ne of K){if(ne.alpha+=((j?1:0)-ne.alpha)*.1,ne.alpha<.02)continue;ve=!0,ne.y+=ne.vy*.016,ne.y>1&&(ne.y=0),ne.rot+=ne.rv*.016;let Se=pe+ne.x*se+Math.sin(V*.004+ne.rot)*4,Te=be+we+10-ne.y*(we+74),Le=Math.sin(ne.y*Math.PI)*ne.alpha,l=ne.sz;W.save(),W.translate(Se,Te),W.rotate(ne.rot),W.globalAlpha=Le*.9,W.fillStyle=J?"#4c4668":"#352e45",W.strokeStyle=J?"#ffbe2e":"#17121f",W.lineWidth=1.2,W.beginPath(),W.moveTo(-l,l*.4),W.lineTo(-l*.3,-l*.75),W.lineTo(l*.85,-l*.35),W.lineTo(l*.5,l*.7),W.closePath(),W.fill(),W.stroke(),W.restore()}if(j&&V-Z>520+Math.random()*500){Z=V;let ne=Math.random()<.5?pe+4:pe+se-4;C.bolt(ne,be+we-4,ne+(ne<pe+se/2?-18:18),be-28,{dur:200,width:1.7,jag:.28,anchorFlare:!1})}});function ke(){M.place(c.offsetLeft-28,c.offsetTop-82,c.offsetWidth+56,c.offsetHeight+82+20,{cx:28+c.offsetWidth/2,cy:82+c.offsetHeight/2,hw:c.offsetWidth/2,hh:c.offsetHeight/2,r:12})}I.push(ke),ke();function R(){let W=getComputedStyle(c);X.font=`${W.fontWeight} ${W.fontSize} ${W.fontFamily}`;let V=c.value.slice(0,c.selectionStart??c.value.length),J=X.measureText(V).width;return c.offsetLeft+Math.min(c.offsetWidth-18,16+J)}c.addEventListener("focus",()=>{j=!0,ke(),M.level=Math.max(.85,.85+_*.08),M.on=!0,O(G,900);let W=c.offsetLeft+c.offsetWidth/2,V=c.offsetTop+c.offsetHeight/2,J=a();C.ring(W,V,{r0:28,r1:112,dur:320,color:J.hex.sec,outerColor:J.hex.pri,width:5.5,aspect:.34}),f.crackle(.95),S.textContent="KI CHARGING \u2014 type to build combo hits, press Enter for Finisher!"}),c.addEventListener("blur",()=>{j=!1,M.on=!1,S.textContent="Power lowered. Focus again to ignite ki."}),c.addEventListener("input",()=>{let W=R(),V=c.offsetTop+c.offsetHeight/2,J=a(),ee=c.value.length;if(clearTimeout(re),ee===0)Q(0,{pop:!1});else{let se=Math.max(_+1,ee);Q(se,{pop:!0,finisher:!1}),f.comboTick(se),C.glint(W,V,{r:17,dur:185,color:J.hex.sec}),C.sparks(W,V,{n:7,speed:145,dur:270,colors:J.hex.sparks,gravity:55,size:2.8}),se>=5&&se%5===0&&C.ring(W,V,{r0:6,r1:38,dur:240,color:J.hex.sec,outerColor:J.hex.pri,width:4.5}),S.textContent=`${String(se).padStart(2,"0")} HIT COMBO! Press Enter to detonate Finisher.`,re=setTimeout(()=>{j||Q(0,{pop:!1})},4500)}}),c.addEventListener("keydown",W=>{if(W.key==="Enter"){e.emit("aura-submit",c.value);let V=c.value.trim()||"FINISHER",J=c.offsetLeft+c.offsetWidth/2,ee=c.offsetTop+c.offsetHeight/2,se=a(),pe=Math.max(1,_||V.length);Q(pe,{pop:!0,finisher:!0}),O(G,1200),f.unleash(),w(d,8,280),P(d),C.impactFrame(J,ee,{rMax:118,spikes:26,dur:390,colors:se.hex.sparks}),C.ring(J,ee,{r0:24,r1:152,dur:400,color:se.hex.sec,outerColor:se.hex.pri,width:8.5,aspect:.36}),C.slash(c.offsetLeft-14,ee+8,c.offsetLeft+c.offsetWidth+14,ee-10,{dur:280,bend:-16,width:15,color:se.hex.slash,midColor:se.hex.slashMid}),C.sparks(J,ee,{n:24,speed:270,dur:480,debris:!0,colors:se.hex.sparks}),u(d,pe>=5?"\u6975\u30FB\u767A\u52D5!!":"\u30B4\u30B4\u30B4\u30C3!",{x:J-32,y:c.offsetTop-26,palette:se.sfx,size:25,tilt:-9,dur:820}),S.textContent=`COMBO FINISHER (${pe} HITS) \xB7 "${V}"!`,k(`Combo finisher executed ${V} with ${pe} hits`)}}),r.ki={focus:()=>c.focus(),blur:()=>c.blur(),type:(W,{finish:V=!1}={})=>{c.focus(),_=0,c.value="";for(let J=0;J<W.length;J++)c.value=W.slice(0,J+1),c.dispatchEvent(new Event("input"));V&&c.dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",bubbles:!0}))},execute:W=>{c.focus(),_=Math.max(0,(W?.length||1)-1),c.value=W,c.dispatchEvent(new Event("input")),c.dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",bubbles:!0}))}}})()}bridge({root:e}){let t=this._input=e.querySelector("input");this.hasAttribute("placeholder")&&(t.placeholder=this.getAttribute("placeholder")),this.getAttribute("label")&&t.setAttribute("aria-label",this.getAttribute("label")),this.hasAttribute("value")&&(t.value=this.getAttribute("value"))}get value(){return this._input.value}set value(e){this._input.value=String(e??"")}};Oe("aura-input",st);var $t=`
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
`,it=class extends De{static key="guard";static markup=$t;setup(e){let{document:t,soloKey:o,state:s,ELEMENTS:n,getElement:a,elStyleIdx:h,sound:f,spawnSfx:u,mountLiveSfx:z,layoutCallbacks:I,api:r,makeAura:F,makeFx:E,shake:w,flashHot:O,rgbRecoil:P,announce:k}=e;(()=>{let v=t.getElementById("s-guard"),G=v.closest(".cell"),d=v.querySelector(".parry-wrap"),c=d.querySelector(".parry-list"),D=[...d.querySelectorAll(".parry-row")],B=d.querySelector(".all-clear-pill"),S=t.getElementById("l-guard"),M=F(d,{mode:"spectralRing",palette:"parryGold",height:40,speed:1.55,z:2}),U=E(d,{z:3,bleed:130}),C=E(d,{z:11,bleed:130}),X=D.map((l,te)=>({idx:te,el:l,role:l.dataset.role||"parry",input:l.querySelector("input"),box:l.querySelector(".box"),paths:[...l.querySelectorAll(".box path")],tag:l.querySelector(".parry-tag"),seq:0})),j=[],Z=[],_=[],re=[],Q=[],K=!1,ke=0,R=[...Array(16)].map((l,te)=>({x:(Math.random()-.5)*320,y:Math.random(),vy:.25+Math.random()*.4,sway:6+Math.random()*12,phase:Math.random()*6.28,sz:2+Math.random()*2.5,cyan:te%2===0}));function W(l){if(o==="guard"){let te=t.getElementById("x-steps");te&&te.querySelectorAll("span[data-st]").forEach(i=>{i.classList.toggle("on",Number(i.dataset.st)===l)})}}function V(l){let te=d.getBoundingClientRect(),i=l.box.getBoundingClientRect();if(!te.width||!i.width)return[l.el.offsetLeft+27,c.offsetTop+l.el.offsetTop+l.el.offsetHeight/2];let H=te.width/(d.offsetWidth||te.width);return[(i.left-te.left+i.width/2)/H,(i.top-te.top+i.height/2)/H]}function J(){let H=c.offsetWidth||336,q=c.offsetHeight||180;M.place(c.offsetLeft-28,c.offsetTop-58,H+56,q+58+24,{cx:28+H/2,cy:58+q/2,hw:H/2,hh:q/2,r:16})}I.push(J),J();function ee(l,te,i=!0){l.paths.forEach((H,q)=>{if(H.getAnimations().forEach(oe=>oe.cancel()),!i){H.style.strokeDashoffset=te?"0":"76";return}te?H.animate([{strokeDashoffset:76},{strokeDashoffset:0}],{duration:185,delay:q*14,easing:"cubic-bezier(0.18, 0.9, 0.25, 1)",fill:"forwards"}):H.style.strokeDashoffset="76"})}function se(l,te,i,H,q){let oe=H*.001,m=24+Math.sin(oe*3.8)*1.1,T=.78+.22*Math.sin(oe*5.2);l.save(),l.translate(te,i);let g=l.createRadialGradient(0,0,2,0,0,m*1.45);g.addColorStop(0,"rgba(72, 238, 255, 0.42)"),g.addColorStop(.65,"rgba(38, 128, 255, 0.22)"),g.addColorStop(1,"rgba(38, 128, 255, 0)"),l.fillStyle=g,l.beginPath(),l.arc(0,0,m*1.45,0,Math.PI*2),l.fill();let b=[];for(let x=0;x<6;x++){let y=-Math.PI/2+x/6*Math.PI*2;b.push([Math.cos(y)*m,Math.sin(y)*m])}l.beginPath(),b.forEach(([x,y],A)=>A===0?l.moveTo(x,y):l.lineTo(x,y)),l.closePath();let p=l.createLinearGradient(-m,-m,m,m);p.addColorStop(0,"rgba(186, 250, 255, 0.56)"),p.addColorStop(.45,"rgba(42, 206, 255, 0.34)"),p.addColorStop(1,"rgba(66, 78, 232, 0.46)"),l.fillStyle=p,l.fill(),l.strokeStyle=q?"#8cf8ff":"#161224",l.lineWidth=q?2.2:2.6,l.stroke(),l.strokeStyle=`rgba(218, 252, 255, ${.55+.35*T})`,l.lineWidth=1.4,l.beginPath();for(let x=0;x<6;x++)l.moveTo(0,0),l.lineTo(b[x][0]*.88,b[x][1]*.88);l.stroke(),l.beginPath();for(let x=0;x<6;x++){let y=b[x][0]*.56,A=b[x][1]*.56;x===0?l.moveTo(y,A):l.lineTo(y,A)}l.closePath(),l.strokeStyle="#ffffff",l.globalAlpha=.72*T,l.stroke(),l.restore()}function pe(l,te){let i=performance.now();for(let H=0;H<14;H++){let q=H/14*Math.PI*2+(Math.random()-.5)*.35,oe=42+Math.random()*68;Z.push({t0:i,dur:620+Math.random()*180,cx:l,cy:te,a:q,dist:oe,sz:9+Math.random()*11,rot0:Math.random()*6.28,rv:(Math.random()-.5)*10,tone:H%3})}}U.addPersistent((l,te,i)=>{if(!K)return;let H=te*.001,q=c.offsetLeft+c.offsetWidth/2,oe=c.offsetTop+c.offsetHeight/2,m=.78+.22*Math.sin(H*6.5);l.save(),i&&(l.globalCompositeOperation="lighter");let T=l.createRadialGradient(q,oe,18,q,oe,210);T.addColorStop(0,i?`rgba(56, 228, 255, ${.22*m})`:`rgba(255, 206, 56, ${.2*m})`),T.addColorStop(.58,i?`rgba(128, 72, 255, ${.12*m})`:`rgba(42, 212, 255, ${.1*m})`),T.addColorStop(1,"rgba(0, 0, 0, 0)"),l.fillStyle=T,l.beginPath(),l.arc(q,oe,210,0,Math.PI*2),l.fill(),l.restore()}),C.addPersistent((l,te,i)=>{let q=te*.001,oe=X[1];if(oe&&!oe.input.checked){let[m,T]=V(oe);se(l,m,T,te,i)}for(let m=j.length-1;m>=0;m--){let T=j[m],g=(te-T.t0)/T.dur;if(g>=1){j.splice(m,1);continue}let b=g<.16?g/.16:1-Math.pow((g-.16)/.84,1.55),p=.55+Math.sin(Math.min(1,g*1.4)*Math.PI*.5)*.65;l.save(),l.translate(T.x,T.y),i&&(l.globalCompositeOperation="lighter");let x=(18+g*48)*T.scale;l.globalAlpha=(1-g)*.94,l.strokeStyle="#38ecff",l.lineWidth=6.5*(1-g*.6),l.beginPath(),l.arc(0,0,x,0,Math.PI*2),l.stroke(),l.strokeStyle="#ffffff",l.lineWidth=2,l.beginPath(),l.arc(0,0,x,0,Math.PI*2),l.stroke(),l.globalAlpha=b*.95;for(let A=0;A<14;A++){let N=A/14*Math.PI*2+T.rot,L=(14+g*24)*T.scale,fe=(44+A%2*20+g*34)*T.scale,ae=(A%2===0?3.2:2.1)*(1-g*.5);l.save(),l.rotate(N),l.fillStyle=i?"#ffdf6b":"#d68800",l.strokeStyle="#17121f",l.lineWidth=1,l.beginPath(),l.moveTo(L,-ae*.45),l.lineTo(fe,0),l.lineTo(L,ae*.45),l.closePath(),l.fill(),i||l.stroke(),l.restore()}let y=(A,N,L,fe)=>{l.globalAlpha=b*fe,l.fillStyle=L,l.beginPath();for(let ae=0;ae<8;ae++){let he=ae/8*Math.PI*2,ie=ae%2===0?A*p:N*p,Y=Math.cos(he)*ie,ge=Math.sin(he)*ie;ae===0?l.moveTo(Y,ge):l.lineTo(Y,ge)}l.closePath(),l.fill()};y(52*T.scale,10*T.scale,"#ffbe2e",.92),y(38*T.scale,6.5*T.scale,"#ffffff",.98),l.restore()}for(let m=Z.length-1;m>=0;m--){let T=Z[m],g=(te-T.t0)/T.dur;if(g>=1){Z.splice(m,1);continue}let b=1-Math.pow(1-g,2.7),p=T.cx+Math.cos(T.a)*T.dist*b,x=T.cy+Math.sin(T.a)*T.dist*b+g*g*26,y=1-Math.pow(g,2.1),A=T.sz*(1-g*.22);l.save(),l.translate(p,x),l.rotate(T.rot0+T.rv*g),l.globalAlpha=y,l.fillStyle=T.tone===0?"rgba(92, 240, 255, 0.88)":T.tone===1?"rgba(84, 96, 240, 0.85)":"rgba(220, 252, 255, 0.92)",l.strokeStyle=i?"#e0fcff":"#141022",l.lineWidth=1.9,l.beginPath(),l.moveTo(0,-A),l.lineTo(A*.78,A*.22),l.lineTo(-A*.25,A*.82),l.lineTo(-A*.72,-A*.1),l.closePath(),l.fill(),l.stroke(),l.strokeStyle="#ffffff",l.lineWidth=1.3,l.beginPath(),l.moveTo(-A*.28,-A*.55),l.lineTo(A*.35,0),l.stroke(),l.restore()}for(let m=_.length-1;m>=0;m--){let T=_[m],g=(te-T.t0)/T.dur;if(g>=1){_.splice(m,1);continue}let b=Math.min(1,g*2.4),p=Math.max(0,(g-.35)/.65),x=1-Math.pow(g,2.2),y=[],A=26;for(let N=0;N<=A;N++){let L=p+(b-p)*(N/A),fe=(1-L)*(1-L)*T.x0+2*(1-L)*L*T.cx+L*L*T.x1+Math.sin(L*8+T.phase)*14,ae=(1-L)*(1-L)*T.y0+2*(1-L)*L*T.cy+L*L*T.y1;y.push([fe,ae])}if(y.length>=3){l.save(),i&&(l.globalCompositeOperation="lighter");let N=(L,fe,ae)=>{let he=[],ie=[];for(let Y=0;Y<y.length;Y++){let ge=Y/(y.length-1),ue=L*Math.sin(ge*Math.PI)*.5,Ae=y[Math.max(0,Y-1)],le=y[Math.min(y.length-1,Y+1)],Ce=le[0]-Ae[0],me=le[1]-Ae[1],ye=Math.hypot(Ce,me)||1,Re=-me/ye,Ee=Ce/ye;he.push([y[Y][0]+Re*ue,y[Y][1]+Ee*ue]),ie.push([y[Y][0]-Re*ue,y[Y][1]-Ee*ue])}l.beginPath(),l.moveTo(he[0][0],he[0][1]);for(let Y=1;Y<he.length;Y++)l.lineTo(he[Y][0],he[Y][1]);for(let Y=ie.length-1;Y>=0;Y--)l.lineTo(ie[Y][0],ie[Y][1]);l.closePath(),l.globalAlpha=x*ae,l.fillStyle=fe,l.fill()};i||N(T.w*1.28,"#17121f",.8),N(T.w,T.col,.94),N(T.w*.38,"#ffffff",.98),l.restore()}}for(let m=re.length-1;m>=0;m--){let T=re[m],g=(te-T.t0)/T.dur;if(g>=1){re.splice(m,1);continue}let b=Math.sin(Math.min(1,g*1.15)*Math.PI)*(1-g*.35),p=.6+.55*Math.sin(Math.min(1,g*1.4)*Math.PI*.5);l.save(),l.translate(T.x,T.y),l.rotate(g*.4),i&&(l.globalCompositeOperation="lighter");for(let x=0;x<8;x++){l.save(),l.rotate(x/8*Math.PI*2);let y=(x%2===0?58:38)*p,A=(x%2===0?11:7)*p;l.globalAlpha=b*.88,l.fillStyle="#ffcf38",l.beginPath(),l.moveTo(0,-y),l.lineTo(A,0),l.lineTo(0,y),l.lineTo(-A,0),l.closePath(),l.fill(),l.globalAlpha=b*.96,l.fillStyle="#ffffff",l.beginPath(),l.moveTo(0,-y*.72),l.lineTo(A*.45,0),l.lineTo(0,y*.72),l.lineTo(-A*.45,0),l.closePath(),l.fill(),l.restore()}l.restore()}if(K){let m=c.offsetLeft+c.offsetWidth/2,T=c.offsetTop+c.offsetHeight;for(let g of R){g.y=(g.y+g.vy*.016)%1;let b=Math.sin(g.y*Math.PI)*.92,p=m+g.x+Math.sin(q*4+g.phase)*g.sway,x=T-g.y*(c.offsetHeight+84),y=g.sz*(1-g.y*.4);l.save(),i&&(l.globalCompositeOperation="lighter"),l.globalAlpha=b,l.fillStyle=g.cyan?"#48ecff":"#ffcf38",l.beginPath(),l.moveTo(p,x-y*1.45),l.lineTo(p+y,x),l.lineTo(p,x+y*1.45),l.lineTo(p-y,x),l.closePath(),l.fill(),l.restore()}if(C.visible&&te-ke>780){ke=te;let[g,b]=V(X[2]),[p,x]=V(X[0]);C.bolt(g,b,p,x,{dur:170,width:1.8,jag:.26,midColor:"#fff4b0",outerColor:"#18c8ff",outerColorDark:"#38ecff"})}}});function be(){K=!0,W(3),J(),M.on=!0,B.classList.add("show"),X.forEach(b=>b.el.classList.add("chained")),O(G,1300),w(d,6.5,280),f.parryChain();let[l,te]=V(X[2]),[i,H]=V(X[1]),[q,oe]=V(X[0]),m=c.offsetLeft+c.offsetWidth-78,T=c.offsetTop-24;C.bolt(l,te,i,H,{dur:340,width:3.4,jag:.26,midColor:"#fff5b8",outerColor:"#18c8ff",outerColorDark:"#38ecff"}),C.bolt(i,H,q,oe,{dur:360,width:3.6,jag:.26,midColor:"#fff5b8",outerColor:"#ff9618",outerColorDark:"#ffcf38"}),C.bolt(q,oe,m,T,{dur:390,width:3.4,jag:.24,midColor:"#ffffff",outerColor:"#24dcff",outerColorDark:"#58f0ff"});let g=performance.now();_.push({t0:g,dur:780,x0:l,y0:te,cx:q-44,cy:oe-38,x1:m,y1:T,w:12.5,col:"#18d4ff",phase:0},{t0:g+35,dur:800,x0:l+4,y0:te,cx:q-24,cy:oe-54,x1:m,y1:T,w:9.8,col:"#ffbe2e",phase:1.9}),re.push({t0:g+60,dur:940,x:m,y:T}),C.sparks(m,T,{n:28,speed:240,dur:580,colors:["#ffcf38","#38ecff","#ffffff"],debris:!0,size:4.2}),u(d,"\u5B8C\u5168\u5236\u8987!!",{x:c.offsetLeft+102,y:c.offsetTop-52,palette:"solar",size:30,tilt:-7,dur:1240}),S.textContent="ALL CLEAR \xB7 3\xD7 CHAIN! Every task parried & guard-crushed.",k("All three tasks completed \u2014 3x chain clear")}function we(){K=!1,B.classList.remove("show"),X.forEach(l=>l.el.classList.remove("chained")),M.on=!1}function ve(l,te){let i=++l.seq,[H,q]=V(l);if(te){if(l.el.classList.add("checked"),l.box.classList.add("on","punch"),setTimeout(()=>l.box.classList.remove("punch"),190),ee(l,!0,!0),l.tag?.classList.add("show"),O(G,950),l.role==="crush"){W(2),f.parryCrush(),w(d,5.5,240),pe(H,q),C.ring(H,q,{r0:10,r1:68,dur:340,color:"#ffcf38",outerColor:"#e8194a",width:7}),C.slash(H-30,q+18,H+48,q-34,{dur:270,bend:-16,width:15,color:"#ffbe2e",midColor:"#ffffff"});for(let oe=0;oe<4;oe++){let m=oe/4*Math.PI*2+.55,T=58+Math.random()*24,g=oe%2===0;C.bolt(H,q,H+Math.cos(m)*T,q+Math.sin(m)*T,{dur:250,width:2.4,jag:.28,midColor:g?"#ffdf80":"#80f4ff",outerColor:g?"#e8194a":"#2458ff",outerColorDark:g?"#ff3a6e":"#38ecff"})}C.sparks(H,q,{n:20,speed:230,dur:480,colors:["#58ecff","#ffbe2e","#ff3a6e","#ffffff"],size:3.8}),u(d,"\u30D1\u30EA\u30F3\u30C3!!",{x:c.offsetLeft+102,y:c.offsetTop-44,palette:"solar",size:28,tilt:-10,dur:880}),S.textContent="02 GUARD CRUSH! Hex crystal barrier shattered \u2014 golden check carved!",k("Ship v2 release guard crushed and checked")}else l.role==="parry"&&W(1),f.parryClang(),w(d,3.8,170),j.push({t0:performance.now(),dur:520,x:H,y:q,scale:1.05,rot:Math.random()*.4}),C.sparks(H,q,{n:18,speed:215,dur:420,colors:["#ffcf38","#38ecff","#ffffff"],size:3.4}),l.role==="parry"&&(u(d,"\u30AC\u30AD\u30F3\u30C3!!",{x:c.offsetLeft+92,y:c.offsetTop-44,palette:"cyan",size:28,tilt:-11,dur:860}),S.textContent="01 PERFECT PARRY! Metallic Sekiro/SF3 clang locked Deploy to production.",k("Deploy to production parried and checked"));X.every(oe=>oe.input.checked)&&setTimeout(()=>{i===l.seq&&X.every(oe=>oe.input.checked)&&be()},145)}else l.el.classList.remove("checked"),l.box.classList.remove("on","punch"),l.tag?.classList.remove("show"),ee(l,!1,!1),we(),f.puff(),C.sparks(H,q,{n:8,speed:95,dur:360,colors:["#38ecff","#a855f7"],gravity:-35,size:2.6}),X.every(oe=>!oe.input.checked)&&W(0),S.textContent="Task unchecked \u2014 barrier re-armed.",k("Task unchecked")}function ne(){Q.forEach(l=>clearTimeout(l)),Q=[]}function Se(){ne(),we(),M.snap(0),j=[],Z=[],_=[],re=[],X.forEach(l=>{l.seq++,l.input.checked=!1,l.el.classList.remove("checked","chained"),l.box.classList.remove("on","punch"),l.tag?.classList.remove("show"),ee(l,!1,!1)}),W(0),S.textContent="Click any row: Perfect Parry \u2192 Hex Guard Crush \u2192 3\xD7 Chain All-Clear."}function Te(l,te){let i=X[l];!i||i.input.checked===!!te||(i.input.checked=!!te,ve(i,i.input.checked))}function Le(){Se(),Q.push(setTimeout(()=>Te(0,!0),550)),Q.push(setTimeout(()=>Te(1,!0),2050)),Q.push(setTimeout(()=>Te(2,!0),3550))}X.forEach(l=>{l.input.addEventListener("change",()=>{ne(),ve(l,l.input.checked)})}),v.querySelectorAll(".parry-chips .chip[data-pr]").forEach(l=>{l.addEventListener("click",()=>{let te=l.dataset.pr;te==="demo"?Le():te==="reset"?Se():te==="parry"?(Se(),Te(0,!0)):te==="crush"?(Se(),Te(0,!0),setTimeout(()=>Te(1,!0),120)):te==="chain"&&(Se(),Te(0,!0),Te(1,!0),setTimeout(()=>Te(2,!0),160))})}),r.guard={set(l){Te(0,l)},setRow:Te,demo:Le,reset:Se}})()}bridge({root:e,emit:t}){let o=this._rows=[...e.querySelectorAll(".parry-row")],s=(this.getAttribute("items")||"").split("|").map(n=>n.trim()).filter(Boolean);o.forEach((n,a)=>{s[a]&&(n.querySelector(".word").textContent=s[a]);let h=n.querySelector("input");h.addEventListener("change",()=>t("change",{index:a,checked:h.checked}))})}get checked(){return this._rows.map(e=>e.querySelector("input").checked)}set checked(e){[].concat(e).forEach((t,o)=>this.setRow(o,!!t))}};Oe("aura-checkbox",it);var jt=`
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
`,lt=class extends De{static key="tp";static markup=jt;setup(e){let{document:t,soloKey:o,state:s,ELEMENTS:n,getElement:a,elStyleIdx:h,sound:f,spawnSfx:u,mountLiveSfx:z,layoutCallbacks:I,api:r,makeAura:F,makeFx:E,shake:w,flashHot:O,rgbRecoil:P,announce:k}=e;(()=>{let v=t.getElementById("s-tp"),G=v.closest(".cell"),c=v.querySelector(".tp-wrap").querySelector(".tp-row"),D=c.querySelector(".tp"),B=D.querySelector(".k"),S=t.getElementById("l-tp"),M=F(c,{mode:"brushRibbon",palette:"arcane",height:66,speed:1.85,z:6}),U=E(c,{z:3,bleed:195}),C=E(c,{z:9,bleed:195}),X=[],j=[],Z=[],_=[],re=[],Q=[],K=[],ke=[],R=[],W=[],V=!1,J=0,ee=0,se=[...Array(24)].map((i,H)=>({x:(Math.random()-.5)*168,y:Math.random(),vy:.36+Math.random()*.48,sway:6+Math.random()*11,phase:Math.random()*6.28,sz:1.8+Math.random()*2.5,cyan:H%3===0,diamond:H%2===0}));function pe(i){if(o==="tp"){let H=t.getElementById("x-steps");H&&H.querySelectorAll("span[data-st]").forEach(q=>{q.classList.toggle("on",Number(q.dataset.st)===i)})}}function be(){let oe=D.offsetWidth||148,m=D.offsetHeight||68;M.place(D.offsetLeft-56,D.offsetTop-98,oe+112,m+98+46,{cx:56+oe/2,cy:98+m/2,hw:oe/2-2,hh:m/2-2,r:m/2})}I.push(be),be();function we(){let i=D.offsetLeft,H=D.offsetTop,q=D.offsetWidth||148,oe=D.offsetHeight||68,m=H+oe/2;return{bx:i,by:H,bw:q,bh:oe,cy:m,leftX:i+35,rightX:i+q-35,midX:i+q/2}}function ve(i,H,q,oe,m,T,g,b=!0){if(H.length<3||T<=.02)return;let p=x=>{let y=[],A=[];for(let N=0;N<H.length;N++){let L=N/(H.length-1),fe=Math.pow(Math.sin(L*Math.PI),.72)*(.58+.52*Math.sin(L*Math.PI*.75)),ae=q*x*fe*.5,he=H[Math.max(0,N-1)],ie=H[Math.min(H.length-1,N+1)],Y=ie[0]-he[0],ge=ie[1]-he[1],ue=Math.hypot(Y,ge)||1,Ae=-ge/ue,le=Y/ue;y.push([H[N][0]+Ae*ae,H[N][1]+le*ae]),A.push([H[N][0]-Ae*ae,H[N][1]-le*ae])}i.beginPath(),i.moveTo(y[0][0],y[0][1]);for(let N=1;N<y.length;N++)i.lineTo(y[N][0],y[N][1]);for(let N=A.length-1;N>=0;N--)i.lineTo(A[N][0],A[N][1]);i.closePath()};g?(p(2),i.globalAlpha=T*.24,i.fillStyle=oe,i.fill()):b&&(p(1.26),i.globalAlpha=T*.86,i.fillStyle="#151024",i.fill()),p(1),i.globalAlpha=T*.96,i.fillStyle=oe,i.fill(),m&&(p(.38),i.globalAlpha=T,i.fillStyle=m,i.fill())}function ne(i,H,q,oe,m){}U.addPersistent((i,H,q)=>{let oe=we();J+=((V?1:0)-J)*.12;for(let m=X.length-1;m>=0;m--){let T=X[m],g=(H-T.t0)/T.dur;if(g<0)continue;if(g>=1){X.splice(m,1);continue}let b=1-Math.pow(1-g,2.2),p=(1-Math.pow(g,1.45))*T.maxA,x=T.x+T.driftX*b,y=1.12+(1-g)*.22,A=.94-(1-g)*.08;i.save(),i.translate(x,T.y),i.scale(y,A),q&&(i.globalCompositeOperation="lighter"),i.globalAlpha=p,i.fillStyle=T.fill,i.strokeStyle=T.stroke,i.lineWidth=2.6,i.beginPath(),i.arc(0,0,T.r,0,Math.PI*2),i.fill(),i.stroke(),i.restore()}for(let m=ke.length-1;m>=0;m--){let T=ke[m],g=(H-T.t0)/T.dur;if(g<0)continue;if(g>=1){ke.splice(m,1);continue}let b=Math.sin(g*Math.PI),p=T.dir*g*54;i.save(),q&&(i.globalCompositeOperation="lighter"),i.globalAlpha=b*(q?.9:.92),i.fillStyle=q?T.colDark:T.colLight;let x=T.x0+p,y=T.x1+p,A=T.w*.5*(1-g*.35);i.beginPath(),i.moveTo(x,T.y),i.lineTo(x+(y-x)*.64,T.y-A),i.lineTo(y,T.y),i.lineTo(x+(y-x)*.64,T.y+A),i.closePath(),i.fill(),i.restore()}}),C.addPersistent((i,H,q)=>{let m=H*.001,T=we();for(let g=j.length-1;g>=0;g--){let b=j[g],p=(H-b.t0)/b.dur;if(p<0)continue;if(p>=1){j.splice(g,1);continue}let x=p<.12?p/.12:1-Math.pow((p-.12)/.88,1.45),y=b.pts,A=(N,L,fe)=>{let ae=[],he=[];for(let ie=0;ie<y.length;ie++){let Y=ie/(y.length-1),ge=Math.pow(Math.sin(Y*Math.PI),.52),ue=b.w*N*ge*.5,Ae=y[Math.max(0,ie-1)],le=y[Math.min(y.length-1,ie+1)],Ce=le[0]-Ae[0],me=le[1]-Ae[1],ye=Math.hypot(Ce,me)||1,Re=-me/ye,Ee=Ce/ye;ae.push([y[ie][0]+Re*ue,y[ie][1]+Ee*ue]),he.push([y[ie][0]-Re*ue,y[ie][1]-Ee*ue])}i.beginPath(),i.moveTo(ae[0][0],ae[0][1]);for(let ie=1;ie<ae.length;ie++)i.lineTo(ae[ie][0],ae[ie][1]);for(let ie=he.length-1;ie>=0;ie--)i.lineTo(he[ie][0],he[ie][1]);i.closePath(),i.globalAlpha=x*fe,i.fillStyle=L,i.fill()};i.save(),q&&(i.globalCompositeOperation="lighter"),q?A(2.1,b.midCol,.25):A(1.36,"#141022",.92),A(1.16,b.rimCol,.94),A(.84,b.midCol,.98),A(.36,"#ffffff",1),i.restore()}for(let g=Z.length-1;g>=0;g--){let b=Z[g],p=(H-b.t0)/b.dur;if(p<0)continue;if(p>=1){Z.splice(g,1);continue}let x=1-Math.pow(1-p,2.7),y=1-Math.pow(p,1.5),A=Math.max(1,b.rx0+(b.rx1-b.rx0)*x),N=Math.max(1,b.ry0+(b.ry1-b.ry0)*x),L=b.x+b.shiftX*x;i.save(),i.translate(L,b.y),i.rotate(b.tilt),q&&(i.globalCompositeOperation="lighter"),q||(i.globalAlpha=y*.72,i.strokeStyle="#161124",i.lineWidth=(b.w+7.5)*(1-p*.42),i.beginPath(),i.ellipse(0,0,A+4,N+6,0,0,Math.PI*2),i.stroke()),i.globalAlpha=y*.8,i.strokeStyle=b.outerCol,i.lineWidth=(b.w+4.5)*(1-p*.42),i.beginPath(),i.ellipse(0,0,A+4,N+6,0,0,Math.PI*2),i.stroke(),i.globalAlpha=y*.96,i.strokeStyle=b.midCol,i.lineWidth=b.w*(1-p*.42),i.beginPath(),i.ellipse(0,0,A,N,0,0,Math.PI*2),i.stroke(),i.globalAlpha=y,i.strokeStyle="#ffffff",i.lineWidth=2.2,i.beginPath(),i.ellipse(0,0,A,N,0,0,Math.PI*2),i.stroke(),i.restore()}for(let g=_.length-1;g>=0;g--){let b=_[g],p=(H-b.t0)/b.dur;if(p<0)continue;if(p>=1){_.splice(g,1);continue}let x=1-Math.pow(1-p,2.5),y=1-Math.pow(p,1.65),A=b.rx0+(b.rx1-b.rx0)*x,N=b.ry0+(b.ry1-b.ry0)*x,L=b.a0+b.dir*p*1.45,fe=[];for(let ae=0;ae<=18;ae++){let he=L+ae/18*b.span*b.dir;fe.push([b.x+Math.cos(he)*A,b.y+Math.sin(he)*N])}i.save(),q&&(i.globalCompositeOperation="lighter"),ve(i,fe,b.w*(1-p*.35),b.col,b.core,y,q,!0),i.restore()}for(let g=re.length-1;g>=0;g--){let b=re[g],p=(H-b.t0)/b.dur;if(p<0)continue;if(p>=1){re.splice(g,1);continue}let x=p<.12?p/.12:1-Math.pow((p-.12)/.88,1.42),y=.6+.72*Math.sin(Math.min(1,p*1.4)*Math.PI*.5);i.save(),i.translate(b.x,b.y),i.rotate(p*.18),q&&(i.globalCompositeOperation="lighter"),i.beginPath();for(let N=0;N<32;N++){let L=N/32*Math.PI*2+b.rot,fe=N%2===0,ae=N%4===0,he=(fe?ae?96:64:22)*y,ie=Math.cos(L)*he,Y=Math.sin(L)*he;N===0?i.moveTo(ie,Y):i.lineTo(ie,Y)}i.closePath(),i.globalAlpha=x*.94,i.fillStyle="#ffcf38",i.fill(),q||(i.strokeStyle="#181024",i.lineWidth=1.6,i.stroke());let A=i.createRadialGradient(0,0,5,0,0,52*y);A.addColorStop(0,"#ffffff"),A.addColorStop(.54,"#fff8cc"),A.addColorStop(.82,"rgba(56, 232, 255, 0.45)"),A.addColorStop(1,"rgba(255, 208, 56, 0)"),i.globalAlpha=x,i.fillStyle=A,i.beginPath(),i.arc(0,0,52*y,0,Math.PI*2),i.fill(),i.restore()}for(let g=Q.length-1;g>=0;g--){let b=Q[g],p=(H-b.t0)/b.dur;if(p>=1){Q.splice(g,1);continue}let x=1-Math.pow(1-p,2.5),y=b.x+Math.cos(b.a)*b.dist*x,A=b.y+Math.sin(b.a)*b.dist*x,N=1-Math.pow(p,2),L=b.sz*(1-p*.25);i.save(),i.translate(y,A),i.rotate(b.a),i.globalAlpha=N,i.fillStyle=b.col,i.strokeStyle=q?"#ffffff":"#141022",i.lineWidth=1.5,i.beginPath(),i.moveTo(L*1.55,0),i.lineTo(0,-L*.56),i.lineTo(-L*1.15,0),i.lineTo(0,L*.56),i.closePath(),i.fill(),i.stroke(),i.restore()}for(let g=K.length-1;g>=0;g--){let b=K[g],p=(H-b.t0)/b.dur;if(p>=1){K.splice(g,1);continue}let x=1-Math.pow(1-p,2.9),y=b.x+Math.cos(b.a)*b.dist*x,A=b.y+Math.sin(b.a)*b.dist*x-Math.sin(p*Math.PI)*14,N=1-Math.pow(p,2.1),L=b.sz*(1-p*.22);i.save(),i.translate(y,A),i.rotate(b.rot0+b.rv*p),i.globalAlpha=N,i.fillStyle=b.isBlue?"#4ab4ff":"#2c2544",i.strokeStyle=q?"#dffbff":"#141022",i.lineWidth=1.6,i.fillRect(-L/2,-L/2,L,L),i.strokeRect(-L/2,-L/2,L,L),i.fillStyle=b.isBlue?"#e4fbff":"#ffcf38",i.fillRect(-L/2+1,-L/2+1,L*.45,L*.36),i.restore()}if(V){for(let g of se){g.y=(g.y+g.vy*.016)%1;let b=Math.sin(g.y*Math.PI)*.94,p=T.midX+g.x+Math.sin(m*4.5+g.phase)*g.sway,x=T.by+16-g.y*108,y=g.sz*(1-g.y*.42);i.save(),q&&(i.globalCompositeOperation="lighter"),i.globalAlpha=b,i.fillStyle=g.cyan?"#58ecff":"#ffcf38",i.beginPath(),g.diamond?(i.moveTo(p,x-y*1.45),i.lineTo(p+y,x),i.lineTo(p,x+y*1.45),i.lineTo(p-y,x),i.closePath()):i.arc(p,x,y,0,Math.PI*2),i.fill(),i.restore()}if(C.visible&&H-ee>340){ee=H;let g=Math.random()<.55,b=g?T.by+2:T.by+T.bh-2,p=g?T.by-22:T.by+T.bh+18,x=T.bx+14+Math.random()*(T.bw-28),y=T.bx+14+Math.random()*(T.bw-28);C.bolt(x,b,y,p,{dur:210,width:1.9,jag:.32,midColor:"#c4f8ff",outerColor:"#7b3aff",outerColorDark:"#38ecff"})}}});function Se(){W.forEach(i=>clearTimeout(i)),W=[]}function Te(){R.forEach(i=>clearTimeout(i)),R=[]}function Le(i,{cinematic:H=!1}={}){let q=typeof i=="boolean"?i:D.getAttribute("aria-checked")!=="true",oe=D.getAttribute("aria-checked")==="true";if(q===oe)return;Se(),be(),O(G,1300);let m=we(),T=oe?m.rightX:m.leftX,g=q?m.rightX:m.leftX,b=performance.now();if(q){pe(1),V=!1,M.on=!1,f.toggleFlashStep(),X.push({t0:b,dur:620,x:T-76,y:m.cy,r:24,driftX:-14,fill:"rgba(56, 232, 255, 0.24)",stroke:"rgba(36, 216, 255, 0.72)",maxA:.86},{t0:b+14,dur:600,x:T-56,y:m.cy,r:25,driftX:-10,fill:"rgba(138, 68, 255, 0.32)",stroke:"rgba(168, 96, 255, 0.84)",maxA:.9},{t0:b+28,dur:580,x:T-36,y:m.cy,r:26,driftX:-6,fill:"rgba(232, 25, 86, 0.40)",stroke:"rgba(255, 58, 110, 0.90)",maxA:.95},{t0:b+42,dur:550,x:T-18,y:m.cy,r:26,driftX:-2,fill:"rgba(56, 232, 255, 0.46)",stroke:"rgba(140, 246, 255, 0.95)",maxA:.96},{t0:b+56,dur:510,x:T-2,y:m.cy,r:26,driftX:8,fill:"rgba(255, 255, 255, 0.52)",stroke:"rgba(255, 255, 255, 0.95)",maxA:.98}),j.push({t0:b,dur:520,w:14.5,rimCol:"#e8195a",midCol:"#18d8ff",pts:[[m.bx-48,m.by+m.bh+56],[m.midX-8,m.cy+14],[m.midX-28,m.cy-2],[m.midX+24,m.cy-6],[m.midX+4,m.cy-22],[m.bx+m.bw+54,m.by-52]]},{t0:b+28,dur:460,w:7.5,rimCol:"#8b4dff",midCol:"#ffcf38",pts:[[m.bx-64,m.cy+18],[m.midX-22,m.cy+6],[m.midX+12,m.cy-12],[m.bx+m.bw+66,m.cy-24]]}),C.bolt(m.bx-48,m.cy+12,m.bx+m.bw+38,m.cy-14,{dur:290,width:2.6,jag:.28,midColor:"#d0faff",outerColor:"#18c8ff",outerColorDark:"#38ecff"}),C.bolt(m.bx-30,m.cy-24,m.bx+m.bw+24,m.cy+20,{dur:270,width:2.2,jag:.3,midColor:"#ffe0f0",outerColor:"#e8195a",outerColorDark:"#ff3a6e"}),C.bolt(m.bx-16,m.by+m.bh+18,m.bx+m.bw+44,m.by-20,{dur:250,width:2,jag:.28,midColor:"#e6d8ff",outerColor:"#7b3aff",outerColorDark:"#a855f7"});for(let x=0;x<14;x++){let y=m.by-24+x/13*(m.bh+48),A=130+x%4*46;ke.push({t0:b+x*10,dur:380,x0:m.bx-96+x%3*24,x1:m.bx-96+x%3*24+A,y,w:x%3===0?5.2:x%2===0?3.4:2.2,dir:1,colLight:x%4===0?"#18c8ff":x%5===0?"#e8194a":"#161024",colDark:x%3===0?"#58ecff":x%3===1?"#ff3a6e":"#ffcf38"})}u(c,"\u30B7\u30E5\u30C3!",{x:m.bx+8,y:m.by-58,palette:"cyan",size:28,tilt:-10,dur:780}),u(c,"\u77AC\u6B69!",{x:m.bx+m.bw+10,y:m.by-44,palette:"cyan",size:29,tilt:-7,dur:800}),D.setAttribute("aria-checked","true"),D.classList.add("dashing"),c.classList.add("on","dashing"),B.getAnimations().forEach(x=>x.cancel());let p=H?740:125;H?B.animate([{transform:"translateX(-77px) scaleX(0.80) scaleY(1.22)",offset:0},{transform:"translateX(-68px) scaleX(1.48) scaleY(0.72)",offset:.72},{transform:"translateX(0px) scaleX(1.30) scaleY(0.80)",offset:.92},{transform:"translateX(0px) scale(1)",offset:1}],{duration:p+90,easing:"cubic-bezier(0.2, 0.9, 0.25, 1)"}):B.animate([{transform:"translateX(-77px) scaleX(1.48) scaleY(0.72)"},{transform:"translateX(5px) scaleX(1.24) scaleY(0.82)",offset:.72},{transform:"translateX(0px) scale(1)"}],{duration:190,easing:"cubic-bezier(0.18, 0.95, 0.25, 1)"}),W.push(setTimeout(()=>{pe(2),D.classList.remove("dashing"),c.classList.remove("dashing"),f.toggleBoom(),w(c,10.5,340),D.animate([{transform:"translateX(0px) scaleX(1) scaleY(1)"},{transform:"translateX(12px) scaleX(1.07) scaleY(0.93)",offset:.18},{transform:"translateX(-4px) scaleX(0.98) scaleY(1.02)",offset:.54},{transform:"translateX(0px) scale(1)"}],{duration:310,easing:"cubic-bezier(0.16, 1, 0.3, 1)"});let x=performance.now();Z.push({t0:x,dur:680,x:g-30,y:m.cy,shiftX:-14,rx0:16,rx1:48,ry0:32,ry1:118,w:9.5,tilt:-.11,midCol:"#24dcff",outerCol:"#ffcf38"},{t0:x+45,dur:620,x:g-10,y:m.cy,shiftX:-6,rx0:12,rx1:36,ry0:26,ry1:92,w:6.5,tilt:-.09,midCol:"#58f0ff",outerCol:"#e8195a"},{t0:x+95,dur:560,x:g+8,y:m.cy,shiftX:4,rx0:10,rx1:28,ry0:20,ry1:68,w:4.5,tilt:-.06,midCol:"#ffdf6b",outerCol:"#38ecff"}),_.push({t0:x,dur:560,x:g-6,y:m.cy,rx0:46,rx1:126,ry0:42,ry1:106,a0:-2.15,span:2.35,dir:1,w:12.5,col:"#18d8ff",core:"#f2ffff"},{t0:x+28,dur:540,x:g-6,y:m.cy,rx0:42,rx1:118,ry0:38,ry1:98,a0:1.05,span:2.25,dir:-1,w:11,col:"#e8195a",core:"#fff2a8"}),re.push({t0:x,dur:560,x:g,y:m.cy,rot:.12});for(let y=0;y<6;y++){let A=y/6*Math.PI*2+.25,N=82+Math.random()*44,L=y%2===0;C.bolt(g,m.cy,g+Math.cos(A)*N,m.cy+Math.sin(A)*N*.85,{dur:280,width:2.4,jag:.28,midColor:L?"#fff4b0":"#80f4ff",outerColor:L?"#e8194a":"#2458ff",outerColorDark:L?"#ffae24":"#38ecff"})}for(let y=0;y<24;y++){let A=y/24*Math.PI*2+(Math.random()-.5)*.22;Q.push({t0:x,dur:560+Math.random()*180,x:g,y:m.cy,a:A,dist:56+Math.random()*88,sz:4.5+Math.random()*5.2,col:y%4===0?"#ffcf38":y%5===0?"#ff3a6e":"#48ecff"})}for(let y=0;y<8;y++){let A=-1.2+y/7*2.4+(Math.random()-.5)*.25;K.push({t0:x,dur:640+Math.random()*180,x:g,y:m.cy,a:A,dist:66+Math.random()*76,sz:7.5+Math.random()*5.5,rot0:Math.random()*6.28,rv:(Math.random()-.5)*9,isBlue:y%2===0})}C.sparks(g,m.cy,{n:32,speed:290,dur:520,colors:["#38ecff","#ffcf38","#ff3a6e","#ffffff"],size:4}),u(c,"\u30C9\u30F3\u30C3!!",{x:g+26,y:m.by-58,palette:"solar",size:34,tilt:-8,dur:940}),S.textContent="02 MACH SONIC BOOM! Triple shock-cone + plasma crescents on impact!"},p)),W.push(setTimeout(()=>{pe(3),V=!0,be(),M.on=!0,u(c,"\u30E1\u30E9\u30E1\u30E9\u30C3!!",{x:m.midX+6,y:m.by-94,palette:"arcane",size:28,tilt:-5,dur:1320}),S.textContent="03 OVERDRIVE LOCKED ON \u2014 roaring cyan-violet plasma flames & orbiting ribbons."},p+(H?980:320))),k("Turbo flash step enabled")}else V=!1,M.on=!1,pe(0),D.setAttribute("aria-checked","false"),D.classList.remove("dashing"),c.classList.remove("on","dashing"),f.toggleOff(),X.push({t0:b,dur:460,x:T+36,y:m.cy,r:24,driftX:12,fill:"rgba(134, 68, 255, 0.30)",stroke:"rgba(168, 96, 255, 0.78)",maxA:.85},{t0:b+18,dur:430,x:T+16,y:m.cy,r:25,driftX:6,fill:"rgba(56, 232, 255, 0.38)",stroke:"rgba(88, 240, 255, 0.86)",maxA:.9},{t0:b+36,dur:390,x:T-2,y:m.cy,r:25,driftX:0,fill:"rgba(255, 255, 255, 0.42)",stroke:"rgba(180, 246, 255, 0.92)",maxA:.92}),_.push({t0:b,dur:420,x:g+8,y:m.cy,rx0:36,rx1:88,ry0:32,ry1:72,a0:1.4,span:2.1,dir:1,w:8.5,col:"#38ecff",core:"#ffffff"}),C.bolt(T+12,m.cy,g-10,m.cy,{dur:210,width:2.4,jag:.25,midColor:"#b8f4ff",outerColor:"#2660ff",outerColorDark:"#38ecff"}),C.ring(g,m.cy,{r0:8,r1:48,dur:300,color:"#58ecff",outerColor:"#6b38ff",width:5.5}),u(c,"\u30B7\u30E5\u30F3\u30C3!",{x:g-20,y:m.by-48,palette:"cyan",size:24,tilt:9,dur:660}),S.textContent="Vanished back to standby stance.",k("Turbo flash step disabled")}function l(){Te(),Se(),V=!1,J=0,M.snap(0),X=[],j=[],Z=[],_=[],re=[],Q=[],K=[],ke=[],D.setAttribute("aria-checked","false"),D.classList.remove("dashing"),c.classList.remove("on","dashing"),B.getAnimations().forEach(i=>i.cancel()),D.getAnimations().forEach(i=>i.cancel()),pe(0),S.textContent="Standby. Flip to flash-step with afterimages and sonic boom."}function te(){l(),R.push(setTimeout(()=>Le(!0,{cinematic:!0}),550)),R.push(setTimeout(()=>Le(!1),4650))}D.addEventListener("click",()=>{Te(),Le()}),v.querySelectorAll(".tp-chips .chip[data-tp]").forEach(i=>{i.addEventListener("click",()=>{let H=i.dataset.tp;H==="demo"?te():H==="on"?(Te(),Le(!0)):H==="off"&&(Te(),Le(!1))})}),r.tp={set:(i,H)=>Le(!!i,H),demo:te,reset:l}})()}bridge({root:e,emit:t}){let o=this._sw=e.querySelector(".tp"),s=this.getAttribute("label");s&&(e.querySelector(".tp-cap").textContent=s,o.setAttribute("aria-label",s)),new MutationObserver(()=>t("change",this.checked)).observe(o,{attributes:!0,attributeFilter:["aria-checked"]}),this.hasAttribute("checked")&&this.set(!0)}get checked(){return this._sw.getAttribute("aria-checked")==="true"}set checked(e){!!e!==this.checked&&this.set(!!e)}};Oe("aura-toggle",lt);var Zt=`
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
`,nt=class extends De{static key="nm";static markup=Zt;setup(e){let{document:t,soloKey:o,state:s,ELEMENTS:n,getElement:a,elStyleIdx:h,sound:f,spawnSfx:u,mountLiveSfx:z,layoutCallbacks:I,api:r,makeAura:F,makeFx:E,shake:w,flashHot:O,rgbRecoil:P,announce:k}=e;(()=>{let v=t.getElementById("s-nm"),G=v.closest(".cell"),d=v.querySelector(".nm"),c=d.querySelector(".dim"),D=d.querySelector(".cutin"),B=d.querySelector(".toast-slot"),S=d.querySelector(".toast"),M=S.querySelector(".msg"),U=S.querySelector(".x"),C=v.querySelector(".nm-send"),X=t.getElementById("l-nm"),j=F(d,{mode:"flameBar",palette:"solar",height:22,speed:1.5,z:6}),Z=E(d,{z:9,bleed:0}),_=["Challenger approaching \u2014 lobby match ready in 5s.","Combo rank S++ achieved! Replay saved to gallery.","Super gauge full \u2014 Overdrive deployment unlocked.","Frame data updated: zero dropped frames on GPU."],re=0,Q=!1,K=!1,ke=0;function R(){let be=B.offsetLeft,we=B.offsetTop,ve=S.offsetWidth||d.clientWidth-36,ne=S.offsetHeight||68;j.place(be-16,we-48,ve+32,ne+48+14,{cx:16+ve/2,cy:48+ne/2,hw:ve/2,hh:ne/2,r:14}),j.p1=16+ve,j.level=1.6}I.push(R);function W(ee){if(K)return;V=typeof ee=="string"?ee:null,K=!0,Q=!1,j.snap(0),S.classList.remove("up"),S.style.opacity="0",M.textContent=V??e.host.getAttribute("message")??_[re++%_.length],O(G,1700),f.cutIn(),X.textContent="SUPER CUT-IN INTERRUPT!";let se=d.clientWidth,pe=d.clientHeight;c.animate([{opacity:0},{opacity:.72,offset:.14},{opacity:.65,offset:.74},{opacity:0}],{duration:920,fill:"forwards"}),D.animate([{opacity:1,transform:"rotate(-7deg) translateX(-110%) scaleY(0.45)"},{opacity:1,transform:"rotate(-7deg) translateX(0%) scaleY(1.06)",offset:.15},{opacity:1,transform:"rotate(-7deg) translateX(2%) scaleY(1.0)",offset:.74},{opacity:0,transform:"rotate(-7deg) translateX(110%) scaleY(0.35)"}],{duration:820,easing:"cubic-bezier(0.14, 0.9, 0.25, 1)",fill:"forwards"}),Z.speedLines(0,pe*.45,se,pe*.45,{n:18,spreadY:56,dur:640,color:"#38e4ff"}),u(d,"\u30AB\u30C3!!",{x:se*.76,y:pe*.28,palette:"cyan",size:32,tilt:-14,dur:760}),setTimeout(()=>{R(),S.classList.add("up"),S.animate([{opacity:0,transform:"translateY(-38px) scale(1.08, 0.88)"},{opacity:1,transform:"translateY(4px) scale(0.98, 1.04)",offset:.52},{opacity:1,transform:"translateY(0) scale(1)"}],{duration:280,easing:"cubic-bezier(0.2, 1.5, 0.35, 1)",fill:"forwards"}),w(d,5,220),P(S);let be=a(),we=B.offsetLeft+S.offsetWidth/2,ve=B.offsetTop+S.offsetHeight/2;Z.ring(we,ve,{r0:26,r1:155,dur:360,color:be.hex.sec,outerColor:be.hex.pri,width:7,aspect:.32}),Z.bolt(B.offsetLeft+10,B.offsetTop+6,B.offsetLeft+S.offsetWidth-10,B.offsetTop+S.offsetHeight-6,{dur:280,width:2.2,midColor:be.hex.boltMid,outerColor:be.hex.boltOut,outerColorDark:be.hex.boltDark}),Z.sparks(we,ve,{n:18,speed:230,dur:440,colors:be.hex.sparks}),j.on=!0,Q=!0,K=!1,X.textContent="Alert landed with live HDR flame border. Click \xD7 to katana-bisect it.",k(`New message: ${M.textContent}`)},580)}let V=null;function J({holdMs:ee=0}={}){if(!Q||K)return;e.emit("aura-dismiss"),Q=!1,K=!0,j.snap(0),S.classList.remove("up");let se=a(),pe=B.offsetLeft,be=B.offsetTop,we=S.offsetWidth,ve=S.offsetHeight;S.getAnimations().forEach(H=>H.cancel());let ne=S.cloneNode(!0),Se=S.cloneNode(!0);ne.className="toast half",Se.className="toast half",ne.style.opacity="1",Se.style.opacity="1",ne.style.clipPath="polygon(0 0, 100% 0, 100% 24%, 0 76%)",Se.style.clipPath="polygon(0 76%, 100% 24%, 100% 100%, 0 100%)";let Te=t.createElement("div");Te.className="bisect-seam",S.style.opacity="0",B.append(ne,Se,Te),f.slash(1.28),w(d,7,260),P(d),Z.slash(pe+we+16,be+ve*.14,pe-16,be+ve*.86,{dur:340,bend:-10,width:18,color:se.hex.slash,midColor:se.hex.slashMid});for(let H of[.22,.5,.78]){let q=pe+we*H,oe=be+ve*(.76-H*.52);Z.sparks(q,oe,{n:10,speed:235,dur:460,colors:se.hex.sparks,size:3.4})}Z.glint(pe+we*.52,be+ve*.49,{r:30,dur:280,color:"#ffffff"}),u(d,"\u4E00\u5200\u4E21\u65AD!!",{x:pe+we*.54,y:be+ve+38,palette:se.sfx,size:26,tilt:-11,dur:740});let Le=540+ee,l=ee>0?.18:.2,te=ee>0?.78:.22;Te.animate([{opacity:0,transform:"translateY(-50%) rotate(-10.5deg) scaleX(0.08) scaleY(1.8)"},{opacity:1,transform:"translateY(-50%) rotate(-10.5deg) scaleX(1.06) scaleY(1.25)",offset:.14},{opacity:.95,transform:"translateY(-50%) rotate(-10.5deg) scaleX(1.02) scaleY(0.95)",offset:te},{opacity:0,transform:"translateY(-50%) rotate(-10.5deg) scaleX(1.12) scaleY(0.15)"}],{duration:Le,easing:"cubic-bezier(0.18, 0.9, 0.3, 1)",fill:"forwards"});let i=ne.animate([{transform:"translate(0, 0) rotate(0deg)",opacity:1},{transform:"translate(-2px, -1px) rotate(0deg)",opacity:1,offset:l},{transform:"translate(-22px, -14px) rotate(-2.4deg)",opacity:ee>0?.96:.45,offset:te},{transform:"translate(-34px, -22px) rotate(-4deg)",opacity:0}],{duration:Le,easing:"cubic-bezier(0.22, 0.85, 0.35, 1)",fill:"forwards"});Se.animate([{transform:"translate(0, 0) rotate(0deg)",opacity:1},{transform:"translate(2px, 1px) rotate(0deg)",opacity:1,offset:l},{transform:"translate(24px, 15px) rotate(2.6deg)",opacity:ee>0?.96:.45,offset:te},{transform:"translate(38px, 24px) rotate(4.2deg)",opacity:0}],{duration:Le,easing:"cubic-bezier(0.22, 0.85, 0.35, 1)",fill:"forwards"}),i.onfinish=()=>{ne.remove(),Se.remove(),Te.remove(),K=!1,X.textContent='Clean 14\xB0 katana bisect! Press "Send cut-in alert" to fire again.',k("Notification dismissed")}}(function ee(se){if(requestAnimationFrame(ee),Q&&Z.visible&&se-ke>1100+Math.random()*700){ke=se;let pe=B.offsetLeft,be=B.offsetTop,we=S.offsetWidth,ve=pe+20+Math.random()*(we-60);Z.bolt(ve,be,ve+42,be-6,{dur:170,width:1.5,jag:.25,anchorFlare:!1})}})(performance.now()),C.addEventListener("click",W),U.addEventListener("click",()=>J()),r.nm={get up(){return Q},arrive:W,dismiss:J}})()}bridge({root:e}){this.hasAttribute("heading")&&(e.querySelector(".toast b").textContent=this.getAttribute("heading"))}get open(){return this.up}};Oe("aura-toast",nt);de.muted=!0;de.setTheme("dark");
