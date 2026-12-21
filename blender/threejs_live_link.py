bl_info = {
    "name": "three.js Live Link",
    "author": "Demian Gordon / Shoggoth Studios",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "3D View > Sidebar (N) > Live Link",
    "description": "Stream a camera (and simple stand-in objects) from a three.js page into Blender, live, over localhost",
    "doc_url": "https://github.com/shoggoth-studio/threejs-blender-live-link",
    "category": "Camera",
}
# MIT licence. See LICENSE.
#
# How it works
#   A tiny HTTP server listens on 127.0.0.1 only (this computer; nothing on the network can reach it).
#   The three.js page POSTs its state as JSON; a Blender timer applies the newest state on the main thread.
#   Everything it creates lives in the LIVE_LINK collection. It never saves your .blend.
#
# Message (POST / , body = JSON, Content-Type text/plain is fine):
#   {
#     "camera": {
#       "location_blender": [x, y, z],                 # metres, Blender axes (Z up)
#       "rotation_euler_deg_blender_XYZ": [rx, ry, rz], # degrees; X 90 = level camera
#       "focal_length_mm": 35, "sensor_width_mm": 36, "sensor_height_mm": 24,
#       "sensor_fit": "HORIZONTAL" | "VERTICAL" | "AUTO",
#       "focus_distance_m": 2.5, "f_stop": 2.8           # optional
#     },
#     "objects": [                                       # optional stand-ins
#       {"id": "actor_1", "kind": "mannequin", "height_m": 1.75, "location_blender": [x,y,z], "rotation_z_deg": 0},
#       {"id": "box_1", "kind": "box", "size_m": [w, d, h], "location_blender": [x,y,z], "rotation_z_deg": 0}
#     ],
#     "make_active": true                                # make the live camera the scene camera
#   }
#   GET / returns {"ok": true, "applied": n} so a page can show "linked".

import bpy, bmesh, json, math, threading, time
from mathutils import Matrix
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

COLL = "LIVE_LINK"
_server = None
_latest = {"data": None, "seq": 0}
_applied = {"seq": 0, "count": 0, "err": ""}
_lock = threading.Lock()


def _port():
    try:
        return bpy.context.preferences.addons[__name__].preferences.port
    except Exception:
        return 8765


class _Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        self._json(200, {"ok": True, "app": "blender", "applied": _applied["count"], "error": _applied["err"]})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0") or 0)
        if n > 2_000_000:
            return self._json(413, {"ok": False})
        try:
            d = json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception as e:
            _applied["err"] = str(e)[:200]
            return self._json(400, {"ok": False})
        with _lock:
            _latest["data"] = d
            _latest["seq"] += 1
        self._json(200, {"ok": True})


def _collection(name, parent=None):
    c = bpy.data.collections.get(name)
    if not c:
        c = bpy.data.collections.new(name)
        (parent.children if parent else bpy.context.scene.collection.children).link(c)
    return c


def _mannequin_mesh(name, height):
    k = height / 1.75
    bm = bmesh.new()
    def cyl(x, z, r, depth):
        bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=r, radius2=r, depth=depth, matrix=Matrix.Translation((x, 0, z)))
    def sph(x, y, z, r):
        bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=r, matrix=Matrix.Translation((x, y, z)))
    sph(0, 0, 1.64 * k, 0.115 * k)
    cyl(0, 1.22 * k, 0.17 * k, 0.56 * k)
    for x in (-0.09, 0.09):
        cyl(x * k, 0.47 * k, 0.07 * k, 0.94 * k)
    for x in (-0.25, 0.25):
        cyl(x * k, 1.18 * k, 0.045 * k, 0.62 * k)
    sph(0, 0.13 * k, 1.64 * k, 0.03 * k)  # nose: faces +Y
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return me


def _box_mesh(name, size):
    w, d, h = size
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0, 0, 0.5)) @ Matrix.Diagonal((w, d, h, 1)))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return me


def _object(p, coll):
    name = "LIVE_" + str(p.get("id", "obj"))
    kind = p.get("kind", "empty")
    key = json.dumps([kind, p.get("height_m"), p.get("size_m")])
    o = bpy.data.objects.get(name)
    if o and o.get("live_key") != key:
        bpy.data.objects.remove(o, do_unlink=True)
        o = None
    if not o:
        if kind == "mannequin":
            o = bpy.data.objects.new(name, _mannequin_mesh(name, float(p.get("height_m") or 1.75)))
        elif kind == "box":
            o = bpy.data.objects.new(name, _box_mesh(name, p.get("size_m") or [0.5, 0.5, 0.5]))
        else:
            o = bpy.data.objects.new(name, None)
            o.empty_display_type = "CUBE"
            o.empty_display_size = 0.2
        o["live_key"] = key
        coll.objects.link(o)
    o.location = p["location_blender"]
    o.rotation_mode = "XYZ"
    if "rotation_euler_deg_blender_XYZ" in p:
        o.rotation_euler = [math.radians(v) for v in p["rotation_euler_deg_blender_XYZ"]]
    else:
        o.rotation_euler = (0, 0, math.radians(p.get("rotation_z_deg", 0)))
    o.hide_render = not p.get("in_renders", False)
    return o


