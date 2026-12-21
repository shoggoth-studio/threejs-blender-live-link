# three.js → Blender Live Link

Frame a shot in a three.js page in your browser and watch Blender's camera follow, live.
Lens, sensor, focus, position and rotation stream across about ten times a second, plus simple stand-ins
(a mannequin at a real height, boxes, empties) for blocking.

Built by **Demian Gordon** at **Shoggoth Studios** for browser-based set scouting: scout the set in a light
web viewer, then have the matching camera already sitting in Blender.

## What's here

| Path | What it is |
|---|---|
| `blender/threejs_live_link.py` | Blender add-on (4.2+). Listens on `127.0.0.1:8765` only and applies the newest state to a `LIVE_LINK` collection. Never saves your file. |
| `threejs/live-link.js` | Drop-in ES module for any three.js page: `new LiveLink({ camera }).start()`. |
| `demo/index.html` | A tiny scene (grid, a figure, a box) with the checkbox wired up. |

## Quick start

1. **Blender:** Edit › Preferences › Add-ons › Install from Disk › pick `blender/threejs_live_link.py`, enable it.
   In the 3D View press **N**, open the **Live Link** tab, click **Start live link**.
2. **Browser:** serve this folder locally (for example `python -m http.server 8000` in the repo root) and open
   `http://localhost:8000/demo/`. Tick **Live link to Blender**, then orbit.
3. In Blender, look through `LIVE_camera` (View › Cameras › Active Camera). It follows the browser.

## Use it in your own page

```js
import { LiveLink, objectMessage } from './live-link.js';

const link = new LiveLink({
  camera,                                   // a THREE.PerspectiveCamera
  focusDistance: () => 2.5,                 // optional, metres
  objects: () => [objectMessage(actor, { id: 'actor_1', kind: 'mannequin', heightM: 1.75 })], // optional
  onStatus: s => console.log(s),            // 'linked' | 'connecting' | 'off' | an error hint
});
link.start();   // link.stop() to end
```

Options: `url` (default `http://127.0.0.1:8765/`), `rate` (Hz, default 10), `scale` (three.js units → metres),
`offset` (metres added in Blender axes, e.g. to put your floor at Blender's floor), `fStop`, `makeActive`.

## How the axes work

three.js is Y-up with cameras looking down −Z; Blender is Z-up. Positions map `(x, y, z) → (x, −z, y)`.
Rotations go through the full matrix (basis change, then Blender `XYZ` Euler), so pan, tilt **and roll** come across exactly,
including Dutch angles. Focal length is taken from the camera's effective FOV (it honours `camera.zoom`) and its film size
(`camera.filmGauge`, default 35 mm across the wider side).

## Message format

`POST /` with a JSON body (send it as `text/plain` to avoid a CORS preflight):

```json
{
  "camera": {
    "location_blender": [0, -5, 1.6],
    "rotation_euler_deg_blender_XYZ": [90, 0, 0],
    "focal_length_mm": 35, "sensor_width_mm": 36, "sensor_height_mm": 24, "sensor_fit": "HORIZONTAL",
    "focus_distance_m": 5, "f_stop": 2.8
  },
  "objects": [
    {"id": "actor_1", "kind": "mannequin", "height_m": 1.75, "location_blender": [0, 0, 0], "rotation_z_deg": 0},
    {"id": "box_1", "kind": "box", "size_m": [1, 1, 1], "location_blender": [1, 0, 0], "rotation_z_deg": 30}
  ],
  "make_active": true
}
```

`GET /` answers `{"ok": true, "applied": n}`, handy for a "linked" light. Objects removed on the page are hidden in Blender,
not deleted. Stand-ins are kept out of renders unless you send `"in_renders": true`.

## Safety and limits

- The server binds to `127.0.0.1`, so only pages on the same computer can talk to it.
- Pages served from `localhost` or opened as local files work. Pages on public HTTPS sites may be blocked by the browser's
  Private Network Access rules from calling `127.0.0.1`.
- One way for now (browser → Blender). Blender → browser is next.

## Licence

MIT © 2026 Demian Gordon / Shoggoth Studios
