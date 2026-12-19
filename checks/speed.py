"""Profile picker, remote activation and bounded receipt parsing. No external requests."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import desktop as d
import ledger as L
import native
from openai_api import ResponseInfo
import remote


def row(name,**fields):
    return dict(slug=name,display_name=name.upper(),visibility="list",supported_in_api=True,
                supported_reasoning_levels=[{"effort":"max"}],input_modalities=["text","image"],**fields)


class Speed(unittest.TestCase):
    def setUp(self):
        self.rows=[row(d.MODEL,service_tiers=[{"id":"priority"}]),
                   row("gpt-6.2-sol",additional_speed_tiers=["fast","ultrafast"]),row("gpt-test")]
        self.models={x["slug"] for x in self.rows}
        self.entries,self.routes=native.picker(self.rows)

    def test_catalog_exposes_only_advertised_choices(self):
        self.assertEqual(len(self.entries),6)
        self.assertEqual(len(self.routes),6)
        self.assertEqual(self.entries[0]["slug"],d.MODEL)
        self.assertNotIn("gpt-test-api-fast",self.routes)
        self.assertNotIn(d.MODEL+"-api-ultrafast",self.routes)
        self.assertIn("gpt-6.2-sol-api-ultrafast",self.routes)
        self.assertEqual(self.entries[1]["input_modalities"],["text","image"])
        self.assertEqual(self.entries[1]["supported_reasoning_levels"],[{"effort":"max"}])
        self.assertTrue(self.entries[1]["display_name"].endswith(" · Fast"))
        self.assertEqual(self.rows[0]["service_tiers"],[{"id":"priority"}])

    def test_relaunch_does_not_multiply_choices(self):
        fresh=self.rows+[dict(self.rows[0],slug="gpt-hidden",visibility="hide"),
                         dict(self.rows[0],slug="gpt-disabled",supported_in_api=False),self.entries[1]]
        with patch.object(d,"models",return_value=fresh):
            self.assertEqual(native.model_catalog(),self.rows)

    def test_speed_mapping_and_compact(self):
        def request(model,compact=False):
            body=dict(model=model,input=[],stream=True,service_tier="priority",reasoning={"effort":"max"})
            return d.inference_params(body,compact,self.models,self.routes)
        for name,(model,tier) in self.routes.items():
            response=request(name)
            self.assertEqual(response["model"],model)
            self.assertEqual(response["service_tier"],tier)
            self.assertEqual(response["reasoning"],{"effort":"max"})
            self.assertFalse(response["store"])
            compact=request(name,True)
            self.assertEqual(compact["model"],model)
            self.assertNotIn("service_tier",compact)
        for unknown in (d.MODEL+"-api-ultrafast","gpt-test-api-fast","gpt-unlisted",None,[]):
            with self.assertRaises(L.PluginError):
                request(unknown)

    def test_remote_drafts_are_specific_and_opt_in(self):
        args=("remote-control:fixture","00000000-1111-2222-3333-444444444444")
        for speed in ("fast","standard"):
            for intent,command in (("new","remote-new-"),("run","remote-on-")):
                query=parse_qs(urlsplit(remote.link(*args,intent,speed)).query)
                self.assertEqual(query["hostId"],[args[0]])
                self.assertIn(command+speed,query["prompt"][0])
        self.assertNotIn("remote-on-fast",remote.ACTIVATE)
        with self.assertRaises(L.PluginError):
            remote.link(*args,"open","fast")
        with self.assertRaises(L.PluginError):
            remote.link(*args,"run","fast and arbitrary text")

    def test_stream_with_chunked_crlf_and_multiple_data_lines(self):
        for separator in (b"\n",b"\r\n"):
            stream=separator.join([b'event: response.output_text.delta',
                b'data: {"type":"response.output_text.delta","delta":"response.completed"}',b'',
                b'event: response.completed',b'data: {"type":"response.completed",',
                b'data: "response":{"service_tier":"fast","reasoning":{"effort":"max"},"output":"private"}}',
                b'',b''])
            for n in (1,3,100,len(stream)):
                reader=ResponseInfo()
                for first in range(0,len(stream),n):
                    reader.feed(stream[first:first+n])
                self.assertEqual(reader.fields,{"serviceTier":"fast","effort":"max"})

    def test_invalid_events_and_excess_data(self):
        reader=ResponseInfo()
        reader.LIMIT=256
        reader.feed(b'data: {"type":"response.completed","response":{"service_tier":"untrusted"}}\n\n')
        reader.feed(b'data: response.completed\n\n')
        reader.feed(b'data: '+b'x'*5000+b'\r\n\r\n')
        self.assertFalse(reader.fields)
        self.assertLessEqual(len(reader.line)+len(reader.data),reader.LIMIT)
        reader.feed(b'data: {"type":"response.completed","response":{"service_tier":"default"}}\r\n\r\n')
        self.assertEqual(reader.fields,{"serviceTier":"default"})

    def test_response_distinguishes_downgrade_no_invention(self):
        request=dict(model=d.MODEL,reasoning={"effort":"max"},service_tier="priority",input=["private"])
        with tempfile.TemporaryDirectory() as tmp,patch.object(native,"BASE",Path(tmp).resolve()):
            native.report({"provider":native.PROVIDER,"state":"running"})
            self.assertIn("Restart",native.status()["speedNotice"])
            for receipt,expected in ((None,"Speed unknown"),({"serviceTier":"default"},"Standard")):
                info=d.response_info(request,receipt)
                native.report({"provider":native.PROVIDER,"state":"running","pickerChoices":6,
                               "lastResponse":dict(info,output="private")})
                data=native.status()
                self.assertNotIn("private",json.dumps(data))
                self.assertIn(expected+" (Fast requested)",data["speedNotice"])


if __name__=="__main__":
    unittest.main()
