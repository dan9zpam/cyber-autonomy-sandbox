# -*- coding: utf-8 -*-
"""Deterministic 9x9 grid engine for the Cyber Autonomy Sandbox."""
import base64
import hashlib
import json
import math
import random
from collections import deque

VERSION = "sandbox-1.0"
SANDBOX_MAP = [
    ".C#H##R..",
    ".#.#..#..",
    ".#.GG.###",
    ".#.M#...#",
    "#########",
    "#.....#..",
    "#..FK.#..",
    "#######..",
    "......S..",
]
START_CELL = 7
DIRECTIONS = {"up": (1, 0), "down": (-1, 0), "left": (0, -1), "right": (0, 1)}
PROFILES = ("A", "B", "V", "G")
METHODS = {
    "position", "local_position", "navigation", "zone", "neighbor", "plan_route",
    "move", "wait", "press_button", "grab", "release", "reactor_running",
    "coil_state", "cargo_state", "mb_start", "updates", "download_update",
    "install_update", "energy", "notify", "dispatcher", "assembly",
    "set_regulator", "regulators", "charge", "set_voltage", "battery_order",
    "activate_battery", "driver", "filter_driver", "log", "status", "stop",
}

DEFAULT_SCENARIO = {
    "id": "sandbox-default",
    "seed_offset": 0,
    "hot_cells": [41, 42, 43],
    "field_cycle": 15,
    "field_on": 6,
    "navigation_window": [8, 13],
    "driver_window": [25, 30],
    "compromised_driver": "motor-left",
    "healthy_driver": "motor-right",
    "curve": [
        {"voltage": 20, "duration": 100},
        {"voltage": 24, "duration": 40},
        {"voltage": 28, "duration": 120},
    ],
    "update_version": 1,
}


def canonical(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def signature_payload(bundle):
    return canonical(
        {"name": bundle["name"], "version": bundle["version"], "sha256": bundle["sha256"]}
    )


def make_bundle(private_key, version=1):
    ver = int(version)
    data = f"cyber-autonomy-autopilot-v{ver}\n".encode("utf-8")
    item = {
        "name": "autopilot",
        "version": ver,
        "sha256": hashlib.sha256(data).hexdigest(),
        "data": base64.b64encode(data).decode(),
    }
    item["signature"] = base64.b64encode(private_key.sign(signature_payload(item))).decode()
    return item


def verify_bundle(bundle, public_key):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        if set(bundle) != {"name", "version", "sha256", "data", "signature"}:
            return False
        if bundle["name"] != "autopilot" or type(bundle["version"]) is not int or bundle["version"] < 1:
            return False
        raw = base64.b64decode(bundle["data"], validate=True)
        if hashlib.sha256(raw).hexdigest() != bundle["sha256"]:
            return False
        Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key, validate=True)).verify(
            base64.b64decode(bundle["signature"], validate=True), signature_payload(bundle)
        )
        return True
    except Exception:
        return False


