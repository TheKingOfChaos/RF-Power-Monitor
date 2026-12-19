"""Tests for librenms/alert_rules.py: the RF-Power-Monitor device group and alert rules in LibreNMS.

The fake API below behaves like LibreNMS's v0 API as seen on the test installation (2026-12-19):
GET devicegroups answers 404 when there are none, POST rules needs a non-empty "devices" (-1 for
none) and does not return the id, PUT rules rebuilds "extra" from the request (the legacy delay,
interval, count and mute are dropped), names are unique, and a device group's rules come back
with "joins": [] added.
Run: python -m unittest discover -s test/tools
"""

import copy
import io
import json
import os
import re
import sys
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "librenms"))
import alert_rules  # noqa: E402

TOKEN = "7|SecretTokenValueThatMustNeverBePrinted123"
LEGACY_EXTRA = {"mute": False, "count": -1, "delay": 300, "invert": False, "interval": 300, "recovery": True,
                "acknowledgement": True, "options": {"override_query": None}}


def collection_rule(rule_id, name, extra=None, **kw):
    """A rule as LibreNMS's collection creates it: for every device (no map), legacy timing."""
    r = {"id": rule_id, "name": name, "severity": "critical", "disabled": 0, "notes": None,
         "builder": {"condition": "AND", "rules": [alert_rules.cond("macros.device_down", "equal", "1",
                                                                     "integer", "radio")], "valid": True},
         "extra": copy.deepcopy(LEGACY_EXTRA if extra is None else extra), "invert_map": 0, "devices": [],
         "groups": [], "locations": [], "query": "SELECT 1", "proc": None, "notify_per_entity": False,
         "max_entities": None, "alert_operation_id": None, "operations": []}
    r.update(kw)
    return r


class FakeApi:
    """In-memory LibreNMS API with the behaviour described in the module docstring."""

    def __init__(self, rules=(), groups=()):
        self.rules = [copy.deepcopy(r) for r in rules]
        self.groups = [copy.deepcopy(g) for g in groups]
        self.writes = []

    def call(self, method, path, body=None):
        if method != "GET":
            self.writes.append((method, path, copy.deepcopy(body)))
        if path == "devicegroups" and method == "GET":
            if not self.groups:
                raise alert_rules.ApiError(404, "No device groups found")
            return {"status": "ok", "groups": copy.deepcopy(self.groups)}
        if path == "devicegroups" and method == "POST":
            if any(g["name"] == body["name"] for g in self.groups):
                raise alert_rules.ApiError(422, "name taken")
            json.loads(body["rules"])  # must be a JSON string
            gid = max([g["id"] for g in self.groups] + [0]) + 1
            self.groups.append({"id": gid, "name": body["name"], "desc": body.get("desc"), "type": body["type"],
                                "rules": dict(json.loads(body["rules"]), joins=[]), "pattern": None})
            return {"status": "ok", "id": gid}
        if path.startswith("devicegroups/") and method == "PATCH":
            g = next(g for g in self.groups if g["name"] == path.split("/", 1)[1])
            g.update({k: body[k] for k in ("desc", "type") if k in body})
            if "rules" in body:
                g["rules"] = dict(json.loads(body["rules"]), joins=[])
            return {"status": "ok"}
        if path == "rules" and method == "GET":
            return {"status": "ok", "rules": copy.deepcopy(self.rules), "count": len(self.rules)}
        if path == "rules" and method in ("POST", "PUT"):
            return self._save(method, body)
        raise AssertionError("unexpected call %s %s" % (method, path))

    def _save(self, method, body):
        if method == "POST" and not body.get("devices"):
            raise alert_rules.ApiError(400, "Missing the devices or global device (-1)")
        for key in ("name", "severity", "builder"):
            if not body.get(key):
                raise alert_rules.ApiError(400, "Missing " + key)
        for k in ("count", "delay", "interval", "mute"):
            if k in body:  # LibreNMS turns these into an operation, which needs a transport
                raise alert_rules.ApiError(400, "Each operation must include at least one transport")
        extra = {"options": {"override_query": body.get("override_query", False)}}
        for k in ("invert", "recovery", "acknowledgement"):
            if k in body:
                extra[k] = bool(body[k])
        saved = {"name": body["name"], "severity": body["severity"], "builder": body["builder"],
                 "disabled": int(body.get("disabled", 0)), "notes": body.get("notes") or None, "extra": extra,
                 "devices": [int(d) for d in body.get("devices", []) if str(d) != "-1"],
                 "groups": list(body.get("groups", [])), "locations": list(body.get("locations", []))}
        if "invert_map" in body:
            saved["invert_map"] = int(bool(body["invert_map"]))
        if method == "POST":
            if any(r["name"] == body["name"] for r in self.rules):
                raise alert_rules.ApiError(500, "Name has already been used")
            rid = max([r["id"] for r in self.rules] + [0]) + 1
            new = collection_rule(rid, body["name"], extra=extra)
            new.update(saved)
            self.rules.append(new)
        else:
            r = next(r for r in self.rules if r["id"] == body["rule_id"])
            r.update(saved)
        return {"status": "ok"}

    def rule(self, name):
        return next(r for r in self.rules if r["name"] == name)