def _apply(d):
    root = _collection(COLL)
    c = d.get("camera")
    if c:
        cam = bpy.data.objects.get("LIVE_camera")
        if not cam:
            cam = bpy.data.objects.new("LIVE_camera", bpy.data.cameras.new("LIVE_camera"))
            root.objects.link(cam)
        cd = cam.data
        if "focal_length_mm" in c: cd.lens = c["focal_length_mm"]
        if "sensor_width_mm" in c: cd.sensor_width = c["sensor_width_mm"]
        if "sensor_height_mm" in c: cd.sensor_height = c["sensor_height_mm"]
        if "sensor_fit" in c: cd.sensor_fit = c["sensor_fit"]
        if "focus_distance_m" in c:
            cd.dof.use_dof = True
            cd.dof.focus_distance = float(c["focus_distance_m"])
        stop = c.get("f_stop", c.get("t_stop"))
        if stop:
            cd.dof.aperture_fstop = float(stop)
        cam.location = c["location_blender"]
        cam.rotation_mode = "XYZ"
        cam.rotation_euler = [math.radians(v) for v in c["rotation_euler_deg_blender_XYZ"]]
        if d.get("make_active", True):
            bpy.context.scene.camera = cam
    objs = d.get("objects")
    if objs is not None:
        oc = _collection(COLL + "_objects", root)
        seen = {_object(p, oc).name for p in objs}
        for o in oc.objects:  # removed on the page: hidden here, never deleted
            o.hide_viewport = o.name not in seen


def _tick():
    if _server is None:
        return None
    with _lock:
        d, s = _latest["data"], _latest["seq"]
    if d is not None and s != _applied["seq"]:
        try:
            _apply(d)
            _applied["count"] += 1
            _applied["err"] = ""
        except Exception as e:
            _applied["err"] = str(e)[:200]
        _applied["seq"] = s
    return 0.05


def start():
    global _server
    if _server:
        return
    _server = ThreadingHTTPServer(("127.0.0.1", _port()), _Handler)
    threading.Thread(target=_server.serve_forever, daemon=True).start()
    bpy.app.timers.register(_tick, first_interval=0.05, persistent=True)


def stop():
    global _server
    if _server:
        _server.shutdown()
        _server.server_close()
        _server = None


class LIVELINK_Prefs(bpy.types.AddonPreferences):
    bl_idname = __name__
    port: bpy.props.IntProperty(name="Port", default=8765, min=1024, max=65535)
    def draw(self, ctx):
        self.layout.prop(self, "port")


class LIVELINK_OT_start(bpy.types.Operator):
    bl_idname = "livelink.start"
    bl_label = "Start live link"
    def execute(self, ctx):
        try:
            start()
            self.report({"INFO"}, "Listening on 127.0.0.1:%d" % _port())
        except OSError as e:
            self.report({"ERROR"}, "Port %d is busy: %s" % (_port(), e))
        return {"FINISHED"}


class LIVELINK_OT_stop(bpy.types.Operator):
    bl_idname = "livelink.stop"
    bl_label = "Stop live link"
    def execute(self, ctx):
        stop()
        return {"FINISHED"}


class LIVELINK_PT_panel(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Live Link"
    bl_label = "three.js Live Link"
    def draw(self, ctx):
        L = self.layout
        if _server:
            L.label(text="Listening on 127.0.0.1:%d" % _port(), icon="LINKED")
            L.label(text="Updates applied: %d" % _applied["count"])
            if _applied["err"]:
                L.label(text=_applied["err"][:60], icon="ERROR")
            L.operator("livelink.stop", icon="CANCEL")
        else:
            L.label(text="Not listening", icon="UNLINKED")
            L.operator("livelink.start", icon="PLAY")
        L.label(text="Writes only to LIVE_LINK. Never saves.")


_classes = (LIVELINK_Prefs, LIVELINK_OT_start, LIVELINK_OT_stop, LIVELINK_PT_panel)


def register():
    for c in _classes:
        bpy.utils.register_class(c)


def unregister():
    stop()
    for c in reversed(_classes):
        bpy.utils.unregister_class(c)
