"""python -m unittest -v. Set EPLAN_LIVE=1 to also check an existing demo."""
import json
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

import bridge
import server


def plan():
    return json.loads((bridge.ROOT / "demo.json").read_text("utf-8"))


class Validation(unittest.TestCase):
    def test_preview(self):
        with patch.object(bridge, "invoke") as invoke:
            server.call("eplan_draw", plan())
            self.assertFalse(invoke.call_args.kwargs.get("apply", False))

    def test_reject_override(self):
        for field, value in dict(project="D:/A.elk", scratch="other", apply="true",
                                 op="open", port=True, page="01", items=[]).items():
            with self.subTest(field=field), self.assertRaises(ValueError):
                server.call("eplan_draw", dict(plan(), **{field: value}))

    def test_bad_item(self):
        for item in [dict(text="a", file="b"), dict(symbol="S"), dict(file="../a.ema"),
                     dict(text="a", x=float('nan')), dict(text="test", y=False),
                     dict(symbol="K", tag="-K?", variant=1), dict(text="test", z=1),
                     dict(symbol="S", tag="-S1", variant=8)]:
            with self.subTest(item=item), self.assertRaises(ValueError):
                server.call("eplan_draw", dict(plan(), items=[dict({"x": 1, "y": 2}, **item)]))

    def test_duplicates(self):
        for edit in [dict(tag="-f11"), dict(x=85, y=200)]:
            q = plan()
            q["items"][5].update(edit)
            with self.assertRaises(ValueError):
                server.call("eplan_draw", q)

    def test_multiple_instances(self):
        with patch.dict(os.environ, EPLAN_PORT=""), patch.object(bridge, "instances",
                return_value=[{"port": 101}, {"port": 102}]), self.assertRaises(ValueError):
            bridge.target()

    def test_no_notifications_with_side_effects(self):
        with patch.object(server, "call") as call:
            self.assertIsNone(server.rpc(dict(jsonrpc="2.0", method="tools/call",
                                              params=dict(name="eplan_draw", arguments=dict(plan(),apply=True)))))
            call.assert_not_called()

    def test_apply_must_be_boolean(self):
        with patch.object(bridge, "invoke") as invoke:
            with self.assertRaises(ValueError):
                server.call("eplan_draw", dict(plan(), apply=1))
            invoke.assert_not_called()


def exchange(calls):
    requests = [{"jsonrpc":"2.0","id":1,"method":"initialize",
                 "params":{"protocolVersion":"2025-06-18","capabilities":{},
                           "clientInfo":{"name":"check","version":"1"}}},
                {"jsonrpc":"2.0","method":"notifications/initialized"},
                {"jsonrpc":"2.0","id":2,"method":"tools/list"}]
    for i, (name, kw) in enumerate(calls, 3):
        requests.append({"id":i,"jsonrpc":"2.0","method":"tools/call",
                         "params":{"name":"eplan_"+name,"arguments":kw}})
    data = "".join(json.dumps(req)+"\n" for req in requests)
    process = subprocess.run([sys.executable, str(bridge.ROOT / "server.py"), "serve"],
                             input=data, capture_output=True, check=True, text=True, timeout=150)
    replies = [json.loads(line) for line in process.stdout.splitlines()]
    assert [r["id"] for r in replies] == list(range(1, len(calls)+3))
    return [r["result"] for r in replies]


class Protocol(unittest.TestCase):
    def test_stdio(self):
        hello, tools, bad = exchange([("draw",{"project":"unrelated.elk"})])
        self.assertEqual(hello["protocolVersion"], "2025-06-18")
        self.assertEqual({t["name"] for t in tools["tools"]}, set(server.TOOLS))
        self.assertTrue(bad["isError"])

    @unittest.skipUnless(os.getenv("EPLAN_LIVE") == "1", "Requires existing MCP_Test /901")
    def test_live(self):
        calls = [("ping",{}), ("pages",{}), ("inspect",{"page":"/901"}),
                 ("draw", plan()), ("pages",{})]
        responses = exchange(calls)[2:]
        self.assertTrue(responses[3].get("isError"))
        self.assertIn("Page already exists", responses[3]["content"][0]["text"])
        self.assertEqual(responses[1], responses[4])
        actual = json.loads(responses[2]["content"][0]["text"])
        expected = [x for x in plan()["items"] if "symbol" in x]
        self.assertCountEqual(actual["functions"], expected)
        self.assertEqual(actual["placements"], len(plan()["items"]))
        self.assertCountEqual([frozenset(c.values()) for c in actual["connections"]],
                              [frozenset([expected[i]["tag"], expected[i+1]["tag"]])
                               for i in (0,1,3,4,6,7)])


if __name__ == "__main__":
    unittest.main()