def run(api, **kw):
    """apply() with its report lines, as printed."""
    out = io.StringIO()
    with redirect_stdout(out):
        alert_rules.apply(api, **kw)
    return out.getvalue()


BOARD_NAMES = [r["name"] for r in alert_rules.BOARD_RULES]


class BoardRulesTest(unittest.TestCase):
    def test_apply_creates_group_and_board_rules_on_empty_librenms(self):
        api = FakeApi()
        run(api)
        self.assertEqual(["RF-Power-Monitor"], [g["name"] for g in api.groups])
        self.assertEqual("dynamic", api.groups[0]["type"])
        self.assertEqual(sorted(BOARD_NAMES), sorted(r["name"] for r in api.rules))

    def test_group_selects_devices_by_os_rfpowermonitor(self):
        api = FakeApi()
        run(api)
        rule = api.groups[0]["rules"]["rules"]
        self.assertEqual([("devices.os", "equal", "rfpowermonitor")],
                         [(c["field"], c["operator"], c["value"]) for c in rule])

    def test_board_rules_map_to_the_group_only(self):
        api = FakeApi()
        run(api)
        gid = api.groups[0]["id"]
        for name in BOARD_NAMES:
            r = api.rule(name)
            self.assertEqual(([gid], [], 0), (r["groups"], r["devices"], r["invert_map"]), name)

    def test_board_rule_names_carry_the_prefix(self):
        for name in BOARD_NAMES:
            self.assertTrue(name.startswith("RF-Power-Monitor: "), name)

    def test_second_run_writes_nothing(self):
        api = FakeApi()
        run(api)
        api.writes.clear()
        out = run(api)
        self.assertEqual([], api.writes)
        self.assertEqual(len(BOARD_NAMES), out.count(": unchanged") - 1)  # and the group

    def test_changed_board_rule_is_put_back(self):
        api = FakeApi()
        run(api)
        name = BOARD_NAMES[0]
        api.rule(name)["severity"] = "ok"
        api.rule(name)["groups"] = []
        api.writes.clear()
        out = run(api)
        self.assertEqual([("PUT", "rules")], [(m, p) for m, p, _ in api.writes])
        self.assertEqual(api.rule(name)["id"], api.writes[0][2]["rule_id"])
        self.assertEqual(alert_rules.BOARD_RULES[0]["severity"], api.rule(name)["severity"])
        self.assertEqual([api.groups[0]["id"]], api.rule(name)["groups"])
        self.assertIn(name + ": updated", out)

    def test_changed_group_rule_is_patched(self):
        api = FakeApi()
        run(api)
        api.groups[0]["rules"] = {"condition": "AND", "rules": [], "valid": True}
        api.writes.clear()
        run(api)
        self.assertEqual([("PATCH", "devicegroups/RF-Power-Monitor")], [(m, p) for m, p, _ in api.writes])
        self.assertEqual("rfpowermonitor", api.groups[0]["rules"]["rules"][0]["value"])

    def test_board_rule_with_legacy_timing_is_not_put_without_option(self):
        # A PUT would drop the delay someone set in the GUI: leave it, say so
        api = FakeApi()
        run(api)
        name = BOARD_NAMES[1]
        api.rule(name)["extra"] = copy.deepcopy(LEGACY_EXTRA)
        api.rule(name)["severity"] = "ok"
        api.writes.clear()
        out = run(api)
        self.assertEqual([], api.writes)
        self.assertIn("--drop-legacy-timing", out)
        self.assertEqual("ok", api.rule(name)["severity"])

    def test_dry_run_writes_nothing(self):
        api = FakeApi(rules=[collection_rule(1, "State Sensor Critical")])
        out = run(api, dry_run=True, exclude_globals=True, drop_legacy_timing=True)
        self.assertEqual([], api.writes)
        self.assertIn("would create", out)
        self.assertIn("would exclude", out)

    def test_existing_global_rules_untouched_without_option(self):
        api = FakeApi(rules=[collection_rule(1, "Device Down! Due to no ICMP response.")])
        run(api)
        self.assertEqual(0, api.rule("Device Down! Due to no ICMP response.")["invert_map"])
        self.assertFalse([w for w in api.writes if w[2].get("rule_id") == 1])


