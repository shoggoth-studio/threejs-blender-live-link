// three.js Live Link -> Blender (MIT licence, see LICENSE)
// Streams a THREE.PerspectiveCamera (lens, sensor, position, rotation) and optional stand-in objects
// to the "three.js Live Link" Blender add-on listening on http://127.0.0.1:8765/.
//
//   import { LiveLink } from './live-link.js';
//   const link = new LiveLink({ camera, onStatus: s => console.log(s) });
//   link.start();   // streams ~10x a second while the camera changes
//   link.stop();
//
// Axes: three.js is Y up, -Z forward; Blender is Z up, +Y forward. Positions map (x, y, z) -> (x, -z, y),
// and the camera's world rotation is converted the same way, so what you frame in the browser is what Blender shows.

import * as THREE from 'three';

const R = new THREE.Matrix4().set(1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1); // three -> Blender basis
const D = 180 / Math.PI;

export function toBlenderPosition(v, scale = 1, offset = [0, 0, 0]) {
  return [+(v.x * scale + offset[0]).toFixed(5), +(-v.z * scale + offset[1]).toFixed(5), +(v.y * scale + offset[2]).toFixed(5)];
}

// Blender 'XYZ' Euler (degrees) from a three.js world rotation
export function toBlenderEulerDeg(object) {
  object.updateWorldMatrix(true, false);
  const rot = new THREE.Matrix4().extractRotation(object.matrixWorld);
  const m = new THREE.Matrix4().multiplyMatrices(R, rot);
  const e = new THREE.Euler().setFromRotationMatrix(m, 'ZYX'); // Blender XYZ == three ZYX matrix order
  return [+(e.x * D).toFixed(4), +(e.y * D).toFixed(4), +(e.z * D).toFixed(4)];
}

export function cameraMessage(camera, { scale = 1, offset = [0, 0, 0], focusDistance, fStop } = {}) {
  const w = camera.getFilmWidth(), h = camera.getFilmHeight();
  const fov = camera.getEffectiveFOV() / D; // honours camera.zoom
  const focal = 0.5 * h / Math.tan(fov / 2);
  const pos = new THREE.Vector3().setFromMatrixPosition(camera.matrixWorld);
  const msg = {
    location_blender: toBlenderPosition(pos, scale, offset),
    rotation_euler_deg_blender_XYZ: toBlenderEulerDeg(camera),
    focal_length_mm: +focal.toFixed(3), sensor_width_mm: +w.toFixed(3), sensor_height_mm: +h.toFixed(3),
    sensor_fit: camera.aspect >= 1 ? 'HORIZONTAL' : 'VERTICAL',
  };
  if (focusDistance != null) msg.focus_distance_m = focusDistance;
  if (fStop != null) msg.f_stop = fStop;
  return msg;
}

// Stand-in object (mannequin, box or empty) for the add-on
export function objectMessage(object, { id, kind = 'empty', heightM, sizeM, scale = 1, offset = [0, 0, 0], inRenders = false } = {}) {
  const pos = new THREE.Vector3().setFromMatrixPosition(object.matrixWorld);
  const msg = { id: id || object.name || object.uuid, kind, location_blender: toBlenderPosition(pos, scale, offset),
    rotation_euler_deg_blender_XYZ: toBlenderEulerDeg(object), in_renders: inRenders };
  if (heightM != null) msg.height_m = heightM;
  if (sizeM) msg.size_m = sizeM;
  return msg;
}

export class LiveLink {
  constructor({ camera, url = 'http://127.0.0.1:8765/', rate = 10, objects = null, scale = 1, offset = [0, 0, 0],
                focusDistance = null, fStop = null, makeActive = true, onStatus = () => {} } = {}) {
    Object.assign(this, { camera, url, rate, objects, scale, offset, focusDistance, fStop, makeActive, onStatus });
    this._timer = null; this._busy = false; this._last = ''; this._lastOk = 0; this._fails = 0;
  }
  payload() {
    const f = typeof this.focusDistance === 'function' ? this.focusDistance() : this.focusDistance;
    const d = { camera: cameraMessage(this.camera, { scale: this.scale, offset: this.offset, focusDistance: f, fStop: this.fStop }),
                make_active: this.makeActive };
    if (this.objects) d.objects = this.objects();
    return JSON.stringify(d);
  }
  async tick() {
    if (this._busy) return;
    const body = this.payload(), now = performance.now();
    if (body === this._last && now - this._lastOk < 2000) return; // only send changes, plus a heartbeat
    this._busy = true;
    try {
      // text/plain keeps it a "simple" request (no CORS preflight)
      const r = await fetch(this.url, { method: 'POST', body, headers: { 'Content-Type': 'text/plain' }, cache: 'no-store' });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      this._last = body; this._lastOk = now; this._fails = 0; this.onStatus('linked');
    } catch (e) {
      this._fails++; this._last = '';
      this.onStatus(this._fails > 3 ? 'Blender not answering (in Blender: N > Live Link > Start live link)' : 'connecting');
    } finally { this._busy = false; }
  }
  start() { if (!this._timer) { this._fails = 0; this.tick(); this._timer = setInterval(() => this.tick(), 1000 / this.rate); } }
  stop() { clearInterval(this._timer); this._timer = null; this.onStatus('off'); }
}