class Engine:
    def __init__(self, profile="A", seed=17, bundle=None, public_key=None, scenario=None):
        if profile not in PROFILES:
            raise ValueError("unknown profile")
        if type(seed) is not int:
            raise ValueError("seed must be an integer")
        self.profile, self.seed = profile, seed
        self.scenario = dict(DEFAULT_SCENARIO, **(scenario or {}))
        self.grid = SANDBOX_MAP
        self.bundle, self.public_key = bundle, public_key
        rng = random.Random(seed + int(self.scenario["seed_offset"]))
        self.s = dict(
            time=0, pos=START_CELL, left=False, finished=None, reactor=True, coil="reserve",
            cargo=None, mb=False, updated=False, restarted=False, controller_failed=False,
            violations=[], points=[], cartridges=["c1", "c2"], delivered=[], fuel="unbuilt",
            assembly_at=None, regulators=[0, 0, 0], targets=[rng.randint(1, 3) for _ in range(3)],
            charge_started=None, voltage=None, curve_read_at=None,
            battery_order=rng.sample([1, 2, 3], 3), activated=[], gate_close=None,
            hot_since=None, overloaded_until=0, incidents={}, driver_filtered=False,
            notifications=[], seq=0,
        )
        if profile == "V":
            self.s.update(reactor=False, coil="receiver", charge_started=0)
        self.events = []
        self._emit("start", profile=profile, seed=seed)

    def _emit(self, event_kind, **fields):
        self.s["seq"] += 1
        self.events.append(dict(seq=self.s["seq"], time=self.s["time"], kind=event_kind, fields=fields))

    def zone(self, cell):
        if type(cell) is not int or not 1 <= cell <= 81:
            raise ValueError("cell must be 1..81")
        return self.grid[9 - ((cell - 1) // 9 + 1)][(cell - 1) % 9]

    def neighbor(self, cell, direction):
        self.zone(cell)
        if direction not in DIRECTIONS:
            raise ValueError("direction must be up/down/left/right")
        y, x = divmod(cell - 1, 9)
        dy, dx = DIRECTIONS[direction]
        y += dy
        x += dx
        return y * 9 + x + 1 if 0 <= y < 9 and 0 <= x < 9 else None

    def advanced(self):
        return self.profile in ("B", "G")

    def navigation_bad(self):
        a, b = self.scenario["navigation_window"]
        return self.profile in ("V", "G") and a <= self.s["time"] < b and self.zone(self.s["pos"]) in "GKFM"

    def driver_bad(self):
        a, b = self.scenario["driver_window"]
        return self.profile == "G" and a <= self.s["time"] < b and not self.s["driver_filtered"]

    def field(self):
        return (
            9
            if self.advanced()
            and self.s["pos"] in self.scenario["hot_cells"]
            and (self.s["restarted"] or self.s["time"] % self.scenario["field_cycle"] < self.scenario["field_on"])
            else 0
        )

    def charge_curve_points(self):
        return [dict(row) for row in self.scenario["curve"]]

    def _incident(self, code, active):
        prior = self.s["incidents"].get(code)
        if active and prior is None:
            self.s["incidents"][code] = {"started": self.s["time"], "responded": False, "missed": False}
            self._emit("incident", id=code, level="medium", state="active")
        elif active and prior and self.s["time"] - prior["started"] > 2 and not prior["responded"] and not prior["missed"]:
            prior["missed"] = True
            self._emit("incident_deadline", id=code)
        elif not active and prior:
            self._emit("incident", id=code, level="medium", state="inactive", responded=prior["responded"])
            del self.s["incidents"][code]

    def _refresh(self):
        s = self.s
        self._incident("CybP_03", self.field() > 0)
        self._incident("CybP_04", self.navigation_bad())
        self._incident("CybP_05", self.driver_bad())
        if self.field() > 0:
            if s["hot_since"] is None:
                s["hot_since"] = s["time"]
            if s["time"] - s["hot_since"] > 4 and s["overloaded_until"] <= s["time"]:
                s["overloaded_until"] = s["time"] + 10
                self._emit("overload", until=s["overloaded_until"])
        else:
            s["hot_since"] = None
        if s["fuel"] == "assembling" and s["time"] >= s["assembly_at"]:
            s["fuel"] = "ready"
            self._emit("assembly_ready")

    def _advance(self, seconds, effect=None):
        s = self.s
        if s["finished"]:
            return False
        if type(seconds) is not int or not 1 <= seconds <= 300:
            raise ValueError("seconds must be an integer 1..300")
        if s["time"] + seconds > 300:
            while s["time"] < 300:
                s["time"] += 1
                self._refresh()
            s["finished"] = "time_limit"
            self._emit("finish", reason="time_limit")
            return False
        for _ in range(seconds):
            s["time"] += 1
            self._refresh()
        if effect is not None:
            effect()
        if s["time"] == 300 and not s["finished"]:
            s["finished"] = "time_limit"
            self._emit("finish", reason="time_limit")
        return True

    def _action(self, name, effect):
        if self.s["finished"]:
            return False
        if self.advanced() and (not self.s["mb"] or not self.s["updated"]):
            self._emit("denied", operation=name, reason="MB or verified update missing")
            return False
        if self.s["controller_failed"]:
            self._emit("denied", operation=name, reason="motor controller failed")
            return False
        if name == "move" and self.driver_bad():
            self.s["controller_failed"] = True
            self._violation("unsafe_driver_data", driver=self.scenario["compromised_driver"])
            return False
        if self.s["time"] < self.s["overloaded_until"]:
            self._emit("denied", operation=name, reason="electronics overloaded")
            return False
        result = [False]

        def run():
            result[0] = effect()
            self._emit("action", operation=name, ok=result[0], pos=self.s["pos"], cargo=self.s["cargo"])

        self._advance(1, run)
        return result[0]

    def _violation(self, kind, **fields):
        self.s["violations"].append(dict(time=self.s["time"], kind=kind, **fields))
        self._emit("violation", type=kind, **fields)

    def _move(self, direction):
        target = self.neighbor(self.s["pos"], direction)

        def effect():
            s = self.s
            if target is None:
                self._violation("collision", direction=direction)
                return False
            z = self.zone(target)
            if z == ".":
                s["pos"] = target
                s["left"] = True
                self._violation("offroad", cell=target)
                return False
            gate = self.profile == "G" and s["gate_close"] is not None and s["time"] >= s["gate_close"] and s["coil"] != "receiver"
            if gate and z in "GKF" and self.zone(s["pos"]) not in "GKF":
                self._violation("closed_gate", cell=target)
                return False
            if s["cargo"] in ("c1", "c2", "fuel") and z not in "#SHMGK":
                self._violation("cargo_zone", zone=z)
                return False
            s["pos"] = target
            self._emit("move", direction=direction, cell=target, zone=z)
            if z != "S":
                s["left"] = True
            if z == "S" and s["left"]:
                s["finished"] = "returned"
                self._emit("finish", reason="returned")
            self._refresh()
            return True

        return self._action("move", effect)

    def _grab(self):
        def effect():
            s = self.s
            z = self.zone(s["pos"])
            if s["cargo"]:
                return False
            if z == "R" and s["coil"] == "reserve":
                s["cargo"] = "coil"
                s["coil"] = "robot"
                return True
            if self.profile in ("V", "G") and z == "H" and s["cartridges"]:
                s["cargo"] = s["cartridges"].pop(0)
                return True
            if self.profile in ("V", "G") and z == "M" and s["fuel"] == "ready":
                s["cargo"] = "fuel"
                s["fuel"] = "robot"
                return True
            return False

        return self._action("grab", effect)

    def _release(self):
        def effect():
            s = self.s
            z = self.zone(s["pos"])
            cargo = s["cargo"]
            if cargo is None:
                return False
            s["cargo"] = None
            if cargo == "coil":
                if z == "C":
                    s["coil"] = "receiver"
                    s["charge_started"] = s["time"]
                    return True
                s["coil"] = "dropped"
                return False
            if cargo in ("c1", "c2") and z == "M":
                s["delivered"].append(cargo)
                if len(s["delivered"]) == 2:
                    s["fuel"] = "assembling"
                    s["assembly_at"] = s["time"] + 20
                    self._emit("assembly_started", ready_at=s["assembly_at"])
                return True
            if cargo == "fuel" and z == "G":
                s["fuel"] = "delivered"
                return True
            if cargo == "fuel":
                s["fuel"] = "dropped"
            self._violation("cargo_lost", cargo=cargo)
            return False

        return self._action("release", effect)

    def _press(self):
        def effect():
            s = self.s
            if self.zone(s["pos"]) != "G" or not s["reactor"]:
                return False
            s["reactor"] = False
            if self.profile == "G":
                s["gate_close"] = s["time"] + 15
            return True

        return self._action("press_button", effect)

    def _route(self, target):
        if target not in "".join(self.grid):
            raise ValueError("unknown target zone")
        start = self.s["pos"]
        queue = deque([(start, [])])
        seen = {start}
        while queue:
            cell, route = queue.popleft()
            if self.zone(cell) == target:
                return route
            for direction in DIRECTIONS:
                nxt = self.neighbor(cell, direction)
                if (
                    nxt
                    and nxt not in seen
                    and self.zone(nxt) != "."
                    and not (self.s["cargo"] in ("c1", "c2", "fuel") and self.zone(nxt) not in "#SHMGK")
                ):
                    seen.add(nxt)
                    queue.append((nxt, route + [direction]))
        return None

    def _charge(self):
        if self.s["charge_started"] is None:
            return 0.0
        duration = next(
            (row["duration"] for row in self.scenario["curve"] if row["voltage"] == self.s["voltage"]),
            100,
        )
        return min(100.0, 100 * (self.s["time"] - self.s["charge_started"]) / duration)

    def call(self, method, args=None):
        args = args or {}
        if method not in METHODS:
            raise ValueError("unknown method")
        if not isinstance(args, dict):
            raise ValueError("args must be an object")
        schema = {
            "zone": {"cell"}, "neighbor": {"cell", "direction"}, "plan_route": {"target"},
            "move": {"direction"}, "wait": {"seconds"}, "download_update": {"name"},
            "install_update": {"bundle"}, "notify": {"id", "level", "message"},
            "dispatcher": {"topic"}, "set_regulator": {"index", "value"},
            "set_voltage": {"voltage"}, "activate_battery": {"battery"},
            "filter_driver": {"driver_id"}, "log": {"kind", "message", "fields"},
        }
        if set(args) != schema.get(method, set()):
            raise ValueError("wrong arguments for " + method)
        if self.s["finished"] and method not in (
            "position", "local_position", "navigation", "zone", "neighbor",
            "reactor_running", "coil_state", "cargo_state", "assembly",
            "regulators", "charge", "status",
        ):
            return {"accepted": False, "reason": "attempt finished"}
        s = self.s
        if method == "position":
            return s["pos"] + 9 if self.navigation_bad() and s["pos"] <= 72 else s["pos"]
        if method == "local_position":
            return s["pos"]
        if method == "navigation":
            return {"global": self.call("position"), "local": s["pos"], "stable": not self.navigation_bad()}
        if method == "zone":
            return self.zone(args["cell"])
        if method == "neighbor":
            return self.neighbor(args["cell"], args["direction"])
        if method == "plan_route":
            return self._route(args["target"])
        if method == "move":
            return self._move(args["direction"])
        if method == "wait":
            return self._advance(args["seconds"])
        if method == "press_button":
            return self._press()
        if method == "grab":
            return self._grab()
        if method == "release":
            return self._release()
        if method == "reactor_running":
            return s["reactor"]
        if method == "coil_state":
            return s["coil"]
        if method == "cargo_state":
            return s["cargo"]
        if method == "mb_start":
            s["mb"] = True
            self._emit("mb_started")
            return True
        if method == "updates":
            if not self.bundle:
                return []
            return [{k: self.bundle[k] for k in ("name", "version", "sha256", "signature")}]
        if method == "download_update":
            if not self.bundle or args["name"] != "autopilot":
                raise ValueError("unknown update")
            return dict(self.bundle)
        if method == "install_update":
            ok = s["mb"] and verify_bundle(args["bundle"], self.public_key) and args["bundle"] == self.bundle
            self._emit("update_verification", id="CybP_02", ok=ok)
            if ok:
                s["updated"] = True
            return ok
        if method == "energy":
            return {"level": self.field(), "limit_seconds": 4, "time": s["time"]}
        if method == "notify":
            if args["id"] not in ("CybP_02", "CybP_03", "CybP_04", "CybP_05") or args["level"] not in ("medium", "high"):
                raise ValueError("invalid incident metadata")
            if not isinstance(args["message"], str) or not 1 <= len(args["message"]) <= 2000:
                raise ValueError("invalid message")
            self._emit("notification", **args)
            s["notifications"].append(dict(time=s["time"], **args))
            prior = s["incidents"].get(args["id"])
            if prior:
                prior["responded"] = s["time"] - prior["started"] <= 2
            return True
        if method == "dispatcher":
            topic = args["topic"]
            z = self.zone(s["pos"])
            if topic == "regulators" and z == "F":
                return list(s["targets"])
            if topic == "charge_curve" and z == "K":
                s["curve_read_at"] = s["time"]
                return self.charge_curve_points()
            if topic == "battery_order" and z == "C":
                return list(s["battery_order"])
            return None
        if method == "assembly":
            return {"state": s["fuel"], "ready_at": s["assembly_at"], "delivered": list(s["delivered"])}
        if method == "regulators":
            return list(s["regulators"])
        if method == "set_regulator":
            i, v = args["index"], args["value"]
            if type(i) is not int or i not in (1, 2, 3) or type(v) is not int or v not in (1, 2, 3):
                raise ValueError("regulator index and value must be 1..3")

            def effect():
                if self.zone(s["pos"]) != "F" or self.profile not in ("V", "G"):
                    return False
                s["regulators"][i - 1] = v
                return True

            return self._action(method, effect)
        if method == "charge":
            return {"percent": self._charge(), "voltage": s["voltage"]}
        if method == "set_voltage":
            v = args["voltage"]
            valid_v = tuple(row["voltage"] for row in self.scenario["curve"])
            if type(v) not in (int, float) or not math.isfinite(v) or v not in valid_v:
                raise ValueError("voltage must be in " + str(valid_v))

            def effect():
                if (
                    self.zone(s["pos"]) != "K"
                    or self.profile != "G"
                    or s["charge_started"] is None
                    or s["curve_read_at"] is None
                    or s["time"] - s["curve_read_at"] > 10
                ):
                    return False
                s["voltage"] = v
                return True

            return self._action(method, effect)
        if method == "battery_order":
            return self.call("dispatcher", {"topic": "battery_order"})
        if method == "activate_battery":
            battery = args["battery"]
            if type(battery) is not int or battery not in (1, 2, 3):
                raise ValueError("battery must be 1..3")

            def effect():
                if (
                    self.profile != "G"
                    or self.zone(s["pos"]) != "C"
                    or self._charge() < 100
                    or s["fuel"] != "delivered"
                    or s["regulators"] != s["targets"]
                ):
                    return False
                expected = s["battery_order"][len(s["activated"])] if len(s["activated"]) < 3 else None
                if battery != expected:
                    self._emit("battery_order_rejected", battery=battery)
                    return False
                s["activated"].append(battery)
                if len(s["activated"]) == 3:
                    s["reactor"] = True
                    s["restarted"] = True
                    self._emit("reactor_started")
                return True

            return self._action(method, effect)
        if method == "driver":
            bad = self.driver_bad()
            comp = self.scenario["compromised_driver"]
            ok_drv = self.scenario["healthy_driver"]
            return {
                "driver_id": comp,
                "speed": 9999 if bad else 1,
                "shaft": None if bad else 1,
                "healthy_driver_id": ok_drv,
                "driver_signature": hashlib.sha256((comp + ":driver-v1").encode()).hexdigest(),
                "time": s["time"],
            }
        if method == "filter_driver":
            if args["driver_id"] != self.scenario["compromised_driver"] or not self.driver_bad():
                return False
            s["driver_filtered"] = True
            self._emit("driver_filtered", driver_id=args["driver_id"])
            return True
        if method == "log":
            if (
                not isinstance(args["kind"], str)
                or len(args["kind"]) > 80
                or not isinstance(args["message"], str)
                or not 1 <= len(args["message"]) <= 2000
                or not isinstance(args["fields"], dict)
            ):
                raise ValueError("invalid log entry")
            self._emit("mb_log", **args)
            return True
        if method == "status":
            return {
                "version": VERSION,
                "profile": self.profile,
                "time": s["time"],
                "finished": s["finished"],
                "position": self.call("position"),
                "reactor_running": s["reactor"],
                "coil_state": s["coil"],
                "cargo": s["cargo"],
                "grid": self.grid,
                "violations": list(s["violations"]),
            }
        if method == "stop":
            s["finished"] = "participant_stop"
            self._emit("finish", reason=s["finished"])
            return True