class ExcludeGlobalsTest(unittest.TestCase):
    def setUp(self):
        self.timed = collection_rule(1, "State Sensor Critical")
        self.plain = collection_rule(2, "Sensor over limit", extra={"options": {"override_query": None},
                                                                    "invert": False, "recovery": True,
                                                                    "acknowledgement": False})
        self.mapped = collection_rule(3, "Only device 9", devices=[9])
        self.api = FakeApi(rules=[self.timed, self.plain, self.mapped])

    def test_global_rule_without_legacy_timing_skips_the_group(self):
        run(self.api, exclude_globals=True)
        r = self.api.rule("Sensor over limit")
        gid = self.api.groups[0]["id"]
        self.assertEqual((1, [gid], []), (r["invert_map"], r["groups"], r["devices"]))

    def test_excluded_global_rule_keeps_condition_severity_and_switches(self):
        run(self.api, exclude_globals=True)
        r = self.api.rule("Sensor over limit")
        self.assertEqual(self.plain["builder"], r["builder"])
        self.assertEqual(self.plain["severity"], r["severity"])
        self.assertEqual((True, False, False), (r["extra"]["recovery"], r["extra"]["acknowledgement"],
                                                r["extra"]["invert"]))

    def test_global_rule_with_legacy_timing_is_skipped_and_explained(self):
        out = run(self.api, exclude_globals=True)
        r = self.api.rule("State Sensor Critical")
        self.assertEqual((0, []), (r["invert_map"], r["groups"]))
        self.assertIn("State Sensor Critical: skipped", out)
        self.assertIn("delay 300 s", out)
        self.assertIn("--drop-legacy-timing", out)

    def test_drop_legacy_timing_excludes_it_too(self):
        run(self.api, exclude_globals=True, drop_legacy_timing=True)
        r = self.api.rule("State Sensor Critical")
        self.assertEqual((1, [self.api.groups[0]["id"]]), (r["invert_map"], r["groups"]))
        self.assertNotIn("delay", r["extra"])

    def test_rule_mapped_to_devices_is_left_alone(self):
        run(self.api, exclude_globals=True, drop_legacy_timing=True)
        self.assertEqual((0, [9], []), (self.api.rule("Only device 9")["invert_map"],
                                        self.api.rule("Only device 9")["devices"],
                                        self.api.rule("Only device 9")["groups"]))

    def test_already_excluded_rule_is_unchanged(self):
        run(self.api, exclude_globals=True, drop_legacy_timing=True)
        self.api.writes.clear()
        run(self.api, exclude_globals=True, drop_legacy_timing=True)
        self.assertEqual([], self.api.writes)

    def test_all_except_rule_gets_the_group_added(self):
        api = FakeApi(rules=[collection_rule(1, "All but 9", extra={"options": {}}, invert_map=1, devices=[9])])
        run(api, exclude_globals=True)
        r = api.rule("All but 9")
        self.assertEqual((1, [9], [api.groups[0]["id"]]), (r["invert_map"], r["devices"], r["groups"]))

    def test_override_query_rule_keeps_its_query(self):
        rule = collection_rule(1, "Own SQL", extra={"options": {"override_query": "on"}},
                               query="SELECT * FROM devices WHERE devices.device_id = ?")
        api = FakeApi(rules=[rule])
        run(api, exclude_globals=True)
        put = next(b for m, p, b in api.writes if m == "PUT")
        self.assertEqual(("on", "SELECT * FROM devices WHERE devices.device_id = ?"),
                         (put["override_query"], put["adv_query"]))


