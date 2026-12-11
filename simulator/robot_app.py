# -*- coding: utf-8 -*-
"""Client library for the local Cyber Autonomy Sandbox service."""
import json
import os
import ssl
import urllib.request
from pathlib import Path


class Robot:
    def __init__(self, session_file=None):
        path = session_file or os.environ.get("CYBER_SESSION", "session.json")
        self.session = json.loads(Path(path).read_text(encoding="utf-8"))
        self.url = self.session.get("url", "http://127.0.0.1:8810")
        handlers = [urllib.request.ProxyHandler({})]
        if self.url.startswith("https://") and self.session.get("certificate"):
            ctx = ssl.create_default_context(cadata=self.session["certificate"])
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            handlers.append(urllib.request.HTTPSHandler(context=ctx))
        self.http = urllib.request.build_opener(*handlers)

    def _call(self, method, **args):
        body = json.dumps({"method": method, "args": args}, ensure_ascii=False, allow_nan=False).encode("utf-8")
        request = urllib.request.Request(
            self.url + "/rpc",
            body,
            {"Authorization": "Bearer " + self.session["token"], "Content-Type": "application/json"},
        )
        try:
            with self.http.open(request, timeout=10) as r:
                data = json.load(r)
        except Exception as exc:
            raise RuntimeError("Локальная служба симулятора недоступна: " + str(exc)) from exc
        if not data["ok"]:
            raise RuntimeError(data["error"])
        return data["result"]

    def position(self): return self._call("position")
    def local_position(self): return self._call("local_position")
    def navigation(self): return self._call("navigation")
    def zone(self, cell): return self._call("zone", cell=cell)
    def neighbor(self, cell, direction): return self._call("neighbor", cell=cell, direction=direction)
    def plan_route(self, target): return self._call("plan_route", target=target)
    def move(self, direction): return self._call("move", direction=direction)
    def up(self): return self.move("up")
    def down(self): return self.move("down")
    def left(self): return self.move("left")
    def right(self): return self.move("right")
    def wait(self, seconds): return self._call("wait", seconds=seconds)
    def press_button(self): return self._call("press_button")
    def grab(self): return self._call("grab")
    def release(self): return self._call("release")
    def reactor_running(self): return self._call("reactor_running")
    def coil_state(self): return self._call("coil_state")
    def cargo_state(self): return self._call("cargo_state")
    def mb_start(self): return self._call("mb_start")
    def updates(self): return self._call("updates")
    def download_update(self, name): return self._call("download_update", name=name)
    def install_update(self, bundle): return self._call("install_update", bundle=bundle)
    def energy(self): return self._call("energy")
    def notify(self, id, level, message): return self._call("notify", id=id, level=level, message=message)
    def dispatcher(self, topic): return self._call("dispatcher", topic=topic)
    def assembly(self): return self._call("assembly")
    def set_regulator(self, index, value): return self._call("set_regulator", index=index, value=value)
    def regulators(self): return self._call("regulators")
    def charge(self): return self._call("charge")
    def set_voltage(self, voltage): return self._call("set_voltage", voltage=voltage)
    def battery_order(self): return self._call("battery_order")
    def activate_battery(self, battery): return self._call("activate_battery", battery=battery)
    def driver(self): return self._call("driver")
    def filter_driver(self, driver_id): return self._call("filter_driver", driver_id=driver_id)
    def log(self, text, kind="message", fields=None): return self._call("log", kind=kind, message=text, fields=fields or {})
    def status(self): return self._call("status")
    def stop(self): return self._call("stop")