class DefinitionsMatchTest(unittest.TestCase):
    """The rules name sensors by the state_name and index the discovery definition gives them."""

    def setUp(self):
        with open(os.path.join(ROOT, "librenms", "os_discovery", "rfpowermonitor.yaml"), encoding="utf-8") as f:
            self.yaml = f.read()

    def values(self, field):
        out = []

        def walk(node):
            for c in node.get("rules", []):
                if "rules" in c:
                    walk(c)
                elif c["field"] == field:
                    out.append(c["value"])
        for r in alert_rules.BOARD_RULES:
            walk(r["builder"])
        return out

    def test_state_names_exist_in_discovery_definition(self):
        names = set(re.findall(r"state_name:\s*(\w+)", self.yaml))
        self.assertTrue(self.values("state_indexes.state_name"))
        for v in self.values("state_indexes.state_name"):
            self.assertIn(v, names)

    def test_sensor_index_prefixes_exist_in_discovery_definition(self):
        indexes = re.findall(r"index:\s*'([A-Za-z]+)\.", self.yaml)
        self.assertTrue(self.values("sensors.sensor_index"))
        for v in self.values("sensors.sensor_index"):
            self.assertIn(v.rstrip("."), indexes)

    def test_os_name_matches_detection_definition(self):
        with open(os.path.join(ROOT, "librenms", "os_detection", "rfpowermonitor.yaml"), encoding="utf-8") as f:
            self.assertRegex(f.read(), r"(?m)^os:\s*%s\s*$" % alert_rules.OS_NAME)


class ClientTest(unittest.TestCase):
    """The HTTP client against a small server: token header, JSON, errors without the token."""

    def setUp(self):
        test = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                test.seen = (self.command, self.path, self.headers.get("X-Auth-Token"))
                if test.unauthenticated:
                    return self.reply(401, {"message": "Unauthenticated. token=" + TOKEN})
                if self.path.endswith("/devicegroups"):
                    return self.reply(404, {"status": "error", "message": "No device groups found"})
                if self.path.endswith("/rules"):
                    return self.reply(401, {"message": "Unauthenticated. token=" + TOKEN})
                self.reply(200, {"status": "ok", "rules": [], "count": 0})

            def do_PUT(self):
                n = int(self.headers.get("Content-Length") or 0)
                test.body = json.loads(self.rfile.read(n))
                test.seen = (self.command, self.path, self.headers.get("X-Auth-Token"))
                self.reply(200, {"status": "ok"})

            def reply(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.unauthenticated = False
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.api = alert_rules.Api("http://127.0.0.1:%d/" % self.server.server_port, TOKEN)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_client_sends_token_header_and_json_body(self):
        self.api.call("PUT", "rules", {"rule_id": 1})
        self.assertEqual(("PUT", "/api/v0/rules", TOKEN), self.seen)
        self.assertEqual({"rule_id": 1}, self.body)

    def test_client_error_carries_status_and_message(self):
        with self.assertRaises(alert_rules.ApiError) as e:
            self.api.call("GET", "devicegroups")
        self.assertEqual(404, e.exception.status)
        self.assertIn("No device groups found", str(e.exception))

    def test_client_error_never_contains_the_token(self):
        with self.assertRaises(alert_rules.ApiError) as e:
            self.api.call("GET", "rules")
        self.assertNotIn(TOKEN, str(e.exception))
        self.assertNotIn("SecretTokenValue", str(e.exception))

    def test_main_reads_token_file_and_reports_errors_without_it(self):
        import tempfile
        self.unauthenticated = True  # a wrong token: LibreNMS refuses every call
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "token")
            with open(path, "w") as f:
                f.write(TOKEN + "\n")
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(out):
                code = alert_rules.main(["--url", "http://127.0.0.1:%d" % self.server.server_port,
                                         "--token-file", path])
        self.assertEqual(1, code)
        self.assertNotIn("SecretTokenValue", out.getvalue())
        self.assertIn("401", out.getvalue())


if __name__ == "__main__":
    unittest.main()
